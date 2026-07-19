import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))))
"""端到端联调脚本（自包含，不触碰真实 MySQL）。

- 使用临时 SQLite 库（DATABASE_URL 覆盖）
- 通过 FastAPI TestClient 在进程内驱动真实 ASGI 应用 + 真实 WebSocket
- 流程：注册A/B → 画像(含技能) → 资讯 → 问数 → 群聊(WS) → 单聊(WS) → 推荐
不依赖外部 LLM（避开 @数字员工 / agent talk 等需要密钥的路径）。
"""
import os
import sys
import asyncio

DB_FILE = os.path.join(os.path.dirname(__file__), "_it_test.db")
if os.path.exists(DB_FILE):
    os.remove(DB_FILE)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB_FILE.replace(os.sep, '/')}"
os.environ.setdefault("DEBUG", "true")
os.environ.setdefault(
    "SECRET_KEY",
    "integration-only-key-0123456789abcdef0123456789abcdef",
)
os.environ.setdefault("SMTP_USER", "integration@example.invalid")
os.environ.setdefault("SMTP_PASSWORD", "integration-only-not-a-real-password")

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.db.database import async_session_factory  # noqa: E402
from app.models.models import DwdJobPost, DwdCareerArticles, Agent  # noqa: E402
from app.services import email_service  # noqa: E402
from datetime import date  # noqa: E402

results = []
def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


async def seed():
    async with async_session_factory() as s:
        s.add_all([
            DwdJobPost(title="前端开发工程师", company="字节跳动", city="成都", category="前端",
                       salary_min=15, salary_max=25, education="本科", experience="应届", source="BOSS直聘", publish_date=date.today()),
            DwdJobPost(title="数据分析师", company="美团", city="成都", category="数据",
                       salary_min=12, salary_max=20, education="本科", experience="应届", source="美团", publish_date=date.today()),
            DwdJobPost(title="Java后端", company="腾讯", city="深圳", category="后端",
                       salary_min=18, salary_max=30, education="本科", experience="1年", source="腾讯", publish_date=date.today()),
            DwdCareerArticles(title="成都2026高校毕业生就业补贴指南", summary="符合条件可申领一次性求职补贴。",
                              source="成都市人社局", tags=["成都", "补贴"], publish_date=date.today()),
        ])
        s.add(Agent(name="就业数据分析员", role_type="data_analyst",
                    system_prompt="你是就业数据分析员", skills=["query_career_data"], status="active"))
        await s.commit()


