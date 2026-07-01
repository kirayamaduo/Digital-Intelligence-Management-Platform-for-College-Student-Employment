import os as _o, sys as _s
_s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))))
"""好友板块流程校验（自包含 SQLite，不依赖注册验证码）。

覆盖：搜索(关键词/画像筛选) → 发申请 → outgoing → 撤回 → 再申请 →
      incoming/pending-count → 接受 → 好友列表 → 备注 → 删除。
"""
import os

DB_FILE = os.path.join(os.path.dirname(__file__), "_friends_test.db")
if os.path.exists(DB_FILE):
    os.remove(DB_FILE)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB_FILE.replace(os.sep, '/')}"
os.environ["DEBUG"] = "0"

import asyncio  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.db.database import async_session_factory  # noqa: E402
from app.models.models import User, UserStatus, UserRole  # noqa: E402
from app.core.security import create_access_token, hash_password as get_password_hash  # noqa: E402

results = []
def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


async def seed_users():
    async with async_session_factory() as s:
        users = [
            User(username="zhangsan", email="z@t.com", hashed_password=get_password_hash("x"),
                 nickname="张三", major="计算机科学与技术", target_city="成都", target_position="前端开发",
                 role=UserRole.USER, status=UserStatus.ACTIVE),
            User(username="lisi", email="l@t.com", hashed_password=get_password_hash("x"),
                 nickname="李四", major="软件工程", target_city="成都", target_position="后端开发",
                 role=UserRole.USER, status=UserStatus.ACTIVE),
            User(username="wangwu", email="w@t.com", hashed_password=get_password_hash("x"),
                 nickname="王五", major="计算机科学与技术", target_city="杭州", target_position="前端开发",
                 role=UserRole.USER, status=UserStatus.ACTIVE),
        ]
        s.add_all(users)
        await s.commit()
        return [(u.id, u.username) for u in users]


def h(uid):
    return {"Authorization": f"Bearer {create_access_token({'sub': str(uid)})}"}


def main():
    with TestClient(app) as c:
        ids = asyncio.run(seed_users())
        a, b, d = ids[0][0], ids[1][0], ids[2][0]  # zhangsan / lisi / wangwu

        # 搜索：关键词
        r = c.get("/api/v1/friends/search", params={"q": "李"}, headers=h(a)).json()
        check("搜索(关键词)", r["code"] == 200 and any(u["id"] == b for u in r["data"]),
              str([u["username"] for u in r["data"]]))

        # 搜索：画像筛选（成都 + 前端）→ 命中李四? 李四是后端，不命中；应命中无(仅自己成都前端被排除)
        r = c.get("/api/v1/friends/search", params={"city": "成都", "position": "前端"}, headers=h(a)).json()
        check("搜索(画像筛选)", r["code"] == 200 and all(u["id"] != d for u in r["data"]), "杭州王五不应命中成都筛选")

        # 搜索空条件应报错
        r = c.get("/api/v1/friends/search", headers=h(a)).json()
        check("搜索(空条件拦截)", r["code"] == 400, r.get("message"))

        # A 向 B 发申请
        r = c.post("/api/v1/friends/request", json={"user_id": b}, headers=h(a)).json()
        check("发起申请", r["code"] == 200 and r["data"].get("id"), r.get("message"))
        req_id = r["data"]["id"]

        # A 的 outgoing 应含该申请
        r = c.get("/api/v1/friends/outgoing", headers=h(a)).json()
        check("我发出的申请", any(x["request_id"] == req_id and x["user"]["id"] == b for x in r["data"]))

        # A 撤回
        r = c.delete(f"/api/v1/friends/request/{req_id}", headers=h(a)).json()
        check("撤回申请", r["code"] == 200, r.get("message"))
        r = c.get("/api/v1/friends/outgoing", headers=h(a)).json()
        check("撤回后 outgoing 清空", not r["data"])

        # 重新申请 → B 的 incoming & pending-count
        r = c.post("/api/v1/friends/request", json={"user_id": b}, headers=h(a)).json()
        req_id = r["data"]["id"]
        r = c.get("/api/v1/friends/incoming", headers=h(b)).json()
        check("对方 incoming", any(x["request_id"] == req_id for x in r["data"]))
        r = c.get("/api/v1/friends/pending-count", headers=h(b)).json()
        check("pending-count", r["data"]["count"] == 1, str(r["data"]))

        # 重复申请应被拦截
        r = c.post("/api/v1/friends/request", json={"user_id": b}, headers=h(a)).json()
        check("重复申请拦截", r["code"] == 400, r.get("message"))

        # B 接受
        r = c.post(f"/api/v1/friends/{req_id}/accept", headers=h(b)).json()
        check("接受申请", r["code"] == 200, r.get("message"))

        # 双方好友列表
        ra = c.get("/api/v1/friends", headers=h(a)).json()
        rb = c.get("/api/v1/friends", headers=h(b)).json()
        check("A 好友列表含 B", any(f["id"] == b for f in ra["data"]))
        check("B 好友列表含 A", any(f["id"] == a for f in rb["data"]))

        # pending-count 归零
        r = c.get("/api/v1/friends/pending-count", headers=h(b)).json()
        check("接受后 pending-count 归零", r["data"]["count"] == 0)

        # A 给 B 设备注（A 为 from_user → from_remark）
        r = c.patch(f"/api/v1/friends/{b}/remark", json={"remark": "前端搭子"}, headers=h(a)).json()
        check("设置备注", r["code"] == 200 and r["data"]["remark"] == "前端搭子")
        ra = c.get("/api/v1/friends", headers=h(a)).json()
        check("A 视角备注生效", any(f["id"] == b and f["remark"] == "前端搭子" for f in ra["data"]))
        # B 视角不应看到 A 设置的备注（各自独立）
        rb = c.get("/api/v1/friends", headers=h(b)).json()
        check("B 视角无该备注", all(f.get("remark", "") == "" for f in rb["data"] if f["id"] == a))

        # 搜索到已是好友的关系态
        r = c.get("/api/v1/friends/search", params={"q": "李"}, headers=h(a)).json()
        check("搜索关系态=friend", any(u["id"] == b and u["relation"] == "friend" for u in r["data"]))

        # A 删除好友 B
        r = c.delete(f"/api/v1/friends/{b}", headers=h(a)).json()
        check("删除好友", r["code"] == 200, r.get("message"))
        ra = c.get("/api/v1/friends", headers=h(a)).json()
        check("删除后列表不含 B", all(f["id"] != b for f in ra["data"]))

    passed = sum(1 for _, ok in results if ok)
    print(f"\n==== 好友流程：{passed}/{len(results)} 通过 ====")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    code = main()
    try:
        if os.path.exists(DB_FILE):
            os.remove(DB_FILE)
    except Exception:
        pass
    _s.exit(code)
