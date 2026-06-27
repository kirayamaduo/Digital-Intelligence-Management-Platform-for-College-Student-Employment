"""好友体系路由 — /api/v1/friends

搜索用户、发起/处理好友申请、好友列表。
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, or_, and_
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import get_current_user
from ...db.database import get_db
from ...models.models import Friendship, User, UserStatus
from ...schemas.schemas import ApiResponse
from ...services.notification_service import notify

router = APIRouter(prefix="/api/v1/friends", tags=["好友"])


class FriendRequestBody(BaseModel):
    user_id: int = Field(..., ge=1)


def _user_brief(u: User) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "nickname": u.nickname or u.username,
        "major": u.major,
        "target_city": u.target_city,
        "target_position": u.target_position,
    }


async def _relation(db: AsyncSession, me: int, other: int) -> str:
    """none | friend | pending_sent | pending_received | rejected"""
    if me == other:
        return "self"
    row = (await db.execute(
        select(Friendship).where(
            or_(
                and_(Friendship.from_user_id == me, Friendship.to_user_id == other),
                and_(Friendship.from_user_id == other, Friendship.to_user_id == me),
            )
        )
    )).scalar_one_or_none()
    if not row:
        return "none"
    if row.status == "accepted":
        return "friend"
    if row.status == "rejected":
        return "rejected"
    if row.from_user_id == me:
        return "pending_sent"
    return "pending_received"


async def are_friends(db: AsyncSession, user_a: int, user_b: int) -> bool:
    """双方是否为已接受的好友关系。"""
    if user_a == user_b:
        return False
    row = (await db.execute(
        select(Friendship).where(
            Friendship.status == "accepted",
            or_(
                and_(Friendship.from_user_id == user_a, Friendship.to_user_id == user_b),
                and_(Friendship.from_user_id == user_b, Friendship.to_user_id == user_a),
            ),
        )
    )).scalar_one_or_none()
    return row is not None


@router.get("/search", response_model=ApiResponse)
async def search_users(
    q: str = Query(..., min_length=1, max_length=50),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """按用户名/昵称搜索用户（排除自己）。"""
    me = int(current_user["sub"])
    kw = f"%{q.strip()}%"
    rows = (await db.execute(
        select(User)
        .where(
            User.status == UserStatus.ACTIVE,
            User.id != me,
            or_(User.username.like(kw), User.nickname.like(kw)),
        )
        .limit(20)
    )).scalars().all()
    out = []
    for u in rows:
        rel = await _relation(db, me, u.id)
        out.append({**_user_brief(u), "relation": rel})
    return ApiResponse(data=out)


@router.post("/request", response_model=ApiResponse)
async def send_friend_request(
    body: FriendRequestBody,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    me = int(current_user["sub"])
    target = body.user_id
    if target == me:
        return ApiResponse(code=400, message="不能添加自己为好友")
    user = await db.get(User, target)
    if not user or user.status != UserStatus.ACTIVE:
        return ApiResponse(code=404, message="用户不存在")

    rel = await _relation(db, me, target)
    if rel == "friend":
        return ApiResponse(code=400, message="你们已经是好友了")
    if rel == "pending_sent":
        return ApiResponse(code=400, message="已发送过申请，请等待对方处理")
    if rel == "pending_received":
        return ApiResponse(code=400, message="对方已向你发送申请，请到「好友申请」中处理")

    # 若曾被拒绝，允许重新申请：更新原记录或新建
    existing = (await db.execute(
        select(Friendship).where(Friendship.from_user_id == me, Friendship.to_user_id == target)
    )).scalar_one_or_none()
    if existing:
        existing.status = "pending"
        existing.updated_at = datetime.now(timezone.utc)
        fr = existing
    else:
        fr = Friendship(from_user_id=me, to_user_id=target, status="pending")
        db.add(fr)
    await db.commit()
    await db.refresh(fr)

    me_user = await db.get(User, me)
    await notify(
        db, target,
        title="新的好友申请",
        content=f"{me_user.nickname or me_user.username} 请求添加你为好友",
        ntype="system", link="/friends",
    )
    return ApiResponse(message="好友申请已发送", data={"id": fr.id})


@router.get("/incoming", response_model=ApiResponse)
async def incoming_requests(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """待我处理的好友申请。"""
    me = int(current_user["sub"])
    rows = (await db.execute(
        select(Friendship, User)
        .join(User, User.id == Friendship.from_user_id)
        .where(Friendship.to_user_id == me, Friendship.status == "pending")
        .order_by(Friendship.created_at.desc())
    )).all()
    return ApiResponse(data=[
        {
            "request_id": fr.id,
            "created_at": fr.created_at.isoformat() if fr.created_at else None,
            "user": _user_brief(u),
        }
        for fr, u in rows
    ])


@router.get("", response_model=ApiResponse)
async def list_friends(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """我的好友列表。"""
    me = int(current_user["sub"])
    rows = (await db.execute(
        select(Friendship).where(
            Friendship.status == "accepted",
            or_(Friendship.from_user_id == me, Friendship.to_user_id == me),
        ).order_by(Friendship.updated_at.desc())
    )).scalars().all()
    friends = []
    for fr in rows:
        fid = fr.to_user_id if fr.from_user_id == me else fr.from_user_id
        u = await db.get(User, fid)
        if u:
            friends.append(_user_brief(u))
    return ApiResponse(data=friends)


@router.post("/{request_id}/accept", response_model=ApiResponse)
async def accept_request(
    request_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    me = int(current_user["sub"])
    fr = await db.get(Friendship, request_id)
    if not fr or fr.to_user_id != me or fr.status != "pending":
        return ApiResponse(code=404, message="申请不存在或已处理")
    fr.status = "accepted"
    fr.updated_at = datetime.now(timezone.utc)
    await db.commit()

    me_user = await db.get(User, me)
    await notify(
        db, fr.from_user_id,
        title="好友申请已通过",
        content=f"{me_user.nickname or me_user.username} 已同意你的好友申请，现在可以发私信了",
        ntype="system", link="/friends",
    )
    return ApiResponse(message="已添加为好友")


@router.post("/{request_id}/reject", response_model=ApiResponse)
async def reject_request(
    request_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    me = int(current_user["sub"])
    fr = await db.get(Friendship, request_id)
    if not fr or fr.to_user_id != me or fr.status != "pending":
        return ApiResponse(code=404, message="申请不存在或已处理")
    fr.status = "rejected"
    fr.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return ApiResponse(message="已拒绝")


@router.delete("/{user_id}", response_model=ApiResponse)
async def remove_friend(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """删除好友关系。"""
    me = int(current_user["sub"])
    fr = (await db.execute(
        select(Friendship).where(
            Friendship.status == "accepted",
            or_(
                and_(Friendship.from_user_id == me, Friendship.to_user_id == user_id),
                and_(Friendship.from_user_id == user_id, Friendship.to_user_id == me),
            ),
        )
    )).scalar_one_or_none()
    if not fr:
        return ApiResponse(code=404, message="好友关系不存在")
    await db.delete(fr)
    await db.commit()
    return ApiResponse(message="已删除好友")
