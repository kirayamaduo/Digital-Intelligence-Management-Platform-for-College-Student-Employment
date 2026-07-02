"""Workflow registry and execution services."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..ai.llm_service import llm_service
from ..models.models import (
    Agent,
    ChatMessage,
    DwdJobPost,
    Resume,
    SystemSetting,
    User,
    WorkflowDefinition,
    WorkflowRun,
)
from .knowledge_index_service import search_knowledge
from .notification_service import notify
from .user_event_service import process_user_events, record_user_event


# 通用节点执行器（run_configured_workflow）里已经接入真实逻辑的 action 全集，
# 供创建/更新工作流时做前置校验用：不在这个集合里的 action（noop 除外）意味着
# 试运行时会被标记为「未接入真实逻辑」，应该在保存草稿阶段就提示管理员，而不是等
# 点了试运行才发现。manual 类型节点即使没有专属 action 也会被识别为人工审核环节，
# 不算「未接入」。
SUPPORTED_WORKFLOW_ACTIONS = frozenset({
    "trigger", "llm", "output", "noop",
    "load_resume", "load_persona", "load_target_job", "process_persona",
    "persona_ingest", "persona_route", "persona_extract_chat", "persona_extract_search",
    "persona_extract_resume", "persona_normalize", "persona_merge", "persona_sync",
    "rag_search", "match_jobs", "intent_classify",
    "optimize_resume", "save_resume_feedback",
    "record_event", "notify_user", "admin_observe",
    "risk_control", "moderation_rule_scan", "classify_risk", "create_moderation_record", "admin_review",
    "chunk_knowledge", "embed_chunks", "save_vectors", "mark_retry",
    "match_cleaning_rule", "clean_record", "quality_gate", "save_cleaned_record",
    "index_knowledge", "create_cleaning_task",
    "probe_network", "classify_network", "generate_recipe", "validate_recipe_step", "persist_recipe",
    # Agent 生成的数据清洗方案（cleaning_rules.py 动态生成的 workflow_draft）
    "sample_review", "confirm_plan", "run_internal_cleaning", "handoff_external_cleaning",
    "inspect_result", "business_sync",
})

AGENT_TRIGGER_MODES = frozenset({"agent_panel", "chat_mention"})


def unimplemented_workflow_actions(definition: dict[str, Any] | None) -> list[dict[str, str]]:
    """返回 definition.nodes 里 action 不在 SUPPORTED_WORKFLOW_ACTIONS 里的节点清单
    （manual 类型节点视为按设计的人工环节，不计入）。用于创建/更新工作流时提前提示。"""
    nodes = definition.get("nodes") if isinstance(definition, dict) else []
    if not isinstance(nodes, list):
        return []
    gaps = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        if str(node.get("type") or "").strip().lower() == "manual":
            continue
        action = _node_action(node)
        if action not in SUPPORTED_WORKFLOW_ACTIONS:
            gaps.append({"id": str(node.get("id") or ""), "name": str(node.get("name") or ""), "action": action})
    return gaps


POLICY_JOB_WORKFLOW_CODE = "policy_job_recommend_coze_v1"
PERSONA_WORKFLOW_CODE = "career_persona_matrix_v1"
RESUME_OPTIMIZATION_WORKFLOW_CODE = "resume_optimization_workflow_v1"
ANTI_CRAWL_WORKFLOW_CODE = "anti_crawl_recipe_generation_v1"
CLEANING_PIPELINE_WORKFLOW_CODE = "clean_internal_job_pipeline_cleaning_workflow"
KNOWLEDGE_VECTORIZATION_WORKFLOW_CODE = "knowledge_vectorization_loop_v1"
CONTENT_MODERATION_WORKFLOW_CODE = "content_moderation_workflow_v1"

ANTI_CRAWL_MERMAID = """flowchart TD
  A["新增/重新检测数据源"] --> B["直连探测(必要时自动走代理)"]
  B -->|TCP连接失败| C["标记网络不可达<br/>提示配置代理，不生成脚本"]
  B -->|检测到登录墙| D["硬拒绝创建"]
  B -->|检测到验证码/风控标记| E["AI 分析响应生成抓取配方<br/>(Header/Cookie/是否需浏览器渲染)"]
  E --> F["用配方重新探测验证效果"]
  F --> G["保存配方到数据源配置<br/>记录本次工作流运行"]
  B -->|页面正常| H["直接放行"]
"""

ANTI_CRAWL_DEFINITION = {
    "system_scope": ANTI_CRAWL_WORKFLOW_CODE,
    "nodes": [
        {"id": "probe", "name": "直连/代理探测", "type": "service", "action": "probe_network"},
        {"id": "classify", "name": "分类：登录墙/反爬/网络不可达/正常", "type": "rule", "action": "classify_network"},
        {"id": "llm_recipe", "name": "AI 生成抓取配方", "type": "llm", "action": "generate_recipe"},
        {"id": "validate", "name": "配方验证", "type": "service", "action": "validate_recipe_step"},
        {"id": "persist", "name": "保存配方 + 运行记录", "type": "service", "action": "persist_recipe"},
    ],
    "edges": [["probe", "classify"], ["classify", "llm_recipe"], ["llm_recipe", "validate"], ["validate", "persist"]],
    "notes": (
        "由 backend/app/services/anti_crawl_service.py 的真实探测/配方/验证函数执行。"
        "新增数据源/重新检测时走 datacollection.py 的完整闭环；在工作流管理界面点「试运行」时，"
        "通用节点执行器会调用同一批函数对 input.url（默认取一个近期网络不可达的数据源，没有则用示例地址）"
        "做一次真实探测，只有分类结果为 anti_bot 时才会真正调用 AI 生成配方并验证；"
        "写回具体数据源配置需显式传 input.source_id + input.persist=true，避免误改生产配置。"
        "只生成受限字段的抓取配方（Header/Cookie/是否需浏览器/等待选择器），不生成可执行代码；"
        "对登录墙站点直接拒绝创建，对验证码/强风控站点如实报告是否可绕过。"
    ),
}

POLICY_JOB_MERMAID = """flowchart LR
  A["触发入口<br/>群聊 mention / 数字员工 / 管理端"] --> B["意图识别"]
  B --> C["读取当前用户画像"]
  C --> D["RAG 检索政策与岗位知识"]
  D --> E["匹配评分"]
  E --> F["生成建议"]
  F --> G["风险控制"]
  G --> H["事件沉淀"]
  H --> I["画像更新"]
  I --> J["管理端观测"]
"""

POLICY_JOB_DEFINITION = {
    "imported_from": "coze_project_20260629_174351",
    "nodes": [
        {"id": "intent_classifier", "name": "意图识别", "type": "llm", "action": "intent_classify"},
        {"id": "persona_loader", "name": "读取当前用户画像", "type": "service", "action": "load_persona"},
        {"id": "rag_retriever", "name": "RAG 检索", "type": "service", "action": "rag_search"},
        {"id": "match_scorer", "name": "匹配评分", "type": "service", "action": "match_jobs"},
        {"id": "recommendation_generator", "name": "生成建议", "type": "llm", "action": "llm"},
        {"id": "risk_controller", "name": "风险控制", "type": "rule", "action": "risk_control"},
        {"id": "event_sinker", "name": "事件沉淀", "type": "service", "action": "record_event"},
        {"id": "persona_updater", "name": "画像更新", "type": "workflow", "action": "process_persona"},
        {"id": "admin_observer", "name": "管理端观测", "type": "service", "action": "admin_observe"},
    ],
    "edges": [
        ["intent_classifier", "persona_loader"],
        ["persona_loader", "rag_retriever"],
        ["rag_retriever", "match_scorer"],
        ["match_scorer", "recommendation_generator"],
        ["recommendation_generator", "risk_controller"],
        ["risk_controller", "event_sinker"],
        ["event_sinker", "persona_updater"],
        ["persona_updater", "admin_observer"],
    ],
    "input_schema": {
        "user_id": "int",
        "query": "string",
        "trigger_mode": "chat_mention | agent_panel | admin_manual | batch",
        "room_id": "int?",
    },
    "output_schema": {
        "natural_language_advice": "string",
        "structured_recommendations": "object",
        "matched_policies": "array",
        "recommended_jobs": "array",
        "skill_gaps": "array",
        "evidence_sources": "array",
        "confidence": "high | medium | low",
        "admin_summary": "object",
    },
}

PERSONA_MATRIX_MERMAID = """flowchart LR
  A["业务事件<br/>聊天 / 搜索 / 简历 / 行为"] --> B["事件清洗与去噪"]
  B --> C["多源画像抽取"]
  C --> D["标签矩阵归一"]
  D --> E["画像置信合并"]
  E --> F["写回用户画像"]
  F --> G["业务侧可见"]
  G --> H["推荐与工作流可调用"]
"""

PERSONA_MATRIX_DEFINITION = {
    "system_protected": True,
    "system_scope": "persona_event_processing",
    "nodes": [
        {"id": "event_ingestion", "name": "业务事件采集", "type": "service", "action": "persona_ingest"},
        {"id": "noise_filter", "name": "事件清洗与去噪", "type": "rule", "action": "persona_route"},
        {"id": "chat_parser", "name": "聊天意图抽取", "type": "llm", "action": "persona_extract_chat"},
        {"id": "search_parser", "name": "搜索偏好抽取", "type": "llm", "action": "persona_extract_search"},
        {"id": "resume_parser", "name": "简历能力抽取", "type": "llm", "action": "persona_extract_resume"},
        {"id": "matrix_normalizer", "name": "标签矩阵归一", "type": "service", "action": "persona_normalize"},
        {"id": "persona_merger", "name": "画像置信合并", "type": "workflow", "action": "persona_merge"},
        {"id": "business_sync", "name": "业务侧可见", "type": "service", "action": "persona_sync"},
    ],
    "edges": [
        ["event_ingestion", "noise_filter"],
        ["noise_filter", "chat_parser"],
        ["noise_filter", "search_parser"],
        ["noise_filter", "resume_parser"],
        ["chat_parser", "matrix_normalizer"],
        ["search_parser", "matrix_normalizer"],
        ["resume_parser", "matrix_normalizer"],
        ["matrix_normalizer", "persona_merger"],
        ["persona_merger", "business_sync"],
    ],
    "input_schema": {
        "user_id": "int",
        "event_type": "chat | query | resume | behavior | workflow",
        "content": "string",
        "metadata": "object",
    },
    "output_schema": {
        "profile": "object",
        "tag_matrix": "array",
        "evidence": "array",
        "confidence": "float",
        "updated_fields": "array",
    },
}

CLEANING_PIPELINE_MERMAID = """flowchart LR
  A["采集完成/待清洗 ODS"] --> B["规则匹配与场景分流"]
  B --> C["字段标准化<br/>城市/学历/薪资/经验"]
  C --> D["质量门禁<br/>完整性/岗位有效性/重复检测"]
  D -->|通过| E["写入 DWD 岗位库"]
  E --> F["回流知识库与向量索引"]
  D -->|未通过| G["进入清洗任务<br/>人工 + AI 制定新策略"]
  G --> B
"""

CLEANING_PIPELINE_DEFINITION = {
    "system_protected": True,
    "managed_by_system": True,
    "system_scope": CLEANING_PIPELINE_WORKFLOW_CODE,
    "business_entry": "/cleaning",
    "nodes": [
        {"id": "ods", "name": "采集完成/待清洗 ODS", "type": "trigger", "action": "trigger"},
        {"id": "route", "name": "规则匹配与场景分流", "type": "rule", "action": "match_cleaning_rule"},
        {"id": "normalize", "name": "字段标准化", "type": "service", "action": "clean_record"},
        {"id": "quality_gate", "name": "质量门禁", "type": "rule", "action": "quality_gate"},
        {"id": "write_dwd", "name": "写入 DWD 岗位库", "type": "service", "action": "save_cleaned_record"},
        {"id": "index", "name": "知识库与向量索引", "type": "service", "action": "index_knowledge"},
        {"id": "review", "name": "进入清洗任务", "type": "service", "action": "create_cleaning_task"},
    ],
    "edges": [
        ["ods", "route"],
        ["route", "normalize"],
        ["normalize", "quality_gate"],
        ["quality_gate", "write_dwd"],
        ["write_dwd", "index"],
        ["quality_gate", "review"],
        ["review", "route"],
    ],
    "input_schema": {
        "source_id": "int?",
        "task_id": "int?",
        "raw_record_ids": "array<int>",
    },
    "output_schema": {
        "cleaned": "int",
        "duplicates_skipped": "int",
        "failed": "int",
        "review_task_ids": "array<int>",
    },
}

KNOWLEDGE_VECTORIZATION_MERMAID = """flowchart LR
  A["岗位/政策/清洗后知识进入知识库"] --> B["切片与结构化元数据"]
  B --> C["向量化<br/>语义模型优先/哈希兜底"]
  C --> D["写入知识向量表"]
  D --> E["RAG 检索可用"]
  E --> F["工作流/数字员工/搜索问答消费"]
  C -->|失败| G["记录待重试状态"]
  G --> C
