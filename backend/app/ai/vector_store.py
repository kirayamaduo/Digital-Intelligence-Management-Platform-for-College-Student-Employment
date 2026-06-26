"""零配置轻量向量库（纯 Python，无第三方数值依赖）。

不依赖外部 embedding 服务/大模型，也不需要 numpy：用 jieba 分词 + 哈希技巧
(hashing trick) 把文本映射到固定维度向量并 L2 归一化，再用纯 Python 算余弦。
向量持久化在 vector_records 表（JSON 列），适合本项目演示规模（千级）。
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


def embed(text: str) -> list[float]:
    """文本 → 归一化向量（list[float]，长度 DIM）。"""
    vec = [0.0] * DIM
    toks = _tokens(text)
    if not toks:
        return vec
    for tok in toks:
        h = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16)
        idx = h % DIM
        sign = 1.0 if (h >> 8) & 1 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]
    return vec


def cosine(a: Iterable[float], b: Iterable[float]) -> float:
    la, lb = list(a), list(b)
    if len(la) != len(lb) or not la:
        return 0.0
    return float(sum(x * y for x, y in zip(la, lb)))  # 已归一化，点积即余弦


async def upsert(db: AsyncSession, ref_type: str, ref_id: int, text: str, commit: bool = True) -> None:
    """写入/更新某条记录的向量。"""
    v = embed(text)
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
        rec.dim = DIM
    else:
        db.add(VectorRecord(ref_type=ref_type, ref_id=ref_id, text=text, vector=v, dim=DIM))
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
    qv = embed(query_text)
    if not any(qv):
        return []
    exclude_ids = exclude_ids or set()
    rows = (
        await db.execute(select(VectorRecord).where(VectorRecord.ref_type == ref_type))
    ).scalars().all()
    scored: list[tuple[int, float]] = []
    for r in rows:
        if r.ref_id in exclude_ids:
            continue
        vv = r.vector or []
        if len(vv) != DIM:
            continue
        scored.append((r.ref_id, cosine(qv, vv)))
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:top_k]


def user_profile_text(user) -> str:
    """把用户画像拼成用于向量化的文本。"""
    parts = [user.major, user.target_city, user.target_position, user.current_stage]
    skills = user.skills if isinstance(user.skills, list) else []
    return " ".join([p for p in parts if p] + [str(s) for s in skills])
