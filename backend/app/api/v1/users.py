"""User management routes — /api/v1/users (admin only)"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import get_current_user, require_admin
from ...db.database import get_db
from ...models.models import User, UserRole, UserStatus
from ...schemas.schemas import ApiResponse, UserUpdate

router = APIRouter(prefix="/api/v1/users", tags=["用户管理"])


class StatusUpdate(BaseModel):
    """状态更新请求体"""
    status: str  # active / disabled / banned


def _user_to_dict(user: User) -> dict:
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

    return ApiResponse(data={"total": total, "items": [_user_to_dict(u) for u in users]})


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

    return ApiResponse(data=_user_to_dict(user))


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
