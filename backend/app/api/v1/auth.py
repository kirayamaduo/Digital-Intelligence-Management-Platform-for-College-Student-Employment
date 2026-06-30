"""Auth routes — /api/v1/auth"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import (
    create_token_pair,
    decode_token,
    get_current_user,
    hash_password,
    verify_password,
)
from ...db.database import get_db
from ...models.models import LoginLog, SystemSetting, User, UserEvent, UserRole, UserStatus
from ...schemas.schemas import (
    ApiResponse,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
)

router = APIRouter(prefix="/api/v1/auth", tags=["认证"])


def _persona_key(user_id: int) -> str:
    return f"persona_matrix:user:{user_id}"


def _top_persona_tags(value: dict, user: User) -> list[dict]:
    final_persona = value.get("final_persona") if isinstance(value.get("final_persona"), dict) else {}
    tags = value.get("tags") if isinstance(value.get("tags"), dict) else {}
    tag_items = [
        {"key": key, **tag}
        for key, tag in tags.items()
        if isinstance(tag, dict)
    ]
    if not tag_items:
        for key, fallback in {
            "major": user.major,
            "target_position": user.target_position,
            "target_city": user.target_city,
            "current_stage": user.current_stage,
        }.items():
            if fallback:
                tag_items.append({"key": f"profile.{key}", "value": fallback, "score": 50, "source": "profile"})
        for skill in (user.skills or [])[:8] if isinstance(user.skills, list) else []:
            tag_items.append({"key": f"profile.skill.{skill}", "value": str(skill), "score": 50, "source": "profile"})
    tag_items = sorted(tag_items, key=lambda item: float(item.get("score") or 0), reverse=True)
    meta = final_persona.get("meta") if isinstance(final_persona.get("meta"), dict) else {}
    return tag_items[:12], meta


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


@router.get("/me/persona", response_model=ApiResponse)
async def get_my_persona(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """当前用户查看自己的画像演化摘要。"""
    user_id = int(current_user["sub"])
    user = await db.get(User, user_id)
    if not user:
        return ApiResponse(code=404, message="用户不存在")

    setting = await db.get(SystemSetting, _persona_key(user_id))
    value = setting.value if setting and isinstance(setting.value, dict) else {}
    tags, meta = _top_persona_tags(value, user)
    events = (
        await db.execute(
            select(UserEvent)
            .where(UserEvent.user_id == user_id)
            .order_by(UserEvent.created_at.desc(), UserEvent.id.desc())
            .limit(12)
        )
    ).scalars().all()
    total = await db.scalar(select(func.count(UserEvent.id)).where(UserEvent.user_id == user_id)) or 0
    pending = await db.scalar(
        select(func.count(UserEvent.id)).where(
            UserEvent.user_id == user_id,
            UserEvent.processed == False,  # noqa: E712
        )
    ) or 0
    final_persona = value.get("final_persona") if isinstance(value.get("final_persona"), dict) else {}
    return ApiResponse(data={
        "has_generated": bool(value.get("final_persona")),
        "updated_at": value.get("updated_at") or final_persona.get("generated_at"),
        "tag_count": meta.get("tag_count") or len(tags),
        "average_confidence": meta.get("average_confidence") or (50 if tags else 0),
        "top_tags": tags,
        "event_counts": {"total": total, "pending": pending, "processed": max(total - pending, 0)},
        "events": [
            {
                "id": event.id,
                "event_type": event.event_type,
                "source": event.source,
                "content": (event.content or "")[:180],
                "processed": event.processed,
                "created_at": event.created_at,
            }
            for event in events
        ],
    })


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
