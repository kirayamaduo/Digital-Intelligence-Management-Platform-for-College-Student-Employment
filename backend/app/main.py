"""FastAPI 应用入口"""
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import logging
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
    User,
    UserRole,
    UserStatus,
)
from .services.ws_manager import manager
from .services import relay_service
from .core import runtime_settings
from .skills import builtin_skills  # noqa: register built-in skills at startup
from .api.v1 import auth, users, datacollection, agents, dashboard, chat, moderation, admin, recommend, cleaning_rules, query, portal, resume, knowledge, interview, notifications, friends, applications, favorites, llm_usage, assessment, search, career, workflows, careerloop
from sqlalchemy import select, text
import re
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)


class WebSocketClientError(Exception):
    """A deliberately client-safe WebSocket error message."""


async def persist_chat_message(
    room_id: int,
    user_id: Optional[int],
    content: str,
    run_moderation: bool = False,
    created_at: Optional[datetime] = None,
    message_type: str = "text",
    attachment_url: str = "",
    attachment_name: str = "",
    attachment_size: int = 0,
    reply_to_id: Optional[int] = None,
) -> tuple[int, datetime, dict]:
    """Persist one chat message and optionally run moderation for user messages.

    Returns (message_id, created_at, moderation_result). moderation_result is `{}`
    when moderation didn't run; otherwise it includes `blocked` — True means the
    message was flagged as medium/high risk and hidden pending admin review
    (caller must not broadcast it to the room).
    """
    created_at = created_at or datetime.now(timezone.utc)
    moderation_result: dict = {}
    async with async_session_factory() as session:
        hidden_at: Optional[datetime] = None
        hidden_reason: Optional[str] = None
        if user_id is not None:
            room = await session.get(ChatRoom, room_id)
            if room is not None and not room.is_active:
                hidden_at = datetime.now(timezone.utc)
                hidden_reason = "room_banned"
            else:
                member = (await session.execute(
                    select(ChatRoomMember).where(
                        ChatRoomMember.room_id == room_id,
                        ChatRoomMember.user_id == user_id,
                    )
                )).scalar_one_or_none()
                if member is not None and member.is_muted:
                    hidden_at = datetime.now(timezone.utc)
                    hidden_reason = "member_muted"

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
            message_type=message_type,
            attachment_url=attachment_url,
            attachment_name=attachment_name,
            attachment_size=attachment_size,
            reply_to_id=reply_to_id,
            created_at=created_at,
            hidden_at=hidden_at,
            hidden_reason=hidden_reason,
        )
        session.add(msg)
        await session.flush()

        if run_moderation and user_id is not None and content:
            try:
                from .services.moderation_service import moderate_chat_message

                moderation_result = await moderate_chat_message(
                    session,
                    message_id=msg.id,
                    user_id=user_id,
                    content=content,
                    source="chat",
                )
                # 中/高风险：拦截发送，消息落库但对其他成员隐藏，等管理员审核后再放行。
                if moderation_result.get("blocked") and hidden_at is None:
                    msg.hidden_at = datetime.now(timezone.utc)
                    msg.hidden_reason = "moderation_pending"
            except Exception as exc:
                print(f"[moderation] analyze error: {exc}")

        await session.commit()
        return msg.id, msg.created_at, moderation_result


async def authenticate_ws_user(auth_data: dict) -> tuple[int, str, str, str]:
    # Credentials belong in the first WebSocket frame. Query strings are logged
    # by reverse proxies and can leak otherwise valid bearer tokens.
    token = auth_data.get("token")
    if not token:
        raise WebSocketClientError("未提供认证令牌")

    try:
        payload = decode_token(token)
    except HTTPException as exc:
        raise WebSocketClientError("Token无效或已过期") from exc
    if payload.get("type") != "access":
        raise WebSocketClientError("Token类型错误")

    user_id = int(payload["sub"])
    async with async_session_factory() as session:
        user = await session.get(User, user_id)
        if not user:
            raise WebSocketClientError("用户不存在")
        if user.status != UserStatus.ACTIVE:
            raise WebSocketClientError("账号不可用")
        if int(payload.get("rev", 0)) != int(user.auth_revision or 0):
            raise WebSocketClientError("登录状态已失效，请重新登录")
        return user.id, user.username, user.role.value, (user.avatar or "")


async def ensure_ws_room_access(room_id: int, user_id: int, role: str) -> None:
    async with async_session_factory() as session:
        room = await session.get(ChatRoom, room_id)
        if not room or not room.is_active:
            raise WebSocketClientError("聊天室不存在或已停用")
        if role == UserRole.ADMIN.value:
            return
        result = await session.execute(
            select(ChatRoomMember).where(
                ChatRoomMember.room_id == room_id,
                ChatRoomMember.user_id == user_id,
            )
        )
        if result.scalar_one_or_none() is None:
            raise WebSocketClientError("请先加入该讨论群")


