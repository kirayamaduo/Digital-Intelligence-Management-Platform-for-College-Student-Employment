"""系统设置 API 路由"""
import json
import re

from fastapi import APIRouter, Depends, HTTPException, Query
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


# ----- 推荐向量批处理（本地 GPU 离线导出语义向量） -----
#
# 用途：把"智能推荐"（同学撮合 + 群组推荐）用的哈希词袋向量，替换成真实语义
# embedding（如 Ollama bge-m3）。服务器本身不跑 GPU 模型，改由用户的本地
# GPU 机器（如 Windows + RTX 4050）批量拉取待处理文本 → 本地算好向量 → 写回。
#
# 配套脚本：backend/scripts/gpu_embed_export.py（在 GPU 机器上运行）

VECTOR_REF_TYPES = {"user", "room"}


class VectorPendingItem(BaseModel):
    ref_type: str
    ref_id: int
    text: str


class VectorUpsertItem(BaseModel):
    ref_type: str
    ref_id: int
    vector: list[float]
    backend: str = "ollama"


class VectorUpsertRequest(BaseModel):
    items: list[VectorUpsertItem]


@router.get("/vectors/pending")
async def get_pending_vectors(
    ref_type: str = Query(..., description="user | room"),
    limit: int = Query(300, le=2000),
    force: bool = Query(False, description="true=忽略已有语义向量，全部重新导出"),
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """返回待计算真实语义向量的文本列表，供本地 GPU 脚本拉取。"""
    from ...models.models import ChatRoom, User, UserRole, UserStatus, VectorRecord
    from ...ai import vector_store
    from ...services.interest_service import batch_recent_interest_keywords

    if ref_type not in VECTOR_REF_TYPES:
        raise HTTPException(status_code=400, detail=f"暂不支持 ref_type={ref_type}")

    texts: dict[int, str] = {}
    if ref_type == "user":
        rows = (
            await db.execute(
                select(User).where(User.role == UserRole.USER, User.status == UserStatus.ACTIVE)
            )
        ).scalars().all()
        ids = [u.id for u in rows]
        keyword_map = await batch_recent_interest_keywords(db, ids)
        for u in rows:
            texts[u.id] = vector_store.user_profile_text(u, extra_keywords=keyword_map.get(u.id, []))
    else:
        rows = (await db.execute(select(ChatRoom).where(ChatRoom.is_active == True))).scalars().all()  # noqa: E712
        for r in rows:
            texts[r.id] = vector_store.room_text(r)

    existing_backend: dict[int, str] = {}
    if not force:
        existing_rows = (
            await db.execute(
                select(VectorRecord.ref_id, VectorRecord.backend).where(VectorRecord.ref_type == ref_type)
            )
        ).all()
        existing_backend = {ref_id: backend for ref_id, backend in existing_rows}

    items = []
    for ref_id, text in texts.items():
        if not text.strip():
            continue
        if not force and existing_backend.get(ref_id, "hash") != "hash":
            continue  # 已经写过真实语义向量，跳过，除非强制全量重算
        items.append({"ref_type": ref_type, "ref_id": ref_id, "text": text})

    return {
        "code": 200,
        "data": {"ref_type": ref_type, "total": len(items), "items": items[:limit]},
    }


@router.post("/vectors/upsert")
async def upsert_vectors(
    body: VectorUpsertRequest,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """本地 GPU 脚本算好向量后，批量写回 vector_records。"""
    from ...models.models import VectorRecord

    upserted = 0
    for item in body.items:
        if item.ref_type not in VECTOR_REF_TYPES or not item.vector:
            continue
        vec = [float(x) for x in item.vector]
        rec = (
            await db.execute(
                select(VectorRecord).where(
                    VectorRecord.ref_type == item.ref_type, VectorRecord.ref_id == item.ref_id
                )
            )
        ).scalar_one_or_none()
        if rec:
            rec.vector = vec
            rec.dim = len(vec)
            rec.backend = item.backend
        else:
            db.add(
                VectorRecord(
                    ref_type=item.ref_type,
                    ref_id=item.ref_id,
                    vector=vec,
                    dim=len(vec),
                    backend=item.backend,
                    text="",
                )
            )
        upserted += 1
    await db.commit()
    return {"code": 200, "data": {"upserted": upserted}}


@router.get("/vectors/stats")
async def get_vector_backend_stats(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """按 ref_type + backend 统计向量覆盖情况，方便确认 GPU 批处理是否生效。"""
    from sqlalchemy import func
    from ...models.models import VectorRecord

    rows = (
        await db.execute(
            select(VectorRecord.ref_type, VectorRecord.backend, func.count(VectorRecord.id))
            .group_by(VectorRecord.ref_type, VectorRecord.backend)
        )
    ).all()
    return {
        "code": 200,
        "data": [
            {"ref_type": ref_type, "backend": backend or "hash", "count": count}
            for ref_type, backend, count in rows
        ],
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


@router.get("/talent-insights")
async def get_talent_insights(
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """人才洞察：学生求职漏斗 + 投递管线 + 岗位技能供需/缺口热力。

    - seeker_funnel：以「独立学生数」衡量的求职推进漏斗（画像→简历→投递→面试→Offer）。
    - application_pipeline：投递记录按状态分布（管线各阶段体量）。
    - skill_supply_demand：岗位库需求技能热度 vs 学生具备该技能人数，缺口 = 需求高但供给低。
    """
    from sqlalchemy import func
    from ...models.models import (
        DwdJobPost,
        InterviewSession,
        JobApplication,
        Resume,
        User,
        UserRole,
    )
    from ...services.job_match_service import extract_job_skills, normalize_user_skills

    total_students = await db.scalar(
        select(func.count(User.id)).where(User.role == UserRole.USER)
    ) or 0
    profiled = await db.scalar(
        select(func.count(User.id)).where(
            User.role == UserRole.USER,
            (User.major != "") | (User.target_position != "") | (User.target_city != ""),
        )
    ) or 0
    users_with_resume = await db.scalar(
        select(func.count(func.distinct(Resume.user_id)))
    ) or 0
    users_with_app = await db.scalar(
        select(func.count(func.distinct(JobApplication.user_id)))
    ) or 0
    users_interview = await db.scalar(
        select(func.count(func.distinct(InterviewSession.user_id)))
    ) or 0
    users_offer = await db.scalar(
        select(func.count(func.distinct(JobApplication.user_id))).where(JobApplication.status == "offer")
    ) or 0

    seeker_funnel = [
        {"name": "完善画像", "value": int(profiled)},
        {"name": "创建简历", "value": int(users_with_resume)},
        {"name": "投递岗位", "value": int(users_with_app)},
        {"name": "模拟面试", "value": int(users_interview)},
        {"name": "拿到 Offer", "value": int(users_offer)},
    ]

    status_order = ["saved", "applied", "written_test", "interview", "offer", "rejected"]
    status_labels = {
        "saved": "待投递", "applied": "已投递", "written_test": "笔试",
        "interview": "面试", "offer": "Offer", "rejected": "未通过",
    }
    app_rows = dict(
        (await db.execute(
            select(JobApplication.status, func.count(JobApplication.id)).group_by(JobApplication.status)
        )).all()
    )
    application_pipeline = [
        {"name": status_labels.get(s, s), "key": s, "value": int(app_rows.get(s, 0))}
        for s in status_order
    ]

    # 岗位技能需求（对最新岗位池抽取要求技能）
    jobs = (await db.execute(
        select(DwdJobPost).order_by(DwdJobPost.created_at.desc()).limit(400)
    )).scalars().all()
    demand: dict[str, int] = {}
    for job in jobs:
        for sk in set(extract_job_skills(job)):
            demand[sk] = demand.get(sk, 0) + 1

    # 学生技能供给（统计每个技能有多少学生具备）
    student_skill_rows = (await db.execute(
        select(User.skills).where(User.role == UserRole.USER)
    )).all()
    supply: dict[str, int] = {}
    for (skills,) in student_skill_rows:
        norm = normalize_user_skills(skills if isinstance(skills, list) else [])
        for sk in norm:
            supply[sk] = supply.get(sk, 0) + 1

    top_skills = sorted(demand.items(), key=lambda x: x[1], reverse=True)[:15]
    skill_supply_demand = [
        {
            "skill": sk,
            "demand": cnt,
            "supply": supply.get(sk, 0),
            # 缺口指数：需求越高、学生供给越少，缺口越大（0~100）
            "gap": min(100.0, round(cnt / (supply.get(sk, 0) + 1) * 10, 1)),
        }
        for sk, cnt in top_skills
    ]

    return {
        "code": 200,
        "data": {
            "seeker_funnel": seeker_funnel,
            "application_pipeline": application_pipeline,
            "skill_supply_demand": skill_supply_demand,
            "analyzed_jobs": len(jobs),
            "total_students": int(total_students),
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
