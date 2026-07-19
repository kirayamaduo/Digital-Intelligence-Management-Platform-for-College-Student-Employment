"""Auth routes — /api/v1/auth"""

from datetime import datetime, timezone
import logging

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import (
    bump_auth_revision,
    create_token_pair,
    decode_token,
    get_current_user,
    hash_password,
    verify_password,
)
from ...core.config import settings
from ...db.database import get_db
from ...models.models import (
    CrawlRequest,
    LoginLog,
    User,
    UserEvent,
    UserFeedback,
    UserRole,
    UserStatus,
    VectorRecord,
)
from ...schemas.schemas import (
    ApiResponse,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    SendEmailCodeRequest,
    TokenResponse,
    UserOut,
)
from ...services import email_service
from ...services.auth_login_limiter import LoginRateLimited, auth_login_limiter
from ...services.upload_service import UploadError, delete_local_upload, save_image

router = APIRouter(prefix="/api/v1/auth", tags=["认证"])
logger = logging.getLogger(__name__)


def _require_smtp_enabled() -> None:
    """Verification-dependent mutations must never degrade to no verification."""
    if not settings.smtp_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="邮件验证服务暂不可用，请联系管理员",
        )


def _request_source_ip(request: Request) -> str:
    # Do not trust X-Forwarded-For directly: callers can spoof it unless a
    # trusted-proxy middleware has first sanitized it.
    return (request.client.host if request.client else "unknown")[:45]


def _reserve_email_send(email: str, request: Request, purpose: str) -> None:
    try:
        email_service.reserve_send(
            email,
            _request_source_ip(request),
            purpose=purpose,
        )
    except email_service.EmailCodeRateLimited as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="邮箱验证码操作过于频繁，请稍后再试",
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc


def _verify_email_code(
    email: str,
    code: str,
    request: Request,
    purpose: str,
) -> bool:
    try:
        return email_service.verify_code(
            email,
            code,
            purpose=purpose,
            source_ip=_request_source_ip(request),
        )
    except email_service.EmailCodeRateLimited as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="验证码校验次数过多，请稍后再试",
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc


@router.post("/send-email-code", response_model=ApiResponse)
async def send_email_code(
    req: SendEmailCodeRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """发送注册邮箱验证码到真实邮箱"""
    email = str(req.email).strip().lower()
    _require_smtp_enabled()
    _reserve_email_send(email, request, "register")

    result = await db.execute(select(User).where(User.email == email))
    existing_user = result.scalar_one_or_none()

    # The public response is intentionally identical for registered and new
    # addresses, preventing the endpoint from becoming an account directory.
    if not existing_user:
        code = email_service.generate_and_store(email, purpose="register")
        try:
            await email_service.send_code_email(email, code, purpose="register")
        except Exception as exc:  # noqa: BLE001
            email_service.invalidate_code(email, purpose="register")
            logger.exception("registration verification email delivery failed")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="验证码发送失败，请稍后重试",
            ) from exc

    return ApiResponse(message="如该邮箱可用于注册，验证码将发送至邮箱")


