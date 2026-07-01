import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))))
"""验证推荐算法改造：行为个性化 + 向量缓存兜底 + 群组推荐修复（临时 SQLite，不触真实库）。

绕开注册接口的邮箱验证码要求，直接建库/建用户，专注验证 portal.recommended_users
和 recommend.get_recommended_rooms 的打分逻辑。
"""
import os, asyncio
DB = os.path.join(os.path.dirname(__file__), "_feat_test_v2.db")
if os.path.exists(DB):
    os.remove(DB)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB.replace(os.sep,'/')}"
os.environ.setdefault("DEBUG", "false")

from fastapi.testclient import TestClient
from app.main import app
from app.db.database import async_session_factory
from app.core.security import create_access_token
from app.ai import vector_store
from app.models.models import User, UserRole, UserStatus, ChatRoom, ChatRoomMember, UserEvent, VectorRecord

results = []
def ck(n, c, d=""):
    results.append((n, bool(c))); print(f"[{'PASS' if c else 'FAIL'}] {n}" + (f" — {d}" if d else ""))


async def seed():
    async with async_session_factory() as s:
        me = User(username="mealpha", email="mealpha@t.com", hashed_password="x", nickname="mealpha",
                   role=UserRole.USER, status=UserStatus.ACTIVE, is_verified=True,
                   major="计算机科学与技术", target_city="成都", target_position="前端开发工程师", skills=["Vue", "TypeScript"])
        ubeta = User(username="ubeta", email="ubeta@t.com", hashed_password="x", nickname="ubeta",
                     role=UserRole.USER, status=UserStatus.ACTIVE, is_verified=True,
                     major="计算机科学与技术", target_city="成都", target_position="前端开发工程师", skills=["Vue", "React"])
        ugamma = User(username="ugamma", email="ugamma@t.com", hashed_password="x", nickname="ugamma",
                      role=UserRole.USER, status=UserStatus.ACTIVE, is_verified=True,
                      major="英语", target_city="北京", target_position="运营", skills=["文案"])
        # udelta：画像和 me 完全不搭，但最近搜索关键词和 me 高度重合 —— 用来验证"行为个性化"确实生效
        udelta = User(username="udelta", email="udelta@t.com", hashed_password="x", nickname="udelta",
                      role=UserRole.USER, status=UserStatus.ACTIVE, is_verified=True,
                      major="市场营销", target_city="重庆", target_position="新媒体运营", skills=[])
        s.add_all([me, ubeta, ugamma, udelta])
        await s.flush()

        s.add_all([
            UserEvent(user_id=me.id, event_type="job_search", content="成都 前端 实习 Vue 岗位"),
            UserEvent(user_id=udelta.id, event_type="job_search", content="成都 前端 实习 Vue 岗位"),
            UserEvent(user_id=ugamma.id, event_type="job_search", content="北京 财务 会计"),
        ])

        room_match = ChatRoom(name="成都前端求职群", description="成都前端岗位内推", tags=["成都", "前端开发工程师"], room_type="group", is_active=True)
        room_other = ChatRoom(name="公考事业编备考群", description="行测申论资料", tags=["公考", "事业单位"], room_type="group", is_active=True)
        s.add_all([room_match, room_other])
        await s.flush()
        s.add(ChatRoomMember(room_id=room_other.id, user_id=ugamma.id))  # 让 room_other 有 1 个成员，验证热门排序 tie-break
        await s.commit()

        return me.id, ubeta.id, ugamma.id, udelta.id, room_match.id, room_other.id


with TestClient(app) as tc:
    me_id, ubeta_id, ugamma_id, udelta_id, room_match_id, room_other_id = asyncio.run(seed())
    token = create_access_token({"sub": str(me_id), "role": "user"})
    headers = {"Authorization": f"Bearer {token}"}

    rec = tc.get("/api/v1/portal/recommended-users", headers=headers).json()
    data = rec.get("data") or []
    by_username = {d["username"]: d for d in data}
    ck("同学推荐: 覆盖3个候选人", len(data) == 3, str([d["username"] for d in data]))
    ck("同学推荐: 画像最相似的 ubeta 排第一", data[0]["username"] == "ubeta" if data else False, str(data[0].get("username") if data else None))
    ck(
        "同学推荐: udelta 因行为关键词重合被拉到 ugamma 之前",
        by_username.get("udelta", {}).get("score", -1) > by_username.get("ugamma", {}).get("score", 999),
        f"udelta={by_username.get('udelta',{}).get('score')} ugamma={by_username.get('ugamma',{}).get('score')}",
    )
    ck("同学推荐: udelta 命中理由含近期关注", "关注" in by_username.get("udelta", {}).get("reason", ""), by_username.get("udelta", {}).get("reason"))
    ck("同学推荐: 含 vector_backend 字段", "vector_backend" in data[0] if data else False, str(data[0].get("vector_backend") if data else None))

    rooms_resp = tc.get("/api/v1/chat/recommended", headers=headers).json()
    rooms = rooms_resp.get("data") or []
    ck("群组推荐: 返回2个群", len(rooms) == 2, str([r["name"] for r in rooms]))
    ck("群组推荐: 标签精确匹配的群排第一", rooms[0]["id"] == room_match_id if rooms else False, str(rooms[0].get("name") if rooms else None))
    top_room = rooms[0] if rooms else {}
    ck("群组推荐: 精确标签命中不再被子串逻辑重复计分(<=3+3+向量)", top_room.get("match_score", 99) <= 9.5, str(top_room.get("match_score")))


