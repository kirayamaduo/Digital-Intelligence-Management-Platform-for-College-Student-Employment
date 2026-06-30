"""Auth routes — /api/v1/auth"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import (
    create_token_pair,
    decode_token,
    get_current_user,
    hash_password,
    verify_password,
)
from ...core.config import settings
from ...db.database import get_db
from ...models.models import LoginLog, User, UserRole, UserStatus
from ...schemas.schemas import (
    ApiResponse,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    SendEmailCodeRequest,
    TokenResponse,
    UserOut,
)
from ...services import email_service

router = APIRouter(prefix="/api/v1/auth", tags=["认证"])


@router.post("/send-email-code", response_model=ApiResponse)
async def send_email_code(req: SendEmailCodeRequest, db: AsyncSession = Depends(get_db)):
    """发送注册邮箱验证码到真实邮箱"""
    email = str(req.email).strip().lower()

    # 邮箱已注册则无需再发
    result = await db.execute(select(User).where(User.email == email))
    if result.scalar_one_or_none():
        return ApiResponse(code=400, message="该邮箱已被注册")

    if not settings.smtp_enabled:
        return ApiResponse(code=503, message="邮件服务未配置，请联系管理员")

    remain = email_service.cooldown_remaining(email)
    if remain > 0:
        return ApiResponse(code=429, message=f"发送过于频繁，请 {remain} 秒后再试")

    code = email_service.generate_and_store(email)
    try:
        await email_service.send_code_email(email, code)
    except Exception as exc:  # noqa: BLE001
        return ApiResponse(code=500, message=f"验证码发送失败：{exc}")

    return ApiResponse(message="验证码已发送，请查收邮箱（注意垃圾箱）")


@router.post("/login", response_model=ApiResponse)
async def login(req: LoginRequest, db: AsyncSession = Depends(get_db)):
    """用户登录"""
    result = await db.execute(select(User).where(User.username == req.username))
    user = result.scalar_one_or_none()

    if not user or not verify_password(req.password, user.hashed_password):
        return ApiResponse(code=401, message="用户名或密码错误")

    if user.status != UserStatus.ACTIVE:
        return ApiResponse(code=403, message="账号已被禁用")

    # 记录登录日志
    log = LoginLog(
        user_id=user.id,
        ip_address=None,
        user_agent=None,
    )
    user.last_login_at = datetime.now(timezone.utc)
    db.add(log)
    await db.commit()

    access_token, refresh_token = create_token_pair(user.id, user.role.value)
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
async def register(req: RegisterRequest, db: AsyncSession = Depends(get_db)):
    """用户注册（需通过真实邮箱验证码校验）"""
    email = str(req.email).strip().lower()

    # 检查用户名
    result = await db.execute(select(User).where(User.username == req.username))
    if result.scalar_one_or_none():
        return ApiResponse(code=400, message="用户名已存在")

    # 检查邮箱
    result = await db.execute(select(User).where(User.email == email))
    if result.scalar_one_or_none():
        return ApiResponse(code=400, message="邮箱已被注册")

    # 校验邮箱验证码
    if settings.smtp_enabled and not email_service.verify_code(email, req.code):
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

    access_token, refresh_token = create_token_pair(user.id, user.role.value)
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


@router.post("/refresh", response_model=ApiResponse)
async def refresh_token(req: RefreshRequest):
    """刷新 access token"""
    payload = decode_token(req.refresh_token)
    if payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Token 类型错误"
        )

    access_token, refresh_token = create_token_pair(
        int(payload["sub"]), payload.get("role", "user")
    )
    return ApiResponse(
        message="刷新成功",
        data={
            "access_token": access_token,
            "refresh_token": refresh_token,
        },
    )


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
