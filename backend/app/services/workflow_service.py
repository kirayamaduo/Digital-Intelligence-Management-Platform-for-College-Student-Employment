"""Workflow registry and execution services."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..ai.llm_service import llm_service
from ..models.models import (
    ChatMessage,
    DwdJobPost,
    SystemSetting,
    User,
    WorkflowDefinition,
    WorkflowRun,
)
from .knowledge_index_service import search_knowledge
from .user_event_service import process_user_events, record_user_event


POLICY_JOB_WORKFLOW_CODE = "policy_job_recommend_coze_v1"
PERSONA_WORKFLOW_CODE = "career_persona_matrix_v1"

POLICY_JOB_MERMAID = """flowchart LR
  A["触发入口<br/>群聊 mention / 数字员工 / 管理端"] --> B["意图识别"]
  B --> C["读取当前用户画像"]
  C --> D["RAG 检索政策与岗位知识"]
  D --> E["匹配评分"]
  E --> F["生成建议"]
  F --> G["风险控制"]
  G --> H["事件沉淀"]
  H --> I["画像更新"]
  I --> J["管理端观测"]
"""

POLICY_JOB_DEFINITION = {
    "imported_from": "coze_project_20260629_174351",
    "nodes": [
        {"id": "intent_classifier", "name": "意图识别", "type": "llm"},
        {"id": "persona_loader", "name": "读取当前用户画像", "type": "service"},
        {"id": "rag_retriever", "name": "RAG 检索", "type": "service"},
        {"id": "match_scorer", "name": "匹配评分", "type": "service"},
        {"id": "recommendation_generator", "name": "生成建议", "type": "llm"},
        {"id": "risk_controller", "name": "风险控制", "type": "rule"},
        {"id": "event_sinker", "name": "事件沉淀", "type": "service"},
        {"id": "persona_updater", "name": "画像更新", "type": "workflow"},
        {"id": "admin_observer", "name": "管理端观测", "type": "service"},
    ],
    "edges": [
        ["intent_classifier", "persona_loader"],
        ["persona_loader", "rag_retriever"],
        ["rag_retriever", "match_scorer"],
        ["match_scorer", "recommendation_generator"],
        ["recommendation_generator", "risk_controller"],
        ["risk_controller", "event_sinker"],
        ["event_sinker", "persona_updater"],
        ["persona_updater", "admin_observer"],
    ],
    "input_schema": {
        "user_id": "int",
        "query": "string",
        "trigger_mode": "chat_mention | agent_panel | admin_manual | batch",
        "room_id": "int?",
    },
    "output_schema": {
        "natural_language_advice": "string",
        "structured_recommendations": "object",
        "matched_policies": "array",
        "recommended_jobs": "array",
        "skill_gaps": "array",
        "evidence_sources": "array",
        "confidence": "high | medium | low",
        "admin_summary": "object",
    },
}

PERSONA_MATRIX_MERMAID = """flowchart LR
  A["业务事件<br/>聊天 / 搜索 / 简历 / 行为"] --> B["事件清洗与去噪"]
  B --> C["多源画像抽取"]
  C --> D["标签矩阵归一"]
  D --> E["画像置信合并"]
  E --> F["写回用户画像"]
  F --> G["业务侧可见"]
  G --> H["推荐与工作流可调用"]
