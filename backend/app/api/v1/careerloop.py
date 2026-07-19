"""CareerLoop cross-product APIs for students and university administrators."""
from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import get_current_user, require_admin
from ...db.database import get_db
from ...models.models import (
    ExternalAccountLink,
    User,
    WorkflowDefinition,
    WorkflowRun,
)
from ...services.careerloop_analysis import (
    build_careerloop_analysis,
    suggested_intervention,
)
from ...services.careerloop_bridge import (
    CareerLoopBridgeRejected,
    CareerLoopBridgeUnavailable,
    careerloop_bridge,
)
from ...services.careerloop_link_limiter import (
    LinkCodeRateLimited,
    careerloop_link_limiter,
)

PROVIDER = "careerloop"
INTERVENTION_WORKFLOW_CODE = "careerloop_intervention_workflow_v1"
router = APIRouter(prefix="/api/v1/careerloop", tags=["CareerLoop 成长护照"])
admin_router = APIRouter(
    prefix="/api/v1/admin/careerloop",
    tags=["CareerLoop 学生成长洞察"],
)


class LinkCodeRequest(BaseModel):
    code: str = Field(..., pattern=r"^\d{8}$")

    @field_validator("code", mode="before")
    @classmethod
    def clean_code(cls, value):
        return str(value or "").strip()


class InterventionRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    skill: str | None = Field(default=None, max_length=80)
    title: str | None = Field(default=None, max_length=160)
    description: str | None = Field(default=None, max_length=500)
    priority: str = Field(default="HIGH", pattern=r"^(HIGH|MEDIUM|LOW)$")
    due_date: date | None = Field(default=None, alias="dueDate")

    @field_validator("skill", "title", "description", mode="before")
    @classmethod
    def clean_optional_text(cls, value):
        text = str(value or "").strip()
        return text or None


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _intervention_idempotency_key(
    website_user_id: int,
    skill: str,
    due_date: date,
) -> str:
    material = "|".join([
        str(website_user_id),
        skill.strip().casefold(),
        due_date.isoformat(),
    ])
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:24]
    return f"website-{website_user_id}-{digest}"


def _bridge_http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, CareerLoopBridgeRejected):
        return HTTPException(status_code=exc.status_code, detail=str(exc))
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=str(exc) or "CareerLoop 暂时不可用，请稍后重试",
    )


def _request_source_ip(request: Request) -> str:
    """Use Starlette/Uvicorn's validated client address, never a raw user header."""
    return request.client.host if request.client else "unknown"


async def _ensure_intervention_audit_workflow(
    db: AsyncSession,
) -> WorkflowDefinition:
    """Reuse the workflow ledger as an actor-aware intervention audit log."""
    workflow = await db.scalar(
        select(WorkflowDefinition).where(
            WorkflowDefinition.code == INTERVENTION_WORKFLOW_CODE
        )
    )
    if workflow:
        return workflow
    workflow = WorkflowDefinition(
        code=INTERVENTION_WORKFLOW_CODE,
        name="CareerLoop 高校成长干预闭环",
        workflow_type="system",
        source="builtin",
        version="1.0.0",
        description=(
            "将 CareerLoop 成长证据与网站真实岗位缺口结合，"
            "由高校管理员下发可追踪任务并记录操作人。"
        ),
        trigger_modes=["admin_manual"],
        definition={
            "system_protected": True,
            "managed_by_system": True,
            "system_scope": INTERVENTION_WORKFLOW_CODE,
            "execution_mode": "external_endpoint",
            "entrypoint": "/api/v1/admin/careerloop/students/{website_user_id}/interventions",
            "nodes": [
                {"id": "passport", "name": "读取成长护照", "type": "service", "action": "load_passport"},
                {"id": "market", "name": "核验岗位缺口", "type": "service", "action": "analyze_market_gap"},
                {"id": "deliver", "name": "下发成长任务", "type": "integration", "action": "create_intervention"},
                {"id": "audit", "name": "记录管理员与结果", "type": "service", "action": "audit"},
            ],
            "edges": [["passport", "market"], ["market", "deliver"], ["deliver", "audit"]],
        },
        mermaid=(
            'flowchart LR\n'
            '  A["CareerLoop 成长护照"] --> B["真实岗位缺口"]\n'
            '  B --> C["高校管理员审阅"]\n'
            '  C --> D["下发成长任务"]\n'
            '  D --> E["操作人与结果留痕"]'
        ),
        status="active",
    )
    db.add(workflow)
    await db.flush()
    return workflow


