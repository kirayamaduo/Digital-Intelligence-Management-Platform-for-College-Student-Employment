"""爬虫引擎 - 数据采集核心模块"""
import json
import httpx
import re
from datetime import datetime, date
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
    "mohrss": {  # 人社部
        "base_url": "https://www.mohrss.gov.cn/",
        "news_url": "https://www.mohrss.gov.cn/SYrlzyhshbzb/zwgk/gggs/",
    },
    "sichuan_hrss": {  # 四川省人社厅
        "base_url": "https://rst.sc.gov.cn/",
        "news_url": "https://rst.sc.gov.cn/",
    }
}


async def fetch_page(url: str, headers: Optional[dict] = None) -> str:
    """抓取页面HTML"""
    async with httpx.AsyncClient(
        timeout=settings.SCRAPER_TIMEOUT,
        verify=False,
    ) as client:
        resp = await client.get(
            url,
            headers=headers or {"User-Agent": settings.DEFAULT_USER_AGENT},
            follow_redirects=True,
        )
        resp.encoding = "utf-8"
        return resp.text


async def parse_policy_articles(html: str, source_name: str) -> list[dict]:
    """解析政策文章列表 - 通用适配器"""
    soup = BeautifulSoup(html, "html.parser")
    articles = []

    # Try common list patterns
    for link in soup.select("a[href]"):
        text = link.get_text(strip=True)
        href = link.get("href", "")
        # Filter: must have Chinese text, reasonable title length
        if len(text) >= 8 and any("\u4e00" <= c <= "\u9fff" for c in text):
            articles.append({
                "title": text,
                "url": (
                    href
                    if href.startswith("http")
                    else f"https://edu.sc.gov.cn{href}"
                    if href.startswith("/")
                    else href
                ),
                "source": source_name,
                "publish_date": date.today(),
            })

    return articles[:30]  # Limit to first 30


# ---- 岗位类 Mock 数据（带脏数据，用于测试清洗管道） ----
_MOCK_JOBS = [
    # (title, company, salary_text, city, education, experience)
    ("前端开发工程师", "字节跳动", "15K-25K", "成都市", "大学本科", "1-3年"),
    ("Java后端开发", "腾讯科技", "18000-30000元/月", "四川成都", "硕士研究生", "3-5年"),
    ("前端开发", "美团", "12k-20k", "成都市", "本科及以上", "1-3年"),
    ("产品经理", "蚂蚁集团", "20K-35K", "重庆", "本科", "3-5年"),
    ("数据分析师", "百度", "15000-25000元/月", "北京市", "硕士研究生", "1-3年"),
    ("Python后端开发", "小红书", "25K-40K", "上海市", "本科", "3-5年"),
    ("UI设计", "网易", "12K-18K", "广东广州", "大学本科", "1-3年"),
    ("嵌入式软件工程师", "中兴通讯", "10K-18K", "绵阳市", "本科", "不限"),
    ("数据开发工程师", "京东", "18000-35000元/月", "四川成都", "硕士研究生", "应届"),
    ("AI算法工程师", "字节跳动", "30K-50K", "北京", "博士研究生", "不限"),
    ("前端开发实习", "小红书", "200-300/天", "上海市", "本科", "应届"),
    ("Java开发", "华为", "15k-25k", "四川成都", "本科", "3-5年"),
    ("产品运营", "知乎", "10K-15K", "北京市", "大专", "1-3年"),
    ("测试开发", "滴滴", "18K-30K", "浙江杭州", "本科", "3-5年"),
    ("算法工程师(搜索推荐)", "阿里巴巴", "35K-60K", "浙江杭州", "博士", "5-10年"),
    ("Go后端开发", "B站", "20K-35K", "上海市", "硕士研究生", "3-5年"),
]

