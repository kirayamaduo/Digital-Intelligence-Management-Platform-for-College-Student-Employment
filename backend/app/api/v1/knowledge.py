"""知识库 / RAG 路由 — /api/v1/knowledge

- 用户端：政策问答（检索增强问答），需登录
- 管理端：知识库统计、切片列表、重建索引，需管理员
"""
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import get_current_user, require_admin
from ...db.database import async_session_factory, get_db
from ...models.models import KnowledgeChunk
from ...schemas.schemas import ApiResponse
from .stream_utils import SSE_HEADERS, sse

router = APIRouter(prefix="/api/v1/knowledge", tags=["知识库/RAG"])


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    top_k: int = Field(4, ge=1, le=8)


_UNGROUNDED_MARKERS = (
    "无法回答",
    "无法根据",
    "没有相关",
    "未提及",
    "未找到",
    "没有找到",
    "无法提供",
    "资料中没有",
    "资料未涉及",
    "根据提供的资料，无法",
)


def _looks_ungrounded(answer: str) -> bool:
    """判断模型回答是否表示「资料里答不出来」。用于纠正弱相关召回导致的假命中。"""
    if not answer or not answer.strip():
        return True
    text = answer.strip()
    return any(marker in text for marker in _UNGROUNDED_MARKERS)


def _build_sources(hits: list[dict]) -> list[dict]:
    """统一构造引用来源结构，兼容前端字段（doc_title/source）与历史字段（title/source_type）。"""
    sources = []
    for hit in hits:
        meta = hit.get("metadata") or {}
        institution = (meta.get("source") or "").strip()
        sources.append({
            "doc_title": hit["title"],
            "title": hit["title"],
            "source": institution or "平台收录",
            "source_type": hit["source_type"],
            "source_id": hit["source_id"],
            "source_url": hit["source_url"],
            "score": hit["score"],
        })
    return sources


@router.post("/ask", response_model=ApiResponse)
async def policy_ask(
    body: AskRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """政策问答：基于知识库检索增强生成答案，并返回引用来源。"""
    from ...ai.llm_service import llm_service
    from ...services.knowledge_index_service import search_policy

    hits = await search_policy(db, body.question.strip(), top_k=body.top_k)
    if not hits:
        return ApiResponse(data={"answer": "知识库中暂未检索到相关政策资料。", "sources": [], "used_rag": False})
    context = "\n\n".join(
        f"[资料{i + 1}] {hit['title']}\n{hit['content']}"
        for i, hit in enumerate(hits)
    )
    answer = await llm_service.chat(
        messages=[{"role": "user", "content": f"请只基于以下资料回答问题。\n\n{context}\n\n问题：{body.question.strip()}"}],
        temperature=0.3,
        source="rag",
    )
    grounded = not _looks_ungrounded(answer)
    return ApiResponse(data={
        "answer": answer,
        "sources": _build_sources(hits) if grounded else [],
        "used_rag": grounded,
    })


@router.post("/ask/stream")
async def policy_ask_stream(
    body: AskRequest,
    current_user: dict = Depends(get_current_user),
):
    """政策问答：SSE 流式输出答案，并先返回引用来源。"""
    question = body.question.strip()

    async def event_stream():
        async with async_session_factory() as db:
            from ...services.knowledge_index_service import search_policy

            chunks = await search_policy(db, question, top_k=body.top_k)
            sources = _build_sources(chunks)
            used_rag = bool(chunks)
            yield sse("sources", {"sources": sources, "used_rag": used_rag})

            if not chunks:
                message = "知识库中暂未检索到与该问题相关的政策资料。你可以换个说法，或让管理员补充资料后重建索引。"
                yield sse("delta", {"text": message})
                yield sse("done", {"answer": message, "sources": [], "used_rag": False})
                return

            context = "\n\n".join(
                f"[资料{i + 1}] {hit['title']}\n{hit['content']}"
                for i, hit in enumerate(chunks)
            )
            prompt = f"请只基于以下资料回答问题。\n\n{context}\n\n问题：{question}"
            from ...ai.llm_service import llm_service

            full_answer: list[str] = []
            try:
                async for chunk in llm_service.stream_chat(
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.3,
                    source="rag",
                ):
                    if not chunk:
                        continue
                    full_answer.append(chunk)
                    yield sse("delta", {"text": chunk})
            except Exception as exc:  # noqa: BLE001
                yield sse("error", {"message": f"政策问答响应异常：{str(exc)[:120]}"})
                return

            answer_text = "".join(full_answer)
            # 检索到了切片，但模型明确表示资料里答不出来时，纠正为「未命中」并隐藏来源，
            # 避免出现「回答说无法回答，却仍标注已检索知识库+引用来源」的矛盾。
            grounded = not _looks_ungrounded(answer_text)
            yield sse("done", {
                "answer": answer_text,
                "sources": sources if grounded else [],
                "used_rag": grounded,
            })

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers=SSE_HEADERS)


@router.get("/stats", response_model=ApiResponse)
async def kb_stats(
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(require_admin),
):
    from ...services.knowledge_index_service import knowledge_stats
    return ApiResponse(data=await knowledge_stats(db))


@router.get("/chunks", response_model=ApiResponse)
async def kb_chunks(
    db: AsyncSession = Depends(get_db),
    _: dict = Depends(require_admin),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    column_rows = (await db.execute(text("PRAGMA table_info(knowledge_chunks)"))).all()
    columns = {row[1] for row in column_rows}
    title_col = "title" if "title" in columns else "doc_title" if "doc_title" in columns else "''"
    source_col = "source" if "source" in columns else "source_type"
    rows = (await db.execute(text(f"""
        SELECT
            id,
            {title_col} AS title,
            source_type,
            source_id,
            {source_col} AS source,
            source_url,
            chunk_index,
            content
        FROM knowledge_chunks
        ORDER BY source_id, chunk_index
        LIMIT :limit OFFSET :offset
    """), {"limit": limit, "offset": offset})).mappings().all()
    data = [
        {
            "id": c["id"],
            "doc_title": c["title"],
            "source": c["source"],
            "source_type": c["source_type"],
            "source_id": c["source_id"],
            "source_url": c["source_url"],
            "chunk_index": c["chunk_index"],
            "content": c["content"],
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
    from ...services.knowledge_index_service import rebuild_all
    result = await rebuild_all(db)
    return ApiResponse(data=result, message="知识库索引已重建")
