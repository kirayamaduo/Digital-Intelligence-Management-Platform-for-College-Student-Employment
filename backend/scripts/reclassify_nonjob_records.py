#!/usr/bin/env python
"""清理岗位库中的「非岗位」记录（如 GitHub 开源项目 / 教程 / 论文等）。

历史数据中，GitHub Trending 等来源曾被当成「岗位」入库，导致岗位列表/岗位雷达
混入开源项目、教程等非招聘内容。本脚本用 cleaner.looks_like_job 复核全部
DwdJobPost，将判定为「非岗位」的记录迁移到资讯库（DwdCareerArticles，按 source_url 去重），
并从岗位库及其向量/知识库索引中清除。

用法：
    python scripts/reclassify_nonjob_records.py            # 预演（dry-run，不改库）
    python scripts/reclassify_nonjob_records.py --apply    # 实际执行
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import date
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import delete, select  # noqa: E402

from app.db.database import async_session_factory, close_db, init_db  # noqa: E402
from app.models.models import (  # noqa: E402
    DataSource,
    DwdCareerArticles,
    DwdJobPost,
    KnowledgeChunk,
    KnowledgeVector,
    VectorRecord,
)
from app.services.cleaner import looks_like_job  # noqa: E402


def _tags_for(source: str) -> list[str]:
    s = (source or "").lower()
    if "github" in s:
        return ["技术趋势", "开源项目", "GitHub"]
    if "arxiv" in s or "论文" in s:
        return ["技术趋势", "论文"]
    return ["技术趋势", source or "资讯"]


async def main(apply: bool) -> None:
    await init_db()
    async with async_session_factory() as db:
        jobs = (await db.execute(select(DwdJobPost))).scalars().all()
        non_jobs = [
            j for j in jobs
            if not looks_like_job(
                j.title or "",
                category=j.category or "",
                salary_min=j.salary_min,
                salary_max=j.salary_max,
                experience=j.experience or "",
                education=j.education or "",
                company=j.company or "",
                source=j.source or "",
            )
        ]

        print(f"岗位库总记录：{len(jobs)}")
        print(f"判定为非岗位：{len(non_jobs)}")
        for j in non_jobs[:30]:
            print(f"  - #{j.id} [{j.source}] {j.title[:70]}")
        if len(non_jobs) > 30:
            print(f"  … 其余 {len(non_jobs) - 30} 条略")

        if not non_jobs:
            print("没有需要清理的非岗位记录。")
            await close_db()
            return

        if not apply:
            print("\n[dry-run] 未改动数据库。确认无误后加 --apply 执行迁移与清除。")
            await close_db()
            return

        # 迁移到资讯库（按 source_url 去重）
        existing_urls = {
            row[0]
            for row in (
                await db.execute(select(DwdCareerArticles.source_url))
            ).all()
            if row[0]
        }
        migrated = 0
        for j in non_jobs:
            url = j.source_url or ""
            if url and url in existing_urls:
                continue
            summary = (j.description or "").strip() or (j.title or "")
            db.add(DwdCareerArticles(
                title=(j.title or "")[:300],
                summary=summary[:500],
                source=j.source or "资讯",
                source_url=url,
                publish_date=j.publish_date or date.today(),
                tags=_tags_for(j.source or ""),
            ))
            if url:
                existing_urls.add(url)
            migrated += 1

        ids = [j.id for j in non_jobs]
        # 清除岗位库的向量与知识库索引
        chunk_ids = [
            row[0]
            for row in (
                await db.execute(
                    select(KnowledgeChunk.id).where(
                        KnowledgeChunk.source_type == "job",
                        KnowledgeChunk.source_id.in_(ids),
                    )
                )
            ).all()
        ]
        if chunk_ids:
            await db.execute(delete(KnowledgeVector).where(KnowledgeVector.chunk_id.in_(chunk_ids)))
            await db.execute(delete(KnowledgeChunk).where(KnowledgeChunk.id.in_(chunk_ids)))
        await db.execute(delete(VectorRecord).where(VectorRecord.ref_type == "job", VectorRecord.ref_id.in_(ids)))
        await db.execute(delete(DwdJobPost).where(DwdJobPost.id.in_(ids)))

        # 修正历史数据源类型：GitHub 趋势不再当作岗位源
        gh_sources = (
            await db.execute(
                select(DataSource).where(DataSource.url.like("%github.com/trending%"))
            )
        ).scalars().all()
        for s in gh_sources:
            if s.scraper_type in ("job", "real_job", "mock_job"):
                s.scraper_type = "static"

        await db.commit()
        print(f"\n已删除岗位记录：{len(ids)}，迁移到资讯库：{migrated}，"
              f"清理知识切片：{len(chunk_ids)}，修正 GitHub 数据源：{len(gh_sources)}")

    await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="清理岗位库中的非岗位记录。")
    parser.add_argument("--apply", action="store_true", help="实际执行（默认仅预演 dry-run）。")
    args = parser.parse_args()
    asyncio.run(main(args.apply))
