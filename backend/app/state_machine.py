from __future__ import annotations

VALID_STATES: tuple[str, ...] = (
    "IDEA",
    "DRAFT",
    "RESEARCHING",
    "RESEARCH_REVIEW",
    "SCRIPT_DRAFT",
    "SCRIPT_APPROVED",
    "PRODUCTION_READY",
    "PROCESSING",
    "RENDERING",
    "QC_PENDING",
    "QC_FAILED",
    "QC_PASSED",
    "AWAITING_APPROVAL",
    "PENDING_APPROVAL",
    "APPROVED",
    "SCHEDULED",
    "PUBLISHING",
    "PUBLISHED",
    "PUBLISH_FAILED",
    "ARCHIVED",
)

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "IDEA": {"DRAFT", "RESEARCHING", "ARCHIVED"},
    "DRAFT": {"PROCESSING", "RESEARCHING", "SCRIPT_DRAFT", "ARCHIVED"},
    "RESEARCHING": {"RESEARCH_REVIEW", "SCRIPT_DRAFT", "PROCESSING", "ARCHIVED"},
    "RESEARCH_REVIEW": {"RESEARCHING", "SCRIPT_DRAFT", "ARCHIVED"},
    "SCRIPT_DRAFT": {"SCRIPT_APPROVED", "RESEARCHING", "PROCESSING", "ARCHIVED"},
    "SCRIPT_APPROVED": {"PRODUCTION_READY", "PROCESSING", "SCRIPT_DRAFT", "ARCHIVED"},
    "PRODUCTION_READY": {"RENDERING", "PROCESSING", "SCRIPT_DRAFT", "QC_PENDING", "ARCHIVED"},
    "PROCESSING": {"QC_PENDING", "RENDERING", "QC_FAILED", "DRAFT", "ARCHIVED"},
    "RENDERING": {"QC_PENDING", "QC_FAILED", "PRODUCTION_READY", "PROCESSING", "ARCHIVED"},
    "QC_PENDING": {"QC_PASSED", "QC_FAILED", "ARCHIVED"},
    "QC_FAILED": {"PRODUCTION_READY", "PROCESSING", "SCRIPT_DRAFT", "RENDERING", "QC_PENDING", "ARCHIVED"},
    "QC_PASSED": {"AWAITING_APPROVAL", "PENDING_APPROVAL", "QC_PENDING", "ARCHIVED"},
    "AWAITING_APPROVAL": {"APPROVED", "SCRIPT_DRAFT", "DRAFT", "PRODUCTION_READY", "QC_PENDING", "ARCHIVED"},
    "PENDING_APPROVAL": {"APPROVED", "SCRIPT_DRAFT", "DRAFT", "PROCESSING", "PRODUCTION_READY", "QC_PENDING", "ARCHIVED"},
    "APPROVED": {"SCHEDULED", "PUBLISHING", "AWAITING_APPROVAL", "PENDING_APPROVAL", "ARCHIVED"},
    "SCHEDULED": {"PUBLISHING", "APPROVED", "AWAITING_APPROVAL", "PENDING_APPROVAL", "ARCHIVED"},
    "PUBLISHING": {"PUBLISHED", "PUBLISH_FAILED"},
    "PUBLISH_FAILED": {"SCHEDULED", "PUBLISHING", "AWAITING_APPROVAL", "PENDING_APPROVAL", "ARCHIVED"},
    "PUBLISHED": {"ARCHIVED"},
    "ARCHIVED": set(),
}


class InvalidStateTransitionError(ValueError):
    pass


def validate_transition(from_state: str, to_state: str) -> None:
    if from_state not in ALLOWED_TRANSITIONS:
        raise InvalidStateTransitionError(f"Unknown source state: {from_state}")
    if to_state not in VALID_STATES:
        raise InvalidStateTransitionError(f"Unknown target state: {to_state}")
    if from_state == to_state:
        return
    if to_state not in ALLOWED_TRANSITIONS[from_state]:
        raise InvalidStateTransitionError(
            f"Invalid state transition: {from_state} -> {to_state}"
        )
