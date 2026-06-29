"""Small workflow registry used by agent skills and future integrations."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable


WorkflowHandler = Callable[..., Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class WorkflowDefinition:
    name: str
    description: str
    handler: WorkflowHandler


class WorkflowRegistry:
    def __init__(self) -> None:
        self._workflows: dict[str, WorkflowDefinition] = {}

    def register(self, name: str, description: str) -> Callable[[WorkflowHandler], WorkflowHandler]:
        def decorator(handler: WorkflowHandler) -> WorkflowHandler:
            self._workflows[name] = WorkflowDefinition(
                name=name,
                description=description,
                handler=handler,
            )
            return handler

        return decorator

    def get(self, name: str) -> WorkflowDefinition | None:
        return self._workflows.get(name)

    def list_workflows(self) -> list[dict[str, str]]:
        return [
            {"name": item.name, "description": item.description}
            for item in self._workflows.values()
        ]

    async def execute(self, name: str, **kwargs: Any) -> dict[str, Any]:
        workflow = self.get(name)
        if workflow is None:
            return {"result": "error", "summary": f"Workflow '{name}' not found"}
        return await workflow.handler(**kwargs)


workflow_registry = WorkflowRegistry()

