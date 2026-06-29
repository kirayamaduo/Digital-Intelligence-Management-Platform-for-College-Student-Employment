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
from ...db.database import get_db
from ...models.models import LoginLog, User, UserRole, UserStatus
from ...schemas.schemas import (
    ApiResponse,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
)

router = APIRouter(prefix="/api/v1/auth", tags=["认证"])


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
    """用户注册"""
    # 检查用户名
    result = await db.execute(select(User).where(User.username == req.username))
    if result.scalar_one_or_none():
        return ApiResponse(code=400, message="用户名已存在")

    # 检查邮箱
    result = await db.execute(select(User).where(User.email == req.email))
    if result.scalar_one_or_none():
        return ApiResponse(code=400, message="邮箱已被注册")

    user = User(
        username=req.username,
        email=req.email,
        hashed_password=hash_password(req.password),
        nickname=req.nickname or req.username,
        role=UserRole.USER,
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

    try:
        from ...services.user_event_service import record_user_event
        profile_parts = []
        if user.major:
            profile_parts.append(f"专业: {user.major}")
        if user.target_position:
            profile_parts.append(f"目标岗位: {user.target_position}")
        if user.target_city:
            profile_parts.append(f"目标城市: {user.target_city}")
        if user.current_stage:
            profile_parts.append(f"当前阶段: {user.current_stage}")
        if user.skills:
            profile_parts.append(f"技能: {', '.join(str(s) for s in user.skills)}")
        await record_user_event(
            db,
            user_id=user.id,
            event_type="profile_update",
            content="\n".join(profile_parts),
            source="auth.me",
            source_id=user.id,
            metadata={"profile": body.model_dump(exclude_none=True), "rag_candidate": False},
            immediate=True,
            auto_process=True,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[user-event] profile_update skip: {exc}")

    await db.commit()

    # 同步用户画像向量（混合推荐用）
    try:
        from ...ai import vector_store
        await vector_store.upsert(db, "user", user.id, vector_store.user_profile_text(user))
    except Exception as exc:  # noqa: BLE001
        print(f"[vector] user upsert skip: {exc}")

    return ApiResponse(message="更新成功")
