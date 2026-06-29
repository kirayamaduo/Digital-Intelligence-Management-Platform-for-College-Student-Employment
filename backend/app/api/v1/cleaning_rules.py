"""Data cleaning APIs: rule management plus agentic cleaning plans."""

from __future__ import annotations

import importlib.util
import json
import re
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import require_admin
from ...db.database import get_db
from ...models.models import CleaningRule, DwdJobPost, OddsCollectedRecord

router = APIRouter(prefix="/api/v1/datacollection/cleaning", tags=["数据清洗"])


class RuleCreate(BaseModel):
    name: str
    field: str
    rule_type: str = "replace"
    pattern: str = ""
    replacement: str = ""
    mapping: dict = Field(default_factory=dict)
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


class AiCleanRequest(BaseModel):
    action: str
    text: str = ""
    records: list[dict] = Field(default_factory=list)
    rule_ids: list[int] = Field(default_factory=list)


class CleaningPlanRequest(BaseModel):
    objective: str
    data_type: str = "auto"
    scale: str = "medium"
    modalities: list[str] = Field(default_factory=lambda: ["text"])
    source_format: str = "jsonl"
    input_path: str = "data/raw/input.jsonl"
    output_path: str = "data/cleaned/output.jsonl"
    constraints: str = ""


def _dump_model(model: BaseModel) -> dict:
    return model.model_dump() if hasattr(model, "model_dump") else model.dict()


def _extract_json_object(text: str) -> dict | None:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?", "", cleaned, flags=re.IGNORECASE).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()
    try:
        value = json.loads(cleaned)
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.S)
        if not match:
            return None
        try:
            value = json.loads(match.group(0))
            return value if isinstance(value, dict) else None
        except json.JSONDecodeError:
            return None


def _toolkits() -> list[dict]:
    return [
        {
            "id": "internal_job_pipeline",
            "name": "内置岗位清洗管道",
            "best_for": "结构化岗位 ODS → DWD 入库、薪资/城市/学历标准化、岗位去重",
            "scale": "small_to_medium",
            "modalities": ["structured", "job"],
            "status": "ready",
            "entry": "POST /api/v1/datacollection/cleaning/run",
            "strengths": ["直接写入业务 DWD", "自动向量化岗位知识", "适合就业岗位业务闭环"],
            "limits": ["不适合网页语料、图片、视频等海量非结构化数据"],
        },
        {
            "id": "data_juicer",
            "name": "Data-Juicer",
            "best_for": "海量文本、网页抓取、多模态语料的系统化 Pipeline 清洗",
            "scale": "medium_to_large",
            "modalities": ["text", "image", "audio", "video", "multimodal"],
            "status": "external_optional",
            "entry": "data-juicer --config configs/cleaning.yaml",
            "strengths": ["YAML Recipe 可版本化", "多模态算子丰富", "可接 Ray / Spark 扩展"],
            "limits": ["需要单独安装运行环境", "产物需再导入本系统 ODS/DWD/RAG"],
        },
        {
            "id": "dolma",
            "name": "Dolma Toolkit",
            "best_for": "Common Crawl 类网页语料、TB 级以上预训练数据集构建",
            "scale": "very_large",
            "modalities": ["text", "web"],
            "status": "external_optional",
            "entry": "dolma pipeline ...",
            "strengths": ["极高吞吐", "适合 URL/段落级去重和语料构建", "面向大模型预训练数据"],
            "limits": ["对本系统岗位结构化清洗过重", "需要独立数据湖/对象存储流程"],
        },
        {
            "id": "text_dedup",
            "name": "TextDedup / SemHash",
            "best_for": "文本精确去重、近重复去重、语义聚类去重",
            "scale": "medium_to_large",
            "modalities": ["text"],
            "status": "external_optional",
            "entry": "text-dedup --path ... / semhash ...",
            "strengths": ["MinHash/SimHash/Exact/Bloom Filter 成熟", "可作为 Data-Juicer 后置去重层"],
            "limits": ["主要解决去重，不负责完整业务字段标准化"],
        },
    ]


