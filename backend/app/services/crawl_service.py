"""按需爬取服务：安全闸 + 自动判级 + 受控执行。

设计要点：
- 不让 agent 执行任意代码，统一复用 collectors.scraper 的受控爬虫引擎。
- 两级闸门：规则安全闸（SSRF/内网/协议/端口）硬拦截；通过后由 LLM「安全审核员」
  自动判级，normal/low 直接放行并立即抓取（保证聊天 @ 的及时性），medium/high
  进入人工审核队列。全程落库可审计。
"""
from __future__ import annotations

import ipaddress
import json
import socket
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.models import (
    CrawlRequest,
    DataSource,
    DwdCareerArticles,
    DwdJobPost,
    OddsCollectedRecord,
)

ALLOWED_SCHEMES = {"http", "https"}
ALLOWED_PORTS = {None, 80, 443, 8080, 8000}
BLOCKED_HOSTS = {"localhost", "ip6-localhost", "metadata.google.internal"}


def _now():
    return datetime.now(timezone.utc)


def _host_is_safe(host: Optional[str]) -> tuple[bool, str]:
    if not host:
        return False, "缺少主机名"
    if host.lower() in BLOCKED_HOSTS:
        return False, "禁止访问本机/元数据地址"
    try:
        infos = socket.getaddrinfo(host, None)
    except Exception:
        return False, "域名无法解析"
    for info in infos:
        ip = info[4][0]
        try:
            addr = ipaddress.ip_address(ip.split("%")[0])
        except ValueError:
            continue
        if (
            addr.is_private
            or addr.is_loopback
            or addr.is_link_local
            or addr.is_reserved
            or addr.is_multicast
            or addr.is_unspecified
        ):
            return False, f"目标解析到内网/保留地址（{ip}），已拦截"
    return True, ""


def safety_gate(url: str) -> dict:
    """规则安全闸：返回 {ok, risk_level, note}。"""
    try:
        p = urlparse((url or "").strip())
    except Exception:
        return {"ok": False, "risk_level": "blocked", "note": "URL 无法解析"}
    if p.scheme.lower() not in ALLOWED_SCHEMES:
        return {"ok": False, "risk_level": "blocked", "note": "仅允许 http/https"}
    try:
        port = p.port
    except ValueError:
        return {"ok": False, "risk_level": "blocked", "note": "端口非法"}
    if port not in ALLOWED_PORTS:
        return {"ok": False, "risk_level": "blocked", "note": f"端口 {port} 不在允许范围"}
    ok, note = _host_is_safe(p.hostname)
    if not ok:
        return {"ok": False, "risk_level": "blocked", "note": note}
    return {"ok": True, "risk_level": "normal", "note": "通过基础安全检查"}


async def _llm_risk(url: str, reason: str) -> Optional[str]:
    """最佳努力的 LLM 自动判级；无 key/异常时返回 None（视为放行）。"""
    try:
        from ..ai.llm_service import llm_service

        sys_prompt = (
            "你是平台的安全审核员。判断用户请求爬取的网址是否安全合规，"
            "只输出一个风险等级词：normal、low、medium、high。"
            "明显的公开资讯/招聘/政策类站点判 normal 或 low；"
            "涉及登录后私密数据、明显违法、赌博色情诈骗、或可疑可执行下载判 medium 或 high。"
        )
        user_prompt = f"网址：{url}\n用途：{reason or '（未填写）'}\n只回风险等级词。"
        reply = await llm_service.chat(
            messages=[{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_prompt}],
            provider=None,
            temperature=0,
            source="crawl",
        )
        text = (reply or "").lower()
        for level in ("high", "medium", "low", "normal"):
            if level in text:
                return level
    except Exception:
        return None
    return None


