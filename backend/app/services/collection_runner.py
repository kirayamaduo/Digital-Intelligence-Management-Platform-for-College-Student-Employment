"""Unified collection runner: collect -> auto-clean -> quality gate -> alert."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Optional

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.models import (
    CollectionTask,
    DataSource,
    DwdJobPost,
    DwsLocationStats,
    DwsSourceDailyStats,
    OddsCollectedRecord,
)

ALERT_MIN_SAMPLE = 5
CLEAN_ERROR_RATE = 0.30
DUP_RATE = 0.60

_JOB_TYPES = ("mock_job", "job", "real_job")
_COOLDOWN_AFTER_TIMEOUTS = 2
_COOLDOWN_HOURS = 6


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _source_config_with_failure(
    source_config: dict,
    *,
    status: str,
    network_profile: Optional[str],
    error_message: str,
    now: datetime,
    via_relay: bool = False,
) -> dict:
    cfg = dict(source_config or {})
    if status == "success":
        cfg.pop("consecutive_timeout_count", None)
        cfg.pop("cooldown_until", None)
        cfg.pop("last_failure_reason", None)
        cfg.pop("network_profile", None)  # 成功即代表当前可达，清掉上次失败留下的“不可达”旧标记
        cfg["last_fetch_via"] = "relay" if via_relay else "direct"
        return cfg
    if network_profile:
        # scraper.py 内部用的是精简短码 "unreachable"；对外持久化/展示这一层统一改成
        # "network_unreachable"，与创建数据源/重新检测时 anti_crawl_service 探测分类的命名一致，
        # 否则前端"网络不可达"徽标只在手动探测后短暂出现，定时调度失败不会触发。
        cfg["network_profile"] = "network_unreachable" if network_profile == "unreachable" else network_profile

    cfg["last_failure_reason"] = (error_message or "collection failed")[:300]
    if network_profile == "unreachable":
        count = int(cfg.get("consecutive_timeout_count") or 0) + 1
        cfg["consecutive_timeout_count"] = count
        if count >= _COOLDOWN_AFTER_TIMEOUTS:
            cfg["cooldown_until"] = (now + timedelta(hours=_COOLDOWN_HOURS)).isoformat()
    else:
        cfg.pop("consecutive_timeout_count", None)
        cfg.pop("cooldown_until", None)
    return cfg


def _local_stat_date():
    return (_now() + timedelta(hours=8)).date()


def _source_snapshot(source: DataSource) -> SimpleNamespace:
    """Detach source fields before scraper commits to avoid implicit async IO."""
    return SimpleNamespace(
        id=source.id,
        name=source.name,
        url=source.url,
        scraper_type=source.scraper_type,
        frequency=source.frequency,
        selector_config=dict(source.selector_config or {}),
        headers=dict(source.headers or {}),
        status=source.status,
        last_run_at=source.last_run_at,
        created_at=source.created_at,
    )


async def _auto_clean(db: AsyncSession, source_id: int) -> Optional[dict]:
    """Clean newly collected job-like ODS records for one source."""
    from .cleaner import batch_clean_and_save
    from .data_cleaning_router import job_payload

    raw_items = (
        await db.execute(
            select(OddsCollectedRecord)
            .where(
                OddsCollectedRecord.source_id == source_id,
                OddsCollectedRecord.processed == False,  # noqa: E712
            )
            .limit(200)
        )
    ).scalars().all()

    input_records: list[dict] = []
    for item in raw_items:
        data = job_payload(item)
        if not data:
            continue
        data["_ods_id"] = item.id
        data["_raw_preview"] = (item.raw_content or "")[:300]
        input_records.append(data)
        item.processed = True

    if not input_records:
        return None
    return await batch_clean_and_save(db, input_records)


async def _route_uncleaned_records(
    db: AsyncSession,
    *,
    source_id: int,
    task_id: int,
    source_name: str,
    scrape: dict,
    clean_stats: Optional[dict],
) -> None:
    """Route only collected-but-not-cleanable data to the cleaning task board."""
    from .data_cleaning_router import classify_raw_record, create_cleaning_task, samples_from_records

    raw_items = (
        await db.execute(
            select(OddsCollectedRecord)
            .where(
                OddsCollectedRecord.source_id == source_id,
                OddsCollectedRecord.processed == False,  # noqa: E712
            )
            .limit(50)
        )
    ).scalars().all()
    unknown_items = [item for item in raw_items if classify_raw_record(item) == "unknown"]
    if unknown_items:
        await create_cleaning_task(
            db,
            source_id=source_id,
            task_id=task_id,
            data_type="unknown",
            title=f"{source_name} unclassified collected records",
            reason="Collection succeeded, but these records did not match an existing job/article/knowledge cleaning route.",
            samples=samples_from_records(unknown_items),
            priority="high",
            recommended_workflow="agent_generate_cleaning_workflow",
        )

    failed_samples: list[dict] = []
    if clean_stats:
        failed_samples = [
            *(clean_stats.get("failed_samples") or []),
            *(clean_stats.get("rejected_samples") or []),
        ]
    if failed_samples:
        await create_cleaning_task(
            db,
            source_id=source_id,
            task_id=task_id,
            data_type="job",
            title=f"{source_name} auto cleaning failed records",
            reason="Collection succeeded, but some records failed automatic cleaning or quality gates. Admin and AI should create a new reusable cleaning strategy.",
            samples=failed_samples,
            priority="high",
            recommended_workflow="agent_generate_cleaning_workflow",
        )

    if clean_stats and clean_stats.get("total"):
        total = clean_stats.get("total") or 0
        errors = clean_stats.get("errors") or 0
        duplicates = clean_stats.get("duplicates_skipped") or 0
        if errors / max(total, 1) > CLEAN_ERROR_RATE or duplicates / max(total, 1) > DUP_RATE:
            await create_cleaning_task(
                db,
                source_id=source_id,
                task_id=task_id,
                data_type="job",
                title=f"{source_name} job cleaning quality review",
                reason=f"Automatic cleaning quality gate failed: errors {errors}/{total}, duplicates {duplicates}/{total}.",
                samples=failed_samples,
                priority="high",
                recommended_workflow="clean_internal_job_pipeline_agent",
            )


async def _maybe_alert(db: AsyncSession, source_name: str, scrape: dict, clean: Optional[dict]) -> Optional[str]:
    """Notify admins about collection or cleaning quality issues."""
    from .notification_service import notify_admins

    reason: Optional[str] = None
    if scrape.get("blocked"):
        reason = scrape.get("error") or "target site blocked collection"
    elif scrape.get("error") and not scrape.get("inserted"):
        reason = scrape.get("error")

    if reason is None and clean:
        total = clean.get("total", 0) or 0
        if total >= ALERT_MIN_SAMPLE:
            errors = clean.get("errors", 0) or 0
            dups = clean.get("duplicates_skipped", 0) or 0
            if errors / total > CLEAN_ERROR_RATE:
                reason = f"cleaning error rate is high ({errors}/{total})"
            elif dups / total > DUP_RATE:
                reason = f"duplicate rate is high ({dups}/{total})"

    if reason is None:
        return None

    await notify_admins(
        db,
        title=f"Data quality alert - {source_name}",
        content=f"Data source '{source_name}' needs attention: {reason}",
        ntype="crawl",
        link="/datacollection",
    )
    return reason


async def _refresh_dws(db: AsyncSession, source_id: int, source_name: str, status: str, inserted: int) -> None:
    """Update lightweight DWS aggregates after each collection run."""
    stat_date = _local_stat_date()
    row = (
        await db.execute(
            select(DwsSourceDailyStats).where(
                DwsSourceDailyStats.stat_date == stat_date,
                DwsSourceDailyStats.source_id == source_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        row = DwsSourceDailyStats(stat_date=stat_date, source_id=source_id, source_name=source_name)
        db.add(row)
    row.source_name = source_name
    row.success_count = (row.success_count or 0) + (1 if status == "success" else 0)
    row.fail_count = (row.fail_count or 0) + (1 if status != "success" else 0)
    row.new_records = (row.new_records or 0) + int(inserted or 0)

    city_rows = (
        await db.execute(
            select(DwdJobPost.city, func.count(DwdJobPost.id))
            .where(DwdJobPost.city != "")
            .group_by(DwdJobPost.city)
        )
    ).all()
    await db.execute(delete(DwsLocationStats).where(DwsLocationStats.stat_date == stat_date))
    for city, count in city_rows:
        db.add(DwsLocationStats(stat_date=stat_date, city=city or "unknown", job_count=int(count or 0)))


async def run_source_collection(db: AsyncSession, source: DataSource, *, trigger: str = "manual") -> dict:
    """Run one source collection and its downstream auto-cleaning workflow."""
    from ..collectors.scraper import run_scraper

    source_id = source.id
    source_name = source.name
    source_scraper_type = source.scraper_type
    source_config = dict(source.selector_config or {})
    scraper_source = _source_snapshot(source)

    task = CollectionTask(source_id=source_id, status="running", started_at=_now())
    db.add(task)
    await db.flush()
    task_id = task.id
    await db.commit()

    clean_stats: Optional[dict] = None
    alert: Optional[str] = None
    status = "running"
    records_found = 0
    records_inserted = 0
    try:
        scrape = await run_scraper(scraper_source, db)
        records_found = scrape.get("found", 0)
        records_inserted = scrape.get("inserted", 0)

        is_job = scrape.get("type") == "job" or source_scraper_type in _JOB_TYPES
        if is_job:
            clean_stats = await _auto_clean(db, source_id)

        status = "failed" if (scrape.get("blocked") or (scrape.get("error") and not scrape.get("inserted"))) else "success"
        finished_at = _now()
        error_message = (scrape.get("error") or "")[:500]
        next_source_config = _source_config_with_failure(
            source_config,
            status=status,
            network_profile=scrape.get("network_profile"),
            error_message=error_message,
            now=finished_at,
            via_relay=bool(scrape.get("via_relay")),
        )
        await db.execute(
            update(CollectionTask)
            .where(CollectionTask.id == task_id)
            .values(
                status=status,
                records_found=records_found,
                records_inserted=records_inserted,
                error_message=error_message,
                finished_at=finished_at,
            )
        )
        await db.execute(
            update(DataSource)
            .where(DataSource.id == source_id)
            .values(last_run_at=finished_at, selector_config=next_source_config)
        )
        await _route_uncleaned_records(
            db,
            source_id=source_id,
            task_id=task_id,
            source_name=source_name,
            scrape=scrape,
            clean_stats=clean_stats,
        )
        await _refresh_dws(db, source_id, source_name, status, records_inserted)
        await db.commit()

        alert = await _maybe_alert(db, source_name, scrape, clean_stats)
    except Exception as exc:  # noqa: BLE001
        await db.rollback()
        status = "failed"
        finished_at = _now()
        error_message = str(exc)[:500]
        next_source_config = _source_config_with_failure(
            source_config,
            status=status,
            network_profile=None,
            error_message=error_message,
            now=finished_at,
        )
        await db.execute(
            update(CollectionTask)
            .where(CollectionTask.id == task_id)
            .values(status=status, error_message=error_message, finished_at=finished_at)
        )
        await db.execute(
            update(DataSource)
            .where(DataSource.id == source_id)
            .values(last_run_at=finished_at, selector_config=next_source_config)
        )
        await db.commit()

    return {
        "task_id": task_id,
        "status": status,
        "records_found": records_found,
        "records_inserted": records_inserted,
        "auto_clean": {
            "total": clean_stats.get("total", 0),
            "cleaned": clean_stats.get("cleaned", 0),
            "duplicates_skipped": clean_stats.get("duplicates_skipped", 0),
            "rejected_non_job": clean_stats.get("rejected_non_job", 0),
            "errors": clean_stats.get("errors", 0),
            "quality_gate": clean_stats.get("quality_gate"),
        } if clean_stats else None,
        "alert": alert,
        "trigger": trigger,
    }
