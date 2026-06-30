"""系统设置 API 路由"""
import json
import re

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from typing import Optional

from ...db.database import get_db, async_session_factory
from ...core.security import require_admin
from ...core.config import settings as app_settings
from ...core import runtime_settings
from ...skills.registry import registry
from ...ai.llm_service import llm_service

router = APIRouter(prefix="/api/v1/admin", tags=["系统管理"])


# ----- 技能管理 -----

@router.get("/skills")
async def list_skills(
    admin: dict = Depends(require_admin),
):
    """获取所有已注册技能列表（含描述和参数schema）"""
    skills = registry.list_skills()
    return {"code": 200, "data": skills}


class SkillRegisterRequest(BaseModel):
    name: str
    description: str
    parameters: dict = {}
    code: str = ""


class SkillDraftRequest(BaseModel):
    prompt: str


def _slugify_skill_name(value: str) -> str:
    text = re.sub(r"[^a-zA-Z0-9_]+", "_", value.strip().lower()).strip("_")
    if not text:
        text = "custom_skill"
    if not re.match(r"^[a-zA-Z_]", text):
        text = f"skill_{text}"
    return text[:60]


def _extract_json_object(text: str) -> dict | None:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?", "", cleaned, flags=re.IGNORECASE).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()
    try:
        value = json.loads(cleaned)
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.S)
        if not match:
            return None
        try:
            value = json.loads(match.group(0))
            return value if isinstance(value, dict) else None
        except json.JSONDecodeError:
            return None


def _fallback_skill_draft(prompt: str) -> dict:
    compact = re.sub(r"\s+", " ", prompt).strip()
    code = (
        "async def handler(query: str = \"\", **kwargs) -> dict:\n"
        f"    \"\"\"AI skill draft generated from: {compact[:120]}\"\"\"\n"
        "    return {\n"
        "        \"result\": query,\n"
        "        \"extra\": kwargs,\n"
        "        \"note\": \"This is an editable draft. Replace with real business logic before production use.\",\n"
        "    }\n"
    )
    return {
        "name": _slugify_skill_name(compact[:42]),
        "description": f"Editable skill draft generated from admin request: {compact}",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "User request or business input",
                }
            },
            "required": ["query"],
        },
        "code": code,
    }


def _is_safe_skill_code(code: str) -> bool:
    lowered = code.lower()
    blocked_terms = (
        "import os",
        "import sys",
        "subprocess",
        "open(",
        "eval(",
        "exec(",
        "__import__",
        "socket",
        "requests",
        "httpx",
        "urllib",
        "shutil",
        "pathlib",
    )
    return "async def handler" in lowered and not any(term in lowered for term in blocked_terms)


@router.post("/skills/draft")
async def draft_skill(
    body: SkillDraftRequest,
    admin: dict = Depends(require_admin),
):
    """Generate an editable dynamic-skill draft for admin review."""
    prompt = body.prompt.strip()
    if not prompt:
        return {"code": 400, "message": "Please describe the skill to generate"}

    draft = _fallback_skill_draft(prompt)
    try:
        llm_text = await llm_service.chat(
            messages=[{
                "role": "user",
                "content": (
                    "You are a Skill generator for an admin console. Return only one JSON object with fields: "
                    "name, description, parameters, code. "
                    "name must be snake_case and valid as a Python identifier. "
                    "parameters must be a JSON Schema object. "
                    "code must define exactly one async Python function named handler that returns a dict. "
                    "Do not use file IO, network IO, subprocesses, eval, exec, imports, or Markdown. "
                    "Keep the generated code as a safe editable draft, not production side effects.\n"
                    f"Admin request: {prompt}"
                ),
            }],
            temperature=0.2,
            source="skill_builder",
        )
        parsed = _extract_json_object(llm_text or "") if llm_text else None
        if isinstance(parsed, dict):
            candidate = {
                "name": _slugify_skill_name(str(parsed.get("name") or draft["name"])),
                "description": str(parsed.get("description") or draft["description"]),
                "parameters": parsed.get("parameters") if isinstance(parsed.get("parameters"), dict) else draft["parameters"],
                "code": str(parsed.get("code") or draft["code"]),
            }
            if _is_safe_skill_code(candidate["code"]):
                compile(candidate["code"], "<skill_draft>", "exec")
                return {"code": 200, "message": "Skill draft generated", "data": candidate}
    except Exception as exc:  # noqa: BLE001
        draft["description"] += f" (AI draft fallback used: {exc})"

    return {"code": 200, "message": "Skill draft generated from template", "data": draft}


