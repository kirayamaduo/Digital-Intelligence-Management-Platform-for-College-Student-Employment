"""Focused tests for the CareerLoop server-to-server integration."""
from __future__ import annotations

import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from app.api.v1.careerloop import _intervention_idempotency_key
from app.services import careerloop_analysis
from app.services.careerloop_bridge import (
    CareerLoopBridgeClient,
    CareerLoopBridgeUnavailable,
)


class CareerLoopBridgeClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_bridge_key_and_spring_result_are_server_side(self):
        seen: dict = {}

        async def handler(request: httpx.Request) -> httpx.Response:
            seen["path"] = request.url.path
            seen["key"] = request.headers.get("X-Career-Bridge-Key")
            seen["body"] = request.content
            return httpx.Response(
                200,
                json={"code": 200, "message": "success", "data": {"studentId": 42}},
            )

        client = CareerLoopBridgeClient(
            base_url="http://spring.test/internal/career-platform/v1",
            bridge_key="server-only-key",
            transport=httpx.MockTransport(handler),
        )
        data = await client.consume_link_code("12345678")
        self.assertEqual(data["studentId"], 42)
        self.assertEqual(seen["path"], "/internal/career-platform/v1/link-code/consume")
        self.assertEqual(seen["key"], "server-only-key")
        self.assertIn(b"12345678", seen["body"])

    async def test_timeout_becomes_friendly_unavailable_error(self):
        async def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timeout", request=request)

        client = CareerLoopBridgeClient(
            base_url="http://spring.test/internal/career-platform/v1",
            bridge_key="server-only-key",
            transport=httpx.MockTransport(handler),
        )
        with self.assertRaisesRegex(CareerLoopBridgeUnavailable, "暂时不可用"):
            await client.get_passport("42")


class CareerLoopAnalysisTests(unittest.IsolatedAsyncioTestCase):
    async def test_cross_product_matching_uses_passport_skills_not_cached_website_vector(self):
        class CountResult:
            @staticmethod
            def scalar_one():
                return 18

        class FakeDb:
            async def execute(self, _statement):
                return CountResult()

        user = SimpleNamespace(
            id=7,
            major="软件工程",
            target_city="成都",
            target_position="旧前端方向",
            current_stage="",
            skills=["Python"],
        )
        raw_passport = {
            "source": "CareerLoop",
            "displayName": "测试同学",
            "targetRole": "Rust 后端工程师",
            "education": {
                "school": "测试大学",
                "major": "软件工程",
                "graduationYear": 2027,
            },
            "currentStage": "求职准备",
            "skills": [{"name": "Rust", "level": 72, "source": "evidence"}],
            "readiness": {"overallPercent": 68},
            "openTasks": [{"taskId": "task-1", "title": "Rust 练习"}],
            "sourceUpdatedAt": "2026-07-19T09:00:00Z",
        }
        gap_result = {
            "analyzed_jobs": 18,
            "scoped_to_direction": True,
            "direction": "Rust 后端工程师",
            "coverage": 35,
            "top_demanded": [{"skill": "Linux", "count": 9, "has": False}],
            "have": [{"skill": "Rust", "count": 4}],
            "gap": [{"skill": "Linux", "count": 9}],
        }

        analyze_mock = AsyncMock(return_value=gap_result)
        recommend_mock = AsyncMock(return_value=[])
        with (
            patch.object(careerloop_analysis, "analyze_skill_gap", analyze_mock),
            patch.object(careerloop_analysis, "recommend_jobs", recommend_mock),
        ):
            result = await careerloop_analysis.build_careerloop_analysis(
                FakeDb(), user, raw_passport
            )

        profile = recommend_mock.await_args.args[1]
        self.assertEqual(profile.target_position, "Rust 后端工程师")
        self.assertEqual(profile.skills, ["Rust"])
        self.assertEqual(profile.major, "软件工程")
        self.assertFalse(recommend_mock.await_args.kwargs["use_cached_user_vector"])
        self.assertEqual(result["passport"]["education"]["school"], "测试大学")
        self.assertEqual(result["passport"]["openTasks"][0]["taskId"], "task-1")
        self.assertEqual(
            result["suggestedIntervention"]["evidence"],
            {
                "skill": "Linux",
                "demandCount": 9,
                "analyzedJobs": 18,
                "marketCoverage": 35,
            },
        )

    def test_intervention_idempotency_key_is_stable_for_the_same_suggestion(self):
        first = _intervention_idempotency_key(
            7, "Linux", date(2026, 7, 26)
        )
        retry = _intervention_idempotency_key(
            7, "linux", date(2026, 7, 26)
        )
        changed = _intervention_idempotency_key(
            7, "Linux", date(2026, 7, 27)
        )
        self.assertEqual(first, retry)
        self.assertNotEqual(first, changed)


if __name__ == "__main__":
    unittest.main()
