"""Career-Persona-Matrix workflow registration."""
from __future__ import annotations

from typing import Any

from ..registry import workflow_registry
from .service import run_persona_workflow


@workflow_registry.register(
    name="career_persona_matrix",
    description="Analyze and incrementally update a user persona from chat, resume, search, or action data.",
)
async def career_persona_matrix(**kwargs: Any) -> dict[str, Any]:
    return await run_persona_workflow(**kwargs)


__all__ = ["career_persona_matrix", "run_persona_workflow"]