"""

KNOWLEDGE_VECTORIZATION_DEFINITION = {
    "system_protected": True,
    "managed_by_system": True,
    "system_scope": KNOWLEDGE_VECTORIZATION_WORKFLOW_CODE,
    "business_entry": "/knowledge",
    "nodes": [
        {"id": "ingest", "name": "知识入库事件", "type": "trigger", "action": "trigger"},
        {"id": "chunk", "name": "切片与元数据", "type": "service", "action": "chunk_knowledge"},
        {"id": "embed", "name": "向量化", "type": "service", "action": "embed_chunks"},
        {"id": "persist", "name": "写入知识向量表", "type": "service", "action": "save_vectors"},
        {"id": "rag", "name": "RAG 检索可用", "type": "service", "action": "rag_search"},
        {"id": "retry", "name": "失败重试队列", "type": "service", "action": "mark_retry"},
    ],
    "edges": [
        ["ingest", "chunk"],
        ["chunk", "embed"],
        ["embed", "persist"],
        ["persist", "rag"],
        ["rag", "retry"],
        ["retry", "embed"],
    ],
    "input_schema": {
        "source_type": "job | article | ods | user_event",
        "source_ids": "array<int|string>",
    },
    "output_schema": {
        "chunks": "int",
        "vectors": "int",
        "failed": "int",
        "backend": "string",
    },
}

CONTENT_MODERATION_MERMAID = """flowchart LR
  A["用户内容输入<br/>群聊/私聊/评论/资料"] --> B["规则预检<br/>联系方式/诈骗/违规词"]
  B --> C["风险分级"]
  C -->|normal| D["正常流转"]
  C -->|low/medium/high| E["写入审核记录"]
  E --> F["管理员审核处理"]
  F --> G["通知用户/禁言/封禁/忽略"]
  E --> H["工作流运行留痕"]
"""

CONTENT_MODERATION_DEFINITION = {
    "system_protected": True,
    "managed_by_system": True,
    "system_scope": CONTENT_MODERATION_WORKFLOW_CODE,
    "business_entry": "/moderation",
    "nodes": [
        {"id": "input", "name": "用户内容输入", "type": "trigger", "action": "trigger"},
        {"id": "rules", "name": "规则预检", "type": "rule", "action": "moderation_rule_scan"},
        {"id": "classify", "name": "风险分级", "type": "rule", "action": "classify_risk"},
        {"id": "record", "name": "写入审核记录", "type": "service", "action": "create_moderation_record"},
        {"id": "review", "name": "管理员审核处理", "type": "manual", "action": "admin_review"},
        {"id": "notify", "name": "通知与处置", "type": "service", "action": "notify_user"},
    ],
    "edges": [
        ["input", "rules"],
        ["rules", "classify"],
        ["classify", "record"],
        ["record", "review"],
        ["review", "notify"],
    ],
    "input_schema": {
        "source": "chat | agent | profile | crawl_request | comment",
        "content": "string",
        "user_id": "int?",
    },
    "output_schema": {
        "risk_level": "normal | low | medium | high",
        "risk_category": "string",
        "matched_rules": "array<string>",
        "moderation_record_id": "int?",
    },
}

DEFAULT_WORKFLOW_SPECS = [
    {
        "code": POLICY_JOB_WORKFLOW_CODE,
        "name": "政策匹配与岗位推荐闭环",
        "workflow_type": "integration",
        "source": "coze",
        "version": "1.0.0",
        "description": "从当前用户画像和问题出发，检索政策、岗位知识库，生成岗位与政策建议，并把交互沉淀回画像事件。",
        "trigger_modes": ["chat_mention", "agent_panel", "admin_manual", "batch"],
        "definition": POLICY_JOB_DEFINITION,
        "mermaid": POLICY_JOB_MERMAID,
        "status": "active",
    },
    {
        "code": PERSONA_WORKFLOW_CODE,
        "name": "用户画像标签矩阵闭环",
        "workflow_type": "system",
        "source": "builtin",
        "version": "1.0.0",
        "description": "消费用户聊天、搜索、简历和行为事件，抽取标签矩阵，合并置信度后写回用户画像，并供推荐和工作流调用。",
        "trigger_modes": ["event_sink", "batch", "admin_manual"],
        "definition": PERSONA_MATRIX_DEFINITION,
        "mermaid": PERSONA_MATRIX_MERMAID,
        "status": "active",
    },
    {
        "code": ANTI_CRAWL_WORKFLOW_CODE,
        "name": "数据源 AI 反反爬脚本生成",
        "workflow_type": "system",
        "source": "builtin",
        "version": "1.0.0",
        "description": (
            "新增数据源或已失效数据源重新检测时自动触发：探测目标站点 -> 区分网络层屏蔽/登录墙/应用层反爬 -> "
            "对反爬站点用 AI 生成受限字段的抓取配方并验证效果 -> 登录墙站点直接拒绝创建。"
        ),
        "trigger_modes": ["admin_manual", "batch"],
        "definition": ANTI_CRAWL_DEFINITION,
        "mermaid": ANTI_CRAWL_MERMAID,
        "status": "active",
    },
    {
        "code": CLEANING_PIPELINE_WORKFLOW_CODE,
        "name": "结构化岗位数据清洗与标准化流水线",
        "workflow_type": "system",
        "source": "builtin",
        "version": "1.0.0",
        "description": "自动清洗 ODS 岗位记录，完成字段标准化、去重、质量门禁、DWD 入库，并把无法自动清洗的数据转入清洗任务。",
        "trigger_modes": ["collect_then_auto_clean", "admin_manual", "batch"],
        "definition": CLEANING_PIPELINE_DEFINITION,
        "mermaid": CLEANING_PIPELINE_MERMAID,
        "status": "active",
    },
    {
        "code": KNOWLEDGE_VECTORIZATION_WORKFLOW_CODE,
        "name": "知识库切片与向量化闭环",
        "workflow_type": "system",
        "source": "builtin",
        "version": "1.0.0",
        "description": "把岗位、政策、清洗后知识与画像事件切片并向量化，写入知识向量表，供 RAG、搜索、数字员工和业务工作流统一消费。",
        "trigger_modes": ["data_ingested", "admin_manual", "batch"],
        "definition": KNOWLEDGE_VECTORIZATION_DEFINITION,
        "mermaid": KNOWLEDGE_VECTORIZATION_MERMAID,
        "status": "active",
    },
    {
        "code": CONTENT_MODERATION_WORKFLOW_CODE,
        "name": "内容安全审核闭环",
        "workflow_type": "system",
        "source": "builtin",
        "version": "1.0.0",
        "description": "对群聊、私聊、资料、评论和后续用户输入统一做规则预检、风险分级、审核记录入库、管理员处置与用户通知。",
        "trigger_modes": ["chat_message", "user_content", "agent_panel", "admin_manual"],
        "definition": CONTENT_MODERATION_DEFINITION,
        "mermaid": CONTENT_MODERATION_MERMAID,
        "status": "active",
    },
]

AI_BUSINESS_WORKFLOW_SPECS = {
    RESUME_OPTIMIZATION_WORKFLOW_CODE: {
        "name": "简历优化顾问闭环",
        "workflow_type": "system",
        "description": "复用用户画像、RAG 知识库和真实岗位上下文，为用户简历生成优化建议，并沉淀画像事件与工作流运行记录。",
    },
    "interview_coaching_workflow_v1": {
        "name": "模拟面试辅导闭环",
        "workflow_type": "system",
        "description": "复用岗位上下文、用户画像和知识库证据生成模拟面试问题与复盘报告，并沉淀行为事件。",
    },
    "career_assessment_workflow_v1": {
        "name": "职业测评解读闭环",
        "workflow_type": "system",
        "description": "复用职业画像、岗位分布和知识库资料解读测评结果，形成后续推荐与画像事件。",
    },
    "career_copilot_workflow_v1": {
        "name": "求职 Copilot 规划闭环",
        "workflow_type": "system",
        "description": "复用画像、投递、简历、面试和 RAG 证据生成求职行动计划，并记录可审计工作流运行。",
    },
}


RESUME_OPTIMIZATION_DEFINITION = {
    "managed_by_system": True,
    "business_entry": "/resume",
    "nodes": [
        {"id": "event", "name": "用户发起简历优化", "type": "trigger", "action": "trigger"},
        {"id": "resume", "name": "读取用户简历", "type": "service", "action": "load_resume"},
        {"id": "persona", "name": "读取用户画像", "type": "service", "action": "load_persona"},
        {"id": "job", "name": "读取目标岗位", "type": "service", "action": "load_target_job"},
        {
            "id": "rag",
            "name": "检索岗位与政策知识库",
            "type": "service",
            "action": "rag_search",
            "top_k": 4,
            "source_types": ["job", "article", "ods", "user_event"],
        },
        {"id": "advisor", "name": "AI 简历顾问评分", "type": "llm", "action": "optimize_resume"},
        {"id": "writeback", "name": "写回简历优化结果", "type": "service", "action": "save_resume_feedback"},
        {"id": "event_sink", "name": "沉淀画像事件", "type": "service", "action": "record_event", "event_type": "resume_upload"},
        {"id": "persona_update", "name": "触发画像更新", "type": "workflow", "action": "process_persona"},
        {"id": "output", "name": "返回优化建议", "type": "output", "action": "output"},
    ],
    "edges": [
        ["event", "resume"],
        ["resume", "persona"],
        ["persona", "job"],
        ["job", "rag"],
        ["rag", "advisor"],
        ["advisor", "writeback"],
        ["writeback", "event_sink"],
        ["event_sink", "persona_update"],
        ["persona_update", "output"],
    ],
}

RESUME_OPTIMIZATION_MERMAID = """flowchart LR
  A["用户发起简历优化"] --> B["读取用户简历"]
  B --> C["读取用户画像"]
  C --> D["读取目标岗位"]
  D --> E["RAG 检索"]
  E --> F["AI 简历顾问评分"]
  F --> G["写回简历结果"]
  G --> H["沉淀画像事件"]
  H --> I["画像更新"]
  I --> J["返回建议"]
