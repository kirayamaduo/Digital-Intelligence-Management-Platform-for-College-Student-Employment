import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))))
"""现场演示：混合推荐 + 多agent协作 + 资料查询员按需爬取（真实 DeepSeek + 真实抓取）。"""
import os, sys, asyncio
DB = os.path.join(os.path.dirname(__file__), "_demo.db")
if os.path.exists(DB):
    os.remove(DB)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB.replace(os.sep,'/')}"
os.environ.setdefault("DEBUG", "false")

from sqlalchemy import select, func
from fastapi.testclient import TestClient
from app.main import app
from app.core.config import settings
from app.db.database import async_session_factory
from app.models.models import Agent, DwdJobPost, CrawlRequest
from app.ai import multi_agent, vector_store
from app.ai.agent_memory_service import agent_memory_service
from app.ai.request_context import set_request_context
from datetime import date

def hr(t): print("\n" + "=" * 60 + f"\n  {t}\n" + "=" * 60)

print("DeepSeek Key:", bool(settings.DEEPSEEK_API_KEY))


async def seed():
    async with async_session_factory() as s:
        s.add_all([
            DwdJobPost(title="前端开发工程师", company="字节跳动", city="成都", category="前端", salary_min=15, salary_max=25, education="本科", experience="应届", publish_date=date.today()),
            DwdJobPost(title="前端开发", company="腾讯", city="成都", category="前端", salary_min=14, salary_max=22, education="本科", experience="1-3年", publish_date=date.today()),
            DwdJobPost(title="数据分析师", company="美团", city="北京", category="数据", salary_min=18, salary_max=28, education="硕士", experience="应届", publish_date=date.today()),
        ])
        s.add_all([
            Agent(name="就业数据分析员", role_type="data_analyst", system_prompt="你是就业数据分析员，先用 query_career_data 查真实数据再作答，用数据说话。", skills=["query_career_data"], model="deepseek-chat", temperature=0.5, status="active"),
            Agent(name="职业规划师", role_type="career_planner", system_prompt="你是职业规划师，结合岗位现状给出务实、可执行的求职/能力提升建议。", skills=[], model="deepseek-chat", temperature=0.6, status="active"),
            Agent(name="资料查询员", role_type="data_fetcher", system_prompt="你是资料查询员。当用户给出网址并希望采集时，调用 request_site_crawl 受控抓取（平台自动安全审核）。完成后用中文简要汇报结果。", skills=["request_site_crawl", "query_career_data"], model="deepseek-chat", temperature=0.4, status="active"),
        ])
        await s.commit()


def reg(tc, u, prof):
    r = tc.post("/api/v1/auth/register", json={"username": u, "email": f"{u}@d.com", "password": "secret123", "nickname": prof.get("nickname", u)}).json()
    h = {"Authorization": f"Bearer {r['data']['access_token']}"}
    tc.put("/api/v1/auth/me", json=prof, headers=h)
    return h, r["data"]["user_id"]


loop = asyncio.new_event_loop()
asyncio.set_event_loop(loop)

with TestClient(app) as tc:
    loop.run_until_complete(seed())

    # ---------- 1. 混合推荐 ----------
    hr("1) 混合推荐（规则 0.6 + 向量语义 0.4）")
    hme, _ = reg(tc, "linxiao", {"nickname": "林晓", "major": "计算机科学与技术", "target_city": "成都", "target_position": "前端开发工程师", "skills": ["Vue", "TypeScript", "数据可视化"]})
    reg(tc, "chentongxue", {"nickname": "陈同学", "major": "软件工程", "target_city": "成都", "target_position": "前端开发工程师", "skills": ["Vue", "React"]})
    reg(tc, "litongxue", {"nickname": "李同学", "major": "计算机科学与技术", "target_city": "成都", "target_position": "Web前端", "skills": ["JavaScript"]})
    reg(tc, "zhaotongxue", {"nickname": "赵同学", "major": "英语", "target_city": "北京", "target_position": "运营", "skills": ["文案"]})
    rec = tc.get("/api/v1/portal/recommended-users", headers=hme).json()["data"]
    print(f"为「林晓（计算机·成都·前端·Vue/TS）」推荐：\n")
    for u in rec:
        print(f"  {u['nickname']:<6} 综合分 {u['score']:>3} | 规则 {u['rule_score']} 向量 {u['vector_sim']:<5} | {u['reason']}")

    # ---------- 2. 多 agent 协作 ----------
    hr("2) 多 agent 协作：同时 @就业数据分析员 @职业规划师")
    async def get_two():
        async with async_session_factory() as s:
            rows = (await s.execute(select(Agent).where(Agent.name.in_(["就业数据分析员", "职业规划师"])))).scalars().all()
            return rows
    two = loop.run_until_complete(get_two())
    res = loop.run_until_complete(multi_agent.collaborate(two, 1, "成都的前端岗位多吗？作为应届生我该怎么准备？", room_id=None, origin="chat"))
    for name, reply in res["replies"]:
        print(f"\n—— {name} ——\n{reply.strip()[:420]}")
    print(f"\n—— 协调员·综合 ——\n{(res.get('synthesis') or '').strip()[:600]}")

    # ---------- 3. 资料查询员按需爬取（真实抓取 V2EX 酷工作）----------
    hr("3) 资料查询员按需爬取：@资料查询员 采集 V2EX 招聘")
    async def fetch_agent():
        async with async_session_factory() as s:
            return (await s.execute(select(Agent).where(Agent.name == "资料查询员"))).scalar_one()
    agent = loop.run_until_complete(fetch_agent())

    async def talk():
        set_request_context(1, None, "chat")
        async with async_session_factory() as s:
            return await agent_memory_service.chat_with_agent(
                db=s, agent=agent, user_id=1,
                message="请帮我采集这个招聘网站的最新岗位：https://www.v2ex.com/go/jobs",
                room_id=None, provider="deepseek",
            )
    reply = loop.run_until_complete(talk())
    print(f"\n—— 资料查询员 ——\n{reply.strip()[:500]}")

    async def show_result():
        async with async_session_factory() as s:
            reqs = (await s.execute(select(CrawlRequest).order_by(CrawlRequest.id.desc()))).scalars().all()
            total_jobs = await s.scalar(select(func.count(DwdJobPost.id)))
            crawled = (await s.execute(select(DwdJobPost).where(DwdJobPost.source.like("用户申请-%")).limit(5))).scalars().all()
            hits = await vector_store.search(s, "job", "招聘 工程师", top_k=3)
            return reqs, total_jobs, crawled, hits
    reqs, total_jobs, crawled, hits = loop.run_until_complete(show_result())
    print("\n爬取申请记录：")
    for r in reqs:
        print(f"  #{r.id} [{r.status}] risk={r.risk_level} {r.url}\n     {r.result_summary or r.risk_note}")
    print(f"\n库内岗位总数：{total_jobs}（含本次爬取入库）")
    if crawled:
        print("本次爬取入库样例：")
        for j in crawled:
            print(f"  · {j.title[:48]} | {j.city} | {j.source}")
    print(f"\n向量检索「招聘 工程师」Top命中 job_id：{[(i, round(s,3)) for i,s in hits]}")

print("\n演示结束。")
try:
    if os.path.exists(DB): os.remove(DB)
except Exception: pass
