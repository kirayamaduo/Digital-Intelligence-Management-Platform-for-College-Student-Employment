"""Automatic vectorization loop for RAG-ready knowledge chunks."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Iterable

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..ai import vector_store
from ..models.models import (
    DwdCareerArticles,
    DwdJobPost,
    KnowledgeChunk,
    KnowledgeVector,
    OddsCollectedRecord,
    UserEvent,
)

CHUNK_SIZE = 900
CHUNK_OVERLAP = 120
EMBEDDING_MODEL = "local-hashing-v1"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _jsonable(value: dict[str, Any] | None) -> dict[str, Any]:
    if not value:
        return {}
    try:
        json.dumps(value, ensure_ascii=False)
        return value
    except TypeError:
        return {key: str(item) for key, item in value.items()}


def chunk_text(text: str, *, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    step = max(chunk_size - overlap, 1)
    while start < len(cleaned):
        chunk = cleaned[start : start + chunk_size].strip()
        if chunk:
            chunks.append(chunk)
        start += step
    return chunks


def job_text(job: DwdJobPost) -> str:
    salary = ""
    if job.salary_min or job.salary_max:
        salary = f"薪资 {job.salary_min or '?'}-{job.salary_max or '?'}K"
    return " ".join(
        part
        for part in [
            job.title,
            job.company,
            job.city,
            job.category,
            job.education,
            job.experience,
            salary,
            job.description,
        ]
        if part
    )


def article_text(article: DwdCareerArticles) -> str:
    tags = " ".join(str(tag) for tag in (article.tags or []))
    return " ".join(part for part in [article.title, article.summary, article.content, tags] if part)


def ods_text(record: OddsCollectedRecord) -> str:
    return record.raw_content or ""


def event_text(event: UserEvent) -> str:
    metadata = event.metadata_json if isinstance(event.metadata_json, dict) else {}
    bits = [
        f"事件类型: {event.event_type}",
        f"来源: {event.source}",
        event.content or "",
        str(metadata.get("url") or ""),
        str(metadata.get("title") or ""),
    ]
    return " ".join(part for part in bits if part)


async def _upsert_chunk(
    db: AsyncSession,
    *,
    source_type: str,
    source_id: int,
    chunk_index: int,
    title: str,
    content: str,
    source_url: str = "",
    metadata: dict[str, Any] | None = None,
) -> KnowledgeChunk:
    content_hash = _hash(content)
    chunk = (
        await db.execute(
            select(KnowledgeChunk).where(
                KnowledgeChunk.source_type == source_type,
                KnowledgeChunk.source_id == source_id,
                KnowledgeChunk.chunk_index == chunk_index,
            )
        )
    ).scalar_one_or_none()

    if chunk:
        if chunk.content_hash == content_hash and chunk.indexed_at:
            return chunk
        chunk.title = title[:300]
        chunk.content = content
        chunk.source_url = source_url[:500]
        chunk.metadata_json = _jsonable(metadata)
        chunk.content_hash = content_hash
        chunk.updated_at = _now()
    else:
        chunk = KnowledgeChunk(
            source_type=source_type,
            source_id=source_id,
            chunk_index=chunk_index,
            title=title[:300],
            content=content,
            source_url=source_url[:500],
            metadata_json=_jsonable(metadata),
            content_hash=content_hash,
        )
        db.add(chunk)
        await db.flush()

    vector = vector_store.embed(f"{title} {content}")
    kv = (
        await db.execute(
            select(KnowledgeVector).where(KnowledgeVector.chunk_id == chunk.id)
        )
    ).scalar_one_or_none()
    if kv:
        kv.vector = vector
        kv.dim = vector_store.DIM
        kv.embedding_model = EMBEDDING_MODEL
    else:
        db.add(
            KnowledgeVector(
                chunk_id=chunk.id,
                vector=vector,
                dim=vector_store.DIM,
                embedding_model=EMBEDDING_MODEL,
            )
        )
    chunk.indexed_at = _now()
    return chunk


async def index_document(
    db: AsyncSession,
    *,
    source_type: str,
    source_id: int,
    title: str,
    text: str,
    source_url: str = "",
    metadata: dict[str, Any] | None = None,
    commit: bool = False,
) -> int:
    chunks = chunk_text(text)
    count = 0
    for idx, chunk in enumerate(chunks):
        await _upsert_chunk(
            db,
            source_type=source_type,
            source_id=source_id,
            chunk_index=idx,
            title=title,
            content=chunk,
            source_url=source_url,
            metadata=metadata,
        )
        count += 1
    if commit:
        await db.commit()
    return count


async def index_jobs(db: AsyncSession, *, limit: int = 200, only_missing: bool = True) -> int:
    stmt = select(DwdJobPost).order_by(DwdJobPost.id.asc()).limit(limit)
    if only_missing:
        indexed_ids = select(KnowledgeChunk.source_id).where(KnowledgeChunk.source_type == "job")
        stmt = stmt.where(DwdJobPost.id.not_in(indexed_ids))
    jobs = (await db.execute(stmt)).scalars().all()
    count = 0
    for job in jobs:
        text = job_text(job)
        await vector_store.upsert(
            db,
            "job",
            job.id,
            text,
            commit=False,
        )
        count += await index_document(
            db,
            source_type="job",
            source_id=job.id,
            title=job.title,
            text=text,
            source_url=job.source_url or "",
            metadata={
                "company": job.company,
                "city": job.city,
                "category": job.category,
                "source": job.source,
                "rag_candidate": True,
            },
        )
    await db.commit()
    return count


async def index_articles(db: AsyncSession, *, limit: int = 200, only_missing: bool = True) -> int:
    stmt = select(DwdCareerArticles).order_by(DwdCareerArticles.id.asc()).limit(limit)
    if only_missing:
        indexed_ids = select(KnowledgeChunk.source_id).where(KnowledgeChunk.source_type == "article")
        stmt = stmt.where(DwdCareerArticles.id.not_in(indexed_ids))
    articles = (await db.execute(stmt)).scalars().all()
    count = 0
    for article in articles:
        text = article_text(article)
        await vector_store.upsert(
            db,
            "article",
            article.id,
            text,
            commit=False,
        )
        count += await index_document(
            db,
            source_type="article",
            source_id=article.id,
            title=article.title,
            text=text,
            source_url=article.source_url or "",
            metadata={
                "source": article.source,
                "tags": article.tags or [],
                "rag_candidate": True,
            },
        )
    await db.commit()
    return count


async def index_ods(db: AsyncSession, *, limit: int = 200, only_missing: bool = True) -> int:
    stmt = select(OddsCollectedRecord).order_by(OddsCollectedRecord.id.asc()).limit(limit)
    if only_missing:
        indexed_ids = select(KnowledgeChunk.source_id).where(KnowledgeChunk.source_type == "ods")
        stmt = stmt.where(OddsCollectedRecord.id.not_in(indexed_ids))
    records = (await db.execute(stmt)).scalars().all()
    count = 0
    for record in records:
        count += await index_document(
            db,
            source_type="ods",
            source_id=record.id,
            title=f"采集原文 #{record.id}",
            text=ods_text(record),
            source_url=record.url or "",
            metadata={
                "source_id": record.source_id,
                "processed": bool(record.processed),
                "rag_candidate": True,
            },
        )
    await db.commit()
    return count


async def index_user_events(db: AsyncSession, *, limit: int = 200, only_missing: bool = True) -> int:
    stmt = (
        select(UserEvent)
        .where(UserEvent.metadata_json["rag_candidate"].as_boolean() == True)  # noqa: E712
        .order_by(UserEvent.id.asc())
        .limit(limit)
    )
    if only_missing:
        indexed_ids = select(KnowledgeChunk.source_id).where(KnowledgeChunk.source_type == "user_event")
        stmt = stmt.where(UserEvent.id.not_in(indexed_ids))
    events = (await db.execute(stmt)).scalars().all()
    count = 0
    for event in events:
        count += await index_document(
            db,
            source_type="user_event",
            source_id=event.id,
            title=f"用户事件 {event.event_type}",
            text=event_text(event),
            source_url=(event.metadata_json or {}).get("url", "") if isinstance(event.metadata_json, dict) else "",
            metadata={
                **(event.metadata_json if isinstance(event.metadata_json, dict) else {}),
                "event_type": event.event_type,
                "user_id": event.user_id,
                "source": event.source,
            },
        )
    await db.commit()
    return count


async def index_all_pending(db: AsyncSession, *, limit_each: int = 200) -> dict[str, int]:
    return {
        "job": await index_jobs(db, limit=limit_each, only_missing=True),
        "article": await index_articles(db, limit=limit_each, only_missing=True),
        "ods": await index_ods(db, limit=limit_each, only_missing=True),
        "user_event": await index_user_events(db, limit=limit_each, only_missing=True),
    }


async def rebuild_all(db: AsyncSession, *, limit_each: int = 1000) -> dict[str, int]:
    vectors = (await db.execute(select(KnowledgeVector))).scalars().all()
    for vector in vectors:
        await db.delete(vector)
    chunks = (await db.execute(select(KnowledgeChunk))).scalars().all()
    for chunk in chunks:
        await db.delete(chunk)
    await db.commit()

    return {
        "job": await index_jobs(db, limit=limit_each, only_missing=False),
        "article": await index_articles(db, limit=limit_each, only_missing=False),
        "ods": await index_ods(db, limit=limit_each, only_missing=False),
        "user_event": await index_user_events(db, limit=limit_each, only_missing=False),
    }


async def search_knowledge(
    db: AsyncSession,
    query: str,
    *,
    top_k: int = 8,
    source_types: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    qv = vector_store.embed(query)
    if not any(qv):
        return []

    stmt = select(KnowledgeChunk, KnowledgeVector).join(
        KnowledgeVector, KnowledgeVector.chunk_id == KnowledgeChunk.id
    )
    if source_types:
        stmt = stmt.where(KnowledgeChunk.source_type.in_(list(source_types)))
    rows = (await db.execute(stmt.limit(2000))).all()
    scored = []
    for chunk, kv in rows:
        if len(kv.vector or []) != vector_store.DIM:
            continue
        scored.append((vector_store.cosine(qv, kv.vector), chunk))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [
        {
            "score": round(score, 4),
            "chunk_id": chunk.id,
            "source_type": chunk.source_type,
            "source_id": chunk.source_id,
            "title": chunk.title,
            "content": chunk.content,
            "source_url": chunk.source_url,
            "metadata": chunk.metadata_json or {},
        }
        for score, chunk in scored[:top_k]
    ]


# 政策问答只应基于权威政策资讯，需排除被归类为资讯库的技术趋势/开源项目内容。
POLICY_EXCLUDE_SOURCES = {"github", "arxiv"}
POLICY_EXCLUDE_TAGS = {"技术趋势", "开源项目", "github", "arxiv", "周刊"}
POLICY_MIN_SCORE = 0.05


def _is_policy_chunk(hit: dict[str, Any]) -> bool:
    """判断一条 article 切片是否属于真实政策资讯（排除技术趋势/开源项目噪声）。"""
    meta = hit.get("metadata") or {}
    source = str(meta.get("source") or "").strip().lower()
    if any(bad in source for bad in POLICY_EXCLUDE_SOURCES):
        return False
    tags = meta.get("tags") or []
    for tag in tags:
        if str(tag).strip().lower() in POLICY_EXCLUDE_TAGS:
            return False
    return True


async def search_policy(
    db: AsyncSession,
    query: str,
    *,
    top_k: int = 4,
    min_score: float = POLICY_MIN_SCORE,
) -> list[dict[str, Any]]:
    """政策问答专用检索：限定政策资讯域 + 去重 + 相似度阈值。

    相比通用 search_knowledge，这里：
    1) 只在 article（政策资讯）来源中检索，避免召回岗位/采集原文/用户事件等噪声；
    2) 过滤掉被归类为技术趋势/开源项目的非政策资讯；
    3) 按文档（source_id）去重，每篇政策只保留得分最高的切片；
    4) 丢弃相似度低于阈值的弱相关结果。
    """
    raw = await search_knowledge(
        db, query, top_k=max(top_k * 8, 24), source_types=["article"]
    )
    results: list[dict[str, Any]] = []
    seen_docs: set[int] = set()
    for hit in raw:
        if hit["score"] < min_score:
            continue
        if not _is_policy_chunk(hit):
            continue
        doc_id = hit["source_id"]
        if doc_id in seen_docs:
            continue
        seen_docs.add(doc_id)
        results.append(hit)
        if len(results) >= top_k:
            break
    return results


async def knowledge_stats(db: AsyncSession) -> dict[str, Any]:
    total_chunks = await db.scalar(select(func.count(KnowledgeChunk.id))) or 0
    total_vectors = await db.scalar(select(func.count(KnowledgeVector.id))) or 0
    by_type_rows = (
        await db.execute(
            select(KnowledgeChunk.source_type, func.count(KnowledgeChunk.id))
            .group_by(KnowledgeChunk.source_type)
        )
    ).all()
    return {
        "chunks": total_chunks,
        "vectors": total_vectors,
        "total_chunks": total_chunks,
        "total_vectors": total_vectors,
        "by_type": {row[0]: row[1] for row in by_type_rows},
    }
