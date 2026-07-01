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


# ----- 管理员本机转发代理（relay agent）-----
# 网络层被目标站点按 IP 段屏蔽时，把抓取任务转发给管理员本机运行的 tools/relay_agent/，
# 用其真实出口 IP 完成请求，不涉及任何代理/翻墙服务。令牌与登录会话完全独立。

@router.get("/relay/status")
async def get_relay_status(
    admin: dict = Depends(require_admin),
):
    """转发助手在线状态 + 最近一次令牌生成的审计信息（不回显令牌明文）。"""
    from ...services import relay_service

    data = relay_service.registry.status()
    data["token_issued"] = int(runtime_settings.get("relay_token_version", 0) or 0) > 0
    data["token_issued_at"] = runtime_settings.get("relay_token_issued_at", "")
    data["token_issued_by"] = runtime_settings.get("relay_token_issued_by", "")
    return {"code": 200, "data": data}


@router.post("/relay/token")
async def create_relay_token_endpoint(
    admin: dict = Depends(require_admin),
):
    """生成/重置转发助手令牌：旧令牌立即失效（版本号+1）。明文令牌只在本次响应中返回一次，
    刷新页面后无法再次查看，需要立即复制到 tools/relay_agent/.env 的 RELAY_TOKEN。"""
    from datetime import datetime, timezone
    from ...core.security import create_relay_token
    from ...models.models import User

    user_id = int(admin.get("sub"))
    async with async_session_factory() as session:
        user = await session.get(User, user_id)
        username = user.username if user else f"用户{user_id}"

    next_version = int(runtime_settings.get("relay_token_version", 0) or 0) + 1
    token = create_relay_token(user_id, next_version)
    issued_at = datetime.now(timezone.utc).isoformat()
    await runtime_settings.set_many(async_session_factory, {
        "relay_token_version": next_version,
        "relay_token_issued_at": issued_at,
        "relay_token_issued_by": username,
    })
    return {
        "code": 200,
        "message": "转发令牌已生成，请立即复制，刷新后不再显示",
        "data": {"token": token, "issued_at": issued_at, "issued_by": username},
    }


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
                select(User)
                .where(User.role == UserRole.USER, User.status == UserStatus.ACTIVE)
                .order_by(User.id.asc())
            )
        ).scalars().all()
        ids = [u.id for u in rows]
        keyword_map = await batch_recent_interest_keywords(db, ids)
        for u in rows:
            texts[u.id] = vector_store.user_profile_text(u, extra_keywords=keyword_map.get(u.id, []))
    else:
        rows = (
            await db.execute(select(ChatRoom).where(ChatRoom.is_active == True).order_by(ChatRoom.id.asc()))  # noqa: E712
        ).scalars().all()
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


# ----- 文件管理（聊天/上传文件集中管理 + 去重统计） -----

