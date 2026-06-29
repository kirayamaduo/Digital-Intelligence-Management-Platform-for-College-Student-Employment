"""Background worker for automatic knowledge vectorization."""
from __future__ import annotations

import asyncio

from ..services.knowledge_index_service import index_all_pending


async def knowledge_index_loop(session_factory, *, interval_seconds: int = 900) -> None:
    while True:
        try:
            async with session_factory() as db:
                result = await index_all_pending(db, limit_each=200)
                total = sum(result.values())
                if total:
                    print(f"[knowledge-index] indexed {total} chunks: {result}")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            print(f"[knowledge-index] worker error: {exc}")
        await asyncio.sleep(interval_seconds)

