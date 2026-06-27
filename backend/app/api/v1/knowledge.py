"""知识库 / RAG 路由 — /api/v1/knowledge

- 用户端：政策问答（检索增强问答），需登录
- 管理端：知识库统计、切片列表、重建索引，需管理员
"""
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import get_current_user, require_admin
from ...db.database import get_db
from ...models.models import KnowledgeChunk
from ...schemas.schemas import ApiResponse
from ...ai import rag_service

router = APIRouter(prefix="/api/v1/knowledge", tags=["知识库/RAG"])


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    top_k: int = Field(4, ge=1, le=8)


@router.post("/ask", response_model=ApiResponse)
async def policy_ask(
    body: AskRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """政策问答：基于知识库检索增强生成答案，并返回引用来源。"""
    result = await rag_service.answer(db, body.question.strip(), top_k=body.top_k)
    return ApiResponse(data=result)


@router.get("/stats", response_model=ApiResponse)
async def kb_stats(
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(require_admin),
):
    return ApiResponse(data=await rag_service.stats(db))


@router.get("/chunks", response_model=ApiResponse)
async def kb_chunks(
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(require_admin),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    rows = (await db.execute(
        select(KnowledgeChunk)
        .order_by(KnowledgeChunk.source_id, KnowledgeChunk.chunk_index)
        .limit(limit)
        .offset(offset)
    )).scalars().all()
    data = [
        {
            "id": c.id,
            "doc_title": c.doc_title,
            "source": c.source,
            "chunk_index": c.chunk_index,
            "content": c.content,
        }
        for c in rows
    ]
    return ApiResponse(data={"items": data})


@router.post("/rebuild", response_model=ApiResponse)
async def kb_rebuild(
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(require_admin),
):
    """重建知识库索引（清空旧切片→按政策资讯重新切片向量化）。"""
    result = await rag_service.rebuild_index(db)
    return ApiResponse(data=result, message="知识库索引已重建")
