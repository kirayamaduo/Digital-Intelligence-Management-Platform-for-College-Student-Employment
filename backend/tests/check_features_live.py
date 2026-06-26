import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))))
"""真实 DeepSeek 联调：多 agent 协作综合 + 受控爬取执行（临时库，注入 key）。"""
import os, sys, asyncio
DB = os.path.join(os.path.dirname(__file__), "_featlive.db")
if os.path.exists(DB):
    os.remove(DB)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB.replace(os.sep,'/')}"
os.environ.setdefault("DEBUG", "false")

from fastapi.testclient import TestClient
from app.main import app
from app.core.config import settings
from app.db.database import async_session_factory
from app.models.models import Agent, DwdJobPost
from app.ai import multi_agent
from app.services import crawl_service
from datetime import date

results = []
def ck(n, c, d=""):
    results.append((n, bool(c))); print(f"[{'PASS' if c else 'FAIL'}] {n}" + (f" — {d}" if d else ""))

print("KEY:", bool(settings.DEEPSEEK_API_KEY))
if not settings.DEEPSEEK_API_KEY:
    print("FAIL: 进程内无 DEEPSEEK_API_KEY"); sys.exit(1)


async def seed():
    async with async_session_factory() as s:
        s.add_all([
            DwdJobPost(title="前端开发工程师", company="字节", city="成都", category="前端", salary_min=15, salary_max=25, publish_date=date.today()),
            DwdJobPost(title="前端开发", company="腾讯", city="成都", category="前端", salary_min=14, salary_max=22, publish_date=date.today()),
        ])
        # 数字员工由启动自愈 ensure_default_agents 自动补齐，无需重复 seed
        await s.commit()


with TestClient(app) as tc:
    loop = asyncio.get_event_loop()
    loop.run_until_complete(seed())
    r = tc.post("/api/v1/auth/register", json={"username": "liveu", "email": "l@t.com", "password": "secret123", "nickname": "测试"}).json()
    uid = r["data"]["user_id"]

    async def agents():
        async with async_session_factory() as s:
            from sqlalchemy import select
            rows = (await s.execute(select(Agent).where(Agent.name.in_(["就业数据分析员", "职业规划师"])))).scalars().all()
            # 去重取两个不同名
            seen, picks = set(), []
            for a in rows:
                if a.name not in seen:
                    seen.add(a.name); picks.append(a)
            return picks[:2]
    ags = loop.run_until_complete(agents())

    # 多 agent 协作 + 综合
    res = loop.run_until_complete(multi_agent.collaborate(ags, uid, "成都前端岗位多吗？给点求职建议", room_id=None, origin="agent"))
    ck("多agent: 两条回复", len(res["replies"]) == 2, f"{[n for n,_ in res['replies']]}")
    syn = res.get("synthesis") or ""
    print("\n--- 协调员综合 ---\n", syn[:400], "\n---")
    ck("多agent: 综合非空", len(syn) > 20)

    # 受控爬取执行（公网安全站点，验证管线无异常）
    async def crawl():
        async with async_session_factory() as s:
            return await crawl_service.create_crawl_request(s, uid, "https://example.com/", "联调测试", origin="api", auto_execute=True)
    cr = loop.run_until_complete(crawl())
    ck("受控爬取: 执行完成(done)", cr.get("status") == "done", str(cr))

p = sum(1 for _, ok in results if ok)
print(f"\n==== {p}/{len(results)} 通过 ====")
try:
    if os.path.exists(DB): os.remove(DB)
except Exception: pass
sys.exit(0 if p == len(results) else 1)
