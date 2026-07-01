"""求职闭环 Copilot — /api/v1/career."""
from __future__ import annotations

from collections import Counter
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...ai.llm_service import llm_service
from ...core.security import get_current_user
from ...db.database import async_session_factory, get_db
from ...models.models import (
    CareerAssessment,
    DwdJobPost,
    Favorite,
    InterviewSession,
    JobApplication,
    Resume,
    User,
)
from ...schemas.schemas import ApiResponse
from ...services.knowledge_index_service import search_knowledge
from ...services.user_event_service import record_user_event
from ...services.workflow_service import record_business_workflow_run
from .applications import STATUS_LABELS
from .stream_utils import SSE_HEADERS, sse

router = APIRouter(prefix="/api/v1/career", tags=["求职闭环"])


class PlanBody(BaseModel):
    focus: str = Field("", max_length=120)


class LearningPathBody(BaseModel):
    focus: str = Field("", max_length=120)


def _iso(dt) -> str | None:
    return dt.isoformat() if dt else None


def _salary(job: DwdJobPost) -> str:
    if not job.salary_min and not job.salary_max:
        return ""
    a = str(round(job.salary_min)) if job.salary_min else ""
    b = str(round(job.salary_max)) if job.salary_max else ""
    return f"{a}{'-' if a and b else ''}{b}K"


def _profile_completion(user: User) -> tuple[int, list[dict[str, Any]]]:
    skills = user.skills if isinstance(user.skills, list) else []
    checks = [
        {"key": "target_position", "label": "目标岗位", "done": bool(user.target_position), "value": user.target_position or ""},
        {"key": "target_city", "label": "意向城市", "done": bool(user.target_city), "value": user.target_city or ""},
        {"key": "skills", "label": "技能标签", "done": bool(skills), "value": "、".join(map(str, skills[:5]))},
        {"key": "current_stage", "label": "求职阶段", "done": bool(user.current_stage), "value": user.current_stage or ""},
    ]
    score = round(sum(1 for item in checks if item["done"]) / len(checks) * 100)
    return score, checks


def _resume_health(resumes: list[Resume]) -> dict[str, Any]:
    if not resumes:
        return {"count": 0, "best_score": None, "best_resume": None, "optimized_count": 0}
    scored = [r for r in resumes if r.ai_score is not None]
    best = max(scored or resumes, key=lambda r: r.ai_score or 0)
    return {
        "count": len(resumes),
        "best_score": best.ai_score,
        "best_resume": {
            "id": best.id,
            "title": best.title,
            "intended_position": best.intended_position,
            "updated_at": _iso(best.updated_at),
        },
        "optimized_count": len(scored),
    }


def _application_summary(apps: list[JobApplication]) -> dict[str, Any]:
    counts = Counter(app.status for app in apps)
    active = [a for a in apps if a.status not in {"offer", "rejected"}]
    latest = apps[:5]
    return {
        "count": len(apps),
        "active_count": len(active),
        "counts": {k: counts.get(k, 0) for k in STATUS_LABELS},
        "latest": [
            {
                "id": a.id,
                "job_id": a.job_id,
                "status": a.status,
                "status_label": STATUS_LABELS.get(a.status, a.status),
                "updated_at": _iso(a.updated_at),
            }
            for a in latest
        ],
    }


def _interview_summary(sessions: list[InterviewSession]) -> dict[str, Any]:
    finished = [s for s in sessions if s.status == "finished"]
    ongoing = [s for s in sessions if s.status != "finished"]
    best = max(finished, key=lambda s: s.overall_score or 0) if finished else None
    return {
        "count": len(sessions),
        "finished_count": len(finished),
        "ongoing_count": len(ongoing),
        "best_score": best.overall_score if best else None,
        "latest": [
            {
                "id": s.id,
                "target_position": s.target_position,
                "status": s.status,
                "overall_score": s.overall_score,
                "created_at": _iso(s.created_at),
            }
            for s in sessions[:5]
        ],
    }