@router.post("/skills")
async def register_skill(
    body: SkillRegisterRequest,
    admin: dict = Depends(require_admin),
):
    """注册新技能到SkillRegistry
    
    如果已存在同名技能则跳过。code 字段为 Python async handler 源码，
    函数签名必须为: async def handler(**kwargs) -> dict
    """
    if registry.get_skill(body.name):
        return {"code": 400, "message": f"技能 '{body.name}' 已存在"}

    # 编译验证Python代码
    if body.code:
        try:
            compile(body.code, "<skill>", "exec")
        except SyntaxError as e:
            return {"code": 400, "message": f"代码语法错误: {e}"}

    # 注册到registry
    registry.register_dynamic(
        name=body.name,
        description=body.description,
        parameters_schema=body.parameters,
        code=body.code,
    )

    return {"code": 200, "message": f"技能 '{body.name}' 注册成功"}


@router.delete("/skills/{skill_name}")
async def unregister_skill(
    skill_name: str,
    admin: dict = Depends(require_admin),
):
    """删除已注册的技能"""
    if not registry.get_skill(skill_name):
        raise HTTPException(status_code=404, detail=f"技能 '{skill_name}' 不存在")
    registry.unregister(skill_name)
    return {"code": 200, "message": f"技能 '{skill_name}' 已删除"}


# ----- 系统设置（持久化到 system_settings 表）-----

class SystemSettingsRequest(BaseModel):
    settings: dict


class KnowledgeSearchRequest(BaseModel):
    query: str
    top_k: int = 8
    source_types: Optional[list[str]] = None


@router.get("/settings")
async def get_settings(
    admin: dict = Depends(require_admin),
):
    """获取系统配置（含 API Key 是否已配置的状态，但不回显明文）"""
    data = runtime_settings.all_settings()
    data["deepseek_key_set"] = bool(app_settings.DEEPSEEK_API_KEY)
    data["kimi_key_set"] = bool(app_settings.KIMI_API_KEY)
    data["ollama_base_url"] = app_settings.OLLAMA_BASE_URL
    data["ollama_default_model"] = app_settings.OLLAMA_MODEL
    data["ollama_embedding_model"] = app_settings.OLLAMA_EMBEDDING_MODEL or ""
    return {"code": 200, "data": data}


@router.get("/ollama/status")
async def ollama_status(
    admin: dict = Depends(require_admin),
):
    """检测 Ollama 本地服务是否在线及已安装模型。"""
    from ...ai.llm_service import llm_service
    status = await llm_service.check_ollama_status()
    return {"code": 200, "data": status}


@router.put("/settings")
async def update_settings(
    body: SystemSettingsRequest,
    admin: dict = Depends(require_admin),
):
    """更新并持久化系统配置（provider/模型等切换立即生效）"""
    data = await runtime_settings.set_many(async_session_factory, body.settings)
    return {"code": 200, "message": "设置已更新", "data": data}


# ----- 知识库向量化 -----

