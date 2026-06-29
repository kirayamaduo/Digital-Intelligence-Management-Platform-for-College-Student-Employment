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


async def _enrich(db: AsyncSession, fav: Favorite) -> dict | None:
    item: dict | None = None
    if fav.target_type == "job":
        job = await db.get(DwdJobPost, fav.target_id)
        if job:
            item = _job_dict(job)
    elif fav.target_type == "article":
        art = await db.get(DwdCareerArticles, fav.target_id)
        if art:
            item = _article_dict(art)
    if not item:
        return None
    return {
        "id": fav.id,
        "target_type": fav.target_type,
        "target_id": fav.target_id,
        "created_at": fav.created_at.isoformat() if fav.created_at else None,
        "item": item,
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
    data = []
    for fav in rows:
        row = await _enrich(db, fav)
        if row:
            data.append(row)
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