def _job_card(job: DwdJobPost) -> dict[str, Any]:
    return {
        "id": job.id,
        "title": job.title,
        "company": job.company,
        "city": job.city,
        "district": job.district,
        "category": job.category,
        "education": job.education,
        "experience": job.experience,
        "salary": _salary(job),
        "source": job.source,
        "url": f"/jobs/{job.id}",
    }


def _readiness_score(profile_score: int, resume: dict, apps: dict, interviews: dict, assessment_count: int) -> int:
    score = 0
    score += round(profile_score * 0.28)
    score += 20 if resume["count"] else 0
    if resume["best_score"] is not None:
        score += min(12, round((resume["best_score"] or 0) / 100 * 12))
    score += min(18, apps["active_count"] * 6)
    score += min(12, interviews["finished_count"] * 6)
    score += 10 if assessment_count else 0
    return max(0, min(100, score))


def _journey(profile_score: int, resume: dict, apps: dict, interviews: dict, assessment_count: int = 0) -> list[dict[str, Any]]:
    offer_count = apps["counts"].get("offer", 0)
    return [
        {"key": "assessment", "label": "测评", "done": assessment_count > 0, "status": f"{assessment_count} 次" if assessment_count else "待定位"},
        {"key": "profile", "label": "画像", "done": profile_score >= 100, "status": f"{profile_score}%"},
        {"key": "resume", "label": "简历", "done": resume["count"] > 0, "status": f"{resume['count']} 份"},
        {"key": "job", "label": "岗位", "done": apps["count"] > 0, "status": f"{apps['count']} 个追踪"},
        {"key": "apply", "label": "投递", "done": apps["active_count"] > 0 or offer_count > 0, "status": f"{apps['active_count']} 个推进中"},
        {"key": "interview", "label": "面试", "done": interviews["finished_count"] > 0, "status": f"{interviews['finished_count']} 场完成"},
        {"key": "offer", "label": "Offer", "done": offer_count > 0, "status": f"{offer_count} 个"},
    ]


def _next_actions(
    user: User,
    profile_score: int,
    resume: dict,
    apps: dict,
    interviews: dict,
    assessment_count: int,
) -> list[dict[str, Any]]:
    actions: list[dict[str, Any]] = []
    if profile_score < 100:
        actions.append({
            "type": "profile",
            "priority": "高",
            "title": "补齐个人画像",
            "reason": "画像会直接影响岗位推荐、搜索上下文和数字员工回答质量。",
            "to": "/profile",
            "cta": "去完善",
        })
    if resume["count"] == 0:
        actions.append({
            "type": "resume",
            "priority": "高",
            "title": "创建第一份可投递简历",
            "reason": "没有简历时，岗位适配评分、投递追踪和面试训练都缺少核心素材。",
            "to": "/resume",
            "cta": "创建简历",
        })
    elif resume["best_score"] is None or (resume["best_score"] or 0) < 75:
        actions.append({
            "type": "resume",
            "priority": "高",
            "title": "针对目标岗位优化简历",
            "reason": f"当前最佳简历评分 {resume['best_score'] or '未评分'}，建议先提升到 75 分以上再批量投递。",
            "to": "/resume",
            "cta": "优化简历",
        })
    if apps["count"] == 0:
        query = user.target_position or user.target_city or ""
        actions.append({
            "type": "job",
            "priority": "中",
            "title": "挑选 3 个岗位加入追踪",
            "reason": "先把岗位加入投递列表，再逐个做简历适配和面试准备。",
            "to": f"/home?keyword={query}" if query else "/home",
            "cta": "找岗位",
        })
    elif apps["counts"].get("saved", 0) > 0:
        actions.append({
            "type": "apply",
            "priority": "高",
            "title": "推进待投递岗位",
            "reason": f"你有 {apps['counts'].get('saved', 0)} 个岗位还停留在待投递，建议今天至少推进一个。",
            "to": "/applications",
            "cta": "推进投递",
        })
    if apps["counts"].get("interview", 0) or apps["counts"].get("written_test", 0):
        actions.append({
            "type": "interview",
            "priority": "高",
            "title": "为笔试或面试岗位做专项训练",
            "reason": "投递已经进入筛选阶段，下一步重点是把项目表达和追问答案练熟。",
            "to": f"/interview?position={user.target_position or ''}",
            "cta": "开始训练",
        })
    elif interviews["finished_count"] == 0:
        actions.append({
            "type": "interview",
            "priority": "中",
            "title": "完成第一场模拟面试",
            "reason": "面试报告会反向暴露简历和表达短板，适合在投递前先练一轮。",
            "to": f"/interview?position={user.target_position or ''}",
            "cta": "模拟面试",
        })
    if assessment_count == 0:
        actions.append({
            "type": "assessment",
            "priority": "中",
            "title": "做一次职业测评",
            "reason": "测评结果可以校准目标方向，避免岗位选择只靠感觉。",
            "to": "/assessment",
            "cta": "开始测评",
        })
    if not actions:
        actions.append({
            "type": "recommend",
            "priority": "中",
            "title": "拓展岗位和同伴网络",
            "reason": "基础闭环已经跑通，下一步适合扩大岗位池、进入讨论组获取信息差。",
            "to": "/recommend",
            "cta": "看推荐",
        })
    return actions[:5]


