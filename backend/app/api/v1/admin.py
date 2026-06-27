"""系统设置 API 路由"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from typing import Optional

from ...db.database import get_db, async_session_factory
from ...core.security import require_admin
from ...core.config import settings as app_settings
from ...core import runtime_settings
from ...skills.registry import registry

router = APIRouter(prefix="/api/v1/admin", tags=["系统管理"])


# ----- 技能管理 -----

@router.get("/skills")
async def list_skills(
    admin: dict = Depends(require_admin),
):
    """获取所有已注册技能列表（含描述和参数schema）"""
    skills = registry.list_skills()
    return {"code": 200, "data": skills}


class SkillRegisterRequest(BaseModel):
    name: str
    description: str
    parameters: dict = {}
    code: str = ""


@router.post("/skills")
async def register_skill(
    body: SkillRegisterRequest,
    admin: dict = Depends(require_admin),
):
    """注册新技能到SkillRegistry
    
    如果已存在同名技能则跳过。code 字段为 Python async handler 源码，
    函数签名必须为: async def handler(**kwargs) -> dict
    """
    if registry.get_skill(body.name):
        return {"code": 400, "message": f"技能 '{body.name}' 已存在"}

    # 编译验证Python代码
    if body.code:
        try:
            compile(body.code, "<skill>", "exec")
        except SyntaxError as e:
            return {"code": 400, "message": f"代码语法错误: {e}"}

    # 注册到registry
    registry.register_dynamic(
        name=body.name,
        description=body.description,
        parameters_schema=body.parameters,
        code=body.code,
    )

    return {"code": 200, "message": f"技能 '{body.name}' 注册成功"}


@router.delete("/skills/{skill_name}")
async def unregister_skill(
    skill_name: str,
    admin: dict = Depends(require_admin),
):
    """删除已注册的技能"""
    if not registry.get_skill(skill_name):
        raise HTTPException(status_code=404, detail=f"技能 '{skill_name}' 不存在")
    registry.unregister(skill_name)
    return {"code": 200, "message": f"技能 '{skill_name}' 已删除"}


# ----- 系统设置（持久化到 system_settings 表）-----

class SystemSettingsRequest(BaseModel):
    settings: dict


@router.get("/settings")
async def get_settings(
    admin: dict = Depends(require_admin),
):
    """获取系统配置（含 API Key 是否已配置的状态，但不回显明文）"""
    data = runtime_settings.all_settings()
    data["deepseek_key_set"] = bool(app_settings.DEEPSEEK_API_KEY)
    data["kimi_key_set"] = bool(app_settings.KIMI_API_KEY)
    data["ollama_base_url"] = app_settings.OLLAMA_BASE_URL
    data["ollama_default_model"] = app_settings.OLLAMA_MODEL
    data["ollama_embedding_model"] = app_settings.OLLAMA_EMBEDDING_MODEL or ""
    return {"code": 200, "data": data}


@router.get("/ollama/status")
async def ollama_status(
    admin: dict = Depends(require_admin),
):
    """检测 Ollama 本地服务是否在线及已安装模型。"""
    from ...ai.llm_service import llm_service
    status = await llm_service.check_ollama_status()
    return {"code": 200, "data": status}


@router.put("/settings")
async def update_settings(
    body: SystemSettingsRequest,
    admin: dict = Depends(require_admin),
):
    """更新并持久化系统配置（provider/模型等切换立即生效）"""
    data = await runtime_settings.set_many(async_session_factory, body.settings)
    return {"code": 200, "message": "设置已更新", "data": data}


# ----- 群组匹配规则 -----

@router.get("/matching-rules")
async def get_matching_rules(
    admin: dict = Depends(require_admin),
):
    """获取群组自动匹配配置"""
    return {"code": 200, "data": {
        "enabled": runtime_settings.get("enable_auto_group_match", True),
        "match_tags": runtime_settings.get("auto_match_tags", []),
    }}


@router.put("/matching-rules")
async def update_matching_rules(
    body: dict,
    admin: dict = Depends(require_admin),
):
    """更新群组匹配规则"""
    updates = {}
    if "enabled" in body:
        updates["enable_auto_group_match"] = body["enabled"]
    if "match_tags" in body:
        updates["auto_match_tags"] = body["match_tags"]
    await runtime_settings.set_many(async_session_factory, updates)
    return {"code": 200, "message": "匹配规则已更新"}


# ----- 系统日志（简化） -----

@router.get("/logs")
async def get_system_logs(
    limit: int = 100,
    admin: dict = Depends(require_admin),
):
    """获取系统操作日志（采集任务日志摘要）"""
    from ...models.models import CollectionTask
    from ...db.database import async_session_factory

    async with async_session_factory() as db:
        result = await db.execute(
            select(CollectionTask)
            .order_by(CollectionTask.created_at.desc())
            .limit(limit)
        )
        tasks = result.scalars().all()
        return {"code": 200, "data": [
            {
                "id": t.id,
                "source_id": t.source_id,
                "status": t.status,
                "records_found": t.records_found,
                "records_inserted": t.records_inserted,
                "error_message": t.error_message,
                "started_at": str(t.started_at) if t.started_at else None,
                "finished_at": str(t.finished_at) if t.finished_at else None,
            }
            for t in tasks
        ]}
