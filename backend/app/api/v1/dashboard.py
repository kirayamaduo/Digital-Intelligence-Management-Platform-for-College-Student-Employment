"""Dashboard stats routes — /api/v1/dashboard"""

from datetime import date, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from ...db.database import get_db
from ...models.models import (
    User,
    DwdJobPost,
    DwdCareerArticles,
    ChatMessage,
    ModerationRecord,
    Agent,
    DataSource,
    DwsSourceDailyStats,
    DwsLocationStats,
)
from ...schemas.schemas import DashboardStats, CollectionTrend, LocationStat, ApiResponse
from ...core.security import require_admin

router = APIRouter(prefix="/api/v1/dashboard", tags=["仪表盘"])


@router.get("/stats", response_model=ApiResponse)
async def get_dashboard_stats(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """获取仪表盘统计数据"""
    total_users_result = await db.execute(select(func.count(User.id)))
    total_users = total_users_result.scalar()

    total_jobs_result = await db.execute(select(func.count(DwdJobPost.id)))
    total_jobs = total_jobs_result.scalar()

    total_articles_result = await db.execute(select(func.count(DwdCareerArticles.id)))
    total_articles = total_articles_result.scalar()

    total_chat_messages_result = await db.execute(select(func.count(ChatMessage.id)))
    total_chat_messages = total_chat_messages_result.scalar()

    pending_moderation_result = await db.execute(
        select(func.count(ModerationRecord.id)).where(ModerationRecord.reviewed == False)
    )
    pending_moderation = pending_moderation_result.scalar()

    total_agents_result = await db.execute(select(func.count(Agent.id)))
    total_agents = total_agents_result.scalar()

    active_collections_result = await db.execute(
        select(func.count(DataSource.id)).where(DataSource.status == "active")
    )
    active_collections = active_collections_result.scalar()

    data = DashboardStats(
        total_users=total_users or 0,
        active_users_today=0,
        total_jobs=total_jobs or 0,
        total_articles=total_articles or 0,
        total_chat_messages=total_chat_messages or 0,
        pending_moderation=pending_moderation or 0,
        total_agents=total_agents or 0,
        active_collections=active_collections or 0,
    )
    return ApiResponse(data=data.model_dump())


@router.get("/collection-trend", response_model=ApiResponse)
async def get_collection_trend(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """获取近30天数据采集趋势"""
    thirty_days_ago = date.today() - timedelta(days=30)

    result = await db.execute(
        select(DwsSourceDailyStats)
        .where(DwsSourceDailyStats.stat_date >= thirty_days_ago)
        .order_by(DwsSourceDailyStats.stat_date.asc())
    )
    rows = result.scalars().all()

    trend = [
        CollectionTrend(
            date=str(row.stat_date),
            success=row.success_count or 0,
            fail=row.fail_count or 0,
        )
        for row in rows
    ]
    return ApiResponse(data=[t.model_dump() for t in trend])


@router.get("/location-stats", response_model=ApiResponse)
async def get_location_stats(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """获取地域分布统计"""
    result = await db.execute(
        select(DwsLocationStats)
        .order_by(DwsLocationStats.job_count.desc())
    )
    rows = result.scalars().all()

    stats = [
        LocationStat(
            city=row.city,
            count=row.job_count or 0,
            longitude=row.longitude,
            latitude=row.latitude,
        )
        for row in rows
    ]
    return ApiResponse(data=[s.model_dump() for s in stats])
