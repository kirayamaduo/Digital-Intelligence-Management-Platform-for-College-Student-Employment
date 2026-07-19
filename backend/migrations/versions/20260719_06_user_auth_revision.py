"""Add the account security revision used to invalidate old sessions."""

from sqlalchemy import inspect, text

REVISION = "20260719_06_user_auth_revision"
DESCRIPTION = "Add users.auth_revision for refresh/session invalidation"


def upgrade(conn):
    columns = {column["name"] for column in inspect(conn).get_columns("users")}
    if "auth_revision" not in columns:
        conn.execute(text(
            "ALTER TABLE users "
            "ADD COLUMN auth_revision INTEGER NOT NULL DEFAULT 0"
        ))
    conn.execute(text(
        "UPDATE users SET auth_revision = 0 WHERE auth_revision IS NULL"
    ))
