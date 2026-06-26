import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))))
"""验证新特性：向量库、混合推荐、爬取安全闸、多@解析（临时 SQLite，不触真实库）。"""
import os, sys, asyncio
DB = os.path.join(os.path.dirname(__file__), "_feat_test.db")
if os.path.exists(DB):
    os.remove(DB)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB.replace(os.sep,'/')}"
os.environ.setdefault("DEBUG", "false")

from fastapi.testclient import TestClient
from app.main import app
from app.db.database import async_session_factory
from app.ai import vector_store
from app.services import crawl_service

results = []
def ck(n, c, d=""):
    results.append((n, bool(c))); print(f"[{'PASS' if c else 'FAIL'}] {n}" + (f" — {d}" if d else ""))

# 1. 向量语义
a = vector_store.embed("成都 前端 开发 Vue TypeScript")
b = vector_store.embed("成都 前端工程师 Vue React")
c = vector_store.embed("北京 财务 会计 报表")
s_near, s_far = vector_store.cosine(a, b), vector_store.cosine(a, c)
ck("向量: 相近>相远", s_near > s_far, f"{s_near:.2f} vs {s_far:.2f}")

# 2. 安全闸
ck("安全闸: 拦截内网IP", crawl_service.safety_gate("http://127.0.0.1:9000/x")["ok"] is False)
ck("安全闸: 拦截localhost", crawl_service.safety_gate("http://localhost/x")["ok"] is False)
ck("安全闸: 拦截非http协议", crawl_service.safety_gate("ftp://example.com")["ok"] is False)
ck("安全闸: 放行公网https", crawl_service.safety_gate("https://www.example.com/jobs")["ok"] is True)

# 3. 多@解析
names = ["就业数据分析员", "政策解读专员", "资料查询员"]
content = "@就业数据分析员 @政策解读专员 成都前端如何"
matched = [n for n in names if f"@{n}" in content]
ck("多@解析", set(matched) == {"就业数据分析员", "政策解读专员"}, "、".join(matched))

with TestClient(app) as tc:
    loop = asyncio.get_event_loop()

    def reg(u, prof):
        r = tc.post("/api/v1/auth/register", json={"username": u, "email": f"{u}@t.com", "password": "secret123", "nickname": u}).json()
        h = {"Authorization": f"Bearer {r['data']['access_token']}"}
        tc.put("/api/v1/auth/me", json=prof, headers=h)
        return h, r["data"]["user_id"]

    hme, _ = reg("mealpha", {"major": "计算机科学与技术", "target_city": "成都", "target_position": "前端开发工程师", "skills": ["Vue", "TypeScript"]})
    reg("ubeta", {"major": "计算机科学与技术", "target_city": "成都", "target_position": "前端开发工程师", "skills": ["Vue", "React"]})
    reg("ugamma", {"major": "英语", "target_city": "北京", "target_position": "运营", "skills": ["文案"]})

    rec = tc.get("/api/v1/portal/recommended-users", headers=hme).json()
    top = rec["data"][0] if rec.get("data") else {}
    ck("混合推荐: top=ubeta", top.get("username") == "ubeta", f"top={top.get('username')} score={top.get('score')}")
    ck("混合推荐: 含 vector_sim", "vector_sim" in top, str(top.get("vector_sim")))

    # 端点拦截内网
    cb = tc.post("/api/v1/portal/crawl-requests", json={"url": "http://127.0.0.1/x", "reason": "t"}, headers=hme).json()
    ck("爬取端点: 拦截内网", (cb.get("data") or {}).get("status") == "rejected", str(cb.get("data")))

    # 服务层安全URL → approved（不联网执行）
    async def _approve():
        async with async_session_factory() as s:
            return await crawl_service.create_crawl_request(s, 1, "https://www.example.com/jobs", "测试", auto_execute=False)
    r = loop.run_until_complete(_approve())
    ck("安全URL→approved", r.get("status") == "approved", str(r))

p = sum(1 for _, ok in results if ok)
print(f"\n==== {p}/{len(results)} 通过 ====")
try:
    if os.path.exists(DB): os.remove(DB)
except Exception: pass
sys.exit(0 if p == len(results) else 1)
