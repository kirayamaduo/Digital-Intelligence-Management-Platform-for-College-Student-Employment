"""User management routes — /api/v1/users (admin only)"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import get_current_user, require_admin
from ...db.database import get_db
from ...models.models import SystemSetting, User, UserEvent, UserRole, UserStatus
from ...schemas.schemas import ApiResponse, UserUpdate
from ...services.user_event_service import process_user_events

router = APIRouter(prefix="/api/v1/users", tags=["用户管理"])


class StatusUpdate(BaseModel):
    """状态更新请求体"""
    status: str  # active / disabled / banned


def _persona_key(user_id: int) -> str:
    return f"persona_matrix:user:{user_id}"


def _top_items(items: list, key: str = "score", limit: int = 8) -> list:
    clean = [item for item in items if isinstance(item, dict)]
    return sorted(clean, key=lambda item: float(item.get(key) or 0), reverse=True)[:limit]


def _summarize_persona(setting: SystemSetting | None, user: User) -> dict:
    value = setting.value if setting and isinstance(setting.value, dict) else {}
    final_persona = value.get("final_persona") if isinstance(value.get("final_persona"), dict) else {}
    profile = final_persona.get("profile") if isinstance(final_persona.get("profile"), dict) else {}
    meta = final_persona.get("meta") if isinstance(final_persona.get("meta"), dict) else {}
    matrix = final_persona.get("matrix") if isinstance(final_persona.get("matrix"), dict) else {}
    tags = value.get("tags") if isinstance(value.get("tags"), dict) else {}
    hard_skills = _top_items(profile.get("hard_skills") or [], limit=12)
    soft_skills = _top_items(profile.get("soft_skills") or [], limit=8)
    career_intent = dict(profile.get("career_intent")) if isinstance(profile.get("career_intent"), dict) else {}
    intent_matrix = matrix.get("intent_matrix") if isinstance(matrix.get("intent_matrix"), dict) else {}

    fallback_intents = {
        "target_position": user.target_position,
        "target_city": user.target_city,
        "current_stage": user.current_stage,
        "major": user.major,
    }
    for key, fallback in fallback_intents.items():
        if fallback and not career_intent.get(key):
            career_intent[key] = fallback

    fallback_skills = user.skills if isinstance(user.skills, list) else []
    if fallback_skills and not hard_skills:
        hard_skills = [
            {"name": str(skill), "score": 50, "confidence": 0.5, "source": "profile"}
            for skill in fallback_skills[:12]
        ]

    tag_items = [
        {"key": key, **tag}
        for key, tag in tags.items()
        if isinstance(tag, dict)
    ]
    if not tag_items:
        for key, fallback_value in fallback_intents.items():
            if fallback_value:
                tag_items.append({
                    "key": f"profile.{key}",
                    "value": fallback_value,
                    "score": 50,
                    "source": "profile",
                })
        for skill in fallback_skills[:12]:
            tag_items.append({
                "key": f"profile.skill.{skill}",
                "value": str(skill),
                "score": 50,
                "source": "profile",
            })

    display_tag_count = meta.get("tag_count") or len(tags) or len(tag_items)
    display_confidence = meta.get("average_confidence") or (50 if tag_items else 0)

    return {
        "has_generated": bool(final_persona),
        "updated_at": value.get("updated_at") or final_persona.get("generated_at"),
        "tag_count": display_tag_count,
        "average_confidence": display_confidence,
        "source_summary": meta.get("source_summary") or [],
        "career_intent": career_intent,
        "intent_matrix": intent_matrix,
        "hard_skills": hard_skills,
        "soft_skills": soft_skills,
        "top_tags": _top_items(tag_items, limit=16),
        "final_persona": final_persona,
    }


async def _recent_persona_events(db: AsyncSession, user_id: int, limit: int = 12) -> list[dict]:
    rows = (
        await db.execute(
            select(UserEvent)
            .where(UserEvent.user_id == user_id)
            .order_by(UserEvent.created_at.desc(), UserEvent.id.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [
        {
            "id": event.id,
            "event_type": event.event_type,
            "source": event.source,
            "source_id": event.source_id,
            "processed": event.processed,
            "content": (event.content or "")[:180],
            "metadata": event.metadata_json or {},
            "created_at": event.created_at,
        }
        for event in rows
    ]


async def _persona_event_counts(db: AsyncSession, user_id: int) -> dict:
    total = await db.scalar(select(func.count(UserEvent.id)).where(UserEvent.user_id == user_id)) or 0
    pending = await db.scalar(
        select(func.count(UserEvent.id)).where(
            UserEvent.user_id == user_id,
            UserEvent.processed == False,  # noqa: E712
        )
    ) or 0
    processed = await db.scalar(
        select(func.count(UserEvent.id)).where(
            UserEvent.user_id == user_id,
            UserEvent.processed == True,  # noqa: E712
        )
    ) or 0
    return {"total": total, "pending": pending, "processed": processed}


def _user_to_dict(user: User, persona: dict | None = None) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "nickname": user.nickname,
        "role": user.role.value,
        "status": user.status.value,
        "is_verified": user.is_verified,
        "major": user.major,
        "target_position": user.target_position,
        "target_city": user.target_city,
        "current_stage": user.current_stage,
        "skills": user.skills or [],
        "persona": persona or {},
        "created_at": user.created_at,
        "last_login_at": user.last_login_at,
    }


@router.get("", response_model=ApiResponse)
async def list_users(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    keyword: str = Query(None, description="搜索关键词"),
    role: str = Query(None, description="按角色筛选"),
    status_filter: str = Query(None, alias="status", description="按状态筛选"),
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """分页获取用户列表"""
    query = select(User)

    if keyword:
        query = query.where(
            User.username.like(f"%{keyword}%")
            | User.email.like(f"%{keyword}%")
            | User.nickname.like(f"%{keyword}%")
        )
    if role:
        query = query.where(User.role == role)
    if status_filter:
        query = query.where(User.status == status_filter)

    # 总数
    count_q = select(func.count()).select_from(query.subquery())
    total_result = await db.execute(count_q)
    total = total_result.scalar()

    # 分页
    offset = (page - 1) * page_size
    query = query.offset(offset).limit(page_size).order_by(User.created_at.desc())
    result = await db.execute(query)
    users = result.scalars().all()
    user_ids = [user.id for user in users]
    persona_rows = (
        await db.execute(select(SystemSetting).where(SystemSetting.key.in_([_persona_key(uid) for uid in user_ids])))
        if user_ids else None
    )
    persona_by_key = {row.key: row for row in persona_rows.scalars().all()} if persona_rows else {}

    return ApiResponse(data={
        "total": total,
        "items": [
            _user_to_dict(user, _summarize_persona(persona_by_key.get(_persona_key(user.id)), user))
            for user in users
        ],
    })


@router.get("/{user_id}", response_model=ApiResponse)
async def get_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """获取单个用户详情"""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        return ApiResponse(code=404, message="用户不存在")

    setting = await db.get(SystemSetting, _persona_key(user.id))
    data = _user_to_dict(user, _summarize_persona(setting, user))
    data["persona_events"] = await _recent_persona_events(db, user.id)
    data["persona_event_counts"] = await _persona_event_counts(db, user.id)
    return ApiResponse(data=data)


@router.post("/{user_id}/persona/process", response_model=ApiResponse)
async def process_user_persona(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """Immediately process pending persona events for one user."""
    user = await db.get(User, user_id)
    if not user:
        return ApiResponse(code=404, message="用户不存在")
    result = await process_user_events(db, user_id=user_id)
    setting = await db.get(SystemSetting, _persona_key(user_id))
    data = _user_to_dict(user, _summarize_persona(setting, user))
    data["persona_events"] = await _recent_persona_events(db, user_id)
    data["persona_event_counts"] = await _persona_event_counts(db, user_id)
    return ApiResponse(data={"result": result, "user": data}, message="画像处理已执行")


@router.put("/{user_id}", response_model=ApiResponse)
async def update_user(
    user_id: int,
    update: UserUpdate,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """更新用户信息"""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        return ApiResponse(code=404, message="用户不存在")

    if update.nickname is not None:
        user.nickname = update.nickname
    if update.email is not None:
        user.email = update.email
    if update.profile is not None:
        if update.profile.major is not None:
            user.major = update.profile.major
        if update.profile.target_position is not None:
            user.target_position = update.profile.target_position
        if update.profile.target_city is not None:
            user.target_city = update.profile.target_city
        if update.profile.current_stage is not None:
            user.current_stage = update.profile.current_stage

    await db.commit()
    return ApiResponse(message="更新成功")


@router.put("/{user_id}/status", response_model=ApiResponse)
async def update_user_status(
    user_id: int,
    body: StatusUpdate,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """修改用户状态 active / disabled / banned"""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        return ApiResponse(code=404, message="用户不存在")

    # 校验状态值
    try:
        new_status = UserStatus(body.status)
    except ValueError:
        return ApiResponse(code=400, message=f"无效的状态值: {body.status}")

    user.status = new_status
    await db.commit()
    return ApiResponse(message=f"用户状态已变更为: {new_status.value}")


@router.delete("/{user_id}", response_model=ApiResponse)
async def delete_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """软删除用户（将状态设为 disabled）"""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        return ApiResponse(code=404, message="用户不存在")

    user.status = UserStatus.DISABLED
    await db.commit()
    return ApiResponse(message="用户已禁用")
