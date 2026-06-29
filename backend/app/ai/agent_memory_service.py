"""LangChain-powered agent memory and context assembly."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Optional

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

    async def _load_knowledge_context(
        self,
        db: AsyncSession,
        agent: Agent,
        question: str,
    ) -> str:
        rag_roles = {
            "policy_analyst",
            "data_analyst",
            "resume_advisor",
            "interview_coach",
            "career_planner",
            "city_salary_advisor",
            "data_fetcher",
        }
        agent_skills = agent.skills or []
        if agent.role_type not in rag_roles and "search_knowledge_base" not in agent_skills:
            return ""
        if not (question or "").strip():
            return ""

        try:
            from ..services.knowledge_index_service import search_knowledge

            hits = await search_knowledge(db, question, top_k=4)
        except Exception as exc:
            print(f"[rag] knowledge context skipped: {exc}")
            return ""

        if not hits:
            return ""

        lines: list[str] = []
        for idx, hit in enumerate(hits, 1):
            content = (hit.get("content") or "").strip().replace("\n", " ")
            if len(content) > 360:
                content = content[:357] + "..."
            source = f"{hit.get('source_type')}#{hit.get('source_id')}"
            title = hit.get("title") or source
            url = hit.get("source_url") or ""
            heading = f"[{idx}] {title} ({source}, score={hit.get('score')})"
            if url:
                heading += f" {url}"
            lines.append(f"{heading}\n{content}")

        return (
            "知识库检索片段（自动召回，用于事实依据；若与问题无关请忽略，不要编造未出现的信息）：\n"
            + "\n".join(lines)
        )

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
    ) -> AgentRuntimeContext:
        profile_context = await self._load_user_profile(db, user_id)
        room_context = await self._load_room_context(db, room_id)
        knowledge_context = await self._load_knowledge_context(db, agent, question)
        memory_key = self._memory_key(
            agent_id=agent.id,
            user_id=user_id,
            room_id=room_id,
        )

        base_prompt = agent.system_prompt or (
            f"你是{agent.name}，一个专注于{agent.role_type}的 AI 助手。"
        )
        system_parts = [
            base_prompt,
            f"你的角色类型是 {agent.role_type}。请基于你的专业领域回答用户问题。",
            "请用中文、专业且友好的语气回答。",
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
            memory_messages=self._load_memory_messages(memory_key),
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
    ) -> str:
        if agent.role_type == "persona_analyst":
            return await self._chat_with_persona_agent(
                agent=agent,
                user_id=user_id,
                message=message,
            )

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
        )
        self._save_turn(memory_key, message, reply)
        return reply

    def _infer_persona_data_type(self, message: str) -> str:
        lowered = message.lower()
        if any(keyword in message for keyword in ("简历", "教育经历", "项目经历", "工作经历")):
            return "resume_text"
        if any(keyword in message for keyword in ("搜索", "查了", "关键词", "query")):
            return "search_query"
        if any(keyword in lowered for keyword in ("click_", "view_", "apply_", "action_log")):
            return "action_log"
        return "chat_log"

    async def _chat_with_persona_agent(self, *, agent: Agent, user_id: int, message: str) -> str:
        from datetime import datetime, timezone

        result = await skill_registry.execute(
            "analyze_user_persona",
            data_type=self._infer_persona_data_type(message),
            raw_content=message,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )
        if result.get("result") != "success":
            return result.get("summary") or "画像分析暂时不可用，请稍后再试。"

        profile = result.get("profile") or {}
        meta = result.get("meta") or {}
        skills = profile.get("hard_skills") or []
        intents = profile.get("career_intent") or {}

        skill_text = "、".join(
            f"{item.get('name')}({item.get('confidence', 0)})"
            for item in skills[:8]
            if isinstance(item, dict) and item.get("name")
        ) or "暂未识别到明确技能"

        intent_parts = []
        if intents.get("target_position"):
            intent_parts.append(f"目标岗位：{intents['target_position']}")
        if intents.get("target_city"):
            intent_parts.append(f"目标城市：{intents['target_city']}")
        if intents.get("preferred_cities"):
            intent_parts.append(f"偏好城市：{intents['preferred_cities']}")
        if intents.get("salary_expectation_lower") or intents.get("salary_expectation_upper"):
            intent_parts.append(
                f"薪资期望：{intents.get('salary_expectation_lower', '?')}-{intents.get('salary_expectation_upper', '?')}K"
            )
        intent_text = "；".join(intent_parts) or "暂未识别到明确职业意向"

        return (
            "已完成用户画像分析并写入画像库。\n\n"
            f"- 路由分支：{result.get('route_branch') or 'unknown'}\n"
            f"- 累计标签：{meta.get('tag_count', 0)} 个，平均置信度：{meta.get('average_confidence', 0)}\n"
            f"- 技能画像：{skill_text}\n"
            f"- 职业意向：{intent_text}\n\n"
            "后续你继续发聊天记录、简历文本、搜索词或行为日志，我会在现有画像上做增量更新。"
        )


agent_memory_service = AgentMemoryService()
