"""Non-destructive migration smoke test for persistent link-code limits."""
from __future__ import annotations

import unittest
from importlib import import_module

from sqlalchemy import create_engine, text


class CareerLoopLinkLimitMigrationTests(unittest.TestCase):
    def test_upgrade_is_idempotent_and_preserves_cooldown(self):
        migration = import_module(
            "migrations.versions.20260719_07_careerloop_link_limit_states"
        )
        engine = create_engine("sqlite://")
        with engine.begin() as conn:
            migration.upgrade(conn)
            conn.execute(text(
                """
                INSERT INTO careerloop_link_limit_states (
                    key_type, key_value, attempts, consecutive_failures,
                    last_failure_at, cooldown_until, last_seen
                ) VALUES (
                    'user', '7', '[]', 5, 1000, 1900, 1000
                )
                """
            ))
            migration.upgrade(conn)
            row = conn.execute(text(
                "SELECT consecutive_failures, cooldown_until "
                "FROM careerloop_link_limit_states "
                "WHERE key_type = 'user' AND key_value = '7'"
            )).one()

        self.assertEqual(tuple(row), (5, 1900.0))
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