async def check_vector_cache_fallback():
    """写入一条"真实语义"向量（伪造，非 hash），验证优先使用缓存向量而不是重新计算。"""
    async with async_session_factory() as s:
        fake_vec = [1.0] + [0.0] * 383  # 384 维，明显不同于内置 256 维 hash 向量
        await s.merge(VectorRecord(ref_type="user", ref_id=me_id, vector=fake_vec, dim=384, backend="ollama:bge-m3", text=""))
        await s.merge(VectorRecord(ref_type="user", ref_id=ubeta_id, vector=fake_vec, dim=384, backend="ollama:bge-m3", text=""))
        await s.commit()

asyncio.run(check_vector_cache_fallback())

with TestClient(app) as tc:
    rec2 = tc.get("/api/v1/portal/recommended-users", headers=headers).json()
    data2 = rec2.get("data") or []
    by_username2 = {d["username"]: d for d in data2}
    ck(
        "向量缓存: 双方都有语义向量时 vector_backend=ollama:bge-m3",
        by_username2.get("ubeta", {}).get("vector_backend", "").startswith("ollama"),
        str(by_username2.get("ubeta", {}).get("vector_backend")),
    )
    ck(
        "向量缓存: 语义向量完全相同 → vector_sim≈1.0",
        abs(by_username2.get("ubeta", {}).get("vector_sim", 0) - 1.0) < 1e-6,
        str(by_username2.get("ubeta", {}).get("vector_sim")),
    )
    ck(
        "向量缓存: 一方没有语义向量时回退哈希，不为 0",
        by_username2.get("ugamma", {}).get("vector_backend") == "hash",
        str(by_username2.get("ugamma", {}).get("vector_backend")),
    )

admin_token = create_access_token({"sub": "999", "role": "admin"})
admin_headers = {"Authorization": f"Bearer {admin_token}"}
with TestClient(app) as tc:
    pending = tc.get("/api/v1/admin/vectors/pending", params={"ref_type": "user"}, headers=admin_headers).json()
    items = (pending.get("data") or {}).get("items", [])
    ck("管理端: pending 接口返回待处理用户(排除已有语义向量的)", len(items) >= 1, str(len(items)))
    ck("管理端: pending 跳过已写过 ollama 向量的 me/ubeta", all(i["ref_id"] not in (me_id, ubeta_id) for i in items), str([i["ref_id"] for i in items]))

    fake_vec = [0.1] * 8
    up = tc.post(
        "/api/v1/admin/vectors/upsert",
        json={"items": [{"ref_type": "user", "ref_id": ugamma_id, "vector": fake_vec, "backend": "ollama:bge-m3"}]},
        headers=admin_headers,
    ).json()
    ck("管理端: upsert 写入成功", (up.get("data") or {}).get("upserted") == 1, str(up.get("data")))

    pending2 = tc.get("/api/v1/admin/vectors/pending", params={"ref_type": "user"}, headers=admin_headers).json()
    items2 = (pending2.get("data") or {}).get("items", [])
    ck("管理端: 写入后 ugamma 不再出现在待处理列表", all(i["ref_id"] != ugamma_id for i in items2), str([i["ref_id"] for i in items2]))

    stats = tc.get("/api/v1/admin/vectors/stats", headers=admin_headers).json()
    ck("管理端: stats 接口可用", stats.get("code") == 200, str(stats.get("data")))

print("\n" + ("ALL PASS" if all(c for _, c in results) else "SOME FAILED"))
if not all(c for _, c in results):
    raise SystemExit(1)
