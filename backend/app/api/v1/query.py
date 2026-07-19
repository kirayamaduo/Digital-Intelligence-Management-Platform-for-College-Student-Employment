"""Controlled Text-to-SQL style query routes."""

import logging
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import get_current_user, require_admin
from ...db.database import get_db
from ...models.models import DataQueryLog
from ...schemas.schemas import ApiResponse
from ...services.query_service import run_data_query

router = APIRouter(prefix="/api/v1/query", tags=["智能问数"])
logger = logging.getLogger(__name__)


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=300)


def _user_id(current_user: dict) -> int:
    return int(current_user["sub"])


def _limit_rows(rows: list[dict[str, Any]], limit: int = 50) -> list[dict[str, Any]]:
    return rows[:limit]


@router.post("", response_model=ApiResponse)
async def ask_data_query(
    body: QueryRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Run a controlled data query and persist the query log."""
    try:
        data = await run_data_query(db, body.question)
        log = DataQueryLog(
            user_id=_user_id(current_user),
            question=body.question,
            generated_sql=data["generated_sql"],
            result_preview={
                "rows": _limit_rows(data["rows"], 5),
                "columns": data["columns"],
                "rag_hits": data.get("rag_hits", [])[:5],
                "rag_fallback_used": data.get("rag_fallback_used", False),
            },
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
                    "rag_hit_count": len(data.get("rag_hits") or []),
                    "rag_fallback_used": data.get("rag_fallback_used", False),
                },
                auto_process=True,
                commit=True,
            )
        except Exception as event_exc:  # noqa: BLE001
            print(f"[user-event] data_query skip: {event_exc}")
        data["id"] = log.id
        return ApiResponse(data=data)
    except Exception as exc:
        logger.exception(
            "Data query failed for user_id=%s",
            _user_id(current_user),
        )
        log = DataQueryLog(
            user_id=_user_id(current_user),
            question=body.question,
            status="error",
            error_message=str(exc)[:500],
        )
        db.add(log)
        await db.commit()
        # The detailed exception remains in server-side logs/audit data only.
        # Database errors can contain SQL, table names, paths or credentials.
        return ApiResponse(code=500, message="问数执行失败，请稍后重试")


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


@router.get("/my-logs/{log_id}", response_model=ApiResponse)
async def get_my_query_log(
    log_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """回看某条历史问数：返回当时的 SQL / 解释 / 图表类型 / 结果预览。"""
    user_id = _user_id(current_user)
    log = await db.get(DataQueryLog, log_id)
    if not log or log.user_id != user_id:
        return ApiResponse(code=404, message="记录不存在")
    preview = log.result_preview or {}
    return ApiResponse(data={
        "id": log.id,
        "question": log.question,
        "generated_sql": log.generated_sql,
        "explanation": log.explanation,
        "chart_type": log.chart_type,
        "status": log.status,
        "error_message": log.error_message,
        "columns": preview.get("columns", []),
        "rows": preview.get("rows", []),
        "rag_hits": preview.get("rag_hits", []),
        "rag_fallback_used": preview.get("rag_fallback_used", False),
        "created_at": log.created_at.isoformat() if log.created_at else None,
        "replay": True,
    })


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
