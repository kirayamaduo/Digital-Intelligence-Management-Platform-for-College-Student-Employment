"""LangChain-powered agent memory and context assembly."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, AsyncIterator, Optional

from langchain_core.chat_history import InMemoryChatMessageHistory
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.models import Agent, ChatMessage, User
from ..skills.registry import registry as skill_registry
from .llm_service import llm_service


@dataclass
class AgentRuntimeContext:
    """Context used to produce one agent reply."""

    system_prompt: str
    memory_messages: list[BaseMessage]
    room_context: str
    knowledge_context: str
    tools: list[dict[str, Any]]


class AgentMemoryService:
    """Builds agent prompts with LangChain memory plus live room context."""

    def __init__(self, memory_window: int = 8, room_context_limit: int = 12):
        self.memory_window = memory_window
        self.room_context_limit = room_context_limit
        self._histories: dict[str, InMemoryChatMessageHistory] = {}

    def _memory_key(
        self,
        *,
        agent_id: int,
        user_id: int,
        room_id: Optional[int] = None,
    ) -> str:
        scope = f"room:{room_id}" if room_id is not None else "direct"
        return f"agent:{agent_id}:user:{user_id}:{scope}"

    def _get_history(self, key: str) -> InMemoryChatMessageHistory:
        if key not in self._histories:
            self._histories[key] = InMemoryChatMessageHistory()
        return self._histories[key]

    def _load_memory_messages(self, key: str) -> list[BaseMessage]:
        history = self._get_history(key)
        return list(history.messages[-self.memory_window * 2 :])

    def _save_turn(self, key: str, user_message: str, ai_message: str) -> None:
        history = self._get_history(key)
        history.add_user_message(user_message)
        history.add_ai_message(ai_message)
        if len(history.messages) > self.memory_window * 2:
            history.messages = history.messages[-self.memory_window * 2 :]

    def clear(self) -> None:
        """Clear process-local memories. Intended for tests and admin resets."""
        self._histories.clear()

    async def _load_user_profile(self, db: AsyncSession, user_id: int) -> str:
        user = await db.get(User, user_id)
        if not user:
            return ""

        parts: list[str] = []
        if user.major:
            parts.append(f"专业: {user.major}")
        if user.target_position:
            parts.append(f"目标岗位: {user.target_position}")
        if user.target_city:
            parts.append(f"目标城市: {user.target_city}")
        if user.current_stage:
            parts.append(f"当前阶段: {user.current_stage}")
        if user.skills:
            if isinstance(user.skills, list):
                parts.append(f"技能: {', '.join(str(s) for s in user.skills[:8])}")
            else:
                parts.append(f"技能: {user.skills}")

        if not parts:
            return ""
        return "用户画像信息:\n" + "\n".join(f"- {p}" for p in parts)

    async def _load_room_context(
        self,
        db: AsyncSession,
        room_id: Optional[int],
    ) -> str:
        if room_id is None:
            return ""

        stmt = (
            select(ChatMessage, User.username, User.nickname)
            .join(User, ChatMessage.user_id == User.id)
            .where(ChatMessage.room_id == room_id)
            .order_by(desc(ChatMessage.created_at), desc(ChatMessage.id))
            .limit(self.room_context_limit)
        )
        rows = (await db.execute(stmt)).all()
        if not rows:
            return ""

        lines: list[str] = []
        for msg, username, nickname in reversed(rows):
            display_name = nickname or username or f"用户{msg.user_id}"
            content = (msg.content or "").strip().replace("\n", " ")
            if len(content) > 220:
                content = content[:217] + "..."
            lines.append(f"{display_name}: {content}")

        return (
            "最近群聊上下文（自动抓取，越靠后越新）:\n"
            + "\n".join(f"- {line}" for line in lines)
        )

    async def _load_knowledge_context(self, db: AsyncSession, agent: Agent, question: str) -> str:
        rag_roles = {
            "policy_analyst",
            "data_analyst",
            "resume_advisor",
            "interview_coach",
            "career_planner",
            "city_salary_advisor",
            "data_fetcher",
            "knowledge_rag_specialist",
        }
        agent_skills = agent.skills or []
        if agent.role_type not in rag_roles and "search_knowledge_base" not in agent_skills:
            return ""
        if not (question or "").strip():
            return ""
        try:
            from ..services.knowledge_index_service import search_knowledge

            hits = await search_knowledge(db, question, top_k=4)
        except Exception as exc:  # noqa: BLE001
            print(f"[rag] knowledge context skipped: {exc}")
            return ""
        if not hits:
            return ""
        lines = []
        for hit in hits:
            title = hit.get("title") or f"{hit.get('source_type', 'source')}:{hit.get('source_id', '')}"
            content = (hit.get("content") or "").strip().replace("\n", " ")
            lines.append(f"- {title}: {content[:260]}")
        return "知识库命中片段（仅作依据，不能编造未命中的政策/岗位事实）:\n" + "\n".join(lines)

    def _build_tools(self, agent: Agent) -> list[dict[str, Any]]:
        agent_skills = agent.skills or []
        tools: list[dict[str, Any]] = []
        for skill in skill_registry.list_skills():
            if not agent_skills or skill["name"] in agent_skills:
                tools.append(
                    {
                        "type": "function",
                        "function": {
                            "name": skill["name"],
                            "description": skill["description"],
                            "parameters": skill.get("parameters", {}),
                        },
                    }
                )
        return tools

    async def build_context(
        self,
        *,
        db: AsyncSession,
        agent: Agent,
        user_id: int,
        room_id: Optional[int] = None,
        question: str = "",
        history_messages: Optional[list[BaseMessage]] = None,
    ) -> AgentRuntimeContext:
        profile_context = await self._load_user_profile(db, user_id)
        room_context = await self._load_room_context(db, room_id)
        knowledge_context = await self._load_knowledge_context(db, agent, question)
        memory_key = self._memory_key(
            agent_id=agent.id,
            user_id=user_id,
            room_id=room_id,
        )
        # history_messages is not None → memory is managed by the caller (DB-backed
        # agent conversations); otherwise fall back to process-local short memory.
        memory_messages = (
            history_messages
            if history_messages is not None
            else self._load_memory_messages(memory_key)
        )

        base_prompt = agent.system_prompt or (
            f"你是{agent.name}，一个专注于{agent.role_type}的 AI 助手。"
        )
        system_parts = [
            base_prompt,
            f"你的角色类型是 {agent.role_type}。请基于你的专业领域回答用户问题。",
            "请用中文、专业且友好的语气回答。",
            "默认输出干净文本，不要使用 Markdown 粗体星号、装饰性分隔线或无意义符号。",
            "你可以结合用户画像、短期记忆、群聊上下文和工具结果，但不要编造不存在的数据。",
        ]
        if profile_context:
            system_parts.append(profile_context)
        if room_context:
            system_parts.append(room_context)
        if knowledge_context:
            system_parts.append(knowledge_context)
        system_parts.append(
            "当用户追问“刚才/他们/上面/这个”等指代内容时，优先参考短期记忆和最近群聊上下文。"
        )

        return AgentRuntimeContext(
            system_prompt="\n\n".join(system_parts),
            memory_messages=memory_messages,
            room_context=room_context,
            knowledge_context=knowledge_context,
            tools=self._build_tools(agent),
        )

    def _to_openai_messages(self, messages: list[BaseMessage]) -> list[dict[str, str]]:
        converted: list[dict[str, str]] = []
        for msg in messages:
            content = msg.content
            if not isinstance(content, str):
                content = json.dumps(content, ensure_ascii=False)
            if isinstance(msg, SystemMessage):
                role = "system"
            elif isinstance(msg, AIMessage):
                role = "assistant"
            elif isinstance(msg, HumanMessage):
                role = "user"
            else:
                role = "user"
            converted.append({"role": role, "content": content})
        return converted

    async def chat_with_agent(
        self,
        *,
        db: AsyncSession,
        agent: Agent,
        user_id: int,
        message: str,
        room_id: Optional[int] = None,
        provider: Optional[str] = None,
        history_messages: Optional[list[BaseMessage]] = None,
    ) -> str:
        if agent.role_type == "persona_analyst":
            return await self._chat_with_persona_agent(agent=agent, user_id=user_id, message=message)

        memory_key = self._memory_key(
            agent_id=agent.id,
            user_id=user_id,
            room_id=room_id,
        )
        context = await self.build_context(
            db=db,
            agent=agent,
            user_id=user_id,
            room_id=room_id,
            question=message,
            history_messages=history_messages,
        )

        prompt = ChatPromptTemplate.from_messages(
            [
                ("system", "{system_prompt}"),
                MessagesPlaceholder("history"),
                ("human", "{question}"),
            ]
        )
        prompt_value = prompt.invoke(
            {
                "system_prompt": context.system_prompt,
                "history": context.memory_messages,
                "question": message,
            }
        )

        reply = await llm_service.chat(
            messages=self._to_openai_messages(prompt_value.to_messages()),
            provider=provider,
            temperature=agent.temperature or 0.7,
            tools=context.tools or None,
            model=agent.model or None,
            source="agent",
        )
        # 由调用方托管历史（DB 会话）时不写进程内记忆，避免重复。
        if history_messages is None:
            self._save_turn(memory_key, message, reply)
        return reply

    async def stream_with_agent(
        self,
        *,
        db: AsyncSession,
        agent: Agent,
        user_id: int,
        message: str,
        room_id: Optional[int] = None,
        provider: Optional[str] = None,
        emit_tool_events: bool = False,
        history_messages: Optional[list[BaseMessage]] = None,
    ) -> AsyncIterator[Any]:
        memory_key = self._memory_key(
            agent_id=agent.id,
            user_id=user_id,
            room_id=room_id,
        )
        context = await self.build_context(
            db=db,
            agent=agent,
            user_id=user_id,
            room_id=room_id,
            question=message,
            history_messages=history_messages,
        )

        prompt = ChatPromptTemplate.from_messages(
            [
                ("system", "{system_prompt}"),
                MessagesPlaceholder("history"),
                ("human", "{question}"),
            ]
        )
        prompt_value = prompt.invoke(
            {
                "system_prompt": context.system_prompt,
                "history": context.memory_messages,
                "question": message,
            }
        )

        chunks: list[str] = []
        async for chunk in llm_service.stream_chat(
            messages=self._to_openai_messages(prompt_value.to_messages()),
            provider=provider,
            temperature=agent.temperature or 0.7,
            tools=context.tools or None,
            model=agent.model or None,
            source="agent",
            emit_tool_events=emit_tool_events,
        ):
            if isinstance(chunk, dict):
                # Structured stream event (e.g. tool trace) — pass through, not part of the reply text.
                yield chunk
                continue
            chunks.append(chunk)
            yield chunk

        reply = "".join(chunks).strip()
        # 由调用方托管历史（DB 会话）时不写进程内记忆，避免重复。
        if reply and history_messages is None:
            self._save_turn(memory_key, message, reply)

    def _infer_persona_data_type(self, message: str) -> str:
        lowered = message.lower()
        if any(keyword in message for keyword in ("简历", "教育经历", "项目经历", "工作经历")):
            return "resume_text"
        if any(keyword in message for keyword in ("搜索", "查询", "查找", "搜")):
            return "search_query"
        if any(keyword in message for keyword in ("点击", "浏览", "收藏", "投递", "行为")):
            return "action_log"
        if any(keyword in lowered for keyword in ("resume", "cv")):
            return "resume_text"
        return "chat_log"

    async def _chat_with_persona_agent(self, *, agent: Agent, user_id: int, message: str) -> str:
        from datetime import datetime, timezone

        try:
            result = await skill_registry.execute(
                "analyze_user_persona",
                data_type=self._infer_persona_data_type(message),
                raw_content=message,
                timestamp=datetime.now(timezone.utc).isoformat(),
            )
        except Exception as exc:  # noqa: BLE001
            return f"画像分析暂时失败：{exc}"

        matrix = result.get("tag_matrix") if isinstance(result, dict) else None
        if not matrix and isinstance(result, dict):
            raw_matrix = result.get("matrix")
            if isinstance(raw_matrix, dict):
                matrix = []
                for category, values in raw_matrix.items():
                    if isinstance(values, list):
                        for value in values:
                            if isinstance(value, dict):
                                matrix.append({"category": category, **value})
                            else:
                                matrix.append({"category": category, "tag": str(value)})
                    elif values:
                        matrix.append({"category": category, "tag": str(values)})
        if not matrix:
            return "我已经收到这段信息，但暂时没有抽取出稳定画像标签。可以补充你的目标岗位、城市、项目经历或近期搜索内容。"
        highlights = []
        for item in matrix[:6]:
            tag = item.get("tag") or item.get("name") or item.get("label")
            category = item.get("category") or item.get("dimension") or "画像"
            confidence = item.get("confidence")
            if tag:
                suffix = f"（置信度 {confidence}）" if confidence is not None else ""
                highlights.append(f"- {category}: {tag}{suffix}")
        if not highlights:
            highlights.append("- 已记录新的画像证据，等待更多行为数据提升置信度")
        return "已基于当前用户自己的信息更新画像标签：\n" + "\n".join(highlights)


agent_memory_service = AgentMemoryService()
