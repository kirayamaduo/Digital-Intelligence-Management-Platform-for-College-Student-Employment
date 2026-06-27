"""管理端 LLM Token 用量统计 — /api/v1/admin/llm-usage"""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import require_admin
from ...db.database import get_db
from ...models.models import LlmUsageLog, User
from ...schemas.schemas import ApiResponse

router = APIRouter(prefix="/api/v1/admin/llm-usage", tags=["LLM用量"])

SOURCE_LABELS = {
    "api": "其他 API",
    "chat": "群聊 @数字员工",
    "agent": "数字员工对话",
    "resume": "简历顾问",
    "interview": "模拟面试",
    "assessment": "职业测评",
    "rag": "政策问答 RAG",
    "query": "就业数据问答",
    "crawl": "采集安全评估",
    "cleaning": "清洗规则",
    "scraper": "爬虫解析",
    "multi_agent": "多智能体协作",
}


@router.get("/overview", response_model=ApiResponse)
async def usage_overview(
    days: int = Query(14, ge=1, le=90),
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(require_admin),
):
    since = datetime.now(timezone.utc) - timedelta(days=days)

    total_calls = await db.scalar(select(func.count(LlmUsageLog.id)).where(LlmUsageLog.created_at >= since)) or 0
    sums = (await db.execute(
        select(
            func.coalesce(func.sum(LlmUsageLog.prompt_tokens), 0),
            func.coalesce(func.sum(LlmUsageLog.completion_tokens), 0),
            func.coalesce(func.sum(LlmUsageLog.total_tokens), 0),
            func.coalesce(func.sum(LlmUsageLog.cost_yuan), 0.0),
        ).where(LlmUsageLog.created_at >= since)
    )).one()

    by_provider_rows = (await db.execute(
        select(
            LlmUsageLog.provider,
            func.count(LlmUsageLog.id),
            func.sum(LlmUsageLog.total_tokens),
            func.sum(LlmUsageLog.cost_yuan),
        )
        .where(LlmUsageLog.created_at >= since)
        .group_by(LlmUsageLog.provider)
        .order_by(func.sum(LlmUsageLog.total_tokens).desc())
    )).all()

    by_source_rows = (await db.execute(
        select(
            LlmUsageLog.source,
            func.count(LlmUsageLog.id),
            func.sum(LlmUsageLog.total_tokens),
            func.sum(LlmUsageLog.cost_yuan),
        )
        .where(LlmUsageLog.created_at >= since)
        .group_by(LlmUsageLog.source)
        .order_by(func.sum(LlmUsageLog.total_tokens).desc())
    )).all()

    daily_rows = (await db.execute(
        select(
            func.date(LlmUsageLog.created_at),
            func.count(LlmUsageLog.id),
            func.sum(LlmUsageLog.total_tokens),
            func.sum(LlmUsageLog.cost_yuan),
        )
        .where(LlmUsageLog.created_at >= since)
        .group_by(func.date(LlmUsageLog.created_at))
        .order_by(func.date(LlmUsageLog.created_at))
    )).all()

    recent_rows = (await db.execute(
        select(LlmUsageLog, User.username, User.nickname)
        .outerjoin(User, User.id == LlmUsageLog.user_id)
        .where(LlmUsageLog.created_at >= since)
        .order_by(LlmUsageLog.id.desc())
        .limit(30)
    )).all()

    return ApiResponse(data={
        "days": days,
        "summary": {
            "calls": total_calls,
            "prompt_tokens": int(sums[0]),
            "completion_tokens": int(sums[1]),
            "total_tokens": int(sums[2]),
            "cost_yuan": round(float(sums[3]), 4),
        },
        "by_provider": [
            {
                "provider": r[0],
                "calls": r[1],
                "total_tokens": int(r[2] or 0),
                "cost_yuan": round(float(r[3] or 0), 4),
            }
            for r in by_provider_rows
        ],
        "by_source": [
            {
                "source": r[0],
                "label": SOURCE_LABELS.get(r[0], r[0]),
                "calls": r[1],
                "total_tokens": int(r[2] or 0),
                "cost_yuan": round(float(r[3] or 0), 4),
            }
            for r in by_source_rows
        ],
        "daily": [
            {
                "date": str(r[0]),
                "calls": r[1],
                "total_tokens": int(r[2] or 0),
                "cost_yuan": round(float(r[3] or 0), 4),
            }
            for r in daily_rows
        ],
        "recent": [
            {
                "id": log.id,
                "user": (nick or uname) if (nick or uname) else "—",
                "provider": log.provider,
                "model": log.model,
                "source": log.source,
                "source_label": SOURCE_LABELS.get(log.source, log.source),
                "prompt_tokens": log.prompt_tokens,
                "completion_tokens": log.completion_tokens,
                "total_tokens": log.total_tokens,
                "cost_yuan": log.cost_yuan,
                "created_at": log.created_at.isoformat() if log.created_at else None,
            }
            for log, uname, nick in recent_rows
        ],
    })
