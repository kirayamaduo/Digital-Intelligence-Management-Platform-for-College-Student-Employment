"""数字员工 - 技能注册表"""
from typing import Callable, Awaitable, Optional
from dataclasses import dataclass

SkillFunc = Callable[..., Awaitable[dict]]


class DynamicSkillRegistrationDisabled(RuntimeError):
    """Runtime source-code registration is intentionally unsupported."""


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
        """Reject runtime code registration.

        Skills are executable server capabilities and therefore must be
        reviewed, committed and imported from ``builtin_skills.py``.  Keeping
        this method as a hard failure also protects non-HTTP callers.
        """
        raise DynamicSkillRegistrationDisabled(
            "动态技能注册已禁用；仅允许代码库内预注册技能"
        )

    def unregister(self, name: str):
        """Remove a registered skill by name."""
        self._skills.pop(name, None)


# Global singleton registry
registry = SkillRegistry()
