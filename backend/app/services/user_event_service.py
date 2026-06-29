"""User event collection and persona-loop processing."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Iterable

from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..ai import vector_store
from ..models.models import User, UserEvent, WorkflowDefinition, WorkflowRun
from ..workflows.persona_matrix.service import (
    load_user_persona_tags,
    run_persona_workflow,
    save_user_persona,
)

PERSONA_EVENT_THRESHOLD = 5
PERSONA_BATCH_LIMIT = 30
PERSONA_WORKFLOW_CODE = "career_persona_matrix_v1"

EVENT_TO_DATA_TYPE = {
    "chat_message": "chat_log",
    "agent_talk": "chat_log",
    "profile_update": "chat_log",
    "resume_upload": "resume_text",
    "search_query": "search_query",
    "data_query": "search_query",
    "job_search": "search_query",
    "article_search": "search_query",
    "job_view": "action_log",
    "article_view": "action_log",
    "job_favorite": "action_log",
    "job_apply_click": "action_log",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _jsonable(value: dict[str, Any] | None) -> dict[str, Any]:
    if not value:
        return {}
    try:
        json.dumps(value, ensure_ascii=False)
        return value
    except TypeError:
        return {key: str(item) for key, item in value.items()}


def _event_to_workflow_input(event: UserEvent) -> tuple[str, str]:
    data_type = EVENT_TO_DATA_TYPE.get(event.event_type, "chat_log")
    metadata = event.metadata_json if isinstance(event.metadata_json, dict) else {}
    content = event.content or ""

    if data_type == "action_log":
        action = metadata.get("action") or event.event_type
        title = metadata.get("title") or metadata.get("keyword") or ""
        content = f"{action}: {title} {content}".strip()
    return data_type, content


async def record_user_event(
    db: AsyncSession,
    *,
    user_id: int,
    event_type: str,
    content: str = "",
    source: str = "api",
    source_id: str | int = "",
    metadata: dict[str, Any] | None = None,
    auto_process: bool = True,
    immediate: bool = False,
    commit: bool = False,
) -> UserEvent:
    """Write one user event and optionally process pending events.

    Callers that already control a transaction can keep ``commit=False``.  If
    ``auto_process`` is enabled, the service flushes the event first so the
    pending counter can see it.
    """
    event = UserEvent(
        user_id=user_id,
        event_type=event_type,
        content=(content or "")[:6000],
        source=source,
        source_id=str(source_id or ""),
        metadata_json=_jsonable(metadata),
    )
    db.add(event)
    await db.flush()

    if (event.metadata_json or {}).get("rag_candidate"):
        try:
            from .knowledge_index_service import index_document, event_text
            await index_document(
                db,
                source_type="user_event",
                source_id=event.id,
                title=f"用户事件 {event.event_type}",
                text=event_text(event),
                source_url=(event.metadata_json or {}).get("url", ""),
                metadata={
                    **(event.metadata_json or {}),
                    "event_type": event.event_type,
                    "user_id": event.user_id,
                    "source": event.source,
                },
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[knowledge-index] user_event skip: {exc}")

    if auto_process:
        pending_count = await db.scalar(
            select(func.count(UserEvent.id)).where(
                UserEvent.user_id == user_id,
                UserEvent.processed == False,  # noqa: E712
            )
        )
        if immediate or (pending_count or 0) >= PERSONA_EVENT_THRESHOLD:
            await process_user_events(db, user_id=user_id)

    if commit:
        await db.commit()
    return event


async def process_user_events(
    db: AsyncSession,
    *,
    user_id: int,
    limit: int = PERSONA_BATCH_LIMIT,
) -> dict[str, Any]:
    """Aggregate pending user events into the persona workflow."""
    events = (
        await db.execute(
            select(UserEvent)
            .where(
                UserEvent.user_id == user_id,
                UserEvent.processed == False,  # noqa: E712
            )
            .order_by(UserEvent.created_at.asc(), UserEvent.id.asc())
            .limit(limit)
        )
    ).scalars().all()
    if not events:
        return {"processed": 0, "summary": "no pending events"}

    current_tags = await load_user_persona_tags(db, user_id)
    latest_result: dict[str, Any] | None = None
    processed_events: list[UserEvent] = []
    started_at = _now()
    workflow = await db.scalar(select(WorkflowDefinition).where(WorkflowDefinition.code == PERSONA_WORKFLOW_CODE))
    run_input = {
        "event_ids": [event.id for event in events],
        "event_types": [event.event_type for event in events],
        "limit": limit,
    }

    try:
        branch_summaries: list[dict[str, Any]] = []
        for data_type in ("resume_text", "chat_log", "search_query", "action_log"):
            selected = [event for event in events if _event_to_workflow_input(event)[0] == data_type]
            if not selected:
                continue
            raw_content = "\n".join(
                f"[{event.event_type}] {_event_to_workflow_input(event)[1]}"
                for event in selected
                if _event_to_workflow_input(event)[1]
            )
            if not raw_content.strip():
                continue
            latest_result = await run_persona_workflow(
                data_type=data_type,
                raw_content=raw_content,
                timestamp=(selected[-1].created_at or _now()).isoformat(),
                current_persona=current_tags,
            )
            current_tags = latest_result.get("updated_tags", current_tags)
            processed_events.extend(selected)
            branch_summaries.append({
                "data_type": data_type,
                "event_count": len(selected),
                "tag_count": latest_result.get("final_persona", {}).get("meta", {}).get("tag_count", 0),
                "confidence": latest_result.get("final_persona", {}).get("meta", {}).get("average_confidence", 0),
            })

        if latest_result and latest_result.get("final_persona"):
            await save_user_persona(
                db,
                user_id,
                latest_result["final_persona"],
                latest_result.get("updated_tags", current_tags),
            )
            user = await db.get(User, user_id)
            if user:
                await vector_store.upsert(
                    db,
                    "user",
                    user_id,
                    vector_store.user_profile_text(user),
                    commit=False,
                )

        processed_at = _now()
        for event in processed_events or events:
            event.processed = True
            event.processed_at = processed_at
            event.process_error = ""
        summary = {
            "workflow_code": PERSONA_WORKFLOW_CODE,
            "trigger_mode": "event_sink",
            "event_count": len(processed_events or events),
            "branch_count": len(branch_summaries),
            "tag_count": latest_result.get("final_persona", {}).get("meta", {}).get("tag_count", 0) if latest_result else 0,
            "average_confidence": latest_result.get("final_persona", {}).get("meta", {}).get("average_confidence", 0) if latest_result else 0,
        }
        run: WorkflowRun | None = None
        if workflow:
            run = WorkflowRun(
                workflow_id=workflow.id,
                user_id=user_id,
                trigger_mode="event_sink",
                input_payload=run_input,
                status="success",
                output_payload={
                    "processed": len(processed_events or events),
                    "workflow": "career_persona_matrix",
                    "branches": branch_summaries,
                    "final_persona_meta": latest_result.get("final_persona", {}).get("meta", {}) if latest_result else {},
                },
                admin_summary=summary,
                started_at=started_at,
                finished_at=processed_at,
            )
            db.add(run)
            await db.flush()
        await db.commit()
        return {
            "processed": len(processed_events or events),
            "workflow": "career_persona_matrix",
            "summary": "persona updated",
            "run_id": run.id if run else None,
        }
    except Exception as exc:  # noqa: BLE001
        for event in events:
            event.process_error = str(exc)[:500]
        run: WorkflowRun | None = None
        if workflow:
            finished_at = _now()
            run = WorkflowRun(
                workflow_id=workflow.id,
                user_id=user_id,
                trigger_mode="event_sink",
                input_payload=run_input,
                status="failed",
                output_payload={
                    "processed": 0,
                    "error": str(exc)[:500],
                    "event_ids": [event.id for event in events],
                },
                admin_summary={
                    "workflow_code": PERSONA_WORKFLOW_CODE,
                    "trigger_mode": "event_sink",
                    "event_count": len(events),
                    "branch_count": 0,
                },
                error_message=str(exc)[:1000],
                started_at=started_at,
                finished_at=finished_at,
            )
            db.add(run)
            await db.flush()
        await db.commit()
        return {"processed": 0, "error": str(exc)[:500], "run_id": run.id if run else None}


async def process_due_user_events(session_factory, *, limit_users: int = 20) -> dict[str, Any]:
    """Process pending events for users. Intended for the background worker."""
    async with session_factory() as db:
        user_ids = (
            await db.execute(
                select(distinct(UserEvent.user_id))
                .where(UserEvent.processed == False)  # noqa: E712
                .order_by(UserEvent.user_id.asc())
                .limit(limit_users)
            )
        ).scalars().all()

        results = []
        for user_id in user_ids:
            results.append(await process_user_events(db, user_id=int(user_id)))
        return {"users": len(user_ids), "results": results}


async def record_many(
    db: AsyncSession,
    *,
    user_id: int,
    events: Iterable[dict[str, Any]],
    auto_process: bool = True,
) -> None:
    for event in events:
        await record_user_event(db, user_id=user_id, auto_process=False, **event)
    if auto_process:
        await process_user_events(db, user_id=user_id)
