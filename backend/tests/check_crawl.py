import os as _o, sys as _s
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))))
try:
    _s.stdout.reconfigure(encoding="utf-8")
    _s.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass
"""验证按需爬虫：真实公开源入库 + 反爬站如实失败。"""

import asyncio
import os

DB = os.path.join(os.path.dirname(__file__), "_crawl_test.db")
if os.path.exists(DB):
    os.remove(DB)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB.replace(os.sep, '/')}"
os.environ["DEBUG"] = "false"
os.environ.pop("DEEPSEEK_API_KEY", None)
os.environ.pop("KIMI_API_KEY", None)

from sqlalchemy import func, select
from fastapi.testclient import TestClient

from app.main import app
from app.db.database import async_session_factory
from app.models.models import DwdCareerArticles, DwdJobPost
from app.services import crawl_service

results = []


def ck(name, condition, detail=""):
    ok = bool(condition)
    results.append((name, ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))


with TestClient(app) as tc:
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    r = tc.post(
        "/api/v1/auth/register",
        json={"username": "crawler", "email": "c@c.com", "password": "secret123", "nickname": "x"},
    ).json()
    uid = r["data"]["user_id"]

    async def run(url):
        async with async_session_factory() as db:
            res = await crawl_service.create_crawl_request(db, uid, url, "测试", auto_execute=True)
            jobs = await db.scalar(select(func.count(DwdJobPost.id)))
            articles = await db.scalar(select(func.count(DwdCareerArticles.id)))
            return res, jobs or 0, articles or 0

    res1, total1, article1 = loop.run_until_complete(run("https://remoteok.com/remote-dev-jobs"))
    ck("RemoteOK 实时抓取入库", res1.get("status") == "done" and total1 > 0, f"{res1.get('status')} | jobs={total1}")

    res_wwr, total_wwr, _ = loop.run_until_complete(run("https://weworkremotely.com/remote-jobs.rss"))
    ck("We Work Remotely RSS 抓取入库", res_wwr.get("status") == "done" and total_wwr > total1, f"{total1}->{total_wwr}")

    res_py, total_py, _ = loop.run_until_complete(run("https://www.python.org/jobs/"))
    ck("Python.org Jobs 静态列表抓取入库", res_py.get("status") == "done" and total_py > total_wwr, f"{total_wwr}->{total_py}")

    res_hn, total_hn, _ = loop.run_until_complete(run("https://hn.algolia.com/api/v1/search_by_date?tags=story&query=Who%20is%20hiring%3F&hitsPerPage=30"))
    ck("Hacker News Algolia API 抓取入库", res_hn.get("status") == "done" and total_hn > total_py, f"{total_py}->{total_hn}")

    res_arxiv, _, article_arxiv = loop.run_until_complete(run("https://export.arxiv.org/api/query?search_query=cat:cs.AI&start=0&max_results=5&sortBy=submittedDate&sortOrder=descending"))
    ck("arXiv API 文章抓取入库", res_arxiv.get("status") == "done" and article_arxiv > article1, f"{article1}->{article_arxiv}")

    res2, total2, _ = loop.run_until_complete(run("https://www.zhipin.com/web/geek/job?query=前端&city=101270100"))
    blocked = res2.get("status") in ("failed", "rejected")
    ck("Boss 直聘识别为反爬/不可采集", blocked, f"{res2.get('status')} | {res2.get('reason') or res2.get('summary') or res2.get('error')}")
    ck("Boss 未编造数据", total2 == total_hn, f"{total_hn}->{total2}")

p = sum(1 for _, ok in results if ok)
print(f"\n==== {p}/{len(results)} 通过 ====")
try:
    if os.path.exists(DB):
        os.remove(DB)
except Exception:
    pass