def _environment_status() -> dict:
    packages = {
        "data_juicer": ["data_juicer", "datajuicer"],
        "dolma": ["dolma"],
        "text_dedup": ["text_dedup"],
        "ray": ["ray"],
        "pyspark": ["pyspark"],
    }
    status = {}
    for key, module_names in packages.items():
        status[key] = any(importlib.util.find_spec(name) is not None for name in module_names)
    return status


def _recommend_toolkit(req: CleaningPlanRequest) -> str:
    text = f"{req.objective} {req.data_type} {req.scale} {' '.join(req.modalities)}".lower()
    if any(token in text for token in ["岗位", "招聘", "job", "structured", "ods", "dwd"]):
        return "internal_job_pipeline"
    if any(token in text for token in ["image", "video", "audio", "多模态", "图片", "视频", "音频"]):
        return "data_juicer"
    if any(token in text for token in ["common crawl", "tb", "pb", "预训练", "万亿", "网页语料"]):
        return "dolma"
    if any(token in text for token in ["dedup", "去重", "重复", "聚类", "minhash", "simhash"]):
        return "text_dedup"
    if req.scale in {"large", "very_large"}:
        return "data_juicer"
    return "data_juicer" if req.data_type in {"text", "unstructured", "auto"} else "internal_job_pipeline"


def _data_juicer_yaml(req: CleaningPlanRequest) -> str:
    return f"""project_name: careerplan_cleaning
dataset_path: {req.input_path}
export_path: {req.output_path}
np: 4
process:
  - document_minhash_deduplicator:
      tokenization: space
      window_size: 5
      num_permutations: 128
  - language_id_score_filter:
      lang: zh
      min_score: 0.70
  - text_length_filter:
      min_len: 40
      max_len: 8000
  - alphanumeric_filter:
      tokenization: space
      min_ratio: 0.05
  - flagged_words_filter:
      lang: zh
      tokenization: space
  - perplexity_filter:
      lang: zh
      max_ppl: 1500
"""


def _text_dedup_toml(req: CleaningPlanRequest) -> str:
    return f"""[io]
path = "{req.input_path}"
output = "{req.output_path}"
column = "text"

[dedup]
method = "minhash"
num_perm = 128
threshold = 0.85
ngram = 5
"""


def _runner_script(req: CleaningPlanRequest, toolkit: str) -> str:
    if toolkit == "internal_job_pipeline":
        return """import httpx

BASE_URL = "http://localhost:8000"
TOKEN = "<admin-token>"

with httpx.Client(base_url=BASE_URL, headers={"Authorization": f"Bearer {TOKEN}"}) as client:
    result = client.post("/api/v1/datacollection/cleaning/run", json={}).json()
    print(result)
"""
    if toolkit == "dolma":
        return f"""# Dolma is recommended for very large web-corpus cleaning.
# Keep this as an execution note because deployment usually depends on your data lake layout.
dolma tokens \\
  --documents "{req.input_path}" \\
  --destination "{req.output_path}" \\
  --processes 32
"""
    if toolkit == "text_dedup":
        return f"""# Save the generated TOML as configs/text_dedup.toml, then run:
python -m text_dedup.minhash --config configs/text_dedup.toml

# Optional semantic follow-up:
# semhash --input "{req.output_path}" --output "{req.output_path}.semantic.jsonl"
"""
    return f"""# Save the generated YAML as configs/data_juicer_cleaning.yaml, then run:
data-juicer --config configs/data_juicer_cleaning.yaml

# For distributed execution, install Ray and run Data-Juicer with Ray-backed settings
# after validating the recipe on a small sample.
"""


