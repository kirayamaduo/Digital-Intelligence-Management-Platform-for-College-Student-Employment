"""清洗规则管理 + AI 清洗助手 API"""
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from typing import Optional

from ...db.database import get_db
from ...models.models import CleaningRule, OddsCollectedRecord, DwdJobPost
from ...schemas.schemas import ApiResponse
from ...core.security import require_admin

router = APIRouter(prefix="/api/v1/datacollection/cleaning", tags=["数据清洗"])


# ========== 规则模型 ==========

class RuleCreate(BaseModel):
    name: str
    field: str
    rule_type: str = "replace"
    pattern: str = ""
    replacement: str = ""
    mapping: dict = {}
    priority: int = 100
    enabled: bool = True
    description: str = ""


class RuleUpdate(BaseModel):
    name: Optional[str] = None
    field: Optional[str] = None
    rule_type: Optional[str] = None
    pattern: Optional[str] = None
    replacement: Optional[str] = None
    mapping: Optional[dict] = None
    priority: Optional[int] = None
    enabled: Optional[bool] = None
    description: Optional[str] = None


# ========== 规则 CRUD ==========

@router.get("/rules")
async def list_rules(
    field: str = None,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    query = select(CleaningRule).order_by(CleaningRule.priority, CleaningRule.id)
    if field:
        query = query.where(CleaningRule.field == field)
    result = await db.execute(query)
    rules = result.scalars().all()
    return {"code": 200, "data": [
        {
            "id": r.id,
            "name": r.name,
            "field": r.field,
            "rule_type": r.rule_type,
            "pattern": r.pattern,
            "replacement": r.replacement,
            "mapping": r.mapping,
            "priority": r.priority,
            "enabled": r.enabled,
            "description": r.description,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rules
    ]}


@router.post("/rules")
async def create_rule(
    body: RuleCreate,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    rule = CleaningRule(**body.model_dump())
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return {"code": 200, "message": "规则创建成功", "data": {"id": rule.id}}


@router.put("/rules/{rule_id}")
async def update_rule(
    rule_id: int,
    body: RuleUpdate,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    result = await db.execute(select(CleaningRule).where(CleaningRule.id == rule_id))
    rule = result.scalar_one_or_none()
    if not rule:
        raise HTTPException(status_code=404, detail="规则不存在")
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(rule, key, value)
    rule.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return {"code": 200, "message": "规则更新成功"}


@router.delete("/rules/{rule_id}")
async def delete_rule(
    rule_id: int,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    result = await db.execute(select(CleaningRule).where(CleaningRule.id == rule_id))
    rule = result.scalar_one_or_none()
    if not rule:
        raise HTTPException(status_code=404, detail="规则不存在")
    await db.delete(rule)
    await db.commit()
    return {"code": 200, "message": "规则删除成功"}


# ========== AI 清洗助手 ==========

class AiCleanRequest(BaseModel):
    action: str  # "analyze" | "clean" | "suggest_rule" | "batch_clean"
    text: str = ""                     # 用户输入的自然语言指令
    records: list[dict] = []           # 待处理的脏数据
    rule_ids: list[int] = []           # 指定规则ID


@router.post("/ai-assist")
async def ai_cleaning_assistant(
    body: AiCleanRequest,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """AI驱动的清洗助手
    
    - action=analyze: 分析脏数据模式，返回分析报告
    - action=clean: 用AI智能清洗单条或批量数据
    - action=suggest_rule: 根据数据分析结果建议清洗规则
    - action=batch_clean: 对ODS中未处理的数据执行AI批量清洗
    """
    from ...ai.llm_service import llm_service
    
    if body.action == "analyze":
        # 分析脏数据模式
        if not body.records and not body.text:
            # 从ODS取样本
            result = await db.execute(
                select(OddsCollectedRecord).where(OddsCollectedRecord.processed == False).limit(20)
            )
            samples = result.scalars().all()
            sample_texts = [s.raw_content[:200] for s in samples]
            body.text = "\n".join(sample_texts[:5])
        
        prompt = f"""你是一个数据清洗专家。分析以下原始爬虫数据，找出常见的脏数据模式（如格式不一致、特殊字符、多余字段等）。

数据样本：
{body.text[:2000]}

请以JSON格式输出分析结果：
1. patterns: 每种脏数据模式描述
2. suggested_rules: 建议的清洗规则（name, field, pattern, replacement, rule_type）
3. quality_score: 数据质量评分 0-100

只输出JSON，不要额外说明。"""
        
        reply = await llm_service.chat(
            messages=[{"role": "system", "content": "你是数据清洗专家，擅长分析脏数据并给出清洗建议。"},
                      {"role": "user", "content": prompt}],
            provider="deepseek",
            temperature=0.3,
            source="cleaning",
        )
        return {"code": 200, "data": {"analysis": reply}}
    
    elif body.action == "suggest_rule":
        # 根据脏数据建议清洗规则
        if not body.records:
            result = await db.execute(
                select(OddsCollectedRecord).where(OddsCollectedRecord.processed == False).limit(30)
            )
            samples = result.scalars().all()
        else:
            samples = body.records
        
        prompt = f"""分析以下脏数据，为每个字段建议清洗规则。数据如下：

{str(samples[:10])}

请输出JSON格式的规则建议列表，每个规则包含：name, field, rule_type, pattern, replacement, priority, description
只输出JSON数组。"""
        
        reply = await llm_service.chat(
            messages=[{"role": "system", "content": "你是数据清洗规则工程师。"},
                      {"role": "user", "content": prompt}],
            provider="deepseek",
            temperature=0.3,
            source="cleaning",
        )
        return {"code": 200, "data": {"suggestions": reply}}
    
    elif body.action == "batch_clean":
        # 批量AI清洗ODS中未处理的数据
        from ...services.rules_engine import batch_clean_with_rules
        
        result = await db.execute(
            select(OddsCollectedRecord).where(OddsCollectedRecord.processed == False).limit(100)
        )
        raw_items = result.scalars().all()
        import json
        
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
            return {"code": 200, "data": {"message": "没有待清洗的数据", "total": 0}}
        
        stats = await batch_clean_with_rules(db, input_records)
        
        return {"code": 200, "data": {
            "message": f"清洗完成: {stats['cleaned']}条入库, {stats['duplicates_skipped']}条去重",
            "total": stats["total"],
            "cleaned": stats["cleaned"],
            "duplicates_skipped": stats["duplicates_skipped"],
        }}
    
    # AI对话式智能清洗
    prompt = f"""你是一个数据清洗专家。用户说："{body.text}"

当前待清洗记录：
{str(body.records[:5])}

请：
1. 理解用户意图
2. 执行相应的清洗操作
3. 返回清洗结果说明

输出JSON格式：{{"action_taken": "描述操作", "results": [...], "message": "用户可见的说明"}}"""
    
    reply = await llm_service.chat(
        messages=[{"role": "system", "content": "你是数据清洗专家，能用自然语言处理数据清洗任务。"},
                  {"role": "user", "content": prompt}],
        provider="deepseek",
        temperature=0.3,
        source="cleaning",
    )
    return {"code": 200, "data": {"reply": reply}}


# ========== 运行清洗（使用规则引擎） ==========

class CleanReq(BaseModel):
    records: list[dict] = []


@router.post("/run")
async def run_rule_cleaning(
    body: CleanReq = None,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """运行清洗管道（使用数据库中的规则引擎）"""
    from ...services.rules_engine import batch_clean_with_rules, format_salary_display
    import json

    if body and body.records:
        input_records = body.records
    else:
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

    stats = await batch_clean_with_rules(db, input_records)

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
