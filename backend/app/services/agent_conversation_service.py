"""数字员工会话持久化服务。

把「数字员工」面板里的对话持久化到数据库（重启不丢、可回看、可切换历史会话），
并向记忆服务提供 LangChain 历史消息，替代原来的进程内短期记忆。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from sqlalchemy import delete, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.models import Agent, AgentConversation, AgentMessage


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _derive_title(text: str) -> str:
    cleaned = " ".join((text or "").split()).strip()
    if not cleaned:
        return "新会话"
    return cleaned[:24] + ("…" if len(cleaned) > 24 else "")


def conversation_to_dict(conv: AgentConversation, *, message_count: int | None = None) -> dict[str, Any]:
    return {
        "id": conv.id,
        "agent_id": conv.agent_id,
        "title": conv.title,
        "last_message_at": conv.last_message_at,
        "created_at": conv.created_at,
        "message_count": message_count,
    }


def message_to_dict(msg: AgentMessage) -> dict[str, Any]:
    return {
        "id": msg.id,
        "role": msg.role,
        "content": msg.content,
        "tools": msg.tools or [],
        "created_at": msg.created_at,
    }


async def get_conversation(
    db: AsyncSession, *, conversation_id: int, user_id: int
) -> AgentConversation | None:
    conv = await db.get(AgentConversation, conversation_id)
    if not conv or conv.user_id != user_id:
        return None
    return conv


async def resolve_conversation(
    db: AsyncSession,
    *,
    user_id: int,
    agent_id: int,
    conversation_id: Optional[int],
    first_message: str = "",
    commit: bool = True,
) -> AgentConversation:
    """返回一个属于该用户+员工的会话；conversation_id 无效或缺失则新建。"""
    if conversation_id is not None:
        conv = await get_conversation(db, conversation_id=conversation_id, user_id=user_id)
        if conv and conv.agent_id == agent_id:
            return conv

    conv = AgentConversation(
        user_id=user_id,
        agent_id=agent_id,
        title=_derive_title(first_message),
        last_message_at=_now(),
    )
    db.add(conv)
    await db.flush()
    if commit:
        await db.commit()
        await db.refresh(conv)
    return conv


async def append_message(
    db: AsyncSession,
    *,
    conversation_id: int,
    role: str,
    content: str,
    tools: list[dict] | None = None,
    commit: bool = True,
) -> AgentMessage:
    msg = AgentMessage(
        conversation_id=conversation_id,
        role=role,
        content=content or "",
        tools=tools or [],
    )
    db.add(msg)
    conv = await db.get(AgentConversation, conversation_id)
    if conv is not None:
        conv.last_message_at = _now()
        # 首条用户消息用来生成标题
        if role == "user" and (not conv.title or conv.title == "新会话"):
            conv.title = _derive_title(content)
    await db.flush()
    if commit:
        await db.commit()
        await db.refresh(msg)
    return msg


async def list_conversations(
    db: AsyncSession, *, user_id: int, agent_id: Optional[int] = None, limit: int = 50
) -> list[dict[str, Any]]:
    stmt = (
        select(AgentConversation, func.count(AgentMessage.id))
        .outerjoin(AgentMessage, AgentMessage.conversation_id == AgentConversation.id)
        .where(AgentConversation.user_id == user_id)
        .group_by(AgentConversation.id)
        .order_by(desc(AgentConversation.last_message_at))
        .limit(limit)
    )
    if agent_id is not None:
        stmt = stmt.where(AgentConversation.agent_id == agent_id)
    rows = (await db.execute(stmt)).all()
    return [conversation_to_dict(conv, message_count=count) for conv, count in rows]


async def get_messages(
    db: AsyncSession, *, conversation_id: int, user_id: int
) -> list[dict[str, Any]] | None:
    conv = await get_conversation(db, conversation_id=conversation_id, user_id=user_id)
    if not conv:
        return None
    rows = (
        await db.execute(
            select(AgentMessage)
            .where(AgentMessage.conversation_id == conversation_id)
            .order_by(AgentMessage.id)
        )
    ).scalars().all()
    return [message_to_dict(m) for m in rows]


async def history_as_lc_messages(
    db: AsyncSession, *, conversation_id: int, window: int = 8
) -> list[BaseMessage]:
    """取最近 window 轮（=window*2 条）历史消息，转换为 LangChain 消息列表。"""
    rows = (
        await db.execute(
            select(AgentMessage)
            .where(AgentMessage.conversation_id == conversation_id)
            .order_by(desc(AgentMessage.id))
            .limit(window * 2)
        )
    ).scalars().all()
    rows.reverse()
    messages: list[BaseMessage] = []
    for row in rows:
        if not (row.content or "").strip():
            continue
        if row.role == "assistant":
            messages.append(AIMessage(content=row.content))
        else:
            messages.append(HumanMessage(content=row.content))
    return messages


async def delete_conversation(db: AsyncSession, *, conversation_id: int, user_id: int) -> bool:
    conv = await get_conversation(db, conversation_id=conversation_id, user_id=user_id)
    if not conv:
        return False
    await db.execute(delete(AgentMessage).where(AgentMessage.conversation_id == conversation_id))
    await db.delete(conv)
    await db.commit()
    return True
