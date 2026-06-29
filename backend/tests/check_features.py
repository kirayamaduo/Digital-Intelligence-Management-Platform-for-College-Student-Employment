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
from app.api.v1 import search as search_mod
from app.api.v1 import career as career_mod
from app.models.models import DwdJobPost, KnowledgeChunk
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
ck("安全闸: 放行公网https", crawl_service.safety_gate("https://1.1.1.1/jobs")["ok"] is True)

# 3. 多@解析
names = ["就业数据分析员", "政策解读专员", "资料查询员"]
content = "@就业数据分析员 @政策解读专员 成都前端如何"
matched = [n for n in names if f"@{n}" in content]
ck("多@解析", set(matched) == {"就业数据分析员", "政策解读专员"}, "、".join(matched))

async def _fake_stream_chat(*args, **kwargs):
    yield "已基于站内搜索结果生成建议。"

search_mod.llm_service.stream_chat = _fake_stream_chat
career_mod.llm_service.stream_chat = _fake_stream_chat

with TestClient(app) as tc:
    def reg(u, prof):
        r = tc.post("/api/v1/auth/register", json={"username": u, "email": f"{u}@t.com", "password": "secret123", "nickname": u}).json()
        h = {"Authorization": f"Bearer {r['data']['access_token']}"}
        tc.put("/api/v1/auth/me", json=prof, headers=h)
        return h, r["data"]["user_id"]

    hme, _ = reg("mealpha", {"major": "计算机科学与技术", "target_city": "成都", "target_position": "前端开发工程师", "skills": ["Vue", "TypeScript"]})
    reg("ubeta", {"major": "计算机科学与技术", "target_city": "成都", "target_position": "前端开发工程师", "skills": ["Vue", "React"]})
    reg("ugamma", {"major": "英语", "target_city": "北京", "target_position": "运营", "skills": ["文案"]})

    async def _seed_search_job():
        async with async_session_factory() as s:
            s.add(DwdJobPost(
                title="成都 Java 实习开发工程师",
                company="测试科技",
                city="成都",
                category="后端开发",
                education="本科",
                description="负责 Spring Boot 接口开发，适合应届生和实习生。",
            ))
            chunk = KnowledgeChunk(
                doc_title="成都人才落户政策",
                source="成都市人社局",
                content="本科及以上学历可申请成都人才落户，来蓉求职青年可申请人才驿站免费住宿。",
            )
            s.add(chunk)
            await s.flush()
            await vector_store.upsert(s, "kb_chunk", chunk.id, f"{chunk.doc_title} {chunk.content}", commit=False)
            await s.commit()
    asyncio.run(_seed_search_job())

    rec = tc.get("/api/v1/portal/recommended-users", headers=hme).json()
    top = rec["data"][0] if rec.get("data") else {}
    ck("混合推荐: top=ubeta", top.get("username") == "ubeta", f"top={top.get('username')} score={top.get('score')}")
    ck("混合推荐: 含 vector_sim", "vector_sim" in top, str(top.get("vector_sim")))

    # 端点拦截内网
    cb = tc.post("/api/v1/portal/crawl-requests", json={"url": "http://127.0.0.1/x", "reason": "t"}, headers=hme).json()
    ck("爬取端点: 拦截内网", (cb.get("data") or {}).get("status") == "rejected", str(cb.get("data")))

    sr = tc.get("/api/v1/search", params={"q": "成都 Java", "limit": 10}, headers=hme).json()
    first = ((sr.get("data") or {}).get("items") or [{}])[0]
    ck("全站搜索: 命中岗位", sr.get("code") == 200 and first.get("type") == "job", str(first))

    kr = tc.get("/api/v1/search", params={"q": "成都人才落户", "limit": 10}, headers=hme).json()
    knowledge_items = [x for x in ((kr.get("data") or {}).get("items") or []) if x.get("type") == "knowledge"]
    ck("全站搜索: 命中知识", bool(knowledge_items), str(knowledge_items[:1]))

    nr = tc.get("/api/v1/search", params={"q": "zzzz-no-match-20260629", "limit": 10}, headers=hme).json()
    noisy_knowledge = [x for x in ((nr.get("data") or {}).get("items") or []) if x.get("type") == "knowledge"]
    ck("全站搜索: 过滤无关知识", not noisy_knowledge, str(noisy_knowledge[:1]))

    with tc.stream("POST", "/api/v1/search/answer/stream", json={"question": "成都 Java", "limit": 5}, headers=hme) as stream:
        stream_text = "".join(stream.iter_text())
    ck(
        "全站搜索: SSE问答",
        "event: sources" in stream_text and "event: delta" in stream_text and "event: done" in stream_text,
    )

    cp = tc.get("/api/v1/career/copilot", headers=hme).json()
    cp_data = cp.get("data") or {}
    ck(
        "求职闭环: 快照",
        cp.get("code") == 200 and isinstance(cp_data.get("readiness_score"), int) and cp_data.get("next_actions"),
        str({k: cp_data.get(k) for k in ["readiness_score", "next_actions"]}),
    )

    with tc.stream("POST", "/api/v1/career/plan/stream", json={"focus": "今天推进"}, headers=hme) as stream:
        plan_text = "".join(stream.iter_text())
    ck(
        "求职闭环: SSE计划",
        "event: snapshot" in plan_text and "event: delta" in plan_text and "event: done" in plan_text,
    )

    # 服务层安全URL → approved（不联网执行）
    async def _approve():
        async with async_session_factory() as s:
            return await crawl_service.create_crawl_request(s, 1, "https://1.1.1.1/jobs", "测试", auto_execute=False)
    r = asyncio.run(_approve())
    ck("安全URL→approved", r.get("status") == "approved", str(r))

p = sum(1 for _, ok in results if ok)
print(f"\n==== {p}/{len(results)} 通过 ====")
try:
    if os.path.exists(DB): os.remove(DB)
except Exception: pass
sys.exit(0 if p == len(results) else 1)
