#!/usr/bin/env python
"""Seed realistic data and verify the persona/RAG business loop.

Usage:
    python scripts/verify_persona_knowledge_loop.py
    python scripts/verify_persona_knowledge_loop.py --keep-db
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _make_db_url(keep_db: bool) -> tuple[str, str]:
    if keep_db:
        path = ROOT / "persona_knowledge_verify.db"
        if path.exists():
            path.unlink()
    else:
        fd, raw = tempfile.mkstemp(prefix="career_loop_", suffix=".db")
        os.close(fd)
        path = Path(raw)
    return f"sqlite+aiosqlite:///{path.as_posix()}", str(path)


parser = argparse.ArgumentParser()
parser.add_argument("--keep-db", action="store_true", help="Keep the verification database for inspection.")
args = parser.parse_args()
DB_URL, DB_PATH = _make_db_url(args.keep_db)
os.environ["DATABASE_URL"] = DB_URL
os.environ.setdefault("DEBUG", "false")
os.environ.setdefault(
    "SECRET_KEY",
    "verification-only-key-0123456789abcdef0123456789abcdef",
)

TEST_ADMIN_PASSWORD = "verification-only-admin-password"
TEST_STUDENT_PASSWORD = "verification-only-student-password"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from app.ai.agent_memory_service import agent_memory_service  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.database import async_session_factory, close_db, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.models import (  # noqa: E402
    Agent,
    DataSource,
    DwdCareerArticles,
    DwdJobPost,
    KnowledgeChunk,
    User,
    UserRole,
)
from app.services.knowledge_index_service import index_all_pending, search_knowledge  # noqa: E402
from app.services.user_event_service import process_user_events, record_many  # noqa: E402
from app.skills import builtin_skills  # noqa: F401,E402


checks: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, ok, detail))
    status = "PASS" if ok else "FAIL"
    suffix = f" - {detail}" if detail else ""
    print(f"[{status}] {name}{suffix}")


async def seed_and_verify() -> None:
    await init_db()
    async with async_session_factory() as db:
        migration_rows = (
            await db.execute(text("SELECT revision FROM schema_migrations"))
        ).fetchall()
        revisions = {row[0] for row in migration_rows}
        check("migration recorded", "20260629_001_persona_knowledge_loop" in revisions)

        admin = User(
            username="admin",
            email="admin@example.com",
            hashed_password=hash_password(TEST_ADMIN_PASSWORD),
            nickname="管理员",
            role=UserRole.ADMIN,
            major="计算机科学与技术",
            target_city="成都",
            target_position="数据分析师",
            skills=["SQL", "Python"],
        )
        student = User(
            username="liuming",
            email="liuming@example.com",
            hashed_password=hash_password(TEST_STUDENT_PASSWORD),
            nickname="刘明",
            role=UserRole.USER,
            major="信息管理与信息系统",
            target_city="成都",
            target_position="数据分析师",
            current_stage="应届生",
            skills=["Excel", "SQL"],
        )
        data_agent = Agent(
            name="验收数据分析员",
            role_type="data_analyst",
            system_prompt="你是就业数据分析员，回答必须结合知识库片段。",
            skills=["search_knowledge_base", "query_career_data"],
            model="deepseek-chat",
            temperature=0.4,
            status="active",
        )
        source = DataSource(
            name="成都高新区就业服务中心",
            url="https://example.edu.cn/chengdu/jobs",
            scraper_type="static",
            frequency="daily",
            status="active",
        )
        db.add_all([admin, student, data_agent, source])
        await db.flush()

        db.add_all(
            [
                DwdJobPost(
                    title="数据分析实习生",
                    company="成都智造科技有限公司",
                    salary_min=6,
                    salary_max=10,
                    city="成都",
                    education="本科",
                    experience="应届/实习",
                    category="数据分析",
                    description="负责业务指标体系、SQL 取数、Python 清洗、可视化看板和用户增长分析。",
                    source="成都高新区就业服务中心",
                    source_url="https://example.edu.cn/jobs/data-analyst-intern",
                    publish_date=date.today(),
                ),
                DwdJobPost(
                    title="AI 产品运营助理",
                    company="四川云舟智能",
                    salary_min=7,
                    salary_max=12,
                    city="成都",
                    education="本科",
                    experience="应届",
                    category="产品运营",
                    description="参与 AI 应用用户调研、知识库运营、提示词评测和数据复盘。",
                    source="成都高新区就业服务中心",
                    source_url="https://example.edu.cn/jobs/ai-product-ops",
                    publish_date=date.today(),
                ),
                DwdCareerArticles(
                    title="成都市高校毕业生就业见习补贴政策",
                    summary="面向离校未就业高校毕业生提供就业见习、岗位推荐和补贴支持。",
                    content="成都市鼓励企业开发数据分析、软件开发、智能制造等见习岗位，符合条件可申请就业见习补贴。",
                    source="成都人社",
                    source_url="https://example.gov.cn/policy/internship-subsidy",
                    publish_date=date.today(),
                    tags=["就业见习", "高校毕业生", "成都"],
                ),
            ]
        )
        await db.flush()

        await record_many(
            db,
            user_id=student.id,
            auto_process=False,
            events=[
                {
                    "event_type": "resume_upload",
                    "content": "刘明，信息管理专业，熟悉 SQL、Python、Tableau，做过校园招聘数据分析项目。",
                    "source": "verify_script",
                    "metadata": {"rag_candidate": True, "title": "数据分析简历"},
                },
                {
                    "event_type": "search_query",
                    "content": "成都 数据分析 实习 SQL Python 可视化 面试",
                    "source": "verify_script",
                    "metadata": {"rag_candidate": True},
                },
                {
                    "event_type": "job_view",
                    "content": "查看数据分析实习生岗位，重点关注 SQL、Python 和业务指标。",
                    "source": "verify_script",
                    "metadata": {"rag_candidate": True, "action": "view_job", "title": "数据分析实习生"},
                },
                {
                    "event_type": "chat_message",
                    "content": "我想留在成都做数据分析，期望 8K 到 12K，希望能做业务增长方向。",
                    "source": "verify_script",
                    "metadata": {"rag_candidate": True},
                },
                {
                    "event_type": "job_apply_click",
                    "content": "点击投递成都智造科技有限公司数据分析实习生。",
                    "source": "verify_script",
                    "metadata": {"rag_candidate": True, "action": "apply_job", "title": "数据分析实习生"},
                },
            ],
        )
        persona_result = await process_user_events(db, user_id=student.id)
        check("persona events processed", persona_result.get("processed", 0) >= 5, str(persona_result))

        indexed = await index_all_pending(db, limit_each=50)
        total_indexed = sum(indexed.values())
        check("knowledge indexed", total_indexed > 0, str(indexed))

        hits = await search_knowledge(db, "成都 数据分析 SQL Python 就业见习", top_k=5)
        check("knowledge search returns hits", len(hits) > 0, f"hits={len(hits)}")
        check(
            "knowledge search has real seed content",
            any("数据分析" in (hit.get("content") or "") for hit in hits),
        )

        context = await agent_memory_service.build_context(
            db=db,
            agent=data_agent,
            user_id=student.id,
        )
        check("agent exposes knowledge tool", any(t["function"]["name"] == "search_knowledge_base" for t in context.tools))
        check("agent system prompt includes profile", "专业" in context.system_prompt or "目标" in context.system_prompt)

        chunk_count = await db.scalar(select(text("count(*)")).select_from(KnowledgeChunk.__table__))
        check("knowledge chunks persisted", (chunk_count or 0) > 0, f"chunks={chunk_count}")
        await db.commit()


def verify_admin_status_api() -> None:
    with TestClient(app) as client:
        login = client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": TEST_ADMIN_PASSWORD},
        ).json()
        token = (login.get("data") or {}).get("access_token")
        check("admin login", bool(token), str(login)[:160])
        headers = {"Authorization": f"Bearer {token}"}
        status = client.get("/api/v1/admin/workflows/status", headers=headers).json()
        data = status.get("data") or {}
        check("workflow status api", status.get("code") == 200, str(status)[:160])
        check("status shows persona events", (data.get("persona") or {}).get("total_events", 0) >= 5)
        check("status shows knowledge chunks", (data.get("knowledge") or {}).get("total_chunks", 0) > 0)


async def main() -> int:
    try:
        await seed_and_verify()
        verify_admin_status_api()
    finally:
        await close_db()
        if not args.keep_db:
            try:
                os.remove(DB_PATH)
            except OSError:
                pass

    passed = sum(1 for _, ok, _ in checks if ok)
    print(f"\n==== {passed}/{len(checks)} checks passed ====")
    if args.keep_db:
        print(f"Verification DB kept at: {DB_PATH}")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
