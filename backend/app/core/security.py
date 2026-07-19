"""JWT 鉴权与密码工具"""
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple
from jose import jwt, JWTError
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from ..core.config import settings
from ..db.database import get_db
from ..models.models import User, UserStatus

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def create_access_token(data: dict) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire, "type": "access"})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_refresh_token(data: dict) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    to_encode.update({"exp": expire, "type": "refresh"})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_token(token: str) -> dict:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        return payload
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token无效或已过期")


def create_token_pair(
    user_id: int,
    role: str,
    auth_revision: int = 0,
) -> Tuple[str, str]:
    data = {
        "sub": str(user_id),
        "role": role,
        "rev": int(auth_revision or 0),
    }
    return create_access_token(data), create_refresh_token(data)


def bump_auth_revision(user: User) -> int:
    """Invalidate every login token issued before this account change."""
    user.auth_revision = int(user.auth_revision or 0) + 1
    return user.auth_revision


def create_relay_token(user_id: int, version: int) -> str:
    """转发助手令牌：不复用登录会话的短期 access token，长有效期（约10年），
    通过 `ver` 与 runtime_settings.relay_token_version 比对实现"重置即失效"，不需要黑名单。"""
    to_encode = {
        "sub": str(user_id),
        "type": "relay",
        "ver": version,
        "exp": datetime.now(timezone.utc) + timedelta(days=3650),
    }
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未提供认证令牌")
    payload = decode_token(credentials.credentials)
    if payload.get("type") != "access":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token类型错误")
    try:
        user_id = int(payload["sub"])
        token_revision = int(payload.get("rev", 0))
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token载荷无效",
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

    # Never trust a role copied from an old JWT.  Downstream authorization
    # decisions receive the current database role.
    return {
        **payload,
        "sub": str(user.id),
        "role": user.role.value,
        "rev": int(user.auth_revision or 0),
    }


async def require_admin(current_user: dict = Depends(get_current_user)) -> dict:
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="需要管理员权限")
    return current_user
