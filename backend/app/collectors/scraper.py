"""爬虫引擎 - 数据采集核心模块

设计原则（务实且诚实）：
- 静态/半静态页面：抓取 → 识别反爬空壳 → LLM 智能抽取结构化岗位（兜底正则）。
- 提供真实可抓的实时来源适配器：RemoteOK(JSON API)、V2EX 酷工作、GitHub Trending。
- 对 Boss直聘/拉勾 这类「需登录 + JS 渲染 + 风控验证码」的站点：服务器端直接 GET 拿到的
  是空壳/验证页，会被识别为 blocked 并如实反馈，绝不编造数据。
"""
import json
import httpx
import re
from datetime import datetime, date
from urllib.parse import parse_qs, quote_plus, urljoin, urlparse
from bs4 import BeautifulSoup
from typing import Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..core.config import settings
from ..core import runtime_settings
from ..models.models import DataSource, OddsCollectedRecord, DwdJobPost, DwdCareerArticles

# 浏览器导航失败信息中常见的「网络层不可达」关键词（区别于反爬/登录墙等应用层信号）。
_NETWORK_ERROR_HINTS = (
    "err_connection", "err_timed_out", "err_name_not_resolved", "err_connection_refused",
    "err_connection_reset", "net::", "connection timed out", "timeout 30000ms exceeded",
    "timeout 15000ms exceeded",
)


def _effective_timeout() -> int:
    """读取管理员在设置页配置的采集超时（秒），取不到则回落 .env 默认值。"""
    try:
        value = int(runtime_settings.get("scraper_timeout", settings.SCRAPER_TIMEOUT) or settings.SCRAPER_TIMEOUT)
        return max(5, value)
    except Exception:
        return settings.SCRAPER_TIMEOUT


def _configured_proxy_url() -> Optional[str]:
    """读取管理员在设置页配置的出站代理（如机场/自建代理的 http(s):// 或 socks5:// 地址）。"""
    try:
        proxy = str(runtime_settings.get("scraper_proxy_url", "") or "").strip()
    except Exception:
        proxy = ""
    return proxy or None


def _source_selector_config(source) -> dict:
    cfg = getattr(source, "selector_config", None)
    return cfg if isinstance(cfg, dict) else {}


def _proxy_mode_for_source(source) -> str:
    """auto=直连失败时自动改走代理重试；always=强制走代理；never=永不用代理。"""
    if source is None:
        return "auto"
    mode = str(_source_selector_config(source).get("proxy_mode") or "auto").strip().lower()
    return mode if mode in ("auto", "always", "never") else "auto"


def _relay_mode_for_source(source) -> str:
    """auto=直连（和可选代理）都失败时，若管理员本机转发助手在线则最后试一次；never=不使用转发助手。"""
    if source is None:
        return "auto"
    mode = str(_source_selector_config(source).get("relay_mode") or "auto").strip().lower()
    return mode if mode in ("auto", "never") else "auto"


def _looks_like_network_error(message: str) -> bool:
    low = (message or "").lower()
    return any(hint in low for hint in _NETWORK_ERROR_HINTS)


async def _fetch_html_with_fallback(
    url: str,
    *,
    headers: Optional[dict] = None,
    source=None,
    timeout: Optional[int] = None,
) -> dict:
    """GET 页面；若直连在 TCP 层就失败（ConnectError/ConnectTimeout，非 HTTP 层错误），
    且已配置代理、且该数据源允许（proxy_mode != never），自动改走代理重试一次。

    与「反爬/登录墙」（能连上、但页面/状态码不对）严格区分：TCP 层失败通常意味着
    目标站点按 IP 段屏蔽了本机所在网络（常见于云主机访问部分政府/门户站点），
    换出口 IP（代理）才可能解决；AI 生成反反爬脚本对此无效。
    """
    timeout = timeout or _effective_timeout()
    proxy_mode = _proxy_mode_for_source(source)
    configured_proxy = _configured_proxy_url() if proxy_mode != "never" else None

    attempts: list[Optional[str]] = []
    if proxy_mode == "always" and configured_proxy:
        attempts = [configured_proxy]
    else:
        attempts = [None]
        if proxy_mode == "auto" and configured_proxy:
            attempts.append(configured_proxy)

    request_headers = headers or {"User-Agent": settings.DEFAULT_USER_AGENT}
    tried_proxy = False
    for proxy in attempts:
        tried_proxy = tried_proxy or bool(proxy)
        try:
            async with httpx.AsyncClient(
                timeout=timeout,
                verify=settings.scraper_tls_verify,
                proxy=proxy,
                follow_redirects=True,
            ) as client:
                resp = await client.get(url, headers=request_headers)
                resp.encoding = resp.encoding or "utf-8"
                return {
                    "html": resp.text,
                    "status": resp.status_code,
                    "final_url": str(resp.url),
                    "error": None,
                    "network_profile": "proxy" if proxy else "direct",
                    "used_proxy": bool(proxy),
                }
        except (httpx.ConnectError, httpx.ConnectTimeout):
            continue
        except httpx.ReadTimeout:
            return {
                "html": "", "status": None, "final_url": url,
                "error": f"请求超时（TCP已连通但响应过慢）: {url}",
                "network_profile": "slow", "used_proxy": bool(proxy),
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "html": "", "status": None, "final_url": url,
                "error": f"请求失败：{type(exc).__name__}: {str(exc)[:160]}",
                "network_profile": "error", "used_proxy": bool(proxy),
            }

    relay_mode = _relay_mode_for_source(source)
    tried_relay = False
    if relay_mode != "never":
        from ..services import relay_service
        if relay_service.registry.is_available():
            tried_relay = True
            relay_result = await relay_service.registry.request_fetch(url, headers=request_headers, timeout=timeout)
            if relay_result.get("available") and not relay_result.get("error"):
                return {
                    "html": relay_result.get("text") or "",
                    "status": relay_result.get("status_code"),
                    "final_url": url,
                    "error": None,
                    "network_profile": "relay",
                    "used_proxy": False,
                    "via_relay": True,
                }

    hint = "已尝试代理仍无法连接" if tried_proxy else "未配置代理"
    if tried_relay:
        hint += "；转发助手在线但抓取失败或超时"
    elif relay_mode != "never":
        hint += "；转发助手当前离线"
    return {
        "html": "", "status": None, "final_url": url,
        "error": f"网络不可达: {url}（TCP连接超时/被拒绝，疑似目标站点按IP段屏蔽了云服务器出口，并非页面反爬；{hint}）",
        "network_profile": "unreachable", "used_proxy": False,
    }

