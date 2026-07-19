"""Regression gates for the final backend/deployment security closure."""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from pydantic import ValidationError

from app.api.v1.query import QueryRequest, ask_data_query
from app.core.config import Settings, settings
from app.services.relay_service import RelayRegistry


ROOT = Path(__file__).resolve().parents[2]
TEST_SECRET = "test-only-random-secret-key-12345678901234567890"


class _QueryDb:
    def __init__(self):
        self.rows = []
        self.commits = 0

    def add(self, row):
        self.rows.append(row)

    async def commit(self):
        self.commits += 1


class BackendReleaseSecurityTests(unittest.IsolatedAsyncioTestCase):
    async def test_query_failure_does_not_return_internal_exception(self):
        internal = "sqlite:////srv/private.db SELECT secret_column"
        db = _QueryDb()
        with patch(
            "app.api.v1.query.run_data_query",
            AsyncMock(side_effect=RuntimeError(internal)),
        ):
            response = await ask_data_query(
                QueryRequest(question="各城市岗位数量"),
                db,
                {"sub": "7"},
            )

        self.assertEqual(response.code, 500)
        self.assertIsNone(response.data)
        self.assertNotIn(internal, response.model_dump_json())
        self.assertEqual(db.commits, 1)

    async def test_relay_registry_replaces_same_reconnecting_agent(self):
        registry = RelayRegistry()
        old_socket = object()
        new_socket = object()
        old_id = registry.register(old_socket, "laptop", 7)
        new_id = registry.register(new_socket, "laptop", 7)

        self.assertNotEqual(old_id, new_id)
        self.assertNotIn(old_id, registry._connections)
        self.assertIs(registry._connections[new_id].websocket, new_socket)
        self.assertEqual(registry.status()["connected_count"], 1)


class TlsAndReleaseDocumentationTests(unittest.TestCase):
    def test_scraper_tls_is_strict_by_default(self):
        self.assertTrue(settings.scraper_tls_verify)
        for relative in (
            "backend/app/services/anti_crawl_service.py",
            "backend/app/collectors/scraper.py",
        ):
            source = (ROOT / relative).read_text(encoding="utf-8")
            self.assertNotIn("verify=False", source)
            self.assertIn("settings.scraper_tls_verify", source)

    def test_insecure_tls_requires_explicit_debug_test_mode(self):
        with self.assertRaises(ValidationError):
            Settings(
                _env_file=None,
                SECRET_KEY=TEST_SECRET,
                DEBUG=False,
                SCRAPER_ALLOW_INSECURE_TEST_TLS=True,
            )
        test_settings = Settings(
            _env_file=None,
            SECRET_KEY=TEST_SECRET,
            DEBUG=True,
            SCRAPER_ALLOW_INSECURE_TEST_TLS=True,
        )
        self.assertFalse(test_settings.scraper_tls_verify)

    def test_websocket_fallbacks_do_not_reflect_internal_exceptions(self):
        source = (ROOT / "backend/app/main.py").read_text(encoding="utf-8")
        self.assertNotIn('message": f"服务异常:', source)
        self.assertIn('"message": "服务异常，请稍后重试"', source)
        self.assertIn('class WebSocketClientError', source)

    def test_relay_reconnect_cancels_and_deduplicates_fetch_tasks(self):
        source = (ROOT / "tools/relay_agent/agent.py").read_text(encoding="utf-8")
        self.assertIn("request_id in active_fetches", source)
        self.assertIn("task.cancel()", source)
        self.assertIn("await asyncio.gather(*tasks, return_exceptions=True)", source)

    def test_competition_docs_use_only_canonical_https_entry(self):
        files = (
            ROOT / "docs/全功能测试用例表.md",
            ROOT / "docs/项目分工与贡献说明.md",
            ROOT / "docs/产品现状与更新日志.md",
        )
        combined = "\n".join(path.read_text(encoding="utf-8") for path in files)
        self.assertNotIn("http://43.138.240.228", combined)
        self.assertNotIn("https://43.138.240.228", combined)
        self.assertNotIn("portBridge", combined)
        self.assertNotIn("自签证书", combined)
        self.assertIn("https://api.careerloop.top:9443/", combined)


if __name__ == "__main__":
    unittest.main()
