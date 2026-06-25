"""系统设置 API 路由"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from typing import Optional

from ...db.database import get_db
from ...core.security import require_admin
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


# ----- 系统设置 -----

SETTINGS_DEFAULTS = {
    "system_name": "数智管理 - 大学生职业发展平台",
    "api_provider": "deepseek",
    "api_model": "deepseek-chat",
    "scraper_timeout": 30,
    "max_group_members": 100,
    "enable_auto_group_match": True,
    "auto_match_tags": ["target_city", "target_position", "major"],
}

# In-memory settings store (would be DB in production)
_system_settings = dict(SETTINGS_DEFAULTS)


class SystemSettingsRequest(BaseModel):
    settings: dict


@router.get("/settings")
async def get_settings(
    admin: dict = Depends(require_admin),
):
    """获取系统配置"""
    return {"code": 200, "data": _system_settings}


@router.put("/settings")
async def update_settings(
    body: SystemSettingsRequest,
    admin: dict = Depends(require_admin),
):
    """更新系统配置"""
    for key, value in body.settings.items():
        if key in SETTINGS_DEFAULTS:
            _system_settings[key] = value
    return {"code": 200, "message": "设置已更新", "data": _system_settings}


# ----- 群组匹配规则 -----

@router.get("/matching-rules")
async def get_matching_rules(
    admin: dict = Depends(require_admin),
):
    """获取群组自动匹配配置"""
    return {"code": 200, "data": {
        "enabled": _system_settings.get("enable_auto_group_match", True),
        "match_tags": _system_settings.get("auto_match_tags", []),
    }}


@router.put("/matching-rules")
async def update_matching_rules(
    body: dict,
    admin: dict = Depends(require_admin),
):
    """更新群组匹配规则"""
    if "enabled" in body:
        _system_settings["enable_auto_group_match"] = body["enabled"]
    if "match_tags" in body:
        _system_settings["auto_match_tags"] = body["match_tags"]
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
