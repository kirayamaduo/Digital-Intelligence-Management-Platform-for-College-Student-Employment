"""画像上下文服务（借鉴 Apache Unomi 的 Profile / Segment / Score 思路）。

Unomi 把用户画像拆成三层：
- properties  —— 面向用户、可自由扩展的键值（这里对应基本资料 + 自贴标签）
- segments    —— 由条件动态计算出的「所属人群」，属性一变就可能进出
- scores      —— 各类量化评分

本项目不引入 Java / Elasticsearch 那套重架构，只在现有 FastAPI + SQLite 上，
用规则计算出「就业场景」的 segments 与 scores，并提供一份统一的画像关键词，
让推荐 / 撮合 / 向量检索都消费同一份画像信号（含用户自贴标签）。
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from ..models.models import User
from .interest_service import recent_interest_keywords


# ---------------------------------------------------------------------------
# 统一画像关键词：把静态资料、自贴标签、近期行为兴趣揉成同一份信号源
# ---------------------------------------------------------------------------


def _dedupe(values: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in values:
        text = str(raw or "").strip()
        if not text:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
    return out


async def collect_persona_keywords(
    db: AsyncSession,
    user: User,
    manual_tags: list[str] | None = None,
    include_behavior: bool = True,
) -> list[str]:
    """一份供推荐 / 撮合 / 向量共用的画像关键词。

    包含：专业、意向城市、目标岗位、当前阶段、技能、**用户自贴标签**、近期行为兴趣词。
    这样「我的标签」不再只是展示，而是真正参与匹配。
    """
    kws: list[str] = []
    for field in (user.target_city, user.target_position, user.major, user.current_stage):
        if field:
            kws.append(str(field))
    for skill in (user.skills if isinstance(user.skills, list) else []):
        kws.append(str(skill))
    for tag in (manual_tags or []):
        kws.append(str(tag))
    if include_behavior:
        try:
            kws.extend(await recent_interest_keywords(db, user.id))
        except Exception:  # noqa: BLE001 - 行为词属于增强项，失败不应影响主流程
            pass
    return _dedupe(kws)


# ---------------------------------------------------------------------------
# Segments —— 就业场景的动态人群分群（规则即 Unomi 的 condition）
# ---------------------------------------------------------------------------

# 方向类分群：命中任一关键词即归入该人群（关键词均小写匹配）
_DIRECTION_SEGMENTS: list[tuple[str, str, str, list[str]]] = [
    ("dir_frontend", "前端 / 移动端", "偏向 Web 前端、移动端开发",
     ["前端", "vue", "react", "javascript", "typescript", "css", "html", "小程序", "flutter", "web"]),
    ("dir_backend", "后端 / 服务端", "偏向服务端、后端开发",
     ["后端", "java", "spring", "python", "golang", "node", "php", "微服务", "服务端", "c++"]),
    ("dir_algo_ai", "算法 / 人工智能", "偏向算法、AI、大模型方向",
     ["算法", "ai", "人工智能", "机器学习", "深度学习", "nlp", "cv", "大模型", "llm", "pytorch", "tensorflow"]),
    ("dir_data", "数据 / 分析", "偏向数据分析、数据工程方向",
     ["数据", "data", "sql", "分析", "bi", "数仓", "spark", "hadoop", "挖掘", "统计"]),
    ("dir_product", "产品 / 运营", "偏向产品经理、运营策划方向",
     ["产品", "运营", "pm", "策划", "增长"]),
    ("dir_test_ops", "测试 / 运维", "偏向测试、运维、DevOps 方向",
     ["测试", "qa", "运维", "devops", "自动化测试", "ci/cd"]),
    ("dir_design", "设计 / 交互", "偏向 UI / UX 设计方向",
     ["设计", "ui", "ux", "视觉", "交互", "figma"]),
]

# 阶段类分群：按当前阶段文本判定
_STAGE_SEGMENTS: list[tuple[str, str, str, list[str]]] = [
    ("stage_fresh", "应届求职中", "应届毕业、正在找工作", ["应届", "求职"]),
    ("stage_intern", "在校实习中", "在校学生、寻找实习", ["在校", "实习"]),
    ("stage_postgrad", "考研 / 深造", "备战考研或继续深造", ["考研", "备考", "深造", "读研"]),
    ("stage_employed", "已就业", "已经入职工作", ["已就业", "在职"]),
]


def _match_keywords(blob: str, keywords: list[str]) -> list[str]:
    return [kw for kw in keywords if kw in blob]


def compute_segments(
    user: User,
    manual_tags: list[str],
    keywords: list[str],
    system_traits: list[dict] | None = None,
    event_total: int = 0,
) -> list[dict]:
    """依据画像属性动态计算「所属人群」。每人分群数量与内容都不同。

    返回 [{id, label, description, reason, kind}]，kind ∈ direction/stage/city/activity。
    """
    system_traits = system_traits or []
    # 汇总一份小写文本 blob 用于关键词命中（方向判定）
    blob_parts = [user.target_position or "", user.major or ""]
    blob_parts += [str(s) for s in (user.skills if isinstance(user.skills, list) else [])]
    blob_parts += list(manual_tags or [])
    blob_parts += list(keywords or [])
    blob_parts += [str(t.get("value", "")) for t in system_traits]
    blob = " ".join(blob_parts).lower()

    segments: list[dict] = []

    # 方向类：按命中关键词数量排序，最多保留 3 个，突出主方向、避免过杂
    direction_hits: list[tuple[int, dict]] = []
    for seg_id, label, desc, kws in _DIRECTION_SEGMENTS:
        hits = _match_keywords(blob, kws)
        if hits:
            direction_hits.append((len(hits), {
                "id": seg_id,
                "kind": "direction",
                "label": label,
                "description": desc,
                "reason": "、".join(_dedupe(hits)[:3]),
            }))
    direction_hits.sort(key=lambda x: x[0], reverse=True)
    segments.extend(seg for _, seg in direction_hits[:3])

    # 阶段类（互斥，取第一个命中）
    stage_text = (user.current_stage or "").lower()
    for seg_id, label, desc, kws in _STAGE_SEGMENTS:
        if any(kw in stage_text for kw in kws):
            segments.append({
                "id": seg_id,
                "kind": "stage",
                "label": label,
                "description": desc,
                "reason": user.current_stage or "",
            })
            break

    # 城市类
    if user.target_city:
        segments.append({
            "id": f"city_{user.target_city}",
            "kind": "city",
            "label": f"{user.target_city} · 同城求职",
            "description": f"意向城市为 {user.target_city}",
            "reason": user.target_city,
        })

    # 活跃度类
    tag_and_skill = len(manual_tags or []) + len(user.skills if isinstance(user.skills, list) else [])
    if event_total >= 10:
        segments.append({
            "id": "high_activity",
            "kind": "activity",
            "label": "高活跃探索者",
            "description": "频繁使用问数、检索、讨论等功能",
            "reason": f"{event_total} 条行为信号",
        })
    elif event_total < 3 and tag_and_skill < 3:
        segments.append({
            "id": "newcomer",
            "kind": "activity",
            "label": "新手起步",
            "description": "刚开始使用平台，画像还在积累",
            "reason": "行为与标签较少",
        })

    if tag_and_skill >= 6:
        segments.append({
            "id": "skill_rich",
            "kind": "activity",
            "label": "画像丰富",
            "description": "技能与标签信息较完整",
            "reason": f"{tag_and_skill} 个技能/标签",
        })

    return segments


# ---------------------------------------------------------------------------
# Scores —— 就业相关的量化评分（借鉴 Unomi scores）
# ---------------------------------------------------------------------------


def compute_profile_completeness(user: User, manual_tags: list[str]) -> int:
    """基础画像完整度 0-100（后端口径，与前端加权一致的近似）。"""
    score = 0
    if user.major:
        score += 15
    if user.target_city:
        score += 15
    if user.target_position:
        score += 20
    if user.current_stage:
        score += 15
    skills = user.skills if isinstance(user.skills, list) else []
    score += min(len(skills), 3) / 3 * 20
    score += min(len(manual_tags or []), 3) / 3 * 15
    return int(round(min(score, 100)))


def compute_scores(
    user: User,
    manual_tags: list[str],
    segments: list[dict],
    event_total: int,
) -> list[dict]:
    """返回 [{key,label,value,hint}]，value 为 0-100。"""
    completeness = compute_profile_completeness(user, manual_tags)

    has_direction = any(s["kind"] == "direction" for s in segments)
    skills = user.skills if isinstance(user.skills, list) else []
    readiness = (
        completeness * 0.4
        + (25 if has_direction else 0)
        + min(len(skills), 4) / 4 * 20
        + min(event_total, 8) / 8 * 15
    )
    activity = min(event_total, 20) / 20 * 100

    def band(v: int) -> str:
        if v >= 75:
            return "较高"
        if v >= 45:
            return "中等"
        return "偏低"

    readiness_i = int(round(min(readiness, 100)))
    activity_i = int(round(activity))

    return [
        {
            "key": "profile_completeness",
            "label": "资料完整度",
            "value": completeness,
            "hint": "补全专业、城市、岗位、技能与标签可提升",
        },
        {
            "key": "job_readiness",
            "label": "求职就绪度",
            "value": readiness_i,
            "hint": f"{band(readiness_i)}：由资料、方向清晰度、技能与活跃度综合计算",
        },
        {
            "key": "activity",
            "label": "平台活跃度",
            "value": activity_i,
            "hint": f"{band(activity_i)}：来自问数、检索、讨论等行为",
        },
    ]
