"""数字员工 - 技能注册表"""
from typing import Any, Callable, Awaitable, Optional
from dataclasses import dataclass, field
import json

SkillFunc = Callable[..., Awaitable[dict]]


@dataclass
class SkillDefinition:
    """技能定义 - 描述一个可被Agent调用的工具"""

    name: str
    description: str
    parameters_schema: dict
    handler: SkillFunc


class SkillRegistry:
    """技能注册表 - 管理所有可用的Agent工具"""

    def __init__(self):
        self._skills: dict[str, SkillDefinition] = {}

    def register(self, name: str, description: str, parameters_schema: dict):
        """Decorator to register a skill function.

        Usage::

            @registry.register(
                name="my_skill",
                description="Does something useful",
                parameters_schema={...},
            )
            async def my_skill(param1: str) -> dict:
                ...
        """

        def decorator(func: SkillFunc):
            self._skills[name] = SkillDefinition(
                name=name,
                description=description,
                parameters_schema=parameters_schema,
                handler=func,
            )
            return func

        return decorator

    def get_skill(self, name: str) -> Optional[SkillDefinition]:
        """Look up a skill by name."""
        return self._skills.get(name)

    def list_skills(self) -> list[dict]:
        """Return a serialisable list of all registered skills."""
        return [
            {
                "name": s.name,
                "description": s.description,
                "parameters": s.parameters_schema,
            }
            for s in self._skills.values()
        ]

    async def execute(self, name: str, **kwargs) -> dict:
        """Execute a registered skill by name with the given keyword arguments."""
        skill = self.get_skill(name)
        if not skill:
            return {"error": f"Skill '{name}' not found"}
        return await skill.handler(**kwargs)

    def register_dynamic(
        self,
        name: str,
        description: str,
        parameters_schema: dict,
        code: str = "",
    ):
        """Register a dynamically-defined skill from admin UI.

        ``code`` should contain a Python async function ``handler``
        that accepts parameters matching ``parameters_schema``.
        """
        if code:
            # Compile and wrap the user code
            namespace: dict[str, Any] = {}
            exec(compile(code, f"<skill:{name}>", "exec"), namespace)

            if "handler" not in namespace:
                # Wrap in an auto-generated handler
                async def auto_handler(**kw: Any) -> dict:
                    # Try calling a user-defined handler
                    return {"result": f"Skill '{name}' executed with {kw}"}

                handler: SkillFunc = auto_handler
            else:
                handler = namespace["handler"]
        else:
            # 没有代码的占位技能
            async def placeholder(**kw: Any) -> dict:
                return {"result": f"技能 '{name}' 被调用，参数: {kw}", "note": "无处理逻辑，请联系管理员配置代码"}

            handler = placeholder

        # Wrap in SkillDefinition
        self._skills[name] = SkillDefinition(
            name=name,
            description=description,
            parameters_schema=parameters_schema,
            handler=handler,
        )

    def unregister(self, name: str):
        """Remove a registered skill by name."""
        self._skills.pop(name, None)


# Global singleton registry
registry = SkillRegistry()
