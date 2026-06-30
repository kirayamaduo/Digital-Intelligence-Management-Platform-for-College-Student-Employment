"""AI 模拟面试路由 — /api/v1/interview

多面试官协作：HR 面试官、专业面试官、业务总监依次轮流提问，
每位面试官聚焦不同维度；面试结束后由「面试评审」综合打分并给出
分维度反馈与改进建议。所有接口需登录。
"""

import json
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import get_current_user
from ...db.database import get_db
from ...models.models import InterviewSession, DwdJobPost, User
from ...schemas.schemas import ApiResponse
from ...ai.llm_service import llm_service
from ...services.knowledge_index_service import search_knowledge
from ...services.user_event_service import record_user_event
from ...services.workflow_service import record_business_workflow_run

router = APIRouter(prefix="/api/v1/interview", tags=["模拟面试"])

# 面试官阵容（多面试官协作）
PANEL = [
    {"key": "hr", "name": "HR 面试官", "focus": "求职动机、职业稳定性、综合素质与沟通表达"},
    {"key": "tech", "name": "专业面试官", "focus": "专业知识深度、项目经历与解决问题的能力"},
    {"key": "director", "name": "业务总监", "focus": "业务理解、职业规划、抗压能力与团队协作"},
]
QUESTIONS_PER_INTERVIEWER = 2


def _build_turn_plan() -> list[dict]:
    """生成提问顺序：每位面试官连续问 N 题。"""
    plan = []
    for p in PANEL:
        for _ in range(QUESTIONS_PER_INTERVIEWER):
            plan.append(p)
    return plan


_TURN_PLAN = _build_turn_plan()


class StartBody(BaseModel):
    target_position: str = Field("", max_length=120)
    job_id: int | None = None


class AnswerBody(BaseModel):
    answer: str = Field(..., min_length=1, max_length=4000)


def _interviewer_at(turn_index: int) -> dict:
    return _TURN_PLAN[min(turn_index, len(_TURN_PLAN) - 1)]


async def _job_context(db: AsyncSession, job_id: int | None) -> str:
    if not job_id:
        return ""
    job = await db.get(DwdJobPost, job_id)
    if not job:
        return ""
    return (
        f"目标岗位：{job.title} @ {job.company}（{job.city}）；"
        f"学历要求 {job.education or '不限'}，经验要求 {job.experience or '不限'}。"
        f"岗位要求摘要：{(job.description or '')[:300]}"
    )


async def _user_profile_context(db: AsyncSession, user_id: int) -> str:
    user = await db.get(User, user_id)
    if not user:
        return ""
    skills = "、".join(str(s) for s in (user.skills or [])[:8]) if isinstance(user.skills, list) else ""
    parts = [
        f"专业：{user.major}" if user.major else "",
        f"目标城市：{user.target_city}" if user.target_city else "",
        f"目标岗位：{user.target_position}" if user.target_position else "",
        f"当前阶段：{user.current_stage}" if user.current_stage else "",
        f"技能：{skills}" if skills else "",
    ]
    text = "；".join(p for p in parts if p)
    return f"候选人画像：{text}。" if text else ""


def _history_text(transcript: list[dict], limit: int = 8) -> str:
    recent = transcript[-limit:]
    lines = []
    for t in recent:
        who = t.get("interviewer") if t.get("role") == "interviewer" else "候选人"
        lines.append(f"{who}：{t.get('content', '')}")
    return "\n".join(lines)


async def _gen_question(
    position: str, job_ctx: str, persona: dict, transcript: list[dict], qno: int
) -> str:
    """让某位面试官基于岗位与已有对话提出一个问题。"""
    history = _history_text(transcript)
    prompt = (
        f"你是一名严谨而友好的「{persona['name']}」，正在面试应聘「{position or '该岗位'}」的应届毕业生。"
        f"你负责考察的维度是：{persona['focus']}。\n"
        f"{job_ctx}\n\n"
        f"已有对话：\n{history or '（面试刚开始）'}\n\n"
        f"请基于你的考察维度{'，并可结合候选人上一轮回答做适度追问，' if transcript else '，'}"
        "向候选人提出【一个】简洁、具体、有区分度的面试问题。"
        "只输出问题本身，不要任何前缀、解释或编号。"
    )
    raw = await llm_service.chat(messages=[{"role": "user", "content": prompt}], temperature=0.7, source="interview")
    q = (raw or "").strip().split("\n")[0].strip()
    q = re.sub(r"^(问题[:：]?|Q[:：]?|\d+[\.、)]\s*)", "", q).strip()
    if not q or len(q) > 200:
        q = _fallback_question(persona, position, qno)
    return q


