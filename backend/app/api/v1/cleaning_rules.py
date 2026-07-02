"""Data cleaning APIs: rule management plus agentic cleaning plans."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.security import require_admin
from ...db.database import get_db
from ...models.models import (
    CleaningRule,
    CleaningTask,
    CollectionTask,
    DwdJobPost,
    OddsCollectedRecord,
    WorkflowDefinition,
    WorkflowRun,
)

router = APIRouter(prefix="/api/v1/datacollection/cleaning", tags=["数据清洗"])


def _job_raw_filter():
    return or_(
        OddsCollectedRecord.raw_content.like('%"company"%'),
        OddsCollectedRecord.raw_content.like('%"salary_text"%'),
        OddsCollectedRecord.raw_content.like('%"salary"%'),
        OddsCollectedRecord.raw_content.like('%"education"%'),
    )


def _manual_cleaning_task_filter():
    return CleaningTask.data_type != "crawl"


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


class CleaningWorkflowRequest(BaseModel):
    plan: dict
    status: str = "active"


class CleaningWorkflowRunRequest(BaseModel):
    query: str = ""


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


def _slugify_code(value: str) -> str:
    text = re.sub(r"[^a-zA-Z0-9]+", "_", value.strip().lower()).strip("_")
    if text:
        return text[:48]
    # 纯中文/非 ASCII 标题会被清空，此时用内容哈希兜底，避免所有这类草稿
    # 都退化成同一个固定 slug（"cleaning_workflow"）而互相覆盖，甚至撞上
    # 系统受保护工作流的 code。
    digest = hashlib.md5(value.strip().encode("utf-8")).hexdigest()[:10]
    return f"draft_{digest}"


async def _resolve_draft_workflow_code(db: AsyncSession, base_code: str) -> str:
    """Pick a code that never silently overwrites a system-protected workflow.

    Falls back to appending an incrementing/hash suffix when `base_code`
    already belongs to a `system`/`system_protected` workflow definition.
    """
    code = base_code[:80]
    suffix = 0
    while True:
        existing = await db.scalar(select(WorkflowDefinition).where(WorkflowDefinition.code == code))
        if not existing:
            return code
        definition = existing.definition if isinstance(existing.definition, dict) else {}
        if existing.workflow_type != "system" and not definition.get("system_protected"):
            return code
        suffix += 1
        digest = hashlib.md5(f"{base_code}:{suffix}".encode("utf-8")).hexdigest()[:6]
        code = f"{base_code}_{digest}"[:80]


def _workflow_code_for_plan(plan: dict) -> str:
    toolkit = str(plan.get("recommended_toolkit") or "cleaning")
    title = str(plan.get("title") or plan.get("summary") or toolkit)
    return f"clean_{toolkit}_{_slugify_code(title)}"[:80]


def _workflow_mermaid(plan: dict) -> str:
    toolkit = str(plan.get("recommended_toolkit") or "")
    execute_label = "运行内置清洗" if toolkit == "internal_job_pipeline" else "交付批处理配置"
    return (
        "flowchart LR\n"
        "  A[\"选择数据场景\"] --> B[\"抽样检查\"]\n"
        "  B --> C[\"生成清洗方案\"]\n"
        f"  C --> D[\"{execute_label}\"]\n"
        "  D --> E[\"检查清洗结果\"]\n"
        "  E --> F[\"回流岗位库/知识库\"]\n"
    )


def _workflow_definition_from_plan(plan: dict) -> dict:
    toolkit = str(plan.get("recommended_toolkit") or "data_juicer")
    executable = toolkit == "internal_job_pipeline"
    plan_snapshot = {key: value for key, value in plan.items() if key != "workflow_draft"}
    return {
        "kind": "data_cleaning",
        "execution_mode": "internal" if executable else "external_handoff",
        "recommended_toolkit": toolkit,
        "plan": plan_snapshot,
        "nodes": [
            {"id": "sample", "name": "抽样检查", "type": "service", "action": "sample_review"},
            {"id": "plan", "name": "清洗方案确认", "type": "agent", "action": "confirm_plan"},
            {
                "id": "execute",
                "name": "执行清洗" if executable else "交付配置",
                "type": "service",
                "action": "run_internal_cleaning" if executable else "handoff_external_cleaning",
            },
            {"id": "inspect", "name": "结果检查", "type": "service", "action": "inspect_result"},
            {"id": "sync", "name": "业务回流", "type": "service", "action": "business_sync"},
        ],
        "edges": [["sample", "plan"], ["plan", "execute"], ["execute", "inspect"], ["inspect", "sync"]],
        "artifacts": {
            "yaml_config": plan.get("yaml_config") or "",
            "toml_config": plan.get("toml_config") or "",
            "runner_script": plan.get("runner_script") or "",
        },
    }


def _workflow_payload(workflow: WorkflowDefinition) -> dict:
    return {
        "id": workflow.id,
        "code": workflow.code,
        "name": workflow.name,
        "workflow_type": workflow.workflow_type,
        "source": workflow.source,
        "version": workflow.version,
        "description": workflow.description,
        "trigger_modes": workflow.trigger_modes or [],
        "definition": workflow.definition or {},
        "mermaid": workflow.mermaid or "",
        "status": workflow.status,
        "created_at": workflow.created_at,
        "updated_at": workflow.updated_at,
    }


def _run_payload(run: WorkflowRun, workflow: WorkflowDefinition | None = None) -> dict:
    return {
        "id": run.id,
        "workflow_id": run.workflow_id,
        "workflow_code": workflow.code if workflow else None,
        "workflow_name": workflow.name if workflow else None,
        "status": run.status,
        "trigger_mode": run.trigger_mode,
        "input_payload": run.input_payload or {},
        "output_payload": run.output_payload or {},
        "admin_summary": run.admin_summary or {},
        "error_message": run.error_message,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "created_at": run.created_at,
    }


def _attach_workflow_draft(plan: dict) -> dict:
    toolkit = str(plan.get("recommended_toolkit") or "data_juicer")
    plan["workflow_draft"] = {
        "code": _workflow_code_for_plan(plan),
        "name": str(plan.get("title") or "数据清洗工作流")[:80],
        "workflow_type": "data_cleaning",
        "source": "agent_generated",
        "version": "0.1.0",
        "description": str(plan.get("summary") or "")[:500],
        "trigger_modes": ["admin_manual", "batch"],
        "definition": _workflow_definition_from_plan(plan),
        "mermaid": _workflow_mermaid(plan),
        "status": "active" if toolkit == "internal_job_pipeline" else "draft",
    }
    return plan


async def _ensure_internal_cleaning_workflow(db: AsyncSession) -> WorkflowDefinition:
    code = "clean_internal_job_pipeline_cleaning_workflow"
    workflow = await db.scalar(select(WorkflowDefinition).where(WorkflowDefinition.code == code))
    definition = _workflow_definition_from_plan({
        "recommended_toolkit": "internal_job_pipeline",
        "title": "结构化岗位数据清洗与标准化流水线",
        "summary": "从 ODS 原始岗位记录中抽样、标准化城市/学历/薪资/经验，去重后回流 DWD 岗位库和知识库。",
    })
    mermaid = _workflow_mermaid({"recommended_toolkit": "internal_job_pipeline"})
    if workflow:
        changed = False
        if workflow.workflow_type != "system":
            workflow.workflow_type = "system"
            changed = True
        current_definition = workflow.definition if isinstance(workflow.definition, dict) else {}
        if not current_definition.get("system_protected") or not current_definition.get("managed_by_system"):
            workflow.definition = {
                **(current_definition or definition),
                "system_protected": True,
                "managed_by_system": True,
                "system_scope": code,
            }
            changed = True
        if not workflow.mermaid:
            workflow.mermaid = mermaid
            changed = True
        if changed:
            await db.flush()
        return workflow
    workflow = WorkflowDefinition(
        code=code,
        name="结构化岗位数据清洗与标准化流水线",
        workflow_type="system",
        source="builtin",
        version="1.0.0",
        description="自动清洗 ODS 岗位记录，标准化字段、去重、入库并回流知识库。",
        trigger_modes=["collect_then_auto_clean", "admin_manual", "batch"],
        definition={**definition, "system_protected": True, "managed_by_system": True, "system_scope": code},
        mermaid=mermaid,
        status="active",
    )
    db.add(workflow)
    await db.flush()
    return workflow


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
    return _attach_workflow_draft({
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
    })


async def _sample_records(db: AsyncSession, limit: int = 20) -> list[str]:
    result = await db.execute(
        select(OddsCollectedRecord)
        .where(OddsCollectedRecord.processed == False, _job_raw_filter())
        .limit(limit)
    )
    return [(item.raw_content or "")[:500] for item in result.scalars().all()]


async def _run_internal_cleaning(db: AsyncSession) -> dict:
    from ...services.rules_engine import batch_clean_with_rules, format_salary_display

    result = await db.execute(
        select(OddsCollectedRecord)
        .where(OddsCollectedRecord.processed == False, _job_raw_filter())
        .limit(100)
    )
    raw_items = result.scalars().all()
    input_records = []
    input_samples = []
    for item in raw_items:
        data = _raw_to_job_payload(item)
        if not data:
            item.processed = True
            continue
        data["_ods_id"] = item.id
        data["_raw_preview"] = (item.raw_content or "")[:300]
        input_records.append(data)
        if len(input_samples) < 8:
            input_samples.append({
                "title": data.get("title") or item.raw_content[:80],
                "company": data.get("company") or "",
                "salary_text": data.get("salary_text") or "",
                "city": data.get("city") or "",
                "education": data.get("education") or "",
                "source_url": data.get("source_url") or "",
                "raw_preview": (item.raw_content or "")[:240],
            })
        item.processed = True

    if not input_records:
        return {"total": 0, "cleaned": 0, "duplicates_skipped": 0, "errors": 0, "input_samples": [], "samples": []}

    before_max_id = await db.scalar(select(func.max(DwdJobPost.id))) or 0
    stats = await batch_clean_with_rules(db, input_records)
    stats.pop("fingerprints", None)
    samples_result = await db.execute(
        select(DwdJobPost)
        .where(DwdJobPost.id > before_max_id)
        .order_by(DwdJobPost.id.asc())
        .limit(8)
    )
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
    stats["input_samples"] = input_samples
    return stats


async def _create_quality_task_if_needed(
    db: AsyncSession,
    stats: dict,
    *,
    title: str = "Manual cleaning quality review",
    source_id: int | None = None,
    task_id: int | None = None,
) -> None:
    gate = stats.get("quality_gate") or {}
    if gate.get("passed", True):
        return
    samples = stats.get("failed_samples") or stats.get("rejected_samples") or []
    reason = (
        f"Cleaning quality gate failed: errors {stats.get('errors', 0)}/"
        f"{stats.get('total', 0)}, rejected {stats.get('rejected_non_job', 0)}."
    )
    existing = (
        await db.execute(
            select(CleaningTask)
            .where(
                CleaningTask.status.in_(["pending", "planning"]),
                CleaningTask.data_type == "job",
                CleaningTask.reason == reason,
            )
            .order_by(desc(CleaningTask.created_at))
            .limit(1)
        )
    ).scalar_one_or_none()
    if existing:
        existing.samples = samples or existing.samples
        existing.sample_count = max(existing.sample_count or 0, len(samples))
        existing.priority = "high"
        return
    db.add(CleaningTask(
        source_id=source_id,
        task_id=task_id,
        data_type="job",
        title=title,
        reason=reason,
        status="pending",
        priority="high",
        sample_count=len(samples),
        samples=samples,
        recommended_workflow="agent_generate_cleaning_workflow",
    ))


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
            parsed = _attach_workflow_draft(parsed)
            return {"code": 200, "message": "已生成清洗方案草稿", "data": parsed}
    except Exception as exc:  # noqa: BLE001
        fallback["summary"] += f"；AI 生成失败，已使用内置模板：{exc}"
    return {"code": 200, "message": "已生成清洗方案模板", "data": fallback}


@router.post("/workflow")
async def save_cleaning_workflow(
    body: CleaningWorkflowRequest,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    plan = _attach_workflow_draft(dict(body.plan or {}))
    draft = plan["workflow_draft"]
    draft["code"] = await _resolve_draft_workflow_code(db, draft["code"])
    workflow = await db.scalar(select(WorkflowDefinition).where(WorkflowDefinition.code == draft["code"]))
    if workflow:
        workflow.name = draft["name"]
        workflow.workflow_type = "data_cleaning"
        workflow.source = "agent_generated"
        workflow.version = draft["version"]
        workflow.description = draft["description"]
        workflow.trigger_modes = draft["trigger_modes"]
        workflow.definition = draft["definition"]
        workflow.mermaid = draft["mermaid"]
        workflow.status = body.status or draft["status"]
        workflow.updated_at = datetime.now(timezone.utc)
        message = "清洗工作流已更新"
    else:
        workflow = WorkflowDefinition(
            code=draft["code"],
            name=draft["name"],
            workflow_type="data_cleaning",
            source="agent_generated",
            version=draft["version"],
            description=draft["description"],
            trigger_modes=draft["trigger_modes"],
            definition=draft["definition"],
            mermaid=draft["mermaid"],
            status=body.status or draft["status"],
        )
        db.add(workflow)
        message = "清洗工作流已保存"
    await db.commit()
    await db.refresh(workflow)
    return {"code": 200, "message": message, "data": _workflow_payload(workflow)}


@router.get("/workflow/runs")
async def list_cleaning_workflow_runs(
    limit: int = 20,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    await _ensure_internal_cleaning_workflow(db)
    await db.commit()
    rows = (
        await db.execute(
            select(WorkflowRun, WorkflowDefinition)
            .join(WorkflowDefinition, WorkflowDefinition.id == WorkflowRun.workflow_id)
            .where(WorkflowDefinition.workflow_type == "data_cleaning")
            .order_by(desc(WorkflowRun.created_at))
            .limit(limit)
        )
    ).all()
    return {"code": 200, "data": [_run_payload(run, workflow) for run, workflow in rows]}


@router.get("/workflow/status")
async def cleaning_workflow_status(
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    await _ensure_internal_cleaning_workflow(db)
    await db.commit()
    pending_raw = await db.scalar(
        select(func.count(OddsCollectedRecord.id))
        .where(OddsCollectedRecord.processed == False, _job_raw_filter())
    ) or 0
    pending_tasks = await db.scalar(
        select(func.count(CleaningTask.id)).where(
            CleaningTask.status.in_(["pending", "planning"]),
            _manual_cleaning_task_filter(),
        )
    ) or 0
    active_cutoff = datetime.now(timezone.utc) - timedelta(minutes=30)
    running_runs = (
        await db.execute(
            select(WorkflowRun, WorkflowDefinition)
            .join(WorkflowDefinition, WorkflowDefinition.id == WorkflowRun.workflow_id)
            .where(
                WorkflowDefinition.workflow_type == "data_cleaning",
                WorkflowRun.status == "running",
                WorkflowRun.created_at >= active_cutoff,
            )
            .order_by(desc(WorkflowRun.created_at))
            .limit(5)
        )
    ).all()
    stale_running = await db.scalar(
        select(func.count(WorkflowRun.id))
        .join(WorkflowDefinition, WorkflowDefinition.id == WorkflowRun.workflow_id)
        .where(
            WorkflowDefinition.workflow_type == "data_cleaning",
            WorkflowRun.status == "running",
            WorkflowRun.created_at < active_cutoff,
        )
    ) or 0
    workflows = (
        await db.execute(
            select(WorkflowDefinition)
            .where(WorkflowDefinition.workflow_type == "data_cleaning")
            .order_by(desc(WorkflowDefinition.updated_at), desc(WorkflowDefinition.created_at))
        )
    ).scalars().all()
    recent_tasks = (
        await db.execute(select(CollectionTask).order_by(desc(CollectionTask.created_at)).limit(6))
    ).scalars().all()
    last_success = await db.scalar(
        select(func.count(WorkflowRun.id))
        .join(WorkflowDefinition, WorkflowDefinition.id == WorkflowRun.workflow_id)
        .where(
            WorkflowDefinition.workflow_type == "data_cleaning",
            WorkflowRun.status == "success",
        )
    ) or 0
    return {
        "code": 200,
        "data": {
            "pending_raw": pending_raw,
            "pending_tasks": pending_tasks,
            "running_count": len(running_runs),
            "stale_running_count": stale_running,
            "success_runs": last_success,
            "workflows": [_workflow_payload(item) for item in workflows],
            "running": [_run_payload(run, workflow) for run, workflow in running_runs],
            "recent_collection_tasks": [
                {
                    "id": task.id,
                    "status": task.status,
                    "records_found": task.records_found or 0,
                    "records_inserted": task.records_inserted or 0,
                    "started_at": task.started_at,
                    "finished_at": task.finished_at,
                    "created_at": task.created_at,
                }
                for task in recent_tasks
            ],
            "policy": {
                "mode": "collect_then_auto_clean",
                "quality_gate": "错误率/重复率异常时进入清洗页复核，不应直接放大入库。",
            },
        },
    }


@router.post("/workflow/{code}/run")
async def run_cleaning_workflow(
    code: str,
    body: CleaningWorkflowRunRequest = None,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    await _ensure_internal_cleaning_workflow(db)
    await db.commit()
    workflow = await db.scalar(select(WorkflowDefinition).where(WorkflowDefinition.code == code))
    if not workflow or workflow.workflow_type != "data_cleaning":
        raise HTTPException(status_code=404, detail="清洗工作流不存在")
    if workflow.status not in {"active", "draft"}:
        return {"code": 400, "message": "清洗工作流已停用"}

    user_id = None
    try:
        user_id = int(admin.get("sub") or admin.get("id") or 0) or None
    except Exception:
        user_id = None
    run = WorkflowRun(
        workflow_id=workflow.id,
        user_id=user_id,
        trigger_mode="admin_manual",
        input_payload={"query": (body.query if body else "") or workflow.description, "workflow_code": code},
        status="running",
        started_at=datetime.now(timezone.utc),
    )
    db.add(run)
    await db.flush()

    workflow_code = workflow.code
    definition = workflow.definition or {}
    mode = definition.get("execution_mode")
    plan = definition.get("plan") if isinstance(definition.get("plan"), dict) else {}
    try:
        if mode == "internal":
            result = await _run_internal_cleaning(db)
            await _create_quality_task_if_needed(db, result, title=f"{workflow.name} quality review")
            output = {
                "execution_mode": "internal",
                "message": "已运行内置岗位清洗管道",
                "result": result,
                "input_samples": result.get("input_samples", []),
                "samples": result.get("samples", []),
            }
            summary = {
                "workflow_code": workflow_code,
                "execution_mode": "internal",
                "total": result.get("total", 0),
                "cleaned": result.get("cleaned", 0),
                "duplicates_skipped": result.get("duplicates_skipped", 0),
                "errors": result.get("errors", 0),
            }
        else:
            artifacts = definition.get("artifacts") or {}
            output = {
                "execution_mode": "external_handoff",
                "message": "该方案已保存为交付型清洗工作流，需要在外部批处理环境执行配置/脚本后再导回系统。",
                "recommended_toolkit": plan.get("recommended_toolkit"),
                "artifacts": artifacts,
                "next_actions": plan.get("next_actions") or [],
            }
            summary = {
                "workflow_code": workflow_code,
                "execution_mode": "external_handoff",
                "total": 0,
                "cleaned": 0,
                "duplicates_skipped": 0,
                "errors": 0,
            }
        run.status = "success"
        run.output_payload = output
        run.admin_summary = summary
        run.finished_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(run)
        return {"code": 200, "message": "清洗工作流运行记录已生成", "data": _run_payload(run, workflow)}
    except Exception as exc:
        await db.rollback()
        run.status = "failed"
        run.error_message = str(exc)[:1000]
        run.admin_summary = {"workflow_code": workflow_code, "execution_mode": mode or "unknown"}
        run.finished_at = datetime.now(timezone.utc)
        db.add(run)
        await db.commit()
        return {"code": 500, "message": "清洗工作流运行失败", "data": _run_payload(run, workflow)}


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
            data["_ods_id"] = item.id
            data["_raw_preview"] = (item.raw_content or "")[:300]
            input_records.append(data)
            item.processed = True

        if not input_records:
            return {"code": 200, "data": {"message": "没有待清洗的数据", "total": 0}}
        stats = await batch_clean_with_rules(db, input_records)
        await _create_quality_task_if_needed(db, stats)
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


class CleaningTaskUpdate(BaseModel):
    status: str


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
            data["_ods_id"] = item.id
            data["_raw_preview"] = (item.raw_content or "")[:300]
            input_records.append(data)
            item.processed = True

    if not input_records:
        return {"code": 200, "data": {"total": 0, "cleaned": 0, "duplicates_skipped": 0, "errors": 0, "samples": []}}

    stats = await batch_clean_with_rules(db, input_records)
    await _create_quality_task_if_needed(db, stats)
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


@router.get("/tasks")
async def list_cleaning_tasks(
    status: str = "open",
    limit: int = 20,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    query = (
        select(CleaningTask)
        .where(_manual_cleaning_task_filter())
        .order_by(desc(CleaningTask.created_at))
        .limit(min(max(limit, 1), 100))
    )
    if status == "open":
        query = query.where(CleaningTask.status.in_(["pending", "planning"]))
    elif status != "all":
        query = query.where(CleaningTask.status == status)
    items = (await db.execute(query)).scalars().all()
    return {
        "code": 200,
        "data": [
            {
                "id": item.id,
                "source_id": item.source_id,
                "task_id": item.task_id,
                "data_type": item.data_type,
                "title": item.title,
                "reason": item.reason,
                "status": item.status,
                "priority": item.priority,
                "sample_count": item.sample_count or 0,
                "samples": item.samples or [],
                "recommended_workflow": item.recommended_workflow,
                "created_at": item.created_at,
                "updated_at": item.updated_at,
            }
            for item in items
        ],
    }


@router.put("/tasks/{task_id}")
async def update_cleaning_task(
    task_id: int,
    body: CleaningTaskUpdate,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    item = await db.get(CleaningTask, task_id)
    if not item:
        raise HTTPException(status_code=404, detail="清洗任务不存在")
    if body.status not in {"pending", "planning", "resolved", "ignored"}:
        raise HTTPException(status_code=400, detail="状态不支持")
    item.status = body.status
    await db.commit()
    return {"code": 200, "message": "已更新", "data": {"id": item.id, "status": item.status}}
