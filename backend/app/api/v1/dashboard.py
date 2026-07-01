"""Dashboard stats routes — /api/v1/dashboard"""

import re
from datetime import date, datetime, timedelta, timezone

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
    CollectionTask,
    DwsSourceDailyStats,
    OddsCollectedRecord,
    LoginLog,
    VectorRecord,
    KnowledgeChunk,
    KnowledgeVector,
)
from ...schemas.schemas import DashboardStats, CollectionTrend, LocationStat, ApiResponse
from ...core.security import require_admin

router = APIRouter(prefix="/api/v1/dashboard", tags=["仪表盘"])


def _project_vector(vector: list[float] | None, seed: int) -> tuple[float, float]:
    values = vector or []
    if not values:
        return 0.0, 0.0
    x = 0.0
    y = 0.0
    for i, value in enumerate(values[:256]):
        weight_x = ((i * 37 + seed * 17) % 23 - 11) / 11
        weight_y = ((i * 53 + seed * 19) % 29 - 14) / 14
        x += float(value or 0) * weight_x
        y += float(value or 0) * weight_y
    return round(x, 4), round(y, 4)


def _local_today() -> date:
    return (datetime.now(timezone.utc) + timedelta(hours=8)).date()


def _local_day_start_utc() -> datetime:
    local_midnight = datetime.combine(_local_today(), datetime.min.time())
    return local_midnight.replace(tzinfo=timezone.utc) - timedelta(hours=8)


def _task_local_date(value: datetime | None) -> date | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return (value + timedelta(hours=8)).date()


async def _collection_task_daily_stats(
    db: AsyncSession,
    start_date: date,
    end_date: date,
) -> dict[date, dict[str, int]]:
    start_utc = datetime.combine(start_date, datetime.min.time()).replace(tzinfo=timezone.utc) - timedelta(hours=8)
    rows = (
        await db.execute(
            select(CollectionTask).where(CollectionTask.started_at >= start_utc)
        )
    ).scalars().all()
    by_date: dict[date, dict[str, int]] = {}
    for task in rows:
        task_date = _task_local_date(task.started_at or task.created_at)
        if task_date is None or task_date < start_date or task_date > end_date:
            continue
        item = by_date.setdefault(task_date, {"success": 0, "fail": 0, "new_records": 0})
        if task.status == "success":
            item["success"] += 1
        elif task.status in {"failed", "error"}:
            item["fail"] += 1
        item["new_records"] += int(task.records_inserted or 0)
    return by_date


def _clean_dim(value: str | None, fallback: str = "未知") -> str:
    text = (value or "").strip()
    if not text or "?" in text or "�" in text:
        return fallback
    return text


_ASCII_LETTER_RE = re.compile(r"[A-Za-z]")


def _looks_like_foreign_address(text: str) -> bool:
    """部分国际招聘站点源（如 Python.org Jobs）的原始 location 从未做过中文城市
    映射，形如 "Durham, North Carolina, USA" / "REMOTE, REMOTE" / "Full-time"——
    真实中国城市名不含拉丁字母，这里用启发式识别并当噪声处理，不进城市榜单/地图。
    """
    return bool(_ASCII_LETTER_RE.search(text))


def _normalize_city(value: str | None) -> str:
    text = _clean_dim(value, "未知")
    if _looks_like_foreign_address(text):
        return "未知"
    for suffix in ("市", "省"):
        if text.endswith(suffix) and len(text) > 2:
            text = text[:-1]
    if text in {"未填写", "不限", "未知"}:
        return "未知"
    return text


def _normalize_category(value: str | None) -> str:
    text = _clean_dim(value, "其他")
    mapping = {
        "前端开发": "前端",
        "后端开发": "后端",
        "人工智能": "算法",
        "数据分析": "数据",
    }
    return mapping.get(text, text or "其他")


def _normalize_education(value: str | None) -> str:
    text = _clean_dim(value, "不限")
    if text in {"不要求", "学历不限", "不限", "无要求"}:
        return "不限"
    if "本科" in text:
        return "本科"
    if "大专" in text or "专科" in text:
        return "大专"
    if "硕士" in text or "研究生" in text:
        return "硕士"
    if "博士" in text:
        return "博士"
    return text