async def execute_crawl(db: AsyncSession, req: CrawlRequest) -> str:
    """复用爬虫引擎抓取 → 清洗入库 → 向量索引；返回摘要。"""
    from ..collectors.scraper import run_scraper
    from ..services.cleaner import batch_clean_and_save
    from ..ai import vector_store

    prev_max_job = await db.scalar(select(func.max(DwdJobPost.id))) or 0
    prev_max_article = await db.scalar(select(func.max(DwdCareerArticles.id))) or 0
    host = urlparse(req.url).hostname or "site"
    src = DataSource(
        name=f"用户申请-{host}",
        url=req.url,
        scraper_type="job",
        frequency="manual",
        status="active",
    )
    db.add(src)
    await db.commit()
    await db.refresh(src)

    req.source_id = src.id
    req.status = "running"
    await db.commit()

    scrape_res = await run_scraper(src, db)

    # 反爬/抓取失败：如实反馈，不编造数据
    if scrape_res.get("blocked") or (not scrape_res.get("inserted") and scrape_res.get("error")):
        note = scrape_res.get("error", "未能采集到内容")
        req.status = "failed"
        req.result_summary = note[:500]
        req.reviewed_at = _now()
        await db.commit()
        return note

    if scrape_res.get("type") == "article":
        ods = (
            await db.execute(
                select(OddsCollectedRecord).where(
                    OddsCollectedRecord.source_id == src.id,
                    OddsCollectedRecord.processed == False,  # noqa: E712
                )
            )
        ).scalars().all()
        for it in ods:
            it.processed = True

        indexed = 0
        new_articles = (
            await db.execute(select(DwdCareerArticles).where(DwdCareerArticles.id > prev_max_article))
        ).scalars().all()
        for article in new_articles:
            await vector_store.upsert(
                db,
                "article",
                article.id,
                f"{article.title} {article.summary} {article.source}",
                commit=False,
            )
            indexed += 1
        summary = (
            f"抓取并入库 {scrape_res.get('inserted', scrape_res.get('found', 0))} 条文章/资讯，"
            f"向量索引 {indexed} 条。"
        )
        if new_articles:
            summary += " 示例：" + "、".join(a.title for a in new_articles[:3])
        req.status = "done"
        req.result_summary = summary[:500]
        req.reviewed_at = _now()
        await db.commit()
        return summary

    # 清洗本次抓取产生的 ODS
    ods = (
        await db.execute(
            select(OddsCollectedRecord).where(
                OddsCollectedRecord.source_id == src.id,
                OddsCollectedRecord.processed == False,  # noqa: E712
            )
        )
    ).scalars().all()
    records = []
    for it in ods:
        try:
            data = json.loads(it.raw_content) if (it.raw_content or "").strip().startswith("{") else {"title": (it.raw_content or "")[:100]}
        except Exception:
            data = {"title": (it.raw_content or "")[:100]}
        data.setdefault("source_url", it.url or req.url)
        records.append(data)
        it.processed = True
    stats = await batch_clean_and_save(db, records) if records else {"cleaned": 0, "total": 0}

    # 向量索引本次新入库岗位（按新增 id 判定，避免依赖 source 字段值）
    indexed = 0
    new_jobs = (
        await db.execute(select(DwdJobPost).where(DwdJobPost.id > prev_max_job))
    ).scalars().all()
    for j in new_jobs:
        await vector_store.upsert(
            db, "job", j.id, f"{j.title} {j.company} {j.city} {j.category}", commit=False
        )
        indexed += 1
    await db.commit()

    samples = "、".join(j.title for j in new_jobs[:3]) if new_jobs else ""
    summary = (
        f"抓取原始 {scrape_res.get('inserted', scrape_res.get('found', 0))} 条，"
        f"清洗入库 {stats.get('cleaned', 0)} 条岗位，向量索引 {indexed} 条。"
    )
    if samples:
        summary += f" 示例：{samples}"
    req.status = "done"
    req.result_summary = summary[:500]
    req.reviewed_at = _now()
    await db.commit()
    return summary


async def create_crawl_request(
    db: AsyncSession,
    user_id: int,
    url: str,
    reason: str = "",
    origin: str = "api",
    auto_execute: bool = True,
) -> dict:
    """创建爬取申请并过两级闸门；安全则立即执行。"""
    gate = safety_gate(url)
    req = CrawlRequest(user_id=user_id, url=(url or "").strip(), reason=(reason or "")[:300], origin=origin)

    if not gate["ok"]:
        req.status = "rejected"
        req.risk_level = gate["risk_level"]
        req.risk_note = gate["note"]
        req.reviewed_at = _now()
        db.add(req)
        await db.commit()
        await db.refresh(req)
        return {"status": "rejected", "id": req.id, "reason": gate["note"]}

    level = await _llm_risk(url, reason)
    if level in ("medium", "high"):
        req.status = "pending"
        req.risk_level = level
        req.risk_note = "自动安全审核判为需人工复核"
        db.add(req)
        await db.commit()
        await db.refresh(req)
        return {"status": "pending", "id": req.id, "reason": "已进入人工审核队列，等待管理员确认"}

    req.risk_level = level or "normal"
    req.status = "approved"
    db.add(req)
    await db.commit()
    await db.refresh(req)

    if not auto_execute:
        return {"status": "approved", "id": req.id}

    try:
        summary = await execute_crawl(db, req)
        # 反映 execute_crawl 内部真实状态（done / failed）
        return {"status": req.status, "id": req.id, "summary": summary}
    except Exception as exc:  # noqa: BLE001
        req.status = "failed"
        req.risk_note = str(exc)[:200]
        await db.commit()
        return {"status": "failed", "id": req.id, "error": str(exc)[:200]}
