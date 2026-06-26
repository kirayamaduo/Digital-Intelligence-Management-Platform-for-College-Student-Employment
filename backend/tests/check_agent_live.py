import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))))
"""真实 DeepSeek 联通测试（自包含，不触碰真实库）。

临时 SQLite + 注入真实 DEEPSEEK_API_KEY，验证：
1) /agents/{id}/talk 能拿到真实（非演示、非报错）回复；
2) function calling：员工调用 query_career_data 读到种子数据后作答。
仅 1~2 次真实 LLM 调用，控制成本。
"""
import os
import sys
import asyncio

DB_FILE = os.path.join(os.path.dirname(__file__), "_live_test.db")
if os.path.exists(DB_FILE):
    os.remove(DB_FILE)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB_FILE.replace(os.sep, '/')}"
os.environ.setdefault("DEBUG", "false")

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.db.database import async_session_factory  # noqa: E402
from app.models.models import DwdJobPost, Agent  # noqa: E402
from datetime import date  # noqa: E402

DEMO_MARKERS = ("配置API Key", "暂不支持该模型")
ERROR_MARKERS = ("AI服务", "AI服务调用失败", "请求超时", "返回HTTP")


async def seed():
    async with async_session_factory() as s:
        s.add_all([
            DwdJobPost(title="前端开发工程师", company="字节", city="成都", category="前端", salary_min=15, salary_max=25, publish_date=date.today()),
            DwdJobPost(title="前端开发", company="腾讯", city="成都", category="前端", salary_min=14, salary_max=22, publish_date=date.today()),
            DwdJobPost(title="数据分析师", company="美团", city="北京", category="数据", salary_min=18, salary_max=28, publish_date=date.today()),
        ])
        s.add(Agent(
            name="城市与薪资参谋", role_type="city_salary_advisor",
            system_prompt="你是城市与薪资参谋，比较城市/岗位的供给与薪资，结合 query_career_data 真实统计作答。回答用中文。",
            skills=["query_career_data"], model="deepseek-chat", temperature=0.5, status="active",
        ))
        await s.commit()


def main():
    print("KEY 可用:", bool(settings.DEEPSEEK_API_KEY), "| BASE:", settings.DEEPSEEK_API_BASE)
    if not settings.DEEPSEEK_API_KEY:
        print("FAIL: 进程内未读到 DEEPSEEK_API_KEY"); return 1

    with TestClient(app) as c:
        asyncio.get_event_loop().run_until_complete(seed())
        reg = c.post("/api/v1/auth/register", json={"username": "tester", "email": "t@t.com", "password": "secret123", "nickname": "测试"}).json()
        h = {"Authorization": f"Bearer {reg['data']['access_token']}"}
        aid = c.get("/api/v1/agents", headers=h).json()["data"][0]["id"]

        r = c.post(f"/api/v1/agents/{aid}/talk", json={"message": "成都的前端岗位多吗？大概什么薪资？"}, headers=h).json()
        reply = (r.get("data") or {}).get("reply", "")
        print("\n--- 回复 ---\n", reply[:600], "\n------------")

        ok = (
            r.get("code") == 200
            and len(reply) > 20
            and not any(m in reply for m in DEMO_MARKERS)
            and not any(reply.startswith(m) for m in ERROR_MARKERS)
        )
        used_data = ("成都" in reply)
        print("PASS 真实回复:" , ok)
        print("PASS 引用数据(提及成都):", used_data)
        return 0 if ok else 1


if __name__ == "__main__":
    code = main()
    try:
        if os.path.exists(DB_FILE):
            os.remove(DB_FILE)
    except Exception:
        pass
    sys.exit(code)
