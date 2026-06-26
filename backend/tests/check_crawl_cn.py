import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))))
"""验证新增国内真实源是否能抓到数据（文章站免LLM；岗位站用LLM抽取）。"""
import os, asyncio
DB = os.path.join(os.path.dirname(__file__), "_cn_test.db")
if os.path.exists(DB): os.remove(DB)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB.replace(os.sep,'/')}"
os.environ["DEBUG"] = "false"

from fastapi.testclient import TestClient
from app.main import app
from app.db.database import async_session_factory
from app.models.models import DataSource
from app.collectors.scraper import run_scraper

results = []
def ck(n, c, d=""):
    results.append((n, bool(c))); print(f"[{'PASS' if c else 'FAIL'}] {n}" + (f" — {d}" if d else ""))

SOURCES = [
    ("中国政府网-最新政策", "https://www.gov.cn/zhengce/zuixin/", "static"),
    ("国家大学生就业服务平台", "https://www.ncss.cn/", "static"),
    ("教育部-新闻动态", "http://www.moe.gov.cn/jyb_xwfb/", "static"),
    ("成都人才网", "https://www.rc114.com/", "job"),
]

with TestClient(app) as tc:
    loop = asyncio.new_event_loop(); asyncio.set_event_loop(loop)

    async def one(name, url, stype):
        async with async_session_factory() as db:
            src = DataSource(name=name, url=url, scraper_type=stype, status="active")
            db.add(src); await db.commit(); await db.refresh(src)
            return await run_scraper(src, db)

    for name, url, stype in SOURCES:
        try:
            res = loop.run_until_complete(one(name, url, stype))
        except Exception as e:
            res = {"error": str(e)[:80]}
        found = res.get("found", 0)
        info = res.get("error") or res.get("via") or res.get("type") or ""
        ck(f"{name} 抓到数据", found > 0, f"found={found} {info}")

p = sum(1 for _, ok in results if ok)
print(f"\n==== {p}/{len(results)} 源可用 ====")
try:
    if os.path.exists(DB): os.remove(DB)
except Exception: pass
