"""Concurrency-safe in-process limiter for failed password logins."""

from __future__ import annotations

import asyncio
import hashlib
import math
import secrets
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

from ..core.config import settings

LimiterKey = tuple[str, str]


class LoginRateLimited(Exception):
    def __init__(self, retry_after: int):
        super().__init__("登录尝试过于频繁")
        self.retry_after = max(1, int(retry_after))


@dataclass(frozen=True)
class LoginAttempt:
    account_key: LimiterKey
    ip_key: LimiterKey
    token: str


@dataclass
class _Bucket:
    attempts: deque[tuple[str, float]] = field(default_factory=deque)
    last_seen: float = 0.0


class AuthLoginRateLimiter:
    """Reserve attempts before password verification to close concurrency gaps."""

    def __init__(
        self,
        *,
        window_seconds: int,
        max_account_failures: int,
        max_ip_failures: int,
        clock: Callable[[], float] = time.monotonic,
    ):
        if min(window_seconds, max_account_failures, max_ip_failures) <= 0:
            raise ValueError("Auth login limiter settings must be positive")
        self.window_seconds = window_seconds
        self.max_account_failures = max_account_failures
        self.max_ip_failures = max_ip_failures
        self._clock = clock
        self._buckets: dict[LimiterKey, _Bucket] = {}
        self._lock = asyncio.Lock()

    @staticmethod
    def _keys(identity: str, source_ip: str) -> tuple[LimiterKey, LimiterKey]:
        normalized = (identity or "").strip().casefold()
        account_digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        return (
            ("account", account_digest),
            ("ip", (source_ip or "unknown")[:64]),
        )

    def _purge(self, bucket: _Bucket, now: float) -> None:
        cutoff = now - self.window_seconds
        while bucket.attempts and bucket.attempts[0][1] <= cutoff:
            bucket.attempts.popleft()

    def _purge_stale(self, now: float) -> None:
        stale = [
            key
            for key, bucket in self._buckets.items()
            if not bucket.attempts and bucket.last_seen <= now - self.window_seconds
        ]
        for key in stale:
            self._buckets.pop(key, None)

    async def begin(self, identity: str, source_ip: str) -> LoginAttempt:
        account_key, ip_key = self._keys(identity, source_ip)
        async with self._lock:
            now = self._clock()
            self._purge_stale(now)
            account = self._buckets.setdefault(account_key, _Bucket())
            ip_bucket = self._buckets.setdefault(ip_key, _Bucket())
            blocked_for: list[int] = []
            for bucket, limit in (
                (account, self.max_account_failures),
                (ip_bucket, self.max_ip_failures),
            ):
                bucket.last_seen = now
                self._purge(bucket, now)
                if len(bucket.attempts) >= limit:
                    retry_at = bucket.attempts[0][1] + self.window_seconds
                    blocked_for.append(math.ceil(retry_at - now))
            if blocked_for:
                raise LoginRateLimited(max(blocked_for))

            token = secrets.token_hex(8)
            account.attempts.append((token, now))
            ip_bucket.attempts.append((token, now))
            return LoginAttempt(account_key, ip_key, token)

    async def mark_failure(self, attempt: LoginAttempt) -> None:
        # The reservation is already retained as a failed attempt.
        async with self._lock:
            now = self._clock()
            for key in (attempt.account_key, attempt.ip_key):
                bucket = self._buckets.get(key)
                if bucket:
                    bucket.last_seen = now

    @staticmethod
    def _remove_token(bucket: _Bucket, token: str) -> None:
        bucket.attempts = deque(
            item for item in bucket.attempts if item[0] != token
        )

    async def mark_success(self, attempt: LoginAttempt) -> None:
        """A valid password clears that account, but not a shared IP history."""
        async with self._lock:
            now = self._clock()
            account = self._buckets.get(attempt.account_key)
            if account:
                account.attempts.clear()
                account.last_seen = now
            ip_bucket = self._buckets.get(attempt.ip_key)
            if ip_bucket:
                self._remove_token(ip_bucket, attempt.token)
                ip_bucket.last_seen = now

    async def cancel(self, attempt: LoginAttempt) -> None:
        """Infrastructure failures must not consume a password attempt."""
        async with self._lock:
            now = self._clock()
            for key in (attempt.account_key, attempt.ip_key):
                bucket = self._buckets.get(key)
                if bucket:
                    self._remove_token(bucket, attempt.token)
                    bucket.last_seen = now


auth_login_limiter = AuthLoginRateLimiter(
    window_seconds=settings.AUTH_LOGIN_WINDOW_SECONDS,
    max_account_failures=settings.AUTH_LOGIN_MAX_FAILURES_PER_ACCOUNT,
    max_ip_failures=settings.AUTH_LOGIN_MAX_FAILURES_PER_IP,
)
