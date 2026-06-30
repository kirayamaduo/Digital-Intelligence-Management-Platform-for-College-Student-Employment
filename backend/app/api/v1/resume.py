"""简历模块路由 — /api/v1/resume

面向登录用户的简历管理（多份）与「简历顾问」AI 优化。
简历顾问会结合简历内容 + 可选目标岗位（平台真实岗位数据），
给出 0-100 匹配评分与可执行的优化建议。
"""

import json
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import get_current_user
from ...db.database import get_db
from ...models.models import Resume, DwdJobPost
from ...schemas.schemas import ApiResponse
from ...ai.llm_service import llm_service
from ...services.knowledge_index_service import search_knowledge
from ...services.user_event_service import record_user_event
from ...services.workflow_service import RESUME_OPTIMIZATION_WORKFLOW_CODE, run_workflow_by_code

router = APIRouter(prefix="/api/v1/resume", tags=["简历"])


class ResumeBody(BaseModel):
    title: str = Field("我的简历", max_length=100)
    real_name: str = Field("", max_length=50)
    phone: str = Field("", max_length=30)
    email: str = Field("", max_length=100)
    intended_position: str = Field("", max_length=100)
    intended_city: str = Field("", max_length=50)
    education: str = ""
    experience: str = ""
    projects: str = ""
    skill_text: str = ""
    self_evaluation: str = ""


class OptimizeBody(BaseModel):
    target_job_id: int | None = None
    target_position: str = Field("", max_length=100)


