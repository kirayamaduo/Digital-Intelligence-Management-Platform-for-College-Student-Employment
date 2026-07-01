"""运行期系统设置（持久化 + 内存缓存）。

admin 改的「默认 AI 模型 / provider / 匹配规则」等存到 system_settings 表，
启动时载入缓存；llm_service 在调用时读取这里的 active provider/model。
API Key 不在此存储——仍只从环境变量/.env 读取（安全考虑）。
"""
from __future__ import annotations

from sqlalchemy import select

from ..models.models import SystemSetting

DEFAULTS = {
    "system_name": "数智管理 - 大学生职业发展平台",
    "api_provider": "deepseek",          # deepseek / kimi / ollama
    "api_model": "",                      # 空 = 用 provider 默认模型
    "scraper_timeout": 30,
    "scraper_proxy_url": "",       # 出站代理（http(s):// 或 socks5://host:port），用于绕过部分站点对云主机IP段的网络层屏蔽
    "max_group_members": 100,
    "enable_auto_group_match": True,
    "auto_match_tags": ["target_city", "target_position", "major"],
    "scheduler_enabled": True,             # 数据采集定时调度总开关
    "relay_token_version": 0,              # 转发助手令牌版本号，重置令牌时+1使旧令牌失效，0=从未生成过
    "relay_token_issued_at": "",           # 最近一次生成转发令牌的时间（审计展示，不影响校验）
    "relay_token_issued_by": "",           # 最近一次生成转发令牌的管理员用户名
}

_cache: dict = dict(DEFAULTS)


def get(key: str, default=None):
    return _cache.get(key, DEFAULTS.get(key, default))


def all_settings() -> dict:
    return dict(_cache)


async def load(session_factory) -> dict:
    """从 DB 载入设置到缓存（启动时调用）。"""
    try:
        async with session_factory() as s:
            rows = (await s.execute(select(SystemSetting))).scalars().all()
            for r in rows:
                _cache[r.key] = r.value
    except Exception as exc:  # noqa: BLE001
        print(f"[runtime_settings] load skip: {exc}")
    return dict(_cache)


async def set_many(session_factory, updates: dict) -> dict:
    """更新设置（只接受 DEFAULTS 中的键），持久化并刷新缓存。"""
    async with session_factory() as s:
        for k, v in updates.items():
            if k not in DEFAULTS:
                continue
            row = (await s.execute(select(SystemSetting).where(SystemSetting.key == k))).scalar_one_or_none()
            if row:
                row.value = v
            else:
                s.add(SystemSetting(key=k, value=v))
            _cache[k] = v
        await s.commit()
    return dict(_cache)
