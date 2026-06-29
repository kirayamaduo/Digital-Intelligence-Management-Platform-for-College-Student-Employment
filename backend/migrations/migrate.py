"""Small migration runner for the project database.

Usage:
    python -m migrations.migrate
"""
from __future__ import annotations

import importlib
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text

VERSION_DIR = Path(__file__).parent / "versions"


def _version_modules() -> list[str]:
    return [
        path.stem
        for path in sorted(VERSION_DIR.glob("*.py"))
        if not path.name.startswith("__")
    ]


def run_migrations(sync_conn) -> list[str]:
    sync_conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                revision VARCHAR(120) PRIMARY KEY,
                description VARCHAR(300) DEFAULT '',
                applied_at DATETIME NOT NULL
            )
            """
        )
    )
    applied = {
        row[0]
        for row in sync_conn.execute(text("SELECT revision FROM schema_migrations")).fetchall()
    }

    applied_now: list[str] = []
    for module_name in _version_modules():
        module = importlib.import_module(f"migrations.versions.{module_name}")
        revision = getattr(module, "REVISION", module_name)
        if revision in applied:
            continue
        module.upgrade(sync_conn)
        sync_conn.execute(
            text(
                """
                INSERT INTO schema_migrations (revision, description, applied_at)
                VALUES (:revision, :description, :applied_at)
                """
            ),
            {
                "revision": revision,
                "description": getattr(module, "DESCRIPTION", ""),
                "applied_at": datetime.now(timezone.utc),
            },
        )
        applied_now.append(revision)
    return applied_now


async def run_async_migrations(engine) -> list[str]:
    async with engine.begin() as conn:
        return await conn.run_sync(run_migrations)


async def main() -> None:
    from app.db.database import engine

    applied = await run_async_migrations(engine)
    if applied:
        print("Applied migrations:")
        for revision in applied:
            print(f"- {revision}")
    else:
        print("No pending migrations.")


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())
