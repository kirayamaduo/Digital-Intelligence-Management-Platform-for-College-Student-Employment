"""Email verification randomness, attempt limits and dual-dimension throttles."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from app.core.config import settings
from app.services import email_service


class EmailCodeSecurityTests(unittest.TestCase):
    def setUp(self):
        email_service._store.clear()
        email_service._rate_events.clear()

    def tearDown(self):
        email_service._store.clear()
        email_service._rate_events.clear()

    def test_generation_uses_cryptographic_randbelow(self):
        with patch("app.services.email_service.secrets.randbelow", return_value=42) as randbelow:
            code = email_service.generate_and_store("student@example.com")
        randbelow.assert_called_once_with(1_000_000)
        self.assertEqual(code, "000042")

    def test_fifth_wrong_attempt_invalidates_the_code(self):
        with (
            patch.object(settings, "EMAIL_CODE_MAX_VERIFY_ATTEMPTS", 5),
            patch.object(settings, "EMAIL_VERIFY_MAX_PER_EMAIL", 100),
            patch.object(settings, "EMAIL_VERIFY_MAX_PER_IP", 100),
        ):
            code = email_service.generate_and_store("student@example.com")
            wrong = "999999" if code != "999999" else "000000"
            for _ in range(5):
                self.assertFalse(email_service.verify_code(
                    "student@example.com",
                    wrong,
                    source_ip="203.0.113.10",
                ))
            self.assertFalse(email_service.verify_code(
                "student@example.com",
                code,
                source_ip="203.0.113.10",
            ))

    def test_send_limit_applies_to_email_and_ip_across_purposes(self):
        with (
            patch.object(settings, "EMAIL_CODE_COOLDOWN", 0),
            patch.object(settings, "EMAIL_SEND_MAX_PER_EMAIL", 2),
            patch.object(settings, "EMAIL_SEND_MAX_PER_IP", 2),
        ):
            email_service.reserve_send(
                "one@example.com", "203.0.113.10", purpose="register"
            )
            email_service.reserve_send(
                "two@example.com", "203.0.113.10", purpose="reset"
            )
            with self.assertRaises(email_service.EmailCodeRateLimited):
                email_service.reserve_send(
                    "three@example.com",
                    "203.0.113.10",
                    purpose="change_email",
                )

            email_service._rate_events.clear()
            email_service.reserve_send(
                "same@example.com", "203.0.113.11", purpose="register"
            )
            email_service.reserve_send(
                "same@example.com", "198.51.100.4", purpose="reset"
            )
            with self.assertRaises(email_service.EmailCodeRateLimited):
                email_service.reserve_send(
                    "same@example.com",
                    "192.0.2.8",
                    purpose="change_email",
                )


if __name__ == "__main__":
    unittest.main()