async def _recommended_jobs(db: AsyncSession, user: User, applied_ids: set[int], limit: int = 6) -> list[dict[str, Any]]:
    """按画像给岗位打「适配分 + 技能缺口」并排序（复用统一的人岗匹配服务）。

    在保留原有岗位卡片字段（title/company/city/salary/url 等）的基础上，
    额外附带 match_score、matched_skills、missing_skills、reason，
    让首页「岗位雷达」也能展示适配度与技能缺口。
    """
    from ...services.job_match_service import recommend_jobs as _match_jobs

    scored = await _match_jobs(db, user, limit=limit, exclude_ids=applied_ids)
    cards: list[dict[str, Any]] = []
    for item in scored:
        job = await db.get(DwdJobPost, item["id"])
        if not job:
            continue
        card = _job_card(job)
        card.update({
            "match_score": item["match_score"],
            "matched_skills": item["matched_skills"],
            "missing_skills": item["missing_skills"],
            "reason": item["reason"],
        })
        cards.append(card)
    return cards


async def build_copilot_payload(db: AsyncSession, user_id: int) -> dict[str, Any]:
    user = await db.get(User, user_id)
    if not user:
        return {}

    resumes = (await db.execute(
        select(Resume).where(Resume.user_id == user_id).order_by(Resume.updated_at.desc())
    )).scalars().all()
    apps = (await db.execute(
        select(JobApplication).where(JobApplication.user_id == user_id).order_by(JobApplication.updated_at.desc())
    )).scalars().all()
    sessions = (await db.execute(
        select(InterviewSession).where(InterviewSession.user_id == user_id).order_by(InterviewSession.created_at.desc())
    )).scalars().all()
    assessments = (await db.execute(
        select(CareerAssessment).where(CareerAssessment.user_id == user_id).order_by(CareerAssessment.created_at.desc()).limit(3)
    )).scalars().all()
    favorite_count = len((await db.execute(
        select(Favorite).where(Favorite.user_id == user_id, Favorite.target_type == "job")
    )).scalars().all())

    profile_score, profile_checks = _profile_completion(user)
    resume = _resume_health(resumes)
    app_summary = _application_summary(apps)
    interview = _interview_summary(sessions)
    readiness = _readiness_score(profile_score, resume, app_summary, interview, len(assessments))
    applied_ids = {a.job_id for a in apps}
    rag_query = " ".join([
        user.major or "",
        user.target_city or "",
        user.target_position or "",
        " ".join(map(str, (user.skills or [])[:5])) if isinstance(user.skills, list) else "",
        "求职规划 简历 投递 面试",
    ]).strip()
    rag_hits = await search_knowledge(db, rag_query, top_k=5, source_types=["job", "article", "ods", "user_event"])

    return {
        "readiness_score": readiness,
        "profile": {
            "completion": profile_score,
            "checks": profile_checks,
            "target_position": user.target_position or "",
            "target_city": user.target_city or "",
            "skills": user.skills if isinstance(user.skills, list) else [],
        },
        "resume": resume,
        "applications": app_summary,
        "interviews": interview,
        "assessment": {
            "count": len(assessments),
            "latest": {
                "id": assessments[0].id,
                "directions": assessments[0].directions or [],
                "created_at": _iso(assessments[0].created_at),
            } if assessments else None,
        },
        "favorite_jobs": favorite_count,
        "journey": _journey(profile_score, resume, app_summary, interview, len(assessments)),
        "next_actions": _next_actions(user, profile_score, resume, app_summary, interview, len(assessments)),
        "recommended_jobs": await _recommended_jobs(db, user, applied_ids),
        "rag_hits": rag_hits,
    }


