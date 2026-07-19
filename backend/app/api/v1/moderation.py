from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from datetime import datetime, timezone

from ...db.database import get_db
from ...models.models import ModerationRecord, ChatMessage, ChatRoomMember, User as UserModel, UserStatus
from ...core.security import bump_auth_revision, require_admin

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
            ChatMessage.hidden_reason.label("message_hidden_reason"),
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
            "blocked": r.message_hidden_reason == "moderation_pending",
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
            ChatMessage.hidden_reason.label("message_hidden_reason"),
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
            "blocked": r.message_hidden_reason == "moderation_pending",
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
    """处理一条审核记录：ignore（通过）/ warn（警告）/ mute（禁言）/ ban（封号）。

    - 若该消息此前因中/高风险被系统拦截（`hidden_reason == moderation_pending`，
      对其他成员不可见）：ignore 会真正放行——取消隐藏并广播给房间，消息才第一次
      送达其他成员；warn/mute/ban 则维持拦截，消息永远不会送达。
    - 若该消息当时是低风险、已经正常送达（仅留痕待抽查）：ignore 保持原样；
      warn/mute/ban 视为"事后认定违规"，会撤回该消息（其他成员将不再看到）。
    - mute/ban 会分别对发言用户在该房间禁言 / 全局封号，不再只是留痕通知。
    """
    valid_actions = {"ignore", "warn", "mute", "ban"}
    action_type = body.action
    if action_type not in valid_actions:
        raise HTTPException(status_code=400, detail=f"Invalid action: {action_type}")

    record = await db.get(ModerationRecord, record_id)
    if not record:
        raise HTTPException(status_code=404, detail="Moderation record not found")

    msg = await db.get(ChatMessage, record.message_id)
    was_blocked = bool(msg and msg.hidden_reason == "moderation_pending")
    released = False

    if msg:
        if action_type == "ignore":
            if was_blocked:
                msg.hidden_at = None
                msg.hidden_reason = None
                released = True
        else:
            # 违规成立：曾被拦截的维持拦截，已送达的转为撤回（对其他成员不再可见）。
            if msg.hidden_at is None:
                msg.hidden_at = datetime.now(timezone.utc)
            msg.hidden_reason = "moderation_rejected"

    sender = await db.get(UserModel, msg.user_id) if msg and msg.user_id else None

    if action_type == "mute" and msg and sender:
        member = (await db.execute(
            select(ChatRoomMember).where(
                ChatRoomMember.room_id == msg.room_id,
                ChatRoomMember.user_id == msg.user_id,
            )
        )).scalar_one_or_none()
        if member:
            member.is_muted = True
    elif action_type == "ban" and sender:
        if sender.status != UserStatus.BANNED:
            sender.status = UserStatus.BANNED
            bump_auth_revision(sender)

    record.reviewed = True
    record.action_taken = action_type
    record.reviewed_at = datetime.now(timezone.utc)
    await db.commit()

    if released and msg:
        try:
            from ...services.ws_manager import manager
            await manager.broadcast(msg.room_id, {
                "type": "message",
                "id": msg.id,
                "room_id": msg.room_id,
                "user_id": msg.user_id,
                "username": sender.username if sender else "",
                "avatar": (sender.avatar or "") if sender else "",
                "content": msg.content,
                "message_type": msg.message_type,
                "attachment_url": msg.attachment_url or "",
                "attachment_name": msg.attachment_name or "",
                "attachment_size": msg.attachment_size or 0,
                "quote": None,
                "timestamp": msg.created_at.isoformat(),
                "display_order": msg.id * 10,
                "client_id": None,
            })
        except Exception as exc:  # noqa: BLE001
            print(f"[moderation] broadcast released message 跳过: {exc}")

    # 通知发言用户
    try:
        from ...services.notification_service import notify
        if msg and msg.user_id:
            if action_type == "ignore":
                if was_blocked:
                    await notify(
                        db, msg.user_id,
                        title="你的发言审核通过",
                        content="你之前被拦截的一条发言经管理员审核通过，已正常发送给其他成员。",
                        ntype="moderation", link="/chat",
                    )
            else:
                action_label = {"warn": "警告", "mute": "禁言", "ban": "封号"}.get(action_type, action_type)
                delivery_note = "该消息未能送达其他成员。" if was_blocked else "该消息已被撤回，其他成员将无法再看到。"
                await notify(
                    db, msg.user_id,
                    title=f"你的发言被处理：{action_label}",
                    content=f"你的一条发言被判定为「{record.risk_category or '违规'}」，已执行{action_label}。{delivery_note}请遵守社区规范。",
                    ntype="moderation", link="/chat",
                )
    except Exception:
        pass

    return {"code": 200, "data": {
        "id": record.id,
        "reviewed": record.reviewed,
        "action_taken": record.action_taken,
        "released": released,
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
