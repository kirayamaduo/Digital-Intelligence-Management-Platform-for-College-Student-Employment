"""收藏路由 — /api/v1/favorites

支持岗位与政策资讯收藏，供「我的收藏」页与列表星标使用。
"""
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import get_current_user
from ...db.database import get_db
from ...models.models import Favorite, DwdJobPost, DwdCareerArticles
from ...schemas.schemas import ApiResponse

router = APIRouter(prefix="/api/v1/favorites", tags=["收藏"])

VALID_TYPES = {"job", "article"}


class ToggleBody(BaseModel):
    target_type: str = Field(..., description="job 或 article")
    target_id: int = Field(..., ge=1)


def _current_user_id(current_user: dict) -> int:
    return int(current_user["sub"])


def _job_dict(job: DwdJobPost) -> dict:
    return {
        "id": job.id,
        "title": job.title,
        "company": job.company,
        "city": job.city,
        "district": job.district,
        "category": job.category,
        "salary_min": job.salary_min,
        "salary_max": job.salary_max,
        "publish_date": job.publish_date,
        "source": job.source,
    }


def _article_dict(art: DwdCareerArticles) -> dict:
    return {
        "id": art.id,
        "title": art.title,
        "summary": art.summary,
        "source": art.source,
        "source_url": art.source_url,
        "publish_date": art.publish_date,
        "tags": art.tags or [],
    }


@router.get("", response_model=ApiResponse)
async def list_favorites(
    target_type: str | None = Query(None, description="job / article，不传则全部"),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    user_id = _current_user_id(current_user)
    q = select(Favorite).where(Favorite.user_id == user_id).order_by(Favorite.created_at.desc())
    if target_type:
        if target_type not in VALID_TYPES:
            return ApiResponse(code=400, message="target_type 须为 job 或 article")
        q = q.where(Favorite.target_type == target_type)
    rows = (await db.execute(q)).scalars().all()

    # 批量取回被收藏的岗位/资讯，避免逐条 db.get 的 N+1
    job_ids = [f.target_id for f in rows if f.target_type == "job"]
    article_ids = [f.target_id for f in rows if f.target_type == "article"]
    job_map: dict[int, DwdJobPost] = {}
    article_map: dict[int, DwdCareerArticles] = {}
    if job_ids:
        job_rows = (await db.execute(select(DwdJobPost).where(DwdJobPost.id.in_(job_ids)))).scalars().all()
        job_map = {j.id: j for j in job_rows}
    if article_ids:
        art_rows = (await db.execute(select(DwdCareerArticles).where(DwdCareerArticles.id.in_(article_ids)))).scalars().all()
        article_map = {a.id: a for a in art_rows}

    data = []
    for fav in rows:
        if fav.target_type == "job":
            obj = job_map.get(fav.target_id)
            item = _job_dict(obj) if obj else None
        else:
            obj = article_map.get(fav.target_id)
            item = _article_dict(obj) if obj else None
        # 目标已下架/删除时不再静默丢弃，而是返回占位，让用户能看到并自行移除
        data.append({
            "id": fav.id,
            "target_type": fav.target_type,
            "target_id": fav.target_id,
            "created_at": fav.created_at.isoformat() if fav.created_at else None,
            "available": item is not None,
            "item": item,
        })
    return ApiResponse(data=data)


@router.get("/ids", response_model=ApiResponse)
async def favorite_ids(
    target_type: str = Query(..., description="job 或 article"),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    if target_type not in VALID_TYPES:
        return ApiResponse(code=400, message="target_type 须为 job 或 article")
    user_id = _current_user_id(current_user)
    rows = (await db.execute(
        select(Favorite.target_id).where(
            Favorite.user_id == user_id,
            Favorite.target_type == target_type,
        )
    )).scalars().all()
    return ApiResponse(data=list(rows))


@router.post("/toggle", response_model=ApiResponse)
async def toggle_favorite(
    body: ToggleBody,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    if body.target_type not in VALID_TYPES:
        return ApiResponse(code=400, message="target_type 须为 job 或 article")
    user_id = _current_user_id(current_user)

    if body.target_type == "job":
        if not await db.get(DwdJobPost, body.target_id):
            return ApiResponse(code=404, message="岗位不存在")
    else:
        if not await db.get(DwdCareerArticles, body.target_id):
            return ApiResponse(code=404, message="资讯不存在")

    existing = (await db.execute(
        select(Favorite).where(
            Favorite.user_id == user_id,
            Favorite.target_type == body.target_type,
            Favorite.target_id == body.target_id,
        )
    )).scalar_one_or_none()

    if existing:
        await db.delete(existing)
        await db.commit()
        return ApiResponse(data={"favorited": False, "id": None})

    fav = Favorite(user_id=user_id, target_type=body.target_type, target_id=body.target_id)
    db.add(fav)
    await db.commit()
    await db.refresh(fav)
    return ApiResponse(data={"favorited": True, "id": fav.id})


@router.delete("/{fav_id}", response_model=ApiResponse)
async def remove_favorite(
    fav_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    user_id = _current_user_id(current_user)
    fav = await db.get(Favorite, fav_id)
    if not fav or fav.user_id != user_id:
        return ApiResponse(code=404, message="收藏不存在")
    await db.delete(fav)
    await db.commit()
    return ApiResponse(message="已取消收藏")