def main():
    with TestClient(app) as c:
        # 0. 播种数据（应用 lifespan 已建表）
        asyncio.run(seed())

        # 1. 注册 A
        code_a = email_service.generate_and_store("geoff@test.com", purpose="register")
        ra = c.post("/api/v1/auth/register", json={"username": "geoff", "email": "geoff@test.com", "password": "secret123", "nickname": "林晓", "code": code_a}).json()
        check("注册用户A", ra.get("code") == 200 and ra["data"].get("access_token"), ra.get("message"))
        tokA = ra["data"]["access_token"]; hA = {"Authorization": f"Bearer {tokA}"}
        uidA = ra["data"]["user_id"]

        # 2. 画像（含技能）
        up = c.put("/api/v1/auth/me", json={"major": "计算机科学与技术", "target_city": "成都", "target_position": "前端开发工程师", "current_stage": "应届 · 求职中", "skills": ["Vue", "TypeScript"]}, headers=hA).json()
        check("更新画像+技能", up.get("code") == 200, up.get("message"))
        me = c.get("/api/v1/auth/me", headers=hA).json()
        check("读取画像技能字段", me["data"].get("skills") == ["Vue", "TypeScript"], str(me["data"].get("skills")))

        # 3. 注册 B（相似画像）
        code_b = email_service.generate_and_store("amy@test.com", purpose="register")
        rb = c.post("/api/v1/auth/register", json={"username": "amy", "email": "amy@test.com", "password": "secret123", "nickname": "陈同学", "code": code_b}).json()
        tokB = rb["data"]["access_token"]; hB = {"Authorization": f"Bearer {tokB}"}
        uidB = rb["data"]["user_id"]
        c.put("/api/v1/auth/me", json={"major": "计算机科学与技术", "target_city": "成都", "target_position": "前端开发工程师", "skills": ["Vue", "React"]}, headers=hB)
        check("注册用户B", rb.get("code") == 200, rb.get("message"))

        # 4. 资讯
        ov = c.get("/api/v1/portal/overview", headers=hA).json()
        check("门户概览", ov["data"]["total_jobs"] == 3 and ov["data"]["total_articles"] == 1, str(ov["data"]))
        jobs = c.get("/api/v1/portal/jobs", params={"city": "成都"}, headers=hA).json()
        check("岗位浏览(按城市)", jobs["data"]["total"] == 2, f"total={jobs['data']['total']}")
        arts = c.get("/api/v1/portal/articles", params={"keyword": "补贴"}, headers=hA).json()
        check("资讯浏览(关键词)", arts["data"]["total"] == 1, f"total={arts['data']['total']}")

        # 5. 智能问数
        q = c.post("/api/v1/query", json={"question": "成都地区岗位的地域分布如何？"}, headers=hA).json()
        ok_q = q.get("code") == 200 and q["data"].get("chart_type") == "bar" and len(q["data"].get("rows", [])) > 0
        check("智能问数(城市分布)", ok_q, f"sql={q['data'].get('generated_sql','')[:40]}...")
        logs = c.get("/api/v1/query/my-logs", headers=hA).json()
        check("我的问数历史", logs["data"]["total"] >= 1, f"total={logs['data']['total']}")

        # 6. 群聊：A 建群 → B 加入 → WS 收发 → 历史
        room = c.post("/api/v1/portal/rooms", json={"name": "成都前端求职群", "description": "同城交流", "tags": ["成都", "前端"]}, headers=hA).json()
        rid = room["data"]["id"]
        check("用户建群", rid is not None)
        rooms_b = c.get("/api/v1/chat/rooms", headers=hB).json()
        check("群在公共列表可见", any(r["id"] == rid for r in rooms_b["data"]))
        jn = c.post(f"/api/v1/chat/rooms/{rid}/join", headers=hB).json()
        check("B 加入群", jn.get("code") == 200, jn.get("message"))
        # WS 群聊
        try:
            with c.websocket_connect(f"/ws/chat/{rid}") as ws:
                ws.send_json({"type": "auth", "token": tokA})
                _sys = ws.receive_json()  # 系统“加入”广播
                ws.send_json({"type": "message", "content": "大家好，有成都前端机会吗"})
                got = None
                for _ in range(4):
                    m = ws.receive_json()
                    if m.get("type") == "message":
                        got = m; break
                check("群聊 WS 收发", got and got.get("content", "").startswith("大家好"), str(got and got.get("content")))
        except Exception as e:
            check("群聊 WS 收发", False, repr(e))
        hist = c.get(f"/api/v1/chat/rooms/{rid}/messages", headers=hA).json()
        check("群聊消息落库", any("大家好" in m["content"] for m in hist["data"]["items"]))

        # 7. 单聊：先成为好友，再 A → B
        fr = c.post("/api/v1/friends/request", json={"user_id": uidB}, headers=hA).json()
        frid = fr["data"]["id"]
        c.post(f"/api/v1/friends/{frid}/accept", headers=hB)
        d = c.post(f"/api/v1/portal/direct/{uidB}", headers=hA).json()
        drid = d["data"]["id"]
        check("发起单聊(get-or-create)", drid is not None and d["data"]["peer_name"] == "陈同学", str(d.get("data")))
        d2 = c.post(f"/api/v1/portal/direct/{uidB}", headers=hA).json()
        check("单聊幂等(同一房间)", d2["data"]["id"] == drid, f"{drid} vs {d2['data']['id']}")
        dlist = c.get("/api/v1/portal/direct", headers=hA).json()
        check("单聊列表", any(x["id"] == drid for x in dlist["data"]))
        check("单聊不在公共群列表", all(r["id"] != drid for r in c.get("/api/v1/chat/rooms", headers=hA).json()["data"]))
        try:
            with c.websocket_connect(f"/ws/chat/{drid}") as ws:
                ws.send_json({"type": "auth", "token": tokA})
                ws.send_json({"type": "message", "content": "你好，想请教内推"})
                got = None
                for _ in range(4):
                    m = ws.receive_json()
                    if m.get("type") == "message":
                        got = m; break
                check("单聊 WS 收发", got and "内推" in got.get("content", ""), str(got and got.get("content")))
        except Exception as e:
            check("单聊 WS 收发", False, repr(e))

        # 8. 推荐
        ru = c.get("/api/v1/portal/recommended-users", headers=hA).json()
        top = ru["data"][0] if ru["data"] else {}
        check("相似同学推荐", top.get("id") == uidB and top.get("score", 0) >= 6, f"top={top.get('nickname')} score={top.get('score')}")
        rr = c.get("/api/v1/chat/recommended", headers=hB).json()
        check("讨论组推荐(不含单聊)", all(x["id"] != drid for x in rr.get("data", [])), f"count={len(rr.get('data', []))}")

    # 汇总
    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\n==== 联调结果：{passed}/{len(results)} 通过 ====")
    failed = [n for n, ok, _ in results if not ok]
    if failed:
        print("FAILED:", ", ".join(failed))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    code = main()
    try:
        if os.path.exists(DB_FILE):
            os.remove(DB_FILE)
    except Exception:
        pass
    sys.exit(code)
