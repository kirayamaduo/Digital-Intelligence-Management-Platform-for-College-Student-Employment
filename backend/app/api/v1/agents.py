"""Agent management routes."""

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...ai.agent_memory_service import agent_memory_service
from ...core.security import get_current_user, require_admin
from ...db.database import async_session_factory, get_db
from ...models.models import Agent as AgentModel
from ...schemas.schemas import AgentCreate, AgentUpdate, ApiResponse
from .stream_utils import SSE_HEADERS, sse

router = APIRouter(prefix="/api/v1/agents", tags=["数字员工管理"])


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


@router.get("", response_model=ApiResponse)
async def list_agents(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """List agents. Admins see all agents; users see active agents only."""
    stmt = select(AgentModel).order_by(AgentModel.created_at.desc())
    if current_user.get("role") != "admin":
        stmt = stmt.where(AgentModel.status == "active")
    result = await db.execute(stmt)
    agents = result.scalars().all()
    return ApiResponse(data=[_agent_to_dict(a) for a in agents])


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

    if agent.role_type == "workflow_policy_job_recommender":
        from ...services.workflow_service import run_policy_job_workflow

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

    try:
        from datetime import datetime, timezone
        from ...services.user_event_service import record_user_event
        event = await record_user_event(
            db,
            user_id=int(current_user["sub"]),
            event_type="agent_talk",
            content=message,
            source="agent",
            source_id=agent.id,
            metadata={
                "agent_id": agent.id,
                "agent_name": agent.name,
                "role_type": agent.role_type,
                "rag_candidate": True,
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

            from ...ai.request_context import set_request_context
            set_request_context(int(current_user["sub"]), room_id, "agent")

            full_reply: list[str] = []
            try:
                async for chunk in agent_memory_service.stream_with_agent(
                    db=db,
                    agent=agent,
                    user_id=int(current_user["sub"]),
                    message=message,
                    room_id=room_id,
                    provider="deepseek",
                ):
                    if not chunk:
                        continue
                    full_reply.append(chunk)
                    yield sse("delta", {"text": chunk})
            except Exception as exc:  # noqa: BLE001
                yield sse("error", {"message": f"AI助手响应异常：{str(exc)[:120]}"})
                return

            yield sse("done", {"reply": "".join(full_reply)})

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers=SSE_HEADERS)
