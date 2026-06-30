"""Smoke checks for protected system workflows and resume workflow wiring."""
from app.models.models import WorkflowDefinition
from app.services.workflow_service import (
    PERSONA_WORKFLOW_CODE,
    RESUME_OPTIMIZATION_DEFINITION,
    RESUME_OPTIMIZATION_WORKFLOW_CODE,
    _definition_has_action,
    workflow_is_system_protected,
)


def main() -> None:
    persona = WorkflowDefinition(
        code=PERSONA_WORKFLOW_CODE,
        name="persona",
        workflow_type="system",
        definition={"system_protected": True},
        status="active",
    )
    assert workflow_is_system_protected(persona)

    resume = WorkflowDefinition(
        code=RESUME_OPTIMIZATION_WORKFLOW_CODE,
        name="resume",
        workflow_type="agentic_business",
        definition=RESUME_OPTIMIZATION_DEFINITION,
        status="active",
    )
    assert workflow_is_system_protected(resume)
    for action in (
        "load_resume",
        "load_target_job",
        "rag_search",
        "optimize_resume",
        "save_resume_feedback",
        "record_event",
        "process_persona",
    ):
        assert _definition_has_action(resume.definition, action), action

    print("workflow resume checks passed")


if __name__ == "__main__":
    main()
