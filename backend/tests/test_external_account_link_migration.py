"""Non-destructive migration smoke test for external account links."""
from __future__ import annotations

import unittest
from importlib import import_module

from sqlalchemy import create_engine, text


class ExternalAccountLinkMigrationTests(unittest.TestCase):
    def test_upgrade_is_idempotent_and_preserves_existing_mapping(self):
        migration = import_module(
            "migrations.versions.20260719_05_external_account_links"
        )
        engine = create_engine("sqlite://")
        with engine.begin() as conn:
            conn.execute(text(
                "CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(50))"
            ))
            conn.execute(text("INSERT INTO users (id, username) VALUES (1, 'student')"))
            migration.upgrade(conn)
            conn.execute(text(
                """
                INSERT INTO external_account_links (
                    website_user_id, provider, external_user_id,
                    linked_at, verified_at, updated_at
                ) VALUES (
                    1, 'careerloop', '42',
                    CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
                )
                """
            ))
            migration.upgrade(conn)
            row = conn.execute(text(
                "SELECT website_user_id, external_user_id "
                "FROM external_account_links"
            )).one()

        self.assertEqual(tuple(row), (1, "42"))


if __name__ == "__main__":
    unittest.main()
