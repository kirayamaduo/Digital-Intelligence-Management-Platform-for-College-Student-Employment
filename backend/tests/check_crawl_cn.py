import os as _o, sys as _s
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))))
try:
    _s.stdout.reconfigure(encoding="utf-8")
    _s.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass
"""验证默认国内数据源：每个源都能通过对应适配器获得数据。"""

import asyncio
import os

DB = os.path.join(os.path.dirname(__file__), "_cn_test.db")
if os.path.exists(DB):
    os.remove(DB)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB.replace(os.sep, '/')}"
os.environ["DEBUG"] = "false"

from fastapi.testclient import TestClient

from app.main import app
from app.db.database import async_session_factory
from app.models.models import DataSource
from app.collectors.scraper import run_scraper

results = []


def ck(name, condition, detail=""):
    ok = bool(condition)
    results.append((name, ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))


DOMESTIC_SOURCES = [
    ("中国政府网-政策", "https://www.gov.cn/zhengce/", "static"),
    ("教育部-新闻动态", "http://www.moe.gov.cn/jyb_xwfb/", "static"),
    ("教育部-通知公告", "http://www.moe.gov.cn/jyb_xxgk/s5743/s5745/", "static"),
    ("科技部-通知公告", "https://www.most.gov.cn/tztg/", "static"),
    ("国家统计局-最新发布RSS", "https://www.stats.gov.cn/sj/zxfb/rss.xml", "rss"),
    ("中国教育考试网-公告", "https://www.neea.edu.cn/html1/category/1508/151-1.htm", "static"),
    ("学信网-就业资讯", "https://www.chsi.com.cn/jyzx/", "static"),
    ("国家大学生就业服务平台", "https://www.ncss.cn/", "static"),
    ("研招网-考研资讯", "https://yz.chsi.com.cn/kyzx/jyxd/", "static"),
    ("四川省教育厅", "https://edu.sc.gov.cn/", "static"),
    ("四川省人社厅", "https://rst.sc.gov.cn/", "static"),
    ("北京市人社局-通知公告", "https://rsj.beijing.gov.cn/xxgk/tzgg/", "static"),
    ("广东省教育厅-公示公告", "https://edu.gd.gov.cn/zwgknew/gsgg/", "static"),
    ("重庆市人社局-通知公告", "https://rlsbj.cq.gov.cn/zwxx_182/tzgg/", "static"),
    ("清华大学就业网", "https://career.tsinghua.edu.cn/", "static"),
    ("四川大学就业网", "https://jy.scu.edu.cn/", "static"),
    ("华中科技大学就业网", "https://job.hust.edu.cn/", "static"),
]


with TestClient(app):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    async def one(name, url, stype):
        async with async_session_factory() as db:
            src = DataSource(name=name, url=url, scraper_type=stype, status="active")
            db.add(src)
            await db.commit()
            await db.refresh(src)
            return await run_scraper(src, db)

    for name, url, stype in DOMESTIC_SOURCES:
        try:
            res = loop.run_until_complete(one(name, url, stype))
        except Exception as e:
            res = {"error": str(e)[:120], "found": 0, "inserted": 0}
        found = res.get("found", 0)
        inserted = res.get("inserted", 0)
        detail = res.get("error") or f"type={res.get('type')} found={found} inserted={inserted}"
        ck(f"{name} 可获取数据", found > 0 and inserted > 0, detail)

p = sum(1 for _, ok in results if ok)
print(f"\n==== {p}/{len(results)} 国内源通过 ====")
try:
    if os.path.exists(DB):
        os.remove(DB)
except Exception:
    pass