async def _get_room_type(room_id: int) -> str:
    async with async_session_factory() as session:
        room = await session.get(ChatRoom, room_id)
        return room.room_type if room else "group"


async def _load_reply_preview(room_id: int, reply_to_id: Optional[int]) -> Optional[dict]:
    """引用回复：取被引用消息的摘要（撤回/图片时用占位文案），用于广播给前端渲染引用条。"""
    if not reply_to_id:
        return None
    async with async_session_factory() as session:
        quoted = await session.get(ChatMsgModel, reply_to_id)
        if not quoted or quoted.room_id != room_id:
            return None
        sender = await session.get(User, quoted.user_id) if quoted.user_id else None
        is_ai = bool(sender and sender.username == "__ai__")
        if quoted.is_recalled:
            preview = "[消息已撤回]"
        elif quoted.message_type == "image":
            preview = "[图片]"
        elif quoted.message_type == "file":
            preview = "[文件]"
        else:
            preview = quoted.content or ""
        return {
            "id": quoted.id,
            "nickname": "AI" if is_ai else (sender.nickname or sender.username if sender else ""),
            "content": preview,
        }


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
    # Schema migration is a hard startup gate. A partially initialized service
    # must never become healthy or bypass deployment rollback.
    await init_db()
    print("✅ 数据库表与迁移已就绪")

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
app.include_router(careerloop.router)
app.include_router(careerloop.admin_router)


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
            user_id, username, role, avatar = await authenticate_ws_user(auth_data)
            await ensure_ws_room_access(room_id, user_id, role)
        except WebSocketClientError as exc:
            await websocket.send_json({"type": "error", "message": str(exc)})
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        except Exception:
            logger.warning(
                "WebSocket chat authentication/access rejected",
                exc_info=True,
            )
            await websocket.send_json({"type": "error", "message": "认证失败或无权访问该会话"})
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        
        await manager.connect(websocket, room_id, user_id)

        room_type = await _get_room_type(room_id)
        is_single = room_type == "single"

        # Keep group entry quiet: reconnects and room switches otherwise create
        # confusing transient system rows that are not persisted in history.
        
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type", "message")
            
            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue
            
            if msg_type == "recall":
                target_id = data.get("message_id")
                if not target_id:
                    continue
                try:
                    async with async_session_factory() as session:
                        target_msg = await session.get(ChatMsgModel, int(target_id))
                        if not target_msg or target_msg.room_id != room_id:
                            await websocket.send_json({"type": "error", "message": "消息不存在"})
                            continue
                        if target_msg.user_id != user_id and role != UserRole.ADMIN.value:
                            await websocket.send_json({"type": "error", "message": "只能撤回自己发送的消息"})
                            continue
                        if target_msg.is_recalled:
                            continue
                        now = datetime.now(timezone.utc)
                        if (now - target_msg.created_at.replace(tzinfo=timezone.utc)).total_seconds() > 120 and role != UserRole.ADMIN.value:
                            await websocket.send_json({"type": "error", "message": "超过2分钟，消息无法撤回"})
                            continue
                        target_msg.is_recalled = True
                        target_msg.recalled_at = now
                        await session.commit()
                    await manager.broadcast(room_id, {
                        "type": "recall",
                        "id": int(target_id),
                        "room_id": room_id,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    })
                except Exception as exc:
                    print(f"[chat-recall] error: {exc}")
                    await websocket.send_json({"type": "error", "message": "撤回失败，请稍后重试"})
                continue

            if msg_type == "message":
                message_kind = data.get("message_type", "text") or "text"
                content = (data.get("content") or "").strip()
                attachment_url = (data.get("attachment_url") or "").strip()
                attachment_name = (data.get("attachment_name") or "").strip()[:255]
                try:
                    attachment_size = int(data.get("attachment_size") or 0)
                except (TypeError, ValueError):
                    attachment_size = 0
                reply_to_id = data.get("reply_to_id")
                try:
                    reply_to_id = int(reply_to_id) if reply_to_id else None
                except (TypeError, ValueError):
                    reply_to_id = None

                # 禁言校验：被管理员禁言的成员无法在该群发言（管理员本人不受限）
                if role != UserRole.ADMIN.value:
                    async with async_session_factory() as _s:
                        _room = await _s.get(ChatRoom, room_id)
                        if not _room or not _room.is_active:
                            await websocket.send_json({"type": "error", "message": "本群已被管理员封禁，暂停发言"})
                            continue
                        _m = (await _s.execute(
                            select(ChatRoomMember).where(
                                ChatRoomMember.room_id == room_id,
                                ChatRoomMember.user_id == user_id,
                            )
                        )).scalar_one_or_none()
                        if _m is not None and _m.is_muted:
                            await websocket.send_json({"type": "error", "message": "你已被管理员禁言，暂时无法发言"})
                            continue

                if message_kind == "image":
                    if not attachment_url:
                        continue
                elif message_kind == "file":
                    if not attachment_url:
                        continue
                    if not content:
                        content = attachment_name or "文件"
                else:
                    message_kind = "text"
                    if not content:
                        continue
                client_id = data.get("client_id")

                created_at = datetime.now(timezone.utc)
                try:
                    message_id, created_at, moderation_result = await persist_chat_message(
                        room_id=room_id,
                        user_id=user_id,
                        content=content,
                        run_moderation=(message_kind == "text"),
                        created_at=created_at,
                        message_type=message_kind,
                        attachment_url=attachment_url,
                        attachment_name=attachment_name,
                        attachment_size=attachment_size,
                        reply_to_id=reply_to_id,
                    )
                except Exception as exc:
                    print(f"[chat-message-db] save error: {exc}")
                    await websocket.send_json({"type": "error", "message": "消息保存失败，请稍后重试"})
                    continue

                if moderation_result.get("blocked"):
                    # 违规内容：不广播给房间任何人（包括发送者自己看到的消息列表），
                    # 只提醒发送者本人；管理员在审核工作台处理后才会放行或最终驳回。
                    await websocket.send_json({
                        "type": "moderation_blocked",
                        "id": message_id,
                        "client_id": client_id,
                        "risk_category": moderation_result.get("risk_category", ""),
                        "message": "你的发言涉及违规风险，已被系统拦截，需管理员审核通过后才能发送给其他人。",
                    })
                    continue

                reply_preview = await _load_reply_preview(room_id, reply_to_id)

                await manager.broadcast(room_id, {
                    "type": "message",
                    "id": message_id,
                    "room_id": room_id,
                    "user_id": user_id,
                    "username": username,
                    "avatar": avatar,
                    "content": content,
                    "message_type": message_kind,
                    "attachment_url": attachment_url,
                    "attachment_name": attachment_name,
                    "attachment_size": attachment_size,
                    "quote": reply_preview,
                    "timestamp": created_at.isoformat(),
                    "display_order": message_id * 10,
                    "client_id": client_id,
                })

                if is_single:
                    try:
                        notify_content = content or ("[图片]" if message_kind == "image" else "")
                        await _notify_dm_peer(room_id, user_id, username, notify_content)
                    except Exception as exc:
                        print(f"[dm-notify] error: {exc}")

                # --- @数字员工 检测（群聊专用，仅对文本消息生效）---
                mentions = re.findall(r"@(\S+)", content) if content else []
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
                            workflow_result = None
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
                                    is_workflow_bound = agent.role_type == "workflow_runner" or any(
                                        str(skill).startswith("run_workflow:")
                                        for skill in (agent.skills or [])
                                    )
                                    if is_workflow_bound:
                                        await manager.broadcast(room_id, {
                                            "type": "system",
                                            "content": f"{agent.name} 暂不能通过群聊触发：{exc}",
                                            "timestamp": datetime.now(timezone.utc).isoformat(),
                                            "display_order": display_order,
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
                                rid, ts, _ = await persist_chat_message(room_id=room_id, user_id=None, content=persisted)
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
                                rid, ts, _ = await persist_chat_message(room_id=room_id, user_id=None, content=persisted)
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
                            rid, ts, _ = await persist_chat_message(room_id=room_id, user_id=None, content=persisted)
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
                            reply = (reply or "").strip()
                            if not reply:
                                return
                            persisted = f"[{name}] {reply}"
                            rid, ts, _ = await persist_chat_message(room_id=room_id, user_id=None, content=persisted)
                            await manager.broadcast(room_id, {
                                "type": "agent_reply", "id": rid, "agent_name": name,
                                "agent_id": agent_id, "content": persisted, "reply_to": content,
                                "timestamp": ts.isoformat(), "display_order": rid * 10,
                            })

                        for name, reply in result["replies"]:
                            await _broadcast_agent(name, name_to_id.get(name, 0), reply)

                        if result.get("synthesis"):
                            await _broadcast_agent("协调员", 0, result["synthesis"])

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
    except Exception:
        if user_id is not None:
            manager.disconnect(websocket, room_id)
        logger.exception(
            "WebSocket chat failure room_id=%s user_id=%s",
            room_id,
            user_id,
        )
        try:
            await websocket.send_json({"type": "error", "message": "服务异常，请稍后重试"})
        except Exception:
            pass


@app.websocket("/ws/relay-agent")
async def websocket_relay_agent(websocket: WebSocket):
    """管理员本机转发助手（tools/relay_agent/）的长连接：当服务器直连目标站点在网络层
    被屏蔽时，scraper.py 会通过 relay_service 把抓取任务转发给这里在线的助手，用助手所在
    网络的真实出口 IP 完成请求。鉴权走专用的 relay 类型 JWT（见 create_relay_token），
    与登录会话的 access token 完全独立，可在设置页随时重置使旧令牌失效。"""
    await websocket.accept()
    conn_id: Optional[str] = None
    try:
        auth_data = await websocket.receive_json()
        if auth_data.get("type") != "auth":
            await websocket.send_json({"type": "error", "message": "请先认证"})
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        token = auth_data.get("token")
        if not token:
            await websocket.send_json({"type": "error", "message": "未提供认证令牌"})
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        try:
            try:
                payload = decode_token(token)
            except HTTPException as exc:
                raise WebSocketClientError("Token无效或已过期") from exc
            if payload.get("type") != "relay":
                raise WebSocketClientError("Token类型错误")
            current_version = int(runtime_settings.get("relay_token_version", 0) or 0)
            if current_version <= 0 or int(payload.get("ver", -1)) != current_version:
                raise WebSocketClientError("令牌已被重置，请在设置页重新生成")
            user_id = int(payload["sub"])
        except WebSocketClientError as exc:
            await websocket.send_json({"type": "error", "message": str(exc)})
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        except Exception:
            logger.warning("Relay WebSocket authentication rejected", exc_info=True)
            await websocket.send_json({"type": "error", "message": "认证失败"})
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        agent_name = str(auth_data.get("agent_name") or "未命名助手")[:64]
        conn_id = relay_service.registry.register(websocket, agent_name, user_id)
        await websocket.send_json({"type": "auth_ok"})

        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type")
            if msg_type == "ping":
                relay_service.registry.touch(conn_id)
                await websocket.send_json({"type": "pong"})
            elif msg_type == "fetch_result":
                relay_service.registry.touch(conn_id)
                request_id = data.get("request_id")
                if request_id:
                    relay_service.registry.resolve(request_id, {
                        "status_code": data.get("status_code"),
                        "headers": data.get("headers") or {},
                        "text": data.get("text") or "",
                        "error": data.get("error"),
                    })
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("[relay-agent] WebSocket failure")
    finally:
        if conn_id:
            relay_service.registry.unregister(conn_id)


# ---------- 静态文件服务 ----------

static_dir = os.path.join(os.path.dirname(__file__), "static")
os.makedirs(os.path.join(static_dir, "avatars"), exist_ok=True)
os.makedirs(os.path.join(static_dir, "chat_uploads"), exist_ok=True)
# 挂载在 /api/static 而非 /static：nginx 只反代 /api/ 前缀到后端，
# 这样上传的头像/聊天图片无需额外改 nginx 配置即可被公网访问。
app.mount("/api/static", StaticFiles(directory=static_dir), name="static")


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


@app.get("/health/ready")
async def readiness():
    """Deployment readiness: database, required migration and real routes."""
    required_routes = {
        "/api/v1/careerloop/link",
        "/api/v1/careerloop/analysis",
        "/api/v1/admin/careerloop/students/{website_user_id}/interventions",
    }
    registered_routes = {route.path for route in app.routes}
    missing_routes = sorted(required_routes - registered_routes)
    if missing_routes:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="required routes are not ready",
        )

    try:
        async with async_session_factory() as session:
            await session.execute(text("SELECT 1"))
            await session.execute(text("SELECT COUNT(*) FROM external_account_links"))
            await session.execute(text("SELECT COUNT(*) FROM careerloop_link_limit_states"))
            migration_applied = (
                await session.execute(
                    text(
                        "SELECT COUNT(*) FROM schema_migrations "
                        "WHERE revision = :revision"
                    ),
                    {"revision": "20260719_07_careerloop_link_limit_states"},
                )
            ).scalar_one()
    except Exception as exc:  # noqa: BLE001
        # Do not expose driver details or database paths to the public probe.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="database is not ready",
        ) from exc

    if int(migration_applied or 0) != 1:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="required migration is not ready",
        )
    return {
        "status": "ready",
        "checks": {
            "database": "ok",
            "careerloopMigration": "ok",
            "careerloopRoutes": "ok",
        },
    }
