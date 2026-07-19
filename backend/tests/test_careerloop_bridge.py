"""Focused tests for the CareerLoop server-to-server integration."""
from __future__ import annotations

import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from app.api.v1.careerloop import (
    INTERVENTION_WORKFLOW_CODE,
    InterventionRequest,
    _fetch_passport,
    _intervention_idempotency_key,
    create_student_intervention,
    list_linked_students,
    unlink_careerloop,
)
from app.models.models import WorkflowRun
from app.services import careerloop_analysis
from app.services.careerloop_bridge import (
    CareerLoopBridgeClient,
    CareerLoopBridgeRejected,
    CareerLoopBridgeUnavailable,
)
from fastapi import HTTPException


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

    async def test_spring_200_envelope_with_503_is_still_unavailable(self):
        async def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={"code": 503, "message": "Link service unavailable", "data": None},
            )

        client = CareerLoopBridgeClient(
            base_url="http://spring.test/internal/career-platform/v1",
            bridge_key="server-only-key",
            transport=httpx.MockTransport(handler),
        )
        with self.assertRaisesRegex(CareerLoopBridgeUnavailable, "暂时不可用"):
            await client.consume_link_code("12345678")


class CareerLoopUnlinkTests(unittest.IsolatedAsyncioTestCase):
    async def test_unlink_revokes_mapping_and_is_idempotent(self):
        link = SimpleNamespace(id=11, website_user_id=7)

        class FakeDb:
            def __init__(self):
                self.deleted = []
                self.commits = 0

            async def delete(self, value):
                self.deleted.append(value)

            async def commit(self):
                self.commits += 1

        db = FakeDb()
        with patch(
            "app.api.v1.careerloop._link_for_user",
            AsyncMock(return_value=link),
        ):
            result = await unlink_careerloop(db, {"sub": "7"})
        self.assertEqual(db.deleted, [link])
        self.assertEqual(db.commits, 1)
        self.assertFalse(result["data"]["linked"])

        missing_db = FakeDb()
        with patch(
            "app.api.v1.careerloop._link_for_user",
            AsyncMock(return_value=None),
        ):
            result = await unlink_careerloop(missing_db, {"sub": "7"})
        self.assertEqual(missing_db.deleted, [])
        self.assertEqual(missing_db.commits, 0)
        self.assertFalse(result["data"]["linked"])

    async def test_deleted_upstream_identity_revokes_stale_mapping(self):
        link = SimpleNamespace(external_user_id="42")

        class FakeDb:
            def __init__(self):
                self.deleted = []
                self.commits = 0

            async def delete(self, value):
                self.deleted.append(value)

            async def commit(self):
                self.commits += 1

        db = FakeDb()
        with patch(
            "app.api.v1.careerloop.careerloop_bridge.get_passport",
            AsyncMock(side_effect=CareerLoopBridgeRejected("Account deleted", 410)),
        ):
            with self.assertRaises(HTTPException) as caught:
                await _fetch_passport(db, link)
        self.assertEqual(caught.exception.status_code, 410)
        self.assertEqual(db.deleted, [link])
        self.assertEqual(db.commits, 1)


class CareerLoopAdminAuditTests(unittest.IsolatedAsyncioTestCase):
    async def test_student_list_reports_real_total_and_truncation(self):
        link = SimpleNamespace(
            linked_at=None,
            last_sync_at=None,
        )
        user = SimpleNamespace(
            id=7,
            username="student",
            nickname="学生",
            major="软件工程",
            target_position="后端工程师",
        )

        class RowsResult:
            @staticmethod
            def all():
                return [(link, user)]

        class FakeDb:
            @staticmethod
            async def scalar(_statement):
                return 237

            @staticmethod
            async def execute(_statement):
                return RowsResult()

        result = await list_linked_students("", 200, FakeDb(), {"sub": "99"})
        data = result["data"]
        self.assertEqual(data["total"], 237)
        self.assertEqual(data["limit"], 200)
        self.assertTrue(data["truncated"])
        self.assertEqual(len(data["items"]), 1)

    async def test_successful_intervention_records_admin_actor_and_target(self):
        website_user = SimpleNamespace(
            id=7,
            username="student",
            nickname="学生",
            major="软件工程",
            target_position="后端工程师",
        )
        workflow = SimpleNamespace(id=31)

        class FakeDb:
            def __init__(self):
                self.added = []
                self.commits = 0

            async def get(self, _model, _identifier):
                return website_user

            async def scalar(self, _statement):
                return workflow

            def add(self, value):
                self.added.append(value)

            async def flush(self):
                return None

            async def commit(self):
                self.commits += 1

        db = FakeDb()
        analysis = {
            "market": {
                "skillGaps": [{"skill": "Linux", "count": 9}],
                "analyzedJobs": 18,
                "coverage": 35,
            }
        }
        with (
            patch(
                "app.api.v1.careerloop._required_link",
                AsyncMock(return_value=SimpleNamespace(external_user_id="42")),
            ),
            patch(
                "app.api.v1.careerloop._fetch_passport",
                AsyncMock(return_value=({}, None)),
            ),
            patch(
                "app.api.v1.careerloop.build_careerloop_analysis",
                AsyncMock(return_value=analysis),
            ),
            patch(
                "app.api.v1.careerloop.careerloop_bridge.create_intervention",
                AsyncMock(return_value={"created": True, "task": {"taskId": 88}}),
            ),
        ):
            result = await create_student_intervention(
                7,
                InterventionRequest(skill="Linux", dueDate=date(2026, 7, 26)),
                db,
                {"sub": "99", "role": "admin"},
            )

        run = next(value for value in db.added if isinstance(value, WorkflowRun))
        self.assertEqual(run.workflow_id, 31)
        self.assertEqual(run.user_id, 99)
        self.assertEqual(run.status, "success")
        self.assertEqual(run.input_payload["targetWebsiteUserId"], 7)
        self.assertEqual(run.admin_summary["adminUserId"], 99)
        self.assertEqual(run.admin_summary["workflowCode"], INTERVENTION_WORKFLOW_CODE)
        self.assertEqual(run.output_payload, {"delivered": True, "created": True, "taskId": 88})
        self.assertEqual(db.commits, 2)
        self.assertEqual(result["data"]["careerloop"]["task"]["taskId"], 88)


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
