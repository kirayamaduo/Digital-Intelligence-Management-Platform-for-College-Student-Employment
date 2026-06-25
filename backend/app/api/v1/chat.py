from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from ...db.database import get_db
from ...models.models import ChatRoom, ChatRoomMember, ChatMessage, User as UserModel
from ...schemas.schemas import ChatRoomOut, ChatMessageOut, ApiResponse
from ...core.security import get_current_user, require_admin

router = APIRouter(prefix="/api/v1/chat", tags=["Chat"])


def _get_user_id(user_dict: dict) -> int:
    return int(user_dict["sub"])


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


from pydantic import BaseModel

class RoomCreate(BaseModel):
    name: str
    description: str = ""
    room_type: str = "group"
    tags: list[str] = []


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

    # Fetch members
    member_stmt = (
        select(UserModel.id, UserModel.username, UserModel.nickname)
        .join(ChatRoomMember, ChatRoomMember.user_id == UserModel.id)
        .where(ChatRoomMember.room_id == room_id)
    )
    member_result = await db.execute(member_stmt)
    members = [
        {
            "id": m.id,
            "username": m.username,
            "nickname": m.nickname,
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
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Current user joins a room."""
    room = await db.get(ChatRoom, room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")

    if not room.is_active:
        raise HTTPException(status_code=400, detail="Room is not active")

    # Check if already a member
    existing = await db.execute(
        select(ChatRoomMember).where(
            ChatRoomMember.room_id == room_id,
            ChatRoomMember.user_id == _get_user_id(current_user),
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Already a member of this room")

    member = ChatRoomMember(room_id=room_id, user_id=_get_user_id(current_user))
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

    # Count total messages
    count_stmt = select(func.count(ChatMessage.id)).where(
        ChatMessage.room_id == room_id
    )
    total = await db.scalar(count_stmt)

    # Fetch messages with user info
    offset = (page - 1) * page_size
    msg_stmt = (
        select(ChatMessage, UserModel.nickname, UserModel.username)
        .outerjoin(UserModel, UserModel.id == ChatMessage.user_id)
        .where(ChatMessage.room_id == room_id)
        .order_by(ChatMessage.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    msg_result = await db.execute(msg_stmt)
    messages = [
        {
            "id": msg.ChatMessage.id,
            "room_id": msg.ChatMessage.room_id,
            "user_id": msg.ChatMessage.user_id,
            "content": msg.ChatMessage.content,
            "nickname": msg.nickname or ("AI" if msg.ChatMessage.user_id == 0 else ""),
            "username": msg.username or ("AI" if msg.ChatMessage.user_id == 0 else ""),
            "created_at": msg.ChatMessage.created_at.isoformat()
            if msg.ChatMessage.created_at
            else None,
        }
        for msg in msg_result.all()
    ]

    return {
        "code": 200,
        "data": {
            "items": messages,
            "total": total,
            "page": page,
            "page_size": page_size,
        },
    }
