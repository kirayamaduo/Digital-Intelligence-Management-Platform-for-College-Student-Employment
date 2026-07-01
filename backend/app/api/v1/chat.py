from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from ...db.database import get_db
from ...models.models import ChatRoom, ChatRoomMember, ChatMessage, User as UserModel
from ...schemas.schemas import ApiResponse
from ...core.security import get_current_user, require_admin
from ...services.upload_service import UploadError, save_image, save_upload_dedup

router = APIRouter(prefix="/api/v1/chat", tags=["Chat"])


def _get_user_id(user_dict: dict) -> int:
    return int(user_dict["sub"])


def _is_admin(user_dict: dict) -> bool:
    return user_dict.get("role") == "admin"


async def _get_membership(db: AsyncSession, room_id: int, user_id: int) -> ChatRoomMember | None:
    result = await db.execute(
        select(ChatRoomMember).where(
            ChatRoomMember.room_id == room_id,
            ChatRoomMember.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()


async def _ensure_room_member_or_admin(
    db: AsyncSession,
    room_id: int,
    current_user: dict,
) -> None:
    if _is_admin(current_user):
        return
    if await _get_membership(db, room_id, _get_user_id(current_user)):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Only room members can access this chat room",
    )


@router.get("/rooms", response_model=ApiResponse)
async def list_rooms(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """List active chat rooms with member count and join status."""
    user_id = int(current_user["sub"])
    
    stmt = (
        select(
            ChatRoom.id,
            ChatRoom.name,
            ChatRoom.description,
            ChatRoom.room_type,
            ChatRoom.tags,
            ChatRoom.is_active,
            ChatRoom.created_at,
            func.count(ChatRoomMember.id).label("member_count"),
        )
        .outerjoin(ChatRoomMember, ChatRoomMember.room_id == ChatRoom.id)
        .where(ChatRoom.is_active == True)
        .where(ChatRoom.room_type != "single")
        .group_by(ChatRoom.id)
        .order_by(ChatRoom.created_at.desc())
    )
    result = await db.execute(stmt)
    rows = result.all()

    # Get rooms the current user is a member of
    membership_stmt = select(ChatRoomMember.room_id).where(ChatRoomMember.user_id == user_id)
    membership_result = await db.execute(membership_stmt)
    member_room_ids = {r[0] for r in membership_result.all()}

    rooms = [
        {
            "id": row.id,
            "name": row.name,
            "description": row.description,
            "room_type": row.room_type,
            "tags": row.tags,
            "member_count": row.member_count,
            "is_active": row.is_active,
            "is_member": row.id in member_room_ids,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]
    return {"code": 200, "data": rooms}


class RoomCreate(BaseModel):
    name: str
    description: str = ""
    room_type: str = "group"
    tags: list[str] = Field(default_factory=list)


@router.post("/rooms", response_model=ApiResponse)
async def create_room(
    body: RoomCreate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Create a new chat room."""
    room = ChatRoom(
        name=body.name,
        description=body.description,
        room_type=body.room_type,
        tags=body.tags,
        is_active=True,
    )
    db.add(room)
    await db.commit()
    await db.refresh(room)

    # Creator auto-joins the room
    member = ChatRoomMember(room_id=room.id, user_id=_get_user_id(current_user))
    db.add(member)
    await db.commit()

    return {"code": 200, "data": {"id": room.id, "name": room.name}}


@router.get("/rooms/{room_id}", response_model=ApiResponse)
async def get_room_detail(
    room_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Get room detail with members."""
    room = await db.get(ChatRoom, room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    await _ensure_room_member_or_admin(db, room_id, current_user)

    # Fetch members
    member_stmt = (
        select(UserModel.id, UserModel.username, UserModel.nickname, UserModel.avatar)
        .join(ChatRoomMember, ChatRoomMember.user_id == UserModel.id)
        .where(ChatRoomMember.room_id == room_id)
    )
    member_result = await db.execute(member_stmt)
    members = [
        {
            "id": m.id,
            "username": m.username,
            "nickname": m.nickname,
            "avatar": m.avatar or "",
        }
        for m in member_result.all()
    ]

    user_id = _get_user_id(current_user)
    is_member = any(m["id"] == user_id for m in members)

    return {
        "code": 200,
        "data": {
            "id": room.id,
            "name": room.name,
            "description": room.description,
            "room_type": room.room_type,
            "tags": room.tags,
            "is_active": room.is_active,
            "is_member": is_member,
            "created_at": room.created_at.isoformat() if room.created_at else None,
            "members": members,
        },
    }


@router.post("/rooms/{room_id}/join", response_model=ApiResponse)
async def join_room(
    room_id: int,
    target_user_id: Optional[int] = Query(None, alias="user_id"),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Current user joins a room; admins may add a target user."""
    room = await db.get(ChatRoom, room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")

    if not room.is_active:
        raise HTTPException(status_code=400, detail="Room is not active")

    current_user_id = _get_user_id(current_user)
    member_user_id = target_user_id or current_user_id
    if member_user_id != current_user_id and not _is_admin(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only admins can invite other users",
        )

    user = await db.get(UserModel, member_user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # Check if already a member
    if await _get_membership(db, room_id, member_user_id):
        raise HTTPException(status_code=400, detail="Already a member of this room")

    member = ChatRoomMember(room_id=room_id, user_id=member_user_id)
    db.add(member)
    await db.commit()

    return {"code": 200, "data": {"message": "Joined room successfully"}}


@router.post("/rooms/{room_id}/leave", response_model=ApiResponse)
async def leave_room(
    room_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Current user leaves a room."""
    room = await db.get(ChatRoom, room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    await _ensure_room_member_or_admin(db, room_id, current_user)

    member = await db.execute(
        select(ChatRoomMember).where(
            ChatRoomMember.room_id == room_id,
            ChatRoomMember.user_id == _get_user_id(current_user),
        )
    )
    member_obj = member.scalar_one_or_none()
    if not member_obj:
        raise HTTPException(status_code=400, detail="Not a member of this room")

    await db.delete(member_obj)
    await db.commit()

    return {"code": 200, "data": {"message": "Left room successfully"}}


@router.get("/rooms/{room_id}/messages", response_model=ApiResponse)
async def get_room_messages(
    room_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Get message history with pagination."""
    room = await db.get(ChatRoom, room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")

    # Count total messages（封禁/禁言期间发出的消息永久隐藏，解封/解禁也不恢复显示）
    count_stmt = select(func.count(ChatMessage.id)).where(
        ChatMessage.room_id == room_id,
        ChatMessage.hidden_at.is_(None),
    )
    total = await db.scalar(count_stmt)

    # Fetch messages with user info + quoted (reply-to) message preview
    ReplyMsg = aliased(ChatMessage)
    ReplyUser = aliased(UserModel)
    offset = (page - 1) * page_size
    msg_stmt = (
        select(
            ChatMessage,
            UserModel.nickname,
            UserModel.username,
            UserModel.avatar,
            ReplyMsg.content.label("reply_content"),
            ReplyMsg.message_type.label("reply_message_type"),
            ReplyMsg.is_recalled.label("reply_is_recalled"),
            ReplyUser.nickname.label("reply_nickname"),
            ReplyUser.username.label("reply_username"),
        )
        .outerjoin(UserModel, UserModel.id == ChatMessage.user_id)
        .outerjoin(ReplyMsg, ReplyMsg.id == ChatMessage.reply_to_id)
        .outerjoin(ReplyUser, ReplyUser.id == ReplyMsg.user_id)
        .where(ChatMessage.room_id == room_id, ChatMessage.hidden_at.is_(None))
        .order_by(ChatMessage.id.desc())
        .offset(offset)
        .limit(page_size)
    )
    msg_result = await db.execute(msg_stmt)
    messages = []
    rows = msg_result.all()
    rows.sort(key=lambda row: row.ChatMessage.id)
    for msg in rows:
        m = msg.ChatMessage
        is_ai = msg.username == "__ai__" or m.user_id in (None, 0)
        quote = None
        if m.reply_to_id:
            reply_is_ai = msg.reply_username == "__ai__"
            quote = {
                "id": m.reply_to_id,
                "nickname": "AI" if reply_is_ai else (msg.reply_nickname or msg.reply_username or ""),
                "content": "[消息已撤回]" if msg.reply_is_recalled else (
                    "[图片]" if msg.reply_message_type == "image"
                    else ("[文件]" if msg.reply_message_type == "file" else (msg.reply_content or ""))
                ),
            }
        messages.append({
            "id": m.id,
            "room_id": m.room_id,
            "user_id": 0 if is_ai else m.user_id,
            "content": "" if m.is_recalled else m.content,
            "message_type": m.message_type or "text",
            "attachment_url": "" if m.is_recalled else (m.attachment_url or ""),
            "attachment_name": "" if m.is_recalled else (getattr(m, "attachment_name", "") or ""),
            "attachment_size": 0 if m.is_recalled else (getattr(m, "attachment_size", 0) or 0),
            "is_recalled": bool(m.is_recalled),
            "quote": quote,
            "nickname": "AI" if is_ai else (msg.nickname or ""),
            "username": "AI" if is_ai else (msg.username or ""),
            "avatar": "" if is_ai else (msg.avatar or ""),
            "created_at": m.created_at.isoformat() if m.created_at else None,
            "display_order": m.id * 10,
        })

    messages.sort(key=lambda item: item["display_order"])

    return {
        "code": 200,
        "data": {
            "items": messages,
            "total": total,
            "page": page,
            "page_size": page_size,
        },
    }


@router.post("/rooms/{room_id}/upload", response_model=ApiResponse)
async def upload_chat_image(
    room_id: int,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """上传聊天图片，返回可用于发送消息的图片 URL（需先是房间成员）。"""
    room = await db.get(ChatRoom, room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    await _ensure_room_member_or_admin(db, room_id, current_user)

    try:
        url = await save_image(file, "chat_uploads", prefix=f"r{room_id}_")
    except UploadError as exc:
        return ApiResponse(code=400, message=str(exc))

    return ApiResponse(data={"url": url})


@router.post("/rooms/{room_id}/upload-file", response_model=ApiResponse)
async def upload_chat_file(
    room_id: int,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """上传聊天文件（任意受支持类型，按内容哈希去重）。返回 {url, name, size}。"""
    room = await db.get(ChatRoom, room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    await _ensure_room_member_or_admin(db, room_id, current_user)

    try:
        info = await save_upload_dedup(
            db, file, subdir="chat_files", uploader_id=int(current_user["sub"])
        )
    except UploadError as exc:
        return ApiResponse(code=400, message=str(exc))

    return ApiResponse(data=info)
