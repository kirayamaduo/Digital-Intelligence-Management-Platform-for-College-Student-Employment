"""多 agent 协作：各自回复（可并行）+ 协调员综合。"""
from __future__ import annotations

import asyncio
from typing import Optional

from ..db.database import async_session_factory
from ..models.models import Agent
from .agent_memory_service import agent_memory_service
from .llm_service import llm_service
from .request_context import set_request_context


async def _run_one(
    agent: Agent,
    user_id: int,
    question: str,
    room_id: Optional[int],
    origin: str,
) -> tuple[str, str]:
    # 每个 task 有独立 contextvar 副本，互不影响
    set_request_context(user_id, room_id, origin)
    async with async_session_factory() as session:
        reply = await agent_memory_service.chat_with_agent(
            db=session,
            agent=agent,
            user_id=user_id,
            message=question,
            room_id=room_id,
            provider="deepseek",
        )
    return agent.name, reply


async def synthesize(question: str, pairs: list[tuple[str, str]]) -> str:
    """协调员：把多位数字员工的回答整合成一份综合结论。"""
    parts = "\n\n".join(f"【{name}】：\n{reply}" for name, reply in pairs)
    sys_prompt = (
        "你是多位数字员工的协调员。基于他们各自的回答，去重、整合、互相印证，"
        "给出一份条理清晰、面向用户的综合结论；若存在分歧请明确指出。用中文，简洁有重点。"
    )
    user_prompt = (
        f"用户问题：{question}\n\n以下是各数字员工的回答：\n{parts}\n\n请综合整理成最终答复。"
    )
    return await llm_service.chat(
        messages=[{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_prompt}],
        provider="deepseek",
        temperature=0.5,
    )


async def collaborate(
    agents: list[Agent],
    user_id: int,
    question: str,
    room_id: Optional[int] = None,
    origin: str = "chat",
) -> dict:
    """返回 {replies: [(name, reply)], synthesis: str|None}。"""
    pairs = await asyncio.gather(
        *[_run_one(a, user_id, question, room_id, origin) for a in agents]
    )
    pairs = list(pairs)
    synthesis = None
    if len(pairs) > 1:
        try:
            synthesis = await synthesize(question, pairs)
        except Exception as exc:  # noqa: BLE001
            synthesis = None
            print(f"[multi_agent] synthesize error: {exc}")
    return {"replies": pairs, "synthesis": synthesis}