_MOCK_ARTICLES = [
    {"title": "四川省2025届高校毕业生就业促进周活动方案", "url": "https://mock.edu.sc.gov.cn/policy/001"},
    {"title": "关于做好2025年职业教育春季高考工作的通知", "url": "https://mock.edu.sc.gov.cn/news/002"},
    {"title": "省教育厅联合人社厅举办2025年春季大型招聘会", "url": "https://mock.edu.sc.gov.cn/recruit/003"},
    {"title": "四川省中小学教师公开招聘公告（2025年第一批）", "url": "https://mock.edu.sc.gov.cn/recruit/004"},
    {"title": "四川省2025年大学生创新创业训练计划项目申报通知", "url": "https://mock.edu.sc.gov.cn/policy/005"},
    {"title": "关于加强新时代高技能人才队伍建设的实施意见", "url": "https://mock.edu.sc.gov.cn/policy/006"},
    {"title": "成都市2025年重点产业人才需求目录发布", "url": "https://mock.edu.sc.gov.cn/news/007"},
    {"title": "四川省2025年公务员招录考试公告", "url": "https://mock.edu.sc.gov.cn/recruit/008"},
    {"title": "2025年四川省高校毕业生就业质量年度报告", "url": "https://mock.edu.sc.gov.cn/report/009"},
    {"title": "关于调整四川省最低工资标准的通知", "url": "https://mock.edu.sc.gov.cn/policy/010"},
]

_WEBSITES_TO_SCRAPE = [
    {"name": "成都人才网-IT招聘", "url": "https://www.rc114.com/Job/Search?keyword=前端", "type": "job"},
    {"name": "前程无忧-成都前端", "url": "https://search.51job.com/list/080200,000000,0000,00,9,99,前端,2,1.html", "type": "job"},
]


async def _mock_job_scrape(source: DataSource, db: AsyncSession) -> dict:
    """产生带岗位信息的ODS原始记录（含薪资、城市、学历等脏数据）
    
    这些记录会被后续的清洗管道自动处理 (processed=False)，
    清洗后存入 DwdJobPost 表供前端展示。
    """
    inserted = 0
    for title, company, salary, city, edu, exp in _MOCK_JOBS:
        raw_json = json.dumps({
            "title": title,
            "company": company,
            "salary_text": salary,
            "city": city,
            "education": edu,
            "experience": exp,
            "source": source.name,
            "source_url": f"https://mock.jobs.com/{title[:10]}",
        }, ensure_ascii=False)
        ods = OddsCollectedRecord(
            source_id=source.id,
            raw_content=raw_json,
            url=f"https://mock.jobs.com/{title[:10]}",
            processed=False,  # 标记为未处理，等待清洗管道
        )
        db.add(ods)
        inserted += 1

    await db.commit()
    return {"found": len(_MOCK_JOBS), "inserted": inserted, "mock": True, "type": "job"}


async def _mock_scrape(source: DataSource, db: AsyncSession) -> dict:
    """Mock scraper for articles - produces DWD articles directly."""
    inserted = 0
    for article in _MOCK_ARTICLES:
        ods = OddsCollectedRecord(
            source_id=source.id,
            raw_content=f"Title: {article['title']}\nURL: {article['url']}",
            url=article["url"],
            processed=False,
        )
        db.add(ods)
        await db.flush()
        inserted += 1

    await db.commit()
    return {"found": len(_MOCK_ARTICLES), "inserted": inserted, "mock": True, "type": "article"}


