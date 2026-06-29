"""Workflow management and execution APIs."""
from __future__ import annotations

import json
import re

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import APIRouter, Depends

from ...core.security import get_current_user, require_admin
from ...db.database import get_db
from ...models.models import WorkflowDefinition
from ...schemas.schemas import ApiResponse
from ...ai.llm_service import llm_service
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


class WorkflowUpdate(BaseModel):
    name: str | None = None
    workflow_type: str | None = None
    source: str | None = None
    version: str | None = None
    description: str | None = None
    trigger_modes: list[str] | None = None
    definition: dict | None = None
    mermaid: str | None = None
    status: str | None = None


class WorkflowDraftRequest(BaseModel):
    prompt: str
    workflow_type: str = "integration"
    trigger_modes: list[str] = Field(default_factory=lambda: ["agent_panel", "admin_manual"])


class WorkflowRunRequest(BaseModel):
    query: str
    trigger_mode: str = "agent_panel"
    room_id: int | None = None


def _workflow_payload(workflow: WorkflowDefinition) -> dict:
    return {
        "id": workflow.id,
        "code": workflow.code,
        "name": workflow.name,
        "workflow_type": workflow.workflow_type,
        "source": workflow.source,
        "version": workflow.version,
        "description": workflow.description,
        "trigger_modes": workflow.trigger_modes or [],
        "definition": workflow.definition or {},
        "mermaid": workflow.mermaid or "",
        "status": workflow.status,
        "created_at": workflow.created_at,
        "updated_at": workflow.updated_at,
    }


def _slugify_code(value: str) -> str:
    text = re.sub(r"[^a-zA-Z0-9]+", "_", value.strip().lower()).strip("_")
    return (text or "workflow")[:60]


def _extract_json_object(text: str) -> dict | None:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?", "", cleaned, flags=re.IGNORECASE).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()
    try:
        value = json.loads(cleaned)
        return value if isinstance(value, dict) else None
    except Exception:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            return None
        value = json.loads(match.group(0))
        return value if isinstance(value, dict) else None


def _fallback_workflow_draft(prompt: str, workflow_type: str, trigger_modes: list[str]) -> dict:
    compact = prompt.strip()[:80] or "自定义工作流"
    code = _slugify_code(compact)
    name = compact if len(compact) <= 28 else f"{compact[:28]}..."
    nodes = [
        {"id": "input", "name": "输入与触发", "type": "trigger"},
        {"id": "context", "name": "读取上下文", "type": "service"},
        {"id": "reasoning", "name": "AI 分析", "type": "llm"},
        {"id": "action", "name": "执行动作", "type": "service"},
        {"id": "observe", "name": "记录与观测", "type": "workflow"},
    ]
    return {
        "code": code,
        "name": name,
        "workflow_type": workflow_type,
        "source": "agent_generated",
        "version": "0.1.0",
        "description": f"由管理员需求生成的工作流草稿：{prompt.strip()}",
        "trigger_modes": trigger_modes,
        "definition": {
            "generated_from": prompt.strip(),
            "nodes": nodes,
            "edges": [["input", "context"], ["context", "reasoning"], ["reasoning", "action"], ["action", "observe"]],
            "input_schema": {"user_id": "int?", "payload": "object"},
            "output_schema": {"result": "object", "admin_summary": "object"},
        },
        "mermaid": (
            "flowchart LR\n"
            "  A[\"输入与触发\"] --> B[\"读取上下文\"]\n"
            "  B --> C[\"AI 分析\"]\n"
            "  C --> D[\"执行动作\"]\n"
            "  D --> E[\"记录与观测\"]\n"
        ),
        "status": "draft",
    }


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
    return ApiResponse(message="工作流已创建", data=_workflow_payload(workflow))


@router.put("/{code}", response_model=ApiResponse)
async def workflows_update(
    code: str,
    body: WorkflowUpdate,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(require_admin),
):
    workflow = await get_workflow_by_code(db, code)
    if not workflow:
        return ApiResponse(code=404, message="工作流不存在")
    payload = body.model_dump(exclude_unset=True) if hasattr(body, "model_dump") else body.dict(exclude_unset=True)
    for field, value in payload.items():
        setattr(workflow, field, value)
    await db.commit()
    await db.refresh(workflow)
    return ApiResponse(message="工作流已更新", data=_workflow_payload(workflow))


@router.delete("/{code}", response_model=ApiResponse)
async def workflows_delete(
    code: str,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(require_admin),
):
    workflow = await get_workflow_by_code(db, code)
    if not workflow:
        return ApiResponse(code=404, message="工作流不存在")
    if workflow.source in {"builtin", "coze"} and workflow.status == "active":
        return ApiResponse(code=400, message="内置/已上线工作流不能直接删除，可先停用或另建版本")
    await db.delete(workflow)
    await db.commit()
    return ApiResponse(message="工作流已删除")


@router.post("/draft", response_model=ApiResponse)
async def workflows_draft(
    body: WorkflowDraftRequest,
    _: dict = Depends(require_admin),
):
    prompt = body.prompt.strip()
    if not prompt:
        return ApiResponse(code=400, message="请描述要创建的工作流")
    draft = _fallback_workflow_draft(prompt, body.workflow_type, body.trigger_modes)
    try:
        llm_text = await llm_service.chat(
            messages=[{
                "role": "user",
                "content": (
                    "你是工作流生成器。请根据管理员需求输出一个 JSON 对象，字段必须包含："
                    "code,name,workflow_type,source,version,description,trigger_modes,definition,mermaid,status。"
                    "definition.nodes 使用 {id,name,type}，definition.edges 使用二维数组。"
                    "mermaid 只使用 Mermaid flowchart LR。不要输出 Markdown。"
                    f"\n管理员需求：{prompt}\n工作流类型：{body.workflow_type}\n触发方式：{body.trigger_modes}"
                ),
            }],
            temperature=0.2,
            source="workflow_builder",
        )
        if llm_text:
            parsed = _extract_json_object(llm_text)
            if isinstance(parsed, dict) and parsed.get("name") and parsed.get("mermaid"):
                if str(parsed.get("name", "")).strip() in {"未定义工作流", "自定义工作流", "通用工作流"}:
                    parsed["name"] = draft["name"]
                parsed.setdefault("code", draft["code"])
                parsed.setdefault("source", "agent_generated")
                parsed.setdefault("version", "0.1.0")
                parsed.setdefault("status", "draft")
                return ApiResponse(message="已生成工作流草稿", data=parsed)
    except Exception as exc:  # noqa: BLE001
        draft["definition"]["agent_warning"] = f"AI 草稿生成失败，已使用结构化模板：{exc}"
    return ApiResponse(message="已生成工作流草稿", data=draft)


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
