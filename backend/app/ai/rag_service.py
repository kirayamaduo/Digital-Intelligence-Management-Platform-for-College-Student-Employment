"""RAG 知识库服务

把政策资讯等文档切片 → 轻量向量化（vector_store）→ 检索 → 注入 Prompt，
为「政策解读专员」等数字员工与用户端「政策问答」提供检索增强。
"""
from __future__ import annotations

import re
from typing import AsyncIterator

from sqlalchemy import select, delete, func
from sqlalchemy.ext.asyncio import AsyncSession

from . import vector_store
from ..models.models import KnowledgeChunk, DwdCareerArticles, VectorRecord

CHUNK_SIZE = 280
CHUNK_OVERLAP = 40
KB_REF = "kb_chunk"


def _split_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """按段落聚合 + 长度切片，尽量保持语义完整。"""
    text = (text or "").strip()
    if not text:
        return []
    paras = [p.strip() for p in re.split(r"\n+", text) if p.strip()]
    chunks: list[str] = []
    buf = ""
    for p in paras:
        if len(buf) + len(p) + 1 <= size:
            buf = f"{buf}\n{p}" if buf else p
        else:
            if buf:
                chunks.append(buf)
            # 段落本身超长则硬切
            while len(p) > size:
                chunks.append(p[:size])
                p = p[size - overlap:]
            buf = p
    if buf:
        chunks.append(buf)
    return chunks


async def rebuild_index(db: AsyncSession) -> dict:
    """重建知识库索引：清空旧切片与其向量，按文章重新切片并向量化。"""
    # 清旧
    old_ids = [r[0] for r in (await db.execute(select(KnowledgeChunk.id))).all()]
    if old_ids:
        await db.execute(
            delete(VectorRecord).where(
                VectorRecord.ref_type == KB_REF, VectorRecord.ref_id.in_(old_ids)
            )
        )
    await db.execute(delete(KnowledgeChunk))
    await db.commit()

    # 取文章
    articles = (await db.execute(select(DwdCareerArticles))).scalars().all()
    doc_count = 0
    chunk_count = 0
    for art in articles:
        body = art.content or art.summary or ""
        pieces = _split_text(body)
        if not pieces:
            continue
        doc_count += 1
        for i, piece in enumerate(pieces):
            chunk = KnowledgeChunk(
                source_type="article",
                source_id=art.id,
                doc_title=art.title,
                source=art.source or "",
                source_url=art.source_url or "",
                chunk_index=i,
                content=piece,
            )
            db.add(chunk)
            await db.flush()  # 拿到 chunk.id
            # 向量化：标题 + 切片内容，提升召回
            await vector_store.upsert(
                db, KB_REF, chunk.id, f"{art.title}\n{piece}", commit=False
            )
            chunk_count += 1
    await db.commit()
    return {"documents": doc_count, "chunks": chunk_count}


async def retrieve(db: AsyncSession, query: str, top_k: int = 4, min_score: float = 0.05) -> list[dict]:
    """检索与 query 最相关的知识切片。"""
    hits = await vector_store.search(db, KB_REF, query, top_k=top_k)
    if not hits:
        return []
    ids = [cid for cid, _ in hits]
    score_map = {cid: s for cid, s in hits}
    rows = (await db.execute(select(KnowledgeChunk).where(KnowledgeChunk.id.in_(ids)))).scalars().all()
    out = []
    for c in rows:
        score = score_map.get(c.id, 0.0)
        if score < min_score:
            continue
        out.append({
            "chunk_id": c.id,
            "doc_title": c.doc_title,
            "source": c.source,
            "source_url": c.source_url,
            "content": c.content,
            "score": round(score, 4),
        })
    out.sort(key=lambda x: x["score"], reverse=True)
    return out


async def answer(db: AsyncSession, question: str, top_k: int = 4) -> dict:
    """RAG 问答：检索 → 注入上下文 → LLM 生成，返回答案与引用来源。"""
    from .llm_service import llm_service

    chunks = await retrieve(db, question, top_k=top_k)
    if not chunks:
        return {
            "answer": "知识库中暂未检索到与该问题相关的政策资料。你可以换个说法，或让管理员补充资料后重建索引。",
            "sources": [],
            "used_rag": False,
        }

    prompt = build_answer_prompt(question, chunks)
    reply = await llm_service.chat(
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
        source="rag",
    )
    return {"answer": reply, "sources": sources_from_chunks(chunks), "used_rag": True}


def build_answer_prompt(question: str, chunks: list[dict]) -> str:
    context = "\n\n".join(
        f"[资料{i+1}] {c['doc_title']}（来源：{c['source'] or '未知'}）\n{c['content']}"
        for i, c in enumerate(chunks)
    )
    return (
        "你是就业政策解读专员。请严格依据下面提供的【参考资料】回答用户问题，"
        "用中文、条理清晰；如资料不足以回答，请明确说明并给出一般性建议，不要编造政策细节。"
        "不要使用 Markdown 粗体星号或装饰性符号，回答末尾不要罗列资料编号。\n\n"
        f"【参考资料】\n{context}\n\n"
        f"【用户问题】\n{question}"
    )


def sources_from_chunks(chunks: list[dict]) -> list[dict]:
    return [
        {"doc_title": c["doc_title"], "source": c["source"], "source_url": c["source_url"], "score": c["score"]}
        for c in chunks
    ]


async def answer_stream(db: AsyncSession, question: str, top_k: int = 4) -> AsyncIterator[str]:
    """Yield only answer text chunks. Call retrieve() separately when sources are needed."""
    from .llm_service import llm_service

    chunks = await retrieve(db, question, top_k=top_k)
    if not chunks:
        yield "知识库中暂未检索到与该问题相关的政策资料。你可以换个说法，或让管理员补充资料后重建索引。"
        return

    prompt = build_answer_prompt(question, chunks)
    async for chunk in llm_service.stream_chat(
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
        source="rag",
    ):
        yield chunk


async def stats(db: AsyncSession) -> dict:
    from ..core.config import settings

    chunk_count = await db.scalar(select(func.count(KnowledgeChunk.id))) or 0
    doc_count = await db.scalar(
        select(func.count(func.distinct(KnowledgeChunk.source_id)))
    ) or 0
    article_total = await db.scalar(select(func.count(DwdCareerArticles.id))) or 0
    return {
        "indexed_documents": doc_count,
        "total_chunks": chunk_count,
        "article_total": article_total,
        "embedding_backend": "ollama" if settings.OLLAMA_EMBEDDING_MODEL else "hash",
        "embedding_model": settings.OLLAMA_EMBEDDING_MODEL or "jieba+hash",
    }
