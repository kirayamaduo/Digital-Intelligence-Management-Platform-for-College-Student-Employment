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
    OddsCollectedRecord,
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


@router.get("/warehouse", response_model=ApiResponse)
async def get_warehouse_overview(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """数据仓库分层总览：ODS（原始）→ DWD（明细）→ DWS（汇总）的规模与分布指标。"""

    # ---------- ODS 层 ----------
    ods_total = await db.scalar(select(func.count(OddsCollectedRecord.id))) or 0
    ods_processed = await db.scalar(
        select(func.count(OddsCollectedRecord.id)).where(OddsCollectedRecord.processed == True)  # noqa: E712
    ) or 0

    # ---------- DWD 层 ----------
    dwd_jobs = await db.scalar(select(func.count(DwdJobPost.id))) or 0
    dwd_articles = await db.scalar(select(func.count(DwdCareerArticles.id))) or 0

    city_rows = (await db.execute(
        select(DwdJobPost.city, func.count(DwdJobPost.id))
        .where(DwdJobPost.city != "")
        .group_by(DwdJobPost.city)
        .order_by(func.count(DwdJobPost.id).desc())
        .limit(10)
    )).all()
    city_dist = [{"name": c or "未知", "value": n} for c, n in city_rows]

    cat_rows = (await db.execute(
        select(DwdJobPost.category, func.count(DwdJobPost.id))
        .group_by(DwdJobPost.category)
        .order_by(func.count(DwdJobPost.id).desc())
    )).all()
    category_dist = [{"name": c or "未分类", "value": n} for c, n in cat_rows]

    edu_rows = (await db.execute(
        select(DwdJobPost.education, func.count(DwdJobPost.id))
        .group_by(DwdJobPost.education)
        .order_by(func.count(DwdJobPost.id).desc())
    )).all()
    education_dist = [{"name": e or "不限", "value": n} for e, n in edu_rows]

    # 薪资分桶（按 salary_min，单位 K）
    buckets = [(0, 5, "5K以下"), (5, 10, "5-10K"), (10, 15, "10-15K"), (15, 20, "15-20K"), (20, 9999, "20K以上")]
    salary_dist = []
    for lo, hi, label in buckets:
        cnt = await db.scalar(
            select(func.count(DwdJobPost.id)).where(
                DwdJobPost.salary_min != None,  # noqa: E711
                DwdJobPost.salary_min >= lo,
                DwdJobPost.salary_min < hi,
            )
        ) or 0
        salary_dist.append({"name": label, "value": cnt})

    # ---------- DWS 层 ----------
    fourteen_days_ago = date.today() - timedelta(days=14)
    daily_rows = (await db.execute(
        select(
            DwsSourceDailyStats.stat_date,
            func.sum(DwsSourceDailyStats.new_records),
            func.sum(DwsSourceDailyStats.success_count),
            func.sum(DwsSourceDailyStats.fail_count),
        )
        .where(DwsSourceDailyStats.stat_date >= fourteen_days_ago)
        .group_by(DwsSourceDailyStats.stat_date)
        .order_by(DwsSourceDailyStats.stat_date.asc())
    )).all()
    daily_trend = [
        {"date": str(d), "new_records": int(nr or 0), "success": int(sc or 0), "fail": int(fc or 0)}
        for d, nr, sc, fc in daily_rows
    ]

    loc_rows = (await db.execute(
        select(DwsLocationStats.city, func.sum(DwsLocationStats.job_count))
        .group_by(DwsLocationStats.city)
        .order_by(func.sum(DwsLocationStats.job_count).desc())
        .limit(10)
    )).all()
    location_dist = [{"name": c or "未知", "value": int(n or 0)} for c, n in loc_rows]

    return ApiResponse(data={
        "ods": {
            "total": ods_total,
            "processed": ods_processed,
            "unprocessed": max(0, ods_total - ods_processed),
        },
        "dwd": {
            "jobs": dwd_jobs,
            "articles": dwd_articles,
            "city_dist": city_dist,
            "category_dist": category_dist,
            "education_dist": education_dist,
            "salary_dist": salary_dist,
        },
        "dws": {
            "daily_trend": daily_trend,
            "location_dist": location_dist,
        },
    })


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