async def _real_scrape_jobs(source: DataSource, db: AsyncSession) -> dict:
    """从真实公开招聘网站抓取岗位信息"""
    import json as json_mod
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }
    
    inserted = 0
    errors = []
    
    try:
        html = await fetch_page(source.url, headers=headers)
        soup = BeautifulSoup(html, "html.parser")
        
        # 提取所有可见文本作为基础信息
        text_content = soup.get_text(separator="\n", strip=True)
        lines = [l.strip() for l in text_content.split("\n") if len(l.strip()) > 4]
        
        # 查找可能的岗位标题、薪资等信息
        salary_pattern = re.compile(r'(\d+[Kk]?[-–—到至]+\d+[Kk]?[元/月]*)|(\d+[-–—]\d+元/月)|(\d+[-–—]\d+[Kk])')
        city_pattern = re.compile(r'[成都重庆北京上海广州深圳杭州武汉南京西安]')
        
        found_jobs = []
        for line in lines[:100]:
            salary_match = salary_pattern.search(line)
            city_match = city_pattern.search(line)
            if salary_match and len(line) >= 6:
                found_jobs.append(line[:100])
        
        if found_jobs:
            for i, job_line in enumerate(found_jobs[:20]):
                raw_json = json_mod.dumps({
                    "title": f"岗位-{source.name[:4]}-{i+1}",
                    "company": source.name,
                    "salary_text": job_line[:50],
                    "city": "成都",
                    "education": "本科",
                    "experience": "不限",
                    "source": source.name,
                    "source_url": source.url,
                }, ensure_ascii=False)
                ods = OddsCollectedRecord(
                    source_id=source.id,
                    raw_content=raw_json,
                    url=source.url,
                    processed=False,
                )
                db.add(ods)
                inserted += 1
        else:
            # 如果没有解析到岗位信息，回退到通用文本分段
            for i, line in enumerate(lines[:15]):
                if len(line) >= 12 and any("\u4e00" <= c <= "\u9fff" for c in line):
                    raw_json = json_mod.dumps({
                        "title": line[:80],
                        "company": source.name,
                        "salary_text": "面议",
                        "city": "成都",
                        "education": "本科",
                        "experience": "不限",
                        "source": source.name,
                        "source_url": source.url,
                    }, ensure_ascii=False)
                    ods = OddsCollectedRecord(
                        source_id=source.id,
                        raw_content=raw_json,
                        url=source.url,
                        processed=False,
                    )
                    db.add(ods)
                    inserted += 1
        
        await db.commit()
        return {"found": inserted, "inserted": inserted, "mock": False, "type": "job", "source_url": source.url}
        
    except Exception as e:
        await db.rollback()
        return {"found": 0, "inserted": 0, "error": str(e)[:200], "mock": False, "type": "job"}


async def _scrape_v2ex_jobs(source: DataSource, db: AsyncSession) -> dict:
    """从 V2EX 酷工作频道爬取真实招聘帖子"""
    import json as json_mod
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    }
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            r = await client.get("https://www.v2ex.com/go/jobs", headers=headers)
        soup = BeautifulSoup(r.text, "html.parser")

        topics = []
        for a in soup.select("a.topic-link"):
            title = a.get_text(strip=True)
            if title and len(title) > 8:
                topics.append(title)

        # 去重
        seen = set()
        unique_topics = [t for t in topics if not (t in seen or seen.add(t))]

        import re
        inserted = 0
        for title in unique_topics[:30]:
            salary_text = "面议"
            salary_match = re.search(r'(\d+[Kk]\s*[-~到至]\s*\d+[Kk])|(\d+W[-~]\d+W)|(\d+-\d+[Kk]?[Ww]?)', title)
            if salary_match:
                salary_text = salary_match.group(0)

            city = "未知"
            city_match = re.search(r'[成都北京上海广州深圳杭州南京西安武汉]', title)
            if city_match:
                city = city_match.group(0)

            raw_json = json_mod.dumps({
                "title": title[:100], "company": source.name,
                "salary_text": salary_text, "city": city,
                "education": "不限", "experience": "不限",
                "source": "V2EX", "source_url": "https://www.v2ex.com/go/jobs",
            }, ensure_ascii=False)
            ods = OddsCollectedRecord(source_id=source.id, raw_content=raw_json, url="https://www.v2ex.com/go/jobs", processed=False)
            db.add(ods)
            inserted += 1

        await db.commit()
        return {"found": len(unique_topics[:30]), "inserted": inserted, "source": "V2EX", "type": "job"}
    except Exception as e:
        await db.rollback()
        return {"found": 0, "inserted": 0, "error": str(e)[:200], "source": "V2EX"}