def _resume_summary(r: Resume) -> dict:
    return {
        "id": r.id,
        "title": r.title,
        "intended_position": r.intended_position,
        "ai_score": r.ai_score,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


def _resume_detail(r: Resume) -> dict:
    return {
        "id": r.id,
        "title": r.title,
        "real_name": r.real_name,
        "phone": r.phone,
        "email": r.email,
        "intended_position": r.intended_position,
        "intended_city": r.intended_city,
        "education": r.education,
        "experience": r.experience,
        "projects": r.projects,
        "skill_text": r.skill_text,
        "self_evaluation": r.self_evaluation,
        "ai_score": r.ai_score,
        "ai_feedback": r.ai_feedback,
        "ai_target_job": r.ai_target_job,
        "last_optimized_at": r.last_optimized_at.isoformat() if r.last_optimized_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


async def _get_owned(db: AsyncSession, resume_id: int, user_id: int) -> Resume | None:
    r = await db.get(Resume, resume_id)
    if not r or r.user_id != user_id:
        return None
    return r


@router.get("", response_model=ApiResponse)
async def list_resumes(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """我的简历列表。"""
    uid = int(current_user["sub"])
    rows = (
        await db.execute(
            select(Resume).where(Resume.user_id == uid).order_by(Resume.updated_at.desc())
        )
    ).scalars().all()
    return ApiResponse(data=[_resume_summary(r) for r in rows])


@router.post("", response_model=ApiResponse)
async def create_resume(
    body: ResumeBody,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """新建简历。"""
    uid = int(current_user["sub"])
    r = Resume(user_id=uid, **body.model_dump())
    db.add(r)
    await db.commit()
    await db.refresh(r)
    return ApiResponse(message="已创建", data=_resume_detail(r))


@router.get("/{resume_id}", response_model=ApiResponse)
async def get_resume(
    resume_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """简历详情（仅本人）。"""
    r = await _get_owned(db, resume_id, int(current_user["sub"]))
    if not r:
        return ApiResponse(code=404, message="简历不存在")
    return ApiResponse(data=_resume_detail(r))


@router.put("/{resume_id}", response_model=ApiResponse)
async def update_resume(
    resume_id: int,
    body: ResumeBody,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """保存简历。"""
    r = await _get_owned(db, resume_id, int(current_user["sub"]))
    if not r:
        return ApiResponse(code=404, message="简历不存在")
    for k, v in body.model_dump().items():
        setattr(r, k, v)
    await db.commit()
    await db.refresh(r)
    return ApiResponse(message="已保存", data=_resume_detail(r))


@router.delete("/{resume_id}", response_model=ApiResponse)
async def delete_resume(
    resume_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """删除简历。"""
    r = await _get_owned(db, resume_id, int(current_user["sub"]))
    if not r:
        return ApiResponse(code=404, message="简历不存在")
    await db.delete(r)
    await db.commit()
    return ApiResponse(message="已删除")


def _resume_text(r: Resume) -> str:
    parts = [
        f"简历标题：{r.title}",
        f"求职意向：{r.intended_position}（{r.intended_city}）",
        f"教育经历：\n{r.education}",
        f"实习/工作经历：\n{r.experience}",
        f"项目经历：\n{r.projects}",
        f"技能：\n{r.skill_text}",
        f"自我评价：\n{r.self_evaluation}",
    ]
    return "\n\n".join(p for p in parts if p.strip())


@router.post("/{resume_id}/optimize", response_model=ApiResponse)
async def optimize_resume(
    resume_id: int,
    body: OptimizeBody,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """简历顾问：结合目标岗位，给出匹配评分与可执行优化建议。"""
    r = await _get_owned(db, resume_id, int(current_user["sub"]))
    if not r:
        return ApiResponse(code=404, message="简历不存在")

    # 目标岗位上下文：优先用岗位 id 取真实岗位，其次用文本
    workflow_output = await run_workflow_by_code(
        db,
        code=RESUME_OPTIMIZATION_WORKFLOW_CODE,
        user_id=int(current_user["sub"]),
        query=body.target_position or r.intended_position or "resume optimization",
        trigger_mode="user_action",
        input_payload={
            "resume_id": resume_id,
            "target_job_id": body.target_job_id,
            "target_position": body.target_position,
        },
    )
    return ApiResponse(data=workflow_output.get("result") or {})

    job_ctx = ""
    target_label = body.target_position or r.intended_position or "目标岗位"
    if body.target_job_id:
        job = await db.get(DwdJobPost, body.target_job_id)
        if job:
            target_label = f"{job.title} @ {job.company}"
            salary = ""
            if job.salary_min or job.salary_max:
                salary = f"{job.salary_min or ''}-{job.salary_max or ''}K"
            job_ctx = (
                f"目标岗位：{job.title}\n公司：{job.company}\n城市：{job.city}\n"
                f"学历要求：{job.education}\n经验要求：{job.experience}\n"
                f"薪资：{salary}\n岗位描述/要求：{job.description or '（无）'}"
            )
    if not job_ctx and body.target_position:
        job_ctx = f"目标岗位方向：{body.target_position}"

    rag_query = " ".join([target_label, r.intended_city or "", r.skill_text or "", r.projects or ""]).strip()
    rag_hits = await search_knowledge(db, rag_query or target_label, top_k=4, source_types=["job", "article", "ods", "user_event"])
    rag_context = "\n".join(
        f"- {item.get('title') or '知识片段'}：{(item.get('content') or item.get('text') or '')[:260]}"
        for item in rag_hits
    )

    prompt = (
        "你是资深简历优化顾问。请根据以下【简历】与【目标岗位】，输出 JSON：\n"
        '{"score": 0-100 的整数(简历与目标岗位的匹配度), '
        '"summary": "一句话总体评价", '
        '"strengths": ["亮点1","亮点2"], '
        '"gaps": ["与岗位的差距1","差距2"], '
        '"suggestions": ["可执行的改写/补充建议1","建议2","建议3"]}\n'
        "建议要具体、可操作（例如如何用 STAR 量化项目、补哪些关键词、突出哪些技能）。"
        "只输出 JSON，不要多余文字。\n\n"
        f"【简历】\n{_resume_text(r)}\n\n"
        f"【目标岗位】\n{job_ctx or '未指定具体岗位，请按通用求职标准评估。'}\n\n"
        f"【RAG 知识库命中】\n{rag_context or '暂无命中，请基于简历与岗位上下文谨慎分析。'}"
    )

    raw = await llm_service.chat(
        messages=[{"role": "user", "content": prompt}],
        temperature=0.4,
        source="resume",
    )

    parsed = _safe_parse_json(raw)
    if parsed is None:
        # 兜底：无法解析为 JSON（如演示模式），直接返回文本建议
        result = {
            "score": None,
            "summary": "简历顾问已给出建议",
            "strengths": [],
            "gaps": [],
            "suggestions": [s.strip("·-• ") for s in raw.split("\n") if s.strip()][:8],
        }
    else:
        result = {
            "score": _coerce_int(parsed.get("score")),
            "summary": str(parsed.get("summary", ""))[:300],
            "strengths": _str_list(parsed.get("strengths")),
            "gaps": _str_list(parsed.get("gaps")),
            "suggestions": _str_list(parsed.get("suggestions")),
        }

    r.ai_score = result["score"]
    r.ai_feedback = json.dumps(result, ensure_ascii=False)
    r.ai_target_job = target_label[:200]
    r.last_optimized_at = datetime.now(timezone.utc)
    await record_user_event(
        db,
        user_id=int(current_user["sub"]),
        event_type="resume_upload",
        content=f"简历优化：{target_label}\n{_resume_text(r)}",
        source="resume",
        source_id=r.id,
        metadata={
            "target": target_label,
            "score": result["score"],
            "rag_candidate": True,
            "rag_hit_count": len(rag_hits),
        },
        auto_process=True,
        commit=False,
    )
    await record_business_workflow_run(
        db,
        code="resume_optimization_workflow_v1",
        user_id=int(current_user["sub"]),
        trigger_mode="user_action",
        input_payload={"resume_id": r.id, "target": target_label, "target_job_id": body.target_job_id},
        output_payload={"result": result, "rag_hits": rag_hits[:4]},
        admin_summary={"business_module": "resume", "rag_hit_count": len(rag_hits), "score": result["score"]},
        commit=False,
    )
    await db.commit()

    return ApiResponse(data={"target": target_label, **result})


class MatchBody(BaseModel):
    resume_id: int
    job_id: int


_MATCH_STOPWORDS = {
    "岗位", "职位", "工作", "公司", "负责", "相关", "经验", "能力", "要求", "优先",
    "熟悉", "熟练", "掌握", "了解", "具备", "良好", "以上", "以及", "能够", "我们",
    "团队", "项目", "进行", "完成", "以及", "或者", "并且", "具有", "等等",
}


def _kw_set(text: str, topn: int = 30) -> set[str]:
    """从文本提取关键词集合（jieba 名词性词 + 长度过滤）。"""
    try:
        import jieba
        toks = jieba.lcut(text or "")
    except Exception:
        toks = (text or "").split()
    out = []
    for t in toks:
        t = t.strip().lower()
        if len(t) >= 2 and t not in _MATCH_STOPWORDS and not t.isdigit():
            out.append(t)
    return set(out[:topn] if topn else out)


@router.post("/match", response_model=ApiResponse)
async def match_resume_job(
    body: MatchBody,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """岗位适配度评分（即时、确定性，不依赖大模型）。

    维度：关键词命中(60) + 意向岗位契合(20) + 城市匹配(20)。
    返回总分、各维度得分、命中/缺失关键词，便于用户直观看到差距。
    """
    r = await _get_owned(db, body.resume_id, int(current_user["sub"]))
    if not r:
        return ApiResponse(code=404, message="简历不存在")
    job = await db.get(DwdJobPost, body.job_id)
    if not job:
        return ApiResponse(code=404, message="岗位不存在")

    # 岗位关键词：标题 + 类别 + 描述
    job_text = " ".join([job.title or "", job.category or "", job.description or ""])
    job_kw = _kw_set(job_text, topn=30)
    # 简历文本：意向 + 技能 + 经历 + 项目 + 自评
    resume_text = " ".join([
        r.intended_position or "", r.skill_text or "", r.experience or "",
        r.projects or "", r.self_evaluation or "", r.education or "",
    ]).lower()

    matched = sorted([k for k in job_kw if k in resume_text])
    missing = sorted([k for k in job_kw if k not in resume_text])
    kw_ratio = (len(matched) / len(job_kw)) if job_kw else 0.0
    kw_score = round(kw_ratio * 60)

    # 意向岗位契合：简历意向岗位与岗位标题的词重叠
    pos_kw = _kw_set(r.intended_position or "", topn=10)
    title_kw = _kw_set(job.title or "", topn=10)
    pos_overlap = (len(pos_kw & title_kw) / len(title_kw)) if title_kw else 0.0
    pos_score = round(pos_overlap * 20)

    # 城市匹配
    city_score = 20 if (r.intended_city and job.city and r.intended_city.strip() == job.city.strip()) else (10 if not r.intended_city else 0)

    total = min(100, kw_score + pos_score + city_score)

    return ApiResponse(data={
        "score": total,
        "dimensions": [
            {"name": "技能/关键词匹配", "score": kw_score, "full": 60,
             "comment": f"岗位关键词命中 {len(matched)}/{len(job_kw)}"},
            {"name": "意向岗位契合", "score": pos_score, "full": 20,
             "comment": f"与「{job.title}」方向匹配度"},
            {"name": "城市匹配", "score": city_score, "full": 20,
             "comment": (f"意向 {r.intended_city} / 岗位 {job.city}") if r.intended_city else "未填写意向城市"},
        ],
        "matched": matched[:20],
        "missing": missing[:20],
        "job_title": job.title,
        "resume_title": r.title,
    })


def _safe_parse_json(text: str):
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except (json.JSONDecodeError, ValueError):
        return None


def _coerce_int(v):
    try:
        return max(0, min(100, int(float(v))))
    except (TypeError, ValueError):
        return None


def _str_list(v) -> list[str]:
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()][:8]
    if isinstance(v, str) and v.strip():
        return [v.strip()]
    return []
