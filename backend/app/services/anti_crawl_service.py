"""AI 反反爬服务：为新增/失效的数据源做「探测 -> 分类 -> （必要时）生成抓取配方 -> 验证」。

设计原则（与 crawl_service.py / cleaning_rules.py 保持一致的务实风格）：
- 网络层不可达（TCP 连接超时/被拒绝）与应用层反爬（403/验证码/JS 空壳）严格区分——
  前者是目标站点按 IP 段屏蔽了本机网络出口，AI 生成的请求头/Cookie 类脚本对此无效，
  只能靠更换出口 IP（代理）解决；后者才是 AI 反反爬真正能起作用的场景。
- 需要登录才能访问的站点直接拒绝，不生成账号密码/验证码绕过之类的脚本。
- AI 只生成受限字段的「抓取配方」（自定义 Header/Cookie/是否需要浏览器渲染/等待选择器等），
  不生成可执行任意代码的脚本，避免引入代码执行风险；这与 cleaning_rules.py 里 AI 生成的
  runner_script 仅作管理员查阅文档、真正执行走安全字段的模式一致。
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import settings
from ..models.models import WorkflowDefinition, WorkflowRun
from .workflow_service import ANTI_CRAWL_WORKFLOW_CODE

# 登录墙常见路径/域名特征
_LOGIN_PATH_HINTS = (
    "login", "signin", "sign_in", "passport", "sso", "cas/login", "oauth", "account/login",
    "user/login", "auth/login",
)
# 登录墙常见页面文案特征（中文站点为主）
_LOGIN_TEXT_HINTS = (
    "请先登录", "扫码登录", "手机号登录", "统一身份认证", "用户登录", "账号登录",
    "登录后继续", "登录后查看", "验证码登录", "微信登录", "please log in", "please sign in",
    "sign in to continue",
)

_PROXY_TEST_TARGETS = [
    "https://edu.sc.gov.cn/",
    "https://rst.sc.gov.cn/",
    "https://www.rc114.com/",
]
_PROXY_TEST_CONTROL = "https://www.baidu.com/"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _extract_json_object(text: str) -> Optional[dict]:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?", "", cleaned, flags=re.IGNORECASE).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()
    try:
        value = json.loads(cleaned)
        return value if isinstance(value, dict) else None
    except Exception:
        match = re.search(r"\{.*\}", cleaned, re.S)
        if not match:
            return None
        try:
            value = json.loads(match.group(0))
            return value if isinstance(value, dict) else None
        except Exception:
            return None


def looks_login_wall(final_url: str, html: str, status: Optional[int] = None) -> tuple[bool, str]:
    """启发式判断：这是否是一个「需要登录才能访问」的页面（区别于验证码/JS空壳类反爬）。"""
    if status == 401:
        return True, "HTTP 401，明确要求登录"
    path = urlparse(final_url or "").path.lower()
    if any(hint in path for hint in _LOGIN_PATH_HINTS):
        return True, f"最终跳转到登录相关路径：{path or final_url}"
    if not html:
        return False, ""
    low = html.lower()
    text_hit = next((hint for hint in _LOGIN_TEXT_HINTS if hint.lower() in low), None)
    has_password_input = bool(re.search(r'type=["\']?password["\']?', low))
    visible = re.sub(r"<[^>]+>", "", html)
    visible_len = len(visible.strip())
    if text_hit and (has_password_input or visible_len < 600):
        return True, f"检测到登录页文案「{text_hit}」"
    if has_password_input and visible_len < 400:
        return True, "页面以密码输入框为主要内容，疑似登录页"
    return False, ""


async def probe_source(url: str, *, proxy_mode: str = "auto") -> dict:
    """直连（必要时自动走代理）探测目标 URL，返回分类结果，不写库。"""
    from ..collectors.scraper import _fetch_html_with_fallback, _looks_blocked
    from types import SimpleNamespace

    probe_target = SimpleNamespace(selector_config={"proxy_mode": proxy_mode})
    fetched = await _fetch_html_with_fallback(url, source=probe_target)

    if fetched.get("network_profile") == "unreachable":
        return {
            "classification": "network_unreachable",
            "ok": False,
            "status": None,
            "final_url": url,
            "error": fetched.get("error"),
            "used_proxy": False,
        }
    if fetched.get("error"):
        return {
            "classification": "network_error",
            "ok": False,
            "status": fetched.get("status"),
            "final_url": fetched.get("final_url") or url,
            "error": fetched.get("error"),
            "used_proxy": fetched.get("used_proxy", False),
        }

    html = fetched.get("html") or ""
    status = fetched.get("status")
    final_url = fetched.get("final_url") or url
    is_login, login_reason = looks_login_wall(final_url, html, status)
    if is_login:
        return {
            "classification": "login_wall",
            "ok": False,
            "status": status,
            "final_url": final_url,
            "error": f"目标站点需要登录才能访问（{login_reason}），系统不支持代管账号密码，已拒绝",
            "html_snippet": html[:800],
            "used_proxy": fetched.get("used_proxy", False),
        }
    if status and status != 200 or _looks_blocked(html):
        return {
            "classification": "anti_bot",
            "ok": False,
            "status": status,
            "final_url": final_url,
            "error": "目标站点存在验证码/风控/JS 空壳等反爬迹象",
            "html_snippet": html[:1500],
            "used_proxy": fetched.get("used_proxy", False),
        }
    return {
        "classification": "ok",
        "ok": True,
        "status": status,
        "final_url": final_url,
        "error": None,
        "html_snippet": html[:500],
        "used_proxy": fetched.get("used_proxy", False),
    }


async def _ensure_workflow(db: AsyncSession) -> Optional[WorkflowDefinition]:
    return await db.scalar(select(WorkflowDefinition).where(WorkflowDefinition.code == ANTI_CRAWL_WORKFLOW_CODE))


def _sanitize_recipe(raw: dict) -> dict:
    """把 AI 输出裁剪为受限字段——只允许配置类字段，不允许任何可执行代码。"""
    def _clip_headers(value) -> dict:
        if not isinstance(value, dict):
            return {}
        out = {}
        for k, v in list(value.items())[:8]:
            key = str(k)[:60]
            val = str(v)[:300]
            if key.lower() in ("host", "content-length"):
                continue
            out[key] = val
        return out

    def _clip_int(value, default, lo, hi) -> int:
        try:
            n = int(value)
        except Exception:
            return default
        return max(lo, min(n, hi))

    return {
        "needs_browser": bool(raw.get("needs_browser")),
        "custom_headers": _clip_headers(raw.get("custom_headers")),
        "custom_cookies": _clip_headers(raw.get("custom_cookies")),
        "wait_selector": str(raw.get("wait_selector") or "")[:120],
        "extra_wait_ms": _clip_int(raw.get("extra_wait_ms"), 1200, 0, 8000),
        "bypassable": bool(raw.get("bypassable", True)),
        "confidence": str(raw.get("confidence") or "medium")[:20],
        "notes": str(raw.get("notes") or "")[:500],
    }


async def generate_scraper_recipe(
    db: AsyncSession,
    *,
    source_name: str,
    url: str,
    probe_result: dict,
    admin_user_id: Optional[int] = None,
) -> dict:
    """调用 LLM 分析探测结果，生成受限字段的抓取配方；记录一条受保护系统工作流的运行。"""
    from ..ai.llm_service import llm_service

    workflow = await _ensure_workflow(db)
    run = None
    if workflow:
        run = WorkflowRun(
            workflow_id=workflow.id,
            user_id=admin_user_id,
            trigger_mode="admin_manual",
            input_payload={"source_name": source_name, "url": url, "probe": probe_result},
            status="running",
            started_at=_now(),
        )
        db.add(run)
        await db.flush()

    fallback_recipe = _sanitize_recipe({
        "needs_browser": True,
        "bypassable": False,
        "confidence": "low",
        "notes": "AI 生成失败，回落为「建议使用浏览器渲染重试」的保守配方，请人工复核。",
    })

    try:
        reply = await llm_service.chat(
            messages=[{
                "role": "user",
                "content": (
                    "你是数据采集反反爬工程师。基于以下探测结果，只输出一个 JSON 对象（不要 Markdown），"
                    '字段：needs_browser(bool，是否需要浏览器渲染才能拿到正文)、'
                    'custom_headers(object，可能有帮助的请求头，如 Referer/Accept-Language，不要编造 Cookie 值)、'
                    'custom_cookies(object，通常留空，除非探测结果里能看出需要的公开 Cookie)、'
                    'wait_selector(string，浏览器渲染时可等待的 CSS 选择器，不确定留空)、'
                    'extra_wait_ms(number，0-8000)、'
                    'bypassable(bool，诚实评估：这类反爬/风控是否可能被绕过；对验证码/滑块等明确判 false)、'
                    'confidence(high/medium/low)、notes(string，简要说明判断依据，不要超过200字)。\n'
                    f"数据源：{source_name}\nURL：{url}\n"
                    f"HTTP状态码：{probe_result.get('status')}\n"
                    f"最终URL：{probe_result.get('final_url')}\n"
                    f"页面片段：{(probe_result.get('html_snippet') or '')[:1200]}"
                ),
            }],
            temperature=0.1,
            source="anti_crawl_recipe",
        )
        parsed = _extract_json_object(reply or "")
        recipe = _sanitize_recipe(parsed) if parsed else fallback_recipe
        if not parsed:
            recipe["notes"] = f"AI 输出解析失败，已使用保守配方。原始回复：{(reply or '')[:200]}"
    except Exception as exc:  # noqa: BLE001
        recipe = dict(fallback_recipe)
        recipe["notes"] = f"AI 生成异常：{str(exc)[:200]}"

    if run:
        run.status = "success"
        run.output_payload = {"recipe": recipe}
        run.finished_at = _now()
        await db.flush()

    return recipe


async def validate_recipe(url: str, recipe: dict, *, proxy_mode: str = "auto") -> dict:
    """用生成的配方重新探测一次，诚实报告是否确实改善（能否拿到正文/不再被判定为反爬）。"""
    from ..collectors.scraper import _looks_blocked, _fetch_html_with_fallback, _fetch_page_with_browser_fallback
    from types import SimpleNamespace

    probe_target = SimpleNamespace(selector_config={"proxy_mode": proxy_mode})

    if recipe.get("needs_browser"):
        rendered = await _fetch_page_with_browser_fallback(
            url, wait_ms=int(recipe.get("extra_wait_ms") or 1200), source=probe_target
        )
        if rendered.get("error"):
            return {"improved": False, "note": rendered["error"]}
        html = rendered.get("html") or ""
        blocked = _looks_blocked(html)
        return {
            "improved": not blocked,
            "note": "浏览器渲染后页面正常" if not blocked else "浏览器渲染后仍疑似反爬/空壳页面",
        }

    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    headers.update(recipe.get("custom_headers") or {})
    fetched = await _fetch_html_with_fallback(url, headers=headers, source=probe_target)
    if fetched.get("error"):
        return {"improved": False, "note": fetched["error"]}
    blocked = _looks_blocked(fetched.get("html") or "") or (fetched.get("status") and fetched["status"] != 200)
    return {
        "improved": not blocked,
        "note": "使用自定义请求头后页面正常" if not blocked else "使用自定义请求头后仍疑似反爬",
    }


async def run_anti_crawl_pipeline(
    db: AsyncSession,
    *,
    source_name: str,
    url: str,
    proxy_mode: str = "auto",
    admin_user_id: Optional[int] = None,
) -> dict:
    """创建/重新检测数据源时调用的总入口：探测 -> 分类 -> （反爬则）生成配方 -> 验证。"""
    probe = await probe_source(url, proxy_mode=proxy_mode)
    result = {"probe": probe, "recipe": None, "validation": None}

    if probe["classification"] == "login_wall":
        result["action"] = "reject"
        return result

    if probe["classification"] == "network_unreachable":
        result["action"] = "allow_with_warning"
        return result

    if probe["classification"] == "anti_bot":
        recipe = await generate_scraper_recipe(
            db, source_name=source_name, url=url, probe_result=probe, admin_user_id=admin_user_id,
        )
        validation = await validate_recipe(url, recipe, proxy_mode=proxy_mode)
        result["recipe"] = recipe
        result["validation"] = validation
        result["action"] = "allow_with_recipe"
        return result

    if probe["classification"] == "network_error":
        result["action"] = "allow_with_warning"
        return result

    result["action"] = "allow"
    return result


async def test_proxy(proxy_url: str, targets: Optional[list[str]] = None) -> dict:
    """给定一个候选代理地址，实测它访问一批「已知会被云主机屏蔽」的站点，不写库。

    用于让管理员逐个尝试机场/自建代理节点，确认哪些节点真正能连通国内政府类站点
    （多数机场节点方向是「境内→境外」，出口若仍是境外 IP，对这批站点通常没有帮助）。
    """
    import httpx

    urls = list(targets or _PROXY_TEST_TARGETS)
    if _PROXY_TEST_CONTROL not in urls:
        urls.append(_PROXY_TEST_CONTROL)

    results = []
    for target in urls:
        start = _now()
        try:
            async with httpx.AsyncClient(
                timeout=10,
                verify=settings.scraper_tls_verify,
                proxy=proxy_url or None,
            ) as client:
                resp = await client.get(target, headers={"User-Agent": "Mozilla/5.0"})
            elapsed = (_now() - start).total_seconds()
            results.append({
                "url": target, "ok": resp.status_code < 400,
                "status": resp.status_code, "elapsed_seconds": round(elapsed, 2),
            })
        except Exception as exc:  # noqa: BLE001
            elapsed = (_now() - start).total_seconds()
            results.append({
                "url": target, "ok": False, "status": None,
                "elapsed_seconds": round(elapsed, 2), "error": f"{type(exc).__name__}: {str(exc)[:120]}",
            })
    gov_ok = sum(1 for r in results if r["url"] != _PROXY_TEST_CONTROL and r["ok"])
    return {
        "proxy_url": proxy_url,
        "results": results,
        "summary": f"{gov_ok}/{len(urls) - 1} 个目标站点通过该代理可访问" if len(urls) > 1 else "",
    }
