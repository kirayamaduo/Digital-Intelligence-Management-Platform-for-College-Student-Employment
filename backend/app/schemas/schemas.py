"""Pydantic 数据校验 Schemas"""
from datetime import datetime
from typing import Optional, Any
from pydantic import BaseModel, Field, EmailStr


# ----- Auth -----

class LoginRequest(BaseModel):
    username: str
    password: str


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    email: EmailStr = Field(..., max_length=100)
    password: str = Field(..., min_length=6)
    nickname: Optional[str] = None
    code: str = Field(..., min_length=4, max_length=8, description="邮箱验证码")


class SendEmailCodeRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    email: EmailStr = Field(..., max_length=100)
    code: str = Field(..., min_length=4, max_length=8, description="邮箱验证码")
    new_password: str = Field(..., min_length=6)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user_id: int
    role: str


class RefreshRequest(BaseModel):
    refresh_token: str


# ----- User -----

class UserProfile(BaseModel):
    major: Optional[str] = None
    target_position: Optional[str] = None
    target_city: Optional[str] = None
    current_stage: Optional[str] = None


class UserUpdate(BaseModel):
    nickname: Optional[str] = None
    email: Optional[str] = None
    profile: Optional[UserProfile] = None


class UserOut(BaseModel):
    id: int
    username: str
    email: str
    nickname: Optional[str] = None
    avatar: Optional[str] = None
    role: str
    status: str
    is_verified: bool
    major: Optional[str] = None
    target_position: Optional[str] = None
    target_city: Optional[str] = None
    current_stage: Optional[str] = None
    skills: Optional[list] = None
    created_at: Optional[datetime] = None
    last_login_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class UserListResponse(BaseModel):
    total: int
    items: list[UserOut]


# ----- DataSource -----

class DataSourceCreate(BaseModel):
    name: str
    url: str
    scraper_type: str = "static"
    frequency: str = "daily"
    selector_config: Optional[dict] = None
    headers: Optional[dict] = None


class DataSourceUpdate(BaseModel):
    name: Optional[str] = None
    url: Optional[str] = None
    scraper_type: Optional[str] = None
    frequency: Optional[str] = None
    selector_config: Optional[dict] = None
    headers: Optional[dict] = None
    status: Optional[str] = None


class DataSourceOut(BaseModel):
    id: int
    name: str
    url: str
    scraper_type: str
    frequency: str
    status: str
    last_run_at: Optional[datetime] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ----- Agent -----

class AgentCreate(BaseModel):
    name: str
    role_type: str
    system_prompt: Optional[str] = None
    skills: Optional[list[str]] = None
    model: str = "deepseek-chat"


class AgentUpdate(BaseModel):
    name: Optional[str] = None
    role_type: Optional[str] = None
    system_prompt: Optional[str] = None
    skills: Optional[list[str]] = None
    status: Optional[str] = None
    model: Optional[str] = None


class AgentOut(BaseModel):
    id: int
    name: str
    role_type: str
    system_prompt: Optional[str] = None
    skills: Optional[list] = None
    status: str
    model: str
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ----- Chat / WS -----

class ChatMessageOut(BaseModel):
    id: int
    room_id: int
    user_id: int
    username: Optional[str] = None
    nickname: Optional[str] = None
    content: str
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ChatRoomOut(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    room_type: str
    member_count: int
    is_active: bool
    tags: Optional[list] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ----- Moderation -----

class ModerationOut(BaseModel):
    id: int
    message_id: int
    risk_level: str
    risk_category: Optional[str] = None
    analysis: Optional[str] = None
    reviewed: bool
    action_taken: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ModerationAction(BaseModel):
    record_id: int
    action: str  # ignore / warn / mute / ban


# ----- Stats / Dashboard -----

class DashboardStats(BaseModel):
    total_users: int
    active_users_today: int
    total_jobs: int
    total_articles: int
    total_chat_messages: int
    pending_moderation: int
    total_agents: int
    active_collections: int


class CollectionTrend(BaseModel):
    date: str
    success: int
    fail: int


class LocationStat(BaseModel):
    city: str
    count: int
    longitude: Optional[float] = None
    latitude: Optional[float] = None


class ApiResponse(BaseModel):
    code: int = 200
    message: str = "success"
    data: Optional[Any] = None