def _fallback_plan(req: CleaningPlanRequest) -> dict:
    toolkit = _recommend_toolkit(req)
    yaml_config = ""
    toml_config = ""
    if toolkit == "data_juicer":
        yaml_config = _data_juicer_yaml(req)
    elif toolkit == "text_dedup":
        toml_config = _text_dedup_toml(req)
    elif toolkit == "dolma":
        toml_config = _text_dedup_toml(req)
    return {
        "recommended_toolkit": toolkit,
        "title": "Agent 生成的数据清洗方案草稿",
        "summary": f"目标：{req.objective}",
        "stages": [
            {"name": "采样审计", "owner": "管理员/清洗 Agent", "output": "样本质量报告、字段/文本问题清单"},
            {"name": "规则与算子编排", "owner": "清洗 Agent", "output": "可版本化配置文件和脚本草稿"},
            {"name": "小样本试跑", "owner": "管理员", "output": "通过率、去重率、丢弃原因分布"},
            {"name": "全量执行", "owner": "后台任务/外部计算框架", "output": "清洗产物、日志、审计报告"},
            {"name": "业务回流", "owner": "系统", "output": "ODS/DWD/RAG/向量库可消费的数据"},
        ],
        "quality_gates": [
            "保留率、去重率、语言识别命中率必须可视化",
            "所有删除/过滤操作需要记录原因码",
            "小样本人工验收后才能全量执行",
            "涉及用户数据时先做 PII 脱敏和权限隔离",
        ],
        "yaml_config": yaml_config,
        "toml_config": toml_config,
        "runner_script": _runner_script(req, toolkit),
        "next_actions": [
            "复制配置到 configs/ 并用 100-1000 条样本试跑",
            "将清洗产物导回 ODS 或直接进入知识库切片流程",
            "把成功配置沉淀为工作流或数字员工技能",
        ],
    }


async def _sample_records(db: AsyncSession, limit: int = 20) -> list[str]:
    result = await db.execute(
        select(OddsCollectedRecord).where(OddsCollectedRecord.processed == False).limit(limit)
    )
    return [(item.raw_content or "")[:500] for item in result.scalars().all()]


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
    rule = CleaningRule(**_dump_model(body))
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
    payload = body.model_dump(exclude_none=True) if hasattr(body, "model_dump") else body.dict(exclude_none=True)
    for key, value in payload.items():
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


@router.get("/toolkits")
async def cleaning_toolkits(admin: dict = Depends(require_admin)):
    return {
        "code": 200,
        "data": {
            "toolkits": _toolkits(),
            "environment": _environment_status(),
            "recommendation": "结构化岗位数据走内置管道；海量非结构化/多模态数据优先 Data-Juicer；超大网页语料用 Dolma；专项去重用 TextDedup/SemHash。",
        },
    }


