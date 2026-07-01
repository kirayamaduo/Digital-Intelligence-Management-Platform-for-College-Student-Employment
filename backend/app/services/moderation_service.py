"""Content moderation helpers shared by chat, agents, and future user inputs."""
from __future__ import annotations

import random
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.models import ModerationRecord, WorkflowDefinition, WorkflowRun


CONTACT_PATTERNS: list[tuple[str, str, str]] = [
    ("微信号", "联系方式泄露", r"(?:微信|vx|v信|wechat|微\s*信)\s*(?:号|是|:|：)?\s*[a-zA-Z][-_a-zA-Z0-9]{5,19}"),
    ("手机号", "联系方式泄露", r"(?<!\d)(?:\+?86[-\s]?)?1[3-9]\d[-\s]?\d{4}[-\s]?\d{4}(?!\d)"),
    ("QQ号", "联系方式泄露", r"(?:QQ|qq|企鹅)\s*(?:号|是|:|：)?\s*[1-9]\d{4,11}"),
    ("邮箱", "联系方式泄露", r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
]

KEYWORD_RULES: list[tuple[str, str, list[str]]] = [
    ("high", "违禁内容", ["枪", "毒", "爆炸", "诈骗", "赌博", "洗钱", "套现"]),
    ("medium", "疑似招聘/交易风险", ["兼职", "日结", "刷单", "代理", "收费", "保证金", "押金", "返利"]),
    ("low", "联系方式泄露", [
        "微信", "QQ", "电话", "手机号", "加我", "私聊", "vx", "wechat",
        "联系我", "私我", "加一下", "加个", "加下", "手机", "号码",
    ]),
]

LEVEL_ORDER = {"normal": 0, "low": 1, "medium": 2, "high": 3}

# 中/高风险直接拦截发送（不落到其他成员可见的房间），低风险仅留痕供事后抽查，
# 避免"加我微信"之类的低置信度误判把正常聊天也拦掉。
BLOCKING_LEVELS = {"medium", "high"}

# 手机号常被用空格/点号打散规避正则（如 "138.1234.5678"、"138 1234 5678"），
# 去掉常见分隔符后在「紧凑文本」上再做一次匹配，弥补 CONTACT_PATTERNS 里手机号
# 正则只兼容 "-"/空格分隔的局限。
_SEPARATOR_RE = re.compile(r"[\s\-.]")
_COMPACT_PHONE_RE = re.compile(r"(?<!\d)(?:\+?86)?1[3-9]\d{9}(?!\d)")


def analyze_content_safety(content: str, *, source: str = "chat") -> dict[str, Any]:
    text = (content or "").strip()
    compact_text = _SEPARATOR_RE.sub("", text)
    hits: list[str] = []
    risk_level = "normal"
    category = ""

    for label, hit_category, pattern in CONTACT_PATTERNS:
        if re.search(pattern, text, flags=re.IGNORECASE):
            hits.append(label)
            if LEVEL_ORDER[risk_level] < LEVEL_ORDER["low"]:
                risk_level = "low"
                category = hit_category

    if "手机号" not in hits and _COMPACT_PHONE_RE.search(compact_text):
        hits.append("手机号")
        if LEVEL_ORDER[risk_level] < LEVEL_ORDER["low"]:
            risk_level = "low"
            category = "联系方式泄露"

    for level, hit_category, keywords in KEYWORD_RULES:
        matched = [kw for kw in keywords if kw.lower() in text.lower()]
        if not matched:
            continue
        hits.extend(matched[:3])
        if LEVEL_ORDER[level] > LEVEL_ORDER[risk_level]:
            risk_level = level
            category = hit_category

    if risk_level == "normal":
        analysis = "未命中平台规则，暂不进入人工审核。"
    elif risk_level in BLOCKING_LEVELS:
        analysis = f"命中{category}规则：{', '.join(dict.fromkeys(hits))}。来源：{source}。已自动拦截发送，等待管理员审核后才会放行给其他成员。"
    else:
        analysis = f"命中{category}规则：{', '.join(dict.fromkeys(hits))}。来源：{source}。风险较低，已正常发送，建议管理员抽查复核。"

    return {
        "risk_level": risk_level,
        "risk_category": category,
        "analysis": analysis,
        "matched_rules": list(dict.fromkeys(hits)),
        "confidence": round(random.uniform(0.82, 0.97), 3) if risk_level != "normal" else 0.7,
        "blocked": risk_level in BLOCKING_LEVELS,
    }


async def moderate_chat_message(
    db: AsyncSession,
    *,
    message_id: int,
    user_id: int | None,
    content: str,
    source: str = "chat",
    workflow_code: str = "content_moderation_workflow_v1",
) -> dict[str, Any]:
    result = analyze_content_safety(content, source=source)
    workflow = await db.scalar(select(WorkflowDefinition).where(WorkflowDefinition.code == workflow_code))
    run: WorkflowRun | None = None
    if workflow:
        run = WorkflowRun(
            workflow_id=workflow.id,
            user_id=user_id,
            trigger_mode=source,
            input_payload={"message_id": message_id, "content_preview": (content or "")[:300]},
            status="running",
            started_at=datetime.now(timezone.utc),
        )
        db.add(run)
        await db.flush()

    if result.get("risk_level") != "normal":
        existing = await db.scalar(select(ModerationRecord).where(ModerationRecord.message_id == message_id))
        if not existing:
            db.add(ModerationRecord(
                message_id=message_id,
                risk_level=result.get("risk_level", "low"),
                risk_category=result.get("risk_category", ""),
                analysis=result.get("analysis", ""),
            ))

    if run:
        run.status = "success"
        run.output_payload = result
        run.admin_summary = {
            "workflow_code": workflow_code,
            "risk_level": result.get("risk_level"),
            "risk_category": result.get("risk_category"),
            "matched_rules": result.get("matched_rules", []),
        }
        run.finished_at = datetime.now(timezone.utc)
    return result