# Province education bureau URLs
SCOPE_CONFIGS = {
    "sichuan_edu": {
        "base_url": "https://edu.sc.gov.cn/",
        "policy_url": "https://edu.sc.gov.cn/scedu/c100515/common_tt.shtml",
        "recruitment_url": "https://edu.sc.gov.cn/scedu/c100508/common_tt.shtml",
    },
    "mohrss": {
        "base_url": "https://www.mohrss.gov.cn/",
        "news_url": "https://www.mohrss.gov.cn/SYrlzyhshbzb/zwgk/gggs/",
    },
    "sichuan_hrss": {
        "base_url": "https://rst.sc.gov.cn/",
        "news_url": "https://rst.sc.gov.cn/",
    },
}


async def fetch_page(url: str, headers: Optional[dict] = None, *, proxy: Optional[str] = None) -> str:
    """抓取页面HTML（单次直连，不做代理回退；需要回退逻辑用 `_fetch_html_with_fallback`）"""
    async with httpx.AsyncClient(
        timeout=_effective_timeout(),
        verify=settings.scraper_tls_verify,
        proxy=proxy,
    ) as client:
        resp = await client.get(
            url,
            headers=headers or {"User-Agent": settings.DEFAULT_USER_AGENT},
            follow_redirects=True,
        )
        resp.encoding = resp.encoding or "utf-8"
        return resp.text