@router.post("/login", response_model=ApiResponse)
async def login(
    req: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """用户登录"""
    source_ip = _request_source_ip(request)
    try:
        attempt = await auth_login_limiter.begin(req.username, source_ip)
    except LoginRateLimited as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="登录失败次数过多，请稍后再试",
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc

    try:
        username = (req.username or "").strip()
        result = await db.execute(select(User).where(User.username == username))
        user = result.scalar_one_or_none()

        if not user or not verify_password(req.password, user.hashed_password):
            await auth_login_limiter.mark_failure(attempt)
            return ApiResponse(code=401, message="用户名或密码错误")

        if user.status != UserStatus.ACTIVE:
            await auth_login_limiter.mark_success(attempt)
            return ApiResponse(code=403, message="账号已被禁用")

        # 记录登录日志。IP 只取 ASGI 已确认的连接端地址，不直接信任可伪造请求头。
        log = LoginLog(
            user_id=user.id,
            ip_address=source_ip,
            user_agent=(request.headers.get("user-agent") or "")[:255],
        )
        user.last_login_at = datetime.now(timezone.utc)
        db.add(log)
        await db.commit()
    except Exception:
        await auth_login_limiter.cancel(attempt)
        raise

    await auth_login_limiter.mark_success(attempt)

    access_token, refresh_token = create_token_pair(
        user.id,
        user.role.value,
        user.auth_revision,
    )
    return ApiResponse(
        message="登录成功",
        data={
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
            "user_id": user.id,
            "role": user.role.value,
        },
    )


@router.post("/register", response_model=ApiResponse)
async def register(
    req: RegisterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """用户注册（需通过真实邮箱验证码校验）"""
    email = str(req.email).strip().lower()
    _require_smtp_enabled()

    # 检查用户名
    result = await db.execute(select(User).where(User.username == req.username))
    if result.scalar_one_or_none():
        return ApiResponse(code=400, message="用户名已存在")

    # 检查邮箱
    result = await db.execute(select(User).where(User.email == email))
    if result.scalar_one_or_none():
        return ApiResponse(code=400, message="邮箱已被注册")

    # 校验邮箱验证码
    if not _verify_email_code(email, req.code, request, "register"):
        return ApiResponse(code=400, message="验证码错误或已过期")

    user = User(
        username=req.username,
        email=email,
        hashed_password=hash_password(req.password),
        nickname=req.nickname or req.username,
        role=UserRole.USER,
        is_verified=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    access_token, refresh_token = create_token_pair(
        user.id,
        user.role.value,
        user.auth_revision,
    )
    return ApiResponse(
        message="注册成功",
        data={
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
            "user_id": user.id,
            "role": user.role.value,
        },
    )


@router.post("/send-reset-code", response_model=ApiResponse)
async def send_reset_code(
    req: SendEmailCodeRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """忘记密码：向已注册邮箱发送重置验证码"""
    email = str(req.email).strip().lower()
    _require_smtp_enabled()
    _reserve_email_send(email, request, "reset")

    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if user and user.status == UserStatus.ACTIVE:
        code = email_service.generate_and_store(email, purpose="reset")
        try:
            await email_service.send_code_email(email, code, purpose="reset")
        except Exception as exc:  # noqa: BLE001
            email_service.invalidate_code(email, purpose="reset")
            logger.exception("password reset verification email delivery failed")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="验证码发送失败，请稍后重试",
            ) from exc

    return ApiResponse(message="如该邮箱已注册且账号可用，重置验证码将发送至邮箱")


@router.post("/reset-password", response_model=ApiResponse)
async def reset_password(
    req: ResetPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """忘记密码：校验邮箱验证码并重设密码"""
    email = str(req.email).strip().lower()

    _require_smtp_enabled()
    code_valid = _verify_email_code(email, req.code, request, "reset")
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    if not code_valid or not user or user.status != UserStatus.ACTIVE:
        return ApiResponse(code=400, message="邮箱或验证码错误、已过期或账号不可用")

    user.hashed_password = hash_password(req.new_password)
    bump_auth_revision(user)
    user.updated_at = datetime.now(timezone.utc)
    await db.commit()

    return ApiResponse(message="密码已重置，请使用新密码登录")


@router.post("/refresh", response_model=ApiResponse)
async def refresh_token(
    req: RefreshRequest,
    db: AsyncSession = Depends(get_db),
):
    """刷新 access token；账号与会话版本必须仍然有效。"""
    payload = decode_token(req.refresh_token)
    if payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Token 类型错误"
        )

    try:
        user_id = int(payload["sub"])
        token_revision = int(payload.get("rev", 0))
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token 载荷无效",
        ) from exc

    user = await db.get(User, user_id)
    if not user or user.status != UserStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="账号不存在或不可用",
        )
    if token_revision != int(user.auth_revision or 0):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="登录状态已失效，请重新登录",
        )

    access_token, refresh_token = create_token_pair(
        user.id,
        user.role.value,
        user.auth_revision,
    )
    return ApiResponse(
        message="刷新成功",
        data={
            "access_token": access_token,
            "refresh_token": refresh_token,
        },
    )


