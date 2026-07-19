"""The one-time legacy credential cleanup is guarded, idempotent and dry-run."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts.rotate_legacy_seed_accounts import (
    LEGACY_ADMIN_HASH,
    LEGACY_DEMO_HASH,
    LEGACY_DEMO_USERS,
    rotate_legacy_accounts,
)


class LegacySeedRotationTests(unittest.TestCase):
    def setUp(self):
        handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        handle.close()
        self.path = Path(handle.name)
        connection = sqlite3.connect(self.path)
        connection.execute(
            """
            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL,
                role TEXT NOT NULL,
                status TEXT NOT NULL,
                hashed_password TEXT NOT NULL,
                auth_revision INTEGER NOT NULL DEFAULT 0,
                updated_at DATETIME
            )
            """
        )
        connection.execute(
            """
            INSERT INTO users
                (id, username, role, status, hashed_password, auth_revision)
            VALUES (1, 'admin', 'ADMIN', 'ACTIVE', ?, 0)
            """,
            (LEGACY_ADMIN_HASH,),
        )
        for offset, username in enumerate(LEGACY_DEMO_USERS, start=2):
            connection.execute(
                """
                INSERT INTO users
                    (id, username, role, status, hashed_password, auth_revision)
                VALUES (?, ?, 'USER', 'ACTIVE', ?, 0)
                """,
                (offset, username, LEGACY_DEMO_HASH),
            )
        connection.commit()
        connection.close()

    def tearDown(self):
        self.path.unlink(missing_ok=True)

    def test_dry_run_does_not_write_and_apply_is_idempotent(self):
        report = rotate_legacy_accounts(
            self.path,
            apply=False,
            admin_username="admin",
            new_admin_password=None,
        )
        self.assertEqual(report, {
            "admin_to_rotate": 1,
            "demo_users_to_disable": 5,
        })
        connection = sqlite3.connect(self.path)
        self.assertEqual(
            connection.execute(
                "SELECT auth_revision FROM users WHERE username = 'admin'"
            ).fetchone()[0],
            0,
        )
        connection.close()

        rotate_legacy_accounts(
            self.path,
            apply=True,
            admin_username="admin",
            new_admin_password="test-only-new-admin-password",
        )
        second = rotate_legacy_accounts(
            self.path,
            apply=False,
            admin_username="admin",
            new_admin_password=None,
        )
        self.assertEqual(second, {
            "admin_to_rotate": 0,
            "demo_users_to_disable": 0,
        })
        connection = sqlite3.connect(self.path)
        admin_hash, admin_revision = connection.execute(
            "SELECT hashed_password, auth_revision FROM users WHERE username = 'admin'"
        ).fetchone()
        demo_rows = connection.execute(
            "SELECT status, auth_revision FROM users WHERE role = 'USER'"
        ).fetchall()
        connection.close()
        self.assertNotEqual(admin_hash, LEGACY_ADMIN_HASH)
        self.assertEqual(admin_revision, 1)
        self.assertEqual(demo_rows, [("DISABLED", 1)] * 5)

    def test_apply_refuses_missing_strong_environment_password(self):
        with self.assertRaisesRegex(RuntimeError, "NEW_ADMIN_PASSWORD"):
            rotate_legacy_accounts(
                self.path,
                apply=True,
                admin_username="admin",
                new_admin_password=None,
            )


if __name__ == "__main__":
    unittest.main()
