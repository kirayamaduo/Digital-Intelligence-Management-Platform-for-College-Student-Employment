"""站内消息通知路由 — /api/v1/notifications

用户：拉取通知列表、未读数、标记已读；管理员：广播公告。
"""
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, func, update
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import get_current_user, require_admin
from ...db.database import get_db
from ...models.models import Notification
from ...schemas.schemas import ApiResponse
from ...services.notification_service import broadcast

router = APIRouter(prefix="/api/v1/notifications", tags=["消息通知"])


def _to_dict(n: Notification) -> dict:
    return {
        "id": n.id,
        "type": n.type,
        "title": n.title,
        "content": n.content,
        "link": n.link,
        "is_read": n.is_read,
        "created_at": n.created_at.isoformat() if n.created_at else None,
    }


@router.get("", response_model=ApiResponse)
async def list_notifications(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
    only_unread: bool = Query(False),
    limit: int = Query(30, ge=1, le=100),
):
    uid = int(current_user["sub"])
    stmt = select(Notification).where(Notification.user_id == uid)
    if only_unread:
        stmt = stmt.where(Notification.is_read == False)  # noqa: E712
    stmt = stmt.order_by(Notification.created_at.desc()).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return ApiResponse(data=[_to_dict(n) for n in rows])


@router.get("/unread-count", response_model=ApiResponse)
async def unread_count(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    uid = int(current_user["sub"])
    cnt = await db.scalar(
        select(func.count(Notification.id)).where(
            Notification.user_id == uid, Notification.is_read == False  # noqa: E712
        )
    ) or 0
    return ApiResponse(data={"count": cnt})


@router.post("/{notif_id}/read", response_model=ApiResponse)
async def mark_read(
    notif_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    n = await db.get(Notification, notif_id)
    if not n or n.user_id != int(current_user["sub"]):
        return ApiResponse(code=404, message="通知不存在")
    n.is_read = True
    await db.commit()
    return ApiResponse(message="已读")


@router.post("/read-all", response_model=ApiResponse)
async def mark_all_read(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    uid = int(current_user["sub"])
    await db.execute(
        update(Notification)
        .where(Notification.user_id == uid, Notification.is_read == False)  # noqa: E712
        .values(is_read=True)
    )
    await db.commit()
    return ApiResponse(message="全部已读")


class BroadcastBody(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    content: str = Field("", max_length=1000)
    link: str = Field("", max_length=200)


@router.post("/broadcast", response_model=ApiResponse)
async def broadcast_notification(
    body: BroadcastBody,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(require_admin),
):
    """管理员向全体用户广播公告。"""
    sent = await broadcast(db, body.title, body.content, ntype="system", link=body.link)
    return ApiResponse(message=f"已发送给 {sent} 位用户", data={"sent": sent})
