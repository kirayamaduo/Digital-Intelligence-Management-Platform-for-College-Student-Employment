"""数据采集定时调度器（APScheduler）。

设计为「单 tick 轮询」而非每源一个 cron 任务：调度器每隔 SCHEDULER_TICK_MINUTES
分钟跑一次 tick，遍历 active 数据源，按 frequency + last_run_at 判断是否到期，
到期则复用 collection_runner 执行采集。优点：

- 数据源增删改无需动态注册/注销任务，天然跟随 DB；
- 重启后凭 last_run_at 续跑，不会重复采集；
- 是否启用由运行期设置 scheduler_enabled 控制，管理端可一键开关。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select

from ..core import runtime_settings

_scheduler = None  # AsyncIOScheduler 单例
TICK_MINUTES = 10  # tick 间隔（分钟）
_tick_running = False
_last_tick_started_at: Optional[datetime] = None
_last_tick_finished_at: Optional[datetime] = None
_last_tick_result: Optional[dict] = None
_tick_progress: dict = {"current": 0, "total": 0, "current_source": "", "mode": ""}

# frequency → 最小间隔
_FREQUENCY_DELTA = {
    "hourly": timedelta(hours=1),
    "daily": timedelta(days=1),
    "weekly": timedelta(weeks=1),
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def is_enabled() -> bool:
    return bool(runtime_settings.get("scheduler_enabled", True))


def _as_aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def is_due(source, now: Optional[datetime] = None) -> bool:
    """按 frequency + last_run_at 判断数据源是否到期。manual 频率永不自动跑。"""
    now = now or _now()
    freq = (source.frequency or "daily").lower()
    if freq == "manual":
        return False
    delta = _FREQUENCY_DELTA.get(freq, timedelta(days=1))
    last = _as_aware(source.last_run_at)
    if last is None:
        return True
    return now - last >= delta


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return _as_aware(datetime.fromisoformat(value))
    except Exception:
        return None


def is_in_cooldown(source, now: Optional[datetime] = None) -> bool:
    """排除代理重试后依然「网络不可达」的数据源会短暂冷却，避免反复堵住自动轮询。

    只由 collection_runner._source_config_with_failure 在 network_profile == "unreachable"
    连续达到阈值时写入 cooldown_until；HTTP 层反爬（已有 AI 配方在跟进）不会进入冷却。
    """
    now = now or _now()
    cfg = source.selector_config or {}
    cooldown_until = _parse_dt(cfg.get("cooldown_until") if isinstance(cfg, dict) else None)
    return bool(cooldown_until and cooldown_until > now)


def next_due_at(source) -> Optional[str]:
    """估算下次到期时间（ISO 字符串）；manual 返回 None；冷却中的源返回冷却结束时间。"""
    cfg = source.selector_config or {}
    cooldown_until = _parse_dt(cfg.get("cooldown_until") if isinstance(cfg, dict) else None)
    if cooldown_until and cooldown_until > _now():
        return cooldown_until.isoformat()
    freq = (source.frequency or "daily").lower()
    if freq == "manual":
        return None
    delta = _FREQUENCY_DELTA.get(freq, timedelta(days=1))
    last = _as_aware(source.last_run_at)
    nxt = (last + delta) if last else _now()
    return nxt.isoformat()


async def tick(force: bool = False) -> dict:
    """一次调度轮询：跑所有到期的 active 数据源。"""
    global _tick_running, _last_tick_started_at, _last_tick_finished_at, _last_tick_result, _tick_progress
    if _tick_running:
        return {"ran": 0, "skipped": "already_running"}
    if not force and not is_enabled():
        return {"ran": 0, "skipped": "disabled"}

    from ..db.database import async_session_factory
    from ..models.models import DataSource
    from .collection_runner import run_source_collection

    _tick_running = True
    _last_tick_started_at = _now()
    _tick_progress = {"current": 0, "total": 0, "current_source": "", "mode": "all" if force else "due"}
    ran = 0
    try:
        async with async_session_factory() as db:
            sources = (
                await db.execute(select(DataSource).where(DataSource.status == "active"))
            ).scalars().all()
            now = _now()
            skipped_cooldown = 0
            due_sources = []
            for s in sources:
                if is_in_cooldown(s, now):
                    skipped_cooldown += 1
                    continue
                if force or is_due(s, now):
                    due_sources.append(s)
            due_ids = [s.id for s in due_sources]
            _tick_progress["total"] = len(due_ids)
            for index, source_id in enumerate(due_ids, start=1):
                try:
                    source = await db.get(DataSource, source_id)
                    if source is None:
                        continue
                    _tick_progress["current"] = index
                    _tick_progress["current_source"] = source.name
                    await run_source_collection(db, source, trigger="schedule")
                    ran += 1
                except Exception as exc:  # noqa: BLE001
                    print(f"[scheduler] source {source_id} run error: {exc}")
        if ran:
            print(f"[scheduler] tick 完成，自动采集 {ran} 个到期数据源")
        _last_tick_result = {"ran": ran, "skipped_cooldown": skipped_cooldown}
        return _last_tick_result
    finally:
        _tick_running = False
        _tick_progress["current_source"] = ""
        _last_tick_finished_at = _now()


def start() -> None:
    """启动调度器（在 FastAPI lifespan 中调用）。缺少 apscheduler 时优雅降级。"""
    global _scheduler
    if _scheduler is not None:
        return
    try:
        from apscheduler.schedulers.asyncio import AsyncIOScheduler
    except Exception as exc:  # noqa: BLE001
        print(f"⚠️ APScheduler 未安装，定时采集不可用：{exc}")
        return
    _scheduler = AsyncIOScheduler(timezone="UTC")
    _scheduler.add_job(
        tick,
        "interval",
        minutes=TICK_MINUTES,
        id="collection_tick",
        next_run_time=_now() + timedelta(seconds=30),  # 启动 30s 后先跑一次
        max_instances=1,
        coalesce=True,
    )
    _scheduler.start()
    print(f"✅ 采集调度器已启动（每 {TICK_MINUTES} 分钟轮询，当前{'启用' if is_enabled() else '停用'}）")


def shutdown() -> None:
    global _scheduler
    if _scheduler is not None:
        try:
            _scheduler.shutdown(wait=False)
        except Exception:
            pass
        _scheduler = None


def status() -> dict:
    return {
        "running": _scheduler is not None,
        "enabled": is_enabled(),
        "tick_minutes": TICK_MINUTES,
        "tick_running": _tick_running,
        "tick_progress": _tick_progress,
        "last_tick_started_at": _last_tick_started_at.isoformat() if _last_tick_started_at else None,
        "last_tick_finished_at": _last_tick_finished_at.isoformat() if _last_tick_finished_at else None,
        "last_tick_result": _last_tick_result,
    }
