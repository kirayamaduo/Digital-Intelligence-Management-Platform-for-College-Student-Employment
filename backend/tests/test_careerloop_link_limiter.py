"""Deterministic brute-force protection tests for CareerLoop link codes."""
from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from starlette.requests import Request

from app.api.v1.careerloop import (
    LinkCodeRequest,
    _request_source_ip,
    link_careerloop,
)
from app.services.careerloop_bridge import (
    CareerLoopBridgeRejected,
    CareerLoopBridgeUnavailable,
)
from app.services.careerloop_link_limiter import (
    CareerLoopLinkRateLimiter,
    LinkAttempt,
    LinkCodeRateLimited,
)
from app.models.models import CareerLoopLinkLimitState


class _Clock:
    def __init__(self):
        self.value = 1000.0

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


class CareerLoopLinkRateLimiterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.clock = _Clock()
        self.limiter = CareerLoopLinkRateLimiter(
            window_seconds=600,
            max_attempts=8,
            failure_threshold=5,
            cooldown_seconds=900,
            clock=self.clock,
        )

    async def test_five_consecutive_failures_start_cooldown(self):
        for _ in range(5):
            attempt = await self.limiter.begin(7, "203.0.113.9")
            await self.limiter.mark_failure(attempt)

        with self.assertRaises(LinkCodeRateLimited) as caught:
            await self.limiter.begin(7, "203.0.113.9")
        self.assertEqual(caught.exception.retry_after, 900)

    async def test_cooldown_expiry_starts_a_fresh_failure_sequence(self):
        for _ in range(5):
            attempt = await self.limiter.begin(7, "203.0.113.9")
            await self.limiter.mark_failure(attempt)
        self.clock.advance(901)

        # Four new failures are allowed; the old sequence must not immediately
        # re-trigger cooldown after its waiting period.
        for _ in range(4):
            attempt = await self.limiter.begin(7, "203.0.113.9")
            await self.limiter.mark_failure(attempt)
        fifth = await self.limiter.begin(7, "203.0.113.9")
        await self.limiter.mark_failure(fifth)
        with self.assertRaises(LinkCodeRateLimited):
            await self.limiter.begin(7, "203.0.113.9")

    async def test_in_flight_window_limit_is_concurrency_safe_and_cancel_releases(self):
        limiter = CareerLoopLinkRateLimiter(
            window_seconds=60,
            max_attempts=2,
            failure_threshold=5,
            cooldown_seconds=120,
            clock=self.clock,
        )
        first = await limiter.begin(7, "203.0.113.9")
        await limiter.begin(7, "203.0.113.9")
        with self.assertRaises(LinkCodeRateLimited):
            await limiter.begin(7, "203.0.113.9")

        await limiter.cancel(first)
        replacement = await limiter.begin(7, "203.0.113.9")
        self.assertNotEqual(replacement.token, first.token)

    async def test_verified_code_resets_failure_streak_but_keeps_window_attempts(self):
        for _ in range(4):
            attempt = await self.limiter.begin(7, "203.0.113.9")
            await self.limiter.mark_failure(attempt)
        success = await self.limiter.begin(7, "203.0.113.9")
        await self.limiter.mark_success(success)

        # Failure streak was reset, so three more rejections are accepted.
        # The next request is still blocked because all eight attempts remain
        # in the ten-minute sliding window.
        for _ in range(3):
            attempt = await self.limiter.begin(7, "203.0.113.9")
            await self.limiter.mark_failure(attempt)
        with self.assertRaises(LinkCodeRateLimited):
            await self.limiter.begin(7, "203.0.113.9")

    async def test_success_does_not_clear_other_users_on_shared_ip(self):
        for _ in range(4):
            attempt = await self.limiter.begin(7, "203.0.113.9")
            await self.limiter.mark_failure(attempt)
        valid_other_user = await self.limiter.begin(8, "203.0.113.9")
        await self.limiter.mark_success(valid_other_user)
        for _ in range(3):
            attempt = await self.limiter.begin(9, "203.0.113.9")
            await self.limiter.mark_failure(attempt)
        with self.assertRaises(LinkCodeRateLimited):
            await self.limiter.begin(10, "203.0.113.9")

    async def test_same_user_cannot_bypass_cooldown_by_rotating_ip(self):
        for _ in range(5):
            attempt = await self.limiter.begin(7, "203.0.113.9")
            await self.limiter.mark_failure(attempt)
        with self.assertRaises(LinkCodeRateLimited):
            await self.limiter.begin(7, "198.51.100.12")

    async def test_same_ip_cannot_bypass_cooldown_by_rotating_user(self):
        for _ in range(5):
            attempt = await self.limiter.begin(7, "203.0.113.9")
            await self.limiter.mark_failure(attempt)
        with self.assertRaises(LinkCodeRateLimited):
            await self.limiter.begin(99, "203.0.113.9")

    async def test_cooldown_survives_limiter_process_recreation(self):
        with TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "limiter.db"
            engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with engine.begin() as conn:
                await conn.run_sync(CareerLoopLinkLimitState.__table__.create)

            first_process = CareerLoopLinkRateLimiter(
                window_seconds=600,
                max_attempts=8,
                failure_threshold=5,
                cooldown_seconds=900,
                clock=self.clock,
                session_factory=factory,
            )
            for _ in range(5):
                attempt = await first_process.begin(7, "203.0.113.9")
                await first_process.mark_failure(attempt)

            recreated_process = CareerLoopLinkRateLimiter(
                window_seconds=600,
                max_attempts=8,
                failure_threshold=5,
                cooldown_seconds=900,
                clock=self.clock,
                session_factory=factory,
            )
            with self.assertRaises(LinkCodeRateLimited) as caught:
                await recreated_process.begin(7, "203.0.113.9")
            self.assertEqual(caught.exception.retry_after, 900)
            await engine.dispose()

    def test_source_ip_uses_request_client_not_spoofable_header(self):
        request = self.request()
        self.assertEqual(_request_source_ip(request), "203.0.113.9")

    @staticmethod
    def request() -> Request:
        return Request({
            "type": "http",
            "method": "POST",
            "path": "/api/v1/careerloop/link",
            "headers": [(b"x-forwarded-for", b"198.51.100.88")],
            "client": ("203.0.113.9", 43210),
            "server": ("testserver", 80),
            "scheme": "http",
            "query_string": b"",
        })

    async def test_link_endpoint_returns_429_with_retry_after(self):
        class FakeDb:
            async def get(self, _model, _user_id):
                return object()

        limited = LinkCodeRateLimited(321)
        with patch(
            "app.api.v1.careerloop.careerloop_link_limiter.begin",
            AsyncMock(side_effect=limited),
        ):
            with self.assertRaises(HTTPException) as caught:
                await link_careerloop(
                    LinkCodeRequest(code="12345678"),
                    self.request(),
                    FakeDb(),
                    {"sub": "7"},
                )
        self.assertEqual(caught.exception.status_code, 429)
        self.assertEqual(caught.exception.headers["Retry-After"], "321")
        self.assertNotIn("12345678", str(caught.exception.detail))

    async def test_rejected_code_marks_both_dimensions_as_failure(self):
        class FakeDb:
            async def get(self, _model, _user_id):
                return object()

        attempt = LinkAttempt(
            keys=(("user", "7"), ("ip", "203.0.113.9")),
            token="opaque-attempt",
        )
        begin = AsyncMock(return_value=attempt)
        mark_failure = AsyncMock()
        cancel = AsyncMock()
        mark_success = AsyncMock()
        consume = AsyncMock(side_effect=CareerLoopBridgeRejected("连接码无效", 400))
        with (
            patch("app.api.v1.careerloop.careerloop_link_limiter.begin", begin),
            patch("app.api.v1.careerloop.careerloop_link_limiter.mark_failure", mark_failure),
            patch("app.api.v1.careerloop.careerloop_link_limiter.cancel", cancel),
            patch("app.api.v1.careerloop.careerloop_link_limiter.mark_success", mark_success),
            patch("app.api.v1.careerloop.careerloop_bridge.consume_link_code", consume),
        ):
            with self.assertRaises(HTTPException) as caught:
                await link_careerloop(
                    LinkCodeRequest(code="12345678"),
                    self.request(),
                    FakeDb(),
                    {"sub": "7"},
                )
        self.assertEqual(caught.exception.status_code, 400)
        mark_failure.assert_awaited_once_with(attempt)
        cancel.assert_not_awaited()
        mark_success.assert_not_awaited()

    async def test_upstream_outage_cancels_reserved_attempt_without_penalty(self):
        class FakeDb:
            async def get(self, _model, _user_id):
                return object()

        attempt = LinkAttempt(
            keys=(("user", "7"), ("ip", "203.0.113.9")),
            token="opaque-attempt",
        )
        mark_failure = AsyncMock()
        cancel = AsyncMock()
        mark_success = AsyncMock()
        consume = AsyncMock(side_effect=CareerLoopBridgeUnavailable("暂时不可用"))
        with (
            patch(
                "app.api.v1.careerloop.careerloop_link_limiter.begin",
                AsyncMock(return_value=attempt),
            ),
            patch("app.api.v1.careerloop.careerloop_link_limiter.mark_failure", mark_failure),
            patch("app.api.v1.careerloop.careerloop_link_limiter.cancel", cancel),
            patch("app.api.v1.careerloop.careerloop_link_limiter.mark_success", mark_success),
            patch("app.api.v1.careerloop.careerloop_bridge.consume_link_code", consume),
        ):
            with self.assertRaises(HTTPException) as caught:
                await link_careerloop(
                    LinkCodeRequest(code="12345678"),
                    self.request(),
                    FakeDb(),
                    {"sub": "7"},
                )
        self.assertEqual(caught.exception.status_code, 503)
        cancel.assert_awaited_once_with(attempt)
        mark_failure.assert_not_awaited()
        mark_success.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
