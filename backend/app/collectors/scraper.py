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
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from typing import Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..core.config import settings
from ..models.models import DataSource, OddsCollectedRecord, DwdJobPost, DwdCareerArticles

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


async def fetch_page(url: str, headers: Optional[dict] = None) -> str:
    """抓取页面HTML"""
    async with httpx.AsyncClient(timeout=settings.SCRAPER_TIMEOUT, verify=False) as client:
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
    for link in soup.select("a[href]"):
        text = link.get_text(strip=True)
        href = (link.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:")):
            continue
        # 标题：足够长且含中文，过滤导航/版权类短链
        if len(text) < 8 or not any("一" <= c <= "鿿" for c in text):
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
        provider=None,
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
    try:
        async with httpx.AsyncClient(timeout=settings.SCRAPER_TIMEOUT, follow_redirects=True, verify=False) as client:
            resp = await client.get(source.url, headers=headers)
            status = resp.status_code
            resp.encoding = resp.encoding or "utf-8"
            html = resp.text
    except Exception as e:
        return {"found": 0, "inserted": 0, "error": f"请求失败：{str(e)[:160]}", "type": "job"}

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
        return {"found": 0, "inserted": 0, "error": "页面已抓取，但未识别出招聘岗位（可能不是招聘页）", "type": "job"}

    try:
        for j in jobs:
            db.add(OddsCollectedRecord(source_id=source.id, raw_content=json.dumps(j, ensure_ascii=False), url=source.url, processed=False))
        await db.commit()
    except Exception as e:
        await db.rollback()
        return {"found": 0, "inserted": 0, "error": str(e)[:200], "type": "job"}
    return {"found": len(jobs), "inserted": len(jobs), "via": via, "type": "job"}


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
    """从 GitHub Trending 获取热门技术话题（静态 HTML，可抓）。"""
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Accept": "text/html"}
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            r = await client.get("https://github.com/trending?since=weekly&spoken_language_code=zh", headers=headers)
        soup = BeautifulSoup(r.text, "html.parser")
        inserted = 0
        for article in soup.select("article.Box-row")[:15]:
            h2 = article.select_one("h2")
            if not h2:
                continue
            repo = h2.get_text(strip=True).replace(" ", "")
            desc_el = article.select_one("p")
            desc = desc_el.get_text(strip=True)[:100] if desc_el else ""
            raw = json.dumps({
                "title": f"{repo}: {desc}" if desc else repo, "company": source.name, "salary_text": "面议",
                "city": "远程", "education": "不限", "experience": "不限", "source": "GitHub", "source_url": f"https://github.com/{repo}",
            }, ensure_ascii=False)
            db.add(OddsCollectedRecord(source_id=source.id, raw_content=raw, url=f"https://github.com/{repo}", processed=False))
            inserted += 1
        await db.commit()
        return {"found": inserted, "inserted": inserted, "source": "GitHub", "type": "job"}
    except Exception as e:
        await db.rollback()
        return {"found": 0, "inserted": 0, "error": str(e)[:200], "source": "GitHub", "type": "job"}


async def run_scraper(source: DataSource, db: AsyncSession) -> dict:
    """按数据源类型/URL 选择抓取策略。"""
    url = (source.url or "").lower()

    if source.scraper_type == "mock_job":
        return await _mock_job_scrape(source, db)
    if "remoteok.com" in url:
        return await _scrape_remoteok(source, db)
    if "v2ex.com" in url:
        return await _scrape_v2ex_jobs(source, db)
    if "github.com/trending" in url:
        return await _scrape_github_trending(source, db)
    if source.scraper_type in ("job", "real_job"):
        return await _real_scrape_jobs(source, db)

    # 默认：政府/资讯类静态站点的文章抓取
    try:
        html = await fetch_page(source.url, source.headers or None)
        articles = await parse_policy_articles(html, source.name, source.url)
        inserted = 0
        for article in articles:
            db.add(OddsCollectedRecord(
                source_id=source.id,
                raw_content=f"Title: {article['title']}\nURL: {article['url']}",
                url=article["url"],
            ))
            await db.flush()
            db.add(DwdCareerArticles(
                title=article["title"], summary=article["title"][:200],
                source=article["source"], source_url=article["url"],
                publish_date=article["publish_date"], tags=["policy", source.name],
            ))
            inserted += 1
        await db.commit()
        return {"found": len(articles), "inserted": inserted, "type": "article"}
    except httpx.TimeoutException:
        await db.rollback()
        return {"error": f"请求超时: {source.url}", "found": 0, "inserted": 0}
    except httpx.HTTPStatusError as e:
        await db.rollback()
        return {"error": f"HTTP错误 {e.response.status_code}: {source.url}", "found": 0, "inserted": 0}
    except httpx.RequestError as e:
        await db.rollback()
        return {"error": f"网络请求失败: {str(e)}", "found": 0, "inserted": 0}
    except Exception:
        await db.rollback()
        raise
