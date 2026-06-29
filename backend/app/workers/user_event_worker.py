"""Background worker for the user-event to persona loop."""
from __future__ import annotations

import asyncio

from ..services.user_event_service import process_due_user_events


async def user_event_loop(session_factory, *, interval_seconds: int = 600) -> None:
    while True:
        try:
            result = await process_due_user_events(session_factory)
            if result.get("users"):
                print(f"[user-events] processed pending events for {result['users']} users")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            print(f"[user-events] worker error: {exc}")
        await asyncio.sleep(interval_seconds)

