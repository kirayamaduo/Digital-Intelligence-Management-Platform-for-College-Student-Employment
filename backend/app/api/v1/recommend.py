"""群组推荐 API 路由"""
from fastapi import APIRouter, Depends
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from ...db.database import get_db
from ...models.models import User, ChatRoom, ChatRoomMember, VectorRecord
from ...core.security import get_current_user
from ...ai import vector_store
from ...services.interest_service import recent_interest_keywords
from ...services.persona_context import collect_persona_keywords
from .users import load_manual_tags

router = APIRouter(prefix="/api/v1/chat", tags=["群组推荐"])


def _tag_hit(tag: str, room_tags: set[str]) -> tuple[bool, bool]:
    """返回 (是否精确命中, 是否模糊命中)。标签需 >=2 字符才参与模糊子串匹配，
    避免"IT"这类短标签在无关标签里到处误命中。"""
    if not tag:
        return False, False
    if tag in room_tags:
        return True, False
    if len(tag) < 2:
        return False, False
    for rt in room_tags:
        if rt and len(rt) >= 2 and (tag in rt or rt in tag):
            return False, True
    return False, False


@router.get("/recommended")
async def get_recommended_rooms(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """根据用户画像 + 近期行为推荐匹配的群组

    匹配策略：
    1. 获取用户画像（专业、目标城市、目标岗位）+ 近期搜索/测评关键词
    2. 查找所有活跃群组
    3. 规则打分（标签命中）+ 向量相似度（有真实语义向量时优先使用）计算匹配分数
    4. 排序：匹配分数为主，成员数为次（保证"零分/热门推荐"确实按热度排）
    """
    user_id = int(current_user["sub"])

    user_result = await db.execute(select(User).where(User.id == user_id))
    user = user_result.scalar_one_or_none()
    if not user:
        return {"code": 200, "data": []}

    joined = await db.execute(
        select(ChatRoomMember.room_id).where(ChatRoomMember.user_id == user_id)
    )
    joined_ids = {row[0] for row in joined.all()}

    rooms_result = await db.execute(
        select(ChatRoom)
        .where(
            ChatRoom.is_active == True,
            ChatRoom.room_type != "single",
        )
        .order_by(ChatRoom.id.asc())
    )
    all_rooms = [r for r in rooms_result.scalars().all() if r.id not in joined_ids]
    room_ids = [r.id for r in all_rooms]

    # 批量查成员数，避免每个群单独查一次（N+1）
    member_counts: dict[int, int] = {}
    if room_ids:
        count_rows = (
            await db.execute(
                select(ChatRoomMember.room_id, func.count(ChatRoomMember.id))
                .where(ChatRoomMember.room_id.in_(room_ids))
                .group_by(ChatRoomMember.room_id)
            )
        ).all()
        member_counts = dict(count_rows)

    # 批量查已缓存的群向量（可能是 GPU 批处理写入的真实语义向量）
    room_vecs: dict[int, tuple[list[float], str]] = {}
    if room_ids:
        vec_rows = (
            await db.execute(
                select(VectorRecord.ref_id, VectorRecord.vector, VectorRecord.backend).where(
                    VectorRecord.ref_type == "room", VectorRecord.ref_id.in_(room_ids)
                )
            )
        ).all()
        room_vecs = {ref_id: (vec, backend) for ref_id, vec, backend in vec_rows if vec}

    # 用户自贴标签 + 静态资料 + 近期行为，统一成一份画像信号（含「我的标签」）
    manual_tags = await load_manual_tags(db, user_id)
    user_tags = set()
    if user.target_city:
        user_tags.add(user.target_city)
    if user.target_position:
        user_tags.add(user.target_position)
    if user.major:
        user_tags.add(user.major)
    user_tags.update(manual_tags)  # 自贴标签直接参与规则命中

    interest_keywords = set(await recent_interest_keywords(db, user_id))
    persona_keywords = await collect_persona_keywords(db, user, manual_tags=manual_tags)

    # 用户向量：优先复用已缓存的真实语义向量，否则现算哈希向量兜底
    user_stored = (
        await db.execute(
            select(VectorRecord.vector, VectorRecord.backend).where(
                VectorRecord.ref_type == "user", VectorRecord.ref_id == user_id
            )
        )
    ).first()
    user_stored_vec, user_stored_backend = (user_stored[0], user_stored[1]) if user_stored else (None, None)
    # 哈希向量兜底时，把自贴标签与行为词一并纳入文本，让「我的标签」也影响语义相似度
    user_hash_vec = vector_store.embed(
        vector_store.user_profile_text(user, extra_keywords=persona_keywords)
    )

    def is_semantic(backend: str | None) -> bool:
        return bool(backend) and backend != "hash"

    recommendations = []
    for room in all_rooms:
        room_tags = set(room.tags or [])
        score = 0
        matched_tags: list[str] = []

        for tag in user_tags | interest_keywords:
            exact, fuzzy = _tag_hit(tag, room_tags)
            if exact:
                score += 3
                if tag not in matched_tags:
                    matched_tags.append(tag)
            elif fuzzy:
                score += 1
                if tag not in matched_tags:
                    matched_tags.append(tag)

        # 向量相似度：有真实语义向量就用语义向量，否则统一用哈希向量兜底
        room_vec, room_backend = room_vecs.get(room.id, (None, None))
        if (
            user_stored_vec is not None
            and room_vec is not None
            and is_semantic(user_stored_backend)
            and is_semantic(room_backend)
            and len(user_stored_vec) == len(room_vec)
        ):
            vec_sim = max(0.0, vector_store.cosine(user_stored_vec, room_vec))
        else:
            room_hash_vec = vector_store.embed(vector_store.room_text(room))
            vec_sim = max(0.0, vector_store.cosine(user_hash_vec, room_hash_vec))
        score += vec_sim * 3  # 向量相似度最多贡献 3 分，量级与标签命中一致

        recommendations.append({
            "id": room.id,
            "name": room.name,
            "description": room.description,
            "tags": room.tags,
            "member_count": member_counts.get(room.id, 0),
            "_raw_score": score,  # 内部排序用，保留小数精度
            "match_score": round(score),
            "match_reason": f"匹配标签：{'、'.join(matched_tags)}" if matched_tags else "热门群组推荐",
        })

    # 匹配分数为主排序键（保留小数精度排序，避免四舍五入后误判并列），成员数为次
    # （让"热门群组推荐"真正按热度排，而不是原始顺序）
    recommendations.sort(key=lambda r: (r["_raw_score"], r["member_count"]), reverse=True)
    for r in recommendations:
        r.pop("_raw_score", None)

    return {"code": 200, "data": recommendations[:10]}
