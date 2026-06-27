"""职业测评路由 — /api/v1/assessment

轻量问卷 → 维度评分 → 职业规划师 Agent 解读报告。
"""
import json
import re

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import get_current_user
from ...db.database import get_db
from ...models.models import CareerAssessment, User, DwdJobPost
from ...schemas.schemas import ApiResponse
from ...ai.llm_service import llm_service
from ...data.career_questions import QUESTIONS, compute_scores

router = APIRouter(prefix="/api/v1/assessment", tags=["职业测评"])


class SubmitBody(BaseModel):
    answers: dict[str, str] = Field(..., description="题号 → 选项 id，如 {\"q1\": \"a\"}")


def _safe_parse_json(raw: str) -> dict | None:
    if not raw:
        return None
    text = raw.strip()
    m = re.search(r"\{[\s\S]*\}", text)
    if m:
        text = m.group(0)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def _to_dict(row: CareerAssessment) -> dict:
    return {
        "id": row.id,
        "answers": row.answers or {},
        "dimensions": row.dimensions or [],
        "directions": row.directions or [],
        "ai_report": row.ai_report or "",
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("/questions", response_model=ApiResponse)
async def get_questions(_: dict = Depends(get_current_user)):
    """获取测评问卷（不含正确答案权重）。"""
    items = []
    for q in QUESTIONS:
        items.append({
            "id": q["id"],
            "text": q["text"],
            "options": [{"id": o["id"], "label": o["label"]} for o in q["options"]],
        })
    return ApiResponse(data=items)


@router.get("/history", response_model=ApiResponse)
async def list_history(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    uid = int(current_user["sub"])
    rows = (await db.execute(
        select(CareerAssessment)
        .where(CareerAssessment.user_id == uid)
        .order_by(CareerAssessment.created_at.desc())
        .limit(10)
    )).scalars().all()
    return ApiResponse(data=[_to_dict(r) for r in rows])


@router.get("/{assess_id}", response_model=ApiResponse)
async def get_assessment(
    assess_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    row = await db.get(CareerAssessment, assess_id)
    if not row or row.user_id != int(current_user["sub"]):
        return ApiResponse(code=404, message="测评记录不存在")
    return ApiResponse(data=_to_dict(row))


async def _market_hint(db: AsyncSession, user: User) -> str:
    """拉取与用户意向相关的岗位分布，供 LLM 参考。"""
    q = select(DwdJobPost.category, func.count(DwdJobPost.id)).group_by(DwdJobPost.category)
    if user.target_city:
        q = q.where(DwdJobPost.city.contains(user.target_city))
    rows = (await db.execute(q.order_by(func.count(DwdJobPost.id).desc()).limit(6))).all()
    if not rows:
        rows = (await db.execute(
            select(DwdJobPost.category, func.count(DwdJobPost.id))
            .group_by(DwdJobPost.category)
            .order_by(func.count(DwdJobPost.id).desc())
            .limit(6)
        )).all()
    if not rows:
        return "（平台岗位数据较少，请结合通用就业趋势分析）"
    return "、".join(f"{cat}({cnt}条)" for cat, cnt in rows if cat)


async def _generate_report(
    db: AsyncSession,
    user: User,
    answers: dict,
    dimensions: list,
    directions: list,
) -> str:
    answer_lines = []
    qmap = {q["id"]: q for q in QUESTIONS}
    for qid, oid in answers.items():
        q = qmap.get(qid)
        if not q:
            continue
        opt = next((o for o in q["options"] if o["id"] == oid), None)
        if opt:
            answer_lines.append(f"- {q['text']} → {opt['label']}")

    dim_text = "、".join(f"{d['name']}({d['score']})" for d in dimensions[:5])
    dir_text = "、".join(f"{d['name']}" for d in directions[:3])
    market = await _market_hint(db, user)

    prompt = f"""你是「职业规划师」数字员工，请根据以下大学生职业测评结果，输出一份结构化职业定位报告。

【学生画像】
- 专业：{user.major or '未填'}
- 意向城市：{user.target_city or '未填'}
- 当前阶段：{user.current_stage or '未填'}
- 目标岗位：{user.target_position or '未填'}
- 技能：{', '.join(user.skills or []) or '未填'}

【测评作答摘要】
{chr(10).join(answer_lines)}

【维度得分（越高越突出）】
{dim_text}

【系统推荐方向 Top3】
{dir_text}

【平台岗位类别分布（参考）】
{market}

请严格输出 JSON（不要 markdown 代码块），格式：
{{
  "summary": "一段话总评（80字内）",
  "strengths": ["优势1", "优势2", "优势3"],
  "directions": [
    {{"name": "方向名", "fit": "高/中", "reason": "一句理由", "actions": ["行动建议1", "行动建议2"]}}
  ],
  "risks": ["需注意1", "需注意2"],
  "next_steps": ["本周可做1", "本月可做2", "长期3"]
}}
推荐方向与 actions 要具体可执行，结合学生专业与城市。"""

    raw = await llm_service.chat(
        messages=[{"role": "user", "content": prompt}],
        temperature=0.5,
        source="assessment",
    )
    parsed = _safe_parse_json(raw)
    if parsed:
        return json.dumps(parsed, ensure_ascii=False)
    return json.dumps({
        "summary": (raw or "已完成测评，建议结合维度得分与推荐方向进一步探索。")[:200],
        "strengths": [d["name"] for d in dimensions[:3]],
        "directions": [{"name": d["name"], "fit": "中", "reason": "基于问卷维度匹配", "actions": ["完善个人画像", "浏览相关岗位"]} for d in directions],
        "risks": ["测评仅供参考，需结合实习与项目经历验证"],
        "next_steps": ["在就业资讯中筛选匹配岗位", "与数字员工「职业规划师」深入交流"],
    }, ensure_ascii=False)


@router.post("/submit", response_model=ApiResponse)
async def submit_assessment(
    body: SubmitBody,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    uid = int(current_user["sub"])
    user = await db.get(User, uid)
    if not user:
        return ApiResponse(code=404, message="用户不存在")

    if len(body.answers) < len(QUESTIONS):
        return ApiResponse(code=400, message=f"请完成全部 {len(QUESTIONS)} 道题目")

    for q in QUESTIONS:
        chosen = body.answers.get(q["id"])
        if not chosen or not any(o["id"] == chosen for o in q["options"]):
            return ApiResponse(code=400, message=f"题目 {q['id']} 选项无效")

    _, dimensions, directions = compute_scores(body.answers)
    ai_report = await _generate_report(db, user, body.answers, dimensions, directions)

    row = CareerAssessment(
        user_id=uid,
        answers=body.answers,
        dimensions=dimensions,
        directions=directions,
        ai_report=ai_report,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return ApiResponse(data=_to_dict(row))
