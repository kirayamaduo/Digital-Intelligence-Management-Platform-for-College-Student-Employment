from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from datetime import datetime, timezone

from ...db.database import get_db
from ...models.models import ModerationRecord, ChatMessage, User as UserModel
from ...core.security import require_admin

router = APIRouter(prefix="/api/v1/moderation", tags=["Moderation"])


class ActionRequest(BaseModel):
    action: str


@router.get("/records")
async def list_records(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    risk_level: str = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """List moderation records with pagination and optional risk_level filter."""
    conditions = []
    if risk_level:
        conditions.append(ModerationRecord.risk_level == risk_level)

    count_stmt = select(func.count(ModerationRecord.id))
    if conditions:
        count_stmt = count_stmt.where(*conditions)
    total = await db.scalar(count_stmt) or 0

    offset = (page - 1) * page_size
    stmt = (
        select(
            ModerationRecord,
            ChatMessage.content.label("message_content"),
            UserModel.id.label("user_id"),
            UserModel.username,
            UserModel.nickname,
        )
        .join(ChatMessage, ChatMessage.id == ModerationRecord.message_id)
        .join(UserModel, UserModel.id == ChatMessage.user_id)
    )
    if conditions:
        stmt = stmt.where(*conditions)
    stmt = stmt.order_by(ModerationRecord.created_at.desc()).offset(offset).limit(page_size)

    result = await db.execute(stmt)
    records = []
    for r in result.all():
        mr = r.ModerationRecord
        records.append({
            "id": mr.id,
            "message_id": mr.message_id,
            "content": r.message_content,
            "risk_level": mr.risk_level,
            "risk_category": mr.risk_category or "",
            "analysis": mr.analysis or "",
            "reviewed": mr.reviewed,
            "action_taken": mr.action_taken,
            "username": r.username,
            "nickname": r.nickname,
            "created_at": mr.created_at.isoformat() if mr.created_at else None,
            "reviewed_at": mr.reviewed_at.isoformat() if mr.reviewed_at else None,
        })

    return {"code": 200, "data": {"items": records, "total": total, "page": page, "page_size": page_size}}


@router.get("/records/pending")
async def list_pending_records(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """List moderation records that have not been reviewed yet."""
    offset = (page - 1) * page_size

    count_stmt = select(func.count(ModerationRecord.id)).where(ModerationRecord.reviewed == False)
    total = await db.scalar(count_stmt) or 0

    stmt = (
        select(
            ModerationRecord,
            ChatMessage.content.label("message_content"),
            UserModel.id.label("user_id"),
            UserModel.username,
            UserModel.nickname,
        )
        .join(ChatMessage, ChatMessage.id == ModerationRecord.message_id)
        .join(UserModel, UserModel.id == ChatMessage.user_id)
        .where(ModerationRecord.reviewed == False)
        .order_by(ModerationRecord.created_at.asc())
        .offset(offset).limit(page_size)
    )

    result = await db.execute(stmt)
    records = []
    for r in result.all():
        mr = r.ModerationRecord
        records.append({
            "id": mr.id,
            "message_id": mr.message_id,
            "content": r.message_content,
            "risk_level": mr.risk_level,
            "risk_category": mr.risk_category or "",
            "analysis": mr.analysis or "",
            "reviewed": mr.reviewed,
            "action_taken": mr.action_taken,
            "username": r.username,
            "nickname": r.nickname,
            "created_at": mr.created_at.isoformat() if mr.created_at else None,
            "reviewed_at": mr.reviewed_at.isoformat() if mr.reviewed_at else None,
        })

    return {"code": 200, "data": {"items": records, "total": total, "page": page, "page_size": page_size}}


@router.post("/records/{record_id}/action")
async def take_action(
    record_id: int,
    body: ActionRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Take action on a moderation record: ignore, warn, mute, ban."""
    valid_actions = {"ignore", "warn", "mute", "ban"}
    action_type = body.action
    if action_type not in valid_actions:
        raise HTTPException(status_code=400, detail=f"Invalid action: {action_type}")

    record = await db.get(ModerationRecord, record_id)
    if not record:
        raise HTTPException(status_code=404, detail="Moderation record not found")

    record.reviewed = True
    record.action_taken = action_type
    record.reviewed_at = datetime.now(timezone.utc)
    await db.commit()

    # 通知被处理的发言用户（忽略不通知）
    if action_type != "ignore":
        try:
            from ...models.models import ChatMessage
            from ...services.notification_service import notify
            msg = await db.get(ChatMessage, record.message_id)
            if msg and msg.user_id:
                action_label = {"warn": "警告", "mute": "禁言", "ban": "封禁"}.get(action_type, action_type)
                await notify(
                    db, msg.user_id,
                    title=f"你的发言被处理：{action_label}",
                    content=f"你在讨论区的一条发言被判定为「{record.risk_category or '违规'}」，已执行{action_label}。请遵守社区规范。",
                    ntype="moderation", link="/chat",
                )
        except Exception:
            pass

    return {"code": 200, "data": {
        "id": record.id,
        "reviewed": record.reviewed,
        "action_taken": record.action_taken,
        "message": f"Action '{action_type}' applied",
    }}


@router.get("/stats")
async def get_moderation_stats(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Return moderation statistics."""
    total = await db.scalar(select(func.count(ModerationRecord.id))) or 0
    pending = await db.scalar(select(func.count(ModerationRecord.id)).where(ModerationRecord.reviewed == False)) or 0

    risk_stmt = select(ModerationRecord.risk_level, func.count(ModerationRecord.id).label("count")).group_by(ModerationRecord.risk_level)
    risk_result = await db.execute(risk_stmt)
    risk_levels = {row.risk_level: row.count for row in risk_result.all()}

    return {"code": 200, "data": {"total": total, "pending": pending, "risk_levels": risk_levels}}
