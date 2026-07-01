"""Agent management routes."""

import json
import re

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...ai.agent_memory_service import agent_memory_service
from ...ai.llm_service import llm_service
from ...core.security import get_current_user, require_admin
from ...db.database import async_session_factory, get_db
from ...models.models import Agent as AgentModel
from ...schemas.schemas import AgentCreate, AgentUpdate, ApiResponse
from ...services import agent_conversation_service as conv_service
from .stream_utils import SSE_HEADERS, sse

router = APIRouter(prefix="/api/v1/agents", tags=["数字员工管理"])

# 这些角色是平台内部基础设施型数字员工（聊天安全审核、画像分析、纯知识库检索、
# 按需采集），面向后台/系统编排，对普通学生用户隐藏，避免选择页杂乱与误用。
INTERNAL_ONLY_ROLE_TYPES = {
    "safety_auditor",
    "persona_analyst",
    "knowledge_rag_specialist",
    "data_fetcher",
}


class AgentDraftRequest(BaseModel):
    prompt: str
    role_type: str = "custom_agent"
    skills: list[str] = Field(default_factory=list)


def _agent_to_dict(agent: AgentModel) -> dict:
    return {
        "id": agent.id,
        "name": agent.name,
        "role_type": agent.role_type,
        "system_prompt": agent.system_prompt,
        "skills": agent.skills,
        "status": agent.status,
        "model": agent.model,
        "created_at": agent.created_at,
    }


def _slugify_role_type(text: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9]+", "_", text.lower()).strip("_")
    return (normalized or "custom_agent")[:50]


def _extract_json_object(text: str) -> dict | None:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?", "", cleaned, flags=re.IGNORECASE).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.S)
        if not match:
            return None
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            return None


def _fallback_agent_draft(prompt: str, role_type: str, skills: list[str]) -> dict:
    compact = re.sub(r"\s+", " ", prompt).strip()
    name_match = re.search(r"(?:创建|生成|新增|设计)(?:一个|一位|1个)?[“\"']?([^，,。；;\n]{2,24})", compact)
    short_name = (name_match.group(1).strip("“”\"'：: ") if name_match else compact[:18]) or "自定义"
    if not re.search(r"(员|师|顾问|教练|助手|专员)$", short_name):
        short_name = f"{short_name}专员"
    safe_role_type = role_type if role_type and role_type != "custom_agent" else _slugify_role_type(compact)
    return {
        "name": short_name,
        "role_type": safe_role_type[:50] or "custom_agent",
        "model": "deepseek-chat",
        "skills": skills or ["search_knowledge_base"],
        "system_prompt": (
            "你是平台内的数字员工。你需要围绕管理员定义的业务目标工作，优先使用已挂载技能和知识库，"
            "回答时明确依据、行动建议和下一步。如果知识库没有命中，不要编造事实，应说明缺口并建议补充资料。\n\n"
            f"业务目标：{compact}"
        ),
    }