@router.post("/logout", response_model=ApiResponse)
async def logout(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """服务端注销当前账号的全部既有登录会话。"""
    user = await db.get(User, int(current_user["sub"]))
    if user:
        bump_auth_revision(user)
        user.updated_at = datetime.now(timezone.utc)
        await db.commit()
    return ApiResponse(message="已安全退出")


@router.get("/me", response_model=ApiResponse)
async def get_me(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取当前用户信息"""
    result = await db.execute(
        select(User).where(User.id == int(current_user["sub"]))
    )
    user = result.scalar_one_or_none()
    if not user:
        return ApiResponse(code=404, message="用户不存在")

    return ApiResponse(
        message="success",
        data=UserOut(
            id=user.id,
            username=user.username,
            email=user.email,
            nickname=user.nickname,
            avatar=user.avatar or "",
            role=user.role.value,
            status=user.status.value,
            is_verified=bool(user.is_verified),
            major=user.major,
            target_position=user.target_position,
            target_city=user.target_city,
            current_stage=user.current_stage,
            skills=user.skills or [],
            last_login_at=user.last_login_at,
            created_at=user.created_at,
        ).model_dump(),
    )


from pydantic import BaseModel
from typing import Optional


class ProfileUpdate(BaseModel):
    nickname: Optional[str] = None
    major: Optional[str] = None
    target_position: Optional[str] = None
    target_city: Optional[str] = None
    current_stage: Optional[str] = None
    skills: Optional[list] = None


@router.put("/me", response_model=ApiResponse)
async def update_me(
    body: ProfileUpdate,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """更新当前用户信息"""
    result = await db.execute(
        select(User).where(User.id == int(current_user["sub"]))
    )
    user = result.scalar_one_or_none()
    if not user:
        return ApiResponse(code=404, message="用户不存在")

    for key, value in body.model_dump(exclude_none=True).items():
        setattr(user, key, value)
    user.updated_at = datetime.now(timezone.utc)
    await db.commit()

    return ApiResponse(message="更新成功")


@router.post("/me/avatar", response_model=ApiResponse)
async def upload_avatar(
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """上传/更换当前用户头像。"""
    result = await db.execute(
        select(User).where(User.id == int(current_user["sub"]))
    )
    user = result.scalar_one_or_none()
    if not user:
        return ApiResponse(code=404, message="用户不存在")

    try:
        url = await save_image(file, "avatars", prefix=f"u{user.id}_")
    except UploadError as exc:
        return ApiResponse(code=400, message=str(exc))

    old_avatar = user.avatar
    user.avatar = url
    user.updated_at = datetime.now(timezone.utc)
    await db.commit()
    delete_local_upload(old_avatar or "")

    return ApiResponse(message="头像已更新", data={"avatar": url})


# ---------------------------------------------------------------------------
# 我的画像（AI 画像矩阵，仅本人可见）
# ---------------------------------------------------------------------------


async def _assemble_self_persona(db: AsyncSession, user: User, manual_tags: list[str]) -> dict:
    """组装本人画像视图：动态特质 + Unomi 式 segments/scores + 行为信号。"""
    from ...models.models import SystemSetting
    from ...services.persona_context import (
        collect_persona_keywords,
        compute_scores,
        compute_segments,
    )
    from .users import (
        _persona_event_counts,
        _persona_key,
        _recent_persona_events,
        _summarize_persona,
        build_dynamic_traits,
    )

    uid = user.id
    setting = await db.get(SystemSetting, _persona_key(uid))
    persona = _summarize_persona(setting, user)
    persona.update(build_dynamic_traits(setting, user, persona, manual_tags=manual_tags))
    # 本人视图不需要暴露完整原始 persona JSON，去掉以减小体积。
    persona.pop("final_persona", None)

    event_counts = await _persona_event_counts(db, uid)
    persona["event_counts"] = event_counts
    persona["recent_events"] = await _recent_persona_events(db, uid, limit=8)

    # Unomi 借鉴：动态人群分群 + 就业评分
    keywords = await collect_persona_keywords(db, user, manual_tags=manual_tags)
    system_traits = persona.get("system_traits") or []
    segments = compute_segments(
        user, manual_tags, keywords, system_traits=system_traits,
        event_total=event_counts.get("total", 0),
    )
    persona["segments"] = segments
    persona["scores"] = compute_scores(user, manual_tags, segments, event_counts.get("total", 0))
    return persona


@router.get("/me/persona", response_model=ApiResponse)
async def get_my_persona(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """返回当前登录用户自己的 AI 画像（标签、职业意向、技能、来源、置信度）。

    仅限本人；不会返回其他用户的画像。若画像尚未生成，则用基础资料兜底。
    """
    from .users import load_manual_tags

    uid = int(current_user["sub"])
    user = (await db.execute(select(User).where(User.id == uid))).scalar_one_or_none()
    if not user:
        return ApiResponse(code=404, message="用户不存在")

    manual = await load_manual_tags(db, uid)
    persona = await _assemble_self_persona(db, user, manual)
    return ApiResponse(message="success", data=persona)


class ManualTagsUpdate(BaseModel):
    tags: list[str] = []


@router.put("/me/persona/tags", response_model=ApiResponse)
async def update_my_persona_tags(
    body: ManualTagsUpdate,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """用户自贴画像标签（每人数量与内容可变，直接影响推荐、撮合与问数）。"""
    from .users import save_manual_tags

    uid = int(current_user["sub"])
    user = (await db.execute(select(User).where(User.id == uid))).scalar_one_or_none()
    if not user:
        return ApiResponse(code=404, message="用户不存在")

    saved = await save_manual_tags(db, uid, body.tags or [])
    persona = await _assemble_self_persona(db, user, saved)
    return ApiResponse(message="标签已保存", data={"manual_tags": saved, "persona": persona})


# ---------------------------------------------------------------------------
# 账户安全：修改密码 / 更换邮箱 / 登录记录
# ---------------------------------------------------------------------------


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


@router.post("/me/change-password", response_model=ApiResponse)
async def change_password(
    req: ChangePasswordRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """修改当前用户密码（需校验原密码）。"""
    new_pwd = (req.new_password or "").strip()
    if len(new_pwd) < 6:
        return ApiResponse(code=400, message="新密码至少 6 位")

    user = (
        await db.execute(select(User).where(User.id == int(current_user["sub"])))
    ).scalar_one_or_none()
    if not user:
        return ApiResponse(code=404, message="用户不存在")
    if not verify_password(req.old_password, user.hashed_password):
        return ApiResponse(code=400, message="原密码不正确")
    if verify_password(new_pwd, user.hashed_password):
        return ApiResponse(code=400, message="新密码不能与原密码相同")

    user.hashed_password = hash_password(new_pwd)
    bump_auth_revision(user)
    user.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return ApiResponse(message="密码已修改，请牢记新密码")


@router.post("/me/send-email-change-code", response_model=ApiResponse)
async def send_email_change_code(
    req: SendEmailCodeRequest,
    request: Request,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """向要更换的新邮箱发送验证码。"""
    email = str(req.email).strip().lower()
    _require_smtp_enabled()
    _reserve_email_send(email, request, "change_email")

    user = (
        await db.execute(select(User).where(User.id == int(current_user["sub"])))
    ).scalar_one_or_none()
    if not user:
        return ApiResponse(code=404, message="用户不存在")
    if email == (user.email or "").lower():
        return ApiResponse(code=400, message="新邮箱不能与当前邮箱相同")

    exists = (
        await db.execute(select(User.id).where(User.email == email))
    ).scalar_one_or_none()
    if not exists:
        code = email_service.generate_and_store(email, purpose="change_email")
        try:
            await email_service.send_code_email(email, code, purpose="change_email")
        except Exception as exc:  # noqa: BLE001
            email_service.invalidate_code(email, purpose="change_email")
            logger.exception("email-change verification delivery failed")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="验证码发送失败，请稍后重试",
            ) from exc
    return ApiResponse(message="如该邮箱可绑定，验证码将发送至新邮箱")


class ChangeEmailRequest(BaseModel):
    email: str
    code: str


@router.post("/me/change-email", response_model=ApiResponse)
async def change_email(
    req: ChangeEmailRequest,
    request: Request,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """校验验证码并更换邮箱。"""
    email = str(req.email).strip().lower()
    _require_smtp_enabled()

    user = (
        await db.execute(select(User).where(User.id == int(current_user["sub"])))
    ).scalar_one_or_none()
    if not user:
        return ApiResponse(code=404, message="用户不存在")

    exists = (
        await db.execute(select(User.id).where(User.email == email, User.id != user.id))
    ).scalar_one_or_none()
    if exists:
        return ApiResponse(code=400, message="该邮箱已被其他账号使用")
    if not _verify_email_code(email, req.code, request, "change_email"):
        return ApiResponse(code=400, message="验证码错误或已过期")

    user.email = email
    bump_auth_revision(user)
    user.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return ApiResponse(message="邮箱已更新")


@router.get("/me/login-logs", response_model=ApiResponse)
async def my_login_logs(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """当前用户最近的登录记录。"""
    rows = (
        await db.execute(
            select(LoginLog)
            .where(LoginLog.user_id == int(current_user["sub"]))
            .order_by(LoginLog.login_time.desc())
            .limit(20)
        )
    ).scalars().all()
    return ApiResponse(
        message="success",
        data=[
            {
                "id": r.id,
                "ip_address": r.ip_address or "",
                "user_agent": r.user_agent or "",
                "login_time": r.login_time.isoformat() if r.login_time else None,
            }
            for r in rows
        ],
    )


# ---------------------------------------------------------------------------
# 隐私与数据（脱敏展示 / 删除画像数据）—— FR-USER-005 / FR-USER-006
# ---------------------------------------------------------------------------


def _mask_email(email: str) -> str:
    if not email or "@" not in email:
        return email or ""
    name, domain = email.split("@", 1)
    if len(name) <= 2:
        masked = name[0] + "*"
    else:
        masked = name[:2] + "*" * max(1, len(name) - 3) + name[-1]
    return f"{masked}@{domain}"


def _mask_text(text: str, keep: int = 1) -> str:
    text = text or ""
    if len(text) <= keep:
        return text
    return text[:keep] + "*" * (len(text) - keep)


@router.get("/me/data-snapshot", response_model=ApiResponse)
async def my_data_snapshot(
    masked: bool = True,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """我的数据总览（默认脱敏展示），让用户清楚平台存了哪些关于自己的数据。"""
    from ...models.models import SystemSetting
    from .users import _persona_key

    uid = int(current_user["sub"])
    user = (await db.execute(select(User).where(User.id == uid))).scalar_one_or_none()
    if not user:
        return ApiResponse(code=404, message="用户不存在")

    event_count = await db.scalar(
        select(func.count(UserEvent.id)).where(UserEvent.user_id == uid)
    ) or 0
    login_count = await db.scalar(
        select(func.count(LoginLog.id)).where(LoginLog.user_id == uid)
    ) or 0
    crawl_count = await db.scalar(
        select(func.count(CrawlRequest.id)).where(CrawlRequest.user_id == uid)
    ) or 0
    feedback_count = await db.scalar(
        select(func.count(UserFeedback.id)).where(UserFeedback.user_id == uid)
    ) or 0
    persona_setting = await db.get(SystemSetting, _persona_key(uid))
    persona_tag_count = 0
    if persona_setting and isinstance(persona_setting.value, dict):
        tags = persona_setting.value.get("tags")
        if isinstance(tags, dict):
            persona_tag_count = len(tags)

    email = _mask_email(user.email) if masked else user.email
    username = _mask_text(user.username, keep=1) if masked else user.username

    return ApiResponse(
        message="success",
        data={
            "masked": masked,
            "account": {
                "username": username,
                "email": email,
                "nickname": user.nickname or "",
                "created_at": user.created_at.isoformat() if user.created_at else None,
            },
            "profile_fields": {
                "major": user.major or "",
                "target_position": user.target_position or "",
                "target_city": user.target_city or "",
                "current_stage": user.current_stage or "",
                "skills_count": len(user.skills) if isinstance(user.skills, list) else 0,
            },
            "counts": {
                "persona_tags": persona_tag_count,
                "behavior_events": event_count,
                "login_logs": login_count,
                "crawl_requests": crawl_count,
                "feedbacks": feedback_count,
            },
        },
    )


@router.delete("/me/persona", response_model=ApiResponse)
async def erase_my_persona(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """删除/销毁本人的 AI 画像数据：画像矩阵、行为事件与画像向量。

    基础资料（专业、城市、技能等）由用户自行维护，此处不清除。
    """
    from ...models.models import SystemSetting
    from .users import _persona_key

    uid = int(current_user["sub"])

    persona_setting = await db.get(SystemSetting, _persona_key(uid))
    if persona_setting:
        await db.delete(persona_setting)

    events_deleted = await db.scalar(
        select(func.count(UserEvent.id)).where(UserEvent.user_id == uid)
    ) or 0
    await db.execute(delete(UserEvent).where(UserEvent.user_id == uid))
    await db.execute(
        delete(VectorRecord).where(
            VectorRecord.ref_type == "user", VectorRecord.ref_id == uid
        )
    )
    await db.commit()
    return ApiResponse(
        message="AI 画像数据已清除",
        data={"events_deleted": int(events_deleted)},
    )


class ErasureRequestBody(BaseModel):
    reason: str = ""


@router.post("/me/erasure-request", response_model=ApiResponse)
async def request_account_erasure(
    body: ErasureRequestBody,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """提交账号与全部数据的注销/删除申请，通知管理员人工处理。"""
    from ...services.notification_service import notify_admins

    uid = int(current_user["sub"])
    user = (await db.execute(select(User).where(User.id == uid))).scalar_one_or_none()
    if not user:
        return ApiResponse(code=404, message="用户不存在")

    name = user.nickname or user.username
    reason = (body.reason or "").strip()[:200]
    await notify_admins(
        db,
        title="用户申请注销/删除数据",
        content=f"{name}(ID:{uid}) 申请删除个人全部数据。事由：{reason or '未填写'}",
        ntype="system",
        link="/users",
    )
    return ApiResponse(message="删除申请已提交，管理员将尽快处理")
