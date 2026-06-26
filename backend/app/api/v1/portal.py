"""用户端门户路由 — /api/v1/portal

面向普通用户的只读/轻量接口，补齐用户端所需的就业资讯浏览、
概览统计与讨论群创建能力。所有接口均需登录（get_current_user），
不要求管理员权限，区别于 dashboard / users / query/logs 等后台接口。
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import get_current_user
from ...db.database import get_db
from ...models.models import (
    Agent,
    ChatMessage,
    ChatRoom,
    ChatRoomMember,
    DwdCareerArticles,
    DwdJobPost,
    User,
    UserRole,
    UserStatus,
)
from ...schemas.schemas import ApiResponse
from .chat import RoomCreate

router = APIRouter(prefix="/api/v1/portal", tags=["用户门户"])


@router.get("/overview", response_model=ApiResponse)
async def portal_overview(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """用户端首页概览指标（非管理员可见）。"""
    total_jobs = await db.scalar(select(func.count(DwdJobPost.id))) or 0
    total_articles = await db.scalar(select(func.count(DwdCareerArticles.id))) or 0
    active_agents = await db.scalar(
        select(func.count(Agent.id)).where(Agent.status == "active")
    ) or 0
    active_rooms = await db.scalar(
        select(func.count(ChatRoom.id)).where(ChatRoom.is_active == True)  # noqa: E712
    ) or 0
    return ApiResponse(
        data={
            "total_jobs": total_jobs,
            "total_articles": total_articles,
            "active_agents": active_agents,
            "active_rooms": active_rooms,
        }
    )


@router.get("/jobs", response_model=ApiResponse)
async def portal_jobs(
    keyword: str = Query(None),
    city: str = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """浏览岗位明细（DWD 层）。"""
    stmt = select(DwdJobPost)
    if keyword:
        stmt = stmt.where(
            or_(
                DwdJobPost.title.like(f"%{keyword}%"),
                DwdJobPost.company.like(f"%{keyword}%"),
                DwdJobPost.category.like(f"%{keyword}%"),
            )
        )
    if city:
        stmt = stmt.where(DwdJobPost.city == city)

    total = await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    offset = (page - 1) * page_size
    result = await db.execute(
        stmt.order_by(DwdJobPost.created_at.desc()).offset(offset).limit(page_size)
    )
    items = [
        {
            "id": j.id,
            "title": j.title,
            "company": j.company,
            "city": j.city,
            "category": j.category,
            "salary_min": j.salary_min,
            "salary_max": j.salary_max,
            "education": j.education,
            "experience": j.experience,
            "source": j.source,
            "source_url": j.source_url,
            "publish_date": j.publish_date.isoformat() if j.publish_date else None,
        }
        for j in result.scalars().all()
    ]
    return ApiResponse(data={"total": total, "items": items})


@router.get("/articles", response_model=ApiResponse)
async def portal_articles(
    keyword: str = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """浏览政策/资讯明细（DWD 层）。"""
    stmt = select(DwdCareerArticles)
    if keyword:
        stmt = stmt.where(
            or_(
                DwdCareerArticles.title.like(f"%{keyword}%"),
                DwdCareerArticles.summary.like(f"%{keyword}%"),
            )
        )

    total = await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    offset = (page - 1) * page_size
    result = await db.execute(
        stmt.order_by(DwdCareerArticles.created_at.desc()).offset(offset).limit(page_size)
    )
    items = [
        {
            "id": a.id,
            "title": a.title,
            "summary": a.summary,
            "source": a.source,
            "source_url": a.source_url,
            "tags": a.tags or [],
            "publish_date": a.publish_date.isoformat() if a.publish_date else None,
        }
        for a in result.scalars().all()
    ]
    return ApiResponse(data={"total": total, "items": items})


@router.post("/rooms", response_model=ApiResponse)
async def portal_create_room(
    body: RoomCreate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """普通用户创建讨论群并自动加入（FR-CHAT-001/002）。

    与后台 /api/v1/chat/rooms（仅管理员）区分：此接口面向登录用户，
    仅允许创建 group 类型讨论群。
    """
    room = ChatRoom(
        name=body.name,
        description=body.description,
        room_type="group",
        tags=body.tags,
        is_active=True,
    )
    db.add(room)
    await db.commit()
    await db.refresh(room)

    member = ChatRoomMember(room_id=room.id, user_id=int(current_user["sub"]))
    db.add(member)
    await db.commit()

    return ApiResponse(data={"id": room.id, "name": room.name})


# ---------- 智能撮合：相似同学 ----------

@router.get("/recommended-users", response_model=ApiResponse)
async def recommended_users(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """基于画像相似度推荐同学（FR-MATCH-001/003）。

    相似度规则：专业 +3、意向城市 +3、目标岗位 +3、当前阶段 +1，
    技能关键词每命中一个 +1（上限 3）。返回得分降序的前 10 位。
    """
    me_id = int(current_user["sub"])
    me = await db.get(User, me_id)
    if not me:
        return ApiResponse(data=[])

    result = await db.execute(
        select(User).where(
            User.id != me_id,
            User.role == UserRole.USER,
            User.status == UserStatus.ACTIVE,
            User.username != "__ai__",
        )
    )
    candidates = result.scalars().all()
    my_skills = {s.lower() for s in (me.skills or [])}

    scored = []
    for u in candidates:
        score = 0
        reasons = []
        if me.major and u.major and me.major == u.major:
            score += 3
            reasons.append(f"同专业 · {u.major}")
        if me.target_city and u.target_city and me.target_city == u.target_city:
            score += 3
            reasons.append(f"同城 · {u.target_city}")
        if me.target_position and u.target_position and me.target_position == u.target_position:
            score += 3
            reasons.append(f"同岗位方向 · {u.target_position}")
        if me.current_stage and u.current_stage and me.current_stage == u.current_stage:
            score += 1
            reasons.append(u.current_stage)
        skill_overlap = my_skills & {s.lower() for s in (u.skills or [])}
        if skill_overlap:
            score += min(len(skill_overlap), 3)
            reasons.append("技能：" + "、".join(list(skill_overlap)[:3]))

        scored.append(
            {
                "id": u.id,
                "nickname": u.nickname,
                "username": u.username,
                "major": u.major,
                "target_city": u.target_city,
                "target_position": u.target_position,
                "current_stage": u.current_stage,
                "skills": u.skills or [],
                "score": score,
                "reason": "、".join(reasons) if reasons else "新同学，欢迎结识",
            }
        )

    scored.sort(key=lambda x: x["score"], reverse=True)
    return ApiResponse(data=scored[:10])


# ---------- 单聊（1:1 私信） ----------

async def _find_direct_room(db: AsyncSession, user_a: int, user_b: int) -> int | None:
    """查找两位用户之间已存在的单聊房间 id。"""
    my_rooms = select(ChatRoomMember.room_id).where(ChatRoomMember.user_id == user_a)
    result = await db.execute(
        select(ChatRoom.id)
        .join(ChatRoomMember, ChatRoomMember.room_id == ChatRoom.id)
        .where(
            ChatRoom.room_type == "single",
            ChatRoom.id.in_(my_rooms),
            ChatRoomMember.user_id == user_b,
        )
        .limit(1)
    )
    return result.scalars().first()


@router.post("/direct/{target_user_id}", response_model=ApiResponse)
async def open_direct_chat(
    target_user_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """获取或创建与某位同学的单聊会话（FR-CHAT-001）。"""
    me_id = int(current_user["sub"])
    if target_user_id == me_id:
        raise HTTPException(status_code=400, detail="不能与自己创建单聊")

    target = await db.get(User, target_user_id)
    if not target or target.status != UserStatus.ACTIVE or target.username == "__ai__":
        raise HTTPException(status_code=404, detail="对方不存在或不可用")

    existing = await _find_direct_room(db, me_id, target_user_id)
    if existing:
        return ApiResponse(
            data={"id": existing, "peer_id": target.id, "peer_name": target.nickname or target.username}
        )

    me = await db.get(User, me_id)
    room = ChatRoom(
        name=f"{(me.nickname or me.username)} · {(target.nickname or target.username)}",
        description="单聊会话",
        room_type="single",
        tags=[],
        is_active=True,
    )
    db.add(room)
    await db.commit()
    await db.refresh(room)

    db.add_all([
        ChatRoomMember(room_id=room.id, user_id=me_id),
        ChatRoomMember(room_id=room.id, user_id=target_user_id),
    ])
    await db.commit()

    return ApiResponse(
        data={"id": room.id, "peer_id": target.id, "peer_name": target.nickname or target.username}
    )


@router.get("/direct", response_model=ApiResponse)
async def list_direct_chats(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """当前用户的单聊会话列表，含对方信息与最新一条消息预览。"""
    me_id = int(current_user["sub"])
    rooms_result = await db.execute(
        select(ChatRoom)
        .join(ChatRoomMember, ChatRoomMember.room_id == ChatRoom.id)
        .where(ChatRoom.room_type == "single", ChatRoomMember.user_id == me_id, ChatRoom.is_active == True)  # noqa: E712
        .order_by(ChatRoom.created_at.desc())
    )
    rooms = rooms_result.scalars().all()

    items = []
    for room in rooms:
        peer_result = await db.execute(
            select(User)
            .join(ChatRoomMember, ChatRoomMember.user_id == User.id)
            .where(ChatRoomMember.room_id == room.id, User.id != me_id)
            .limit(1)
        )
        peer = peer_result.scalar_one_or_none()
        last_result = await db.execute(
            select(ChatMessage)
            .where(ChatMessage.room_id == room.id)
            .order_by(ChatMessage.id.desc())
            .limit(1)
        )
        last = last_result.scalar_one_or_none()
        items.append(
            {
                "id": room.id,
                "peer_id": peer.id if peer else None,
                "peer_name": (peer.nickname or peer.username) if peer else "对方",
                "last_message": last.content if last else "",
                "last_time": last.created_at.isoformat() if last and last.created_at else None,
            }
        )

    return ApiResponse(data=items)