def _fallback_question(persona: dict, position: str, qno: int) -> str:
    pos = position or "这个岗位"
    bank = {
        "hr": [
            f"请先做个简短的自我介绍，并说说你为什么选择应聘{pos}？",
            "你期望未来 3 年在职业上达到什么目标？为此你打算如何积累？",
        ],
        "tech": [
            f"请介绍一个你最有成就感的项目，重点说明你在其中承担的角色与解决的关键问题。",
            "针对你简历中的核心技能，举一个用它解决实际问题的具体例子。",
        ],
        "director": [
            f"如果入职{pos}后遇到与同事意见严重分歧，你会如何处理？",
            "面对高压、多任务并行的工作节奏，你有哪些应对方法？",
        ],
    }
    qs = bank.get(persona["key"], ["请谈谈你的优势与不足。"])
    return qs[qno % len(qs)]


def _session_public(s: InterviewSession) -> dict:
    return {
        "id": s.id,
        "target_position": s.target_position,
        "status": s.status,
        "panel": s.panel,
        "transcript": s.transcript,
        "turn_index": s.turn_index,
        "total_turns": s.total_turns,
        "report": s.report,
        "overall_score": s.overall_score,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    }


def _progress(turn_index: int, persona: dict) -> dict:
    return {
        "current": min(turn_index + 1, len(_TURN_PLAN)),
        "total": len(_TURN_PLAN),
        "interviewer": persona["name"],
        "focus": persona["focus"],
    }


