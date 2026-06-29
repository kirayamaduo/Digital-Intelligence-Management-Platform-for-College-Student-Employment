"""全站智能搜索与搜索增强问答 — /api/v1/search."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...ai import vector_store
from ...ai.llm_service import llm_service
from ...core.security import get_current_user
from ...db.database import async_session_factory, get_db
from ...models.models import (
    Agent,
    ChatRoom,
    DataQueryLog,
    DwdCareerArticles,
    DwdJobPost,
    KnowledgeChunk,
    Resume,
)
from ...schemas.schemas import ApiResponse
from .stream_utils import SSE_HEADERS, sse

router = APIRouter(prefix="/api/v1/search", tags=["全站搜索"])


@dataclass
class SearchItem:
    type: str
    type_label: str
    id: int
    title: str
    summary: str = ""
    subtitle: str = ""
    url: str = ""
    external_url: str = ""
    score: float = 0.0
    meta: dict[str, Any] | None = None

    def as_dict(self) -> dict:
        return {
            "type": self.type,
            "type_label": self.type_label,
            "id": self.id,
            "title": self.title,
            "summary": self.summary,
            "subtitle": self.subtitle,
            "url": self.url,
            "external_url": self.external_url,
            "score": round(float(self.score), 4),
            "meta": self.meta or {},
        }


class SearchAnswerBody(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    limit: int = Field(10, ge=3, le=20)


def _keywords(q: str) -> list[str]:
    words = [w.strip() for w in q.replace("，", " ").replace(",", " ").split() if w.strip()]
    return words[:5] or [q.strip()]


def _contains_score(text: str, query: str) -> float:
    text = (text or "").lower()
    query = (query or "").lower().strip()
    if not query:
        return 0
    score = 0.0
    if query in text:
        score += 1.0
    for word in _keywords(query):
        if word.lower() in text:
            score += 0.35
    return score


def _where_like(*cols, query: str):
    terms = _keywords(query)
    clauses = []
    for term in terms:
        like = f"%{term}%"
        clauses.extend(col.like(like) for col in cols)
    return or_(*clauses)


def _job_text(j: DwdJobPost) -> str:
    return " ".join(str(x or "") for x in [
        j.title, j.company, j.city, j.district, j.category, j.education, j.experience, j.description,
    ])


def _article_text(a: DwdCareerArticles) -> str:
    tags = " ".join(str(t) for t in (a.tags or []))
    return " ".join(str(x or "") for x in [a.title, a.summary, a.content, a.source, tags])


async def _search_jobs(db: AsyncSession, query: str, limit: int) -> list[SearchItem]:
    stmt = (
        select(DwdJobPost)
        .where(_where_like(
            DwdJobPost.title, DwdJobPost.company, DwdJobPost.city,
            DwdJobPost.category, DwdJobPost.description,
            query=query,
        ))
        .order_by(DwdJobPost.created_at.desc())
        .limit(limit)
    )
    rows = (await db.execute(stmt)).scalars().all()
    out = []
    for j in rows:
        salary = ""
        if j.salary_min or j.salary_max:
            salary = f"{int(j.salary_min or 0) or ''}-{int(j.salary_max or 0) or ''}K".strip("-")
        out.append(SearchItem(
            type="job",
            type_label="岗位",
            id=j.id,
            title=j.title,
            subtitle=" · ".join(x for x in [j.company, j.city, j.category, salary] if x),
            summary=(j.description or j.experience or "点击查看岗位详情")[:180],
            url=f"/jobs/{j.id}",
            score=1.2 + _contains_score(_job_text(j), query),
            meta={"city": j.city, "company": j.company, "category": j.category},
        ))
    return out


async def _search_articles(db: AsyncSession, query: str, limit: int) -> list[SearchItem]:
    stmt = (
        select(DwdCareerArticles)
        .where(_where_like(
            DwdCareerArticles.title, DwdCareerArticles.summary,
            DwdCareerArticles.content, DwdCareerArticles.source,
            query=query,
        ))
        .order_by(DwdCareerArticles.created_at.desc())
        .limit(limit)
    )
    rows = (await db.execute(stmt)).scalars().all()
    out = []
    for a in rows:
        out.append(SearchItem(
            type="article",
            type_label="政策资讯",
            id=a.id,
            title=a.title,
            subtitle=a.source or "平台资讯",
            summary=(a.summary or a.content or "")[:180],
            url="/policy",
            external_url=a.source_url or "",
            score=1.1 + _contains_score(_article_text(a), query),
            meta={"tags": a.tags or []},
        ))
    return out


async def _search_knowledge(db: AsyncSession, query: str, limit: int) -> list[SearchItem]:
    raw_hits = await vector_store.search(db, "kb_chunk", query, top_k=limit)
    compact_query = "".join(query.split())
    min_score = 0.16 if len(compact_query) <= 4 else 0.24
    hits = [(ref_id, score) for ref_id, score in raw_hits if score >= min_score]
    if not hits:
        stmt = (
            select(KnowledgeChunk)
            .where(_where_like(KnowledgeChunk.doc_title, KnowledgeChunk.content, query=query))
            .limit(limit)
        )
        rows = (await db.execute(stmt)).scalars().all()
        return [
            SearchItem(
                type="knowledge",
                type_label="知识片段",
                id=c.id,
                title=c.doc_title,
                subtitle=c.source or "知识库",
                summary=(c.content or "")[:180],
                url="/policy",
                external_url=c.source_url or "",
                score=0.9 + _contains_score(f"{c.doc_title} {c.content}", query),
                meta={"chunk_index": c.chunk_index},
            )
            for c in rows
        ]
    ids = [ref_id for ref_id, _ in hits]
    score_map = {ref_id: score for ref_id, score in hits}
    rows = (await db.execute(select(KnowledgeChunk).where(KnowledgeChunk.id.in_(ids)))).scalars().all()
    rows.sort(key=lambda c: score_map.get(c.id, 0), reverse=True)
    return [
        SearchItem(
            type="knowledge",
            type_label="知识片段",
            id=c.id,
            title=c.doc_title,
            subtitle=c.source or "知识库",
            summary=(c.content or "")[:180],
            url="/policy",
            external_url=c.source_url or "",
            score=0.8 + score_map.get(c.id, 0),
            meta={"chunk_index": c.chunk_index},
        )
        for c in rows
    ]


async def _search_rooms_agents(db: AsyncSession, query: str, limit: int) -> list[SearchItem]:
    rooms = (await db.execute(
        select(ChatRoom)
        .where(ChatRoom.is_active == True)  # noqa: E712
        .where(_where_like(ChatRoom.name, ChatRoom.description, query=query))
        .order_by(ChatRoom.created_at.desc())
        .limit(limit)
    )).scalars().all()
    agents = (await db.execute(
        select(Agent)
        .where(Agent.status == "active")
        .where(_where_like(Agent.name, Agent.role_type, Agent.system_prompt, query=query))
        .order_by(Agent.created_at.desc())
        .limit(limit)
    )).scalars().all()
    out = [
        SearchItem(
            type="room",
            type_label="讨论组",
            id=r.id,
            title=r.name,
            subtitle="、".join(r.tags or []) or "讨论交流",
            summary=r.description or "进入讨论区查看",
            url="/chat",
            score=0.75 + _contains_score(f"{r.name} {r.description} {' '.join(r.tags or [])}", query),
        )
        for r in rooms
    ]
    out.extend(
        SearchItem(
            type="agent",
            type_label="数字员工",
            id=a.id,
            title=a.name,
            subtitle=a.role_type,
            summary=(a.system_prompt or "")[:180],
            url="/agents",
            score=0.75 + _contains_score(f"{a.name} {a.role_type} {a.system_prompt}", query),
        )
        for a in agents
    )
    return out


async def _search_private(db: AsyncSession, query: str, user_id: int, limit: int) -> list[SearchItem]:
    resumes = (await db.execute(
        select(Resume)
        .where(Resume.user_id == user_id)
        .where(_where_like(
            Resume.title, Resume.intended_position, Resume.education,
            Resume.experience, Resume.projects, Resume.skill_text,
            query=query,
        ))
        .order_by(Resume.updated_at.desc())
        .limit(limit)
    )).scalars().all()
    logs = (await db.execute(
        select(DataQueryLog)
        .where(DataQueryLog.user_id == user_id)
        .where(_where_like(DataQueryLog.question, DataQueryLog.explanation, query=query))
        .order_by(DataQueryLog.created_at.desc())
        .limit(limit)
    )).scalars().all()
    out = [
        SearchItem(
            type="resume",
            type_label="我的简历",
            id=r.id,
            title=r.title or "未命名简历",
            subtitle=r.intended_position or "简历优化",
            summary=(r.projects or r.experience or r.skill_text or "")[:180],
            url="/resume",
            score=0.95 + _contains_score(" ".join(str(x or "") for x in [
                r.title, r.intended_position, r.education, r.experience, r.projects, r.skill_text,
            ]), query),
        )
        for r in resumes
    ]
    out.extend(
        SearchItem(
            type="query_log",
            type_label="问数历史",
            id=l.id,
            title=l.question,
            subtitle="成功" if l.status == "success" else "失败",
            summary=(l.explanation or l.error_message or "")[:180],
            url="/query",
            score=0.85 + _contains_score(f"{l.question} {l.explanation}", query),
        )
        for l in logs
    )
    return out


async def unified_search(db: AsyncSession, query: str, user_id: int, limit: int = 20) -> list[dict]:
    per_type = max(4, min(12, limit))
    batches = [
        await _search_jobs(db, query, per_type),
        await _search_articles(db, query, per_type),
        await _search_knowledge(db, query, per_type),
        await _search_rooms_agents(db, query, per_type),
        await _search_private(db, query, user_id, per_type),
    ]
    dedup: dict[tuple[str, int], SearchItem] = {}
    for item in [x for batch in batches for x in batch]:
        key = (item.type, item.id)
        if key not in dedup or item.score > dedup[key].score:
            dedup[key] = item
    items = sorted(dedup.values(), key=lambda x: x.score, reverse=True)[:limit]
    return [item.as_dict() for item in items]


@router.get("", response_model=ApiResponse)
async def global_search(
    q: str = Query(..., min_length=1, max_length=120),
    limit: int = Query(20, ge=5, le=50),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    items = await unified_search(db, q.strip(), int(current_user["sub"]), limit)
    counts: dict[str, int] = {}
    for item in items:
        counts[item["type"]] = counts.get(item["type"], 0) + 1
    return ApiResponse(data={"query": q.strip(), "items": items, "counts": counts})


@router.post("/answer/stream")
async def search_answer_stream(
    body: SearchAnswerBody,
    current_user: dict = Depends(get_current_user),
):
    question = body.question.strip()
    user_id = int(current_user["sub"])

    async def event_stream():
        async with async_session_factory() as db:
            items = await unified_search(db, question, user_id, body.limit)
            yield sse("sources", {"items": items})
            if not items:
                msg = "没有检索到足够相关的站内内容。建议换成岗位、城市、政策名称或技能关键词再试。"
                yield sse("delta", {"text": msg})
                yield sse("done", {"answer": msg, "items": []})
                return
            context = "\n\n".join(
                f"[{idx + 1}] {item['type_label']}｜{item['title']}｜{item.get('subtitle') or ''}\n{item.get('summary') or ''}"
                for idx, item in enumerate(items[:10])
            )
            prompt = (
                "你是大学生就业数智平台的搜索助手。请基于【站内检索结果】回答用户问题。"
                "如果结果不足，请明确说明不足，不要编造；输出中文、结构清晰、可执行。"
                "不要使用 Markdown 粗体星号或装饰性符号。\n\n"
                f"【用户问题】\n{question}\n\n"
                f"【站内检索结果】\n{context}"
            )
            answer_parts: list[str] = []
            async for chunk in llm_service.stream_chat(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.35,
                source="search",
            ):
                answer_parts.append(chunk)
                yield sse("delta", {"text": chunk})
            yield sse("done", {"answer": "".join(answer_parts), "items": items})

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers=SSE_HEADERS)
