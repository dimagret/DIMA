from __future__ import annotations

from typing import Any

from .security import reject_forbidden_keys, validate_tenant_id


BUSINESS_REQUIRED = (
    "tenant_id",
    "business_name",
    "vertical",
    "language",
    "timezone",
    "owner",
    "services",
    "business_hours",
    "communication_style",
    "prohibited_promises",
    "approval_policy",
)

PLAYBOOK_REQUIRED = (
    "id",
    "version",
    "process_type",
    "stages",
    "required_fields",
    "agents",
    "autonomy",
    "followup_policy",
    "reporting_policy",
)

LEAD_TO_PROPOSAL_STAGES = [
    "intake",
    "qualification",
    "brief",
    "proposal_draft",
    "approval",
    "followup",
    "completed",
    "lost",
]


def _require_object(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    return value


def _require_fields(value: dict[str, Any], required: tuple[str, ...], label: str) -> None:
    for field in required:
        if field not in value:
            raise ValueError(f"{label} missing required field: {field}")


def validate_business_profile(profile: Any) -> dict[str, Any]:
    business = _require_object(profile, "business profile")
    reject_forbidden_keys(business)
    _require_fields(business, BUSINESS_REQUIRED, "business profile")
    validate_tenant_id(business["tenant_id"])
    if not isinstance(business["services"], list) or not business["services"]:
        raise ValueError("business profile services must be a non-empty list")
    if not isinstance(business["prohibited_promises"], list):
        raise ValueError("business profile prohibited_promises must be a list")
    return business


def validate_playbook(playbook: Any) -> dict[str, Any]:
    data = _require_object(playbook, "playbook")
    reject_forbidden_keys(data)
    _require_fields(data, PLAYBOOK_REQUIRED, "playbook")
    if data["process_type"] != "lead_to_proposal":
        raise ValueError("playbook process_type must be lead_to_proposal")
    if data["stages"] != LEAD_TO_PROPOSAL_STAGES:
        raise ValueError("playbook stages do not match lead_to_proposal")
    for field in ("required_fields", "agents"):
        if not isinstance(data[field], list):
            raise ValueError(f"playbook {field} must be a list")
    return data
