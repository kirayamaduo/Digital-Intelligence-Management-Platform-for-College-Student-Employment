"""Controlled Text-to-SQL style query routes."""

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import get_current_user, require_admin
from ...db.database import get_db
from ...models.models import DataQueryLog, DwdJobPost, DwsSourceDailyStats
from ...schemas.schemas import ApiResponse

router = APIRouter(prefix="/api/v1/query", tags=["智能问数"])


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=300)


def _user_id(current_user: dict) -> int:
    return int(current_user["sub"])


def _limit_rows(rows: list[dict[str, Any]], limit: int = 50) -> list[dict[str, Any]]:
    return rows[:limit]


async def _run_controlled_query(db: AsyncSession, question: str) -> dict[str, Any]:
    q = question.strip()
    q_lower = q.lower()

    if any(word in q for word in ("城市", "地区", "地域", "哪里", "分布")) or any(
        word in q_lower for word in ("city", "region", "distribution")
    ):
        stmt = (
            select(DwdJobPost.city.label("city"), func.count(DwdJobPost.id).label("count"))
            .where(DwdJobPost.city != "")
            .group_by(DwdJobPost.city)
            .order_by(func.count(DwdJobPost.id).desc())
            .limit(50)
        )
        result = await db.execute(stmt)
        rows = [{"city": r.city or "未知", "count": r.count} for r in result.all()]
        return {
            "generated_sql": (
                "SELECT city, COUNT(id) AS count FROM dwd_job_posts "
                "WHERE city <> '' GROUP BY city ORDER BY count DESC LIMIT 50"
            ),
            "columns": ["city", "count"],
            "rows": rows,
            "chart_type": "bar",
            "explanation": f"按城市统计到 {len(rows)} 组岗位分布，数量越高表示该城市样本中岗位供给越集中。",
        }

    if any(word in q for word in ("薪资", "工资", "最高", "高薪")) or any(
        word in q_lower for word in ("salary", "pay", "highest")
    ):
        stmt = (
            select(
                DwdJobPost.title,
                DwdJobPost.company,
                DwdJobPost.city,
                DwdJobPost.salary_min,
                DwdJobPost.salary_max,
            )
            .order_by(DwdJobPost.salary_max.desc(), DwdJobPost.salary_min.desc())
            .limit(10)
        )
        result = await db.execute(stmt)
        rows = [
            {
                "title": r.title,
                "company": r.company,
                "city": r.city,
                "salary_min": r.salary_min,
                "salary_max": r.salary_max,
            }
            for r in result.all()
        ]
        return {
            "generated_sql": (
                "SELECT title, company, city, salary_min, salary_max FROM dwd_job_posts "
                "ORDER BY salary_max DESC, salary_min DESC LIMIT 10"
            ),
            "columns": ["title", "company", "city", "salary_min", "salary_max"],
            "rows": rows,
            "chart_type": "table",
            "explanation": "已按最高薪资和最低薪资倒序筛选岗位，适合用于查看样本中的高薪岗位。",
        }

    if any(word in q for word in ("趋势", "最近", "近7天", "近一周", "本周", "30天")) or any(
        word in q_lower for word in ("trend", "recent", "week", "month")
    ):
        days = 30 if "30" in q or "月" in q else 7
        start_date = (datetime.now(timezone.utc).date() - timedelta(days=days - 1))
        stmt = (
            select(
                DwsSourceDailyStats.stat_date,
                func.sum(DwsSourceDailyStats.success_count).label("success"),
                func.sum(DwsSourceDailyStats.fail_count).label("fail"),
                func.sum(DwsSourceDailyStats.new_records).label("new_records"),
            )
            .where(DwsSourceDailyStats.stat_date >= start_date)
            .group_by(DwsSourceDailyStats.stat_date)
            .order_by(DwsSourceDailyStats.stat_date.asc())
            .limit(50)
        )
        result = await db.execute(stmt)
        rows = [
            {
                "date": r.stat_date.isoformat() if r.stat_date else "",
                "success": int(r.success or 0),
                "fail": int(r.fail or 0),
                "new_records": int(r.new_records or 0),
            }
            for r in result.all()
        ]
        return {
            "generated_sql": (
                "SELECT stat_date, SUM(success_count), SUM(fail_count), SUM(new_records) "
                "FROM dws_source_daily_stats WHERE stat_date >= :start_date "
                "GROUP BY stat_date ORDER BY stat_date ASC LIMIT 50"
            ),
            "columns": ["date", "success", "fail", "new_records"],
            "rows": rows,
            "chart_type": "line",
            "explanation": f"已汇总最近 {days} 天采集趋势，可用于观察采集稳定性和新增数据变化。",
        }

    keyword = q.replace("岗位", "").replace("招聘", "").strip()
    stmt = (
        select(DwdJobPost.title, DwdJobPost.company, DwdJobPost.city, DwdJobPost.category)
        .where(DwdJobPost.title.like(f"%{keyword}%") if keyword else DwdJobPost.id > 0)
        .order_by(DwdJobPost.created_at.desc())
        .limit(50)
    )
    result = await db.execute(stmt)
    rows = [
        {
            "title": r.title,
            "company": r.company,
            "city": r.city,
            "category": r.category,
        }
        for r in result.all()
    ]
    return {
        "generated_sql": (
            "SELECT title, company, city, category FROM dwd_job_posts "
            "WHERE title LIKE :keyword ORDER BY created_at DESC LIMIT 50"
        ),
        "columns": ["title", "company", "city", "category"],
        "rows": rows,
        "chart_type": "table",
        "explanation": f"已按关键词「{keyword or '全部'}」检索最近岗位，最多返回 50 条。",
    }


