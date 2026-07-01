"""岗位投递追踪路由 — /api/v1/applications

记录用户对岗位的投递进度：待投递 → 已投递 → 笔试 → 面试 → Offer / 已拒绝。
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import get_current_user
from ...db.database import get_db
from ...models.models import JobApplication, DwdJobPost, Resume
from ...schemas.schemas import ApiResponse

router = APIRouter(prefix="/api/v1/applications", tags=["投递追踪"])

STATUS_LABELS = {
    "saved": "待投递",
    "applied": "已投递",
    "written_test": "笔试",
    "interview": "面试",
    "offer": "Offer",
    "rejected": "已拒绝",
    "withdrawn": "已撤回",
}
VALID_STATUSES = set(STATUS_LABELS.keys())


def _iso_utc(dt: datetime | None) -> str | None:
    """统一输出带 UTC 时区的 ISO 字符串。

    SQLite 存储的是 naive datetime（实际为 UTC），若直接 isoformat 会丢失时区，
    前端 `new Date()` 会按本地时区解析导致时间偏移。这里补回 UTC 标记，保证
    与 timeline 内的时间戳一致、前端能正确换算成本地时间。
    """
    if not dt:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


class CreateBody(BaseModel):
    job_id: int = Field(..., ge=1)
    resume_id: int | None = None
    status: str = Field("saved", description="初始状态，默认待投递")
    notes: str = Field("", max_length=500)


class UpdateBody(BaseModel):
    status: str | None = None
    resume_id: int | None = None
    notes: str | None = Field(None, max_length=500)
    note: str = Field("", max_length=200, description="状态变更备注（写入时间线）")


def _append_timeline(app: JobApplication, status: str, note: str = "") -> None:
    timeline = list(app.timeline or [])
    timeline.append({
        "status": status,
        "label": STATUS_LABELS.get(status, status),
        "note": note,
        "at": datetime.now(timezone.utc).isoformat(),
    })
    app.timeline = timeline


async def _get_owned(db: AsyncSession, app_id: int, user_id: int) -> JobApplication | None:
    app = await db.get(JobApplication, app_id)
    if not app or app.user_id != user_id:
        return None
    return app


def _to_dict(app: JobApplication, job: DwdJobPost | None, resume: Resume | None) -> dict:
    return {
        "id": app.id,
        "job_id": app.job_id,
        "resume_id": app.resume_id,
        "status": app.status,
        "status_label": STATUS_LABELS.get(app.status, app.status),
        "notes": app.notes,
        "timeline": app.timeline or [],
        "created_at": _iso_utc(app.created_at),
        "updated_at": _iso_utc(app.updated_at),
        "job": {
            "title": job.title if job else "",
            "company": job.company if job else "",
            "city": job.city if job else "",
            "category": job.category if job else "",
            "salary_min": job.salary_min if job else None,
            "salary_max": job.salary_max if job else None,
        } if job else None,
        "resume_title": resume.title if resume else "",
    }


@router.get("/statuses", response_model=ApiResponse)
async def list_statuses(current_user: dict = Depends(get_current_user)):
    return ApiResponse(data=[{"value": k, "label": v} for k, v in STATUS_LABELS.items()])


@router.get("", response_model=ApiResponse)
async def list_applications(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
    status: str | None = Query(None),
):
    """我的投递列表，可按状态筛选。"""
    uid = int(current_user["sub"])
    stmt = select(JobApplication).where(JobApplication.user_id == uid)
    if status and status in VALID_STATUSES:
        stmt = stmt.where(JobApplication.status == status)
    stmt = stmt.order_by(JobApplication.updated_at.desc())
    apps = (await db.execute(stmt)).scalars().all()

    out = []
    for app in apps:
        job = await db.get(DwdJobPost, app.job_id)
        resume = await db.get(Resume, app.resume_id) if app.resume_id else None
        out.append(_to_dict(app, job, resume))
    return ApiResponse(data=out)


@router.post("", response_model=ApiResponse)
async def create_application(
    body: CreateBody,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """加入投递追踪（同一岗位不可重复添加）。"""
    uid = int(current_user["sub"])
    job = await db.get(DwdJobPost, body.job_id)
    if not job:
        return ApiResponse(code=404, message="岗位不存在")

    exists = (await db.execute(
        select(JobApplication).where(JobApplication.user_id == uid, JobApplication.job_id == body.job_id)
    )).scalar_one_or_none()
    if exists:
        return ApiResponse(code=400, message="该岗位已在投递列表中", data={"id": exists.id})

    status = body.status if body.status in VALID_STATUSES else "saved"
    if body.resume_id:
        r = await db.get(Resume, body.resume_id)
        if not r or r.user_id != uid:
            return ApiResponse(code=400, message="简历不存在")

    app = JobApplication(
        user_id=uid,
        job_id=body.job_id,
        resume_id=body.resume_id,
        status=status,
        notes=body.notes,
        timeline=[],
    )
    _append_timeline(app, status, "加入投递列表")
    db.add(app)
    await db.commit()
    await db.refresh(app)
    resume = await db.get(Resume, app.resume_id) if app.resume_id else None
    return ApiResponse(message="已加入投递列表", data=_to_dict(app, job, resume))


@router.get("/{app_id}", response_model=ApiResponse)
async def get_application(
    app_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    app = await _get_owned(db, app_id, int(current_user["sub"]))
    if not app:
        return ApiResponse(code=404, message="投递记录不存在")
    job = await db.get(DwdJobPost, app.job_id)
    resume = await db.get(Resume, app.resume_id) if app.resume_id else None
    return ApiResponse(data=_to_dict(app, job, resume))


@router.put("/{app_id}", response_model=ApiResponse)
async def update_application(
    app_id: int,
    body: UpdateBody,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """更新投递状态 / 备注 / 关联简历。"""
    app = await _get_owned(db, app_id, int(current_user["sub"]))
    if not app:
        return ApiResponse(code=404, message="投递记录不存在")

    if body.resume_id is not None:
        if body.resume_id:
            r = await db.get(Resume, body.resume_id)
            if not r or r.user_id != int(current_user["sub"]):
                return ApiResponse(code=400, message="简历不存在")
        app.resume_id = body.resume_id

    if body.notes is not None:
        app.notes = body.notes

    if body.status and body.status in VALID_STATUSES and body.status != app.status:
        app.status = body.status
        _append_timeline(app, body.status, body.note or "")

    app.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(app)
    job = await db.get(DwdJobPost, app.job_id)
    resume = await db.get(Resume, app.resume_id) if app.resume_id else None
    return ApiResponse(message="已更新", data=_to_dict(app, job, resume))


@router.delete("/{app_id}", response_model=ApiResponse)
async def delete_application(
    app_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    app = await _get_owned(db, app_id, int(current_user["sub"]))
    if not app:
        return ApiResponse(code=404, message="投递记录不存在")
    await db.delete(app)
    await db.commit()
    return ApiResponse(message="已删除")
