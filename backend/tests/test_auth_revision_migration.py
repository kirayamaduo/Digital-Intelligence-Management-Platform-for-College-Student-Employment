"""Non-destructive/idempotent migration smoke test for auth_revision."""

from __future__ import annotations

import unittest
from importlib import import_module

from sqlalchemy import create_engine, text


class AuthRevisionMigrationTests(unittest.TestCase):
    def test_upgrade_backfills_and_preserves_existing_user(self):
        migration = import_module(
            "migrations.versions.20260719_06_user_auth_revision"
        )
        engine = create_engine("sqlite://")
        with engine.begin() as connection:
            connection.execute(text(
                "CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(50))"
            ))
            connection.execute(text(
                "INSERT INTO users (id, username) VALUES (1, 'student')"
            ))
            migration.upgrade(connection)
            migration.upgrade(connection)
            row = connection.execute(text(
                "SELECT username, auth_revision FROM users WHERE id = 1"
            )).one()
        self.assertEqual(tuple(row), ("student", 0))


if __name__ == "__main__":
    unittest.main()
