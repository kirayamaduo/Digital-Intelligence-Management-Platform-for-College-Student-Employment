"""Workflow management and execution APIs."""
from __future__ import annotations

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import APIRouter, Depends

from ...core.security import get_current_user, require_admin
from ...db.database import get_db
from ...models.models import WorkflowDefinition
from ...schemas.schemas import ApiResponse
from ...services.workflow_service import (
    POLICY_JOB_WORKFLOW_CODE,
    get_workflow_by_code,
    list_workflows,
    recent_workflow_runs,
    run_policy_job_workflow,
)

router = APIRouter(prefix="/api/v1/workflows", tags=["工作流管理"])


class WorkflowCreate(BaseModel):
    code: str
    name: str
    workflow_type: str = "integration"
    source: str = "imported"
    version: str = "1.0.0"
    description: str = ""
    trigger_modes: list[str] = Field(default_factory=list)
    definition: dict = Field(default_factory=dict)
    mermaid: str = ""
    status: str = "draft"


class WorkflowRunRequest(BaseModel):
    query: str
    trigger_mode: str = "agent_panel"
    room_id: int | None = None


@router.get("", response_model=ApiResponse)
async def workflows_list(
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(require_admin),
):
    data = await list_workflows(db)
    return ApiResponse(data=data)


@router.get("/runs", response_model=ApiResponse)
async def workflows_runs(
    limit: int = 20,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(require_admin),
):
    return ApiResponse(data=await recent_workflow_runs(db, limit=limit))


@router.post("", response_model=ApiResponse)
async def workflows_create(
    body: WorkflowCreate,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(require_admin),
):
    existing = await get_workflow_by_code(db, body.code)
    if existing:
        return ApiResponse(code=400, message="工作流 code 已存在")
    workflow = WorkflowDefinition(
        code=body.code,
        name=body.name,
        workflow_type=body.workflow_type,
        source=body.source,
        version=body.version,
        description=body.description,
        trigger_modes=body.trigger_modes,
        definition=body.definition,
        mermaid=body.mermaid,
        status=body.status,
    )
    db.add(workflow)
    await db.commit()
    await db.refresh(workflow)
    return ApiResponse(message="工作流已创建", data={"id": workflow.id, "code": workflow.code})


@router.post("/{code}/run", response_model=ApiResponse)
async def workflows_run(
    code: str,
    body: WorkflowRunRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    if code != POLICY_JOB_WORKFLOW_CODE:
        return ApiResponse(code=404, message="该工作流暂未接入执行器")
    query = body.query.strip()
    if not query:
        return ApiResponse(code=400, message="问题不能为空")
    result = await run_policy_job_workflow(
        db,
        user_id=int(current_user["sub"]),
        query=query,
        trigger_mode=body.trigger_mode,
        room_id=body.room_id,
    )
    return ApiResponse(data=result)
