"""Create persona event and RAG knowledge-base tables."""
from __future__ import annotations

from sqlalchemy import inspect, text

REVISION = "20260629_001_persona_knowledge_loop"
DESCRIPTION = "Create user_events, knowledge_chunks, and knowledge_vectors"


def _table_exists(sync_conn, table_name: str) -> bool:
    return table_name in inspect(sync_conn).get_table_names()


def _ensure_user_skills_column(sync_conn) -> None:
    inspector = inspect(sync_conn)
    if "users" not in inspector.get_table_names():
        return
    user_cols = {column["name"] for column in inspector.get_columns("users")}
    if "skills" not in user_cols:
        sync_conn.execute(text("ALTER TABLE users ADD COLUMN skills JSON"))


def upgrade(sync_conn) -> None:
    from app.models.models import KnowledgeChunk, KnowledgeVector, UserEvent

    for table in (UserEvent.__table__, KnowledgeChunk.__table__, KnowledgeVector.__table__):
        if not _table_exists(sync_conn, table.name):
            table.create(sync_conn)
    _ensure_user_skills_column(sync_conn)