@router.post("/draft", response_model=ApiResponse)
async def draft_agent(
    body: AgentDraftRequest,
    _: dict = Depends(require_admin),
):
    """Generate an editable agent draft from an admin prompt."""
    prompt = body.prompt.strip()
    if not prompt:
        return ApiResponse(code=400, message="请描述要创建的数字员工")

    draft = _fallback_agent_draft(prompt, body.role_type, body.skills)
    try:
        llm_text = await llm_service.chat(
            messages=[{
                "role": "user",
                "content": (
                    "你是数字员工生成器。请根据管理员需求输出一个 JSON 对象，字段必须包含："
                    "name,role_type,model,skills,system_prompt。"
                    "role_type 使用小写英文和下划线，长度不超过 50；model 优先 deepseek-chat；"
                    "skills 是字符串数组；system_prompt 要写清楚职责、输入、输出、边界和禁止编造。"
                    "不要输出 Markdown。"
                    f"\n管理员需求：{prompt}\n建议技能：{body.skills}"
                ),
            }],
            temperature=0.2,
            source="agent_builder",
        )
        if llm_text:
            parsed = _extract_json_object(llm_text)
            if isinstance(parsed, dict) and parsed.get("name") and parsed.get("system_prompt"):
                if str(parsed.get("name", "")).strip() in {"通用助手", "通用数字员工", "智能助手", "AI助手", "自定义专员"}:
                    parsed["name"] = draft["name"]
                parsed.setdefault("role_type", draft["role_type"])
                parsed.setdefault("model", "deepseek-chat")
                parsed.setdefault("skills", draft["skills"])
                parsed["role_type"] = _slugify_role_type(str(parsed.get("role_type") or draft["role_type"]))
                if not isinstance(parsed.get("skills"), list):
                    parsed["skills"] = draft["skills"]
                return ApiResponse(message="已生成数字员工草稿", data=parsed)
    except Exception as exc:  # noqa: BLE001
        draft["system_prompt"] += f"\n\n生成提示：AI 草稿生成失败，已使用结构化模板：{exc}"
    return ApiResponse(message="已生成数字员工草稿", data=draft)


