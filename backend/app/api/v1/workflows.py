"""Workflow management and execution APIs."""
from __future__ import annotations

import json
import re

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import APIRouter, Depends

from ...core.security import get_current_user, require_admin
from ...db.database import get_db
from ...models.models import WorkflowDefinition, WorkflowRun
from ...schemas.schemas import ApiResponse
from ...ai.llm_service import llm_service
from ...services.workflow_service import (
    ensure_workflow_bound_agent,
    get_workflow_by_code,
    list_workflows,
    recent_workflow_runs,
    run_workflow_by_code,
    unimplemented_workflow_actions,
    workflow_is_system_protected,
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
    input_payload: dict = Field(default_factory=dict)


def _workflow_payload(workflow: WorkflowDefinition, bound_agent: dict | None = None) -> dict:
    payload = {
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
        "is_system": workflow.workflow_type == "system",
        "protected": workflow_is_system_protected(workflow),
        "created_at": workflow.created_at,
        "updated_at": workflow.updated_at,
    }
    if bound_agent:
        payload["bound_agent"] = bound_agent
        payload["workflow_agents"] = [{
            "id": bound_agent["agent_id"],
            "name": bound_agent["agent_name"],
            "status": "active",
        }]
    return payload


def _append_agent_bind_message(message: str, bound_agent: dict | None) -> str:
    if not bound_agent:
        return message
    if bound_agent.get("created"):
        return f"{message}，已自动创建同名数字员工「{bound_agent['agent_name']}」"
    return f"{message}，已关联数字员工「{bound_agent['agent_name']}」"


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
        {"id": "input", "name": "输入与触发", "type": "trigger", "action": "trigger"},
        {"id": "persona", "name": "读取用户画像", "type": "service", "action": "load_persona"},
        {"id": "rag", "name": "检索知识库", "type": "service", "action": "rag_search", "top_k": 5},
        {"id": "jobs", "name": "匹配岗位", "type": "service", "action": "match_jobs"},
        {"id": "reasoning", "name": "AI 分析与建议", "type": "llm", "action": "llm"},
        {"id": "event", "name": "事件沉淀", "type": "service", "action": "record_event"},
        {"id": "persona_update", "name": "画像更新", "type": "workflow", "action": "process_persona"},
        {"id": "notify", "name": "通知用户", "type": "service", "action": "notify_user"},
        {"id": "output", "name": "输出结果", "type": "output", "action": "output"},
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
            "edges": [
                ["input", "persona"],
                ["persona", "rag"],
                ["rag", "jobs"],
                ["jobs", "reasoning"],
                ["reasoning", "event"],
                ["event", "persona_update"],
                ["persona_update", "notify"],
                ["notify", "output"],
            ],
            "input_schema": {"user_id": "int?", "payload": "object"},
            "output_schema": {"result": "object", "admin_summary": "object"},
        },
        "mermaid": (
            "flowchart LR\n"
            "  A[\"输入与触发\"] --> B[\"读取用户画像\"]\n"
            "  B --> C[\"检索知识库\"]\n"
            "  C --> D[\"匹配岗位\"]\n"
            "  D --> E[\"AI 分析与建议\"]\n"
            "  E --> F[\"事件沉淀\"]\n"
            "  F --> G[\"画像更新\"]\n"
            "  G --> H[\"通知用户\"]\n"
            "  H --> I[\"输出结果\"]\n"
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
    bound_agent = await ensure_workflow_bound_agent(db, workflow)
    await db.commit()
    await db.refresh(workflow)
    gaps = unimplemented_workflow_actions(workflow.definition)
    message = _append_agent_bind_message("工作流已创建", bound_agent)
    if gaps:
        names = "、".join(item["name"] or item["id"] for item in gaps[:5])
        message = f"{message}；但 {len(gaps)} 个节点（如：{names}）尚未接入真实执行逻辑，试运行时会明确标出，建议改用已支持的 action 或后续补充"
    return ApiResponse(message=message, data={**_workflow_payload(workflow, bound_agent), "unimplemented_actions": gaps})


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
    if workflow_is_system_protected(workflow):
        blocked = {"workflow_type", "source", "status", "trigger_modes", "definition", "mermaid"}
        if blocked & set(payload):
            return ApiResponse(code=400, message="系统工作流受保护，不能直接修改类型、来源、状态、触发器、节点定义或图例；请复制为新版本后编辑")
    for field, value in payload.items():
        setattr(workflow, field, value)
    bound_agent = await ensure_workflow_bound_agent(db, workflow)
    await db.commit()
    await db.refresh(workflow)
    gaps = unimplemented_workflow_actions(workflow.definition)
    message = _append_agent_bind_message("工作流已更新", bound_agent)
    if gaps:
        names = "、".join(item["name"] or item["id"] for item in gaps[:5])
        message = f"{message}；但 {len(gaps)} 个节点（如：{names}）尚未接入真实执行逻辑，试运行时会明确标出"
    return ApiResponse(message=message, data={**_workflow_payload(workflow, bound_agent), "unimplemented_actions": gaps})


@router.delete("/{code}", response_model=ApiResponse)
async def workflows_delete(
    code: str,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(require_admin),
):
    workflow = await get_workflow_by_code(db, code)
    if not workflow:
        return ApiResponse(code=404, message="工作流不存在")
    if workflow_is_system_protected(workflow):
        return ApiResponse(code=400, message="系统工作流受保护，不能删除；可复制为新版本或在业务入口调整调用策略")
    if workflow.source in {"builtin", "coze"} and workflow.status == "active":
        return ApiResponse(code=400, message="内置/已上线工作流不能直接删除，可先停用或另建版本")
    run_exists = await db.scalar(select(WorkflowRun.id).where(WorkflowRun.workflow_id == workflow.id).limit(1))
    if run_exists:
        workflow.status = "disabled"
        await db.commit()
        return ApiResponse(code=400, message="该工作流已有运行记录，已自动停用；为保留审计链路暂不删除")
    await db.delete(workflow)
    await db.commit()
    return ApiResponse(message="工作流已删除")


@router.post("/{code}/agent", response_model=ApiResponse)
async def workflows_bind_agent(
    code: str,
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(require_admin),
):
    workflow = await get_workflow_by_code(db, code)
    if not workflow:
        return ApiResponse(code=404, message="工作流不存在")

    modes = list(workflow.trigger_modes or [])
    for mode in ("agent_panel", "chat_mention"):
        if mode not in modes:
            modes.append(mode)
    workflow.trigger_modes = modes

    bound_agent = await ensure_workflow_bound_agent(db, workflow, sync_trigger_modes=False)
    if not bound_agent:
        return ApiResponse(code=400, message="该工作流未配置数字员工或群聊 @ 触发器，请先添加后再绑定")
    await db.commit()
    await db.refresh(workflow)
    message = "已创建绑定数字员工" if bound_agent.get("created") else "已复用并启用绑定数字员工"
    return ApiResponse(
        message=message,
        data={
            "agent_id": bound_agent["agent_id"],
            "agent_name": bound_agent["agent_name"],
            "trigger_modes": workflow.trigger_modes or [],
        },
    )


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
                    "definition.nodes 使用 {id,name,type,action}，definition.edges 使用二维数组。"
                    "action 必须从下面这份【已接入真实执行逻辑】的安全动作里选，"
                    "不要发明新的 action 名字（发明的动作在运行时会被明确标记为「未接入真实逻辑」）：\n"
                    "- 通用：trigger, llm, output, noop（noop 仅用于占位/收尾节点，不要滥用）\n"
                    "- 用户与画像：load_resume, load_persona, load_target_job, process_persona, "
                    "persona_ingest, persona_route, persona_extract_chat, persona_extract_search, "
                    "persona_extract_resume, persona_normalize, persona_merge, persona_sync\n"
                    "- 检索/推荐：rag_search, match_jobs, intent_classify\n"
                    "- 简历：optimize_resume, save_resume_feedback\n"
                    "- 事件与通知：record_event, notify_user, admin_observe\n"
                    "- 风控与审核：risk_control, moderation_rule_scan, classify_risk, create_moderation_record, "
                    "admin_review（type 设为 manual，代表人工审核环节，按设计不会被自动执行，不要指望它自动跑通）\n"
                    "- 知识库向量化：chunk_knowledge, embed_chunks, save_vectors, mark_retry\n"
                    "- 数据清洗：match_cleaning_rule, clean_record, quality_gate, save_cleaned_record, "
                    "index_knowledge, create_cleaning_task\n"
                    "- 反反爬：probe_network, classify_network, generate_recipe, validate_recipe_step, persist_recipe\n"
                    "请尽量选用上面这些动作把需求串成一个真正会执行的闭环；如果需求确实超出这些动作能表达的范围，"
                    "才允许使用 noop 并在该节点的 name 里如实说明还差什么能力，不要用 noop 敷衍本可以映射到已有动作的步骤。"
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
                gaps = unimplemented_workflow_actions(parsed.get("definition"))
                message = "已生成工作流草稿"
                if gaps:
                    names = "、".join(item["name"] or item["id"] for item in gaps[:5])
                    message = f"已生成工作流草稿，但 {len(gaps)} 个节点（如：{names}）AI 用了未接入真实逻辑的 action，建议改用受支持的 action 或人工调整后再保存"
                return ApiResponse(message=message, data={**parsed, "unimplemented_actions": gaps})
    except Exception as exc:  # noqa: BLE001
        draft["definition"]["agent_warning"] = f"AI 草稿生成失败，已使用结构化模板：{exc}"
    gaps = unimplemented_workflow_actions(draft.get("definition"))
    return ApiResponse(message="已生成工作流草稿", data={**draft, "unimplemented_actions": gaps})


@router.post("/{code}/run", response_model=ApiResponse)
async def workflows_run(
    code: str,
    body: WorkflowRunRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    query = body.query.strip()
    if not query:
        return ApiResponse(code=400, message="问题不能为空")
    try:
        result = await run_workflow_by_code(
            db,
            code=code,
            user_id=int(current_user["sub"]),
            query=query,
            trigger_mode=body.trigger_mode,
            room_id=body.room_id,
            input_payload=body.input_payload,
        )
        run_message = result.get("run_message") if isinstance(result, dict) else None
        return ApiResponse(message=run_message or "success", data=result)
    except ValueError as exc:
        return ApiResponse(code=400, message=str(exc))