@router.post("/start", response_model=ApiResponse)
async def start_interview(
    body: StartBody,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """发起一场多面试官模拟面试，返回第一位面试官的问题。"""
    uid = int(current_user["sub"])
    position = body.target_position.strip()
    job_ctx = await _job_context(db, body.job_id)
    profile_ctx = await _user_profile_context(db, uid)
    if not position and body.job_id:
        job = await db.get(DwdJobPost, body.job_id)
        if job:
            position = job.title
    if profile_ctx:
        job_ctx = f"{profile_ctx}\n{job_ctx}".strip()
    rag_hits = await search_knowledge(
        db,
        " ".join([position or "", profile_ctx or "", job_ctx or "", "面试 常见问题 岗位要求"]).strip(),
        top_k=4,
        source_types=["job", "article", "ods", "user_event"],
    )
    if rag_hits:
        rag_text = "\n".join(f"- {item.get('title')}: {(item.get('content') or '')[:220]}" for item in rag_hits)
        job_ctx = f"{job_ctx}\n\n【RAG 知识库命中】\n{rag_text}".strip()

    persona = _interviewer_at(0)
    first_q = await _gen_question(position, job_ctx, persona, [], 0)
    transcript = [{
        "role": "interviewer", "interviewer": persona["name"],
        "focus": persona["focus"], "content": first_q,
    }]

    s = InterviewSession(
        user_id=uid,
        target_position=position or "通用岗位",
        job_id=body.job_id,
        status="ongoing",
        panel=PANEL,
        transcript=transcript,
        turn_index=0,
        total_turns=len(_TURN_PLAN),
    )
    db.add(s)
    await db.flush()
    await record_user_event(
        db,
        user_id=uid,
        event_type="interview_start",
        content=f"开始模拟面试：{s.target_position}",
        source="interview",
        source_id=s.id,
        metadata={"target_position": s.target_position, "rag_candidate": True, "rag_hit_count": len(rag_hits)},
        auto_process=True,
        commit=False,
    )
    await record_business_workflow_run(
        db,
        code="interview_coaching_workflow_v1",
        user_id=uid,
        trigger_mode="user_action",
        input_payload={"session_id": s.id, "target_position": s.target_position, "job_id": body.job_id, "profile_context": profile_ctx},
        output_payload={"first_question": first_q, "rag_hits": rag_hits[:4]},
        admin_summary={"business_module": "interview", "rag_hit_count": len(rag_hits), "stage": "start"},
        commit=False,
    )
    await db.commit()
    await db.refresh(s)

    return ApiResponse(data={
        "session_id": s.id,
        "status": s.status,
        "question": first_q,
        "progress": _progress(0, persona),
    })


@router.post("/{session_id}/answer", response_model=ApiResponse)
async def answer_interview(
    session_id: int,
    body: AnswerBody,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """提交本轮回答，推进到下一位面试官的问题；问完则生成终评报告。"""
    s = await db.get(InterviewSession, session_id)
    if not s or s.user_id != int(current_user["sub"]):
        return ApiResponse(code=404, message="面试会话不存在")
    if s.status == "finished":
        return ApiResponse(code=400, message="本场面试已结束")

    transcript = list(s.transcript or [])
    transcript.append({"role": "candidate", "interviewer": "", "focus": "", "content": body.answer.strip()})
    s.turn_index = (s.turn_index or 0) + 1

    job_ctx = await _job_context(db, s.job_id)

    if s.turn_index >= s.total_turns:
        # 面试结束 → 生成终评报告
        report = await _gen_report(s.target_position, job_ctx, transcript)
        s.transcript = transcript
        s.report = report
        s.overall_score = report.get("overall_score")
        s.status = "finished"
        await record_user_event(
            db,
            user_id=s.user_id,
            event_type="interview_report",
            content=f"模拟面试完成：{s.target_position}，得分 {s.overall_score}",
            source="interview",
            source_id=s.id,
            metadata={"target_position": s.target_position, "score": s.overall_score, "rag_candidate": True},
            auto_process=True,
            commit=False,
        )
        await record_business_workflow_run(
            db,
            code="interview_coaching_workflow_v1",
            user_id=s.user_id,
            trigger_mode="user_action",
            input_payload={"session_id": s.id, "target_position": s.target_position, "turns": len(transcript)},
            output_payload={"report": report},
            admin_summary={"business_module": "interview", "stage": "finished", "score": s.overall_score},
            commit=False,
        )
        await db.commit()
        return ApiResponse(data={
            "done": True,
            "report": report,
            "progress": {"current": s.total_turns, "total": s.total_turns},
        })

    # 下一位面试官提问
    persona = _interviewer_at(s.turn_index)
    next_q = await _gen_question(s.target_position, job_ctx, persona, transcript, s.turn_index)
    transcript.append({
        "role": "interviewer", "interviewer": persona["name"],
        "focus": persona["focus"], "content": next_q,
    })
    s.transcript = transcript
    await db.commit()

    return ApiResponse(data={
        "done": False,
        "question": next_q,
        "progress": _progress(s.turn_index, persona),
    })


@router.get("/sessions", response_model=ApiResponse)
async def list_sessions(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """我的历史面试。"""
    uid = int(current_user["sub"])
    rows = (await db.execute(
        select(InterviewSession)
        .where(InterviewSession.user_id == uid)
        .order_by(InterviewSession.created_at.desc())
        .limit(30)
    )).scalars().all()
    return ApiResponse(data=[{
        "id": s.id,
        "target_position": s.target_position,
        "status": s.status,
        "overall_score": s.overall_score,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    } for s in rows])


@router.get("/{session_id}", response_model=ApiResponse)
async def get_session(
    session_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    s = await db.get(InterviewSession, session_id)
    if not s or s.user_id != int(current_user["sub"]):
        return ApiResponse(code=404, message="面试会话不存在")
    return ApiResponse(data=_session_public(s))


async def _gen_report(position: str, job_ctx: str, transcript: list[dict]) -> dict:
    """综合所有面试官与候选人对话，生成多维度终评报告。"""
    convo = _history_text(transcript, limit=100)
    prompt = (
        "你是面试评审委员会，请综合下面整场模拟面试的对话（含 HR 面试官、专业面试官、业务总监的提问与候选人的回答），"
        f"对应聘「{position}」的候选人给出客观评估。{job_ctx}\n\n"
        f"【面试全程】\n{convo}\n\n"
        "请只输出如下 JSON：\n"
        '{"overall_score": 0-100整数, "summary": "一段总体评价", '
        '"dimensions": [{"name":"专业能力","score":0-100,"comment":"简评"},'
        '{"name":"沟通表达","score":0-100,"comment":"简评"},'
        '{"name":"逻辑思维","score":0-100,"comment":"简评"},'
        '{"name":"岗位匹配","score":0-100,"comment":"简评"},'
        '{"name":"职业素养","score":0-100,"comment":"简评"}], '
        '"per_interviewer": [{"interviewer":"HR 面试官","score":0-100,"comment":"简评"},'
        '{"interviewer":"专业面试官","score":0-100,"comment":"简评"},'
        '{"interviewer":"业务总监","score":0-100,"comment":"简评"}], '
        '"strengths": ["亮点1","亮点2"], "improvements": ["改进建议1","改进建议2","改进建议3"]}\n'
        "评价要具体、对应候选人的真实回答，不要泛泛而谈。只输出 JSON。"
    )
    raw = await llm_service.chat(messages=[{"role": "user", "content": prompt}], temperature=0.4, source="interview")
    parsed = _safe_parse_json(raw)
    if parsed is None:
        return {
            "overall_score": None,
            "summary": (raw or "面试已结束，感谢参与。").strip()[:500],
            "dimensions": [],
            "per_interviewer": [],
            "strengths": [],
            "improvements": [s.strip("·-• ") for s in (raw or "").split("\n") if s.strip()][:6],
        }
    return {
        "overall_score": _coerce_int(parsed.get("overall_score")),
        "summary": str(parsed.get("summary", ""))[:600],
        "dimensions": _dim_list(parsed.get("dimensions")),
        "per_interviewer": _dim_list(parsed.get("per_interviewer"), key="interviewer"),
        "strengths": _str_list(parsed.get("strengths")),
        "improvements": _str_list(parsed.get("improvements")),
    }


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


def _dim_list(v, key: str = "name") -> list[dict]:
    out = []
    if isinstance(v, list):
        for item in v:
            if not isinstance(item, dict):
                continue
            out.append({
                key: str(item.get(key, "")).strip(),
                "score": _coerce_int(item.get("score")),
                "comment": str(item.get("comment", "")).strip()[:200],
            })
    return out[:8]