@router.get("", response_model=ApiResponse)
async def list_agents(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """List agents. Admins see all agents; users see active, user-facing agents only."""
    stmt = select(AgentModel).order_by(AgentModel.created_at.desc())
    if current_user.get("role") != "admin":
        stmt = stmt.where(
            AgentModel.status == "active",
            AgentModel.role_type.notin_(INTERNAL_ONLY_ROLE_TYPES),
        )
    result = await db.execute(stmt)
    agents = result.scalars().all()
    return ApiResponse(data=[_agent_to_dict(a) for a in agents])


@router.get("/conversations", response_model=ApiResponse)
async def list_agent_conversations(
    agent_id: int | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """List the current user's persisted agent conversations (optionally by agent)."""
    data = await conv_service.list_conversations(
        db, user_id=int(current_user["sub"]), agent_id=agent_id
    )
    return ApiResponse(data=data)


@router.get("/conversations/{conversation_id}", response_model=ApiResponse)
async def get_agent_conversation(
    conversation_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Return one conversation's full message history (with skill traces)."""
    messages = await conv_service.get_messages(
        db, conversation_id=conversation_id, user_id=int(current_user["sub"])
    )
    if messages is None:
        return ApiResponse(code=404, message="会话不存在")
    return ApiResponse(data={"id": conversation_id, "messages": messages})


@router.delete("/conversations/{conversation_id}", response_model=ApiResponse)
async def delete_agent_conversation(
    conversation_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    ok = await conv_service.delete_conversation(
        db, conversation_id=conversation_id, user_id=int(current_user["sub"])
    )
    if not ok:
        return ApiResponse(code=404, message="会话不存在")
    return ApiResponse(message="删除成功")


@router.post("", response_model=ApiResponse)
async def create_agent(
    body: AgentCreate,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """Create an agent."""
    agent = AgentModel(
        name=body.name,
        role_type=body.role_type,
        system_prompt=body.system_prompt or "",
        skills=body.skills or [],
        model=body.model,
    )
    db.add(agent)
    await db.commit()
    await db.refresh(agent)
    return ApiResponse(code=200, message="创建成功", data=_agent_to_dict(agent))


@router.put("/{agent_id}", response_model=ApiResponse)
async def update_agent(
    agent_id: int,
    body: AgentUpdate,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """Update an agent."""
    result = await db.execute(select(AgentModel).where(AgentModel.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent:
        return ApiResponse(code=404, message="Agent不存在")

    if body.name is not None:
        agent.name = body.name
    if body.role_type is not None:
        agent.role_type = body.role_type
    if body.system_prompt is not None:
        agent.system_prompt = body.system_prompt
    if body.skills is not None:
        agent.skills = body.skills
    if body.status is not None:
        agent.status = body.status
    if body.model is not None:
        agent.model = body.model

    await db.commit()
    await db.refresh(agent)
    return ApiResponse(message="更新成功", data=_agent_to_dict(agent))


@router.delete("/{agent_id}", response_model=ApiResponse)
async def delete_agent(
    agent_id: int,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """Delete an agent."""
    result = await db.execute(select(AgentModel).where(AgentModel.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent:
        return ApiResponse(code=404, message="Agent不存在")

    await db.delete(agent)
    await db.commit()
    return ApiResponse(message="删除成功")


async def _record_agent_talk_event(
    db: AsyncSession,
    *,
    agent: AgentModel,
    user_id: int,
    message: str,
    used_tools: list[str] | None = None,
) -> None:
    """Persist an agent_talk user event so the persona/RAG feedback loop fires.

    Shared by both the non-streaming and streaming endpoints (the UI uses the
    streaming one, so without this the closed loop would never trigger there).
    """
    try:
        from datetime import datetime, timezone
        from ...services.user_event_service import record_user_event

        event = await record_user_event(
            db,
            user_id=user_id,
            event_type="agent_talk",
            content=message,
            source="agent",
            source_id=agent.id,
            metadata={
                "agent_id": agent.id,
                "agent_name": agent.name,
                "role_type": agent.role_type,
                "rag_candidate": True,
                "used_tools": used_tools or [],
            },
            immediate=False,
            auto_process=agent.role_type != "persona_analyst",
            commit=False,
        )
        if agent.role_type == "persona_analyst":
            event.processed = True
            event.processed_at = datetime.now(timezone.utc)
        await db.commit()
    except Exception as exc:  # noqa: BLE001
        print(f"[user-event] agent_talk skip: {exc}")


@router.post("/{agent_id}/talk", response_model=ApiResponse)
async def talk_to_agent(
    agent_id: int,
    body: dict,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Talk to an agent with LangChain memory and optional room context."""
    result = await db.execute(select(AgentModel).where(AgentModel.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent:
        return ApiResponse(code=404, message="Agent不存在")
    if agent.status != "active":
        return ApiResponse(code=400, message="该Agent当前不可用")

    message = (body.get("message") or "").strip()
    if not message:
        return ApiResponse(code=400, message="消息不能为空")

    room_id = body.get("room_id")
    try:
        room_id = int(room_id) if room_id is not None else None
    except (TypeError, ValueError):
        room_id = None

    from ...services.workflow_service import run_agent_bound_workflow, run_policy_job_workflow
    try:
        workflow_result = await run_agent_bound_workflow(
            db,
            agent=agent,
            user_id=int(current_user["sub"]),
            query=message,
            trigger_mode="agent_panel",
            room_id=room_id,
        )
    except ValueError as exc:
        return ApiResponse(code=400, message=str(exc))
    if workflow_result:
        return ApiResponse(data={"reply": workflow_result.get("natural_language_advice", ""), "workflow_result": workflow_result})

    if agent.role_type == "workflow_policy_job_recommender":
        result = await run_policy_job_workflow(
            db,
            user_id=int(current_user["sub"]),
            query=message,
            trigger_mode="agent_panel",
            room_id=room_id,
        )
        return ApiResponse(data={"reply": result.get("natural_language_advice", ""), "workflow_result": result})

    from ...ai.request_context import set_request_context
    set_request_context(int(current_user["sub"]), room_id, "agent")

    reply = await agent_memory_service.chat_with_agent(
        db=db,
        agent=agent,
        user_id=int(current_user["sub"]),
        message=message,
        room_id=room_id,
        provider="deepseek",
    )

    await _record_agent_talk_event(
        db,
        agent=agent,
        user_id=int(current_user["sub"]),
        message=message,
    )

    return ApiResponse(data={"reply": reply})


@router.post("/{agent_id}/talk/stream")
async def talk_to_agent_stream(
    agent_id: int,
    body: dict,
    current_user: dict = Depends(get_current_user),
):
    """Talk to an agent and stream the reply as Server-Sent Events."""
    message = (body.get("message") or "").strip()
    room_id = body.get("room_id")
    try:
        room_id = int(room_id) if room_id is not None else None
    except (TypeError, ValueError):
        room_id = None
    conversation_id = body.get("conversation_id")
    try:
        conversation_id = int(conversation_id) if conversation_id is not None else None
    except (TypeError, ValueError):
        conversation_id = None

    user_id = int(current_user["sub"])

    async def event_stream():
        if not message:
            yield sse("error", {"message": "消息不能为空"})
            return

        async with async_session_factory() as db:
            result = await db.execute(select(AgentModel).where(AgentModel.id == agent_id))
            agent = result.scalar_one_or_none()
            if not agent:
                yield sse("error", {"message": "Agent不存在"})
                return
            if agent.status != "active":
                yield sse("error", {"message": "该Agent当前不可用"})
                return

            # 解析/新建持久化会话；先取历史（不含本轮），再落地本轮用户消息。
            conversation = await conv_service.resolve_conversation(
                db,
                user_id=user_id,
                agent_id=agent.id,
                conversation_id=conversation_id,
                first_message=message,
                commit=True,
            )
            history_messages = await conv_service.history_as_lc_messages(
                db, conversation_id=conversation.id
            )
            await conv_service.append_message(
                db, conversation_id=conversation.id, role="user", content=message, commit=True
            )
            yield sse("conversation", {"id": conversation.id, "title": conversation.title})

            from ...services.workflow_service import run_agent_bound_workflow
            try:
                workflow_result = await run_agent_bound_workflow(
                    db,
                    agent=agent,
                    user_id=user_id,
                    query=message,
                    trigger_mode="agent_panel",
                    room_id=room_id,
                )
            except ValueError as exc:
                yield sse("error", {"message": str(exc)})
                return
            if workflow_result:
                reply = workflow_result.get("natural_language_advice", "")
                yield sse("delta", {"text": reply})
                await conv_service.append_message(
                    db, conversation_id=conversation.id, role="assistant", content=reply, commit=True
                )
                yield sse("done", {"reply": reply, "workflow_result": workflow_result, "conversation_id": conversation.id})
                return

            from ...ai.request_context import set_request_context
            set_request_context(user_id, room_id, "agent")

            full_reply: list[str] = []
            tool_traces: list[dict] = []
            try:
                async for item in agent_memory_service.stream_with_agent(
                    db=db,
                    agent=agent,
                    user_id=user_id,
                    message=message,
                    room_id=room_id,
                    provider="deepseek",
                    emit_tool_events=True,
                    history_messages=history_messages,
                ):
                    if isinstance(item, dict) and item.get("__stream_event__") == "tool_pending":
                        yield sse("tool_pending", {"tools": item.get("tools") or []})
                        continue
                    if isinstance(item, dict) and item.get("__stream_event__") == "tools":
                        tools = item.get("tools") or []
                        if tools:
                            tool_traces.extend(tools)
                            yield sse("tools", {"tools": tools})
                        continue
                    if not item:
                        continue
                    full_reply.append(item)
                    yield sse("delta", {"text": item})
            except Exception as exc:  # noqa: BLE001
                yield sse("error", {"message": f"AI助手响应异常：{str(exc)[:120]}"})
                return

            reply_text = "".join(full_reply)
            await conv_service.append_message(
                db,
                conversation_id=conversation.id,
                role="assistant",
                content=reply_text,
                tools=tool_traces,
                commit=True,
            )
            await _record_agent_talk_event(
                db,
                agent=agent,
                user_id=user_id,
                message=message,
                used_tools=[t.get("name") for t in tool_traces if t.get("name")],
            )
            yield sse("done", {"reply": reply_text, "tools": tool_traces, "conversation_id": conversation.id})

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers=SSE_HEADERS)
