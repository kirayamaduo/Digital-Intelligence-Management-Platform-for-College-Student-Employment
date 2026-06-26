"""数据采集与清洗 API 路由"""
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from typing import Optional

from ...db.database import get_db
from ...models.models import (
    DataSource, CollectionTask, OddsCollectedRecord,
    DwdJobPost, DwsSourceDailyStats, DwsLocationStats
)
from ...schemas.schemas import DataSourceCreate, DataSourceUpdate, ApiResponse
from ...core.security import require_admin

router = APIRouter(prefix="/api/v1/datacollection", tags=["数据采集"])


# ----- 数据源管理 ----- (保持不变)

@router.get("/sources")
async def list_sources(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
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
                "created_at": s.created_at,
            }
            for s in sources
        ],
    }


@router.post("/sources")
async def create_source(
    source: DataSourceCreate,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    ds = DataSource(**source.model_dump())
    db.add(ds)
    await db.commit()
    await db.refresh(ds)
    return {"code": 200, "message": "数据源创建成功", "data": {"id": ds.id}}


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
    from ...collectors.scraper import run_scraper
    from ...services.cleaner import batch_clean_and_save
    steps = []
    def step(status: str, title: str, detail: str = ""):
        steps.append({
            "time": datetime.now(timezone.utc).isoformat(),
            "status": status,
            "title": title,
            "detail": detail,
        })

    step("running", "Agent 接收采集任务", f"source_id={source_id}")
    result = await db.execute(select(DataSource).where(DataSource.id == source_id))
    source = result.scalar_one_or_none()
    if not source:
        raise HTTPException(status_code=404, detail="数据源不存在")
    step("done", "读取数据源配置", f"{source.name} | {source.scraper_type} | {source.url}")
    task = CollectionTask(source_id=source_id, status="running", started_at=datetime.now(timezone.utc))
    db.add(task)
    await db.commit()
    await db.refresh(task)
    step("done", "创建采集任务", f"task_id={task.id}")
    auto_clean_stats = None
    result_data = {}
    try:
        step("running", "选择采集器并请求目标站", "按 URL/类型分流到 API、RSS、静态页或岗位页适配器")
        result_data = await run_scraper(source, db)
        if result_data.get("blocked") or (not result_data.get("inserted") and result_data.get("error")):
            task.status = "failed"
            task.error_message = result_data.get("error", "未能采集到内容")[:500]
            step("failed", "目标站未采集到可用数据", task.error_message)
        else:
            task.status = "success"
            step(
                "done",
                "写入 ODS/DWD",
                f"发现 {result_data.get('found', 0)} 条，写入 {result_data.get('inserted', 0)} 条，类型 {result_data.get('type', '-')}",
            )
        task.records_found = result_data.get("found", 0)
        task.records_inserted = result_data.get("inserted", 0)
        task.finished_at = datetime.now(timezone.utc)
        source.last_run_at = datetime.now(timezone.utc)
        
        # === 自动清洗钩子：采集完成后自动对未处理的 ODS 记录执行清洗 ===
        if task.status == "success" and (result_data.get("type") == "job" or source.scraper_type in ("mock_job", "job", "real_job")):
            import json
            step("running", "启动岗位清洗管道", "读取本次采集的未处理 ODS 记录")
            # 只清洗本次采集新增的、未处理的记录
            raw_result = await db.execute(
                select(OddsCollectedRecord)
                .where(OddsCollectedRecord.source_id == source_id, OddsCollectedRecord.processed == False)
                .limit(100)
            )
            raw_items = raw_result.scalars().all()
            input_records = []
            for item in raw_items:
                try:
                    data = json.loads(item.raw_content)
                except:
                    data = {"title": item.raw_content[:100]}
                data.setdefault("source_url", item.url or "")
                input_records.append(data)
                item.processed = True
            
            if input_records:
                auto_clean_stats = await batch_clean_and_save(db, input_records)
                step(
                    "done",
                    "岗位清洗入库完成",
                    f"处理 {auto_clean_stats.get('total', 0)} 条，入库 {auto_clean_stats.get('cleaned', 0)} 条，跳过重复 {auto_clean_stats.get('duplicates_skipped', 0)} 条",
                )
            else:
                step("done", "岗位清洗跳过", "没有待处理 ODS 记录")
        elif task.status == "success" and result_data.get("type") == "article":
            step("done", "资讯入库完成", "文章/资讯类数据已写入 DwdCareerArticles")
        
        await db.commit()  # 额外 commit 确保清洗结果也持久化
    except Exception as e:
        task.status = "failed"
        task.error_message = str(e)[:500]
        task.finished_at = datetime.now(timezone.utc)
        step("failed", "采集任务异常", task.error_message)
        await db.commit()
    
    if task.status == "success":
        step("done", "Agent 采集完成", f"任务 {task.id} 已完成")

    response = {
        "code": 200,
        "message": f"采集任务已完成: {task.status}",
        "data": {
            "task_id": task.id,
            "status": task.status,
            "records_found": task.records_found,
            "records_inserted": task.records_inserted,
            "scrape_result": result_data,
            "steps": steps,
        },
    }
    if auto_clean_stats:
        response["data"]["auto_clean"] = {
            "total": auto_clean_stats.get("total", 0),
            "cleaned": auto_clean_stats.get("cleaned", 0),
            "duplicates_skipped": auto_clean_stats.get("duplicates_skipped", 0),
        }
    return response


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
        "total_cleaned": total_cleaned,
        "cities": cities,
        "categories": categories,
    }}


@router.post("/cleaning/run")
async def run_cleaning(
    body: CleanReq = None,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """运行数据清洗管道"""
    from ...services.cleaner import batch_clean_and_save, format_salary_display
    import json

    if body and body.records:
        input_records = body.records
    else:
        # 从ODS表读取未处理原始数据
        result = await db.execute(
            select(OddsCollectedRecord).where(OddsCollectedRecord.processed == False).limit(100)
        )
        raw_items = result.scalars().all()
        input_records = []
        for item in raw_items:
            try:
                data = json.loads(item.raw_content) if item.raw_content.strip().startswith("{") else {"title": item.raw_content[:100]}
            except:
                data = {"title": item.raw_content[:100]}
            data.setdefault("source_url", item.url or "")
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