async def parse_policy_articles(html: str, source_name: str, base_url: str = "") -> list[dict]:
    """解析政策/资讯文章列表 - 通用适配器（按 base_url 正确解析相对链接）。"""
    soup = BeautifulSoup(html, "html.parser")
    articles = []
    seen = set()
    noise_words = (
        "ICP备", "公网安备", "登录", "注册", "首页", "网站地图", "联系我们", "版权",
        "手机版", "无障碍", "English", "RSS", "微博", "微信", "客户端", "返回顶部",
        "访问我的专属空间", "找回密码",
    )
    content_words = (
        "通知", "公告", "公示", "政策", "就业", "招聘", "招考", "考试", "报名",
        "毕业生", "高校", "人才", "社保", "补贴", "创业", "实习", "录用", "资格",
        "名单", "指南", "解读", "动态", "新闻", "发布", "工作", "项目", "研究生",
    )
    for link in soup.select("a[href]"):
        text = _compact_text(link.get_text(" ", strip=True), 160)
        href = (link.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:")):
            continue
        if any(ext in href.lower() for ext in (".jpg", ".png", ".gif", ".css", ".js", ".zip", ".rar")):
            continue
        # 标题：足够长且含中文，过滤导航/版权/登录类链接
        if len(text) < 8 or not any("一" <= c <= "鿿" for c in text):
            continue
        if any(w in text for w in noise_words):
            continue
        if len(text) < 14 and not any(w in text for w in content_words):
            continue
        if text in seen:
            continue
        seen.add(text)
        articles.append({
            "title": text,
            "url": urljoin(base_url, href) if base_url else href,
            "source": source_name,
            "publish_date": date.today(),
        })
    return articles[:30]


# ---- 岗位类 Mock 数据（带脏数据，用于演示清洗管道） ----
_MOCK_JOBS = [
    ("前端开发工程师", "字节跳动", "15K-25K", "成都市", "大学本科", "1-3年"),
    ("Java后端开发", "腾讯科技", "18000-30000元/月", "四川成都", "硕士研究生", "3-5年"),
    ("前端开发", "美团", "12k-20k", "成都市", "本科及以上", "1-3年"),
    ("产品经理", "蚂蚁集团", "20K-35K", "重庆", "本科", "3-5年"),
    ("数据分析师", "百度", "15000-25000元/月", "北京市", "硕士研究生", "1-3年"),
    ("Python后端开发", "小红书", "25K-40K", "上海市", "本科", "3-5年"),
    ("UI设计", "网易", "12K-18K", "广东广州", "大学本科", "1-3年"),
    ("嵌入式软件工程师", "中兴通讯", "10K-18K", "绵阳市", "本科", "不限"),
]


async def _mock_job_scrape(source: DataSource, db: AsyncSession) -> dict:
    """产生带脏数据的岗位 ODS 记录，用于演示清洗管道（明确标注 mock）。"""
    for title, company, salary, city, edu, exp in _MOCK_JOBS:
        raw_json = json.dumps({
            "title": title, "company": company, "salary_text": salary, "city": city,
            "education": edu, "experience": exp, "source": source.name,
            "source_url": f"https://mock.jobs.com/{title[:10]}",
        }, ensure_ascii=False)
        db.add(OddsCollectedRecord(source_id=source.id, raw_content=raw_json, url=f"https://mock.jobs.com/{title[:10]}", processed=False))
    await db.commit()
    return {"found": len(_MOCK_JOBS), "inserted": len(_MOCK_JOBS), "mock": True, "type": "job"}


# ---- 反爬识别 + LLM 智能抽取 ----
_ANTIBOT_MARKERS = (
    "请开启javascript", "enable javascript", "安全验证", "请完成验证", "验证码",
    "captcha", "geetest", "__zp_stoken", "security check", "robot check",
    "访问验证", "滑动验证", "verify to continue",
)


def _looks_blocked(html: str) -> bool:
    """判断抓到的是否是空壳/反爬页（Boss直聘/拉勾这类需登录+JS+风控的站点）。"""
    if not html:
        return True
    low = html.lower()
    if any(m in low for m in _ANTIBOT_MARKERS):
        return True
    visible = re.sub(r"<[^>]+>", "", html)
    return len(visible.strip()) < 200


def _regex_fallback_jobs(text: str, source_name: str, url: str) -> list[dict]:
    """无 LLM key 或抽取失败时的兜底：按含薪资的行粗提取。"""
    salary_re = re.compile(r"(\d+[Kk][-~到至]\d+[Kk])|(\d+[-~]\d+元/月)|(\d+[-~]\d+[Kk])")
    jobs = []
    for line in [l.strip() for l in text.split("\n") if len(l.strip()) >= 6][:120]:
        m = salary_re.search(line)
        if m:
            jobs.append({
                "title": line[:80], "company": source_name, "salary_text": m.group(0)[:50],
                "city": "未知", "education": "不限", "experience": "不限",
                "source": source_name, "source_url": url,
            })
    return jobs[:20]


async def _extract_jobs_via_llm(text: str, source_name: str, url: str) -> list[dict]:
    """用 LLM 从网页正文中智能抽取结构化岗位（适配任意静态招聘页，而非写死选择器）。"""
    from ..ai.llm_service import llm_service

    sys = (
        "你是招聘信息抽取器。从给定网页正文中抽取所有真实招聘岗位，"
        '只输出 JSON 数组，每项 {"title":"","company":"","city":"","salary_text":"","education":"","experience":""}；'
        "字段未知留空字符串；正文中没有招聘岗位则输出 []。不要任何解释。"
    )
    raw = await llm_service.chat(
        messages=[
            {"role": "system", "content": sys},
            {"role": "user", "content": f"来源：{source_name}\n网页正文：\n{text[:6000]}"},
        ],
        provider="deepseek",
        temperature=0,
        source="scraper",
    )
    try:
        m = re.search(r"\[.*\]", raw or "", re.S)
        arr = json.loads(m.group(0)) if m else []
    except Exception:
        arr = []
    jobs = []
    for it in arr if isinstance(arr, list) else []:
        if not isinstance(it, dict):
            continue
        title = (it.get("title") or "").strip()
        if not title:
            continue
        jobs.append({
            "title": title[:120], "company": (it.get("company") or source_name)[:120],
            "salary_text": (it.get("salary_text") or "面议")[:50],
            "city": (it.get("city") or "未知")[:40],
            "education": (it.get("education") or "不限")[:30],
            "experience": (it.get("experience") or "不限")[:30],
            "source": source_name, "source_url": url,
        })
    return jobs[:30]


def _compact_text(text: str, limit: int = 500) -> str:
    return re.sub(r"\s+", " ", text or "").strip()[:limit]


def _split_company_title(title: str, default_company: str) -> tuple[str, str]:
    clean = _compact_text(title, 160)
    if ":" in clean:
        company, job_title = clean.split(":", 1)
        return _compact_text(company, 120) or default_company, _compact_text(job_title, 120) or clean
    if " - " in clean:
        job_title, company = clean.rsplit(" - ", 1)
        return _compact_text(company, 120) or default_company, _compact_text(job_title, 120) or clean
    return default_company, clean


async def _add_job_records(source: DataSource, db: AsyncSession, jobs: list[dict], default_url: str) -> dict:
    inserted = 0
    seen = set()
    for item in jobs:
        title = _compact_text(item.get("title", ""), 120)
        if not title:
            continue
        source_url = item.get("source_url") or default_url
        key = (title.lower(), _compact_text(item.get("company", ""), 120).lower(), source_url)
        if key in seen:
            continue
        seen.add(key)
        payload = {
            "title": title,
            "company": _compact_text(item.get("company") or source.name, 120),
            "salary_text": _compact_text(item.get("salary_text") or "面议", 50),
            "city": _compact_text(item.get("city") or "远程/未知", 40),
            "education": _compact_text(item.get("education") or "不限", 30),
            "experience": _compact_text(item.get("experience") or "不限", 30),
            "category": _compact_text(item.get("category") or "", 50),
            "description": _compact_text(item.get("description") or "", 500),
            "source": _compact_text(item.get("source") or source.name, 80),
            "source_url": source_url,
        }
        db.add(OddsCollectedRecord(
            source_id=source.id,
            raw_content=json.dumps(payload, ensure_ascii=False),
            url=source_url,
            processed=False,
        ))
        inserted += 1
    await db.commit()
    return {"found": len(jobs), "inserted": inserted, "type": "job"}


async def _add_article_records(source: DataSource, db: AsyncSession, articles: list[dict]) -> dict:
    inserted = 0
    seen = set()
    urls = [
        article.get("url") or article.get("source_url") or source.url
        for article in articles
        if article.get("url") or article.get("source_url") or source.url
    ]
    existing_urls = set()
    if urls:
        existing_rows = await db.execute(
            select(DwdCareerArticles.source_url).where(DwdCareerArticles.source_url.in_(urls))
        )
        existing_urls = {row[0] for row in existing_rows.all() if row[0]}
    for article in articles:
        title = _compact_text(article.get("title", ""), 180)
        url = article.get("url") or article.get("source_url") or source.url
        if not title or url in existing_urls or (url, title) in seen:
            continue
        seen.add((url, title))
        summary = _compact_text(article.get("summary") or title, 500)
        db.add(OddsCollectedRecord(
            source_id=source.id,
            raw_content=f"Title: {title}\nURL: {url}\nSummary: {summary}",
            url=url,
            processed=True,
        ))
        db.add(DwdCareerArticles(
            title=title,
            summary=summary,
            source=article.get("source") or source.name,
            source_url=url,
            publish_date=article.get("publish_date") or date.today(),
            tags=article.get("tags") or ["article", source.name],
        ))
        inserted += 1
    await db.commit()
    return {"found": len(articles), "inserted": inserted, "duplicates_skipped": len(articles) - inserted, "type": "article"}


async def _scrape_rss_articles(source: DataSource, db: AsyncSession) -> dict:
    """Generic RSS/Atom feed adapter for domestic official sites."""
    try:
        async with httpx.AsyncClient(
            timeout=20,
            follow_redirects=True,
            verify=settings.scraper_tls_verify,
        ) as client:
            r = await client.get(source.url, headers={"User-Agent": settings.DEFAULT_USER_AGENT, "Accept": "application/rss+xml,application/atom+xml,application/xml,text/xml"})
        r.encoding = r.encoding or "utf-8"
        soup = BeautifulSoup(r.text, "xml")
        articles = []
        nodes = soup.find_all("item") or soup.find_all("entry")
        for item in nodes[:40]:
            title_el = item.find("title")
            if not title_el:
                continue
            link_el = item.find("link")
            raw_link = ""
            if link_el:
                raw_link = link_el.get("href") or link_el.get_text(strip=True)
            desc_el = item.find("description") or item.find("summary")
            articles.append({
                "title": title_el.get_text(" ", strip=True),
                "url": urljoin(source.url, raw_link) if raw_link else source.url,
                "summary": BeautifulSoup(desc_el.get_text(" ", strip=True), "html.parser").get_text(" ", strip=True) if desc_el else "",
                "source": source.name,
                "publish_date": date.today(),
                "tags": ["rss", source.name],
            })
        result = await _add_article_records(source, db, articles)
        result["source"] = source.name
        return result
    except Exception as e:
        await db.rollback()
        return {"found": 0, "inserted": 0, "error": str(e)[:200], "source": source.name, "type": "article"}


async def _scrape_weworkremotely(source: DataSource, db: AsyncSession) -> dict:
    """We Work Remotely public RSS feed."""
    feed_url = "https://weworkremotely.com/remote-jobs.rss"
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
            r = await client.get(feed_url, headers={"User-Agent": settings.DEFAULT_USER_AGENT, "Accept": "application/rss+xml,application/xml,text/xml"})
        soup = BeautifulSoup(r.text, "xml")
        jobs = []
        for item in soup.find_all("item")[:40]:
            title_text = item.title.get_text(strip=True) if item.title else ""
            link = item.link.get_text(strip=True) if item.link else feed_url
            company, title = _split_company_title(title_text, "We Work Remotely")
            desc = BeautifulSoup(item.description.get_text(" ", strip=True), "html.parser").get_text(" ", strip=True) if item.description else ""
            jobs.append({
                "title": title,
                "company": company,
                "salary_text": "面议",
                "city": "远程",
                "education": "不限",
                "experience": "不限",
                "category": "远程岗位",
                "description": desc,
                "source": "We Work Remotely",
                "source_url": link,
            })
        result = await _add_job_records(source, db, jobs, feed_url)
        result["source"] = "We Work Remotely"
        return result
    except Exception as e:
        await db.rollback()
        return {"found": 0, "inserted": 0, "error": str(e)[:200], "source": "We Work Remotely", "type": "job"}


async def _scrape_python_org_jobs(source: DataSource, db: AsyncSession) -> dict:
    """Python.org official jobs board, static HTML."""
    url = "https://www.python.org/jobs/"
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
            r = await client.get(url, headers={"User-Agent": settings.DEFAULT_USER_AGENT, "Accept": "text/html"})
        soup = BeautifulSoup(r.text, "html.parser")
        jobs = []
        for li in soup.select(".list-recent-jobs li")[:40]:
            title_el = li.select_one("h2 a")
            if not title_el:
                continue
            title = title_el.get_text(strip=True)
            link = urljoin(url, title_el.get("href") or "")
            parts = [p for p in (_compact_text(x, 120) for x in li.get_text("|", strip=True).split("|")) if p and p not in {"New", "Posted:"}]
            company = parts[1] if len(parts) > 1 else "Python.org Jobs"
            city = parts[2] if len(parts) > 2 else "远程/海外"
            category = parts[3] if len(parts) > 3 else "Python"
            jobs.append({
                "title": title,
                "company": company,
                "salary_text": "面议",
                "city": city,
                "education": "不限",
                "experience": "不限",
                "category": category,
                "source": "Python.org Jobs",
                "source_url": link,
            })
        result = await _add_job_records(source, db, jobs, url)
        result["source"] = "Python.org Jobs"
        return result
    except Exception as e:
        await db.rollback()
        return {"found": 0, "inserted": 0, "error": str(e)[:200], "source": "Python.org Jobs", "type": "job"}


async def _scrape_hn_hiring(source: DataSource, db: AsyncSession) -> dict:
    """HN Algolia API: collect hiring/job lead posts from a public API."""
    parsed = urlparse(source.url or "")
    qs = parse_qs(parsed.query)
    query = (qs.get("query") or ["Who is hiring?"])[0]
    api_url = (
        "https://hn.algolia.com/api/v1/search_by_date?"
        f"tags=story&query={quote_plus(query)}&hitsPerPage=30"
    )
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
            r = await client.get(api_url, headers={"User-Agent": settings.DEFAULT_USER_AGENT, "Accept": "application/json"})
        hits = r.json().get("hits", [])
        jobs = []
        for h in hits[:30]:
            title = _compact_text(h.get("title") or h.get("story_title") or "", 140)
            if not title:
                continue
            object_id = h.get("objectID") or h.get("story_id") or ""
            link = h.get("url") or (f"https://news.ycombinator.com/item?id={object_id}" if object_id else "https://news.ycombinator.com/jobs")
            jobs.append({
                "title": title,
                "company": h.get("author") or "Hacker News",
                "salary_text": "面议",
                "city": "远程/海外",
                "education": "不限",
                "experience": "不限",
                "category": "技术招聘线索",
                "description": _compact_text(h.get("story_text") or "", 500),
                "source": "Hacker News",
                "source_url": link,
            })
        result = await _add_job_records(source, db, jobs, api_url)
        result["source"] = "Hacker News"
        return result
    except Exception as e:
        await db.rollback()
        return {"found": 0, "inserted": 0, "error": str(e)[:200], "source": "Hacker News", "type": "job"}


async def _scrape_arxiv_articles(source: DataSource, db: AsyncSession) -> dict:
    """arXiv Atom API for AI/CS trend articles."""
    url = source.url or "https://export.arxiv.org/api/query?search_query=cat:cs.AI&start=0&max_results=20&sortBy=submittedDate&sortOrder=descending"
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
            r = await client.get(url, headers={"User-Agent": settings.DEFAULT_USER_AGENT, "Accept": "application/atom+xml,application/xml"})
        soup = BeautifulSoup(r.text, "xml")
        inserted = 0
        for entry in soup.find_all("entry")[:30]:
            title = _compact_text(entry.title.get_text(" ", strip=True) if entry.title else "", 180)
            if not title:
                continue
            link_el = entry.find("link", attrs={"rel": "alternate"}) or entry.find("link")
            link = link_el.get("href") if link_el else (entry.id.get_text(strip=True) if entry.id else url)
            summary = _compact_text(entry.summary.get_text(" ", strip=True) if entry.summary else title, 500)
            tags = ["arxiv", "AI趋势"] + [t.get("term") for t in entry.find_all("category")[:3] if t.get("term")]
            raw = f"Title: {title}\nURL: {link}\nSummary: {summary}"
            db.add(OddsCollectedRecord(source_id=source.id, raw_content=raw, url=link, processed=False))
            db.add(DwdCareerArticles(
                title=title,
                summary=summary,
                source="arXiv",
                source_url=link,
                publish_date=date.today(),
                tags=tags,
            ))
            inserted += 1
        await db.commit()
        return {"found": inserted, "inserted": inserted, "source": "arXiv", "type": "article"}
    except Exception as e:
        await db.rollback()
        return {"found": 0, "inserted": 0, "error": str(e)[:200], "source": "arXiv", "type": "article"}


async def _scrape_remoteok(source: DataSource, db: AsyncSession) -> dict:
    """RemoteOK 公共 JSON API —— 真实、实时、允许抓取的远程岗位来源。"""
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
            r = await client.get("https://remoteok.com/api", headers=headers)
        data = r.json()
        items = [x for x in data if isinstance(x, dict) and x.get("position")]
        inserted = 0
        for j in items[:30]:
            smin, smax = j.get("salary_min"), j.get("salary_max")
            try:
                salary = f"${int(smin)//1000}K-${int(smax)//1000}K" if smin and smax else "面议"
            except Exception:
                salary = "面议"
            raw = json.dumps({
                "title": (j.get("position") or "")[:120],
                "company": (j.get("company") or "")[:120],
                "salary_text": salary,
                "city": (j.get("location") or "Remote")[:40] or "Remote",
                "education": "不限", "experience": "不限",
                "category": ((j.get("tags") or ["远程"])[0] or "远程")[:50],
                "source": "RemoteOK", "source_url": j.get("url") or "https://remoteok.com",
            }, ensure_ascii=False)
            db.add(OddsCollectedRecord(source_id=source.id, raw_content=raw, url=j.get("url") or "https://remoteok.com", processed=False))
            inserted += 1
        await db.commit()
        return {"found": inserted, "inserted": inserted, "source": "RemoteOK", "type": "job"}
    except Exception as e:
        await db.rollback()
        return {"found": 0, "inserted": 0, "error": str(e)[:200], "source": "RemoteOK", "type": "job"}


async def _real_scrape_jobs(source: DataSource, db: AsyncSession) -> dict:
    """通用真实抓取：取页面 → 识别反爬空壳 → LLM 智能抽取（兜底正则）→ 落 ODS。"""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    fetched = await _fetch_html_with_fallback(source.url, headers=headers, source=source)
    if fetched.get("error"):
        blocked = fetched.get("network_profile") not in ("unreachable", "slow")
        return {
            "found": 0, "inserted": 0,
            "error": fetched["error"],
            "blocked": blocked,
            "network_profile": fetched.get("network_profile"),
            "type": "job",
        }
    status = fetched.get("status")
    html = fetched.get("html") or ""

    if status != 200:
        return {"found": 0, "inserted": 0, "blocked": True,
                "error": f"HTTP {status}，目标站点可能需要登录或已反爬", "type": "job"}
    if _looks_blocked(html):
        return {"found": 0, "inserted": 0, "blocked": True,
                "error": "目标站点疑似需要登录 / JS 渲染 / 风控反爬（如 Boss直聘、拉勾），服务器端无法直接采集",
                "type": "job"}

    text = BeautifulSoup(html, "html.parser").get_text(separator="\n", strip=True)
    jobs = await _extract_jobs_via_llm(text, source.name, source.url)
    via = "llm"
    if not jobs:
        jobs = _regex_fallback_jobs(text, source.name, source.url)
        via = "regex"
    if not jobs:
        articles = await parse_policy_articles(html, source.name, source.url)
        if articles:
            result = await _add_article_records(source, db, articles)
            result["fallback_from"] = "job"
            return result
        return {
            "found": 0,
            "inserted": 0,
            "error": "页面已抓取，但未识别出岗位或资讯正文，需要制定新的采集/清洗策略",
            "type": "unknown",
        }

    try:
        for j in jobs:
            db.add(OddsCollectedRecord(source_id=source.id, raw_content=json.dumps(j, ensure_ascii=False), url=source.url, processed=False))
        await db.commit()
    except Exception as e:
        await db.rollback()
        return {"found": 0, "inserted": 0, "error": str(e)[:200], "type": "job"}
    return {"found": len(jobs), "inserted": len(jobs), "via": via, "via_relay": fetched.get("via_relay", False), "type": "job"}


async def _fetch_page_with_browser(url: str, wait_ms: int = 1200, *, proxy: Optional[str] = None) -> dict:
    """Render a public page with a normal headless browser.

    This is intentionally not a stealth/anti-captcha bypass. It is for public
    government/news pages where content is loaded by JavaScript but remains open.
    """
    try:
        from playwright.async_api import TimeoutError as PlaywrightTimeoutError
        from playwright.async_api import async_playwright
    except Exception:
        return {
            "html": "",
            "status": None,
            "error": "Browser Harness 未安装：请执行 pip install -r requirements.txt && playwright install chromium",
            "missing_runtime": True,
        }

    timeout_ms = max(_effective_timeout() * 1000, 15000)
    browser = None
    try:
        async with async_playwright() as p:
            launch_kwargs = {"headless": True, "args": ["--disable-dev-shm-usage", "--no-sandbox"]}
            if proxy:
                launch_kwargs["proxy"] = {"server": proxy}
            browser = await p.chromium.launch(**launch_kwargs)
            context = await browser.new_context(
                user_agent=settings.DEFAULT_USER_AGENT,
                locale="zh-CN",
                viewport={"width": 1366, "height": 900},
            )
            page = await context.new_page()
            response = None
            try:
                response = await page.goto(url, wait_until="networkidle", timeout=timeout_ms)
            except PlaywrightTimeoutError:
                response = await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            await page.wait_for_timeout(wait_ms)
            html = await page.content()
            title = await page.title()
            await context.close()
            await browser.close()
            return {
                "html": html,
                "title": title,
                "status": response.status if response else None,
                "error": None,
                "used_proxy": bool(proxy),
            }
    except Exception as e:
        if browser:
            try:
                await browser.close()
            except Exception:
                pass
        message = str(e) or repr(e)
        return {
            "html": "", "status": None,
            "error": f"浏览器渲染失败：{type(e).__name__}: {message[:180]}",
            "network_error": _looks_like_network_error(message),
            "used_proxy": bool(proxy),
        }


async def _fetch_page_with_browser_fallback(url: str, wait_ms: int = 1200, *, source=None) -> dict:
    """浏览器渲染版的代理回退：直连遇到网络层错误时，若配置了代理则自动重试一次；
    仍失败则在转发助手在线时，最后尝试让助手做一次纯 HTTP 抓取（不在助手本机跑无头浏览器）。
    这种情况下返回的 html 未经 JS 渲染，通过 via_relay/rendered=False 如实标记，
    避免让上层误以为这是一次完整的浏览器渲染结果。"""
    proxy_mode = _proxy_mode_for_source(source)
    configured_proxy = _configured_proxy_url() if proxy_mode != "never" else None

    if proxy_mode == "always" and configured_proxy:
        return await _fetch_page_with_browser(url, wait_ms, proxy=configured_proxy)

    first = await _fetch_page_with_browser(url, wait_ms)
    if not first.get("error") or not first.get("network_error"):
        return first

    retried = first
    if proxy_mode == "auto" and configured_proxy:
        retried = await _fetch_page_with_browser(url, wait_ms, proxy=configured_proxy)
        if retried.get("error"):
            retried["error"] = f"直连与代理均无法渲染该页面：{retried['error']}"
        if not retried.get("error") or not retried.get("network_error"):
            return retried

    relay_mode = _relay_mode_for_source(source)
    if relay_mode != "never":
        from ..services import relay_service
        if relay_service.registry.is_available():
            relay_result = await relay_service.registry.request_fetch(
                url, headers={"User-Agent": settings.DEFAULT_USER_AGENT}, timeout=_effective_timeout(),
            )
            if relay_result.get("available") and not relay_result.get("error"):
                return {
                    "html": relay_result.get("text") or "",
                    "status": relay_result.get("status_code"),
                    "error": None,
                    "used_proxy": False,
                    "via_relay": True,
                    "rendered": False,
                }
            retried["error"] = f"{retried.get('error')}；转发助手在线但抓取失败或超时"
        else:
            retried["error"] = f"{retried.get('error')}；转发助手当前离线"
    return retried


def _safe_int(value, default: int, minimum: int = 1, maximum: int = 20) -> int:
    try:
        number = int(value)
    except Exception:
        return default
    return max(minimum, min(number, maximum))


def _discover_pagination_urls(html: str, base_url: str, max_pages: int) -> list[str]:
    """Discover likely list pagination URLs from the rendered page."""
    soup = BeautifulSoup(html, "html.parser")
    candidates: list[str] = [base_url]
    seen = {base_url}
    page_words = ("下一页", "下页", "尾页", "末页", "上一页", "首页")
    for link in soup.select("a[href]"):
        href = (link.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:")):
            continue
        text = _compact_text(link.get_text(" ", strip=True), 30)
        low = href.lower()
        is_page_link = (
            "pagenum=" in low
            or re.search(r"(index|list|common)[_-]\d+\.(s?html|htm)$", low)
            or text.isdigit()
            or any(word in text for word in page_words)
        )
        if not is_page_link:
            continue
        full_url = urljoin(base_url, href)
        if full_url not in seen:
            seen.add(full_url)
            candidates.append(full_url)
        if len(candidates) >= max_pages:
            return candidates
    return candidates[:max_pages]


def _sort_articles_for_stable_history(articles: list[dict]) -> list[dict]:
    seen = set()
    result = []
    for article in articles:
        key = (article.get("url") or "", article.get("title") or "")
        if key in seen:
            continue
        seen.add(key)
        result.append(article)
    return result


async def _scrape_browser_public(source: DataSource, db: AsyncSession) -> dict:
    """Browser-rendered crawler for public policy/news pages."""
    rendered = await _fetch_page_with_browser_fallback(source.url, source=source)
    was_rendered = rendered.get("rendered", True)
    if rendered.get("error"):
        return {
            "found": 0,
            "inserted": 0,
            "error": rendered["error"],
            "rendered": was_rendered,
            "type": "article",
            "source": source.name,
        }
    first_html = rendered.get("html") or ""
    if _looks_blocked(first_html):
        return {
            "found": 0,
            "inserted": 0,
            "blocked": True,
            "error": "页面渲染后仍疑似为空壳、登录页或验证码页，已停止入库",
            "rendered": was_rendered,
            "type": "article",
            "source": source.name,
        }
    cfg = source.selector_config or {}
    max_pages = _safe_int(cfg.get("max_pages"), default=5, minimum=1, maximum=20)
    page_urls = _discover_pagination_urls(first_html, source.url, max_pages)
    articles = await parse_policy_articles(first_html, source.name, source.url)
    page_count = 1
    for page_url in page_urls[1:]:
        page = await _fetch_page_with_browser(page_url, wait_ms=500)
        page_html = page.get("html") or ""
        if page.get("error") or _looks_blocked(page_html):
            continue
        page_count += 1
        articles.extend(await parse_policy_articles(page_html, source.name, page_url))
    articles = _sort_articles_for_stable_history(articles)
    result = await _add_article_records(source, db, articles)
    result.update({
        "rendered": was_rendered,
        "via_relay": rendered.get("via_relay", False),
        "source": source.name,
        "status": rendered.get("status"),
        "pages": page_count,
        "max_pages": max_pages,
    })
    return result


async def _scrape_browser_jobs(source: DataSource, db: AsyncSession) -> dict:
    """Browser-rendered crawler for public job pages that need JS rendering."""
    rendered = await _fetch_page_with_browser_fallback(source.url, source=source)
    was_rendered = rendered.get("rendered", True)
    if rendered.get("error"):
        return {
            "found": 0,
            "inserted": 0,
            "error": rendered["error"],
            "rendered": was_rendered,
            "type": "job",
            "source": source.name,
        }
    html = rendered.get("html") or ""
    if _looks_blocked(html):
        return {
            "found": 0,
            "inserted": 0,
            "blocked": True,
            "error": "页面渲染后仍疑似为空壳、登录页或验证码页，已停止入库",
            "rendered": was_rendered,
            "type": "job",
            "source": source.name,
        }
    text = BeautifulSoup(html, "html.parser").get_text(separator="\n", strip=True)
    jobs = await _extract_jobs_via_llm(text, source.name, source.url)
    via = "llm"
    if not jobs:
        jobs = _regex_fallback_jobs(text, source.name, source.url)
        via = "regex"
    result = await _add_job_records(source, db, jobs, source.url)
    result.update({
        "rendered": was_rendered,
        "via_relay": rendered.get("via_relay", False),
        "via": via,
        "source": source.name,
        "status": rendered.get("status"),
    })
    return result


async def _scrape_v2ex_jobs(source: DataSource, db: AsyncSession) -> dict:
    """从 V2EX 酷工作频道爬取真实招聘帖子（静态 HTML，可抓）。"""
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"}
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            r = await client.get("https://www.v2ex.com/go/jobs", headers=headers)
        soup = BeautifulSoup(r.text, "html.parser")
        topics = [a.get_text(strip=True) for a in soup.select("a.topic-link") if len(a.get_text(strip=True)) > 8]
        seen = set()
        unique = [t for t in topics if not (t in seen or seen.add(t))]
        inserted = 0
        for title in unique[:30]:
            sm = re.search(r"(\d+[Kk]\s*[-~到至]\s*\d+[Kk])|(\d+W[-~]\d+W)|(\d+-\d+[Kk]?[Ww]?)", title)
            salary = sm.group(0) if sm else "面议"
            cm = re.search(r"[成都北京上海广州深圳杭州南京西安武汉]", title)
            city = cm.group(0) if cm else "未知"
            raw = json.dumps({
                "title": title[:100], "company": source.name, "salary_text": salary, "city": city,
                "education": "不限", "experience": "不限", "source": "V2EX", "source_url": "https://www.v2ex.com/go/jobs",
            }, ensure_ascii=False)
            db.add(OddsCollectedRecord(source_id=source.id, raw_content=raw, url="https://www.v2ex.com/go/jobs", processed=False))
            inserted += 1
        await db.commit()
        return {"found": inserted, "inserted": inserted, "source": "V2EX", "type": "job"}
    except Exception as e:
        await db.rollback()
        return {"found": 0, "inserted": 0, "error": str(e)[:200], "source": "V2EX", "type": "job"}


async def _scrape_github_trending(source: DataSource, db: AsyncSession) -> dict:
    """从 GitHub Trending 获取热门开源项目，作为「技术趋势」资讯入库（非招聘岗位）。

    GitHub 趋势是开源项目/工具/教程，不是招聘岗位，因此归入资讯（DwdCareerArticles），
    避免被当成岗位污染岗位库。
    """
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Accept": "text/html"}
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            r = await client.get("https://github.com/trending?since=weekly&spoken_language_code=zh", headers=headers)
        soup = BeautifulSoup(r.text, "html.parser")
        articles = []
        for art in soup.select("article.Box-row")[:20]:
            h2 = art.select_one("h2")
            if not h2:
                continue
            repo = h2.get_text(strip=True).replace(" ", "")
            if not repo:
                continue
            desc_el = art.select_one("p")
            desc = desc_el.get_text(strip=True)[:200] if desc_el else ""
            articles.append({
                "title": repo[:180],
                "url": f"https://github.com/{repo}",
                "summary": desc or repo,
                "source": "GitHub 趋势",
                "publish_date": date.today(),
                "tags": ["技术趋势", "开源项目", "GitHub"],
            })
        result = await _add_article_records(source, db, articles)
        result["source"] = "GitHub 趋势"
        return result
    except Exception as e:
        await db.rollback()
        return {"found": 0, "inserted": 0, "error": str(e)[:200], "source": "GitHub 趋势", "type": "article"}


async def run_scraper(source: DataSource, db: AsyncSession) -> dict:
    """按数据源类型/URL 选择抓取策略。"""
    url = (source.url or "").lower()

    if source.scraper_type == "mock_job":
        if not settings.ALLOW_MOCK_SOURCES:
            return {
                "found": 0, "inserted": 0, "skipped": True, "mock": True,
                "reason": "mock 演示数据源已禁用（默认）。如需演示清洗管道，请在 .env 设置 ALLOW_MOCK_SOURCES=true",
            }
        return await _mock_job_scrape(source, db)
    if "remoteok.com" in url:
        return await _scrape_remoteok(source, db)
    if "weworkremotely.com" in url:
        return await _scrape_weworkremotely(source, db)
    if source.scraper_type == "rss":
        return await _scrape_rss_articles(source, db)
    if "python.org/jobs" in url:
        return await _scrape_python_org_jobs(source, db)
    if "hn.algolia.com" in url or "news.ycombinator.com" in url:
        return await _scrape_hn_hiring(source, db)
    if "export.arxiv.org/api/query" in url:
        return await _scrape_arxiv_articles(source, db)
    if "v2ex.com" in url:
        return await _scrape_v2ex_jobs(source, db)
    if "github.com/trending" in url:
        return await _scrape_github_trending(source, db)
    if source.scraper_type in ("browser", "browser_public", "browser_harness"):
        return await _scrape_browser_public(source, db)
    if source.scraper_type == "browser_job":
        return await _scrape_browser_jobs(source, db)
    if source.scraper_type in ("job", "real_job"):
        return await _real_scrape_jobs(source, db)

    # 默认：政府/资讯类静态站点的文章抓取
    try:
        fetched = await _fetch_html_with_fallback(source.url, headers=source.headers or None, source=source)
        if fetched.get("error"):
            return {
                "error": fetched["error"],
                "found": 0, "inserted": 0,
                "network_profile": fetched.get("network_profile"),
                "blocked": fetched.get("network_profile") not in ("unreachable", "slow"),
            }
        html = fetched.get("html") or ""
        if _looks_blocked(html):
            return {
                "found": 0, "inserted": 0, "blocked": True,
                "error": "目标站点疑似需要登录 / JS 渲染 / 风控反爬，服务器端无法直接采集",
                "network_profile": fetched.get("network_profile"),
            }
        articles = await parse_policy_articles(html, source.name, source.url)
        result = await _add_article_records(source, db, articles)
        result["network_profile"] = fetched.get("network_profile")
        return result
    except httpx.HTTPStatusError as e:
        await db.rollback()
        return {"error": f"HTTP错误 {e.response.status_code}: {source.url}", "found": 0, "inserted": 0}
    except httpx.RequestError as e:
        await db.rollback()
        return {"error": f"网络请求失败: {str(e)}", "found": 0, "inserted": 0}
    except Exception:
        await db.rollback()
        raise
