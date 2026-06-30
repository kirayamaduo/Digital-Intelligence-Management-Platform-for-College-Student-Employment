"""采集执行器 — 单数据源「采集 → 自动清洗 → 质量评估 → 告警」的统一入口。

被两处复用：
- 管理端手动触发（datacollection.trigger_scrape）
- 定时调度器（scheduler.tick）按 frequency 自动采集

把原先散在 API 里的清洗钩子集中到这里，并补上数据质量告警：当一次采集的
失败率（清洗 errors + 抓取失败）或重复率过高时，向管理员推送站内通知。
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from sqlalchemy import delete, func

from ..models.models import CollectionTask, DataSource, OddsCollectedRecord, DwdJobPost, DwsLocationStats, DwsSourceDailyStats

# 质量告警阈值
ALERT_MIN_SAMPLE = 5       # 样本过小不告警，避免噪声
CLEAN_ERROR_RATE = 0.30    # 清洗错误率超过 30% 告警
DUP_RATE = 0.60            # 重复率超过 60% 告警（说明采集源在重复产出）

_JOB_TYPES = ("mock_job", "job", "real_job")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _local_stat_date():
    return (_now() + timedelta(hours=8)).date()


async def _auto_clean(db: AsyncSession, source_id: int) -> Optional[dict]:
    """清洗本次采集新增、未处理的 ODS 记录，返回清洗统计。"""
    from .cleaner import batch_clean_and_save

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
        try:
            data = json.loads(item.raw_content) if (item.raw_content or "").strip().startswith("{") else {"title": (item.raw_content or "")[:100]}
        except Exception:
            data = {"title": (item.raw_content or "")[:100]}
        data.setdefault("source_url", item.url or "")
        input_records.append(data)
        item.processed = True
    if not input_records:
        return None
    return await batch_clean_and_save(db, input_records)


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
    task = CollectionTask(source_id=source_id, status="running", started_at=_now())
    db.add(task)
    await db.commit()
    await db.refresh(task)
    task_id = task.id

    clean_stats: Optional[dict] = None
    alert: Optional[str] = None
    status = "running"
    records_found = 0
    records_inserted = 0
    try:
        scrape = await run_scraper(source, db)
        records_found = scrape.get("found", 0)
        records_inserted = scrape.get("inserted", 0)
        task.records_found = records_found
        task.records_inserted = records_inserted

        is_job = scrape.get("type") == "job" or source_scraper_type in _JOB_TYPES
        if is_job:
            clean_stats = await _auto_clean(db, source_id)

        status = "failed" if (scrape.get("blocked") or (scrape.get("error") and not scrape.get("inserted"))) else "success"
        task.status = status
        task.error_message = (scrape.get("error") or "")[:500]
        task.finished_at = _now()
        source.last_run_at = _now()
        await _refresh_dws(db, source_id, source_name, status, records_inserted)
        await db.commit()

        alert = await _maybe_alert(db, source_name, scrape, clean_stats)
    except Exception as exc:  # noqa: BLE001
        await db.rollback()
        status = "failed"
        failed_task = await db.get(CollectionTask, task_id)
        if failed_task is not None:
            failed_task.status = status
            failed_task.error_message = str(exc)[:500]
            failed_task.finished_at = _now()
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
            "errors": clean_stats.get("errors", 0),
        } if clean_stats else None,
        "alert": alert,
        "trigger": trigger,
    }
