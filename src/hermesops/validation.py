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


def _require_non_empty_string(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


def _require_string_list(value: Any, label: str) -> list[str]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{label} must be a non-empty list")
    for index, item in enumerate(value):
        _require_non_empty_string(item, f"{label}[{index}]")
    return value


def _reject_empty_strings(value: Any, label: str) -> None:
    if isinstance(value, str):
        _require_non_empty_string(value, label)
    elif isinstance(value, dict):
        if not value:
            raise ValueError(f"{label} must not be empty")
        for key, nested in value.items():
            _reject_empty_strings(nested, f"{label}.{key}")
    elif isinstance(value, list):
        if not value:
            raise ValueError(f"{label} must not be empty")
        for index, item in enumerate(value):
            _reject_empty_strings(item, f"{label}[{index}]")


def validate_business_profile(profile: Any) -> dict[str, Any]:
    business = _require_object(profile, "business profile")
    reject_forbidden_keys(business)
    _require_fields(business, BUSINESS_REQUIRED, "business profile")
    validate_tenant_id(business["tenant_id"])
    for field in ("business_name", "vertical", "language", "timezone"):
        _require_non_empty_string(business[field], field)

    owner = _require_object(business["owner"], "owner")
    for field in ("name", "role"):
        if field not in owner:
            raise ValueError(f"owner missing required field: {field}")
        _require_non_empty_string(owner[field], f"owner.{field}")

    if not isinstance(business["services"], list) or not business["services"]:
        raise ValueError("business profile services must be a non-empty list")
    for index, service in enumerate(business["services"]):
        service_object = _require_object(service, f"services[{index}]")
        for field in ("name", "description"):
            if field not in service_object:
                raise ValueError(f"services[{index}] missing required field: {field}")
            _require_non_empty_string(service_object[field], f"services.{field}")
    for field in ("business_hours", "communication_style", "approval_policy"):
        nested = _require_object(business[field], field)
        _reject_empty_strings(nested, field)
    if not isinstance(business["prohibited_promises"], list):
        raise ValueError("business profile prohibited_promises must be a list")
    for index, promise in enumerate(business["prohibited_promises"]):
        _require_non_empty_string(promise, f"prohibited_promises[{index}]")
    return business


def validate_playbook(playbook: Any) -> dict[str, Any]:
    data = _require_object(playbook, "playbook")
    reject_forbidden_keys(data)
    _require_fields(data, PLAYBOOK_REQUIRED, "playbook")
    for field in ("id", "version", "process_type"):
        _require_non_empty_string(data[field], field)
    if data["process_type"] != "lead_to_proposal":
        raise ValueError("playbook process_type must be lead_to_proposal")
    if data["stages"] != LEAD_TO_PROPOSAL_STAGES:
        raise ValueError("playbook stages do not match lead_to_proposal")
    for field in ("required_fields", "agents"):
        _require_string_list(data[field], f"playbook {field}")
    for field in ("autonomy", "followup_policy", "reporting_policy"):
        nested = _require_object(data[field], field)
        _reject_empty_strings(nested, field)
    return data
