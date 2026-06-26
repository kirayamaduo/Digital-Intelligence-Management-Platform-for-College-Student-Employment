"""FastAPI 应用入口"""
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import os

from .core.config import settings
from .db.database import init_db, close_db, async_session_factory
from .models import models  # noqa: ensure all models imported
from .core.security import decode_token, hash_password
from .models.models import (
    Agent as AgentModel,
    ChatMessage as ChatMsgModel,
    ChatRoom,
    ChatRoomMember,
    ModerationRecord,
    User,
    UserRole,
    UserStatus,
)
from .services.ws_manager import manager
from .skills import builtin_skills  # noqa: register built-in skills at startup
from .api.v1 import auth, users, datacollection, agents, dashboard, chat, moderation, admin, recommend, cleaning_rules, query, portal
from .ai.llm_service import llm_service
from sqlalchemy import select
import re
from datetime import datetime, timezone
from typing import Optional


async def persist_chat_message(
    room_id: int,
    user_id: Optional[int],
    content: str,
    run_moderation: bool = False,
    created_at: Optional[datetime] = None,
) -> tuple[int, datetime]:
    """Persist one chat message and optionally run moderation for user messages."""
    created_at = created_at or datetime.now(timezone.utc)
    async with async_session_factory() as session:
        stored_user_id = user_id
        if stored_user_id is None:
            result = await session.execute(select(User).where(User.username == "__ai__"))
            ai_user = result.scalar_one_or_none()
            if ai_user is None:
                ai_user = User(
                    username="__ai__",
                    email="ai@system.local",
                    hashed_password=hash_password("__system_ai_no_login__"),
                    nickname="AI",
                    role=UserRole.USER,
                    status=UserStatus.DISABLED,
                )
                session.add(ai_user)
                await session.flush()
            else:
                ai_user.status = UserStatus.DISABLED
                ai_user.role = UserRole.USER
                if ai_user.hashed_password == "system":
                    ai_user.hashed_password = hash_password("__system_ai_no_login__")
            stored_user_id = ai_user.id

        msg = ChatMsgModel(
            room_id=room_id,
            user_id=stored_user_id,
            content=content,
            created_at=created_at,
        )
        session.add(msg)
        await session.flush()

        if run_moderation and user_id is not None:
            try:
                from .skills.registry import registry
                safety_result = await registry.execute("analyze_message_safety", content=content)
                risk_level = safety_result.get("risk_level", "normal")
                if risk_level != "normal":
                    session.add(ModerationRecord(
                        message_id=msg.id,
                        risk_level=risk_level,
                        risk_category=safety_result.get("risk_category", ""),
                        analysis=safety_result.get("analysis", ""),
                    ))
            except Exception as exc:
                print(f"[moderation] analyze error: {exc}")

        await session.commit()
        return msg.id, msg.created_at


async def authenticate_ws_user(websocket: WebSocket, auth_data: dict) -> tuple[int, str, str]:
    token = websocket.query_params.get("token") or auth_data.get("token")
    if not token:
        raise ValueError("未提供认证令牌")

    payload = decode_token(token)
    if payload.get("type") != "access":
        raise ValueError("Token类型错误")

    user_id = int(payload["sub"])
    async with async_session_factory() as session:
        user = await session.get(User, user_id)
        if not user:
            raise ValueError("用户不存在")
        if user.status != UserStatus.ACTIVE:
            raise ValueError("账号不可用")
        return user.id, user.username, user.role.value


async def ensure_ws_room_access(room_id: int, user_id: int, role: str) -> None:
    async with async_session_factory() as session:
        room = await session.get(ChatRoom, room_id)
        if not room or not room.is_active:
            raise ValueError("聊天室不存在或已停用")
        if role == UserRole.ADMIN.value:
            return
        result = await session.execute(
            select(ChatRoomMember).where(
                ChatRoomMember.room_id == room_id,
                ChatRoomMember.user_id == user_id,
            )
        )
        if result.scalar_one_or_none() is None:
            raise ValueError("请先加入该讨论群")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    # Startup
    print(f"🚀 {settings.APP_NAME} v{settings.APP_VERSION} starting...")
    try:
        await init_db()
        print("✅ 数据库表已就绪")
    except Exception as e:
        print(f"⚠️ 数据库初始化警告: {e}")
        print("   -- 请确保MySQL已启动，或使用SQLite fallback模式")
    yield
    # Shutdown
    await close_db()
    print("👋 应用已关闭")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register API routers
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(datacollection.router)
app.include_router(agents.router)
app.include_router(dashboard.router)
app.include_router(chat.router)
app.include_router(moderation.router)
app.include_router(admin.router)
app.include_router(recommend.router)
app.include_router(cleaning_rules.router)
app.include_router(query.router)
app.include_router(portal.router)


# ---------- WebSocket 端点 ----------