async def _link_for_user(db: AsyncSession, website_user_id: int) -> ExternalAccountLink | None:
    return (
        await db.execute(
            select(ExternalAccountLink).where(
                ExternalAccountLink.website_user_id == website_user_id,
                ExternalAccountLink.provider == PROVIDER,
            )
        )
    ).scalar_one_or_none()


async def _required_link(db: AsyncSession, website_user_id: int) -> ExternalAccountLink:
    link = await _link_for_user(db, website_user_id)
    if not link:
        raise HTTPException(status_code=404, detail="该网站账号尚未连接 CareerLoop")
    return link


def _external_identity(consume_result: dict) -> tuple[str, str]:
    student = consume_result.get("student")
    student = student if isinstance(student, dict) else {}
    raw_id = (
        consume_result.get("studentId")
        or consume_result.get("externalUserId")
        or consume_result.get("userId")
        or student.get("id")
    )
    if raw_id is None or str(raw_id).strip() == "":
        raise CareerLoopBridgeUnavailable("CareerLoop 未返回可验证的学生账号")
    display_name = (
        consume_result.get("displayName")
        or consume_result.get("studentName")
        or student.get("name")
        or ""
    )
    return str(raw_id), str(display_name)


async def _fetch_passport(
    db: AsyncSession,
    link: ExternalAccountLink,
) -> tuple[dict, datetime]:
    try:
        passport = await careerloop_bridge.get_passport(link.external_user_id)
    except CareerLoopBridgeRejected as exc:
        # A deleted/missing CareerLoop identity must not leave a durable website
        # mapping that administrators can continue to enumerate. The user can
        # explicitly reconnect later if the account is restored.
        if exc.status_code in {404, 410}:
            await db.delete(link)
            await db.commit()
        raise _bridge_http_error(exc) from exc
    except CareerLoopBridgeUnavailable as exc:
        raise _bridge_http_error(exc) from exc
    fetched_at = datetime.now(timezone.utc)
    link.last_sync_at = fetched_at
    await db.commit()
    return passport, fetched_at


