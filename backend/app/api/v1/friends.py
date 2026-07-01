"""好友体系路由 — /api/v1/friends

搜索用户、发起/处理/撤回好友申请、好友列表、备注名。
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, or_, and_, func
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import get_current_user
from ...db.database import get_db
from ...models.models import Friendship, User, UserStatus
from ...schemas.schemas import ApiResponse
from ...services.notification_service import notify

router = APIRouter(prefix="/api/v1/friends", tags=["好友"])


class FriendRequestBody(BaseModel):
    user_id: int = Field(..., ge=1)


class RemarkBody(BaseModel):
    remark: str = Field(default="", max_length=50)


def _user_brief(u: User) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "nickname": u.nickname or u.username,
        "avatar": u.avatar or "",
        "major": u.major,
        "target_city": u.target_city,
        "target_position": u.target_position,
    }


def _remark_for(fr: Friendship, me: int) -> str:
    """从 me 的视角取对该好友的备注名。"""
    if fr.from_user_id == me:
        return fr.from_remark or ""
    return fr.to_remark or ""


async def _load_users(db: AsyncSession, ids: list[int]) -> dict[int, User]:
    """批量加载用户，避免 N+1 查询。"""
    if not ids:
        return {}
    rows = (await db.execute(select(User).where(User.id.in_(set(ids))))).scalars().all()
    return {u.id: u for u in rows}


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


async def _relations_bulk(db: AsyncSession, me: int, others: list[int]) -> dict[int, str]:
    """批量计算 me 与多位用户的关系态，避免逐个查询。"""
    if not others:
        return {}
    ids = set(others)
    rows = (await db.execute(
        select(Friendship).where(
            or_(
                and_(Friendship.from_user_id == me, Friendship.to_user_id.in_(ids)),
                and_(Friendship.to_user_id == me, Friendship.from_user_id.in_(ids)),
            )
        )
    )).scalars().all()
    out: dict[int, str] = {oid: "none" for oid in ids}
    for row in rows:
        other = row.to_user_id if row.from_user_id == me else row.from_user_id
        if row.status == "accepted":
            out[other] = "friend"
        elif row.status == "rejected":
            # 保留 none 语义之外的拒绝态仅在没有更强关系时生效
            if out.get(other) == "none":
                out[other] = "rejected"
        elif row.from_user_id == me:
            out[other] = "pending_sent"
        else:
            out[other] = "pending_received"
    return out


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
    q: str | None = Query(None, max_length=50),
    major: str | None = Query(None, max_length=50),
    city: str | None = Query(None, max_length=50),
    position: str | None = Query(None, max_length=50),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """按用户名/昵称关键词或画像维度（专业/意向城市/目标岗位）搜索用户（排除自己）。"""
    me = int(current_user["sub"])
    conds = [User.status == UserStatus.ACTIVE, User.id != me, User.username != "__ai__"]

    q = (q or "").strip()
    if q:
        kw = f"%{q}%"
        conds.append(or_(User.username.like(kw), User.nickname.like(kw)))
    if major and major.strip():
        conds.append(User.major.like(f"%{major.strip()}%"))
    if city and city.strip():
        conds.append(User.target_city.like(f"%{city.strip()}%"))
    if position and position.strip():
        conds.append(User.target_position.like(f"%{position.strip()}%"))

    # 至少要有一个筛选条件，避免返回全表
    if not (q or (major and major.strip()) or (city and city.strip()) or (position and position.strip())):
        return ApiResponse(code=400, message="请输入关键词或选择筛选条件")

    rows = (await db.execute(select(User).where(*conds).limit(30))).scalars().all()
    rel_map = await _relations_bulk(db, me, [u.id for u in rows])
    out = [{**_user_brief(u), "relation": rel_map.get(u.id, "none")} for u in rows]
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


@router.get("/outgoing", response_model=ApiResponse)
async def outgoing_requests(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """我发出的、尚待对方处理的好友申请。"""
    me = int(current_user["sub"])
    rows = (await db.execute(
        select(Friendship, User)
        .join(User, User.id == Friendship.to_user_id)
        .where(Friendship.from_user_id == me, Friendship.status == "pending")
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


@router.get("/pending-count", response_model=ApiResponse)
async def pending_count(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """待我处理的好友申请数量（用于导航红点）。"""
    me = int(current_user["sub"])
    n = (await db.execute(
        select(func.count(Friendship.id)).where(
            Friendship.to_user_id == me, Friendship.status == "pending"
        )
    )).scalar_one()
    return ApiResponse(data={"count": int(n or 0)})


@router.get("", response_model=ApiResponse)
async def list_friends(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """我的好友列表（含备注名）。"""
    me = int(current_user["sub"])
    rows = (await db.execute(
        select(Friendship).where(
            Friendship.status == "accepted",
            or_(Friendship.from_user_id == me, Friendship.to_user_id == me),
        ).order_by(Friendship.updated_at.desc())
    )).scalars().all()

    pairs = [(fr, fr.to_user_id if fr.from_user_id == me else fr.from_user_id) for fr in rows]
    users = await _load_users(db, [fid for _, fid in pairs])
    friends = []
    for fr, fid in pairs:
        u = users.get(fid)
        if u:
            friends.append({**_user_brief(u), "remark": _remark_for(fr, me)})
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


@router.delete("/request/{request_id}", response_model=ApiResponse)
async def cancel_request(
    request_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """撤回我发出的、尚待处理的好友申请。"""
    me = int(current_user["sub"])
    fr = await db.get(Friendship, request_id)
    if not fr or fr.from_user_id != me or fr.status != "pending":
        return ApiResponse(code=404, message="申请不存在或已被处理")
    await db.delete(fr)
    await db.commit()
    return ApiResponse(message="已撤回申请")


@router.patch("/{user_id}/remark", response_model=ApiResponse)
async def set_remark(
    user_id: int,
    body: RemarkBody,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """给某位好友设置/清除备注名（仅我可见）。"""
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
    remark = (body.remark or "").strip()
    if fr.from_user_id == me:
        fr.from_remark = remark
    else:
        fr.to_remark = remark
    fr.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return ApiResponse(message="备注已更新", data={"remark": remark})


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
