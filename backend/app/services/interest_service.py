"""近期行为兴趣关键词提取。

从 UserEvent（岗位搜索/资讯搜索/职业测评/问数）里提炼高频关键词，
用于给"同学/群组智能推荐"加上一层行为个性化信号——
而不是只看用户画像里那几个静态字段。
"""
from __future__ import annotations

from collections import Counter, defaultdict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..ai.vector_store import tokenize
from ..models.models import UserEvent

# 这几类事件的 content 是用户主动输入的搜索词/测评结果，信噪比最高，
# 排除 chat_log / agent_talk 等自由聊天文本，避免噪声词干扰匹配。
INTEREST_EVENT_TYPES = ("job_search", "article_search", "career_assessment", "data_query")
EVENTS_PER_USER_LIMIT = 15
DEFAULT_TOP_K = 8

STOPWORDS = {
    "的", "了", "和", "与", "在", "是", "我", "要", "想", "找", "请", "请问", "这个", "那个",
    "如何", "怎么", "什么", "一下", "可以", "有没有", "岗位", "工作", "招聘", "求职", "查询",
    "有哪些", "多少", "关于", "以及", "还有", "对于", "怎样", "哪些", "情况",
}


def _keywords_from_contents(contents: list[str], top_k: int) -> list[str]:
    counter: Counter[str] = Counter()
    for text in contents:
        for tok in tokenize(text):
            if len(tok) >= 2 and tok not in STOPWORDS:
                counter[tok] += 1
    return [w for w, _ in counter.most_common(top_k)]


async def batch_recent_interest_keywords(
    db: AsyncSession,
    user_ids: list[int],
    per_user_limit: int = EVENTS_PER_USER_LIMIT,
    top_k: int = DEFAULT_TOP_K,
) -> dict[int, list[str]]:
    """批量提取一批用户最近的行为关键词（一次查询，避免逐个用户查一次的 N+1）。"""
    if not user_ids:
        return {}

    rows = (
        await db.execute(
            select(UserEvent.user_id, UserEvent.content)
            .where(
                UserEvent.user_id.in_(user_ids),
                UserEvent.event_type.in_(INTEREST_EVENT_TYPES),
                UserEvent.content != "",
            )
            .order_by(UserEvent.created_at.desc())
        )
    ).all()

    contents_by_user: dict[int, list[str]] = defaultdict(list)
    for user_id, content in rows:
        bucket = contents_by_user[user_id]
        if len(bucket) < per_user_limit:
            bucket.append(content)

    return {
        user_id: _keywords_from_contents(contents, top_k)
        for user_id, contents in contents_by_user.items()
    }


async def recent_interest_keywords(db: AsyncSession, user_id: int, top_k: int = DEFAULT_TOP_K) -> list[str]:
    """单个用户版本（群组推荐场景只需要当前用户这一份）。"""
    mapping = await batch_recent_interest_keywords(db, [user_id], top_k=top_k)
    return mapping.get(user_id, [])