@router.post("/link")
async def link_careerloop(
    body: LinkCodeRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Consume a one-time code and persist only the server-asserted student id."""
    website_user_id = int(current_user["sub"])
    if await db.get(User, website_user_id) is None:
        raise HTTPException(status_code=404, detail="网站账号不存在")
    try:
        rate_attempt = await careerloop_link_limiter.begin(
            website_user_id,
            _request_source_ip(request),
        )
    except LinkCodeRateLimited as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="连接尝试过于频繁，请稍后再试",
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc
    try:
        consume_result = await careerloop_bridge.consume_link_code(body.code)
        external_user_id, display_name = _external_identity(consume_result)
    except CareerLoopBridgeRejected as exc:
        await careerloop_link_limiter.mark_failure(rate_attempt)
        # Never reflect an upstream message that could contain the submitted
        # one-time code; callers only need a generic retry-safe outcome.
        rejected_status = exc.status_code if 400 <= exc.status_code < 500 else 400
        raise HTTPException(
            status_code=rejected_status,
            detail="连接码无效、已过期或已使用",
        ) from exc
    except CareerLoopBridgeUnavailable as exc:
        await careerloop_link_limiter.cancel(rate_attempt)
        raise _bridge_http_error(exc) from exc
    await careerloop_link_limiter.mark_success(rate_attempt)

    claimed = (
        await db.execute(
            select(ExternalAccountLink).where(
                ExternalAccountLink.provider == PROVIDER,
                ExternalAccountLink.external_user_id == external_user_id,
            )
        )
    ).scalar_one_or_none()
    if claimed and claimed.website_user_id != website_user_id:
        raise HTTPException(status_code=409, detail="该 CareerLoop 账号已连接其他网站账号")

    now = datetime.now(timezone.utc)
    link = await _link_for_user(db, website_user_id)
    if link:
        link.external_user_id = external_user_id
        link.external_display_name = display_name
        link.verified_at = now
        link.updated_at = now
    else:
        link = ExternalAccountLink(
            website_user_id=website_user_id,
            provider=PROVIDER,
            external_user_id=external_user_id,
            external_display_name=display_name,
            linked_at=now,
            verified_at=now,
            updated_at=now,
        )
        db.add(link)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="该账号连接关系已存在，请刷新后重试") from exc
    return {
        "code": 200,
        "message": "CareerLoop 账号连接成功",
        "data": {
            "linked": True,
            "source": "CareerLoop",
            "displayName": display_name,
            "linkedAt": _iso(link.linked_at),
        },
    }


@router.delete("/link")
async def unlink_careerloop(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Revoke future CareerLoop synchronisation for the current website account."""
    website_user_id = int(current_user["sub"])
    link = await _link_for_user(db, website_user_id)
    if link is not None:
        await db.delete(link)
        await db.commit()
    return {
        "code": 200,
        "message": "CareerLoop 账号连接已解除",
        "data": {
            "linked": False,
            "source": "CareerLoop",
        },
    }


@router.get("/passport")
async def get_careerloop_passport(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    website_user_id = int(current_user["sub"])
    link = await _link_for_user(db, website_user_id)
    if not link:
        return {
            "code": 200,
            "data": {
                "linked": False,
                "source": "CareerLoop",
                "passport": None,
            },
        }
    raw_passport, fetched_at = await _fetch_passport(db, link)
    from ...services.careerloop_analysis import normalize_passport

    return {
        "code": 200,
        "data": {
            "linked": True,
            "source": "CareerLoop",
            "linkedAt": _iso(link.linked_at),
            "fetchedAt": _iso(fetched_at),
            "passport": normalize_passport(raw_passport),
        },
    }


@router.get("/analysis")
async def get_careerloop_analysis(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    website_user_id = int(current_user["sub"])
    link = await _link_for_user(db, website_user_id)
    if not link:
        return {"code": 200, "data": {"linked": False, "source": "CareerLoop"}}
    website_user = await db.get(User, website_user_id)
    if not website_user:
        raise HTTPException(status_code=404, detail="网站账号不存在")
    raw_passport, fetched_at = await _fetch_passport(db, link)
    analysis = await build_careerloop_analysis(db, website_user, raw_passport)
    return {
        "code": 200,
        "data": {
            "linked": True,
            "source": "CareerLoop + 网站真实岗位库",
            "fetchedAt": _iso(fetched_at),
            **analysis,
        },
    }


@admin_router.get("/students")
async def list_linked_students(
    q: str = Query("", max_length=80),
    limit: int = Query(100, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    _admin: dict = Depends(require_admin),
):
    conditions = [ExternalAccountLink.provider == PROVIDER]
    keyword = q.strip()
    if keyword:
        like = f"%{keyword}%"
        conditions.append(
            or_(
                User.username.like(like),
                User.nickname.like(like),
                User.major.like(like),
                User.target_position.like(like),
            )
        )
    total = int(
        await db.scalar(
            select(func.count(ExternalAccountLink.id))
            .join(User, User.id == ExternalAccountLink.website_user_id)
            .where(*conditions)
        )
        or 0
    )
    stmt = (
        select(ExternalAccountLink, User)
        .join(User, User.id == ExternalAccountLink.website_user_id)
        .where(*conditions)
    )
    rows = (
        await db.execute(
            stmt.order_by(ExternalAccountLink.updated_at.desc()).limit(limit)
        )
    ).all()
    return {
        "code": 200,
        "data": {
            "items": [
                {
                    "websiteUserId": user.id,
                    "username": user.username,
                    "nickname": user.nickname or "",
                    "major": user.major or "",
                    "targetPosition": user.target_position or "",
                    "source": "CareerLoop",
                    "linkedAt": _iso(link.linked_at),
                    "lastSyncAt": _iso(link.last_sync_at),
                }
                for link, user in rows
            ],
            "total": total,
            "limit": limit,
            "truncated": total > len(rows),
        },
    }


@admin_router.get("/students/{website_user_id}/analysis")
async def get_student_analysis(
    website_user_id: int,
    db: AsyncSession = Depends(get_db),
    _admin: dict = Depends(require_admin),
):
    website_user = await db.get(User, website_user_id)
    if not website_user:
        raise HTTPException(status_code=404, detail="网站账号不存在")
    link = await _required_link(db, website_user_id)
    raw_passport, fetched_at = await _fetch_passport(db, link)
    analysis = await build_careerloop_analysis(db, website_user, raw_passport)
    return {
        "code": 200,
        "data": {
            "websiteUser": {
                "id": website_user.id,
                "username": website_user.username,
                "nickname": website_user.nickname or "",
                "major": website_user.major or "",
                "targetPosition": website_user.target_position or "",
            },
            "source": "CareerLoop + 网站真实岗位库",
            "fetchedAt": _iso(fetched_at),
            **analysis,
        },
    }


@admin_router.post("/students/{website_user_id}/interventions")
async def create_student_intervention(
    website_user_id: int,
    body: InterventionRequest,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    website_user = await db.get(User, website_user_id)
    if not website_user:
        raise HTTPException(status_code=404, detail="网站账号不存在")
    link = await _required_link(db, website_user_id)

    # Always recompute the gap server-side. A browser cannot turn an arbitrary
    # string into an evidence-backed skill intervention.
    raw_passport, _ = await _fetch_passport(db, link)
    analysis = await build_careerloop_analysis(db, website_user, raw_passport)
    gaps = analysis["market"].get("skillGaps") or []
    selected = None
    if body.skill:
        selected = next(
            (
                item for item in gaps
                if str(item.get("skill") or "").casefold() == body.skill.casefold()
            ),
            None,
        )
        if selected is None:
            raise HTTPException(status_code=400, detail="所选技能不在当前真实岗位技能缺口中")
    elif gaps:
        selected = gaps[0]
    if selected is None:
        raise HTTPException(status_code=409, detail="当前真实岗位样本中没有可下发的技能缺口")

    recommended = suggested_intervention(
        selected,
        int(analysis["market"].get("analyzedJobs") or 0),
    )
    assert recommended is not None
    recommended["evidence"]["marketCoverage"] = analysis["market"].get("coverage")
    due_date = body.due_date or (date.today() + timedelta(days=7))
    intervention = {
        "idempotencyKey": _intervention_idempotency_key(
            website_user_id,
            str(recommended["skill"]),
            due_date,
        ),
        "title": body.title or recommended["title"],
        "description": body.description or recommended["description"],
        "priority": body.priority,
        "dueDate": due_date.isoformat(),
        "skill": recommended["skill"],
        "evidence": recommended["evidence"],
        "target": "/pages/agent/index",
    }

    # WorkflowRun is the platform's existing actor-aware execution ledger. A
    # durable "running" row is written before the cross-service side effect so
    # the responsible admin and intended target remain traceable even if the
    # upstream request or this process fails midway.
    workflow = await _ensure_intervention_audit_workflow(db)
    audit_run = WorkflowRun(
        workflow_id=workflow.id,
        user_id=int(admin["sub"]),
        trigger_mode="admin_manual",
        status="running",
        input_payload={
            "targetWebsiteUserId": website_user_id,
            "skill": intervention["skill"],
            "title": intervention["title"],
            "description": intervention["description"],
            "priority": intervention["priority"],
            "dueDate": intervention["dueDate"],
            "idempotencyKey": intervention["idempotencyKey"],
            "evidence": intervention["evidence"],
        },
        admin_summary={
            "workflowCode": INTERVENTION_WORKFLOW_CODE,
            "adminUserId": int(admin["sub"]),
            "targetWebsiteUserId": website_user_id,
            "skill": intervention["skill"],
            "delivered": None,
        },
        started_at=datetime.now(timezone.utc),
    )
    db.add(audit_run)
    await db.commit()
    try:
        upstream = await careerloop_bridge.create_intervention(
            link.external_user_id,
            intervention,
        )
    except (CareerLoopBridgeUnavailable, CareerLoopBridgeRejected) as exc:
        audit_run.status = "failed"
        audit_run.error_message = str(exc)[:1000]
        audit_run.output_payload = {"delivered": False}
        audit_run.admin_summary = {
            "workflowCode": INTERVENTION_WORKFLOW_CODE,
            "adminUserId": int(admin["sub"]),
            "targetWebsiteUserId": website_user_id,
            "skill": intervention["skill"],
            "delivered": False,
        }
        audit_run.finished_at = datetime.now(timezone.utc)
        await db.commit()
        raise _bridge_http_error(exc) from exc

    upstream_result = upstream if isinstance(upstream, dict) else {}
    created = upstream_result.get("created") is not False
    upstream_task = (
        upstream_result.get("task")
        if isinstance(upstream_result.get("task"), dict)
        else {}
    )
    audit_run.status = "success"
    audit_run.output_payload = {
        "delivered": True,
        "created": created,
        "taskId": upstream_task.get("taskId") or upstream_result.get("taskId"),
    }
    audit_run.admin_summary = {
        "workflowCode": INTERVENTION_WORKFLOW_CODE,
        "adminUserId": int(admin["sub"]),
        "targetWebsiteUserId": website_user_id,
        "skill": intervention["skill"],
        "created": created,
    }
    audit_run.finished_at = datetime.now(timezone.utc)
    await db.commit()
    return {
        "code": 200,
        "message": "成长任务已下发到 CareerLoop",
        "data": {
            "intervention": intervention,
            "careerloop": upstream,
        },
    }
