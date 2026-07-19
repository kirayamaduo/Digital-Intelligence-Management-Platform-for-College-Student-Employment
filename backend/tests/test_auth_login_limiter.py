"""Deterministic tests for password-login brute-force protection."""

from __future__ import annotations

import unittest

from app.services.auth_login_limiter import (
    AuthLoginRateLimiter,
    LoginRateLimited,
)


class _Clock:
    def __init__(self):
        self.value = 1000.0

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


class AuthLoginRateLimiterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.clock = _Clock()
        self.limiter = AuthLoginRateLimiter(
            window_seconds=60,
            max_account_failures=2,
            max_ip_failures=3,
            clock=self.clock,
        )

    async def test_account_limit_counts_concurrent_reserved_attempts(self):
        first = await self.limiter.begin("student", "203.0.113.5")
        await self.limiter.mark_failure(first)
        await self.limiter.begin("STUDENT", "198.51.100.8")
        with self.assertRaises(LoginRateLimited):
            await self.limiter.begin(" student ", "192.0.2.4")

    async def test_ip_limit_cannot_be_bypassed_by_rotating_accounts(self):
        for identity in ("a", "b", "c"):
            attempt = await self.limiter.begin(identity, "203.0.113.5")
            await self.limiter.mark_failure(attempt)
        with self.assertRaises(LoginRateLimited):
            await self.limiter.begin("d", "203.0.113.5")

    async def test_success_clears_account_but_not_shared_ip_failures(self):
        failed = await self.limiter.begin("student", "203.0.113.5")
        await self.limiter.mark_failure(failed)
        success = await self.limiter.begin("student", "203.0.113.5")
        await self.limiter.mark_success(success)

        # The account is usable again from another IP.
        await self.limiter.begin("student", "198.51.100.8")
        # The earlier failed request remains in the shared IP budget.
        for identity in ("other-1", "other-2"):
            attempt = await self.limiter.begin(identity, "203.0.113.5")
            await self.limiter.mark_failure(attempt)
        with self.assertRaises(LoginRateLimited):
            await self.limiter.begin("other-3", "203.0.113.5")

    async def test_window_expiry_allows_a_fresh_attempt(self):
        for _ in range(2):
            attempt = await self.limiter.begin("student", "203.0.113.5")
            await self.limiter.mark_failure(attempt)
        self.clock.advance(61)
        await self.limiter.begin("student", "203.0.113.5")


if __name__ == "__main__":
    unittest.main()