@router.post("", response_model=ApiResponse)
async def ask_data_query(
    body: QueryRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Run a controlled data query and persist the query log."""
    try:
        data = await _run_controlled_query(db, body.question)
        log = DataQueryLog(
            user_id=_user_id(current_user),
            question=body.question,
            generated_sql=data["generated_sql"],
            result_preview={"rows": _limit_rows(data["rows"], 5), "columns": data["columns"]},
            explanation=data["explanation"],
            chart_type=data["chart_type"],
            status="success",
        )
        db.add(log)
        await db.commit()
        await db.refresh(log)
        try:
            from ...services.user_event_service import record_user_event
            await record_user_event(
                db,
                user_id=_user_id(current_user),
                event_type="data_query",
                content=body.question,
                source="query",
                source_id=log.id,
                metadata={
                    "chart_type": data["chart_type"],
                    "columns": data["columns"],
                    "rag_candidate": True,
                },
                auto_process=True,
                commit=True,
            )
        except Exception as event_exc:  # noqa: BLE001
            print(f"[user-event] data_query skip: {event_exc}")
        data["id"] = log.id
        return ApiResponse(data=data)
    except Exception as exc:
        log = DataQueryLog(
            user_id=_user_id(current_user),
            question=body.question,
            status="error",
            error_message=str(exc)[:500],
        )
        db.add(log)
        await db.commit()
        return ApiResponse(code=500, message="问数执行失败", data={"error": str(exc)})


@router.get("/my-logs", response_model=ApiResponse)
async def list_my_query_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """当前用户自己的问数历史（FR-QUERY-004 用户侧）。"""
    user_id = _user_id(current_user)
    offset = (page - 1) * page_size
    total = await db.scalar(
        select(func.count(DataQueryLog.id)).where(DataQueryLog.user_id == user_id)
    )
    result = await db.execute(
        select(DataQueryLog)
        .where(DataQueryLog.user_id == user_id)
        .order_by(DataQueryLog.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    items = [
        {
            "id": item.id,
            "question": item.question,
            "chart_type": item.chart_type,
            "status": item.status,
            "created_at": item.created_at.isoformat() if item.created_at else None,
        }
        for item in result.scalars().all()
    ]
    return ApiResponse(data={"total": total or 0, "items": items})


@router.get("/logs", response_model=ApiResponse)
async def list_query_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    offset = (page - 1) * page_size
    total = await db.scalar(select(func.count(DataQueryLog.id)))
    result = await db.execute(
        select(DataQueryLog)
        .order_by(DataQueryLog.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    items = [
        {
            "id": item.id,
            "user_id": item.user_id,
            "question": item.question,
            "generated_sql": item.generated_sql,
            "explanation": item.explanation,
            "chart_type": item.chart_type,
            "status": item.status,
            "error_message": item.error_message,
            "created_at": item.created_at.isoformat() if item.created_at else None,
        }
        for item in result.scalars().all()
    ]
    return ApiResponse(data={"total": total or 0, "items": items})
