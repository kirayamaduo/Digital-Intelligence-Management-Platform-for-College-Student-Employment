"""Persist CareerLoop link-code limiter state across service restarts."""

from sqlalchemy import text

REVISION = "20260719_07_careerloop_link_limit_states"
DESCRIPTION = "Persist CareerLoop link-code rate-limit windows and cooldowns"


def upgrade(conn):
    conn.execute(text(
        """
        CREATE TABLE IF NOT EXISTS careerloop_link_limit_states (
            key_type VARCHAR(16) NOT NULL,
            key_value VARCHAR(120) NOT NULL,
            attempts JSON NOT NULL DEFAULT '[]',
            consecutive_failures INTEGER NOT NULL DEFAULT 0,
            last_failure_at FLOAT NOT NULL DEFAULT 0,
            cooldown_until FLOAT NOT NULL DEFAULT 0,
            last_seen FLOAT NOT NULL DEFAULT 0,
            PRIMARY KEY (key_type, key_value)
        )
        """
    ))
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS idx_careerloop_link_limit_last_seen "
        "ON careerloop_link_limit_states(last_seen)"
    ))