@router.get("/files")
async def list_uploaded_files(
    category: Optional[str] = Query(None, description="file / image，留空为全部"),
    limit: int = Query(50, ge=1, le=200),
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """列出集中管理的上传文件（含去重引用次数）。"""
    from sqlalchemy import func
    from ...models.models import UploadedFile, User

    stmt = select(UploadedFile).order_by(UploadedFile.last_used_at.desc())
    if category in ("file", "image"):
        stmt = stmt.where(UploadedFile.category == category)
    rows = (await db.execute(stmt.limit(limit))).scalars().all()

    uploader_ids = {r.uploader_id for r in rows if r.uploader_id}
    names: dict[int, str] = {}
    if uploader_ids:
        for uid, uname, nick in (await db.execute(
            select(User.id, User.username, User.nickname).where(User.id.in_(uploader_ids))
        )).all():
            names[uid] = nick or uname

    items = [
        {
            "id": r.id,
            "name": r.original_name,
            "url": r.url,
            "size": r.size,
            "category": r.category,
            "content_type": r.content_type,
            "ref_count": r.ref_count,
            "uploader": names.get(r.uploader_id or 0, "-"),
            "created_at": str(r.created_at) if r.created_at else None,
        }
        for r in rows
    ]
    return {"code": 200, "data": {"items": items}}


@router.get("/files/stats")
async def uploaded_files_stats(
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """文件存储概览：文件数、占用空间、去重节省空间、分类分布。"""
    from ...models.models import UploadedFile

    rows = (await db.execute(select(UploadedFile))).scalars().all()
    total_files = len(rows)
    stored_bytes = sum(r.size or 0 for r in rows)
    # 去重节省 = 每个文件 (引用次数-1) * 大小（这些字节因去重未重复落盘）
    saved_bytes = sum((max(0, (r.ref_count or 1) - 1)) * (r.size or 0) for r in rows)
    total_refs = sum(r.ref_count or 1 for r in rows)
    by_cat: dict[str, int] = {}
    for r in rows:
        by_cat[r.category] = by_cat.get(r.category, 0) + 1
    return {"code": 200, "data": {
        "total_files": total_files,
        "total_references": total_refs,
        "stored_bytes": stored_bytes,
        "saved_bytes": saved_bytes,
        "dedup_ratio": round(saved_bytes / (stored_bytes + saved_bytes) * 100, 1) if (stored_bytes + saved_bytes) else 0,
        "by_category": by_cat,
    }}


@router.delete("/files/{file_id}")
async def delete_uploaded_file(
    file_id: int,
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """删除一个上传文件（同时删除磁盘文件与登记记录）。"""
    from ...models.models import UploadedFile
    from ...services.upload_service import delete_local_upload

    row = await db.get(UploadedFile, file_id)
    if not row:
        return {"code": 404, "message": "文件不存在"}
    delete_local_upload(row.url)
    await db.delete(row)
    await db.commit()
    return {"code": 200, "message": "已删除"}


# ----- 群组管理（解散 / 封禁 / 禁言 / 移出 / 系统群公告 / 成员） -----

class AnnounceBody(BaseModel):
    content: str


async def _broadcast_room_system(room_id: int, content: str) -> None:
    """向群内在线成员广播一条系统消息，并持久化到聊天记录。"""
    try:
        from ...services.ws_manager import manager
        from ...main import persist_chat_message
        from datetime import datetime, timezone

        msg_id, created, _ = await persist_chat_message(
            room_id=room_id, user_id=None, content=content, message_type="text",
        )
        await manager.broadcast(room_id, {
            "type": "system", "id": msg_id, "content": content,
            "timestamp": created.isoformat(),
        })
    except Exception as exc:  # noqa: BLE001
        print(f"[group-admin] broadcast system 跳过: {exc}")


@router.get("/groups")
async def list_groups(
    include_inactive: bool = Query(True),
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """群组列表（含成员数/消息数/公告/封禁状态），供后台集中管理。"""
    from sqlalchemy import func
    from ...models.models import ChatRoom, ChatRoomMember, ChatMessage

    stmt = select(ChatRoom).order_by(ChatRoom.created_at.desc())
    if not include_inactive:
        stmt = stmt.where(ChatRoom.is_active == True)  # noqa: E712
    rooms = (await db.execute(stmt)).scalars().all()

    member_counts = dict((await db.execute(
        select(ChatRoomMember.room_id, func.count(ChatRoomMember.id)).group_by(ChatRoomMember.room_id)
    )).all())
    msg_counts = dict((await db.execute(
        select(ChatMessage.room_id, func.count(ChatMessage.id)).group_by(ChatMessage.room_id)
    )).all())

    items = [
        {
            "id": r.id,
            "name": r.name,
            "description": r.description,
            "room_type": r.room_type,
            "tags": r.tags or [],
            "announcement": r.announcement or "",
            "is_active": bool(r.is_active),
            "member_count": member_counts.get(r.id, 0),
            "message_count": msg_counts.get(r.id, 0),
            "created_at": str(r.created_at) if r.created_at else None,
        }
        for r in rooms
    ]
    return {"code": 200, "data": {"items": items}}


@router.get("/groups/{room_id}/members")
async def list_group_members(
    room_id: int,
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """查看群成员（含禁言状态）。"""
    from ...models.models import ChatRoom, ChatRoomMember, User

    room = await db.get(ChatRoom, room_id)
    if not room:
        return {"code": 404, "message": "群组不存在"}
    rows = (await db.execute(
        select(ChatRoomMember, User)
        .join(User, User.id == ChatRoomMember.user_id)
        .where(ChatRoomMember.room_id == room_id)
        .order_by(ChatRoomMember.joined_at.asc())
    )).all()
    members = [
        {
            "user_id": u.id,
            "username": u.username,
            "nickname": u.nickname or "",
            "avatar": u.avatar or "",
            "is_muted": bool(m.is_muted),
            "joined_at": str(m.joined_at) if m.joined_at else None,
        }
        for m, u in rows
    ]
    return {"code": 200, "data": {"room": {"id": room.id, "name": room.name}, "members": members}}


@router.post("/groups/{room_id}/announce")
async def set_group_announcement(
    room_id: int,
    body: AnnounceBody,
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """设置/更新系统群公告，并向群内广播。"""
    from ...models.models import ChatRoom

    room = await db.get(ChatRoom, room_id)
    if not room:
        return {"code": 404, "message": "群组不存在"}
    content = (body.content or "").strip()[:1000]
    room.announcement = content
    await db.commit()
    if content:
        await _broadcast_room_system(room_id, f"【群公告】{content}")
    return {"code": 200, "message": "公告已发布"}


@router.post("/groups/{room_id}/ban")
async def ban_group(
    room_id: int,
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """封禁群组（停用，成员不可再发言/进入，可解封）。"""
    from ...models.models import ChatRoom

    room = await db.get(ChatRoom, room_id)
    if not room:
        return {"code": 404, "message": "群组不存在"}
    await _broadcast_room_system(room_id, "本群已被管理员封禁，暂停使用。")
    room.is_active = False
    await db.commit()
    return {"code": 200, "message": "已封禁"}


@router.post("/groups/{room_id}/unban")
async def unban_group(
    room_id: int,
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """解封群组。"""
    from ...models.models import ChatRoom

    room = await db.get(ChatRoom, room_id)
    if not room:
        return {"code": 404, "message": "群组不存在"}
    room.is_active = True
    await db.commit()
    return {"code": 200, "message": "已解封"}


@router.delete("/groups/{room_id}")
async def dissolve_group(
    room_id: int,
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """解散群组：停用并清空成员（历史消息保留以备审计）。"""
    from sqlalchemy import delete as sa_delete
    from ...models.models import ChatRoom, ChatRoomMember

    room = await db.get(ChatRoom, room_id)
    if not room:
        return {"code": 404, "message": "群组不存在"}
    await _broadcast_room_system(room_id, "本群已被管理员解散。")
    room.is_active = False
    await db.execute(sa_delete(ChatRoomMember).where(ChatRoomMember.room_id == room_id))
    await db.commit()
    return {"code": 200, "message": "已解散"}


@router.post("/groups/{room_id}/members/{user_id}/mute")
async def mute_member(
    room_id: int,
    user_id: int,
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """禁言群成员。"""
    from ...models.models import ChatRoomMember

    m = (await db.execute(
        select(ChatRoomMember).where(
            ChatRoomMember.room_id == room_id, ChatRoomMember.user_id == user_id
        )
    )).scalar_one_or_none()
    if not m:
        return {"code": 404, "message": "该成员不在群内"}
    m.is_muted = True
    await db.commit()
    return {"code": 200, "message": "已禁言"}


@router.post("/groups/{room_id}/members/{user_id}/unmute")
async def unmute_member(
    room_id: int,
    user_id: int,
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """解除禁言。"""
    from ...models.models import ChatRoomMember

    m = (await db.execute(
        select(ChatRoomMember).where(
            ChatRoomMember.room_id == room_id, ChatRoomMember.user_id == user_id
        )
    )).scalar_one_or_none()
    if not m:
        return {"code": 404, "message": "该成员不在群内"}
    m.is_muted = False
    await db.commit()
    return {"code": 200, "message": "已解除禁言"}


@router.delete("/groups/{room_id}/members/{user_id}")
async def kick_member(
    room_id: int,
    user_id: int,
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """将成员移出群组。"""
    from ...models.models import ChatRoomMember

    m = (await db.execute(
        select(ChatRoomMember).where(
            ChatRoomMember.room_id == room_id, ChatRoomMember.user_id == user_id
        )
    )).scalar_one_or_none()
    if not m:
        return {"code": 404, "message": "该成员不在群内"}
    await db.delete(m)
    await db.commit()
    return {"code": 200, "message": "已移出"}


# ----- 数智大屏（可视化大屏数据聚合） -----

@router.get("/bigscreen")
async def bigscreen_overview(
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """数智大屏聚合数据：概览指标 / 城市分布(3D地球) / 方向分布 / 薪资 / 热门技能词云 / 岗位趋势 / 滚动播报。"""
    from collections import Counter
    from datetime import date, timedelta
    from sqlalchemy import func
    from ...models.models import (
        DwdJobPost, User, JobApplication, ChatRoom, ChatMessage, Resume, InterviewSession,
    )
    from ...services.job_match_service import extract_job_skills

    jobs = (await db.execute(select(DwdJobPost))).scalars().all()

    total_users = (await db.execute(select(func.count(User.id)))).scalar() or 0
    total_apps = (await db.execute(select(func.count(JobApplication.id)))).scalar() or 0
    total_rooms = (await db.execute(select(func.count(ChatRoom.id)))).scalar() or 0
    total_msgs = (await db.execute(select(func.count(ChatMessage.id)))).scalar() or 0
    total_resumes = (await db.execute(select(func.count(Resume.id)))).scalar() or 0
    total_interviews = (await db.execute(select(func.count(InterviewSession.id)))).scalar() or 0

    # 城市分布
    city_counter: Counter = Counter()
    cat_counter: Counter = Counter()
    salary_by_cat: dict[str, list[float]] = {}
    skill_counter: Counter = Counter()
    trend_counter: Counter = Counter()

    today = date.today()
    for j in jobs:
        # “未知”城市 / 未做中文映射的国际招聘站点原始地址（含拉丁字母，如
        # "Durham, North Carolina, USA"）都不是真实城市，会污染 3D 地球/城市榜单，
        # 大屏城市维度直接跳过。
        city = (j.city or "").strip()
        if city and city != "未知" and not re.search(r"[A-Za-z]", city):
            city_counter[city] += 1
        if j.category:
            cat_counter[j.category.strip()] += 1
        if j.salary_min and j.salary_max:
            salary_by_cat.setdefault(j.category or "其他", []).append((j.salary_min + j.salary_max) / 2)
        for sk in extract_job_skills(j):
            skill_counter[sk] += 1
        if j.publish_date:
            try:
                delta = (today - j.publish_date).days
                if 0 <= delta < 14:
                    trend_counter[j.publish_date.isoformat()] += 1
            except Exception:
                pass

    cities = [{"name": n, "value": v} for n, v in city_counter.most_common(15)]
    categories = [{"name": n, "value": v} for n, v in cat_counter.most_common(10)]
    salary = sorted(
        [{"category": c, "avg": round(sum(v) / len(v), 1)} for c, v in salary_by_cat.items() if v],
        key=lambda x: x["avg"], reverse=True,
    )[:10]
    word_cloud = [{"name": n, "value": v} for n, v in skill_counter.most_common(60)]

    trend = []
    for i in range(13, -1, -1):
        d = (today - timedelta(days=i)).isoformat()
        trend.append({"date": d, "value": trend_counter.get(d, 0)})

    recent = (await db.execute(
        select(DwdJobPost).order_by(DwdJobPost.created_at.desc()).limit(20)
    )).scalars().all()
    ticker = [
        {
            "title": r.title, "company": r.company or "-", "city": r.city or "-",
            "salary": (f"{int(r.salary_min)}-{int(r.salary_max)}K" if r.salary_min and r.salary_max else "面议"),
        }
        for r in recent
    ]

    return {"code": 200, "data": {
        "overview": {
            "total_jobs": len(jobs),
            "total_users": total_users,
            "total_applications": total_apps,
            "total_rooms": total_rooms,
            "total_messages": total_msgs,
            "total_resumes": total_resumes,
            "total_interviews": total_interviews,
            "total_cities": len(city_counter),
        },
        "cities": cities,
        "categories": categories,
        "salary": salary,
        "word_cloud": word_cloud,
        "trend": trend,
        "ticker": ticker,
    }}


# ----- 智能舆情分析 -----

_OPINION_POS = {
    "感谢", "谢谢", "太好了", "棒", "优秀", "喜欢", "满意", "加油", "希望", "机会",
    "offer", "录用", "通过", "成功", "顺利", "开心", "厉害", "有用", "支持", "推荐",
    "不错", "给力", "赞", "帮助", "学到",
}
_OPINION_NEG = {
    "难", "焦虑", "压力", "拒", "失败", "凉", "没戏", "垃圾", "坑", "骗", "投诉",
    "差", "失望", "崩溃", "累", "卷", "内卷", "996", "画饼", "裁员", "被裁",
    "迷茫", "无助", "害怕", "担心", "郁闷", "烦", "气", "坑人", "虚假",
}


def _opinion_sentiment(text: str) -> str:
    t = text or ""
    pos = sum(1 for w in _OPINION_POS if w in t)
    neg = sum(1 for w in _OPINION_NEG if w in t)
    if neg > pos:
        return "negative"
    if pos > neg:
        return "positive"
    return "neutral"


@router.get("/opinion")
async def opinion_overview(
    days: int = Query(7, ge=1, le=30),
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """舆情看板：情感分布 / 热点关键词 / 风险分布 / 讨论趋势 / 高风险样本。"""
    from collections import Counter
    from datetime import datetime, timezone, timedelta
    from sqlalchemy import func
    from ...models.models import ChatMessage, ModerationRecord, User

    since = datetime.now(timezone.utc) - timedelta(days=days)
    msgs = (await db.execute(
        select(ChatMessage).where(
            ChatMessage.created_at >= since,
            ChatMessage.message_type == "text",
            ChatMessage.is_recalled == False,  # noqa: E712
        ).order_by(ChatMessage.created_at.desc()).limit(2000)
    )).scalars().all()
    # 排除 AI 系统账号发言
    ai_ids = set((await db.execute(select(User.id).where(User.username == "__ai__"))).scalars().all())
    msgs = [m for m in msgs if m.user_id not in ai_ids]

    sentiment = Counter()
    corpus_parts: list[str] = []
    for m in msgs:
        sentiment[_opinion_sentiment(m.content)] += 1
        corpus_parts.append(m.content or "")

    # 关键词（jieba，失败则降级为空）
    keywords: list[dict] = []
    try:
        import jieba.analyse  # type: ignore
        text = " ".join(corpus_parts)[:100000]
        for kw, weight in jieba.analyse.extract_tags(text, topK=50, withWeight=True):
            if len(kw) >= 2:
                keywords.append({"name": kw, "value": round(float(weight) * 1000, 1)})
    except Exception as exc:  # noqa: BLE001
        print(f"[opinion] jieba 关键词跳过: {exc}")

    # 风险分布
    risk_since = (await db.execute(
        select(ModerationRecord.risk_level, func.count(ModerationRecord.id))
        .where(ModerationRecord.created_at >= since)
        .group_by(ModerationRecord.risk_level)
    )).all()
    risk = {lvl: cnt for lvl, cnt in risk_since}

    # 讨论趋势（按天）
    day_counter: Counter = Counter()
    for m in msgs:
        if m.created_at:
            day_counter[m.created_at.date().isoformat()] += 1
    trend = []
    from datetime import date
    for i in range(days - 1, -1, -1):
        d = (date.today() - timedelta(days=i)).isoformat()
        trend.append({"date": d, "value": day_counter.get(d, 0)})

    # 高风险样本
    flagged_rows = (await db.execute(
        select(ModerationRecord, ChatMessage)
        .join(ChatMessage, ChatMessage.id == ModerationRecord.message_id)
        .where(ModerationRecord.risk_level != "normal")
        .order_by(ModerationRecord.created_at.desc())
        .limit(10)
    )).all()
    flagged = [
        {
            "risk_level": r.risk_level,
            "risk_category": r.risk_category or "",
            "content": (msg.content or "")[:120],
            "created_at": str(r.created_at) if r.created_at else None,
        }
        for r, msg in flagged_rows
    ]

    total = sum(sentiment.values()) or 1
    return {"code": 200, "data": {
        "total_messages": len(msgs),
        "days": days,
        "sentiment": {
            "positive": sentiment.get("positive", 0),
            "neutral": sentiment.get("neutral", 0),
            "negative": sentiment.get("negative", 0),
        },
        "positive_ratio": round(sentiment.get("positive", 0) / total * 100, 1),
        "negative_ratio": round(sentiment.get("negative", 0) / total * 100, 1),
        "keywords": keywords,
        "risk": risk,
        "trend": trend,
        "flagged": flagged,
    }}


@router.post("/opinion/analyze")
async def opinion_ai_analyze(
    days: int = Query(7, ge=1, le=30),
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """基于聚合舆情数据生成 AI 研判（就业心态/风险提示/运营建议）。"""
    stats = (await opinion_overview(days=days, admin=admin, db=db))["data"]
    top_kw = "、".join(k["name"] for k in (stats.get("keywords") or [])[:15]) or "（暂无）"
    s = stats.get("sentiment", {})
    prompt = (
        f"你是高校就业中心的舆情分析员。以下是最近 {days} 天学生就业讨论区的数据统计：\n"
        f"- 总讨论消息：{stats.get('total_messages', 0)} 条\n"
        f"- 情感分布：正向 {s.get('positive', 0)}、中性 {s.get('neutral', 0)}、负向 {s.get('negative', 0)}"
        f"（负向占比 {stats.get('negative_ratio', 0)}%）\n"
        f"- 高频关键词：{top_kw}\n"
        f"- 风险消息分布：{stats.get('risk', {})}\n\n"
        "请用中文输出一份简洁的舆情研判，包含三部分，用小标题分点：\n"
        "1) 学生就业心态总体判断；2) 需要关注的风险与苗头；3) 给就业中心的 2-3 条运营/帮扶建议。"
        "控制在 350 字以内，务实、不空话。"
    )
    try:
        summary = await llm_service.chat(
            [{"role": "user", "content": prompt}], temperature=0.5, source="opinion_analysis",
        )
    except Exception as exc:  # noqa: BLE001
        summary = f"AI 研判暂不可用：{exc}"
    return {"code": 200, "data": {"summary": summary, "stats": stats}}