@router.post("/plan")
async def draft_cleaning_plan(
    body: CleaningPlanRequest,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """Generate an editable cleaning plan, config and runner script."""
    from ...ai.llm_service import llm_service

    fallback = _fallback_plan(body)
    samples = await _sample_records(db, limit=8)
    try:
        llm_text = await llm_service.chat(
            messages=[{
                "role": "user",
                "content": (
                    "你是数据清洗 Agent 架构师。请返回一个 JSON 对象，字段包括 "
                    "recommended_toolkit,title,summary,stages,quality_gates,yaml_config,toml_config,runner_script,next_actions。"
                    "选择工具时遵循：结构化岗位数据=internal_job_pipeline；海量非结构化/多模态=Data-Juicer；"
                    "TB 级网页预训练语料=Dolma；专项去重=TextDedup/SemHash。"
                    "配置和脚本必须是草稿，可由管理员编辑后执行。不要输出 Markdown。\n"
                    f"管理员需求：{body.objective}\n"
                    f"数据类型：{body.data_type}；规模：{body.scale}；模态：{body.modalities}\n"
                    f"输入：{body.input_path}；输出：{body.output_path}；格式：{body.source_format}\n"
                    f"约束：{body.constraints}\n"
                    f"系统 ODS 样本：{samples}"
                ),
            }],
            temperature=0.2,
            source="cleaning_agent_plan",
        )
        parsed = _extract_json_object(llm_text or "")
        if isinstance(parsed, dict) and parsed.get("recommended_toolkit"):
            for key, value in fallback.items():
                parsed.setdefault(key, value)
            return {"code": 200, "message": "已生成清洗方案草稿", "data": parsed}
    except Exception as exc:  # noqa: BLE001
        fallback["summary"] += f"；AI 生成失败，已使用内置模板：{exc}"
    return {"code": 200, "message": "已生成清洗方案模板", "data": fallback}


@router.post("/ai-assist")
async def ai_cleaning_assistant(
    body: AiCleanRequest,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    from ...ai.llm_service import llm_service

    if body.action in {"design_pipeline", "plan_pipeline"}:
        req = CleaningPlanRequest(objective=body.text or "设计一条数据清洗 Pipeline")
        return await draft_cleaning_plan(req, db, admin)

    if body.action == "analyze":
        text = body.text
        if not body.records and not text:
            text = "\n".join(await _sample_records(db, limit=12))
        prompt = (
            "你是数据质量分析专家。请分析样本的数据问题，并给出可执行清洗建议。"
            "输出 JSON：patterns, risk_level, suggested_pipeline, quality_score, next_actions。\n"
            f"样本：{text[:3000] or body.records[:8]}"
        )
        reply = await llm_service.chat(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            source="cleaning_quality_analyze",
        )
        return {"code": 200, "data": {"analysis": reply}}

    if body.action == "suggest_rule":
        samples = body.records or await _sample_records(db, limit=20)
        prompt = (
            "请为本系统岗位 ODS->DWD 清洗规则表生成规则建议。"
            "只输出 JSON 数组，每项包含 name, field, rule_type, pattern, replacement, priority, description。\n"
            f"样本：{samples[:10]}"
        )
        reply = await llm_service.chat(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            source="cleaning_rule_suggest",
        )
        return {"code": 200, "data": {"suggestions": reply}}

    if body.action == "batch_clean":
        from ...services.rules_engine import batch_clean_with_rules

        result = await db.execute(
            select(OddsCollectedRecord).where(OddsCollectedRecord.processed == False).limit(100)
        )
        raw_items = result.scalars().all()
        input_records = []
        for item in raw_items:
            try:
                data = json.loads(item.raw_content) if item.raw_content.strip().startswith("{") else {"title": item.raw_content[:100]}
            except Exception:
                data = {"title": item.raw_content[:100]}
            data.setdefault("source_url", item.url or "")
            input_records.append(data)
            item.processed = True

        if not input_records:
            return {"code": 200, "data": {"message": "没有待清洗的数据", "total": 0}}
        stats = await batch_clean_with_rules(db, input_records)
        return {"code": 200, "data": {
            "message": f"清洗完成：{stats['cleaned']} 条入库，{stats['duplicates_skipped']} 条去重",
            "total": stats["total"],
            "cleaned": stats["cleaned"],
            "duplicates_skipped": stats["duplicates_skipped"],
            "errors": stats["errors"],
        }}

    prompt = (
        "你是数据清洗 Agent。请回答管理员的问题，并优先把建议落到：内置岗位管道、Data-Juicer、Dolma、TextDedup/SemHash、"
        "ODS/DWD/RAG 回流这些可执行路径。输出简短 JSON，包含 message 和 next_actions。\n"
        f"问题：{body.text}\n记录样本：{body.records[:5]}"
    )
    reply = await llm_service.chat(
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
        source="cleaning_agent_chat",
    )
    return {"code": 200, "data": {"reply": reply}}


class CleanReq(BaseModel):
    records: list[dict] = Field(default_factory=list)


@router.post("/run")
async def run_rule_cleaning(
    body: CleanReq = None,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    from ...services.rules_engine import batch_clean_with_rules, format_salary_display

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
            except Exception:
                data = {"title": item.raw_content[:100]}
            data.setdefault("source_url", item.url or "")
            input_records.append(data)
            item.processed = True

    if not input_records:
        return {"code": 200, "data": {"total": 0, "cleaned": 0, "duplicates_skipped": 0, "errors": 0, "samples": []}}

    stats = await batch_clean_with_rules(db, input_records)
    samples_result = await db.execute(select(DwdJobPost).order_by(DwdJobPost.created_at.desc()).limit(5))
    stats["samples"] = [
        {
            "title": item.title,
            "company": item.company,
            "salary_display": format_salary_display(item.salary_min, item.salary_max, "K/月"),
            "city": item.city,
            "education": item.education,
            "category": item.category,
        }
        for item in samples_result.scalars()
    ]
    return {"code": 200, "data": stats}
