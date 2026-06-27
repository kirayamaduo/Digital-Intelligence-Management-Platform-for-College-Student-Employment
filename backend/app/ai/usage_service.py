"""LLM 调用用量记录与成本估算（管理端 Token 统计）。"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import async_sessionmaker

from ..models.models import LlmUsageLog

# 演示用单价：元 / 百万 token（近似官方标价，仅供运营看板参考）
PRICE_PER_MILLION = {
    "deepseek": {"input": 1.0, "output": 2.0},
    "kimi": {"input": 12.0, "output": 12.0},
}


def estimate_cost_yuan(provider: str, prompt_tokens: int, completion_tokens: int) -> float:
    rates = PRICE_PER_MILLION.get(provider, {"input": 2.0, "output": 4.0})
    return round(
        prompt_tokens * rates["input"] / 1_000_000
        + completion_tokens * rates["output"] / 1_000_000,
        6,
    )


async def record_llm_usage(
    session_factory: async_sessionmaker,
    *,
    provider: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    source: str = "api",
    user_id: int | None = None,
) -> None:
    total = prompt_tokens + completion_tokens
    if total <= 0:
        return
    cost = estimate_cost_yuan(provider, prompt_tokens, completion_tokens)
    async with session_factory() as db:
        db.add(LlmUsageLog(
            user_id=user_id,
            provider=provider,
            model=model,
            source=source or "api",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total,
            cost_yuan=cost,
            created_at=datetime.now(timezone.utc),
        ))
        await db.commit()
