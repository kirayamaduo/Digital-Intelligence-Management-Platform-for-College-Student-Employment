# Workflows

This directory is the shared home for imported or native workflow adapters.

## Layout

- `registry.py`: the central workflow registry.
- `<workflow_name>/`: one workflow adapter per directory.
- `<workflow_name>/config/`: prompts, model configs, schemas, or other workflow-owned config files.
- `<workflow_name>/service.py`: workflow runtime adapter used by API routes, skills, workers, or scheduled jobs.

## Registration

Each workflow package should register itself in `__init__.py`:

```python
from ..registry import workflow_registry
from .service import run_workflow


@workflow_registry.register("workflow_name", "What this workflow does")
async def workflow_name(**kwargs):
    return await run_workflow(**kwargs)
```

Agent tools should call workflows through `workflow_registry.execute(...)` instead of importing a workflow implementation directly, unless they need workflow-specific persistence helpers.