@router.get("/knowledge/stats")
async def get_knowledge_stats(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    from ...services.knowledge_index_service import knowledge_stats
    return {"code": 200, "data": await knowledge_stats(db)}


@router.post("/knowledge/index-pending")
async def index_pending_knowledge(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    from ...services.knowledge_index_service import index_all_pending
    return {"code": 200, "data": await index_all_pending(db)}


@router.post("/knowledge/rebuild")
async def rebuild_knowledge(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    from ...services.knowledge_index_service import rebuild_all
    return {"code": 200, "data": await rebuild_all(db)}


@router.post("/knowledge/search")
async def search_knowledge(
    body: KnowledgeSearchRequest,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    from ...services.knowledge_index_service import search_knowledge
    return {
        "code": 200,
        "data": await search_knowledge(
            db,
            body.query,
            top_k=body.top_k,
            source_types=body.source_types,
        ),
    }


# ----- 群组匹配规则 -----

@router.get("/workflows/status")
async def get_workflow_status(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """Status for persona processing and knowledge-vectorization loops."""
    from sqlalchemy import func
    from ...models.models import KnowledgeChunk, KnowledgeVector, User, UserEvent, VectorRecord
    from ...ai import vector_store
    from ...services.knowledge_index_service import knowledge_stats

    total_events = await db.scalar(select(func.count(UserEvent.id))) or 0
    pending_events = await db.scalar(
        select(func.count(UserEvent.id)).where(UserEvent.processed == False)  # noqa: E712
    ) or 0
    processed_events = await db.scalar(
        select(func.count(UserEvent.id)).where(UserEvent.processed == True)  # noqa: E712
    ) or 0
    failed_events = await db.scalar(
        select(func.count(UserEvent.id)).where(UserEvent.process_error != "")
    ) or 0

    event_type_rows = (
        await db.execute(
            select(UserEvent.event_type, func.count(UserEvent.id))
            .group_by(UserEvent.event_type)
            .order_by(func.count(UserEvent.id).desc())
            .limit(12)
        )
    ).all()
    recent_errors = (
        await db.execute(
            select(UserEvent)
            .where(UserEvent.process_error != "")
            .order_by(UserEvent.created_at.desc(), UserEvent.id.desc())
            .limit(8)
        )
    ).scalars().all()
    recent_source_events = []
    for source_name in ("chat", "query", "massive_vector_seed_v1"):
        recent_source_events.extend(
            (
                await db.execute(
                    select(UserEvent, User.username, User.nickname)
                    .join(User, User.id == UserEvent.user_id)
                    .where(UserEvent.content != "", UserEvent.source == source_name)
                    .order_by(UserEvent.created_at.desc(), UserEvent.id.desc())
                    .limit(4)
                )
            ).all()
        )

    pending_vectors = await db.scalar(
        select(func.count(KnowledgeChunk.id))
        .outerjoin(KnowledgeVector, KnowledgeVector.chunk_id == KnowledgeChunk.id)
        .where(KnowledgeVector.id.is_(None))
    ) or 0
    latest_chunk = (
        await db.execute(
            select(KnowledgeChunk)
            .order_by(KnowledgeChunk.indexed_at.desc(), KnowledgeChunk.updated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    vector_record_total = await db.scalar(select(func.count(VectorRecord.id))) or 0
    vector_record_empty = await db.scalar(
        select(func.count(VectorRecord.id)).where(VectorRecord.dim <= 0)
    ) or 0
    vector_type_rows = (
        await db.execute(
            select(VectorRecord.ref_type, func.count(VectorRecord.id))
            .group_by(VectorRecord.ref_type)
            .order_by(func.count(VectorRecord.id).desc())
        )
    ).all()
    vector_dim_rows = (
        await db.execute(
            select(VectorRecord.dim, func.count(VectorRecord.id))
            .group_by(VectorRecord.dim)
            .order_by(func.count(VectorRecord.id).desc())
            .limit(8)
        )
    ).all()

    knowledge_stats_data = await knowledge_stats(db)
    knowledge_total = knowledge_stats_data.get("total_chunks", 0) or 0
    knowledge_vectors = knowledge_stats_data.get("total_vectors", 0) or 0
    knowledge_coverage = round((knowledge_vectors / knowledge_total) * 100, 2) if knowledge_total else 0.0

    probe_query = "成都 数据分析 SQL Python 就业政策"
    knowledge_probe_hits: list[dict] = []
    knowledge_probe_status = "empty"
    vector_probe_hits: list[dict] = []
    vector_probe_status = "empty"
    if knowledge_vectors == 0:
        knowledge_probe_status = "empty"
    elif knowledge_vectors > 5000:
        knowledge_probe_status = "skipped_large"
    else:
        try:
            from ...services.knowledge_index_service import search_knowledge

            knowledge_probe_hits = await search_knowledge(db, probe_query, top_k=3)
            knowledge_probe_status = "hit" if knowledge_probe_hits else "miss"
        except Exception:
            knowledge_probe_hits = []
            knowledge_probe_status = "error"
    if vector_record_total == 0:
        vector_probe_status = "empty"
    elif vector_record_total > 5000:
        vector_probe_status = "skipped_large"
    else:
        try:
            vector_probe_hits = [
                {"ref_id": ref_id, "score": round(score, 4)}
                for ref_id, score in await vector_store.search(db, "job", probe_query, top_k=3)
            ]
            vector_probe_status = "hit" if vector_probe_hits else "miss"
        except Exception:
            vector_probe_hits = []
            vector_probe_status = "error"

    vector_health = "empty"
    if vector_record_total and vector_record_empty == 0:
        vector_health = "healthy"
    elif vector_record_total:
        vector_health = "warning"

    knowledge_health = "empty"
    if knowledge_total and pending_vectors == 0 and knowledge_vectors:
        knowledge_health = "healthy"
    elif knowledge_total:
        knowledge_health = "warning"

    return {
        "code": 200,
        "data": {
            "persona": {
                "total_events": total_events,
                "pending_events": pending_events,
                "processed_events": processed_events,
                "failed_events": failed_events,
                "event_types": [
                    {"event_type": event_type, "count": count}
                    for event_type, count in event_type_rows
                ],
                "recent_errors": [
                    {
                        "id": event.id,
                        "user_id": event.user_id,
                        "event_type": event.event_type,
                        "source": event.source,
                        "error": event.process_error,
                        "created_at": str(event.created_at) if event.created_at else None,
                    }
                    for event in recent_errors
                ],
                "recent_source_events": [
                    {
                        "id": event.id,
                        "user_id": event.user_id,
                        "username": username,
                        "nickname": nickname,
                        "event_type": event.event_type,
                        "source": event.source,
                        "source_id": event.source_id,
                        "processed": event.processed,
                        "content": (event.content or "")[:160],
                        "visible_in": (event.metadata_json or {}).get("visible_in"),
                        "room_name": (event.metadata_json or {}).get("room_name"),
                        "title": (event.metadata_json or {}).get("title"),
                        "created_at": str(event.created_at) if event.created_at else None,
                    }
                    for event, username, nickname in recent_source_events
                ],
            },
            "knowledge": {
                **knowledge_stats_data,
                "pending_vectors": pending_vectors,
                "coverage_percent": knowledge_coverage,
                "health": knowledge_health,
                "probe_query": probe_query,
                "probe_status": knowledge_probe_status,
                "probe_hits": [
                    {
                        "title": hit.get("title"),
                        "source_type": hit.get("source_type"),
                        "score": hit.get("score"),
                    }
                    for hit in knowledge_probe_hits
                ],
                "latest_chunk": {
                    "id": latest_chunk.id,
                    "source_type": latest_chunk.source_type,
                    "source_id": latest_chunk.source_id,
                    "title": latest_chunk.title,
                    "indexed_at": str(latest_chunk.indexed_at) if latest_chunk.indexed_at else None,
                } if latest_chunk else None,
            },
            "vector_db": {
                "health": vector_health,
                "total_records": vector_record_total,
                "empty_records": vector_record_empty,
                "expected_hash_dim": vector_store.DIM,
                "by_ref_type": [
                    {"ref_type": ref_type, "count": count}
                    for ref_type, count in vector_type_rows
                ],
                "dim_distribution": [
                    {"dim": dim, "count": count}
                    for dim, count in vector_dim_rows
                ],
                "probe_query": probe_query,
                "probe_status": vector_probe_status,
                "probe_hits": vector_probe_hits,
            },
            "workers": {
                "persona_loop": "started_on_app_start",
                "knowledge_index_loop": "started_on_app_start",
            },
        },
    }


@router.get("/user-operations")
async def get_user_operations(
    limit: int = 20,
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Admin overview for user-facing business loops."""
    from sqlalchemy import func
    from ...models.models import (
        CareerAssessment,
        CrawlRequest,
        DwdJobPost,
        Favorite,
        InterviewSession,
        JobApplication,
        KnowledgeChunk,
        KnowledgeVector,
        Resume,
        User,
        UserEvent,
        UserFeedback,
        WorkflowDefinition,
        WorkflowRun,
    )

    limit = max(5, min(limit, 50))

    def dt(value):
        return value.isoformat() if value else None

    total_users = await db.scalar(select(func.count(User.id))) or 0
    profiled_users = await db.scalar(
        select(func.count(User.id)).where(
            (User.major != "") | (User.target_position != "") | (User.target_city != "")
        )
    ) or 0
    total_resumes = await db.scalar(select(func.count(Resume.id))) or 0
    optimized_resumes = await db.scalar(select(func.count(Resume.id)).where(Resume.last_optimized_at.is_not(None))) or 0
    total_applications = await db.scalar(select(func.count(JobApplication.id))) or 0
    total_interviews = await db.scalar(select(func.count(InterviewSession.id))) or 0
    total_assessments = await db.scalar(select(func.count(CareerAssessment.id))) or 0
    total_favorites = await db.scalar(select(func.count(Favorite.id))) or 0
    total_feedback = await db.scalar(select(func.count(UserFeedback.id))) or 0
    pending_crawls = await db.scalar(select(func.count(CrawlRequest.id)).where(CrawlRequest.status == "pending")) or 0
    failed_crawls = await db.scalar(select(func.count(CrawlRequest.id)).where(CrawlRequest.status == "failed")) or 0
    user_events = await db.scalar(select(func.count(UserEvent.id))) or 0
    pending_events = await db.scalar(select(func.count(UserEvent.id)).where(UserEvent.processed == False)) or 0  # noqa: E712
    errored_events = await db.scalar(select(func.count(UserEvent.id)).where(UserEvent.process_error != "")) or 0
    knowledge_chunks = await db.scalar(select(func.count(KnowledgeChunk.id))) or 0
    knowledge_vectors = await db.scalar(select(func.count(KnowledgeVector.id))) or 0
    workflow_runs = await db.scalar(select(func.count(WorkflowRun.id))) or 0

    app_status_rows = (
        await db.execute(
            select(JobApplication.status, func.count(JobApplication.id))
            .group_by(JobApplication.status)
            .order_by(func.count(JobApplication.id).desc())
        )
    ).all()
    favorite_rows = (
        await db.execute(
            select(Favorite.target_type, func.count(Favorite.id))
            .group_by(Favorite.target_type)
            .order_by(func.count(Favorite.id).desc())
        )
    ).all()
    event_rows = (
        await db.execute(
            select(UserEvent.event_type, func.count(UserEvent.id))
            .group_by(UserEvent.event_type)
            .order_by(func.count(UserEvent.id).desc())
            .limit(8)
        )
    ).all()

    recent_apps = (
        await db.execute(
            select(JobApplication, User, DwdJobPost, Resume)
            .join(User, User.id == JobApplication.user_id)
            .join(DwdJobPost, DwdJobPost.id == JobApplication.job_id)
            .outerjoin(Resume, Resume.id == JobApplication.resume_id)
            .order_by(JobApplication.updated_at.desc(), JobApplication.id.desc())
            .limit(limit)
        )
    ).all()
    recent_feedback = (
        await db.execute(
            select(UserFeedback, User)
            .join(User, User.id == UserFeedback.user_id)
            .order_by(UserFeedback.created_at.desc(), UserFeedback.id.desc())
            .limit(limit)
        )
    ).all()
    recent_crawls = (
        await db.execute(
            select(CrawlRequest, User)
            .join(User, User.id == CrawlRequest.user_id)
            .order_by(CrawlRequest.created_at.desc(), CrawlRequest.id.desc())
            .limit(limit)
        )
    ).all()
    recent_interviews = (
        await db.execute(
            select(InterviewSession, User)
            .join(User, User.id == InterviewSession.user_id)
            .order_by(InterviewSession.updated_at.desc(), InterviewSession.id.desc())
            .limit(limit)
        )
    ).all()
    recent_assessments = (
        await db.execute(
            select(CareerAssessment, User)
            .join(User, User.id == CareerAssessment.user_id)
            .order_by(CareerAssessment.created_at.desc(), CareerAssessment.id.desc())
            .limit(limit)
        )
    ).all()
    recent_events = (
        await db.execute(
            select(UserEvent, User)
            .join(User, User.id == UserEvent.user_id)
            .order_by(UserEvent.created_at.desc(), UserEvent.id.desc())
            .limit(limit)
        )
    ).all()
    recent_workflow_runs = (
        await db.execute(
            select(WorkflowRun, WorkflowDefinition, User)
            .join(WorkflowDefinition, WorkflowDefinition.id == WorkflowRun.workflow_id)
            .outerjoin(User, User.id == WorkflowRun.user_id)
            .order_by(WorkflowRun.created_at.desc(), WorkflowRun.id.desc())
            .limit(limit)
        )
    ).all()

    knowledge_coverage = round((knowledge_vectors / knowledge_chunks) * 100, 2) if knowledge_chunks else 0.0
    profile_coverage = round((profiled_users / total_users) * 100, 2) if total_users else 0.0

    health = [
        {
            "name": "用户画像采集",
            "status": "healthy" if profile_coverage >= 60 else ("warning" if profiled_users else "empty"),
            "summary": f"{profiled_users}/{total_users} 位用户已有基础画像字段",
            "hint": "用户注册、资料编辑、聊天、查询、收藏等行为会进入画像事件池。",
        },
        {
            "name": "RAG 知识库接入",
            "status": "healthy" if knowledge_chunks and knowledge_vectors >= knowledge_chunks else ("warning" if knowledge_chunks else "empty"),
            "summary": f"{knowledge_vectors}/{knowledge_chunks} 个知识块已向量化",
            "hint": "岗位、政策、采集记录和高价值用户事件应持续进入知识库。",
        },
        {
            "name": "工作流调用",
            "status": "healthy" if workflow_runs else "empty",
            "summary": f"累计 {workflow_runs} 次工作流运行",
            "hint": "数字员工 mention、策略生成、画像处理等应沉淀为可审计工作流运行记录。",
        },
        {
            "name": "待处理采集请求",
            "status": "warning" if pending_crawls or failed_crawls else "healthy",
            "summary": f"待审核 {pending_crawls}，失败 {failed_crawls}",
            "hint": "用户提交的新站点需要管理员审核或由采集/清洗工作流自动处理。",
        },
    ]

    return {
        "code": 200,
        "data": {
            "summary": {
                "total_users": total_users,
                "profiled_users": profiled_users,
                "profile_coverage": profile_coverage,
                "resumes": total_resumes,
                "optimized_resumes": optimized_resumes,
                "applications": total_applications,
                "interviews": total_interviews,
                "assessments": total_assessments,
                "favorites": total_favorites,
                "feedback": total_feedback,
                "pending_crawls": pending_crawls,
                "user_events": user_events,
                "pending_events": pending_events,
                "errored_events": errored_events,
                "knowledge_coverage": knowledge_coverage,
                "workflow_runs": workflow_runs,
            },
            "breakdowns": {
                "applications": [{"name": k or "unknown", "count": v} for k, v in app_status_rows],
                "favorites": [{"name": k or "unknown", "count": v} for k, v in favorite_rows],
                "events": [{"name": k or "unknown", "count": v} for k, v in event_rows],
            },
            "health": health,
            "recent": {
                "applications": [
                    {
                        "id": app.id,
                        "user": user.nickname or user.username,
                        "job": job.title,
                        "company": job.company,
                        "city": job.city,
                        "status": app.status,
                        "resume": resume.title if resume else "",
                        "updated_at": dt(app.updated_at),
                    }
                    for app, user, job, resume in recent_apps
                ],
                "feedback": [
                    {
                        "id": row.id,
                        "user": user.nickname or user.username,
                        "category": row.category,
                        "content": row.content,
                        "created_at": dt(row.created_at),
                    }
                    for row, user in recent_feedback
                ],
                "crawl_requests": [
                    {
                        "id": row.id,
                        "user": user.nickname or user.username,
                        "url": row.url,
                        "reason": row.reason,
                        "status": row.status,
                        "risk_level": row.risk_level,
                        "result_summary": row.result_summary,
                        "created_at": dt(row.created_at),
                    }
                    for row, user in recent_crawls
                ],
                "interviews": [
                    {
                        "id": row.id,
                        "user": user.nickname or user.username,
                        "target_position": row.target_position,
                        "status": row.status,
                        "score": row.overall_score,
                        "turn": row.turn_index,
                        "updated_at": dt(row.updated_at),
                    }
                    for row, user in recent_interviews
                ],
                "assessments": [
                    {
                        "id": row.id,
                        "user": user.nickname or user.username,
                        "directions": row.directions or [],
                        "created_at": dt(row.created_at),
                    }
                    for row, user in recent_assessments
                ],
                "events": [
                    {
                        "id": row.id,
                        "user": user.nickname or user.username,
                        "event_type": row.event_type,
                        "source": row.source,
                        "content": row.content,
                        "processed": row.processed,
                        "process_error": row.process_error,
                        "created_at": dt(row.created_at),
                    }
                    for row, user in recent_events
                ],
                "workflow_runs": [
                    {
                        "id": run.id,
                        "workflow": workflow.name,
                        "workflow_code": workflow.code,
                        "user": (user.nickname or user.username) if user else "-",
                        "trigger_mode": run.trigger_mode,
                        "status": run.status,
                        "admin_summary": run.admin_summary or {},
                        "created_at": dt(run.created_at),
                    }
                    for run, workflow, user in recent_workflow_runs
                ],
            },
        },
    }


@router.get("/matching-rules")
async def get_matching_rules(
    admin: dict = Depends(require_admin),
):
    """获取群组自动匹配配置"""
    return {"code": 200, "data": {
        "enabled": runtime_settings.get("enable_auto_group_match", True),
        "match_tags": runtime_settings.get("auto_match_tags", []),
    }}


@router.put("/matching-rules")
async def update_matching_rules(
    body: dict,
    admin: dict = Depends(require_admin),
):
    """更新群组匹配规则"""
    updates = {}
    if "enabled" in body:
        updates["enable_auto_group_match"] = body["enabled"]
    if "match_tags" in body:
        updates["auto_match_tags"] = body["match_tags"]
    await runtime_settings.set_many(async_session_factory, updates)
    return {"code": 200, "message": "匹配规则已更新"}


# ----- 系统日志（简化） -----

@router.get("/logs")
async def get_system_logs(
    limit: int = 100,
    admin: dict = Depends(require_admin),
):
    """获取系统操作日志（采集任务日志摘要）"""
    from ...models.models import CollectionTask
    from ...db.database import async_session_factory

    async with async_session_factory() as db:
        result = await db.execute(
            select(CollectionTask)
            .order_by(CollectionTask.created_at.desc())
            .limit(limit)
        )
        tasks = result.scalars().all()
        return {"code": 200, "data": [
            {
                "id": t.id,
                "source_id": t.source_id,
                "status": t.status,
                "records_found": t.records_found,
                "records_inserted": t.records_inserted,
                "error_message": t.error_message,
                "started_at": str(t.started_at) if t.started_at else None,
                "finished_at": str(t.finished_at) if t.finished_at else None,
            }
            for t in tasks
        ]}
