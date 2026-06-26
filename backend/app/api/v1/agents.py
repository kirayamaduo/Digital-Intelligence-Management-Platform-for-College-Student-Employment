"""Agent management routes — /api/v1/agents"""

import asyncio

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...db.database import get_db
from ...models.models import Agent as AgentModel
from ...schemas.schemas import AgentCreate, AgentUpdate, AgentOut, ApiResponse
from ...core.security import require_admin, get_current_user

router = APIRouter(prefix="/api/v1/agents", tags=["数字员工管理"])


def _agent_to_dict(agent: AgentModel) -> dict:
    return {
        "id": agent.id,
        "name": agent.name,
        "role_type": agent.role_type,
        "system_prompt": agent.system_prompt,
        "skills": agent.skills,
        "status": agent.status,
        "model": agent.model,
        "created_at": agent.created_at,
    }


@router.get("", response_model=ApiResponse)
async def list_agents(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """获取数字员工列表。管理员看全部，普通用户仅看启用员工。"""
    stmt = select(AgentModel).order_by(AgentModel.created_at.desc())
    if current_user.get("role") != "admin":
        stmt = stmt.where(AgentModel.status == "active")
    result = await db.execute(stmt)
    agents = result.scalars().all()
    return ApiResponse(data=[_agent_to_dict(a) for a in agents])


@router.post("", response_model=ApiResponse, )
async def create_agent(
    body: AgentCreate,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """创建数字员工"""
    agent = AgentModel(
        name=body.name,
        role_type=body.role_type,
        system_prompt=body.system_prompt or "",
        skills=body.skills or [],
        model=body.model,
    )
    db.add(agent)
    await db.commit()
    await db.refresh(agent)
    return ApiResponse(code=200, message="创建成功", data=_agent_to_dict(agent))


@router.put("/{agent_id}", response_model=ApiResponse)
async def update_agent(
    agent_id: int,
    body: AgentUpdate,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """更新数字员工信息"""
    result = await db.execute(select(AgentModel).where(AgentModel.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent:
        return ApiResponse(code=404, message="Agent不存在")

    if body.name is not None:
        agent.name = body.name
    if body.system_prompt is not None:
        agent.system_prompt = body.system_prompt
    if body.skills is not None:
        agent.skills = body.skills
    if body.status is not None:
        agent.status = body.status
    if body.model is not None:
        agent.model = body.model

    await db.commit()
    await db.refresh(agent)
    return ApiResponse(message="更新成功", data=_agent_to_dict(agent))


@router.delete("/{agent_id}", response_model=ApiResponse)
async def delete_agent(
    agent_id: int,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(require_admin),
):
    """删除数字员工"""
    result = await db.execute(select(AgentModel).where(AgentModel.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent:
        return ApiResponse(code=404, message="Agent不存在")

    await db.delete(agent)
    await db.commit()
    return ApiResponse(message="删除成功")


@router.post("/{agent_id}/talk", response_model=ApiResponse)
async def talk_to_agent(
    agent_id: int,
    body: dict,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """与数字员工对话（调用真实LLM API + Function Calling能力）
    
    系统会自动注入Agent绑定的Skills作为LLM的function calling工具，
    让Agent可以实时查询数据库、分析消息等。
    """
    # 查询Agent
    result = await db.execute(select(AgentModel).where(AgentModel.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent:
        return ApiResponse(code=404, message="Agent不存在")
    if agent.status != "active":
        return ApiResponse(code=400, message="该Agent当前不可用")

    message = body.get("message", "")
    if not message.strip():
        return ApiResponse(code=400, message="消息不能为空")

    # 获取用户画像数据
    from ...models.models import User
    user_result = await db.execute(select(User).where(User.id == int(current_user["sub"])))
    user = user_result.scalar_one_or_none()

    # 构建用户画像上下文
    profile_context = ""
    if user and any([user.major, user.target_position, user.target_city, user.current_stage]):
        parts = []
        if user.major: parts.append(f"专业：{user.major}")
        if user.target_position: parts.append(f"目标岗位：{user.target_position}")
        if user.target_city: parts.append(f"目标城市：{user.target_city}")
        if user.current_stage: parts.append(f"当前阶段：{user.current_stage}")
        profile_context = f"\n用户画像信息：{'，'.join(parts)}"

    # 构建对话消息
    system_content = agent.system_prompt or f"你是{agent.name}，一个专注于{agent.role_type}的AI助手。"
    system_content += f"\n你的角色类型是{agent.role_type}。请基于你的专业领域回答用户问题。"
    if profile_context:
        system_content += profile_context
    system_content += "\n请用中文、专业且友好的语气回答。"
    system_content += "\n\n你有以下工具可以使用。当用户询问数据或需要分析时，使用对应的工具来获取信息。"

    messages = [
        {"role": "system", "content": system_content},
        {"role": "user", "content": message},
    ]

    # 获取Agent绑定的Skills，转为LLM tools格式
    from ...skills.registry import registry as skill_registry
    available_skills = skill_registry.list_skills()
    
    # 过滤：只传Agent配置的技能
    agent_skills = agent.skills or []
    tools = []
    for skill in available_skills:
        if not agent_skills or skill["name"] in agent_skills:
            tools.append({
                "type": "function",
                "function": {
                    "name": skill["name"],
                    "description": skill["description"],
                    "parameters": skill.get("parameters", {}),
                },
            })

    # 调用LLM（含Function Calling支持）
    from ...ai.llm_service import llm_service
    reply = await llm_service.chat(
        messages=messages,
        provider="deepseek",
        temperature=agent.temperature or 0.7,
        tools=tools if tools else None,
    )

    return ApiResponse(data={"reply": reply})