def _plan_prompt(payload: dict[str, Any], focus: str = "") -> str:
    actions = "\n".join(f"- {a['title']}：{a['reason']}，入口 {a['to']}" for a in payload.get("next_actions", []))
    jobs = "\n".join(
        f"- {j['title']}｜{j['company']}｜{j['city']}｜{j.get('salary') or '薪资未标注'}"
        for j in payload.get("recommended_jobs", [])[:5]
    )
    rag = "\n".join(
        f"- {item.get('title')}: {(item.get('content') or '')[:240]}"
        for item in payload.get("rag_hits", [])[:5]
    )
    return (
        "你是大学生就业平台里的 Career Copilot。请基于用户当前求职闭环状态，生成今天可执行的行动计划。"
        "要求：中文，直接，按优先级给出 3 步以内；每步要说明目标、怎么做、做到什么算完成。"
        "不要使用 Markdown 粗体星号，不要使用夸张装饰符号，不要编造站内没有的数据。\n\n"
        f"用户关注点：{focus or '未指定'}\n"
        f"求职准备度：{payload.get('readiness_score')} 分\n"
        f"画像：{payload.get('profile')}\n"
        f"简历：{payload.get('resume')}\n"
        f"投递：{payload.get('applications')}\n"
        f"面试：{payload.get('interviews')}\n"
        f"测评：{payload.get('assessment')}\n\n"
        f"系统建议动作：\n{actions or '无'}\n\n"
        f"可选岗位：\n{jobs or '无'}\n\n"
        f"RAG 知识库命中：\n{rag or '无'}"
    )


@router.get("/copilot", response_model=ApiResponse)
async def career_copilot(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    payload = await build_copilot_payload(db, int(current_user["sub"]))
    if not payload:
        return ApiResponse(code=404, message="用户不存在")
    return ApiResponse(data=payload)


@router.post("/plan/stream")
async def career_plan_stream(
    body: PlanBody,
    current_user: dict = Depends(get_current_user),
):
    user_id = int(current_user["sub"])

    async def event_stream():
        async with async_session_factory() as db:
            payload = await build_copilot_payload(db, user_id)
            yield sse("snapshot", payload)
            if not payload:
                msg = "没有找到用户状态，暂时无法生成求职计划。"
                yield sse("delta", {"text": msg})
                yield sse("done", {"answer": msg})
                return
            answer_parts: list[str] = []
            async for chunk in llm_service.stream_chat(
                messages=[{"role": "user", "content": _plan_prompt(payload, body.focus.strip())}],
                temperature=0.35,
                source="career",
            ):
                answer_parts.append(chunk)
                yield sse("delta", {"text": chunk})
            answer = "".join(answer_parts)
            await record_user_event(
                db,
                user_id=user_id,
                event_type="career_plan",
                source="career",
                content=(body.focus or answer[:220] or "求职计划生成"),
                metadata={
                    "title": "Career Copilot 生成求职计划",
                    "rag_candidate": True,
                    "rag_hit_count": len(payload.get("rag_hits") or []),
                },
            )
            await record_business_workflow_run(
                db,
                code="career_copilot_workflow_v1",
                user_id=user_id,
                trigger_mode="user_action",
                input_payload={
                    "focus": body.focus,
                    "readiness_score": payload.get("readiness_score"),
                    "profile": payload.get("profile"),
                    "next_actions": payload.get("next_actions"),
                },
                output_payload={"answer": answer, "rag_hits": (payload.get("rag_hits") or [])[:5]},
                admin_summary={"business_module": "career", "rag_hit_count": len(payload.get("rag_hits") or [])},
            )
            await db.commit()
            yield sse("done", {"answer": answer})

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers=SSE_HEADERS)


