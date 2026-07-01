"""零配置轻量向量库（纯 Python，无第三方数值依赖）。

默认：jieba 分词 + 哈希技巧 (hashing trick) 向量化。
可选：配置 OLLAMA_EMBEDDING_MODEL 后，优先使用 Ollama 本地 Embedding 模型
（如 nomic-embed-text），与 PDF 课程中 RAG 的 Embedding Model 步骤一致。
"""
from __future__ import annotations

import hashlib
import math
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.models import VectorRecord

DIM = 256


def _tokens(text: str) -> list[str]:
    text = (text or "").strip()
    if not text:
        return []
    try:
        import jieba
        toks = [t.strip() for t in jieba.lcut(text) if t.strip()]
    except Exception:
        toks = text.split()
    # 补充字符 bigram，增强短文本/未登录词鲁棒性
    compact = "".join(text.split())
    bigrams = [compact[i : i + 2] for i in range(len(compact) - 1)]
    return toks + bigrams


def tokenize(text: str) -> list[str]:
    """纯分词（不含 bigram），用于关键词提取等对噪声更敏感的场景。"""
    text = (text or "").strip()
    if not text:
        return []
    try:
        import jieba
        return [t.strip() for t in jieba.lcut(text) if t.strip()]
    except Exception:
        return text.split()


def embed(text: str) -> list[float]:
    """文本 → 归一化哈希向量（list[float]，长度 DIM）。"""
    vec = [0.0] * DIM
    toks = _tokens(text)
    if not toks:
        return vec
    for tok in toks:
        h = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16)
        idx = h % DIM
        sign = 1.0 if (h >> 8) & 1 else -1.0
        vec[idx] += sign
    return _normalize(vec)


def _normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        return [v / norm for v in vec]
    return vec


async def embed_text(text: str) -> tuple[list[float], str]:
    """向量化文本：优先 Ollama Embedding，失败则回退哈希向量。"""
    from ..core.config import settings

    if settings.OLLAMA_EMBEDDING_MODEL:
        from .llm_service import llm_service
        ollama_vec = await llm_service.embed_text(text)
        if ollama_vec:
            return _normalize(ollama_vec), f"ollama:{settings.OLLAMA_EMBEDDING_MODEL}"
    return embed(text), "hash"


def cosine(a: Iterable[float], b: Iterable[float]) -> float:
    la, lb = list(a), list(b)
    if len(la) != len(lb) or not la:
        return 0.0
    return float(sum(x * y for x, y in zip(la, lb)))  # 已归一化，点积即余弦


async def upsert(db: AsyncSession, ref_type: str, ref_id: int, text: str, commit: bool = True) -> None:
    """写入/更新某条记录的向量。"""
    v, backend = await embed_text(text)
    dim = len(v)
    rec = (
        await db.execute(
            select(VectorRecord).where(
                VectorRecord.ref_type == ref_type, VectorRecord.ref_id == ref_id
            )
        )
    ).scalar_one_or_none()
    if rec:
        rec.text = text
        rec.vector = v
        rec.dim = dim
        rec.backend = backend
    else:
        db.add(VectorRecord(ref_type=ref_type, ref_id=ref_id, text=text, vector=v, dim=dim, backend=backend))
    if commit:
        await db.commit()


async def get_vector(db: AsyncSession, ref_type: str, ref_id: int) -> list[float] | None:
    rec = (
        await db.execute(
            select(VectorRecord).where(
                VectorRecord.ref_type == ref_type, VectorRecord.ref_id == ref_id
            )
        )
    ).scalar_one_or_none()
    return rec.vector if rec else None


async def search(
    db: AsyncSession,
    ref_type: str,
    query_text: str,
    top_k: int = 10,
    exclude_ids: set[int] | None = None,
) -> list[tuple[int, float]]:
    """返回 [(ref_id, score)]，按相似度降序。"""
    qv, _ = await embed_text(query_text)
    if not any(qv):
        return []
    q_dim = len(qv)
    exclude_ids = exclude_ids or set()
    rows = (
        await db.execute(select(VectorRecord).where(VectorRecord.ref_type == ref_type))
    ).scalars().all()
    scored: list[tuple[int, float]] = []
    for r in rows:
        if r.ref_id in exclude_ids:
            continue
        vv = r.vector or []
        if len(vv) != q_dim:
            continue
        scored.append((r.ref_id, cosine(qv, vv)))
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:top_k]


def user_profile_text(user, extra_keywords: list[str] | None = None) -> str:
    """把用户画像拼成用于向量化的文本。

    extra_keywords：最近行为兴趣关键词（如搜索过的岗位/城市关键词），
    让向量不止反映静态画像，也能捕捉近期动态兴趣。
    """
    parts = [user.major, user.target_city, user.target_position, user.current_stage]
    skills = user.skills if isinstance(user.skills, list) else []
    text = " ".join([p for p in parts if p] + [str(s) for s in skills])
    if extra_keywords:
        text = f"{text} {' '.join(str(k) for k in extra_keywords)}".strip()
    return text


def room_text(room) -> str:
    """把讨论群的名称/简介/标签拼成用于向量化的文本。"""
    parts = [room.name, room.description]
    tags = room.tags if isinstance(room.tags, list) else []
    return " ".join([p for p in parts if p] + [str(t) for t in tags])
