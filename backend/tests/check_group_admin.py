import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))))
"""验证后台群组管理链路（临时 SQLite，不触真实库）：

- /admin/groups 列表（含成员数/消息数/公告/封禁态）
- /admin/groups/{id}/announce 系统公告持久化
- /admin/groups/{id}/members 成员查看 + 禁言/解除 + 移出
- /admin/groups/{id}/ban / unban 封禁 / 解封
- DELETE /admin/groups/{id} 解散（清空成员，保留消息）
"""
import os, asyncio
DB = os.path.join(os.path.dirname(__file__), "_group_admin_test.db")
if os.path.exists(DB):
    os.remove(DB)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB.replace(os.sep,'/')}"
os.environ.setdefault("DEBUG", "false")

from fastapi.testclient import TestClient
from app.main import app
from app.db.database import async_session_factory
from app.core.security import create_access_token
from app.models.models import User, UserRole, UserStatus, ChatRoom, ChatRoomMember, ChatMessage

results = []
def ck(n, c, d=""):
    results.append((n, bool(c))); print(f"[{'PASS' if c else 'FAIL'}] {n}" + (f" — {d}" if d else ""))


async def seed():
    async with async_session_factory() as s:
        u1 = User(username="ga_u1", email="ga1@t.com", hashed_password="x", nickname="甲",
                  role=UserRole.USER, status=UserStatus.ACTIVE, is_verified=True)
        u2 = User(username="ga_u2", email="ga2@t.com", hashed_password="x", nickname="乙",
                  role=UserRole.USER, status=UserStatus.ACTIVE, is_verified=True)
        s.add_all([u1, u2]); await s.flush()
        room = ChatRoom(name="成都Java求职群", description="测试群", tags=["成都", "Java"], is_active=True)
        s.add(room); await s.flush()
        s.add_all([
            ChatRoomMember(room_id=room.id, user_id=u1.id),
            ChatRoomMember(room_id=room.id, user_id=u2.id),
        ])
        s.add(ChatMessage(room_id=room.id, user_id=u1.id, content="大家好", message_type="text"))
        await s.commit()
        return room.id, u1.id, u2.id


with TestClient(app) as tc:
    room_id, u1, u2 = asyncio.run(seed())
    h = {"Authorization": f"Bearer {create_access_token({'sub': '9999', 'role': 'admin'})}"}

    # 1. 列表
    items = (tc.get("/api/v1/admin/groups", headers=h).json().get("data") or {}).get("items") or []
    g = next((x for x in items if x["id"] == room_id), None)
    ck("群列表: 返回目标群", g is not None)
    ck("群列表: 成员数=2", (g or {}).get("member_count") == 2, str((g or {}).get("member_count")))
    ck("群列表: 消息数>=1", (g or {}).get("message_count", 0) >= 1, str((g or {}).get("message_count")))

    # 2. 公告
    tc.post(f"/api/v1/admin/groups/{room_id}/announce", headers=h, json={"content": "禁止发广告"})
    items = (tc.get("/api/v1/admin/groups", headers=h).json().get("data") or {}).get("items") or []
    g = next((x for x in items if x["id"] == room_id), None)
    ck("公告: 已持久化", (g or {}).get("announcement") == "禁止发广告", str((g or {}).get("announcement")))

    # 3. 成员查看 + 禁言
    mem = (tc.get(f"/api/v1/admin/groups/{room_id}/members", headers=h).json().get("data") or {}).get("members") or []
    ck("成员: 返回2人", len(mem) == 2, str(len(mem)))
    tc.post(f"/api/v1/admin/groups/{room_id}/members/{u1}/mute", headers=h)
    mem = (tc.get(f"/api/v1/admin/groups/{room_id}/members", headers=h).json().get("data") or {}).get("members") or []
    ck("禁言: u1 已禁言", next((m["is_muted"] for m in mem if m["user_id"] == u1), False) is True)
    tc.post(f"/api/v1/admin/groups/{room_id}/members/{u1}/unmute", headers=h)
    mem = (tc.get(f"/api/v1/admin/groups/{room_id}/members", headers=h).json().get("data") or {}).get("members") or []
    ck("解除禁言: u1 恢复正常", next((m["is_muted"] for m in mem if m["user_id"] == u1), True) is False)

    # 4. 移出成员
    tc.delete(f"/api/v1/admin/groups/{room_id}/members/{u2}", headers=h)
    mem = (tc.get(f"/api/v1/admin/groups/{room_id}/members", headers=h).json().get("data") or {}).get("members") or []
    ck("移出: 成员剩1人", len(mem) == 1, str(len(mem)))

    # 5. 封禁 / 解封
    tc.post(f"/api/v1/admin/groups/{room_id}/ban", headers=h)
    g = next((x for x in ((tc.get("/api/v1/admin/groups", headers=h).json().get("data") or {}).get("items") or []) if x["id"] == room_id), {})
    ck("封禁: is_active=False", g.get("is_active") is False)
    tc.post(f"/api/v1/admin/groups/{room_id}/unban", headers=h)
    g = next((x for x in ((tc.get("/api/v1/admin/groups", headers=h).json().get("data") or {}).get("items") or []) if x["id"] == room_id), {})
    ck("解封: is_active=True", g.get("is_active") is True)

    # 6. 解散（清空成员，消息保留）
    tc.delete(f"/api/v1/admin/groups/{room_id}", headers=h)
    g = next((x for x in ((tc.get("/api/v1/admin/groups", headers=h).json().get("data") or {}).get("items") or []) if x["id"] == room_id), {})
    ck("解散: 停用且成员清零", g.get("is_active") is False and g.get("member_count") == 0, str(g))
    ck("解散: 历史消息保留", g.get("message_count", 0) >= 1, str(g.get("message_count")))


print("\n" + ("ALL PASS" if all(c for _, c in results) else "SOME FAILED"))
if os.path.exists(DB):
    os.remove(DB)
if not all(c for _, c in results):
    raise SystemExit(1)
