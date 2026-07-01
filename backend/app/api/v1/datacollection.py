"""数据采集与清洗 API 路由"""
import json
from datetime import datetime, timezone
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status, Query
from sqlalchemy import select, func, delete, or_, update
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from typing import Optional

from ...db.database import get_db
from ...models.models import (
    DataSource, CollectionTask, OddsCollectedRecord, CleaningTask,
    DwdJobPost, DwsSourceDailyStats, DwsLocationStats
)
from ...schemas.schemas import DataSourceCreate, DataSourceUpdate, ApiResponse
from ...core.security import require_admin

router = APIRouter(prefix="/api/v1/datacollection", tags=["数据采集"])


def _job_raw_filter():
    return or_(
        OddsCollectedRecord.raw_content.like('%"company"%'),
        OddsCollectedRecord.raw_content.like('%"salary_text"%'),
        OddsCollectedRecord.raw_content.like('%"salary"%'),
        OddsCollectedRecord.raw_content.like('%"education"%'),
    )


def _raw_to_job_payload(item: OddsCollectedRecord) -> dict | None:
    raw = (item.raw_content or "").strip()
    if not raw:
        return None
    try:
        data = json.loads(raw) if raw.startswith("{") else {}
    except Exception:
        data = {}
    if not isinstance(data, dict):
        return None
    if not any(data.get(key) for key in ("company", "salary_text", "salary", "education", "experience")):
        return None
    data.setdefault("source_url", item.url or "")
    return data


GOVERNMENT_BROWSER_SOURCES = [
    {
        "name": "中国政府网-政策",
        "url": "https://www.gov.cn/zhengce/",
        "scraper_type": "browser_public",
        "frequency": "daily",
        "selector_config": {"max_pages": 5},
    },
    {
        "name": "教育部-新闻发布",
        "url": "https://www.moe.gov.cn/jyb_xwfb/",
        "scraper_type": "browser_public",
        "frequency": "daily",
        "selector_config": {"max_pages": 5},
    },
    {
        "name": "人社部-公告公示",
        "url": "https://www.mohrss.gov.cn/SYrlzyhshbzb/zwgk/gggs/",
        "scraper_type": "browser_public",
        "frequency": "daily",
        "selector_config": {"max_pages": 5},
    },
    {
        "name": "北京市政府-政策文件",
        "url": "https://www.beijing.gov.cn/zhengce/",
        "scraper_type": "browser_public",
        "frequency": "daily",
        "selector_config": {"max_pages": 5},
    },
    {
        "name": "上海市政府-政务公开",
        "url": "https://www.shanghai.gov.cn/nw12344/index.html",
        "scraper_type": "browser_public",
        "frequency": "daily",
        "selector_config": {"max_pages": 5},
    },
    {
        "name": "广东省政府-政府信息公开",
        "url": "https://www.gd.gov.cn/gkmlpt/index",
        "scraper_type": "browser_public",
        "frequency": "daily",
        "selector_config": {"max_pages": 5},
    },
    {
        "name": "浙江省政府-政策文件",
        "url": "https://www.zj.gov.cn/col/col1229631348/index.html",
        "scraper_type": "browser_public",
        "frequency": "daily",
        "selector_config": {"max_pages": 5},
    },
    {
        "name": "江苏省政府-最新公报",
        "url": "https://www.jiangsu.gov.cn/col/col64797/index.html",
        "scraper_type": "browser_public",
        "frequency": "daily",
        "selector_config": {"max_pages": 5},
    },
]


# ----- 数据源管理 ----- (保持不变)