@app.websocket("/ws/chat/{room_id}")
async def websocket_chat(websocket: WebSocket, room_id: int):
    """WebSocket聊天端点"""
    await websocket.accept()
    user_id: Optional[int] = None
    username = "用户"
    
    try:
        # Wait for auth message first
        auth_data = await websocket.receive_json()
        if auth_data.get("type") != "auth":
            await websocket.send_json({"type": "error", "message": "请先认证"})
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        try:
            user_id, username, role = await authenticate_ws_user(websocket, auth_data)
            await ensure_ws_room_access(room_id, user_id, role)
        except Exception as exc:
            await websocket.send_json({"type": "error", "message": str(exc)})
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        
        await manager.connect(websocket, room_id, user_id)
        
        # Notify room
        await manager.broadcast(room_id, {
            "type": "system",
            "content": f"{username} 加入了聊天室",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type", "message")
            
            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue
            
            if msg_type == "message":
                content = data.get("content", "").strip()
                if not content:
                    continue

                created_at = datetime.now(timezone.utc)
                try:
                    message_id, created_at = await persist_chat_message(
                        room_id=room_id,
                        user_id=user_id,
                        content=content,
                        run_moderation=True,
                        created_at=created_at,
                    )
                except Exception as exc:
                    print(f"[chat-message-db] save error: {exc}")
                    await websocket.send_json({"type": "error", "message": "消息保存失败，请稍后重试"})
                    continue

                await manager.broadcast(room_id, {
                    "type": "message",
                    "id": message_id,
                    "room_id": room_id,
                    "user_id": user_id,
                    "username": username,
                    "content": content,
                    "timestamp": created_at.isoformat(),
                    "display_order": message_id * 10,
                })
                
                # --- @机器人 检测 ---
                # 格式: @机器人名 问题内容
                mention_match = re.match(r"^@(\S+)\s*(.*)", content)
                
                if mention_match:
                    agent_name = mention_match.group(1)
                    question = mention_match.group(2) or "你好"
                    
                    try:
                        # 查找Agent：遍历所有在线Agent对比名称
                        found_agent = None
                        async with async_session_factory() as session:
                            result = await session.execute(
                                select(AgentModel).where(AgentModel.status == "active")
                            )
                            for agent in result.scalars():
                                if agent.name == agent_name:
                                    found_agent = agent
                                    break
                        
                        if found_agent:
                            sp = found_agent.system_prompt or f"你是{found_agent.name}，一个AI助手。"
                            
                            # 获取用户画像（用独立session）
                            try:
                                async with async_session_factory() as sess2:
                                    user_result = await sess2.execute(select(User).where(User.id == user_id))
                                    u = user_result.scalar_one_or_none()
                                    if u:
                                        parts = []
                                        if u.major: parts.append(f"专业：{u.major}")
                                        if u.target_position: parts.append(f"目标岗位：{u.target_position}")
                                        if u.target_city: parts.append(f"目标城市：{u.target_city}")
                                        if parts:
                                            sp += "\n用户背景：" + "，".join(parts)
                            except Exception as exc:
                                print(f"[chat-profile] load error: {exc}")
                            
                            reply = await llm_service.chat(
                                messages=[{"role": "system", "content": sp}, {"role": "user", "content": question}],
                                provider="deepseek", temperature=found_agent.temperature or 0.7,
                            )

                            reply_created_at = datetime.now(timezone.utc)
                            persisted_reply = f"[{found_agent.name}] {reply}"
                            try:
                                reply_id, reply_created_at = await persist_chat_message(
                                    room_id=room_id,
                                    user_id=None,
                                    content=persisted_reply,
                                    created_at=reply_created_at,
                                )
                            except Exception as exc:
                                print(f"[agent-reply-db] save error: {exc}")
                                await manager.broadcast(
                                    room_id,
                                    {
                                        "type": "system",
                                        "content": "AI助手回复保存失败，请稍后重试",
                                        "timestamp": datetime.now(timezone.utc).isoformat(),
                                    },
                                )
                                continue
                             
                            await manager.broadcast(room_id, {"type": "agent_reply", "id": reply_id, "agent_name": found_agent.name, "agent_id": found_agent.id, "content": persisted_reply, "reply_to": content, "timestamp": reply_created_at.isoformat(), "display_order": reply_id * 10})
                            await manager.broadcast(room_id, {"type": "system", "content": f"{username} @了 {found_agent.name}", "timestamp": datetime.now(timezone.utc).isoformat()})
                            
                        else:
                            await manager.broadcast(room_id, {"type": "system", "content": f"未找到可用的AI助手「{agent_name}」", "timestamp": datetime.now(timezone.utc).isoformat()})
                    except Exception as e:
                        print(f"@mention error: {e}")
                        import traceback
                        traceback.print_exc()
                        try:
                            await manager.broadcast(room_id, {"type": "system", "content": f"AI助手响应异常，请稍后重试", "timestamp": datetime.now(timezone.utc).isoformat()})
                        except Exception:
                            pass
    
    except WebSocketDisconnect:
        if user_id is not None:
            manager.disconnect(websocket, room_id)
        await manager.broadcast(room_id, {
            "type": "system",
            "content": f"用户离开了聊天室",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
    except Exception as e:
        if user_id is not None:
            manager.disconnect(websocket, room_id)
        print(f"WebSocket error: {e}")
        try:
            await websocket.send_json({"type": "error", "message": f"服务异常: {str(e)[:100]}"})
        except Exception:
            pass


# ---------- 静态文件服务 ----------

static_dir = os.path.join(os.path.dirname(__file__), "static")
os.makedirs(static_dir, exist_ok=True)
app.mount("/static", StaticFiles(directory=static_dir), name="static")


# ---------- 根路由 ----------

@app.get("/")
async def root():
    return {
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "docs": "/docs",
        "status": "running",
    }


@app.get("/health")
async def health():
    return {"status": "healthy", "timestamp": str(__import__("datetime").datetime.now())}
