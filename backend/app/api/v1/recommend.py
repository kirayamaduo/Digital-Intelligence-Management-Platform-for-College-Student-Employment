"""群组推荐 API 路由"""
from fastapi import APIRouter, Depends
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from ...db.database import get_db
from ...models.models import User, ChatRoom, ChatRoomMember
from ...core.security import get_current_user

router = APIRouter(prefix="/api/v1/chat", tags=["群组推荐"])


@router.get("/recommended")
async def get_recommended_rooms(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """根据用户画像推荐匹配的群组
    
    匹配策略：
    1. 获取用户画像（专业、目标城市、目标岗位）
    2. 查找所有活跃群组
    3. 计算每个群组的匹配分数
    4. 返回排序后的推荐列表
    """
    user_id = int(current_user["sub"])
    
    # 获取用户信息
    user_result = await db.execute(select(User).where(User.id == user_id))
    user = user_result.scalar_one_or_none()
    if not user:
        return {"code": 200, "data": []}

    # 获取用户已加入的群组ID
    joined = await db.execute(
        select(ChatRoomMember.room_id).where(ChatRoomMember.user_id == user_id)
    )
    joined_ids = {row[0] for row in joined.all()}

    # 获取所有活跃群组
    rooms_result = await db.execute(
        select(ChatRoom).where(
            ChatRoom.is_active == True,
            ChatRoom.room_type != "single",
        )
    )
    all_rooms = rooms_result.scalars().all()

    # 计算匹配分数
    user_tags = set()
    if user.target_city: user_tags.add(user.target_city)
    if user.target_position: user_tags.add(user.target_position)
    if user.major: user_tags.add(user.major)

    recommendations = []
    for room in all_rooms:
        if room.id in joined_ids:
            continue  # 排除已加入的群组

        room_tags = set(room.tags or [])

        # 匹配分数计算
        score = 0
        matched_tags = []
        for tag in user_tags:
            if tag in room_tags:
                score += 3
                matched_tags.append(tag)
            # 部分匹配（用户城市在群组标签中，或反之）
            for rt in room_tags:
                if tag in rt or rt in tag:
                    score += 1
                    if tag not in matched_tags:
                        matched_tags.append(tag)

        # 计算成员数
        member_count = await db.scalar(
            select(func.count(ChatRoomMember.id)).where(ChatRoomMember.room_id == room.id)
        ) or 0

        recommendations.append({
            "id": room.id,
            "name": room.name,
            "description": room.description,
            "tags": room.tags,
            "member_count": member_count,
            "match_score": score,
            "match_reason": f"匹配标签：{'、'.join(matched_tags)}" if matched_tags else "热门群组推荐",
        })

    # 按匹配分数排序
    recommendations.sort(key=lambda r: r["match_score"], reverse=True)

    return {"code": 200, "data": recommendations[:10]}
