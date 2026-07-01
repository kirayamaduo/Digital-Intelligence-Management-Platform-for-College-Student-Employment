"""采集执行器 — 单数据源「采集 → 自动清洗 → 质量评估 → 告警」的统一入口。

被两处复用：
- 管理端手动触发（datacollection.trigger_scrape）
- 定时调度器（scheduler.tick）按 frequency 自动采集

把原先散在 API 里的清洗钩子集中到这里，并补上数据质量告警：当一次采集的
失败率（清洗 errors + 抓取失败）或重复率过高时，向管理员推送站内通知。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from sqlalchemy import delete, func

from ..models.models import CollectionTask, DataSource, OddsCollectedRecord, DwdJobPost, DwsLocationStats, DwsSourceDailyStats

# 质量告警阈值
ALERT_MIN_SAMPLE = 5       # 样本过小不告警，避免噪声
CLEAN_ERROR_RATE = 0.30    # 清洗错误率超过 30% 告警
DUP_RATE = 0.60            # 重复率超过 60% 告警（说明采集源在重复产出）

_JOB_TYPES = ("mock_job", "job", "real_job")

# 网络冷却：只有「排除代理重试后依然网络不可达」的数据源才会被冷却跳过轮询，
# 避免误伤 HTTP 层反爬（已有 AI 生成配方在跟进）或临时慢的源。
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
) -> dict:
    cfg = dict(source_config or {})
    if network_profile:
        cfg["network_profile"] = network_profile
    if status == "success":
        cfg.pop("consecutive_timeout_count", None)
        cfg.pop("cooldown_until", None)
        cfg.pop("last_failure_reason", None)
        return cfg

    cfg["last_failure_reason"] = (error_message or "采集失败")[:300]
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
    """Return a plain object for scraper use.

    Scrapers may commit while running. Keeping an ORM DataSource instance alive
    across those commits is fragile under AsyncSession because later attribute
    access can attempt implicit IO and raise greenlet_spawn errors.
    """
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
    """清洗本次采集新增、未处理的 ODS 记录，返回清洗统计。"""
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
            title=f"{source_name} 未识别数据清洗策略",
            reason="采集成功但未匹配现有岗位/资讯/知识库清洗链路，需要管理员与 AI 生成新策略。",
            samples=samples_from_records(unknown_items),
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
                title=f"{source_name} 岗位清洗质量复核",
                reason=f"自动清洗质量门禁未通过：错误 {errors}/{total}，重复 {duplicates}/{total}。",
                samples=[],
                priority="high",
                recommended_workflow="clean_internal_job_pipeline_agent",
            )

    if scrape.get("error") and not scrape.get("inserted"):
        data_type = "crawl" if scrape.get("blocked") else (scrape.get("type") or "unknown")
        await create_cleaning_task(
            db,
            source_id=source_id,
            task_id=task_id,
            data_type=data_type,
            title=f"{source_name} 数据策略待制定",
            reason=(scrape.get("error") or "未匹配现有自动入库链路，需要调整采集或清洗策略。")[:500],
            samples=[],
            priority="high",
            recommended_workflow="agent_generate_collection_workflow",
        )


async def _maybe_alert(db: AsyncSession, source_name: str, scrape: dict, clean: Optional[dict]) -> Optional[str]:
    """根据采集/清洗结果评估数据质量，必要时通知管理员。返回告警文案（无则 None）。"""
    from .notification_service import notify_admins

    reason: Optional[str] = None

    # 1) 抓取被反爬拦截或直接失败
    if scrape.get("blocked"):
        reason = scrape.get("error") or "目标站点疑似反爬，未采集到数据"
    elif scrape.get("error") and not scrape.get("inserted"):
        reason = scrape.get("error")

    # 2) 清洗质量
    if reason is None and clean:
        total = clean.get("total", 0) or 0
        if total >= ALERT_MIN_SAMPLE:
            errors = clean.get("errors", 0) or 0
            dups = clean.get("duplicates_skipped", 0) or 0
            if errors / total > CLEAN_ERROR_RATE:
                reason = f"清洗错误率偏高（{errors}/{total}），疑似源页面结构变化"
            elif dups / total > DUP_RATE:
                reason = f"重复率偏高（{dups}/{total}），采集源可能重复产出"

    if reason is None:
        return None

    await notify_admins(
        db,
        title=f"数据质量告警 · {source_name}",
        content=f"数据源「{source_name}」采集质量异常：{reason}",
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
        db.add(DwsLocationStats(stat_date=stat_date, city=city or "未知", job_count=int(count or 0)))


async def run_source_collection(db: AsyncSession, source: DataSource, *, trigger: str = "manual") -> dict:
    """执行一次数据源采集，落任务记录、自动清洗、质量告警；返回结果摘要。"""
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
        } if clean_stats else None,
        "alert": alert,
        "trigger": trigger,
    }