"""


def workflow_is_system_protected(workflow: WorkflowDefinition) -> bool:
    definition = workflow.definition if isinstance(workflow.definition, dict) else {}
    return bool(
        workflow.workflow_type == "system"
        or definition.get("system_protected")
        or definition.get("managed_by_system")
    )


def _definition_has_action(definition: dict[str, Any] | None, action: str) -> bool:
    nodes = definition.get("nodes") if isinstance(definition, dict) else []
    return any(isinstance(node, dict) and node.get("action") == action for node in nodes or [])


def _workflow_to_dict(workflow: WorkflowDefinition, workflow_agents: list[dict[str, Any]] | None = None) -> dict[str, Any]:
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
        "is_system": workflow.workflow_type == "system" or workflow_is_system_protected(workflow),
        "protected": workflow_is_system_protected(workflow),
        "workflow_agents": workflow_agents or [],
        "created_at": workflow.created_at,
        "updated_at": workflow.updated_at,
    }


def _run_to_dict(run: WorkflowRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "workflow_id": run.workflow_id,
        "user_id": run.user_id,
        "trigger_mode": run.trigger_mode,
        "room_id": run.room_id,
        "status": run.status,
        "input_payload": run.input_payload or {},
        "output_payload": run.output_payload or {},
        "admin_summary": run.admin_summary or {},
        "error_message": run.error_message,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "created_at": run.created_at,
    }


async def ensure_default_workflows(session_factory: async_sessionmaker[AsyncSession]) -> int:
    async with session_factory() as db:
        system_business_specs = []
        for code, spec in AI_BUSINESS_WORKFLOW_SPECS.items():
            definition = {
                "managed_by_system": True,
                "system_protected": True,
                "system_scope": code,
                "nodes": [
                    {"id": "event", "name": "业务触发", "type": "trigger", "action": "trigger"},
                    {"id": "persona", "name": "读取用户画像", "type": "service", "action": "load_persona"},
                    {"id": "rag", "name": "检索知识库", "type": "service", "action": "rag_search"},
                    {"id": "ai", "name": "AI 业务处理", "type": "llm", "action": "llm"},
                    {"id": "sink", "name": "事件沉淀", "type": "service", "action": "record_event"},
                ],
                "edges": [["event", "persona"], ["persona", "rag"], ["rag", "ai"], ["ai", "sink"]],
            }
            mermaid = (
                'flowchart LR\n'
                '  A["用户业务动作"] --> B["读取画像"]\n'
                '  B --> C["RAG 检索"]\n'
                '  C --> D["AI 处理"]\n'
                '  D --> E["事件沉淀"]\n'
                '  E --> F["管理员可观测"]'
            )
            if code == RESUME_OPTIMIZATION_WORKFLOW_CODE:
                definition = {**RESUME_OPTIMIZATION_DEFINITION, "system_protected": True, "managed_by_system": True}
                mermaid = RESUME_OPTIMIZATION_MERMAID
            system_business_specs.append({
                "code": code,
                "name": spec["name"],
                "workflow_type": spec["workflow_type"],
                "source": "builtin",
                "version": "1.0.0",
                "description": spec["description"],
                "trigger_modes": ["user_action", "agent_panel", "admin_manual"],
                "definition": definition,
                "mermaid": mermaid,
                "status": "active",
            })

        specs = [*DEFAULT_WORKFLOW_SPECS, *system_business_specs]
        codes = [item["code"] for item in specs]
        rows = (
            await db.execute(select(WorkflowDefinition).where(WorkflowDefinition.code.in_(codes)))
        ).scalars().all()
        existing_by_code = {row.code: row for row in rows}
        changed = 0
        for spec in specs:
            existing = existing_by_code.get(spec["code"])
            if existing:
                if spec["workflow_type"] == "system":
                    spec_definition = spec.get("definition") if isinstance(spec.get("definition"), dict) else {}
                    existing.workflow_type = "system"
                    existing.name = spec.get("name") or existing.name
                    existing.source = spec.get("source") or existing.source or "builtin"
                    existing.version = spec.get("version") or existing.version or "1.0.0"
                    existing.description = spec.get("description") or existing.description or ""
                    base_modes = list(spec.get("trigger_modes") or [])
                    prior_modes = list(existing.trigger_modes or [])
                    preserved = [mode for mode in prior_modes if mode in AGENT_TRIGGER_MODES]
                    existing.trigger_modes = list(dict.fromkeys([*base_modes, *preserved]))
                    existing.definition = {
                        **spec_definition,
                        "system_protected": True,
                        "managed_by_system": True,
                        "system_scope": spec_definition.get("system_scope") or spec["code"],
                    }
                    existing.mermaid = spec.get("mermaid") or ""
                    existing.status = "active"
                    changed += 1
                continue
            db.add(WorkflowDefinition(**spec))
            changed += 1
        if changed:
            await db.commit()
        return changed

async def list_workflows(db: AsyncSession) -> list[dict[str, Any]]:
    rows = (
        await db.execute(select(WorkflowDefinition).order_by(WorkflowDefinition.created_at.desc()))
    ).scalars().all()
    agents = (
        await db.execute(select(Agent).where(Agent.role_type == "workflow_runner"))
    ).scalars().all()
    agents_by_workflow: dict[str, list[dict[str, Any]]] = {}
    for agent in agents:
        code = workflow_code_from_agent(agent)
        if not code:
            continue
        agents_by_workflow.setdefault(code, []).append({
            "id": agent.id,
            "name": agent.name,
            "status": agent.status,
        })
    return [_workflow_to_dict(row, agents_by_workflow.get(row.code, [])) for row in rows]


async def get_workflow_by_code(db: AsyncSession, code: str) -> WorkflowDefinition | None:
    return await db.scalar(select(WorkflowDefinition).where(WorkflowDefinition.code == code))


async def ensure_business_workflow(db: AsyncSession, code: str) -> WorkflowDefinition:
    """Ensure an observable workflow definition exists for user-facing AI business modules."""
    workflow = await get_workflow_by_code(db, code)
    if workflow:
        if code == RESUME_OPTIMIZATION_WORKFLOW_CODE and not _definition_has_action(workflow.definition, "optimize_resume"):
            workflow.definition = RESUME_OPTIMIZATION_DEFINITION
            workflow.mermaid = RESUME_OPTIMIZATION_MERMAID
            workflow.trigger_modes = ["user_action", "agent_panel", "admin_manual"]
            workflow.source = workflow.source or "builtin"
            workflow.status = "active"
            await db.flush()
        return workflow
    spec = AI_BUSINESS_WORKFLOW_SPECS.get(code, {
        "name": code,
        "workflow_type": "system",
        "description": "User-facing AI business workflow.",
    })
    workflow = WorkflowDefinition(
        code=code,
        name=spec["name"],
        workflow_type=spec["workflow_type"],
        source="builtin",
        version="1.0.0",
        description=spec["description"],
        trigger_modes=["user_action", "agent_panel", "admin_manual"],
        definition={
            "nodes": [
                {"id": "event", "name": "业务事件", "type": "trigger", "action": "trigger"},
                {"id": "persona", "name": "读取用户画像", "type": "service", "action": "load_persona"},
                {"id": "rag", "name": "检索知识库", "type": "service", "action": "rag_search"},
                {"id": "ai", "name": "AI 业务处理", "type": "llm", "action": "llm"},
                {"id": "sink", "name": "事件沉淀", "type": "service", "action": "record_event"},
            ],
        },
        mermaid=(
            'flowchart LR\n'
            '  A["用户业务动作"] --> B["读取画像"]\n'
            '  B --> C["RAG 检索"]\n'
            '  C --> D["AI 处理"]\n'
            '  D --> E["事件沉淀"]\n'
            '  E --> F["管理员可观测"]'
        ),
        status="active",
    )
    if code == RESUME_OPTIMIZATION_WORKFLOW_CODE:
        workflow.definition = RESUME_OPTIMIZATION_DEFINITION
        workflow.mermaid = RESUME_OPTIMIZATION_MERMAID
    db.add(workflow)
    await db.flush()
    return workflow


async def record_business_workflow_run(
    db: AsyncSession,
    *,
    code: str,
    user_id: int,
    trigger_mode: str,
    input_payload: dict[str, Any],
    output_payload: dict[str, Any],
    admin_summary: dict[str, Any] | None = None,
    status: str = "success",
    commit: bool = False,
) -> WorkflowRun:
    """Record a concrete workflow run for AI modules that execute specialized logic."""
    workflow = await ensure_business_workflow(db, code)
    now = datetime.now(timezone.utc)
    summary = {
        "workflow_code": code,
        "trigger_mode": trigger_mode,
        "rag_hit_count": int((admin_summary or {}).get("rag_hit_count") or 0),
        "business_module": (admin_summary or {}).get("business_module") or code,
        **(admin_summary or {}),
    }
    run = WorkflowRun(
        workflow_id=workflow.id,
        user_id=user_id,
        trigger_mode=trigger_mode,
        input_payload=input_payload,
        status=status,
        output_payload=output_payload,
        admin_summary=summary,
        started_at=now,
        finished_at=now,
    )
    db.add(run)
    await db.flush()
    if commit:
        await db.commit()
    return run


async def recent_workflow_runs(db: AsyncSession, limit: int = 20) -> list[dict[str, Any]]:
    rows = (
        await db.execute(select(WorkflowRun).order_by(desc(WorkflowRun.created_at)).limit(limit))
    ).scalars().all()
    return [_run_to_dict(row) for row in rows]


async def _load_persona(db: AsyncSession, user: User) -> dict[str, Any]:
    setting = await db.get(SystemSetting, f"persona_matrix:user:{user.id}")
    value = setting.value if setting and isinstance(setting.value, dict) else {}
    final_persona = value.get("final_persona") if isinstance(value.get("final_persona"), dict) else {}
    profile = final_persona.get("profile") if isinstance(final_persona.get("profile"), dict) else {}
    intent = profile.get("career_intent") if isinstance(profile.get("career_intent"), dict) else {}
    return {
        "exists": bool(final_persona),
        "profile": {
            "major": intent.get("major") or user.major,
            "target_position": intent.get("target_position") or user.target_position,
            "target_city": intent.get("target_city") or user.target_city,
            "current_stage": intent.get("current_stage") or user.current_stage,
            "skills": [item.get("name") for item in profile.get("hard_skills", []) if isinstance(item, dict)]
            or (user.skills or []),
        },
        "raw": final_persona,
    }


async def _recent_chat_history(db: AsyncSession, user_id: int, room_id: int | None) -> list[dict[str, Any]]:
    if not room_id:
        return []
    rows = (
        await db.execute(
            select(ChatMessage)
            .where(ChatMessage.room_id == room_id)
            .order_by(desc(ChatMessage.id))
            .limit(8)
        )
    ).scalars().all()
    rows.reverse()
    return [
        {"user_id": row.user_id, "content": row.content[:240], "created_at": row.created_at.isoformat()}
        for row in rows
    ]


def _intent_from_query(query: str) -> dict[str, Any]:
    text = query.lower()
    if any(word in query for word in ("政策", "补贴", "见习", "申领", "资格")):
        intent = "policy"
    elif any(word in query for word in ("岗位", "工作", "招聘", "公司", "实习")):
        intent = "job"
    elif any(word in query for word in ("学习", "课程", "技能", "路线")):
        intent = "learning_path"
    elif any(word in text for word in ("resume", "cv")) or "简历" in query:
        intent = "resume"
    elif "面试" in query:
        intent = "interview"
    else:
        intent = "policy_job"
    return {"intent_type": intent, "intent_confidence": 0.78}


async def _match_jobs(db: AsyncSession, query: str, profile: dict[str, Any], limit: int = 5) -> list[dict[str, Any]]:
    stmt = select(DwdJobPost)
    city = profile.get("target_city")
    target = profile.get("target_position")
    if city:
        stmt = stmt.where(DwdJobPost.city.like(f"%{city}%"))
    if target:
        stmt = stmt.where(
            (DwdJobPost.title.like(f"%{target}%")) | (DwdJobPost.category.like(f"%{target}%"))
        )
    rows = (await db.execute(stmt.order_by(desc(DwdJobPost.created_at)).limit(limit * 3))).scalars().all()
    if not rows:
        rows = (
            await db.execute(select(DwdJobPost).order_by(desc(DwdJobPost.created_at)).limit(limit))
        ).scalars().all()
    skills = [str(item) for item in profile.get("skills") or []]
    result = []
    for job in rows[:limit]:
        text = f"{job.title} {job.category} {job.description}"
        skill_hits = [skill for skill in skills if skill and skill.lower() in text.lower()]
        score = 60 + (15 if city and city in (job.city or "") else 0) + (15 if target and target in job.title else 0) + min(len(skill_hits) * 3, 10)
        result.append({
            "id": job.id,
            "title": job.title,
            "company": job.company,
            "city": job.city,
            "salary": f"{job.salary_min or '-'}-{job.salary_max or '-'}",
            "score": min(score, 98),
            "matched_skills": skill_hits,
            "source_url": job.source_url,
        })
    return result


def _skill_gaps(profile: dict[str, Any], jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    skills = {str(item).lower() for item in profile.get("skills") or []}
    common = ["Python", "SQL", "Java", "Spring Boot", "Vue", "TypeScript", "React", "Docker", "Linux", "数据分析"]
    gaps = []
    target_text = " ".join(job.get("title", "") for job in jobs)
    for skill in common:
        if skill.lower() not in skills and (skill.lower() in target_text.lower() or len(gaps) < 3):
            gaps.append({"skill": skill, "reason": "与目标岗位常见要求相关", "priority": len(gaps) + 1})
        if len(gaps) >= 4:
            break
    return gaps


def _build_advice(query: str, profile: dict[str, Any], policies: list[dict[str, Any]], jobs: list[dict[str, Any]], gaps: list[dict[str, Any]]) -> str:
    policy_line = "、".join(item["title"] for item in policies[:2]) or "暂未命中明确政策"
    job_line = "、".join(f"{item['title']}@{item['company']}" for item in jobs[:3]) or "暂未匹配到强相关岗位"
    gap_line = "、".join(item["skill"] for item in gaps[:3]) or "暂无明显技能差距"
    return (
        f"基于你的画像（{profile.get('major') or '未知专业'}，目标 {profile.get('target_position') or '待明确'}，"
        f"城市 {profile.get('target_city') or '待明确'}）和本次问题“{query}”，建议优先关注：\n"
        f"1. 政策：{policy_line}。\n"
        f"2. 岗位：{job_line}。\n"
        f"3. 技能补齐：{gap_line}。\n"
        "可以先确认目标城市和岗位方向，再根据命中政策准备材料并投递匹配度最高的岗位。"
    )


def workflow_code_from_agent(agent: Any) -> str | None:
    """Return the workflow code bound to a digital employee, if any."""
    for skill in agent.skills or []:
        text = str(skill)
        if text.startswith("run_workflow:"):
            return text.split(":", 1)[1].strip() or None
    return None


def normalize_mention_content(content: str) -> str:
    """Normalize full-width @ and trim zero-width chars that break mention matching."""
    text = (content or "").replace("\uff20", "@")
    for ch in ("\u200b", "\u200c", "\u200d", "\ufeff"):
        text = text.replace(ch, "")
    return text


def _agent_mention_aliases(agent: Agent, workflow_name: str | None = None) -> list[str]:
    aliases: list[str] = []
    name = str(agent.name or "").strip()
    wf_name = str(workflow_name or "").strip()
    if name:
        aliases.append(name)
    if wf_name and wf_name not in aliases:
        aliases.append(wf_name)
    if name.endswith("助手") and wf_name and wf_name not in aliases:
        aliases.append(name[:-2])
    if wf_name and not wf_name.endswith("助手"):
        legacy = f"{wf_name}助手"
        if legacy not in aliases:
            aliases.append(legacy)
    return aliases


def resolve_mentioned_agents(
    content: str,
    agents: list[Agent],
    *,
    workflow_names: dict[str, str] | None = None,
) -> list[Agent]:
    """Resolve @mentioned agents, supporting spaced names and legacy/workflow aliases."""
    text = normalize_mention_content(content)
    workflow_names = workflow_names or {}
    pairs: list[tuple[Agent, str]] = []
    for agent in agents:
        code = workflow_code_from_agent(agent)
        wf_name = workflow_names.get(code or "", None) if code else None
        for alias in _agent_mention_aliases(agent, wf_name):
            pairs.append((agent, alias))
    pairs.sort(key=lambda item: len(item[1]), reverse=True)

    matched: list[Agent] = []
    seen: set[int] = set()
    for agent, alias in pairs:
        if agent.id in seen:
            continue
        if f"@{alias}" in text:
            matched.append(agent)
            seen.add(agent.id)
    return matched


def strip_mention_tokens(
    content: str,
    agents: list[Agent],
    *,
    workflow_names: dict[str, str] | None = None,
) -> str:
    text = normalize_mention_content(content)
    workflow_names = workflow_names or {}
    for agent in agents:
        code = workflow_code_from_agent(agent)
        wf_name = workflow_names.get(code or "", None) if code else None
        for alias in _agent_mention_aliases(agent, wf_name):
            text = text.replace(f"@{alias}", "")
    text = re.sub(r"@\S+", "", text).strip()
    return text or "你好"


async def sync_workflow_runner_agents(db: AsyncSession) -> int:
    """Keep workflow-bound agents aligned with workflow names/triggers after restarts."""
    agents = (
        await db.execute(select(Agent).where(Agent.role_type == "workflow_runner"))
    ).scalars().all()
    changed = 0
    for agent in agents:
        code = workflow_code_from_agent(agent)
        if not code:
            continue
        workflow = await get_workflow_by_code(db, code)
        if not workflow:
            continue
        desired_name = (workflow.name or workflow.code or "工作流")[:100]
        if agent.name != desired_name:
            agent.name = desired_name
            changed += 1
        modes = list(workflow.trigger_modes or [])
        mode_changed = False
        for mode in ("agent_panel", "chat_mention"):
            if mode not in modes:
                modes.append(mode)
                mode_changed = True
        if mode_changed:
            workflow.trigger_modes = modes
            changed += 1
        if agent.status != "active":
            agent.status = "active"
            changed += 1
    if changed:
        await db.flush()
    return changed


async def ensure_workflow_bound_agent(
    db: AsyncSession,
    workflow: WorkflowDefinition,
    *,
    sync_trigger_modes: bool = True,
) -> dict[str, Any] | None:
    """当工作流开放数字员工/群聊 @ 入口时，自动创建或复用同名绑定数字员工。

    数字员工名称与工作流 name 保持一致，便于群聊里直接 @工作流名称 触发。
    """
    modes = list(workflow.trigger_modes or [])
    if not AGENT_TRIGGER_MODES.intersection(modes):
        return None

    skill = f"run_workflow:{workflow.code}"
    candidates = (
        await db.execute(select(Agent).where(Agent.role_type == "workflow_runner"))
    ).scalars().all()
    existing = next((agent for agent in candidates if skill in (agent.skills or [])), None)

    if sync_trigger_modes:
        changed = False
        for mode in ("agent_panel", "chat_mention"):
            if mode not in modes:
                modes.append(mode)
                changed = True
        if changed:
            workflow.trigger_modes = modes

    agent_name = (workflow.name or workflow.code or "工作流")[:100]
    prompt = f"你是工作流《{workflow.name}》的数字员工入口。收到用户需求后调用绑定工作流，并用工作流结果回答。"

    # 开放群聊/数字员工入口的工作流必须能实际运行；草稿状态下 @ 会提示「未启用」。
    if workflow.status == "draft":
        workflow.status = "active"

    if existing:
        existing.status = "active"
        existing.name = agent_name
        existing.system_prompt = existing.system_prompt or prompt
        await db.flush()
        return {
            "agent_id": existing.id,
            "agent_name": existing.name,
            "created": False,
            "trigger_modes": modes,
        }

    agent = Agent(
        name=agent_name,
        role_type="workflow_runner",
        system_prompt=prompt,
        skills=[skill],
        model="deepseek-chat",
        status="active",
    )
    db.add(agent)
    await db.flush()
    return {
        "agent_id": agent.id,
        "agent_name": agent.name,
        "created": True,
        "trigger_modes": modes,
    }


async def run_agent_bound_workflow(
    db: AsyncSession,
    *,
    agent: Any,
    user_id: int,
    query: str,
    trigger_mode: str,
    room_id: int | None = None,
) -> dict[str, Any] | None:
    """Run the workflow bound to a workflow-runner digital employee."""
    workflow_code = workflow_code_from_agent(agent)
    if not workflow_code:
        return None
    workflow = await get_workflow_by_code(db, workflow_code)
    if not workflow:
        raise ValueError("该数字员工绑定的工作流不存在")
    if trigger_mode not in (workflow.trigger_modes or []):
        raise ValueError(f"该工作流未开放 {trigger_mode} 触发器")
    return await run_workflow_by_code(
        db,
        code=workflow_code,
        user_id=user_id,
        query=query,
        trigger_mode=trigger_mode,
        room_id=room_id,
    )


def _node_label(node: dict[str, Any]) -> str:
    return " ".join(str(node.get(key, "")) for key in ("id", "name", "type", "action", "kind")).lower()


def _node_action(node: dict[str, Any]) -> str:
    """节点声明的 action 永远优先：只要作者/AI 显式写了 action，就直接采用，
    绝不允许标签关键词猜测去覆盖它（历史上曾出现 action=match_cleaning_rule 被
    "match" 关键词误判成 match_jobs 的 bug）。只有完全没声明 action 时才走
    id/name/type 的关键词猜测作为兜底。"""
    explicit = str(node.get("action") or node.get("operation") or "").strip().lower()
    if explicit:
        return explicit
    node_type = str(node.get("type") or "").strip().lower()
    label = _node_label(node)
    if "画像" in label or "persona" in label:
        if any(word in label for word in ("更新", "写回", "updat", "process", "merge")):
            return "process_persona"
        return "load_persona"
    if "rag" in label or "知识" in label or "检索" in label or "knowledge" in label:
        return "rag_search"
    if "岗位" in label or "job" in label or "match" in label or "推荐" in label:
        return "match_jobs"
    if "通知" in label or "notify" in label or "message" in label:
        return "notify_user"
    if "事件" in label or "沉淀" in label or "event" in label:
        return "record_event"
    if "输出" in label or "output" in label or "结果" in label:
        return "output"
    if node_type == "llm" or "ai" in label or "分析" in label or "生成" in label:
        return "llm"
    if node_type in {"service", "workflow", "rule"}:
        return "noop"
    return node_type or "noop"


def _ordered_nodes(definition: dict[str, Any]) -> list[dict[str, Any]]:
    nodes = definition.get("nodes") if isinstance(definition, dict) else []
    if not isinstance(nodes, list):
        return []
    node_by_id = {str(node.get("id")): node for node in nodes if isinstance(node, dict) and node.get("id")}
    edges = definition.get("edges") if isinstance(definition, dict) else []
    if not node_by_id or not isinstance(edges, list):
        return [node for node in nodes if isinstance(node, dict)]

    indegree = {node_id: 0 for node_id in node_by_id}
    graph: dict[str, list[str]] = {node_id: [] for node_id in node_by_id}
    for edge in edges:
        if not isinstance(edge, list | tuple) or len(edge) < 2:
            continue
        source, target = str(edge[0]), str(edge[1])
        if source in node_by_id and target in node_by_id:
            graph[source].append(target)
            indegree[target] += 1
    queue = [node_id for node_id, degree in indegree.items() if degree == 0]
    ordered: list[dict[str, Any]] = []
    while queue:
        node_id = queue.pop(0)
        ordered.append(node_by_id[node_id])
        for target in graph[node_id]:
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)
    if len(ordered) != len(node_by_id):
        return [node for node in nodes if isinstance(node, dict)]
    return ordered


def _clip(value: Any, limit: int = 700) -> Any:
    text = str(value)
    return text if len(text) <= limit else text[:limit] + "..."


def _context_for_llm(context: dict[str, Any], node: dict[str, Any]) -> str:
    template = str(node.get("prompt") or node.get("instruction") or "").strip()
    if template:
        try:
            return template.format(**context)
        except Exception:
            return template
    return (
        "请基于以下工作流上下文生成业务建议。必须基于已给出的画像、知识库命中和岗位候选，"
        "不要编造没有出现的政策或岗位。\n"
        f"用户问题：{context.get('query', '')}\n"
        f"用户画像：{context.get('profile', {})}\n"
        f"知识库命中：{context.get('knowledge_hits', [])[:5]}\n"
        f"岗位候选：{context.get('matched_jobs', [])[:5]}\n"
    )


def _resume_content(resume: Resume) -> dict[str, Any]:
    raw = getattr(resume, "content", None)
    if not raw:
        return {}
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _resume_content_text(content: dict[str, Any]) -> str:
    if not content:
        return ""
    lines: list[str] = []
    basics = content.get("basics") if isinstance(content.get("basics"), dict) else {}
    if basics:
        lines.append(
            "Basics: "
            + " | ".join(
                str(basics.get(key) or "").strip()
                for key in ("name", "headline", "city", "email", "phone")
                if str(basics.get(key) or "").strip()
            )
        )
    for section in content.get("sections") or []:
        if not isinstance(section, dict):
            continue
        title = str(section.get("title") or section.get("name") or "Section").strip()
        items = section.get("items") if isinstance(section.get("items"), list) else []
        rendered_items: list[str] = []
        for item in items:
            if isinstance(item, dict):
                rendered_items.append(
                    " / ".join(str(v).strip() for v in item.values() if str(v).strip())
                )
            elif str(item).strip():
                rendered_items.append(str(item).strip())
        if rendered_items:
            lines.append(f"{title}:\n" + "\n".join(f"- {item}" for item in rendered_items[:8] if item))
    return "\n\n".join(line for line in lines if line.strip())


def _resume_text(resume: Resume) -> str:
    content_text = _resume_content_text(_resume_content(resume))
    legacy_parts = [
        f"Resume title: {resume.title}",
        f"Intent: {resume.intended_position} ({resume.intended_city})",
        f"Education:\n{resume.education}",
        f"Experience:\n{resume.experience}",
        f"Projects:\n{resume.projects}",
        f"Skills:\n{resume.skill_text}",
        f"Self evaluation:\n{resume.self_evaluation}",
    ]
    parts = [content_text] + [part for part in legacy_parts if part.strip()]
    return "\n\n".join(part for part in parts if part.strip())


def _resume_payload(resume: Resume) -> dict[str, Any]:
    return {
        "id": resume.id,
        "title": resume.title,
        "content": _resume_content(resume),
        "intended_position": resume.intended_position,
        "intended_city": resume.intended_city,
        "education": resume.education,
        "experience": resume.experience,
        "projects": resume.projects,
        "skill_text": resume.skill_text,
        "self_evaluation": resume.self_evaluation,
    }


def _target_job_context(job: DwdJobPost | None, target_position: str = "") -> tuple[str, str]:
    if job:
        salary = ""
        if job.salary_min or job.salary_max:
            salary = f"{job.salary_min or ''}-{job.salary_max or ''}K"
        label = f"{job.title} @ {job.company}"
        return label, (
            f"Target job: {job.title}\nCompany: {job.company}\nCity: {job.city}\n"
            f"Education: {job.education}\nExperience: {job.experience}\n"
            f"Salary: {salary}\nDescription:\n{job.description or '(empty)'}"
        )
    label = target_position or "target job"
    return label, f"Target position: {label}"


def _safe_parse_json(text: str) -> dict[str, Any] | None:
    if not text:
        return None
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?", "", cleaned, flags=re.IGNORECASE).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if not match:
        return None
    try:
        value = json.loads(match.group(0))
        return value if isinstance(value, dict) else None
    except (json.JSONDecodeError, ValueError):
        return None


def _coerce_score(value: Any) -> int | None:
    try:
        return max(0, min(100, int(float(value))))
    except (TypeError, ValueError):
        return None


def _string_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()][:8]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


async def _optimize_resume_from_context(context: dict[str, Any]) -> dict[str, Any]:
    rag_hits = context.get("knowledge_hits") or []
    rag_context = "\n".join(
        f"- {item.get('title') or 'Knowledge chunk'}: {(item.get('content') or item.get('text') or '')[:260]}"
        for item in rag_hits[:4]
    )
    prompt = (
        "You are a senior Chinese resume optimization consultant. Return JSON only with fields: "
        '{"score": 0-100 integer, "summary": "one sentence", '
        '"strengths": ["..."], "gaps": ["..."], "suggestions": ["..."]}.\n'
        "Suggestions must be concrete and actionable, including STAR rewriting, quantified achievements, "
        "missing keywords, and skills to highlight.\n\n"
        f"[Resume]\n{context.get('resume_text') or ''}\n\n"
        f"[Target]\n{context.get('target_context') or context.get('target_label') or 'target job'}\n\n"
        f"[RAG evidence]\n{rag_context or 'No direct hit; analyze cautiously from resume and target context.'}"
    )
    raw = await llm_service.chat(
        messages=[{"role": "user", "content": prompt}],
        temperature=0.4,
        source="workflow_resume",
    )
    parsed = _safe_parse_json(raw)
    if parsed is None:
        result = {
            "score": None,
            "summary": "简历顾问已给出建议",
            "strengths": [],
            "gaps": [],
            "suggestions": [line.strip(" -•") for line in (raw or "").split("\n") if line.strip()][:8],
        }
    else:
        result = {
            "score": _coerce_score(parsed.get("score")),
            "summary": str(parsed.get("summary", ""))[:300],
            "strengths": _string_list(parsed.get("strengths")),
            "gaps": _string_list(parsed.get("gaps")),
            "suggestions": _string_list(parsed.get("suggestions")),
        }
    result["target"] = context.get("target_label") or "target job"
    return result


async def run_configured_workflow(
    db: AsyncSession,
    *,
    workflow: WorkflowDefinition,
    user_id: int,
    query: str,
    trigger_mode: str = "agent_panel",
    room_id: int | None = None,
    input_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute a workflow definition through the safe built-in node runtime."""
    if workflow.status != "active":
        raise ValueError("工作流未启用，不能运行")

    started_at = datetime.now(timezone.utc)
    run = WorkflowRun(
        workflow_id=workflow.id,
        user_id=user_id,
        trigger_mode=trigger_mode,
        room_id=room_id,
        input_payload={"query": query, **(input_payload or {})},
        status="running",
        started_at=started_at,
    )
    db.add(run)
    await db.flush()

    context: dict[str, Any] = {
        "query": query,
        "user_id": user_id,
        "room_id": room_id,
        "trigger_mode": trigger_mode,
        "workflow_code": workflow.code,
        "input": input_payload or {},
    }
    steps: list[dict[str, Any]] = []
    nodes = _ordered_nodes(workflow.definition or {})
    if not nodes:
        nodes = [{"id": "llm", "name": "AI 分析", "type": "llm"}, {"id": "output", "name": "输出", "type": "output"}]

    try:
        user = await db.get(User, user_id)
        if not user:
            raise ValueError("user not found")
        context["user"] = {"id": user.id, "username": user.username, "major": user.major}
        # 管理端「试运行」默认是安全演示模式：真实调用只读/探测类逻辑，涉及写库
        # （封禁真实数据、写入 DWD、回写用户画像、保存数据源配方等）的动作默认只
        # 报告"如果真实执行会发生什么"，需显式传 input_payload.commit_write=true
        # 才会真正落库，避免管理员随手点一下试运行就产生真实业务副作用。
        context["_safe_trial"] = trigger_mode == "admin_manual" and not bool((input_payload or {}).get("commit_write"))

        for node in nodes:
            node_started = datetime.now(timezone.utc)
            action = _node_action(node)
            step: dict[str, Any] = {
                "id": node.get("id") or action,
                "name": node.get("name") or action,
                "action": action,
                "status": "success",
            }
            try:
                if action == "trigger":
                    step["output"] = {"query": query, "trigger_mode": trigger_mode, "input_keys": sorted((input_payload or {}).keys())}
                elif action == "load_resume":
                    resume_id = int((input_payload or {}).get("resume_id") or 0)
                    resume = await db.get(Resume, resume_id) if resume_id else None
                    if not resume or resume.user_id != user_id:
                        raise ValueError("resume not found")
                    context["resume"] = resume
                    context["resume_data"] = _resume_payload(resume)
                    context["resume_text"] = _resume_text(resume)
                    step["output"] = {
                        "resume_id": resume.id,
                        "title": resume.title,
                        "intended_position": resume.intended_position,
                    }
                elif action == "load_persona":
                    persona = await _load_persona(db, user)
                    context["persona"] = persona
                    context["profile"] = persona.get("profile", {})
                    step["output"] = {"exists": persona.get("exists"), "profile": persona.get("profile")}
                elif action == "load_target_job":
                    target_job_id = (input_payload or {}).get("target_job_id")
                    job = await db.get(DwdJobPost, int(target_job_id)) if target_job_id else None
                    target_position = str((input_payload or {}).get("target_position") or "")
                    resume = context.get("resume")
                    if not target_position and isinstance(resume, Resume):
                        target_position = resume.intended_position or ""
                    target_label, target_context = _target_job_context(job, target_position)
                    target_context_hint = str((input_payload or {}).get("target_context_hint") or "").strip()
                    if target_context_hint:
                        target_context = f"{target_context}\n{target_context_hint}".strip()
                    context["target_job"] = job
                    context["target_label"] = target_label
                    context["target_context"] = target_context
                    step["output"] = {
                        "target": target_label,
                        "target_job_id": getattr(job, "id", None),
                    }
                elif action == "rag_search":
                    source_types = node.get("source_types")
                    top_k = int(node.get("top_k") or 5)
                    profile = context.get("profile") or {}
                    enriched_query = " ".join([
                        query,
                        str(profile.get("target_city") or ""),
                        str(profile.get("target_position") or ""),
                        str(profile.get("major") or ""),
                        str(context.get("target_label") or ""),
                        str(context.get("resume_text") or "")[:1200],
                    ])
                    hits = await search_knowledge(db, enriched_query, top_k=top_k, source_types=source_types)
                    context["knowledge_hits"] = hits
                    step["output"] = {"hit_count": len(hits), "titles": [item.get("title") for item in hits[:5]]}
                elif action == "match_jobs":
                    jobs = await _match_jobs(db, query, context.get("profile") or {})
                    gaps = _skill_gaps(context.get("profile") or {}, jobs)
                    context["matched_jobs"] = jobs
                    context["skill_gaps"] = gaps
                    step["output"] = {"job_count": len(jobs), "skill_gaps": [item.get("skill") for item in gaps]}
                elif action == "llm":
                    prompt = _context_for_llm(context, node)
                    reply = await llm_service.chat(
                        messages=[{"role": "user", "content": prompt}],
                        temperature=float(node.get("temperature") or 0.3),
                        source="workflow_executor",
                    )
                    if not reply:
                        reply = _build_advice(
                            query,
                            context.get("profile") or {},
                            context.get("knowledge_hits") or [],
                            context.get("matched_jobs") or [],
                            context.get("skill_gaps") or [],
                        )
                    context["llm_result"] = reply
                    step["output"] = {"text": _clip(reply)}
                elif action == "optimize_resume":
                    result = await _optimize_resume_from_context(context)
                    context["resume_optimization"] = result
                    context["llm_result"] = result.get("summary") or "简历优化已完成"
                    step["output"] = {
                        "score": result.get("score"),
                        "target": result.get("target"),
                        "suggestion_count": len(result.get("suggestions") or []),
                    }
                elif action == "save_resume_feedback":
                    resume = context.get("resume")
                    result = context.get("resume_optimization") or {}
                    if not isinstance(resume, Resume):
                        raise ValueError("resume context missing")
                    resume.ai_score = result.get("score")
                    resume.ai_feedback = json.dumps(result, ensure_ascii=False)
                    resume.ai_target_job = str(result.get("target") or context.get("target_label") or "")[:200]
                    resume.last_optimized_at = datetime.now(timezone.utc)
                    step["output"] = {"resume_id": resume.id, "score": resume.ai_score}
                elif action == "record_event":
                    event_content = query
                    if isinstance(context.get("resume"), Resume):
                        event_content = f"简历优化：{context.get('target_label') or ''}\n{context.get('resume_text') or ''}"
                    event = await record_user_event(
                        db,
                        user_id=user_id,
                        event_type=str(node.get("event_type") or f"workflow_{workflow.code}"),
                        content=event_content,
                        source="workflow",
                        source_id=str(run.id),
                        metadata={
                            "workflow_code": workflow.code,
                            "node_id": node.get("id"),
                            "rag_candidate": bool(node.get("rag_candidate", True)),
                            "knowledge_hit_count": len(context.get("knowledge_hits") or []),
                            "job_hit_count": len(context.get("matched_jobs") or []),
                            "target": context.get("target_label"),
                            "score": (context.get("resume_optimization") or {}).get("score"),
                        },
                        auto_process=bool(node.get("auto_process", False)),
                        commit=False,
                    )
                    context["last_event_id"] = event.id
                    step["output"] = {"event_id": event.id}
                elif action == "process_persona":
                    result = await process_user_events(db, user_id=user_id, limit=int(node.get("limit") or 8))
                    context["persona_process_result"] = result
                    step["output"] = result
                elif action == "notify_user":
                    title = str(node.get("title") or f"{workflow.name} 已完成")
                    content = str(node.get("content") or context.get("llm_result") or "工作流已完成")
                    notification = await notify(
                        db,
                        user_id=user_id,
                        title=title,
                        content=content,
                        ntype="workflow",
                        link=str(node.get("link") or "/notifications"),
                        commit=False,
                    )
                    step["output"] = {"notification_id": notification.id if notification else None}
                elif action == "output":
                    step["output"] = {"ready": True}
                # ---- 知识库切片/向量化闭环（knowledge_vectorization_loop_v1）----
                elif action == "chunk_knowledge":
                    from .knowledge_index_service import chunk_text
                    sample_text = str((input_payload or {}).get("text") or query or "").strip()
                    if not sample_text:
                        sample_text = "示例文本：用于演示知识库切片逻辑的最小样例，实际运行时来自岗位/资讯/清洗后数据。"
                    chunks = chunk_text(
                        sample_text,
                        chunk_size=int(node.get("chunk_size") or 900),
                        overlap=int(node.get("overlap") or 120),
                    )
                    context["knowledge_chunk_preview"] = chunks
                    step["output"] = {"chunk_count": len(chunks), "preview": chunks[:2]}
                elif action == "embed_chunks":
                    from ..ai.vector_store import embed_text
                    sample = (context.get("knowledge_chunk_preview") or [str((input_payload or {}).get("text") or query or "示例文本")])[0]
                    vector, backend = await embed_text(sample)
                    step["output"] = {"dim": len(vector), "backend": backend}
                elif action == "save_vectors":
                    from .knowledge_index_service import index_all_pending, knowledge_stats
                    if context["_safe_trial"]:
                        stats = await knowledge_stats(db)
                        step["output"] = {
                            "dry_run": True,
                            "current_stats": stats,
                            "note": "试运行默认只读，不写入知识向量表；传 input_payload.commit_write=true 可真实索引一批未入库数据",
                        }
                    else:
                        result = await index_all_pending(db, limit_each=int(node.get("limit_each") or 5))
                        step["output"] = {"dry_run": False, "indexed": result}
                elif action == "mark_retry":
                    from .knowledge_index_service import knowledge_stats
                    stats = await knowledge_stats(db)
                    pending = max(int(stats.get("total_chunks") or 0) - int(stats.get("total_vectors") or 0), 0)
                    step["output"] = {"pending_retry": pending, "stats": stats}
                # ---- 内容安全审核闭环（content_moderation_workflow_v1）----
                elif action == "moderation_rule_scan":
                    from .moderation_service import analyze_content_safety
                    scan_text = str((input_payload or {}).get("content") or query or "")
                    result = analyze_content_safety(scan_text, source=str((input_payload or {}).get("source") or "workflow_trial"))
                    context["moderation_result"] = result
                    step["output"] = {"matched_rules": result.get("matched_rules"), "risk_level": result.get("risk_level")}
                elif action == "classify_risk":
                    result = context.get("moderation_result") or {}
                    step["output"] = {
                        "risk_level": result.get("risk_level"),
                        "risk_category": result.get("risk_category"),
                        "confidence": result.get("confidence"),
                    }
                elif action == "create_moderation_record":
                    from ..models.models import ModerationRecord
                    result = context.get("moderation_result") or {}
                    message_id = (input_payload or {}).get("message_id")
                    if result.get("risk_level", "normal") == "normal":
                        step["output"] = {"created": False, "reason": "本次内容未命中风险规则，无需入库"}
                    elif message_id and not context["_safe_trial"]:
                        record = ModerationRecord(
                            message_id=int(message_id),
                            risk_level=result.get("risk_level", "low"),
                            risk_category=result.get("risk_category", ""),
                            analysis=result.get("analysis", ""),
                        )
                        db.add(record)
                        await db.flush()
                        step["output"] = {"created": True, "moderation_record_id": record.id}
                    else:
                        step["output"] = {
                            "created": False,
                            "dry_run": True,
                            "would_create": {"risk_level": result.get("risk_level"), "risk_category": result.get("risk_category")},
                            "note": "试运行/未提供真实 message_id，不写入审核记录；真实聊天消息命中规则时由 main.py 自动落库",
                        }
                elif action == "admin_review":
                    from ..models.models import ModerationRecord
                    pending_count = await db.scalar(select(func.count(ModerationRecord.id)).where(ModerationRecord.reviewed == False))
                    step["status"] = "manual_pending"
                    step["output"] = {
                        "pending_count": int(pending_count or 0),
                        "note": "该节点是人工审核环节，按设计不自动执行，请到「内容审核」页处理待审记录",
                    }
                # ---- 数据清洗与标准化流水线（clean_internal_job_pipeline_cleaning_workflow）----
                elif action == "match_cleaning_rule":
                    from .data_cleaning_router import classify_raw_record, job_payload
                    from ..models.models import OddsCollectedRecord
                    record_id = (input_payload or {}).get("record_id")
                    record = await db.get(OddsCollectedRecord, int(record_id)) if record_id else None
                    if not record:
                        record = (
                            await db.execute(
                                select(OddsCollectedRecord)
                                .where(OddsCollectedRecord.processed == False)  # noqa: E712
                                .order_by(OddsCollectedRecord.id.desc())
                                .limit(1)
                            )
                        ).scalar_one_or_none()
                    if not record:
                        step["output"] = {"matched": None, "note": "当前没有待清洗的 ODS 原始记录可供演示"}
                    else:
                        data_type = classify_raw_record(record)
                        context["cleaning_record"] = record
                        context["cleaning_data_type"] = data_type
                        context["cleaning_payload"] = job_payload(record) if data_type == "job" else None
                        step["output"] = {"ods_id": record.id, "data_type": data_type}
                elif action == "clean_record":
                    from .rules_engine import clean_with_rules
                    payload = context.get("cleaning_payload")
                    if not payload:
                        step["output"] = {"cleaned": False, "note": "当前样例不是可清洗的岗位记录（data_type != job）"}
                    else:
                        cleaned = await clean_with_rules(
                            db,
                            title=payload.get("title", ""),
                            company=payload.get("company", ""),
                            salary_text=payload.get("salary_text") or payload.get("salary", ""),
                            city=payload.get("city", ""),
                            education=payload.get("education", ""),
                            experience=payload.get("experience", ""),
                            source=payload.get("source", ""),
                            source_url=payload.get("source_url", ""),
                        )
                        context["cleaned_record"] = cleaned
                        step["output"] = {
                            "title": cleaned["title"], "company": cleaned["company"],
                            "city": cleaned["city"], "category": cleaned["category"],
                        }
                elif action == "quality_gate":
                    from .cleaner import dwd_record_exists, looks_like_job
                    cleaned = context.get("cleaned_record")
                    if not cleaned:
                        step["output"] = {"passed": None, "note": "无清洗结果可供质检"}
                    else:
                        is_job = looks_like_job(
                            cleaned.get("title", ""),
                            category=cleaned.get("category", ""),
                            salary_min=cleaned.get("salary_min"),
                            salary_max=cleaned.get("salary_max"),
                            experience=cleaned.get("experience", ""),
                            education=cleaned.get("education", ""),
                            company=cleaned.get("company", ""),
                            source=cleaned.get("source", ""),
                        )
                        is_dup = (
                            await dwd_record_exists(db, cleaned.get("title", ""), cleaned.get("company", ""), cleaned.get("city", ""))
                            if is_job else False
                        )
                        context["quality_gate_passed"] = bool(is_job and not is_dup)
                        step["output"] = {"looks_like_job": is_job, "is_duplicate": is_dup, "passed": context["quality_gate_passed"]}
                elif action == "save_cleaned_record":
                    cleaned = context.get("cleaned_record")
                    passed = context.get("quality_gate_passed")
                    if not cleaned or not passed:
                        step["output"] = {"saved": False, "reason": "未通过质量门禁或无清洗结果，不写入 DWD"}
                    elif context["_safe_trial"]:
                        step["output"] = {
                            "saved": False, "dry_run": True,
                            "would_save": {k: cleaned.get(k) for k in ("title", "company", "city", "category")},
                        }
                    else:
                        from ..models.models import DwdJobPost
                        dwd = DwdJobPost(
                            title=cleaned["title"], company=cleaned["company"],
                            salary_min=cleaned["salary_min"], salary_max=cleaned["salary_max"],
                            city=cleaned["city"], education=cleaned["education"], experience=cleaned["experience"],
                            category=cleaned["category"], description=cleaned.get("description", ""),
                            source=cleaned["source"], source_url=cleaned.get("source_url", ""),
                        )
                        db.add(dwd)
                        await db.flush()
                        cleaning_record = context.get("cleaning_record")
                        if cleaning_record:
                            cleaning_record.processed = True
                        context["saved_dwd_id"] = dwd.id
                        step["output"] = {"saved": True, "dwd_id": dwd.id}
                elif action == "index_knowledge":
                    from .knowledge_index_service import index_document, job_text
                    from ..models.models import DwdJobPost
                    dwd_id = context.get("saved_dwd_id")
                    if not dwd_id:
                        step["output"] = {"indexed": False, "note": "没有新写入的 DWD 记录需要回流知识库"}
                    else:
                        dwd = await db.get(DwdJobPost, dwd_id)
                        count = await index_document(
                            db, source_type="job", source_id=dwd.id, title=dwd.title,
                            text=job_text(dwd), source_url=dwd.source_url or "",
                        )
                        step["output"] = {"indexed": True, "chunk_count": count}
                elif action == "create_cleaning_task":
                    from .data_cleaning_router import create_cleaning_task, samples_from_records
                    cleaning_record = context.get("cleaning_record")
                    passed = context.get("quality_gate_passed")
                    if passed or not cleaning_record:
                        step["output"] = {"created": False, "note": "质量门禁通过或没有样例记录，无需转人工清洗任务"}
                    elif context["_safe_trial"]:
                        step["output"] = {"created": False, "dry_run": True, "note": "试运行不会真的写入清洗任务队列"}
                    else:
                        task = await create_cleaning_task(
                            db,
                            source_id=cleaning_record.source_id,
                            task_id=cleaning_record.task_id,
                            data_type=context.get("cleaning_data_type") or "unknown",
                            title=f"清洗任务-ODS#{cleaning_record.id}",
                            reason="质量门禁未通过（工作流试运行触发）",
                            samples=samples_from_records([cleaning_record], limit=1),
                        )
                        await db.flush()
                        step["output"] = {"created": True, "cleaning_task_id": task.id}
                # ---- 数据源 AI 反反爬脚本生成（anti_crawl_recipe_generation_v1）----
                elif action == "probe_network":
                    from .anti_crawl_service import probe_source
                    from ..models.models import DataSource
                    target_url = str((input_payload or {}).get("url") or "").strip()
                    if not target_url:
                        candidates = (
                            await db.execute(
                                select(DataSource).where(DataSource.status == "active").order_by(DataSource.id.desc()).limit(20)
                            )
                        ).scalars().all()
                        for src in candidates:
                            if (src.selector_config or {}).get("network_profile") in ("network_unreachable", "unreachable"):
                                target_url = src.url
                                break
                        if not target_url and candidates:
                            target_url = candidates[0].url
                    if not target_url:
                        target_url = "https://www.python.org/jobs/"
                    probe = await probe_source(target_url, proxy_mode=str((input_payload or {}).get("proxy_mode") or "auto"))
                    context["anti_crawl_url"] = target_url
                    context["anti_crawl_probe"] = probe
                    step["output"] = {"url": target_url, "classification": probe.get("classification"), "status": probe.get("status")}
                elif action == "classify_network":
                    probe = context.get("anti_crawl_probe") or {}
                    step["output"] = {"classification": probe.get("classification"), "ok": probe.get("ok"), "error": probe.get("error")}
                elif action == "generate_recipe":
                    probe = context.get("anti_crawl_probe") or {}
                    if probe.get("classification") != "anti_bot":
                        step["status"] = "not_applicable"
                        step["output"] = {"reason": f"当前探测分类为 {probe.get('classification')}，未命中 anti_bot 条件，本次不触发 AI 生成配方"}
                    else:
                        from .anti_crawl_service import generate_scraper_recipe
                        recipe = await generate_scraper_recipe(
                            db,
                            source_name=str((input_payload or {}).get("source_name") or "工作流试运行"),
                            url=context.get("anti_crawl_url"),
                            probe_result=probe,
                            admin_user_id=user_id,
                        )
                        context["anti_crawl_recipe"] = recipe
                        step["output"] = {"recipe": recipe}
                elif action == "validate_recipe_step":
                    recipe = context.get("anti_crawl_recipe")
                    if not recipe:
                        step["status"] = "not_applicable"
                        step["output"] = {"reason": "没有生成配方，无需验证"}
                    else:
                        from .anti_crawl_service import validate_recipe
                        validation = await validate_recipe(
                            context.get("anti_crawl_url"), recipe,
                            proxy_mode=str((input_payload or {}).get("proxy_mode") or "auto"),
                        )
                        context["anti_crawl_validation"] = validation
                        step["output"] = validation
                elif action == "persist_recipe":
                    recipe = context.get("anti_crawl_recipe")
                    source_id = (input_payload or {}).get("source_id")
                    if not recipe:
                        step["output"] = {"persisted": False, "note": "没有配方需要保存"}
                    elif source_id and not context["_safe_trial"]:
                        from ..models.models import DataSource
                        source = await db.get(DataSource, int(source_id))
                        if source:
                            cfg = dict(source.selector_config or {})
                            cfg["scraper_recipe"] = recipe
                            cfg["scraper_recipe_validation"] = context.get("anti_crawl_validation")
                            source.selector_config = cfg
                            step["output"] = {"persisted": True, "source_id": source.id}
                        else:
                            step["output"] = {"persisted": False, "note": "指定的数据源不存在"}
                    else:
                        step["output"] = {
                            "persisted": False, "dry_run": True,
                            "note": "试运行不会写回具体数据源配置；真实新增/重新检测数据源时由 datacollection.py 落库",
                        }
                # ---- 政策匹配与岗位推荐闭环补充节点（policy_job_recommend_coze_v1）----
                elif action == "intent_classify":
                    intent = _intent_from_query(query)
                    context["intent"] = intent
                    step["output"] = intent
                elif action == "risk_control":
                    from .moderation_service import analyze_content_safety
                    text_to_check = str(context.get("llm_result") or query or "")
                    result = analyze_content_safety(text_to_check, source="workflow_advice")
                    step["output"] = {"risk_level": result.get("risk_level"), "blocked": result.get("blocked")}
                    if result.get("blocked"):
                        step["output"]["note"] = "生成内容命中风险规则，建议人工复核后再对外展示"
                elif action == "admin_observe":
                    step["output"] = {
                        "run_id": run.id, "workflow_code": workflow.code,
                        "observed_at": datetime.now(timezone.utc).isoformat(),
                    }
                # ---- 用户画像标签矩阵闭环（career_persona_matrix_v1）----
                elif action == "persona_ingest":
                    from ..workflows.persona_matrix.service import run_persona_workflow
                    data_type = str((input_payload or {}).get("event_type") or "chat_log")
                    raw_content = str((input_payload or {}).get("content") or query or "")
                    current_persona = (context.get("persona") or {}).get("raw") or {}
                    result = await run_persona_workflow(data_type, raw_content, current_persona=current_persona)
                    context["persona_matrix_result"] = result
                    step["output"] = {
                        "data_type": data_type,
                        "route_branch": result.get("route_branch"),
                        "noise_filtered": result.get("noise_filtered"),
                    }
                elif action == "persona_route":
                    result = context.get("persona_matrix_result") or {}
                    step["output"] = {"route_branch": result.get("route_branch"), "noise_filtered": result.get("noise_filtered")}
                elif action in ("persona_extract_chat", "persona_extract_search", "persona_extract_resume"):
                    expected_branch = {
                        "persona_extract_chat": "chat",
                        "persona_extract_search": "behavior",
                        "persona_extract_resume": "resume",
                    }[action]
                    result = context.get("persona_matrix_result") or {}
                    if result.get("noise_filtered") or result.get("route_branch") != expected_branch:
                        step["status"] = "not_applicable"
                        step["output"] = {"reason": f"本次事件命中的分支是 {result.get('route_branch')}，未走到该抽取节点"}
                    else:
                        step["output"] = {"extracted": result.get("extracted_entities")}
                elif action == "persona_normalize":
                    result = context.get("persona_matrix_result") or {}
                    if result.get("noise_filtered"):
                        step["status"] = "not_applicable"
                        step["output"] = {"reason": "本次事件被判定为噪声，未进入标签归一环节"}
                    else:
                        step["output"] = {"normalized": result.get("normalized_entities")}
                elif action == "persona_merge":
                    result = context.get("persona_matrix_result") or {}
                    step["output"] = {
                        "updated_tags_count": len(result.get("updated_tags") or {}),
                        "meta": (result.get("final_persona") or {}).get("meta"),
                    }
                elif action == "persona_sync":
                    result = context.get("persona_matrix_result") or {}
                    if context["_safe_trial"]:
                        step["output"] = {
                            "synced": False, "dry_run": True,
                            "final_persona_preview": result.get("final_persona"),
                            "note": "试运行不会写回真实用户画像；传 input_payload.commit_write=true 可真实写回",
                        }
                    else:
                        from ..workflows.persona_matrix.service import save_user_persona
                        await save_user_persona(db, user_id, result.get("final_persona") or {}, result.get("updated_tags") or {})
                        step["output"] = {"synced": True}
                elif action == "noop":
                    step["status"] = "noop"
                    step["output"] = {"note": "该节点为流程占位/收尾节点，按设计不执行真实逻辑"}
                # ---- Agent 生成的数据清洗方案（cleaning_rules.py 动态生成的 workflow_draft）----
                # 这类工作流由「清洗方案生成」页面按方案动态生成 5 个节点，与
                # /api/v1/datacollection/cleaning/workflow/{code}/run 复用同一套真实逻辑，
                # 保证不管管理员从哪个入口点"试运行"都会真实执行/如实汇报，而不是流程演示。
                elif action == "sample_review":
                    from sqlalchemy import or_ as _or_
                    from ..models.models import OddsCollectedRecord
                    rows = (
                        await db.execute(
                            select(OddsCollectedRecord)
                            .where(
                                OddsCollectedRecord.processed == False,  # noqa: E712
                                _or_(
                                    OddsCollectedRecord.raw_content.like('%"company"%'),
                                    OddsCollectedRecord.raw_content.like('%"salary_text"%'),
                                    OddsCollectedRecord.raw_content.like('%"salary"%'),
                                    OddsCollectedRecord.raw_content.like('%"education"%'),
                                ),
                            )
                            .order_by(OddsCollectedRecord.id.desc())
                            .limit(8)
                        )
                    ).scalars().all()
                    context["cleaning_agent_samples"] = rows
                    step["output"] = {
                        "pending_count": len(rows),
                        "preview": [(r.raw_content or "")[:200] for r in rows[:3]],
                    }
                elif action == "confirm_plan":
                    plan = (workflow.definition or {}).get("plan") if isinstance(workflow.definition, dict) else {}
                    plan = plan or {}
                    step["output"] = {
                        "recommended_toolkit": plan.get("recommended_toolkit"),
                        "summary": plan.get("summary"),
                        "quality_gates": plan.get("quality_gates"),
                        "note": "方案已在管理员保存该工作流时确认，此处回显已确认的方案快照",
                    }
                elif action == "run_internal_cleaning":
                    if context["_safe_trial"]:
                        rows = context.get("cleaning_agent_samples") or []
                        step["output"] = {
                            "dry_run": True,
                            "would_process": len(rows),
                            "note": "试运行不会真实清洗写库；传 input_payload.commit_write=true 可真实执行一批（最多 100 条）",
                        }
                    else:
                        from sqlalchemy import or_ as _or_
                        from .data_cleaning_router import create_cleaning_task, job_payload
                        from .rules_engine import batch_clean_with_rules
                        from ..models.models import OddsCollectedRecord
                        rows = (
                            await db.execute(
                                select(OddsCollectedRecord)
                                .where(
                                    OddsCollectedRecord.processed == False,  # noqa: E712
                                    _or_(
                                        OddsCollectedRecord.raw_content.like('%"company"%'),
                                        OddsCollectedRecord.raw_content.like('%"salary_text"%'),
                                        OddsCollectedRecord.raw_content.like('%"salary"%'),
                                        OddsCollectedRecord.raw_content.like('%"education"%'),
                                    ),
                                )
                                .limit(100)
                            )
                        ).scalars().all()
                        input_records = []
                        for record in rows:
                            payload = job_payload(record)
                            if not payload:
                                record.processed = True
                                continue
                            payload["_ods_id"] = record.id
                            input_records.append(payload)
                            record.processed = True
                        if not input_records:
                            step["output"] = {"total": 0, "cleaned": 0, "note": "当前没有待清洗的岗位类原始记录"}
                        else:
                            stats = await batch_clean_with_rules(db, input_records)
                            stats.pop("fingerprints", None)
                            context["cleaning_agent_stats"] = stats
                            gate = stats.get("quality_gate") or {}
                            if not gate.get("passed", True):
                                task = await create_cleaning_task(
                                    db, source_id=None, task_id=None, data_type="job",
                                    title=f"{workflow.name} 质检复核",
                                    reason=f"质量门禁未通过：errors {stats.get('errors', 0)}/{stats.get('total', 0)}，rejected {stats.get('rejected_non_job', 0)}",
                                    samples=stats.get("failed_samples") or stats.get("rejected_samples") or [],
                                    priority="high",
                                )
                                await db.flush()
                                stats["cleaning_task_id"] = task.id
                            step["output"] = {
                                k: stats.get(k) for k in ("total", "cleaned", "duplicates_skipped", "rejected_non_job", "errors", "cleaning_task_id")
                            }
                elif action == "handoff_external_cleaning":
                    definition = workflow.definition if isinstance(workflow.definition, dict) else {}
                    artifacts = definition.get("artifacts") or {}
                    plan = definition.get("plan") or {}
                    step["output"] = {
                        "execution_mode": "external_handoff",
                        "recommended_toolkit": plan.get("recommended_toolkit"),
                        "has_yaml_config": bool(artifacts.get("yaml_config")),
                        "has_toml_config": bool(artifacts.get("toml_config")),
                        "has_runner_script": bool(artifacts.get("runner_script")),
                        "note": "该方案交付到外部批处理工具执行（如 Data-Juicer/Dolma/TextDedup），不在本平台内运行，需下载配置/脚本后在对应环境执行",
                    }
                elif action == "inspect_result":
                    stats = context.get("cleaning_agent_stats")
                    if not stats:
                        step["output"] = {"note": "没有可检查的清洗结果（试运行安全模式/外部交付分支，或本批没有可清洗记录）"}
                    else:
                        gate = stats.get("quality_gate") or {}
                        step["output"] = {"quality_gate_passed": gate.get("passed"), "cleaned": stats.get("cleaned"), "errors": stats.get("errors")}
                elif action == "business_sync":
                    stats = context.get("cleaning_agent_stats")
                    if not stats or not stats.get("cleaned"):
                        step["output"] = {"synced": False, "note": "没有新清洗入库的记录需要回流知识库"}
                    elif context["_safe_trial"]:
                        step["output"] = {"synced": False, "dry_run": True, "note": "试运行不会真实回流知识库"}
                    else:
                        from .knowledge_index_service import index_jobs
                        result = await index_jobs(db, limit=max(int(stats.get("cleaned") or 0), 1), only_missing=True)
                        step["output"] = {"synced": True, "indexed_job_chunks": result}
                elif str(node.get("type") or "").strip().lower() == "manual":
                    # 未声明具体 action、但节点类型是人工审核类：按设计不自动执行，
                    # 不应算作"未接入真实逻辑"的缺口。
                    step["status"] = "manual_pending"
                    step["output"] = {"note": "该节点需要人工判断处理，按设计不自动执行"}
                else:
                    # 该节点声明的 action 确实还没有接入通用执行引擎的真实逻辑，
                    # 明确标记为 skipped（而不是 success），避免管理员误以为节点已真正执行。
                    step["status"] = "skipped"
                    step["output"] = {"skipped": True, "reason": f"unsupported action {action}"}
                step["duration_ms"] = int((datetime.now(timezone.utc) - node_started).total_seconds() * 1000)
                steps.append(step)
            except Exception as node_exc:  # noqa: BLE001
                step["status"] = "failed"
                step["error"] = str(node_exc)[:500]
                step["duration_ms"] = int((datetime.now(timezone.utc) - node_started).total_seconds() * 1000)
                steps.append(step)
                raise

        policies = context.get("knowledge_hits") or []
        jobs = context.get("matched_jobs") or []
        gaps = context.get("skill_gaps") or []
        advice = context.get("llm_result") or _build_advice(query, context.get("profile") or {}, policies, jobs, gaps)
        # 只有 status=="skipped"（动作确实没接入真实逻辑）才算真正的缺口；
        # manual_pending（人工审核环节）、noop（占位/收尾节点）、not_applicable
        # （本次输入没有走到的条件分支）都是按设计如此，不应计入"未接入"提示，
        # 否则会把设计上就该如此的节点也吓唬成 bug。
        skipped_steps = len([item for item in steps if item.get("status") == "skipped"])
        manual_steps = len([item for item in steps if item.get("status") == "manual_pending"])
        not_applicable_steps = len([item for item in steps if item.get("status") == "not_applicable"])
        noop_steps = len([item for item in steps if item.get("status") == "noop"])
        admin_summary = {
            "workflow_code": workflow.code,
            "trigger_mode": trigger_mode,
            "node_count": len(nodes),
            "success_steps": len([item for item in steps if item.get("status") == "success"]),
            "skipped_steps": skipped_steps,
            "manual_steps": manual_steps,
            "not_applicable_steps": not_applicable_steps,
            "noop_steps": noop_steps,
            "dry_run": context.get("_safe_trial", False),
            "rag_hit_count": len(policies),
            "job_hit_count": len(jobs),
            "business_module": "resume" if context.get("resume_optimization") else workflow.code,
            "score": (context.get("resume_optimization") or {}).get("score"),
            "executor": "generic_v1",
        }
        output = {
            "natural_language_advice": advice,
            "result": context.get("resume_optimization"),
            "context": {
                "profile": context.get("profile") or {},
                "knowledge_hits": policies,
                "matched_jobs": jobs,
                "skill_gaps": gaps,
                "resume": context.get("resume_data"),
                "target": context.get("target_label"),
                "persona_process_result": context.get("persona_process_result"),
            },
            "steps": steps,
            "admin_summary": admin_summary,
            "run_id": run.id,
        }
        message_parts = []
        if skipped_steps:
            message_parts.append(f"{skipped_steps}/{len(nodes)} 个节点尚未接入真实执行逻辑（仅做流程演示）")
        if manual_steps:
            message_parts.append(f"{manual_steps} 个节点是人工审核环节，按设计不自动执行")
        if not_applicable_steps:
            message_parts.append(f"{not_applicable_steps} 个节点本次未命中条件分支，按设计跳过")
        if context.get("_safe_trial") and any(
            isinstance(item.get("output"), dict) and item["output"].get("dry_run") for item in steps
        ):
            message_parts.append("试运行为安全演示模式，涉及写库的步骤未真实提交，可传 input_payload.commit_write=true 后重跑以真实执行")
        if message_parts:
            output["run_message"] = "运行完成，" + "；".join(message_parts)
        run.status = "success"
        run.output_payload = output
        run.admin_summary = admin_summary
        run.finished_at = datetime.now(timezone.utc)
        await db.commit()
        return output
    except Exception as exc:
        run.status = "failed"
        run.output_payload = {"steps": steps, "context": {key: _clip(value) for key, value in context.items() if key != "user"}}
        run.admin_summary = {
            "workflow_code": workflow.code,
            "trigger_mode": trigger_mode,
            "node_count": len(nodes),
            "success_steps": len([item for item in steps if item.get("status") == "success"]),
            "executor": "generic_v1",
        }
        run.error_message = str(exc)[:1000]
        run.finished_at = datetime.now(timezone.utc)
        await db.commit()
        raise