@router.get("/sources")
async def list_sources(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    from ...services import scheduler
    result = await db.execute(select(DataSource).order_by(DataSource.created_at.desc()))
    sources = result.scalars().all()
    return {
        "code": 200,
        "data": [
            {
                "id": s.id,
                "name": s.name,
                "url": s.url,
                "scraper_type": s.scraper_type,
                "frequency": s.frequency,
                "status": s.status,
                "last_run_at": s.last_run_at,
                "next_due_at": scheduler.next_due_at(s) if s.status == "active" else None,
                "proxy_mode": (s.selector_config or {}).get("proxy_mode", "auto"),
                "relay_mode": (s.selector_config or {}).get("relay_mode", "auto"),
                "network_profile": (s.selector_config or {}).get("network_profile"),
                "has_scraper_recipe": bool((s.selector_config or {}).get("scraper_recipe")),
                "cooldown_until": (s.selector_config or {}).get("cooldown_until"),
                "consecutive_timeout_count": (s.selector_config or {}).get("consecutive_timeout_count", 0),
                "last_failure_reason": (s.selector_config or {}).get("last_failure_reason", ""),
                "last_fetch_via": (s.selector_config or {}).get("last_fetch_via", ""),
                "created_at": s.created_at,
            }
            for s in sources
        ],
    }


def _admin_user_id(admin: dict) -> Optional[int]:
    try:
        return int(admin.get("sub") or admin.get("id") or 0) or None
    except Exception:
        return None


@router.post("/sources")
async def create_source(
    source: DataSourceCreate,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """创建数据源前先做预检：登录墙站点直接拒绝；反爬站点触发受保护系统工作流
    `anti_crawl_recipe_generation_v1` 生成 AI 反反爬配方；网络层不可达（疑似被目标站点
    按IP段屏蔽云服务器）仍允许保存，但提示需要配置出站代理。"""
    from ...services import anti_crawl_service

    cfg = dict(source.selector_config or {})
    proxy_mode = str(cfg.get("proxy_mode") or "auto").lower()
    if proxy_mode not in ("auto", "always", "never"):
        proxy_mode = "auto"
    cfg["proxy_mode"] = proxy_mode

    pipeline = await anti_crawl_service.run_anti_crawl_pipeline(
        db,
        source_name=source.name,
        url=source.url,
        proxy_mode=proxy_mode,
        admin_user_id=_admin_user_id(admin),
    )
    probe = pipeline["probe"]

    if pipeline["action"] == "reject":
        await db.rollback()
        raise HTTPException(status_code=400, detail=probe.get("error") or "目标站点需要登录才能访问，已拒绝添加")

    cfg["network_profile"] = probe.get("classification")
    cfg["last_probe_at"] = datetime.now(timezone.utc).isoformat()
    scraper_type = source.scraper_type
    recipe = pipeline.get("recipe")
    if recipe:
        cfg["scraper_recipe"] = recipe
        cfg["scraper_recipe_validation"] = pipeline.get("validation")
        if recipe.get("needs_browser") and scraper_type not in ("browser_public", "browser_job", "mock_job"):
            scraper_type = "browser_job" if scraper_type in ("job", "real_job") else "browser_public"

    ds = DataSource(
        name=source.name,
        url=source.url,
        scraper_type=scraper_type,
        frequency=source.frequency,
        selector_config=cfg,
        headers=source.headers or {},
    )
    db.add(ds)
    await db.commit()
    await db.refresh(ds)

    message = "数据源创建成功"
    if probe.get("classification") == "network_unreachable":
        message = (
            "数据源已创建，但当前网络无法连接该站点（疑似被目标按IP段屏蔽）。"
            "可在设置页配置出站代理，或运行「本机转发助手」（tools/relay_agent/）后点击「重新检测」，"
            "系统会在助手在线时自动尝试用其网络转发"
        )
    elif recipe:
        improved = (pipeline.get("validation") or {}).get("improved")
        message = (
            "数据源已创建，AI 已生成反反爬配方并验证有效" if improved
            else "数据源已创建，AI 已生成反反爬配方，但验证后仍未改善，建议人工核实（详见配方 notes）"
        )

    return {
        "code": 200,
        "message": message,
        "data": {
            "id": ds.id,
            "network_profile": probe.get("classification"),
            "recipe": recipe,
            "validation": pipeline.get("validation"),
        },
    }


@router.post("/sources/{source_id}/analyze")
async def analyze_source(
    source_id: int,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """对已存在（尤其是持续失败）的数据源手动重新探测/触发 AI 反反爬。

    对应 collection_runner.py 里失败任务打的 recommended_workflow=agent_generate_collection_workflow
    提示——现在管理端点这个按钮会真正调用 anti_crawl_service 跑一遍探测与配方生成。
    """
    from ...services import anti_crawl_service

    result = await db.execute(select(DataSource).where(DataSource.id == source_id))
    source = result.scalar_one_or_none()
    if not source:
        raise HTTPException(status_code=404, detail="数据源不存在")

    cfg = dict(source.selector_config or {})
    proxy_mode = str(cfg.get("proxy_mode") or "auto").lower()
    if proxy_mode not in ("auto", "always", "never"):
        proxy_mode = "auto"

    pipeline = await anti_crawl_service.run_anti_crawl_pipeline(
        db,
        source_name=source.name,
        url=source.url,
        proxy_mode=proxy_mode,
        admin_user_id=_admin_user_id(admin),
    )
    probe = pipeline["probe"]

    if pipeline["action"] == "reject":
        return {
            "code": 200,
            "message": "重新检测完成：目标站点疑似需要登录，建议停用该数据源",
            "data": {"network_profile": "login_wall", "error": probe.get("error"), "suggest_disable": True},
        }

    cfg["proxy_mode"] = proxy_mode
    cfg["network_profile"] = probe.get("classification")
    cfg["last_probe_at"] = datetime.now(timezone.utc).isoformat()
    recipe = pipeline.get("recipe")
    if recipe:
        cfg["scraper_recipe"] = recipe
        cfg["scraper_recipe_validation"] = pipeline.get("validation")
    if probe.get("classification") == "ok":
        cfg.pop("consecutive_timeout_count", None)
        cfg.pop("cooldown_until", None)
        cfg.pop("last_failure_reason", None)

    await db.execute(update(DataSource).where(DataSource.id == source_id).values(selector_config=cfg))
    await db.commit()

    detect_message = "重新检测完成"
    if probe.get("classification") == "network_unreachable":
        detect_message = (
            "重新检测完成：仍无法连接（疑似被目标按IP段屏蔽）。"
            "可配置出站代理，或运行「本机转发助手」上线后再次点击重新检测"
        )

    return {
        "code": 200,
        "message": detect_message,
        "data": {
            "network_profile": probe.get("classification"),
            "recipe": recipe,
            "validation": pipeline.get("validation"),
        },
    }


class ProxyTestRequest(BaseModel):
    proxy_url: str
    targets: Optional[list[str]] = None


@router.post("/proxy/test")
async def test_proxy_connectivity(
    body: ProxyTestRequest,
    admin: dict = Depends(require_admin),
):
    """测试候选出站代理（如机场/自建节点）能否访问常见被云主机IP屏蔽的政府类站点，不写库。"""
    from ...services import anti_crawl_service

    result = await anti_crawl_service.test_proxy(body.proxy_url, body.targets)
    return {"code": 200, "message": "测试完成", "data": result}


@router.post("/sources/seed-government-browser")
async def seed_government_browser_sources(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """幂等导入公开政府网站测试源，用于浏览器渲染采集验证。"""
    created = []
    skipped = []
    for item in GOVERNMENT_BROWSER_SOURCES:
        exists = await db.execute(select(DataSource).where(DataSource.url == item["url"]).limit(1))
        existing = exists.scalar_one_or_none()
        if existing:
            cfg = dict(existing.selector_config or {})
            cfg.setdefault("max_pages", item.get("selector_config", {}).get("max_pages", 5))
            cfg.setdefault("proxy_mode", "auto")
            cfg.setdefault("anti_crawl_probe_required", True)
            existing.selector_config = cfg
            existing.scraper_type = item["scraper_type"]
            existing.frequency = item["frequency"]
            skipped.append(item)
            continue
        ds = DataSource(
            name=item["name"],
            url=item["url"],
            scraper_type=item["scraper_type"],
            frequency=item["frequency"],
            selector_config={
                **(item.get("selector_config") or {}),
                "proxy_mode": "auto",
                "anti_crawl_probe_required": True,
            },
            status="active",
        )
        db.add(ds)
        created.append(item)
    await db.commit()
    return {
        "code": 200,
        "message": f"已导入 {len(created)} 个政府公开站点，跳过 {len(skipped)} 个已存在站点",
        "data": {
            "created": created,
            "skipped": skipped,
            "total": len(GOVERNMENT_BROWSER_SOURCES),
        },
    }


@router.put("/sources/{source_id}")
async def update_source(
    source_id: int,
    update: DataSourceUpdate,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    result = await db.execute(select(DataSource).where(DataSource.id == source_id))
    source = result.scalar_one_or_none()
    if not source:
        raise HTTPException(status_code=404, detail="数据源不存在")
    update_data = update.model_dump(exclude_none=True)
    for key, value in update_data.items():
        setattr(source, key, value)
    await db.commit()
    return {"code": 200, "message": "更新成功"}


@router.delete("/sources/{source_id}")
async def delete_source(
    source_id: int,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    result = await db.execute(select(DataSource).where(DataSource.id == source_id))
    source = result.scalar_one_or_none()
    if not source:
        raise HTTPException(status_code=404, detail="数据源不存在")
    task_ids = [
        row[0]
        for row in (
            await db.execute(select(CollectionTask.id).where(CollectionTask.source_id == source_id))
        ).all()
    ]
    if task_ids:
        await db.execute(delete(OddsCollectedRecord).where(OddsCollectedRecord.task_id.in_(task_ids)))
        await db.execute(delete(CleaningTask).where(CleaningTask.task_id.in_(task_ids)))
    await db.execute(delete(OddsCollectedRecord).where(OddsCollectedRecord.source_id == source_id))
    await db.execute(delete(CleaningTask).where(CleaningTask.source_id == source_id))
    await db.execute(delete(CollectionTask).where(CollectionTask.source_id == source_id))
    await db.execute(delete(DwsSourceDailyStats).where(DwsSourceDailyStats.source_id == source_id))
    await db.delete(source)
    await db.commit()
    return {"code": 200, "message": "删除成功"}


@router.get("/tasks")
async def list_tasks(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1),
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    query = (
        select(CollectionTask)
        .order_by(CollectionTask.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    result = await db.execute(query)
    tasks = result.scalars().all()
    count_q = select(func.count()).select_from(CollectionTask)
    total = (await db.execute(count_q)).scalar()
    return {
        "code": 200,
        "data": {
            "total": total,
            "items": [
                {
                    "id": t.id,
                    "source_id": t.source_id,
                    "status": t.status,
                    "started_at": t.started_at,
                    "finished_at": t.finished_at,
                    "records_found": t.records_found,
                    "records_inserted": t.records_inserted,
                    "error_message": t.error_message,
                    "created_at": t.created_at,
                }
                for t in tasks
            ],
        },
    }


@router.get("/jobs")
async def list_jobs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1),
    city: str = Query(None),
    category: str = Query(None),
    keyword: str = Query(None),
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    query = select(DwdJobPost).order_by(DwdJobPost.publish_date.desc().nulls_last())
    if city:
        query = query.where(DwdJobPost.city == city)
    if category:
        query = query.where(DwdJobPost.category == category)
    if keyword:
        query = query.where(DwdJobPost.title.like(f"%{keyword}%"))
    count_q = select(func.count()).select_from(query.subquery())
    total = (await db.execute(count_q)).scalar()
    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(query)
    jobs = result.scalars().all()
    return {
        "code": 200,
        "data": {
            "total": total,
            "items": [
                {
                    "id": j.id,
                    "title": j.title,
                    "company": j.company,
                    "salary_min": j.salary_min,
                    "salary_max": j.salary_max,
                    "city": j.city,
                    "education": j.education,
                    "category": j.category,
                    "source": j.source,
                    "publish_date": j.publish_date,
                    "created_at": j.created_at,
                }
                for j in jobs
            ],
        },
    }


@router.post("/sources/{source_id}/scrape")
async def trigger_scrape(
    source_id: int,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """手动触发一次采集（采集→自动清洗→质量告警，复用 collection_runner）。"""
    from ...services.collection_runner import run_source_collection
    result = await db.execute(select(DataSource).where(DataSource.id == source_id))
    source = result.scalar_one_or_none()
    if not source:
        raise HTTPException(status_code=404, detail="数据源不存在")
    outcome = await run_source_collection(db, source, trigger="manual")
    return {
        "code": 200,
        "message": f"采集任务已完成: {outcome['status']}",
        "data": outcome,
    }


# ========== 定时调度 ==========

class SchedulerToggle(BaseModel):
    enabled: bool


class BrowserProbeRequest(BaseModel):
    url: str
    max_pages: int = 3


@router.get("/scheduler/status")
async def scheduler_status(admin: dict = Depends(require_admin)):
    """定时调度器状态（运行中 / 是否启用 / 轮询间隔）。"""
    from ...services import scheduler
    return {"code": 200, "data": scheduler.status()}


@router.post("/scheduler/toggle")
async def scheduler_toggle(
    body: SchedulerToggle,
    admin: dict = Depends(require_admin),
):
    """开启/关闭定时自动采集（持久化到运行期设置）。"""
    from ...core import runtime_settings
    from ...db.database import async_session_factory
    from ...services import scheduler
    await runtime_settings.set_many(async_session_factory, {"scheduler_enabled": body.enabled})
    return {"code": 200, "message": "已更新", "data": scheduler.status()}


@router.post("/scheduler/run-now")
async def scheduler_run_now(
    background_tasks: BackgroundTasks,
    admin: dict = Depends(require_admin),
):
    """立即执行一次调度轮询（跑所有到期数据源），便于演示与排障。"""
    from ...services import scheduler
    if scheduler.status().get("tick_running"):
        return {"code": 200, "message": "调度轮询正在运行中，请稍后刷新任务记录", "data": scheduler.status()}
    background_tasks.add_task(scheduler.tick, True)
    data = scheduler.status()
    data["tick_running"] = True
    return {"code": 200, "message": "调度轮询已在后台启动，请稍后刷新任务记录", "data": data}


@router.post("/sources/probe-browser")
async def probe_browser_source(
    body: BrowserProbeRequest,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """测试公开站点是否适合 Browser Harness 采集，不写入数据库。"""
    from ...collectors.scraper import (
        _discover_pagination_urls,
        _fetch_page_with_browser,
        _looks_blocked,
        parse_policy_articles,
    )
    from ...services import anti_crawl_service

    async def anti_crawl_probe(error: str, blocked: bool = False) -> dict:
        pipeline = await anti_crawl_service.run_anti_crawl_pipeline(
            db,
            source_name="browser_probe",
            url=str(body.url),
            proxy_mode="auto",
            admin_user_id=_admin_user_id(admin),
        )
        probe = pipeline.get("probe") or {}
        classification = probe.get("classification")
        action = pipeline.get("action")
        return {
            "ok": False,
            "blocked": bool(blocked or classification == "anti_bot"),
            "classification": classification,
            "anti_crawl_action": action,
            "needs_anti_crawl": action == "allow_with_recipe",
            "recipe": pipeline.get("recipe"),
            "validation": pipeline.get("validation"),
            "error": probe.get("error") or error,
        }

    max_pages = max(1, min(int(body.max_pages or 3), 10))
    first = await _fetch_page_with_browser(str(body.url), wait_ms=500)
    if first.get("error"):
        if first.get("missing_runtime"):
            data = {"ok": False, "classification": "missing_runtime", "error": first.get("error")}
        else:
            data = await anti_crawl_probe(first.get("error") or "browser render failed")
        return {"code": 200, "message": "测试完成", "data": data}
    html = first.get("html") or ""
    if _looks_blocked(html):
        return {
            "code": 200,
            "message": "测试完成",
            "data": await anti_crawl_probe("page looks empty, login gated, or captcha protected", blocked=True),
        }
    page_urls = _discover_pagination_urls(html, str(body.url), max_pages)
    articles = await parse_policy_articles(html, "probe", str(body.url))
    sampled_pages = 1
    for page_url in page_urls[1:]:
        page = await _fetch_page_with_browser(page_url, wait_ms=300)
        if page.get("error") or _looks_blocked(page.get("html") or ""):
            continue
        sampled_pages += 1
        articles.extend(await parse_policy_articles(page.get("html") or "", "probe", page_url))
    seen = set()
    samples = []
    for item in articles:
        key = item.get("url") or item.get("title")
        if not key or key in seen:
            continue
        seen.add(key)
        samples.append({"title": item.get("title"), "url": item.get("url")})
        if len(samples) >= 8:
            break
    return {
        "code": 200,
        "message": "测试完成",
        "data": {
            "ok": bool(samples),
            "status": first.get("status"),
            "title": first.get("title"),
            "pages_detected": len(page_urls),
            "pages_sampled": sampled_pages,
            "articles_found": len({item.get("url") or item.get("title") for item in articles}),
            "samples": samples,
            "classification": "ok" if samples else "parse_empty",
            "anti_crawl_action": "allow",
            "needs_anti_crawl": False,
            "error": "" if samples else "页面可渲染，但未解析到有效文章链接",
        },
    }


# ========== 数据清洗模块 ==========

class CleanReq(BaseModel):
    records: list[dict] = []


@router.get("/cleaning/stats")
async def get_cleaning_stats(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """获取数据清洗统计概览"""
    total_raw = (await db.execute(select(func.count(OddsCollectedRecord.id)))).scalar() or 0
    processed = (await db.execute(select(func.count(OddsCollectedRecord.id)).where(OddsCollectedRecord.processed == True))).scalar() or 0
    pending_jobs = (
        await db.execute(
            select(func.count(OddsCollectedRecord.id))
            .where(OddsCollectedRecord.processed == False, _job_raw_filter())
        )
    ).scalar() or 0
    total_cleaned = (await db.execute(select(func.count(DwdJobPost.id)))).scalar() or 0

    city_dist = await db.execute(
        select(DwdJobPost.city, func.count(DwdJobPost.id))
        .group_by(DwdJobPost.city).order_by(func.count(DwdJobPost.id).desc())
    )
    cities = [{"city": r[0], "count": r[1]} for r in city_dist.all()]

    cat_dist = await db.execute(
        select(DwdJobPost.category, func.count(DwdJobPost.id))
        .group_by(DwdJobPost.category).order_by(func.count(DwdJobPost.id).desc())
    )
    categories = [{"category": r[0], "count": r[1]} for r in cat_dist.all()]

    return {"code": 200, "data": {
        "total_raw": total_raw,
        "processed": processed,
        "pending_raw": pending_jobs,
        "pending_total_raw": max(total_raw - processed, 0),
        "total_cleaned": total_cleaned,
        "cities": cities,
        "categories": categories,
    }}


@router.post("/cleaning/run")
async def run_legacy_cleaning(
    body: CleanReq = None,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """运行数据清洗管道"""
    from ...services.cleaner import batch_clean_and_save, format_salary_display

    if body and body.records:
        input_records = body.records
    else:
        # 从ODS表读取未处理原始数据
        result = await db.execute(
            select(OddsCollectedRecord)
            .where(OddsCollectedRecord.processed == False, _job_raw_filter())
            .limit(100)
        )
        raw_items = result.scalars().all()
        input_records = []
        for item in raw_items:
            data = _raw_to_job_payload(item)
            if not data:
                item.processed = True
                continue
            input_records.append(data)
            item.processed = True

    if not input_records:
        return {"code": 200, "data": {"total": 0, "cleaned": 0, "duplicates_skipped": 0, "errors": 0, "samples": []}}

    stats = await batch_clean_and_save(db, input_records)

    # 采样展示
    samples_result = await db.execute(select(DwdJobPost).order_by(DwdJobPost.created_at.desc()).limit(5))
    samples = []
    for s in samples_result.scalars():
        samples.append({
            "title": s.title,
            "company": s.company,
            "salary_display": format_salary_display(s.salary_min, s.salary_max, "K/月"),
            "city": s.city,
            "education": s.education,
            "category": s.category,
        })
    stats["samples"] = samples
    return {"code": 200, "data": stats}


@router.post("/cleaning/preview")
async def preview_cleaning(
    body: CleanReq,
    admin: dict = Depends(require_admin),
):
    """预览数据清洗效果"""
    from ...services.cleaner import clean_job_record
    results = []
    for r in (body.records or []):
        cleaned = await clean_job_record(
            None, title=r.get("title",""), company=r.get("company",""),
            salary_text=r.get("salary_text",""), city=r.get("city",""),
            education=r.get("education",""), experience=r.get("experience",""),
            source=r.get("source",""), source_url=r.get("source_url",""),
        )
        results.append({
            "title": cleaned["title"],
            "salary_display": cleaned["salary_display"],
            "city": cleaned["city"],
            "education": cleaned["education"],
            "category": cleaned["category"],
            "changes": cleaned["report"]["changes"],
        })
    return {"code": 200, "data": results}
