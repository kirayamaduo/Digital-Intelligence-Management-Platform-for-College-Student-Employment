"""Restart-safe brute-force protection for one-time CareerLoop link codes.

The production systemd unit deliberately runs one Uvicorn worker. An async
lock gives deterministic process-wide enforcement while the production
instance persists buckets in its SQLite database, so a restart cannot clear a
cooldown. The limiter never receives or stores the submitted code.
"""
from __future__ import annotations

import asyncio
import math
import secrets
import time
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import AsyncIterator, Callable

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..core.config import settings
from ..db.database import async_session_factory
from ..models.models import CareerLoopLinkLimitState

LimiterKey = tuple[str, str]


class LinkCodeRateLimited(Exception):
    def __init__(self, retry_after: int):
        super().__init__("连接尝试过于频繁")
        self.retry_after = max(1, int(retry_after))


@dataclass(frozen=True)
class LinkAttempt:
    keys: tuple[LimiterKey, LimiterKey]
    token: str


@dataclass
class _Bucket:
    attempts: deque[tuple[str, float]] = field(default_factory=deque)
    consecutive_failures: int = 0
    last_failure_at: float = 0.0
    cooldown_until: float = 0.0
    last_seen: float = 0.0


class CareerLoopLinkRateLimiter:
    def __init__(
        self,
        *,
        window_seconds: int,
        max_attempts: int,
        failure_threshold: int,
        cooldown_seconds: int,
        clock: Callable[[], float] = time.time,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
    ):
        if min(window_seconds, max_attempts, failure_threshold, cooldown_seconds) <= 0:
            raise ValueError("CareerLoop link limiter settings must be positive")
        self.window_seconds = window_seconds
        self.max_attempts = max_attempts
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._clock = clock
        self._session_factory = session_factory
        self._buckets: dict[LimiterKey, _Bucket] = {}
        self._lock = asyncio.Lock()

    @asynccontextmanager
    async def _state_session(self) -> AsyncIterator[AsyncSession | None]:
        if self._session_factory is None:
            yield None
            return
        async with self._session_factory() as session:
            yield session

    async def _load_keys(
        self,
        session: AsyncSession,
        keys: tuple[LimiterKey, ...],
    ) -> None:
        for key in keys:
            row = await session.get(CareerLoopLinkLimitState, key)
            if row is None:
                self._buckets.pop(key, None)
                continue
            attempts: deque[tuple[str, float]] = deque()
            for item in row.attempts or []:
                if not isinstance(item, (list, tuple)) or len(item) != 2:
                    continue
                try:
                    attempts.append((str(item[0]), float(item[1])))
                except (TypeError, ValueError):
                    continue
            self._buckets[key] = _Bucket(
                attempts=attempts,
                consecutive_failures=max(0, int(row.consecutive_failures or 0)),
                last_failure_at=float(row.last_failure_at or 0.0),
                cooldown_until=float(row.cooldown_until or 0.0),
                last_seen=float(row.last_seen or 0.0),
            )

    async def _persist_keys(
        self,
        session: AsyncSession,
        keys: tuple[LimiterKey, ...],
    ) -> None:
        for key in keys:
            bucket = self._buckets.get(key)
            row = await session.get(CareerLoopLinkLimitState, key)
            if bucket is None:
                if row is not None:
                    await session.delete(row)
                continue
            if row is None:
                row = CareerLoopLinkLimitState(
                    key_type=key[0],
                    key_value=key[1],
                )
                session.add(row)
            row.attempts = [[token, timestamp] for token, timestamp in bucket.attempts]
            row.consecutive_failures = bucket.consecutive_failures
            row.last_failure_at = bucket.last_failure_at
            row.cooldown_until = bucket.cooldown_until
            row.last_seen = bucket.last_seen

    async def _delete_stale_rows(self, session: AsyncSession, now: float) -> None:
        retention = max(self.window_seconds, self.cooldown_seconds) * 2
        await session.execute(
            delete(CareerLoopLinkLimitState).where(
                CareerLoopLinkLimitState.last_seen <= now - retention,
                CareerLoopLinkLimitState.cooldown_until <= now,
            )
        )

    @staticmethod
    def keys(
        website_user_id: int,
        source_ip: str,
    ) -> tuple[LimiterKey, LimiterKey]:
        """Independent user and IP buckets prevent either dimension rotating."""
        return (
            ("user", str(int(website_user_id))),
            ("ip", (source_ip or "unknown")[:64]),
        )

    def _purge_attempts(self, bucket: _Bucket, now: float) -> None:
        cutoff = now - self.window_seconds
        while bucket.attempts and bucket.attempts[0][1] <= cutoff:
            bucket.attempts.popleft()

    def _purge_stale_buckets(self, now: float) -> None:
        retention = max(self.window_seconds, self.cooldown_seconds) * 2
        stale = [
            key
            for key, bucket in self._buckets.items()
            if bucket.last_seen <= now - retention and bucket.cooldown_until <= now
        ]
        for key in stale:
            self._buckets.pop(key, None)

    async def begin(self, website_user_id: int, source_ip: str) -> LinkAttempt:
        """Reserve one attempt before any upstream request is made."""
        keys = self.keys(website_user_id, source_ip)
        async with self._lock:
            now = self._clock()
            async with self._state_session() as session:
                if session is not None:
                    await self._delete_stale_rows(session, now)
                    await self._load_keys(session, keys)
                self._purge_stale_buckets(now)
                buckets = [self._buckets.setdefault(key, _Bucket()) for key in keys]
                retry_after: list[int] = []
                for bucket in buckets:
                    bucket.last_seen = now
                    self._purge_attempts(bucket, now)
                    if bucket.cooldown_until > now:
                        retry_after.append(math.ceil(bucket.cooldown_until - now))
                        continue
                    if bucket.cooldown_until and bucket.cooldown_until <= now:
                        bucket.cooldown_until = 0.0
                        bucket.consecutive_failures = 0
                        bucket.last_failure_at = 0.0
                    if len(bucket.attempts) >= self.max_attempts:
                        retry_at = bucket.attempts[0][1] + self.window_seconds
                        retry_after.append(math.ceil(retry_at - now))
                if retry_after:
                    if session is not None:
                        await self._persist_keys(session, keys)
                        await session.commit()
                    raise LinkCodeRateLimited(max(retry_after))

                token = secrets.token_hex(8)
                for bucket in buckets:
                    bucket.attempts.append((token, now))
                if session is not None:
                    await self._persist_keys(session, keys)
                    await session.commit()
                return LinkAttempt(keys=keys, token=token)

    async def mark_failure(self, attempt: LinkAttempt) -> None:
        async with self._lock:
            now = self._clock()
            async with self._state_session() as session:
                if session is not None:
                    await self._load_keys(session, attempt.keys)
                for key in attempt.keys:
                    bucket = self._buckets.get(key)
                    if bucket is None:
                        continue
                    bucket.last_seen = now
                    if bucket.last_failure_at and now - bucket.last_failure_at > self.window_seconds:
                        bucket.consecutive_failures = 0
                    bucket.consecutive_failures += 1
                    bucket.last_failure_at = now
                    if bucket.consecutive_failures >= self.failure_threshold:
                        bucket.cooldown_until = max(
                            bucket.cooldown_until,
                            now + self.cooldown_seconds,
                        )
                if session is not None:
                    await self._persist_keys(session, attempt.keys)
                    await session.commit()

    async def mark_success(self, attempt: LinkAttempt) -> None:
        """Reset failure streaks but retain the sliding-window attempt count.

        A valid code must not become a way to erase this user's or a shared
        IP's aggregate request history.
        """
        async with self._lock:
            now = self._clock()
            async with self._state_session() as session:
                if session is not None:
                    await self._load_keys(session, attempt.keys)
                for key in attempt.keys:
                    bucket = self._buckets.get(key)
                    if bucket is None:
                        continue
                    bucket.consecutive_failures = 0
                    bucket.last_failure_at = 0.0
                    bucket.cooldown_until = 0.0
                    bucket.last_seen = now
                if session is not None:
                    await self._persist_keys(session, attempt.keys)
                    await session.commit()

    async def cancel(self, attempt: LinkAttempt) -> None:
        """Release an attempt when CareerLoop was unavailable, not rejecting a code."""
        async with self._lock:
            now = self._clock()
            async with self._state_session() as session:
                if session is not None:
                    await self._load_keys(session, attempt.keys)
                for key in attempt.keys:
                    bucket = self._buckets.get(key)
                    if bucket is None:
                        continue
                    bucket.attempts = deque(
                        item for item in bucket.attempts if item[0] != attempt.token
                    )
                    bucket.last_seen = now
                    if (
                        not bucket.attempts
                        and bucket.consecutive_failures == 0
                        and bucket.cooldown_until <= bucket.last_seen
                    ):
                        self._buckets.pop(key, None)
                if session is not None:
                    await self._persist_keys(session, attempt.keys)
                    await session.commit()


careerloop_link_limiter = CareerLoopLinkRateLimiter(
    window_seconds=settings.CAREERLOOP_LINK_WINDOW_SECONDS,
    max_attempts=settings.CAREERLOOP_LINK_MAX_ATTEMPTS,
    failure_threshold=settings.CAREERLOOP_LINK_FAILURE_THRESHOLD,
    cooldown_seconds=settings.CAREERLOOP_LINK_COOLDOWN_SECONDS,
    session_factory=async_session_factory,
)