"""

PERSONA_MATRIX_DEFINITION = {
    "nodes": [
        {"id": "event_ingestion", "name": "业务事件采集", "type": "service"},
        {"id": "noise_filter", "name": "事件清洗与去噪", "type": "rule"},
        {"id": "chat_parser", "name": "聊天意图抽取", "type": "llm"},
        {"id": "search_parser", "name": "搜索偏好抽取", "type": "llm"},
        {"id": "resume_parser", "name": "简历能力抽取", "type": "llm"},
        {"id": "matrix_normalizer", "name": "标签矩阵归一", "type": "service"},
        {"id": "persona_merger", "name": "画像置信合并", "type": "workflow"},
        {"id": "business_sync", "name": "业务侧可见", "type": "service"},
    ],
    "edges": [
        ["event_ingestion", "noise_filter"],
        ["noise_filter", "chat_parser"],
        ["noise_filter", "search_parser"],
        ["noise_filter", "resume_parser"],
        ["chat_parser", "matrix_normalizer"],
        ["search_parser", "matrix_normalizer"],
        ["resume_parser", "matrix_normalizer"],
        ["matrix_normalizer", "persona_merger"],
        ["persona_merger", "business_sync"],
    ],
    "input_schema": {
        "user_id": "int",
        "event_type": "chat | query | resume | behavior | workflow",
        "content": "string",
        "metadata": "object",
    },
    "output_schema": {
        "profile": "object",
        "tag_matrix": "array",
        "evidence": "array",
        "confidence": "float",
        "updated_fields": "array",
    },
}

DEFAULT_WORKFLOW_SPECS = [
    {
        "code": POLICY_JOB_WORKFLOW_CODE,
        "name": "政策匹配与岗位推荐闭环",
        "workflow_type": "integration",
        "source": "coze",
        "version": "1.0.0",
        "description": "从当前用户画像和问题出发，检索政策、岗位知识库，生成岗位与政策建议，并把交互沉淀回画像事件。",
        "trigger_modes": ["chat_mention", "agent_panel", "admin_manual", "batch"],
        "definition": POLICY_JOB_DEFINITION,
        "mermaid": POLICY_JOB_MERMAID,
        "status": "active",
    },
    {
        "code": PERSONA_WORKFLOW_CODE,
        "name": "用户画像标签矩阵闭环",
        "workflow_type": "persona",
        "source": "builtin",
        "version": "1.0.0",
        "description": "消费用户聊天、搜索、简历和行为事件，抽取标签矩阵，合并置信度后写回用户画像，并供推荐和工作流调用。",
        "trigger_modes": ["event_sink", "batch", "admin_manual"],
        "definition": PERSONA_MATRIX_DEFINITION,
        "mermaid": PERSONA_MATRIX_MERMAID,
        "status": "active",
    },
]


def _workflow_to_dict(workflow: WorkflowDefinition) -> dict[str, Any]:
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


def _run_to_dict(run: WorkflowRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "workflow_id": run.workflow_id,
        "user_id": run.user_id,
        "trigger_mode": run.trigger_mode,
        "room_id": run.room_id,
        "status": run.status,
        "input_payload": run.input_payload or {},
        "output_payload": run.output_payload or {},
        "admin_summary": run.admin_summary or {},
        "error_message": run.error_message,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "created_at": run.created_at,
    }


async def ensure_default_workflows(session_factory: async_sessionmaker[AsyncSession]) -> int:
    async with session_factory() as db:
        codes = [item["code"] for item in DEFAULT_WORKFLOW_SPECS]
        rows = (
            await db.execute(select(WorkflowDefinition.code).where(WorkflowDefinition.code.in_(codes)))
        ).scalars().all()
        existing_codes = set(rows)
        created = 0
        for spec in DEFAULT_WORKFLOW_SPECS:
            if spec["code"] in existing_codes:
                continue
            db.add(WorkflowDefinition(**spec))
            created += 1
        if created:
            await db.commit()
        return created


async def list_workflows(db: AsyncSession) -> list[dict[str, Any]]:
    rows = (
        await db.execute(select(WorkflowDefinition).order_by(WorkflowDefinition.created_at.desc()))
    ).scalars().all()
    return [_workflow_to_dict(row) for row in rows]


async def get_workflow_by_code(db: AsyncSession, code: str) -> WorkflowDefinition | None:
    return await db.scalar(select(WorkflowDefinition).where(WorkflowDefinition.code == code))


async def recent_workflow_runs(db: AsyncSession, limit: int = 20) -> list[dict[str, Any]]:
    rows = (
        await db.execute(select(WorkflowRun).order_by(desc(WorkflowRun.created_at)).limit(limit))
    ).scalars().all()
    return [_run_to_dict(row) for row in rows]


async def _load_persona(db: AsyncSession, user: User) -> dict[str, Any]:
    setting = await db.get(SystemSetting, f"persona_matrix:user:{user.id}")
    value = setting.value if setting and isinstance(setting.value, dict) else {}
    final_persona = value.get("final_persona") if isinstance(value.get("final_persona"), dict) else {}
    profile = final_persona.get("profile") if isinstance(final_persona.get("profile"), dict) else {}
    intent = profile.get("career_intent") if isinstance(profile.get("career_intent"), dict) else {}
    return {
        "exists": bool(final_persona),
        "profile": {
            "major": intent.get("major") or user.major,
            "target_position": intent.get("target_position") or user.target_position,
            "target_city": intent.get("target_city") or user.target_city,
            "current_stage": intent.get("current_stage") or user.current_stage,
            "skills": [item.get("name") for item in profile.get("hard_skills", []) if isinstance(item, dict)]
            or (user.skills or []),
        },
        "raw": final_persona,
    }


async def _recent_chat_history(db: AsyncSession, user_id: int, room_id: int | None) -> list[dict[str, Any]]:
    if not room_id:
        return []
    rows = (
        await db.execute(
            select(ChatMessage)
            .where(ChatMessage.room_id == room_id)
            .order_by(desc(ChatMessage.id))
            .limit(8)
        )
    ).scalars().all()
    rows.reverse()
    return [
        {"user_id": row.user_id, "content": row.content[:240], "created_at": row.created_at.isoformat()}
        for row in rows
    ]


def _intent_from_query(query: str) -> dict[str, Any]:
    text = query.lower()
    if any(word in query for word in ("政策", "补贴", "见习", "申领", "资格")):
        intent = "policy"
    elif any(word in query for word in ("岗位", "工作", "招聘", "公司", "实习")):
        intent = "job"
    elif any(word in query for word in ("学习", "课程", "技能", "路线")):
        intent = "learning_path"
    elif any(word in text for word in ("resume", "cv")) or "简历" in query:
        intent = "resume"
    elif "面试" in query:
        intent = "interview"
    else:
        intent = "policy_job"
    return {"intent_type": intent, "intent_confidence": 0.78}


async def _match_jobs(db: AsyncSession, query: str, profile: dict[str, Any], limit: int = 5) -> list[dict[str, Any]]:
    stmt = select(DwdJobPost)
    city = profile.get("target_city")
    target = profile.get("target_position")
    if city:
        stmt = stmt.where(DwdJobPost.city.like(f"%{city}%"))
    if target:
        stmt = stmt.where(
            (DwdJobPost.title.like(f"%{target}%")) | (DwdJobPost.category.like(f"%{target}%"))
        )
    rows = (await db.execute(stmt.order_by(desc(DwdJobPost.created_at)).limit(limit * 3))).scalars().all()
    if not rows:
        rows = (
            await db.execute(select(DwdJobPost).order_by(desc(DwdJobPost.created_at)).limit(limit))
        ).scalars().all()
    skills = [str(item) for item in profile.get("skills") or []]
    result = []
    for job in rows[:limit]:
        text = f"{job.title} {job.category} {job.description}"
        skill_hits = [skill for skill in skills if skill and skill.lower() in text.lower()]
        score = 60 + (15 if city and city in (job.city or "") else 0) + (15 if target and target in job.title else 0) + min(len(skill_hits) * 3, 10)
        result.append({
            "id": job.id,
            "title": job.title,
            "company": job.company,
            "city": job.city,
            "salary": f"{job.salary_min or '-'}-{job.salary_max or '-'}",
            "score": min(score, 98),
            "matched_skills": skill_hits,
            "source_url": job.source_url,
        })
    return result


def _skill_gaps(profile: dict[str, Any], jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    skills = {str(item).lower() for item in profile.get("skills") or []}
    common = ["Python", "SQL", "Java", "Spring Boot", "Vue", "TypeScript", "React", "Docker", "Linux", "数据分析"]
    gaps = []
    target_text = " ".join(job.get("title", "") for job in jobs)
    for skill in common:
        if skill.lower() not in skills and (skill.lower() in target_text.lower() or len(gaps) < 3):
            gaps.append({"skill": skill, "reason": "与目标岗位常见要求相关", "priority": len(gaps) + 1})
        if len(gaps) >= 4:
            break
    return gaps


def _build_advice(query: str, profile: dict[str, Any], policies: list[dict[str, Any]], jobs: list[dict[str, Any]], gaps: list[dict[str, Any]]) -> str:
    policy_line = "、".join(item["title"] for item in policies[:2]) or "暂未命中明确政策"
    job_line = "、".join(f"{item['title']}@{item['company']}" for item in jobs[:3]) or "暂未匹配到强相关岗位"
    gap_line = "、".join(item["skill"] for item in gaps[:3]) or "暂无明显技能差距"
    return (
        f"基于你的画像（{profile.get('major') or '未知专业'}，目标 {profile.get('target_position') or '待明确'}，"
        f"城市 {profile.get('target_city') or '待明确'}）和本次问题“{query}”，建议优先关注：\n"
        f"1. 政策：{policy_line}。\n"
        f"2. 岗位：{job_line}。\n"
        f"3. 技能补齐：{gap_line}。\n"
        "可以先确认目标城市和岗位方向，再根据命中政策准备材料并投递匹配度最高的岗位。"
    )


async def run_policy_job_workflow(
    db: AsyncSession,
    *,
    user_id: int,
    query: str,
    trigger_mode: str = "agent_panel",
    room_id: int | None = None,
) -> dict[str, Any]:
    started_at = datetime.now(timezone.utc)
    workflow = await get_workflow_by_code(db, POLICY_JOB_WORKFLOW_CODE)
    if not workflow:
        db.add(WorkflowDefinition(
            code=POLICY_JOB_WORKFLOW_CODE,
            name="政策匹配与岗位推荐闭环",
            workflow_type="integration",
            source="coze",
            version="1.0.0",
            description="从当前用户画像和问题出发，检索政策/岗位知识库，生成岗位与政策建议，并把交互沉淀回画像事件。",
            trigger_modes=["chat_mention", "agent_panel", "admin_manual", "batch"],
            definition=POLICY_JOB_DEFINITION,
            mermaid=POLICY_JOB_MERMAID,
            status="active",
        ))
        await db.flush()
        workflow = await get_workflow_by_code(db, POLICY_JOB_WORKFLOW_CODE)
    if not workflow:
        raise RuntimeError("workflow definition missing")

    run = WorkflowRun(
        workflow_id=workflow.id,
        user_id=user_id,
        trigger_mode=trigger_mode,
        room_id=room_id,
        input_payload={"query": query},
        status="running",
        started_at=started_at,
    )
    db.add(run)
    await db.flush()

    try:
        user = await db.get(User, user_id)
        if not user:
            raise ValueError("user not found")
        intent = _intent_from_query(query)
        persona = await _load_persona(db, user)
        chat_history = await _recent_chat_history(db, user_id, room_id)
        profile = persona["profile"]
        enriched_query = " ".join([
            query,
            str(profile.get("target_city") or ""),
            str(profile.get("target_position") or ""),
            str(profile.get("major") or ""),
            " ".join(str(item) for item in profile.get("skills") or []),
        ])
        policies = await search_knowledge(db, enriched_query, top_k=5, source_types=["article", "ods", "user_event"])
        jobs = await _match_jobs(db, query, profile)
        gaps = _skill_gaps(profile, jobs)

        advice = _build_advice(query, profile, policies, jobs, gaps)
        if policies or jobs:
            try:
                context = "\n".join(f"- {p['title']}: {p['content'][:180]}" for p in policies[:4])
                job_context = "\n".join(f"- {j['title']}@{j['company']}，匹配分 {j['score']}" for j in jobs[:4])
                llm_text = await llm_service.chat(
                    messages=[{
                        "role": "user",
                        "content": (
                            "请基于用户画像、政策证据和岗位候选，生成一段简洁中文建议。"
                            "不要编造未给出的政策。\n"
                            f"用户问题：{query}\n画像：{profile}\n政策证据：\n{context}\n岗位候选：\n{job_context}"
                        ),
                    }],
                    temperature=0.3,
                    source="workflow",
                )
                if llm_text:
                    advice = llm_text
            except Exception as exc:  # noqa: BLE001
                print(f"[workflow] recommendation llm fallback: {exc}")

        confidence = "high" if policies and jobs else "medium" if policies or jobs else "low"
        warnings = []
        if not policies:
            warnings.append("政策知识库未命中强相关资料，政策建议置信度较低。")
        if not jobs:
            warnings.append("岗位库未匹配到强相关岗位，请补充目标城市或岗位方向。")

        structured = {
            "recommended_jobs": jobs,
            "matched_policies": policies,
            "skill_gaps": gaps,
            "next_actions": [
                "确认目标城市和岗位方向",
                "查看命中政策的申领条件和材料",
                "优先补齐高优先级技能差距",
                "投递匹配分最高的岗位并记录反馈",
            ],
            "evidence_sources": [
                {"source_type": p["source_type"], "source_id": p["source_id"], "title": p["title"], "score": p["score"]}
                for p in policies
            ],
            "confidence": confidence,
            "warnings": warnings,
        }
        admin_summary = {
            "workflow_code": workflow.code,
            "trigger_mode": trigger_mode,
            "intent": intent,
            "persona_exists": persona["exists"],
            "rag_hit_count": len(policies),
            "job_hit_count": len(jobs),
            "chat_context_count": len(chat_history),
            "confidence": confidence,
        }
        output = {
            "natural_language_advice": advice,
            "structured_recommendations": structured,
            "matched_policies": policies,
            "recommended_jobs": jobs,
            "skill_gaps": gaps,
            "evidence_sources": structured["evidence_sources"],
            "confidence": confidence,
            "warnings": warnings,
            "admin_summary": admin_summary,
            "run_id": run.id,
        }

        event = await record_user_event(
            db,
            user_id=user_id,
            event_type="workflow_policy_job_recommend",
            content=query,
            source="workflow",
            source_id=str(run.id),
            metadata={
                "workflow_code": workflow.code,
                "trigger_mode": trigger_mode,
                "room_id": room_id,
                "visible_in": "workflow_runs",
                "rag_hit_count": len(policies),
                "job_hit_count": len(jobs),
            },
            immediate=False,
            auto_process=False,
            commit=False,
        )
        try:
            await process_user_events(db, user_id=user_id, limit=8)
        except Exception as exc:  # noqa: BLE001
            event.process_error = str(exc)[:500]

        run.status = "success"
        run.output_payload = output
        run.admin_summary = admin_summary
        run.finished_at = datetime.now(timezone.utc)
        await db.commit()
        return output
    except Exception as exc:
        run.status = "failed"
        run.error_message = str(exc)[:1000]
        run.finished_at = datetime.now(timezone.utc)
        await db.commit()
        raise
