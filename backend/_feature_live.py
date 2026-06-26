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
        s.add_all([
            Agent(name="就业数据分析员", role_type="data_analyst", system_prompt="你是就业数据分析员，用 query_career_data 查真实数据后作答。", skills=["query_career_data"], model="deepseek-chat", temperature=0.5, status="active"),
            Agent(name="职业规划师", role_type="career_planner", system_prompt="你是职业规划师，给出务实的求职建议。", skills=[], model="deepseek-chat", temperature=0.6, status="active"),
        ])
        await s.commit()


with TestClient(app) as tc:
    loop = asyncio.get_event_loop()
    loop.run_until_complete(seed())
    r = tc.post("/api/v1/auth/register", json={"username": "liveu", "email": "l@t.com", "password": "secret123", "nickname": "测试"}).json()
    uid = r["data"]["user_id"]

    async def agents():
        async with async_session_factory() as s:
            from sqlalchemy import select
            return (await s.execute(select(Agent))).scalars().all()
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