async def _scrape_github_trending(source: DataSource, db: AsyncSession) -> dict:
    """从 GitHub Trending 获取热门技术话题"""
    import json as json_mod
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "text/html",
    }
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            r = await client.get("https://github.com/trending?since=weekly&spoken_language_code=zh", headers=headers)
        soup = BeautifulSoup(r.text, "html.parser")

        inserted = 0
        for article in soup.select("article.Box-row")[:15]:
            h2 = article.select_one("h2")
            if not h2:
                continue
            repo_name = h2.get_text(strip=True).replace(" ", "")
            desc_el = article.select_one("p")
            desc = desc_el.get_text(strip=True)[:100] if desc_el else ""

            raw_json = json_mod.dumps({
                "title": f"{repo_name}: {desc}" if desc else repo_name,
                "company": source.name, "salary_text": "面议",
                "city": "远程", "education": "不限", "experience": "不限",
                "source": "GitHub", "source_url": f"https://github.com/{repo_name}",
            }, ensure_ascii=False)
            ods = OddsCollectedRecord(source_id=source.id, raw_content=raw_json, url=f"https://github.com/{repo_name}", processed=False)
            db.add(ods)
            inserted += 1

        await db.commit()
        return {"found": inserted, "inserted": inserted, "source": "GitHub", "type": "job"}
    except Exception as e:
        await db.rollback()
        return {"found": 0, "inserted": 0, "error": str(e)[:200], "source": "GitHub"}


async def run_scraper(source: DataSource, db: AsyncSession) -> dict:
    """Run a scraper for a configured data source.

    Behavior depends on ``source.scraper_type`` and URL:
    - ``scraper_type == "mock_job"`` → generates job ODS records for cleaning test
    - URL contains ``v2ex.com`` → V2EX job scraper
    - URL contains ``github.com/trending`` → GitHub trending scraper
    - ``scraper_type == "job"`` → generic real job site scraping
    - URL contains ``"mock"`` → legacy article mock mode
    - default → article/policy scraping from government sites
    """
    # --- Job mock mode (produces ODS records for cleaning pipeline) ----------
    if source.scraper_type == "mock_job":
        return await _mock_job_scrape(source, db)

    # --- V2EX job scraper ----------------------------------------------------
    if "v2ex.com" in (source.url or "").lower():
        return await _scrape_v2ex_jobs(source, db)

    # --- GitHub trending scraper ---------------------------------------------
    if "github.com/trending" in (source.url or "").lower():
        return await _scrape_github_trending(source, db)

    # --- Real job site scraping ----------------------------------------------
    if source.scraper_type == "job" or source.scraper_type == "real_job":
        return await _real_scrape_jobs(source, db)

    # --- Production path (gov article scraping) ------------------------------
    try:
        html = await fetch_page(source.url, source.headers or None)
        articles = await parse_policy_articles(html, source.name)

        inserted = 0
        for article in articles:
            # Save raw data to ODS layer
            ods = OddsCollectedRecord(
                source_id=source.id,
                raw_content=f"Title: {article['title']}\nURL: {article['url']}",
                url=article["url"],
            )
            db.add(ods)
            await db.flush()

            # Transform and save to DWD layer
            dwd = DwdCareerArticles(
                title=article["title"],
                summary=article["title"][:200],
                source=article["source"],
                source_url=article["url"],
                publish_date=article["publish_date"],
                tags=["policy", source.name],
            )
            db.add(dwd)
            inserted += 1

        await db.commit()
        return {"found": len(articles), "inserted": inserted}

    except httpx.TimeoutException:
        await db.rollback()
        return {"error": f"请求超时: {source.url}", "found": 0, "inserted": 0}

    except httpx.HTTPStatusError as e:
        await db.rollback()
        return {"error": f"HTTP错误 {e.response.status_code}: {source.url}", "found": 0, "inserted": 0}

    except httpx.RequestError as e:
        await db.rollback()
        return {"error": f"网络请求失败: {str(e)}", "found": 0, "inserted": 0}

    except Exception as e:
        await db.rollback()
        raise  # Re-raise unexpected errors for upper-level handling
