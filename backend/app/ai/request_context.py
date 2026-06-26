"""通过 contextvar 在「agent 调用技能」时传递当前用户/房间上下文。

技能由 LLM function-calling 触发，registry.execute(name, **args) 不带用户信息；
crawl 等需要归属用户的技能从这里读取上下文。
"""
from contextvars import ContextVar
from typing import Optional

_current_user_id: ContextVar[Optional[int]] = ContextVar("current_user_id", default=None)
_current_room_id: ContextVar[Optional[int]] = ContextVar("current_room_id", default=None)
_current_origin: ContextVar[str] = ContextVar("current_origin", default="api")


def set_request_context(user_id: Optional[int], room_id: Optional[int] = None, origin: str = "api"):
    _current_user_id.set(user_id)
    _current_room_id.set(room_id)
    _current_origin.set(origin)


def get_user_id() -> Optional[int]:
    return _current_user_id.get()


def get_room_id() -> Optional[int]:
    return _current_room_id.get()


def get_origin() -> str:
    return _current_origin.get()