async def run_workflow_by_code(
    db: AsyncSession,
    *,
    code: str,
    user_id: int,
    query: str,
    trigger_mode: str = "agent_panel",
    room_id: int | None = None,
    input_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if code == POLICY_JOB_WORKFLOW_CODE:
        return await run_policy_job_workflow(
            db,
            user_id=user_id,
            query=query,
            trigger_mode=trigger_mode,
            room_id=room_id,
        )
    workflow = await get_workflow_by_code(db, code)
    if code == RESUME_OPTIMIZATION_WORKFLOW_CODE:
        workflow = await ensure_business_workflow(db, code)
    elif not workflow and code in AI_BUSINESS_WORKFLOW_SPECS:
        workflow = await ensure_business_workflow(db, code)
    if not workflow:
        raise ValueError("workflow definition missing")
    return await run_configured_workflow(
        db,
        workflow=workflow,
        user_id=user_id,
        query=query,
        trigger_mode=trigger_mode,
        room_id=room_id,
        input_payload=input_payload,
    )


async def run_policy_job_workflow(
    db: AsyncSession,
    *,
    user_id: int,
    query: str,
    trigger_mode: str = "agent_panel",
    room_id: int | None = None,
) -> dict[str, Any]:
    started_at = datetime.now(timezone.utc)
    workflow = await get_workflow_by_code(db, POLICY_JOB_WORKFLOW_CODE)
    if not workflow:
        db.add(WorkflowDefinition(
            code=POLICY_JOB_WORKFLOW_CODE,
            name="政策匹配与岗位推荐闭环",
            workflow_type="integration",
            source="coze",
            version="1.0.0",
            description="从当前用户画像和问题出发，检索政策/岗位知识库，生成岗位与政策建议，并把交互沉淀回画像事件。",
            trigger_modes=["chat_mention", "agent_panel", "admin_manual", "batch"],
            definition=POLICY_JOB_DEFINITION,
            mermaid=POLICY_JOB_MERMAID,
            status="active",
        ))
        await db.flush()
        workflow = await get_workflow_by_code(db, POLICY_JOB_WORKFLOW_CODE)
    if not workflow:
        raise RuntimeError("workflow definition missing")

    run = WorkflowRun(
        workflow_id=workflow.id,
        user_id=user_id,
        trigger_mode=trigger_mode,
        room_id=room_id,
        input_payload={"query": query},
        status="running",
        started_at=started_at,
    )
    db.add(run)
    await db.flush()

    try:
        user = await db.get(User, user_id)
        if not user:
            raise ValueError("user not found")
        intent = _intent_from_query(query)
        persona = await _load_persona(db, user)
        chat_history = await _recent_chat_history(db, user_id, room_id)
        profile = persona["profile"]
        enriched_query = " ".join([
            query,
            str(profile.get("target_city") or ""),
            str(profile.get("target_position") or ""),
            str(profile.get("major") or ""),
            " ".join(str(item) for item in profile.get("skills") or []),
        ])
        policies = await search_knowledge(db, enriched_query, top_k=5, source_types=["article", "ods", "user_event"])
        jobs = await _match_jobs(db, query, profile)
        gaps = _skill_gaps(profile, jobs)

        advice = _build_advice(query, profile, policies, jobs, gaps)
        if policies or jobs:
            try:
                context = "\n".join(f"- {p['title']}: {p['content'][:180]}" for p in policies[:4])
                job_context = "\n".join(f"- {j['title']}@{j['company']}，匹配分 {j['score']}" for j in jobs[:4])
                llm_text = await llm_service.chat(
                    messages=[{
                        "role": "user",
                        "content": (
                            "请基于用户画像、政策证据和岗位候选，生成一段简洁中文建议。"
                            "不要编造未给出的政策。\n"
                            f"用户问题：{query}\n画像：{profile}\n政策证据：\n{context}\n岗位候选：\n{job_context}"
                        ),
                    }],
                    temperature=0.3,
                    source="workflow",
                )
                if llm_text:
                    advice = llm_text
            except Exception as exc:  # noqa: BLE001
                print(f"[workflow] recommendation llm fallback: {exc}")

        confidence = "high" if policies and jobs else "medium" if policies or jobs else "low"
        warnings = []
        if not policies:
            warnings.append("政策知识库未命中强相关资料，政策建议置信度较低。")
        if not jobs:
            warnings.append("岗位库未匹配到强相关岗位，请补充目标城市或岗位方向。")

        # 风险控制（对应 mermaid 里的「风险控制」节点）：AI 生成的建议文本也要过一遍
        # 内容安全规则，避免联系方式/违规词等被当作"官方建议"发给用户。
        from .moderation_service import analyze_content_safety
        risk_check = analyze_content_safety(advice, source="workflow_policy_job_advice")
        if risk_check.get("blocked"):
            warnings.append("AI 生成的建议命中内容安全规则，已替换为保守版本，请管理员复核。")
            advice = _build_advice(query, profile, policies, jobs, gaps)

        structured = {
            "recommended_jobs": jobs,
            "matched_policies": policies,
            "skill_gaps": gaps,
            "next_actions": [
                "确认目标城市和岗位方向",
                "查看命中政策的申领条件和材料",
                "优先补齐高优先级技能差距",
                "投递匹配分最高的岗位并记录反馈",
            ],
            "evidence_sources": [
                {"source_type": p["source_type"], "source_id": p["source_id"], "title": p["title"], "score": p["score"]}
                for p in policies
            ],
            "confidence": confidence,
            "warnings": warnings,
        }
        admin_summary = {
            "workflow_code": workflow.code,
            "trigger_mode": trigger_mode,
            "intent": intent,
            "persona_exists": persona["exists"],
            "rag_hit_count": len(policies),
            "job_hit_count": len(jobs),
            "chat_context_count": len(chat_history),
            "confidence": confidence,
            "risk_level": risk_check.get("risk_level"),
            # 管理端观测：本次运行会落一条 WorkflowRun + admin_summary，管理员在
            # 工作流运行记录里就能观测到每次调用的画像命中/风控结果，这就是
            # mermaid 图上「管理端观测」节点的真实实现，不需要额外的空跑步骤。
            "observed_at": datetime.now(timezone.utc).isoformat(),
        }
        output = {
            "natural_language_advice": advice,
            "structured_recommendations": structured,
            "matched_policies": policies,
            "recommended_jobs": jobs,
            "skill_gaps": gaps,
            "evidence_sources": structured["evidence_sources"],
            "confidence": confidence,
            "warnings": warnings,
            "admin_summary": admin_summary,
            "run_id": run.id,
        }

        event = await record_user_event(
            db,
            user_id=user_id,
            event_type="workflow_policy_job_recommend",
            content=query,
            source="workflow",
            source_id=str(run.id),
            metadata={
                "workflow_code": workflow.code,
                "trigger_mode": trigger_mode,
                "room_id": room_id,
                "visible_in": "workflow_runs",
                "rag_hit_count": len(policies),
                "job_hit_count": len(jobs),
            },
            immediate=False,
            auto_process=False,
            commit=False,
        )
        try:
            await process_user_events(db, user_id=user_id, limit=8)
        except Exception as exc:  # noqa: BLE001
            event.process_error = str(exc)[:500]

        run.status = "success"
        run.output_payload = output
        run.admin_summary = admin_summary
        run.finished_at = datetime.now(timezone.utc)
        await db.commit()
        return output
    except Exception as exc:
        run.status = "failed"
        run.error_message = str(exc)[:1000]
        run.finished_at = datetime.now(timezone.utc)
        await db.commit()
        raise