def _aggregate_dimension(
    rows, normalizer, fallback: str, limit: int | None = None, exclude: set[str] | None = None
) -> list[dict]:
    bucket: dict[str, int] = {}
    for value, count in rows:
        name = normalizer(value) if normalizer else _clean_dim(value, fallback)
        bucket[name] = bucket.get(name, 0) + int(count or 0)
    if exclude:
        # 城市等地理维度里的“未知”不是一个真实地点，留在榜单/地图里只是噪声，
        # 挤占真实城市的展示位——这里从可视化聚合里剔除，但不影响 DWD 明细数据本身。
        for name in exclude:
            bucket.pop(name, None)
    items = [{"name": name, "value": value} for name, value in bucket.items()]
    items.sort(key=lambda item: item["value"], reverse=True)
    return items[:limit] if limit else items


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

    active_users_today = await db.scalar(
        select(func.count(func.distinct(LoginLog.user_id))).where(LoginLog.login_time >= _local_day_start_utc())
    ) or 0

    data = DashboardStats(
        total_users=total_users or 0,
        active_users_today=active_users_today,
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
    today = _local_today()
    thirty_days_ago = today - timedelta(days=29)

    result = await db.execute(
        select(DwsSourceDailyStats)
        .where(DwsSourceDailyStats.stat_date >= thirty_days_ago)
        .order_by(DwsSourceDailyStats.stat_date.asc())
    )
    rows = result.scalars().all()

    by_date = {}
    for row in rows:
        item = by_date.setdefault(row.stat_date, {"success": 0, "fail": 0})
        item["success"] += row.success_count or 0
        item["fail"] += row.fail_count or 0
    task_by_date = await _collection_task_daily_stats(db, thirty_days_ago, today)
    trend = [
        CollectionTrend(
            date=str(thirty_days_ago + timedelta(days=i)),
            success=(task_by_date.get(thirty_days_ago + timedelta(days=i)) or by_date.get(thirty_days_ago + timedelta(days=i), {})).get("success", 0),
            fail=(task_by_date.get(thirty_days_ago + timedelta(days=i)) or by_date.get(thirty_days_ago + timedelta(days=i), {})).get("fail", 0),
        )
        for i in range(30)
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
        .group_by(DwdJobPost.city)
        .order_by(func.count(DwdJobPost.id).desc())
    )).all()
    city_dist = _aggregate_dimension(city_rows, _normalize_city, "未知", 10, exclude={"未知"})

    cat_rows = (await db.execute(
        select(DwdJobPost.category, func.count(DwdJobPost.id))
        .group_by(DwdJobPost.category)
        .order_by(func.count(DwdJobPost.id).desc())
    )).all()
    category_dist = _aggregate_dimension(cat_rows, _normalize_category, "其他")

    edu_rows = (await db.execute(
        select(DwdJobPost.education, func.count(DwdJobPost.id))
        .group_by(DwdJobPost.education)
        .order_by(func.count(DwdJobPost.id).desc())
    )).all()
    education_dist = _aggregate_dimension(edu_rows, _normalize_education, "不限")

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
    today = _local_today()
    fourteen_days_ago = today - timedelta(days=13)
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
    daily_by_date = {
        d: {"new_records": int(nr or 0), "success": int(sc or 0), "fail": int(fc or 0)}
        for d, nr, sc, fc in daily_rows
    }
    task_daily_by_date = await _collection_task_daily_stats(db, fourteen_days_ago, today)
    daily_trend = [
        {
            "date": str(fourteen_days_ago + timedelta(days=i)),
            "new_records": (task_daily_by_date.get(fourteen_days_ago + timedelta(days=i)) or daily_by_date.get(fourteen_days_ago + timedelta(days=i), {})).get("new_records", 0),
            "success": (task_daily_by_date.get(fourteen_days_ago + timedelta(days=i)) or daily_by_date.get(fourteen_days_ago + timedelta(days=i), {})).get("success", 0),
            "fail": (task_daily_by_date.get(fourteen_days_ago + timedelta(days=i)) or daily_by_date.get(fourteen_days_ago + timedelta(days=i), {})).get("fail", 0),
        }
        for i in range(14)
    ]

    location_dist = city_dist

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
    rows = (await db.execute(
        select(DwdJobPost.city, func.count(DwdJobPost.id))
        .group_by(DwdJobPost.city)
        .order_by(func.count(DwdJobPost.id).desc())
    )).all()
    stats = [
        LocationStat(city=item["name"], count=item["value"], longitude=None, latitude=None)
        for item in _aggregate_dimension(rows, _normalize_city, "未知", 20, exclude={"未知"})
    ]
    return ApiResponse(data=[s.model_dump() for s in stats])


@router.get("/vector-cloud", response_model=ApiResponse)
async def get_vector_cloud(
    limit: int = 240,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """Sample vectors for a lightweight 2D scatter visualization."""
    safe_limit = max(20, min(limit, 500))
    vector_rows = (
        await db.execute(
            select(VectorRecord)
            .where(VectorRecord.dim > 0)
            .order_by(VectorRecord.updated_at.desc(), VectorRecord.id.desc())
            .limit(safe_limit)
        )
    ).scalars().all()
    knowledge_rows = (
        await db.execute(
            select(KnowledgeVector, KnowledgeChunk)
            .join(KnowledgeChunk, KnowledgeChunk.id == KnowledgeVector.chunk_id)
            .where(KnowledgeVector.dim > 0)
            .order_by(KnowledgeVector.updated_at.desc(), KnowledgeVector.id.desc())
            .limit(safe_limit)
        )
    ).all()

    points = []
    for rec in vector_rows:
        x, y = _project_vector(rec.vector, rec.id)
        points.append({
            "x": x,
            "y": y,
            "kind": rec.ref_type or "vector",
            "label": f"{rec.ref_type} #{rec.ref_id}",
            "dim": rec.dim or 0,
            "source": "vector_db",
        })
    for kv, chunk in knowledge_rows:
        x, y = _project_vector(kv.vector, kv.id + 1009)
        points.append({
            "x": x,
            "y": y,
            "kind": f"kb:{chunk.source_type or 'chunk'}",
            "label": chunk.title or f"知识切片 #{chunk.id}",
            "dim": kv.dim or 0,
            "source": "knowledge",
        })

    by_kind: dict[str, int] = {}
    sample = points[: safe_limit * 2]
    for point in sample:
        by_kind[point["kind"]] = by_kind.get(point["kind"], 0) + 1

    return ApiResponse(data={
        "points": sample,
        "summary": {
            "points": len(sample),
            "by_kind": [
                {"kind": kind, "count": count}
                for kind, count in sorted(by_kind.items(), key=lambda item: item[1], reverse=True)
            ],
        },
    })
