"""站内消息通知服务 — 统一的写入入口，供各业务事件调用。"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.models import Notification, User, UserRole, UserStatus


async def notify(
    db: AsyncSession,
    user_id: int,
    title: str,
    content: str = "",
    ntype: str = "system",
    link: str = "",
    commit: bool = True,
) -> Notification | None:
    """给单个用户写入一条通知。"""
    if not user_id:
        return None
    n = Notification(
        user_id=user_id,
        type=ntype,
        title=title[:200],
        content=content[:1000],
        link=link[:200],
    )
    db.add(n)
    if commit:
        await db.commit()
        await db.refresh(n)
    return n


async def broadcast(
    db: AsyncSession,
    title: str,
    content: str = "",
    ntype: str = "system",
    link: str = "",
) -> int:
    """向所有正常状态用户广播一条通知，返回发送条数。"""
    user_ids = [
        row[0]
        for row in (
            await db.execute(select(User.id).where(User.status == UserStatus.ACTIVE))
        ).all()
    ]
    for uid in user_ids:
        db.add(Notification(user_id=uid, type=ntype, title=title[:200], content=content[:1000], link=link[:200]))
    await db.commit()
    return len(user_ids)


async def notify_admins(
    db: AsyncSession,
    title: str,
    content: str = "",
    ntype: str = "system",
    link: str = "",
) -> int:
    """向所有管理员推送一条通知（用于数据质量告警等运营事件），返回发送条数。"""
    admin_ids = [
        row[0]
        for row in (
            await db.execute(
                select(User.id).where(
                    User.role == UserRole.ADMIN, User.status == UserStatus.ACTIVE
                )
            )
        ).all()
    ]
    for uid in admin_ids:
        db.add(Notification(user_id=uid, type=ntype, title=title[:200], content=content[:1000], link=link[:200]))
    await db.commit()
    return len(admin_ids)
