import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))))
"""验证爬虫：RemoteOK 实时真实抓取 + Boss直聘 反爬识别（如实反馈，不编造）。"""
import os, asyncio
DB = os.path.join(os.path.dirname(__file__), "_crawl_test.db")
if os.path.exists(DB): os.remove(DB)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB.replace(os.sep,'/')}"
os.environ["DEBUG"] = "false"
os.environ.pop("DEEPSEEK_API_KEY", None); os.environ.pop("KIMI_API_KEY", None)

from sqlalchemy import select, func
from fastapi.testclient import TestClient
from app.main import app
from app.db.database import async_session_factory
from app.models.models import DwdJobPost
from app.services import crawl_service

results = []
def ck(n, c, d=""):
    results.append((n, bool(c))); print(f"[{'PASS' if c else 'FAIL'}] {n}" + (f" — {d}" if d else ""))

with TestClient(app) as tc:
    loop = asyncio.new_event_loop(); asyncio.set_event_loop(loop)
    r = tc.post("/api/v1/auth/register", json={"username": "crawler", "email": "c@c.com", "password": "secret123", "nickname": "x"}).json()
    uid = r["data"]["user_id"]

    async def run(url):
        async with async_session_factory() as db:
            res = await crawl_service.create_crawl_request(db, uid, url, "测试", auto_execute=True)
            total = await db.scalar(select(func.count(DwdJobPost.id)))
            return res, total

    # 1. RemoteOK 真实实时抓取
    res1, total1 = loop.run_until_complete(run("https://remoteok.com/remote-dev-jobs"))
    ck("RemoteOK 实时抓取入库", res1.get("status") == "done" and total1 > 0, f"{res1.get('status')} | {res1.get('summary','')[:80]} | 库内{total1}")

    # 2. Boss直聘 反爬识别（如实失败，不造数据）
    res2, total2 = loop.run_until_complete(run("https://www.zhipin.com/web/geek/job?query=前端&city=101270100"))
    blocked = res2.get("status") in ("failed", "rejected")
    ck("Boss直聘 识别为反爬/不可采集", blocked, f"{res2.get('status')} | {res2.get('reason') or res2.get('summary') or res2.get('error')}")
    ck("Boss 未编造数据（库存未增）", total2 == total1, f"{total1} -> {total2}")

p = sum(1 for _, ok in results if ok)
print(f"\n==== {p}/{len(results)} 通过 ====")
try:
    if os.path.exists(DB): os.remove(DB)
except Exception: pass
