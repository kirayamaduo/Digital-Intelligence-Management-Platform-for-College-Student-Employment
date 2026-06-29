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
from .api.v1 import auth, users, datacollection, agents, dashboard, chat, moderation, admin, recommend, cleaning_rules, query, portal, resume, knowledge, interview, notifications, friends, applications, favorites, llm_usage, assessment, search, career, workflows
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


async def _get_room_type(room_id: int) -> str:
    async with async_session_factory() as session:
        room = await session.get(ChatRoom, room_id)
        return room.room_type if room else "group"


async def _notify_dm_peer(room_id: int, sender_id: int, sender_name: str, content: str) -> None:
    """单聊消息：对方不在线时推送站内通知。"""
    async with async_session_factory() as session:
        peer_row = await session.execute(
            select(ChatRoomMember.user_id).where(
                ChatRoomMember.room_id == room_id,
                ChatRoomMember.user_id != sender_id,
            ).limit(1)
        )
        peer_id = peer_row.scalar_one_or_none()
        if not peer_id or manager.is_user_in_room(room_id, peer_id):
            return
        from .services.notification_service import notify
        preview = content if len(content) <= 80 else content[:77] + "…"
        await notify(
            session, peer_id,
            title=f"{sender_name} 发来私信",
            content=preview,
            ntype="system",
            link=f"/chat?dm={room_id}",
        )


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

    # 载入持久化系统设置（provider/模型/匹配规则等）
    try:
        from .core import runtime_settings
        await runtime_settings.load(async_session_factory)
    except Exception as e:
        print(f"⚠️ 系统设置载入警告: {e}")

    # 自愈：确保默认数字员工存在（含资料查询员等），旧库也会自动补齐
    try:
        from .ai.default_agents import ensure_default_agents
        added = await ensure_default_agents(async_session_factory)
        if added:
            print(f"✅ 默认数字员工已补齐 {added} 个")
    except Exception as e:
        print(f"⚠️ 默认数字员工初始化警告: {e}")

    # 启动数据采集定时调度器（按数据源 frequency 自动采集）
    try:
        from .services.workflow_service import ensure_default_workflows
        added = await ensure_default_workflows(async_session_factory)
        if added:
            print(f"default workflows added: {added}")
    except Exception as e:
        print(f"default workflow init warning: {e}")

    try:
        from .services import scheduler
        scheduler.start()
    except Exception as e:
        print(f"⚠️ 调度器启动警告: {e}")

    yield
    # Shutdown
    try:
        from .services import scheduler
        scheduler.shutdown()
    except Exception:
        pass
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
app.include_router(resume.router)
app.include_router(knowledge.router)
app.include_router(interview.router)
app.include_router(notifications.router)
app.include_router(friends.router)
app.include_router(applications.router)
app.include_router(favorites.router)
app.include_router(llm_usage.router)
app.include_router(assessment.router)
app.include_router(search.router)
app.include_router(career.router)
app.include_router(workflows.router)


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

        room_type = await _get_room_type(room_id)
        is_single = room_type == "single"

        # 群聊才广播加入提示
        if not is_single:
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

                if is_single:
                    try:
                        await _notify_dm_peer(room_id, user_id, username, content)
                    except Exception as exc:
                        print(f"[dm-notify] error: {exc}")
                
                # --- @数字员工 检测（群聊专用）---
                mentions = re.findall(r"@(\S+)", content)
                if mentions and not is_single:
                    try:
                        async with async_session_factory() as session:
                            rows = (
                                await session.execute(
                                    select(AgentModel).where(AgentModel.status == "active")
                                )
                            ).scalars().all()

                        from .ai.multi_agent import collaborate, is_team_trigger
                        from .ai.request_context import set_request_context

                        # @团队 / @全体 → 自动组队：由协调员从面向用户的在岗员工里挑选（排除后台审核员）
                        team_mode = is_team_trigger(mentions)
                        if team_mode:
                            candidates = [a for a in rows if a.role_type != "safety_auditor"]
                        else:
                            candidates = [a for a in rows if f"@{a.name}" in content]
                        if not candidates:
                            await manager.broadcast(room_id, {"type": "system", "content": "未找到可用的AI助手", "timestamp": datetime.now(timezone.utc).isoformat()})
                            continue

                        question = content
                        for a in rows:
                            question = question.replace(f"@{a.name}", "")
                        question = re.sub(r"@\S+", "", question).strip() or "你好"

                        set_request_context(user_id, room_id, "chat")
                        name_to_id = {a.name: a.id for a in rows}

                        if len(candidates) == 1 and not team_mode:
                            agent = candidates[0]
                            client_id = f"agent-{message_id}-{agent.id}"
                            display_order = message_id * 10 + 1
                            from .services.workflow_service import run_agent_bound_workflow
                            async with async_session_factory() as session:
                                try:
                                    workflow_result = await run_agent_bound_workflow(
                                        session,
                                        agent=agent,
                                        user_id=user_id,
                                        query=question,
                                        trigger_mode="chat_mention",
                                        room_id=room_id,
                                    )
                                except ValueError as exc:
                                    await manager.broadcast(room_id, {
                                        "type": "system",
                                        "content": f"{agent.name} 暂不能通过群聊触发：{exc}",
                                        "timestamp": datetime.now(timezone.utc).isoformat(),
                                    })
                                    continue
                            if workflow_result:
                                await manager.broadcast(room_id, {
                                    "type": "agent_reply_start",
                                    "client_id": client_id,
                                    "agent_name": agent.name,
                                    "agent_id": agent.id,
                                    "content": "",
                                    "reply_to": content,
                                    "timestamp": datetime.now(timezone.utc).isoformat(),
                                    "display_order": display_order,
                                })
                                reply = workflow_result.get("natural_language_advice", "") or "工作流已完成，但暂无可展示建议。"
                                persisted = f"[{agent.name}] {reply}"
                                rid, ts = await persist_chat_message(room_id=room_id, user_id=None, content=persisted)
                                await manager.broadcast(room_id, {
                                    "type": "agent_reply_done",
                                    "client_id": client_id,
                                    "id": rid,
                                    "agent_name": agent.name,
                                    "agent_id": agent.id,
                                    "content": persisted,
                                    "reply_to": content,
                                    "timestamp": ts.isoformat(),
                                    "display_order": display_order,
                                })
                                await manager.broadcast(room_id, {
                                    "type": "system",
                                    "content": f"{username} @了 {agent.name}",
                                    "timestamp": datetime.now(timezone.utc).isoformat(),
                                })
                                continue
                            if agent.role_type == "workflow_policy_job_recommender":
                                await manager.broadcast(room_id, {
                                    "type": "agent_reply_start",
                                    "client_id": client_id,
                                    "agent_name": agent.name,
                                    "agent_id": agent.id,
                                    "content": "",
                                    "reply_to": content,
                                    "timestamp": datetime.now(timezone.utc).isoformat(),
                                    "display_order": display_order,
                                })
                                async with async_session_factory() as session:
                                    from .services.workflow_service import run_policy_job_workflow
                                    result = await run_policy_job_workflow(
                                        session,
                                        user_id=user_id,
                                        query=question,
                                        trigger_mode="chat_mention",
                                        room_id=room_id,
                                    )
                                reply = result.get("natural_language_advice", "") or "工作流已完成，但暂无可展示建议。"
                                persisted = f"[{agent.name}] {reply}"
                                rid, ts = await persist_chat_message(room_id=room_id, user_id=None, content=persisted)
                                await manager.broadcast(room_id, {
                                    "type": "agent_reply_done",
                                    "client_id": client_id,
                                    "id": rid,
                                    "agent_name": agent.name,
                                    "agent_id": agent.id,
                                    "content": persisted,
                                    "reply_to": content,
                                    "timestamp": ts.isoformat(),
                                    "display_order": display_order,
                                })
                                await manager.broadcast(room_id, {
                                    "type": "system",
                                    "content": f"{username} @了 {agent.name}",
                                    "timestamp": datetime.now(timezone.utc).isoformat(),
                                })
                                continue
                            await manager.broadcast(room_id, {
                                "type": "agent_reply_start",
                                "client_id": client_id,
                                "agent_name": agent.name,
                                "agent_id": agent.id,
                                "content": "",
                                "reply_to": content,
                                "timestamp": datetime.now(timezone.utc).isoformat(),
                                "display_order": display_order,
                            })

                            from .ai.agent_memory_service import agent_memory_service
                            reply_parts: list[str] = []
                            async with async_session_factory() as session:
                                async for chunk in agent_memory_service.stream_with_agent(
                                    db=session,
                                    agent=agent,
                                    user_id=user_id,
                                    message=question,
                                    room_id=room_id,
                                    provider=None,
                                ):
                                    if not chunk:
                                        continue
                                    reply_parts.append(chunk)
                                    await manager.broadcast(room_id, {
                                        "type": "agent_reply_delta",
                                        "client_id": client_id,
                                        "agent_name": agent.name,
                                        "agent_id": agent.id,
                                        "delta": chunk,
                                        "timestamp": datetime.now(timezone.utc).isoformat(),
                                        "display_order": display_order,
                                    })

                            reply = "".join(reply_parts).strip() or "（无回复）"
                            persisted = f"[{agent.name}] {reply}"
                            rid, ts = await persist_chat_message(room_id=room_id, user_id=None, content=persisted)
                            await manager.broadcast(room_id, {
                                "type": "agent_reply_done",
                                "client_id": client_id,
                                "id": rid,
                                "agent_name": agent.name,
                                "agent_id": agent.id,
                                "content": persisted,
                                "reply_to": content,
                                "timestamp": ts.isoformat(),
                                "display_order": display_order,
                            })

                            await manager.broadcast(room_id, {
                                "type": "system",
                                "content": f"{username} @了 {agent.name}",
                                "timestamp": datetime.now(timezone.utc).isoformat(),
                            })
                            continue

                        result = await collaborate(candidates, user_id, question, room_id, origin="chat")

                        # 多人协作：先广播协调员的分工计划
                        if result.get("subtasks"):
                            plan_lines = "\n".join(f"· {n}：{st}" for n, st in result["subtasks"])
                            await manager.broadcast(room_id, {
                                "type": "system",
                                "content": f"协调员已组建团队并分工：\n{plan_lines}",
                                "timestamp": datetime.now(timezone.utc).isoformat(),
                            })

                        async def _broadcast_agent(name: str, agent_id: int, reply: str):
                            persisted = f"[{name}] {reply}"
                            rid, ts = await persist_chat_message(room_id=room_id, user_id=None, content=persisted)
                            await manager.broadcast(room_id, {
                                "type": "agent_reply", "id": rid, "agent_name": name,
                                "agent_id": agent_id, "content": persisted, "reply_to": content,
                                "timestamp": ts.isoformat(), "display_order": rid * 10,
                            })

                        for name, reply in result["replies"]:
                            await _broadcast_agent(name, name_to_id.get(name, 0), reply)

                        if result.get("synthesis"):
                            await _broadcast_agent("协调员", 0, result["synthesis"])

                        mentioned_names = "、".join(a.name for a in candidates)
                        await manager.broadcast(room_id, {"type": "system", "content": f"{username} @了 {mentioned_names}", "timestamp": datetime.now(timezone.utc).isoformat()})
                        continue
                    except Exception as e:
                        print(f"@mention error: {e}")
                        import traceback
                        traceback.print_exc()
                        try:
                            await manager.broadcast(room_id, {"type": "system", "content": "AI助手响应异常，请稍后重试", "timestamp": datetime.now(timezone.utc).isoformat()})
                        except Exception:
                            pass
    
    except WebSocketDisconnect:
        if user_id is not None:
            manager.disconnect(websocket, room_id)
        if user_id is not None:
            rt = await _get_room_type(room_id)
            if rt != "single":
                await manager.broadcast(room_id, {
                    "type": "system",
                    "content": "用户离开了聊天室",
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
