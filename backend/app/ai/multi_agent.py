"""多 agent 协作 —— 编排者/工人模式 (orchestrator–workers)。

不再让所有人对同一个问题重复作答，而是：
  1) 规划阶段：首席协调员根据问题 + 可用员工能力，拆解并「分工」（路由子任务）；
  2) 执行阶段：被选中的专家各自完成自己的子任务（带记忆 + function calling，
     例如资料查询员可爬取、数据分析员可查库），可并行；
  3) 综合阶段：首席协调员整合各专家产出，去重、印证、给出统一结论。

支持「自动组队」：用户 @团队 / @全体 时，由规划员从全部在岗员工里自动挑选最合适的几位。
"""
from __future__ import annotations

import asyncio
import json
import re
from typing import Optional

from ..db.database import async_session_factory
from ..models.models import Agent
from .agent_memory_service import agent_memory_service
from .llm_service import llm_service
from .request_context import set_request_context

MAX_TEAM = 4
TEAM_KEYWORDS = {"团队", "全体", "大家", "圆桌", "all", "team"}


def is_team_trigger(mentions: list[str]) -> bool:
    return any(any(k in m.lower() for k in TEAM_KEYWORDS) for m in mentions)


def _roster_text(agents: list[Agent]) -> str:
    lines = []
    for a in agents:
        skills = "、".join(a.skills or []) or "通用问答"
        lines.append(f"- {a.name}（{a.role_type}）｜技能：{skills}")
    return "\n".join(lines)


def _parse_plan(raw: str, candidates: list[Agent], question: str) -> list[tuple[Agent, str]]:
    name_map = {a.name: a for a in candidates}
    try:
        m = re.search(r"\[.*\]", raw or "", re.S)
        arr = json.loads(m.group(0)) if m else json.loads(raw)
        out, seen = [], set()
        for item in arr:
            nm = str(item.get("agent", "")).strip()
            st = str(item.get("subtask", "") or question).strip()
            if nm in name_map and nm not in seen:
                seen.add(nm)
                out.append((name_map[nm], st))
        if out:
            return out[:MAX_TEAM]
    except Exception:
        pass
    # 解析失败兜底：取前若干位、都做原问题
    return [(a, question) for a in candidates[:MAX_TEAM]]


async def plan_team(question: str, candidates: list[Agent], k: int = MAX_TEAM) -> list[tuple[Agent, str]]:
    """让协调员把问题拆解并分配给最合适的员工。"""
    if len(candidates) == 1:
        return [(candidates[0], question)]
    sys_prompt = (
        "你是数字员工团队的首席协调员。根据用户问题和可用员工能力，把问题拆解并分配给最合适的员工，"
        f"避免重复劳动；最多选 {k} 位最相关员工，能一人解决就只选一人。"
        '只输出 JSON 数组：[{"agent":"员工名","subtask":"分配给该员工的具体子任务(中文)"}]，不要任何解释。'
    )
    user_prompt = f"用户问题：{question}\n\n可用员工：\n{_roster_text(candidates)}\n\n只输出 JSON 数组。"
    raw = await llm_service.chat(
        messages=[{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_prompt}],
        provider=None,
        temperature=0.2,
        source="multi_agent",
    )
    return _parse_plan(raw, candidates, question)


async def _run_one(
    agent: Agent, user_id: int, subtask: str, room_id: Optional[int], origin: str, team_note: str
) -> tuple[str, str, str]:
    set_request_context(user_id, room_id, origin)  # 每个 task 独立 contextvar 副本
    message = subtask if not team_note else f"{team_note}\n你负责的子任务：{subtask}"
    async with async_session_factory() as session:
        reply = await agent_memory_service.chat_with_agent(
            db=session, agent=agent, user_id=user_id, message=message, room_id=room_id, provider=None
        )
    return agent.name, subtask, reply


async def synthesize(question: str, triples: list[tuple[str, str, str]]) -> str:
    parts = "\n\n".join(f"【{n}】（负责：{st}）\n{rp}" for n, st, rp in triples)
    sys_prompt = (
        "你是数字员工团队的首席协调员。基于各成员的分工回答，整合、去重、互相印证，"
        "必要时指出分歧，给出一份面向用户的、连贯且有重点的综合结论。用中文，不要罗列原始片段。"
    )
    user_prompt = f"用户问题：{question}\n\n各成员回答：\n{parts}\n\n请综合成最终团队答复。"
    return await llm_service.chat(
        messages=[{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_prompt}],
        provider=None,
        temperature=0.5,
        source="multi_agent",
    )


async def collaborate(
    candidates: list[Agent],
    user_id: int,
    question: str,
    room_id: Optional[int] = None,
    origin: str = "chat",
) -> dict:
    """返回 {plan:[(name,subtask)], subtasks:[(name,subtask)], replies:[(name,reply)], synthesis}。"""
    # 单人：直接作答，无需规划/综合
    if len(candidates) == 1:
        name, _, reply = await _run_one(candidates[0], user_id, question, room_id, origin, "")
        return {"plan": [(name, question)], "subtasks": [], "replies": [(name, reply)], "synthesis": None}

    plan = await plan_team(question, candidates)
    team_note = "这是多位数字员工的协作任务，请只专注完成你负责的部分，不要重复他人工作。"
    # 顺序执行：兼容 Kimi/Moonshot 等并发与 RPM 限制较严的 provider，稳定优先
    triples = []
    for a, st in plan:
        triples.append(await _run_one(a, user_id, st, room_id, origin, team_note))

    synthesis = None
    try:
        synthesis = await synthesize(question, triples)
    except Exception as exc:  # noqa: BLE001
        print(f"[multi_agent] synthesize error: {exc}")

    return {
        "plan": [(a.name, st) for a, st in plan],
        "subtasks": [(n, st) for n, st, _ in triples],
        "replies": [(n, rp) for n, _, rp in triples],
        "synthesis": synthesis,
    }
