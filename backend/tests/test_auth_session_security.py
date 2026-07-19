"""Refresh/access session validation and SMTP fail-closed regression tests."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from starlette.requests import Request

from app.api.v1.auth import (
    ChangeEmailRequest,
    logout,
    refresh_token,
    register,
)
from app.core.config import settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    get_current_user,
)
from app.models.models import UserRole, UserStatus
from app.schemas.schemas import RefreshRequest, RegisterRequest


def request(ip: str = "203.0.113.10") -> Request:
    return Request({
        "type": "http",
        "method": "POST",
        "path": "/",
        "headers": [],
        "client": (ip, 43210),
        "server": ("testserver", 80),
        "scheme": "http",
        "query_string": b"",
    })


class _Db:
    def __init__(self, user=None):
        self.user = user
        self.commits = 0

    async def get(self, _model, _key):
        return self.user

    async def commit(self):
        self.commits += 1


class _ExplodingDb:
    async def execute(self, *_args, **_kwargs):
        raise AssertionError("SMTP fail-closed must happen before database mutation")


class AuthSessionSecurityTests(unittest.IsolatedAsyncioTestCase):
    async def test_registration_is_real_http_503_when_smtp_disabled(self):
        body = RegisterRequest(
            username="student",
            email="student@example.com",
            password="safe-test-password",
            code="123456",
        )
        with (
            patch.object(settings, "SMTP_USER", None),
            patch.object(settings, "SMTP_PASSWORD", None),
        ):
            with self.assertRaises(HTTPException) as caught:
                await register(body, request(), _ExplodingDb())
        self.assertEqual(caught.exception.status_code, 503)

    async def test_email_change_is_real_http_503_when_smtp_disabled(self):
        body = ChangeEmailRequest(email="new@example.com", code="123456")
        with (
            patch.object(settings, "SMTP_USER", None),
            patch.object(settings, "SMTP_PASSWORD", None),
        ):
            with self.assertRaises(HTTPException) as caught:
                from app.api.v1.auth import change_email

                await change_email(body, request(), {"sub": "7"}, _ExplodingDb())
        self.assertEqual(caught.exception.status_code, 503)

    async def test_refresh_requeries_user_and_uses_database_role(self):
        user = SimpleNamespace(
            id=7,
            role=UserRole.USER,
            status=UserStatus.ACTIVE,
            auth_revision=3,
        )
        old_refresh = create_refresh_token({
            "sub": "7",
            "role": "admin",
            "rev": 3,
        })
        response = await refresh_token(RefreshRequest(refresh_token=old_refresh), _Db(user))
        new_payload = decode_token(response.data["refresh_token"])
        self.assertEqual(new_payload["role"], "user")
        self.assertEqual(new_payload["rev"], 3)

    async def test_refresh_rejects_missing_disabled_and_old_revision(self):
        token = create_refresh_token({"sub": "7", "role": "user", "rev": 2})
        cases = (
            None,
            SimpleNamespace(
                id=7,
                role=UserRole.USER,
                status=UserStatus.DISABLED,
                auth_revision=2,
            ),
            SimpleNamespace(
                id=7,
                role=UserRole.USER,
                status=UserStatus.ACTIVE,
                auth_revision=3,
            ),
        )
        for user in cases:
            with self.subTest(user=user):
                with self.assertRaises(HTTPException) as caught:
                    await refresh_token(RefreshRequest(refresh_token=token), _Db(user))
                self.assertEqual(caught.exception.status_code, 401)

    async def test_access_token_rechecks_status_and_revision(self):
        credentials = HTTPAuthorizationCredentials(
            scheme="Bearer",
            credentials=create_access_token({
                "sub": "7",
                "role": "admin",
                "rev": 1,
            }),
        )
        current = SimpleNamespace(
            id=7,
            role=UserRole.USER,
            status=UserStatus.ACTIVE,
            auth_revision=1,
        )
        payload = await get_current_user(credentials, _Db(current))
        self.assertEqual(payload["role"], "user")

        current.auth_revision = 2
        with self.assertRaises(HTTPException) as caught:
            await get_current_user(credentials, _Db(current))
        self.assertEqual(caught.exception.status_code, 401)

    async def test_logout_bumps_revision_and_commits(self):
        user = SimpleNamespace(id=7, auth_revision=4, updated_at=None)
        db = _Db(user)
        response = await logout({"sub": "7"}, db)
        self.assertEqual(response.code, 200)
        self.assertEqual(user.auth_revision, 5)
        self.assertEqual(db.commits, 1)


if __name__ == "__main__":
    unittest.main()
