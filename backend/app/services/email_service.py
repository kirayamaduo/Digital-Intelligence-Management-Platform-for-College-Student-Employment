"""邮箱验证码服务

- 生成 / 校验注册邮箱验证码（内存存储，TTL 过期；后端单进程运行）
- 通过 SMTP（QQ 邮箱授权码）发送验证码邮件
"""
from __future__ import annotations

import asyncio
import math
import secrets
import smtplib
import ssl
import time
from collections import deque
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr
from dataclasses import dataclass

from ..core.config import settings


@dataclass
class _CodeEntry:
    code: str
    expires_at: float
    sent_at: float
    failed_attempts: int = 0


# email(lower) -> _CodeEntry  （键格式：{purpose}:{email}，注册与重置互不干扰）
_store: dict[str, _CodeEntry] = {}
_rate_events: dict[tuple[str, str, str], deque[float]] = {}


class EmailCodeRateLimited(Exception):
    def __init__(self, retry_after: int):
        super().__init__("邮箱验证码操作过于频繁")
        self.retry_after = max(1, int(retry_after))


def _store_key(email: str, purpose: str = "register") -> str:
    return f"{purpose.strip().lower()}:{email.strip().lower()}"


def _now() -> float:
    return time.time()


def _purge_expired() -> None:
    now = _now()
    expired = [k for k, v in _store.items() if v.expires_at < now]
    for k in expired:
        _store.pop(k, None)


def _consume_rate_limit(
    action: str,
    email: str,
    source_ip: str,
    purpose: str,
) -> None:
    """Consume one request in independent email and source-IP buckets."""
    now = _now()
    window = settings.EMAIL_RATE_WINDOW_SECONDS
    if action == "send":
        limits = (
            ("email", settings.EMAIL_SEND_MAX_PER_EMAIL),
            ("ip", settings.EMAIL_SEND_MAX_PER_IP),
        )
    else:
        limits = (
            ("email", settings.EMAIL_VERIFY_MAX_PER_EMAIL),
            ("ip", settings.EMAIL_VERIFY_MAX_PER_IP),
        )

    bucket_values = {
        "email": email.strip().lower(),
        "ip": (source_ip or "unknown")[:64],
    }
    buckets: list[deque[float]] = []
    retry_after: list[int] = []
    for dimension, limit in limits:
        # Aggregate all purposes so attackers cannot rotate register/reset/
        # change-email routes to bypass the same email or IP budget.
        key = (action, dimension, bucket_values[dimension])
        events = _rate_events.setdefault(key, deque())
        cutoff = now - window
        while events and events[0] <= cutoff:
            events.popleft()
        if len(events) >= limit:
            retry_after.append(math.ceil(events[0] + window - now))
        buckets.append(events)
    if retry_after:
        raise EmailCodeRateLimited(max(retry_after))
    for events in buckets:
        events.append(now)


def reserve_send(email: str, source_ip: str, purpose: str = "register") -> None:
    """Rate-limit before generating or sending any email."""
    remain = cooldown_remaining(email, purpose)
    if remain > 0:
        raise EmailCodeRateLimited(remain)
    _consume_rate_limit("send", email, source_ip, purpose)


def cooldown_remaining(email: str, purpose: str = "register") -> int:
    """距离可再次发送还需等待的秒数（0 表示可立即发送）"""
    entry = _store.get(_store_key(email, purpose))
    if not entry:
        return 0
    remain = int(settings.EMAIL_CODE_COOLDOWN - (_now() - entry.sent_at))
    return remain if remain > 0 else 0


def generate_and_store(email: str, purpose: str = "register") -> str:
    """生成一个 6 位验证码并存储，返回验证码明文"""
    _purge_expired()
    key = _store_key(email, purpose)
    code = f"{secrets.randbelow(1_000_000):06d}"
    now = _now()
    _store[key] = _CodeEntry(
        code=code,
        expires_at=now + settings.EMAIL_CODE_TTL,
        sent_at=now,
    )
    return code


def invalidate_code(email: str, purpose: str = "register") -> None:
    """Discard a code that was generated but could not be delivered."""
    _store.pop(_store_key(email, purpose), None)


def verify_code(
    email: str,
    code: str,
    purpose: str = "register",
    source_ip: str = "unknown",
) -> bool:
    """校验一次性验证码；单码连续输错五次后立即作废。"""
    _consume_rate_limit("verify", email, source_ip, purpose)
    _purge_expired()
    key = _store_key(email, purpose)
    entry = _store.get(key)
    if not entry:
        return False
    if entry.expires_at < _now():
        _store.pop(key, None)
        return False
    if not secrets.compare_digest(entry.code, (code or "").strip()):
        entry.failed_attempts += 1
        if entry.failed_attempts >= settings.EMAIL_CODE_MAX_VERIFY_ATTEMPTS:
            _store.pop(key, None)
        return False
    _store.pop(key, None)
    return True


def _build_message(to_email: str, code: str, purpose: str = "register") -> MIMEText:
    minutes = max(1, settings.EMAIL_CODE_TTL // 60)
    if purpose == "reset":
        title = "智绘职路 CareerLoop 重置密码验证码"
        heading = "智绘职路 CareerLoop · 重置密码"
        intro = "您正在重置「智绘职路 CareerLoop 求职工作台」账号密码，验证码如下："
    elif purpose == "change_email":
        title = "智绘职路 CareerLoop 更换邮箱验证码"
        heading = "智绘职路 CareerLoop · 更换绑定邮箱"
        intro = "您正在为「智绘职路 CareerLoop 求职工作台」账号更换绑定邮箱，验证码如下："
    else:
        title = "智绘职路 CareerLoop 注册验证码"
        heading = "智绘职路 CareerLoop · 邮箱验证"
        intro = "您正在注册「智绘职路 CareerLoop 求职工作台」账号，验证码如下："
    html = f"""
    <div style="max-width:480px;margin:0 auto;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#1f2329;">
      <h2 style="margin:0 0 8px;font-size:20px;">{heading}</h2>
      <p style="margin:0 0 16px;color:#646a73;font-size:14px;">{intro}</p>
      <div style="font-size:32px;font-weight:700;letter-spacing:8px;color:#2b5cff;background:#f2f5ff;padding:16px;text-align:center;border-radius:10px;">{code}</div>
      <p style="margin:16px 0 0;color:#8a9099;font-size:13px;">验证码 {minutes} 分钟内有效，请勿泄露给他人。如非本人操作请忽略此邮件。</p>
    </div>
    """
    msg = MIMEText(html, "html", "utf-8")
    msg["Subject"] = Header(title, "utf-8")
    msg["From"] = formataddr((str(Header(settings.SMTP_FROM_NAME, "utf-8")), settings.SMTP_USER or ""))
    msg["To"] = to_email
    return msg


def _send_sync(to_email: str, code: str, purpose: str = "register") -> None:
    msg = _build_message(to_email, code, purpose)
    if settings.SMTP_PORT == 465:
        context = ssl.create_default_context()
        with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, context=context, timeout=20) as server:
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.sendmail(settings.SMTP_USER, [to_email], msg.as_string())
    else:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20) as server:
            server.starttls(context=ssl.create_default_context())
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.sendmail(settings.SMTP_USER, [to_email], msg.as_string())


async def send_code_email(to_email: str, code: str, purpose: str = "register") -> None:
    """异步发送验证码邮件（SMTP 为阻塞调用，放入线程池执行）"""
    await asyncio.to_thread(_send_sync, to_email, code, purpose)