def _learning_path_prompt(gap: dict[str, Any], user: User, focus: str = "") -> str:
    direction = gap.get("direction") or (user.target_position or user.major or "目标方向")
    top_gap = [g["skill"] for g in (gap.get("gap") or [])[:6]]
    have = [g["skill"] for g in (gap.get("have") or [])[:6]]
    demand = "、".join(
        f"{g['skill']}({g['count']})" for g in (gap.get("top_demanded") or [])[:8]
    )
    return (
        "你是大学生就业平台里的职业规划师。请基于该学生的技能缺口，给出一份务实、可执行的技能提升路径。"
        "要求：中文；不要使用 Markdown 粗体星号或夸张符号；聚焦最该补齐的技能，按优先级排序；"
        "给出分阶段计划（例如第 1-2 周 / 第 3-4 周），每个技能说明：为什么要学（结合岗位需求）、学到什么程度、"
        "推荐的学习动作（免费/公开资源方向即可，不要编造具体链接）、如何在简历/项目中体现。"
        "最后给一句如何验证已掌握（例如做一个小项目或通过一次模拟面试）。\n\n"
        f"目标方向：{direction}\n"
        f"当前技能覆盖率：{gap.get('coverage')}%（分析了 {gap.get('analyzed_jobs')} 个岗位）\n"
        f"岗位最需要的技能（括号为需求热度）：{demand or '暂无'}\n"
        f"学生已具备：{'、'.join(have) or '暂无'}\n"
        f"最该补齐（按需求热度）：{'、'.join(top_gap) or '暂无'}\n"
        f"学生额外关注点：{focus or '未指定'}\n"
    )


@router.post("/learning-path/stream")
async def learning_path_stream(
    body: LearningPathBody,
    current_user: dict = Depends(get_current_user),
):
    """技能缺口 → 学习路径：基于技能缺口雷达生成分阶段技能提升方案（流式）。"""
    from ...services.job_match_service import analyze_skill_gap

    user_id = int(current_user["sub"])

    async def event_stream():
        async with async_session_factory() as db:
            user = await db.get(User, user_id)
            if not user:
                msg = "没有找到用户信息，无法生成学习路径。"
                yield sse("delta", {"text": msg})
                yield sse("done", {"answer": msg})
                return
            gap = await analyze_skill_gap(db, user)
            yield sse("snapshot", gap)
            if not (gap.get("gap") or gap.get("top_demanded")):
                msg = "暂时没有分析到明确的技能缺口，建议先完善目标岗位与技能标签。"
                yield sse("delta", {"text": msg})
                yield sse("done", {"answer": msg})
                return
            answer_parts: list[str] = []
            async for chunk in llm_service.stream_chat(
                messages=[{"role": "user", "content": _learning_path_prompt(gap, user, body.focus.strip())}],
                temperature=0.4,
                source="career",
            ):
                answer_parts.append(chunk)
                yield sse("delta", {"text": chunk})
            answer = "".join(answer_parts)
            await record_user_event(
                db,
                user_id=user_id,
                event_type="career_plan",
                source="career",
                content=(body.focus or f"技能缺口学习路径：{gap.get('direction') or ''}"),
                metadata={"title": "生成技能提升路径", "rag_candidate": False, "coverage": gap.get("coverage"),
                          "gap": [g["skill"] for g in (gap.get("gap") or [])[:6]]},
            )
            await record_business_workflow_run(
                db,
                code="career_copilot_workflow_v1",
                user_id=user_id,
                trigger_mode="user_action",
                input_payload={"focus": body.focus, "stage": "learning_path", "coverage": gap.get("coverage"),
                               "direction": gap.get("direction"),
                               "gap": [g["skill"] for g in (gap.get("gap") or [])[:8]]},
                output_payload={"answer": answer},
                admin_summary={"business_module": "career", "stage": "learning_path", "coverage": gap.get("coverage")},
            )
            await db.commit()
            yield sse("done", {"answer": answer})

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers=SSE_HEADERS)
