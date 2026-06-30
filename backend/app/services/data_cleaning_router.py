"""Route collected records into automatic cleaning or manual strategy tasks."""

from __future__ import annotations

import json
from typing import Iterable

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.models import CleaningTask, OddsCollectedRecord


JOB_KEYS = ("company", "salary_text", "salary", "education", "experience")


def parse_raw_json(raw: str | None) -> dict:
    text = (raw or "").strip()
    if not text.startswith("{"):
        return {}
    try:
        data = json.loads(text)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def classify_raw_record(record: OddsCollectedRecord) -> str:
    raw = (record.raw_content or "").strip()
    data = parse_raw_json(raw)
    if data and any(data.get(key) for key in JOB_KEYS):
        return "job"
    if raw.startswith("Title:") and "\nURL:" in raw:
        return "article"
    return "unknown"


def job_payload(record: OddsCollectedRecord) -> dict | None:
    data = parse_raw_json(record.raw_content)
    if not any(data.get(key) for key in JOB_KEYS):
        return None
    data.setdefault("source_url", record.url or "")
    return data


def samples_from_records(records: Iterable[OddsCollectedRecord], limit: int = 5) -> list[dict]:
    samples: list[dict] = []
    for record in records:
        samples.append(
            {
                "id": record.id,
                "url": record.url or "",
                "preview": (record.raw_content or "")[:300],
            }
        )
        if len(samples) >= limit:
            break
    return samples


async def create_cleaning_task(
    db: AsyncSession,
    *,
    source_id: int | None,
    task_id: int | None,
    data_type: str,
    title: str,
    reason: str,
    samples: list[dict],
    priority: str = "normal",
    recommended_workflow: str = "",
) -> CleaningTask:
    existing = (
        await db.execute(
            select(CleaningTask)
            .where(
                CleaningTask.status.in_(["pending", "planning"]),
                CleaningTask.source_id == source_id,
                CleaningTask.data_type == data_type,
                CleaningTask.reason == reason,
            )
            .order_by(desc(CleaningTask.created_at))
            .limit(1)
        )
    ).scalar_one_or_none()
    if existing:
        existing.task_id = task_id or existing.task_id
        existing.sample_count = max(existing.sample_count or 0, len(samples))
        existing.samples = samples or existing.samples
        existing.priority = priority
        existing.recommended_workflow = recommended_workflow or existing.recommended_workflow
        return existing

    item = CleaningTask(
        source_id=source_id,
        task_id=task_id,
        data_type=data_type,
        title=title,
        reason=reason,
        status="pending",
        priority=priority,
        sample_count=len(samples),
        samples=samples,
        recommended_workflow=recommended_workflow,
    )
    db.add(item)
    return item
