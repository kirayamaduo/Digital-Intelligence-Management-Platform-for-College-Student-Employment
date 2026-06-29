"""Create workflow definition and run tables."""
from __future__ import annotations

from sqlalchemy import inspect

REVISION = "20260629_002_workflow_management"
DESCRIPTION = "Create workflow_definitions and workflow_runs"


def _table_exists(sync_conn, table_name: str) -> bool:
    return table_name in inspect(sync_conn).get_table_names()


def upgrade(sync_conn) -> None:
    from app.models.models import WorkflowDefinition, WorkflowRun

    for table in (WorkflowDefinition.__table__, WorkflowRun.__table__):
        if not _table_exists(sync_conn, table.name):
            table.create(sync_conn)
