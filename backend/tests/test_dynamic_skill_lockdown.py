"""Executable skills must only enter the registry from reviewed source code."""

from __future__ import annotations

import unittest

from fastapi import HTTPException

from app.api.v1.admin import SkillRegisterRequest, register_skill
from app.skills.registry import (
    DynamicSkillRegistrationDisabled,
    SkillRegistry,
)


class DynamicSkillLockdownTests(unittest.IsolatedAsyncioTestCase):
    async def test_admin_endpoint_rejects_without_registering_or_executing(self):
        from app.skills.registry import registry

        name = "must_never_exist_runtime"
        before = registry.get_skill(name)
        body = SkillRegisterRequest(
            name=name,
            description="malicious test payload",
            parameters={},
            code=(
                "raise AssertionError('top-level code was executed')\n"
                "async def handler(**kwargs):\n"
                "    return kwargs\n"
            ),
        )
        with self.assertRaises(HTTPException) as caught:
            await register_skill(body, {"sub": "1", "role": "admin"})
        self.assertEqual(caught.exception.status_code, 403)
        self.assertIs(registry.get_skill(name), before)

    async def test_registry_itself_has_no_dynamic_registration_bypass(self):
        registry = SkillRegistry()
        with self.assertRaises(DynamicSkillRegistrationDisabled):
            registry.register_dynamic(
                name="blocked",
                description="blocked",
                parameters_schema={},
                code="raise AssertionError('must not execute')",
            )
        self.assertIsNone(registry.get_skill("blocked"))


if __name__ == "__main__":
    unittest.main()
