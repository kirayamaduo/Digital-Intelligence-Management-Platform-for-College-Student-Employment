"""Startup must fail closed when database initialization or migrations fail."""
from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, patch

from app.main import app, lifespan


class StartupMigrationGateTests(unittest.IsolatedAsyncioTestCase):
    async def test_init_db_failure_aborts_lifespan_before_serving(self):
        failure = RuntimeError("synthetic migration failure")
        with patch("app.main.init_db", AsyncMock(side_effect=failure)):
            with self.assertRaisesRegex(RuntimeError, "synthetic migration failure"):
                async with lifespan(app):
                    self.fail("lifespan must not yield after a migration failure")


if __name__ == "__main__":
    unittest.main()
