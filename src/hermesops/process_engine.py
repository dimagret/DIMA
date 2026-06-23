from __future__ import annotations

import re
from copy import deepcopy
from pathlib import Path
from typing import Any

from .process_io import (
    canonical_json_bytes,
    canonical_json_text,
    current_repo_root,
    event_sha256,
    load_workspace,
    process_lock,
    resolve_repo_path,
    verify_tenant_root,
    write_snapshot,
)
from .process_providers import DeterministicSandboxProvider, ProposalProvider
from .security import reject_forbidden_keys, validate_tenant_id


SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
EVENT_TYPES = {
    "new_request",
    "client_answer",
    "owner_approved",
    "owner_rejected",
    "client_declined",
    "followup_due",
}
EXECUTABLE_KEYS = {
    "command",
    "shell",
    "script",
    "executable",
    "exec",
    "eval",
    "tool_call",
    "function_call",
}
TERMINAL_STATES = {"completed", "lost"}


def run_process(
    tenant_root: str | Path,
    event: str | Path,
    workspace: str | Path,
    provider: ProposalProvider | None = None,
) -> dict[str, Any]:
    repo_root = current_repo_root()
    tenant_path = resolve_repo_path(tenant_root, repo_root, "tenant-root")
    event_path = resolve_repo_path(event, repo_root, "event")
    workspace_path = resolve_repo_path(workspace, repo_root, "workspace")
    provider = provider or DeterministicSandboxProvider()

    with process_lock(workspace_path):
        business, playbook = verify_tenant_root(tenant_path)
        raw_event = _load_event(event_path)
        event_hash = event_sha256(raw_event)
        state, audit = load_workspace(workspace_path)
        duplicate = _duplicate_result(state, raw_event["event_id"], event_hash)
        if duplicate is not None:
            return duplicate
        outputs = _reduce_event(business, playbook, state, audit, raw_event, event_hash, provider)
        write_snapshot(workspace_path, outputs["files"])
        return {
            "status": outputs["state"]["status"],
            "event_id": raw_event["event_id"],
            "message": "process_run_ok",
        }


def _load_event(path: Path) -> dict[str, Any]:
    try:
        import json

        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid_event: {exc.msg}") from None
    except OSError as exc:
        raise ValueError(f"invalid_event: {exc}") from None
    return validate_event(data)


def validate_event(event: Any) -> dict[str, Any]:
    if not isinstance(event, dict):
        raise ValueError("invalid_event: event must be a JSON object")
    reject_forbidden_keys(event)
    _reject_executable_keys(event)
    required = {
        "schema_version",
        "event_id",
        "event_type",
        "occurred_at",
        "source",
        "tenant_id",
        "lead_id",
        "payload",
    }
    if set(event) != required:
        raise ValueError("invalid_event: unexpected event shape")
    if event["schema_version"] != 1:
        raise ValueError("invalid_event: schema_version")
    for key in ("event_id", "lead_id"):
        _safe_id(event[key], key)
    validate_tenant_id(event["tenant_id"])
    if event["event_type"] not in EVENT_TYPES:
        raise ValueError("invalid_event: event_type")
    if event["source"] != "sandbox":
        raise ValueError("invalid_event: source")
    if not isinstance(event["occurred_at"], str) or not UTC_RE.fullmatch(event["occurred_at"]):
        raise ValueError("invalid_event: occurred_at")
    if not isinstance(event["payload"], dict):
        raise ValueError("invalid_event: payload")
    _validate_payload(event["event_type"], event["payload"])
    return event


def _validate_payload(event_type: str, payload: dict[str, Any]) -> None:
    if event_type == "new_request":
        if set(payload) != {"fields"} or not isinstance(payload["fields"], dict):
            raise ValueError("invalid_event: new_request payload")
        return
    if event_type == "client_answer":
        if set(payload) != {"response_type", "fields"} or not isinstance(payload["fields"], dict):
            raise ValueError("invalid_event: client_answer payload")
        if payload["response_type"] not in {
            "provide_info",
            "request_changes",
            "accept_proposal",
        }:
            raise ValueError("invalid_event: client_answer response_type")
        return
    if event_type == "owner_approved":
        if set(payload) != {"approval_id"}:
            raise ValueError("invalid_event: owner_approved payload")
        _safe_id(payload["approval_id"], "approval_id")
        return
    if event_type == "owner_rejected":
        if set(payload) != {"approval_id", "reason_code"}:
            raise ValueError("invalid_event: owner_rejected payload")
        _safe_id(payload["approval_id"], "approval_id")
        if payload["reason_code"] not in {"needs_changes", "not_a_fit"}:
            raise ValueError("invalid_event: owner_rejected reason_code")
        return
    if event_type == "client_declined":
        if set(payload) != {"reason_code"}:
            raise ValueError("invalid_event: client_declined payload")
        if not isinstance(payload["reason_code"], str):
            raise ValueError("invalid_event: client_declined reason_code")
        return
    if event_type == "followup_due":
        if payload != {}:
            raise ValueError("invalid_event: followup_due payload")


def _safe_id(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value or not SAFE_ID_RE.fullmatch(value):
        raise ValueError(f"invalid_event: {label}")
    return value


def _reject_executable_keys(value: Any) -> None:
    if isinstance(value, dict):
        for key, nested in value.items():
            if isinstance(key, str) and key in EXECUTABLE_KEYS:
                raise ValueError(f"executable_key: {key}")
            _reject_executable_keys(nested)
    elif isinstance(value, list):
        for item in value:
            _reject_executable_keys(item)


def _duplicate_result(
    state: dict[str, Any] | None,
    event_id: str,
    event_hash: str,
) -> dict[str, Any] | None:
    if state is None:
        return None
    for processed in state.get("processed_events", []):
        if processed.get("event_id") == event_id:
            if processed.get("event_sha256") == event_hash:
                return {
                    "status": state.get("status"),
                    "event_id": event_id,
                    "message": "duplicate_event_ignored",
                }
            raise ValueError("event_id_conflict")
    return None


def _reduce_event(
    business: dict[str, Any],
    playbook: dict[str, Any],
    state: dict[str, Any] | None,
    audit: list[dict[str, Any]],
    event: dict[str, Any],
    event_hash: str,
    provider: ProposalProvider,
) -> dict[str, Any]:
    if business["tenant_id"] != event["tenant_id"]:
        raise ValueError("process_identity_mismatch")
    if state is None:
        if event["event_type"] != "new_request":
            raise ValueError("invalid_transition")
        state = _initial_state(event)
        from_state = "idle"
    else:
        _validate_process_identity(state, event)
        from_state = str(state["status"])
        if from_state in TERMINAL_STATES:
            raise ValueError("terminal_state")
        state = deepcopy(state)

    actions: list[dict[str, Any]] = []
    approvals: list[dict[str, Any]] = []
    transient: list[str] = []
    decision = "accepted"

    if event["event_type"] == "client_declined":
        _cancel_pending(state)
        state["status"] = "lost"
        state["lost_reason"] = event["payload"].get("reason_code") or "client_declined"
    elif event["event_type"] == "new_request":
        transient.append("intake")
        _merge_fields(state, event["payload"]["fields"])
        transient.append("qualification")
        _qualify_and_continue(state, business, playbook, event, provider, actions, approvals, transient)
    elif event["event_type"] == "client_answer":
        response_type = event["payload"]["response_type"]
        if state["status"] == "collecting_brief":
            if response_type not in {"provide_info", "request_changes"}:
                raise ValueError("invalid_transition")
            _merge_fields(state, event["payload"]["fields"])
            _recompute_brief(state, playbook)
            if state["brief"]["complete"]:
                _draft_and_request_approval(state, playbook, event, provider, actions, approvals, transient)
        elif state["status"] == "qualification":
            _merge_fields(state, event["payload"]["fields"])
            _qualify_and_continue(state, business, playbook, event, provider, actions, approvals, transient)
        elif state["status"] == "followup":
            if response_type == "accept_proposal":
                state["status"] = "completed"
            elif response_type == "request_changes":
                _merge_fields(state, event["payload"]["fields"])
                _mark_next_revision(state)
                state["status"] = "collecting_brief"
            elif response_type == "provide_info":
                changed = _merge_fields(state, event["payload"]["fields"])
                if changed:
                    _recompute_brief(state, playbook)
                    _mark_next_revision(state)
                    _draft_and_request_approval(state, playbook, event, provider, actions, approvals, transient)
                else:
                    decision = "noop_no_brief_change"
            else:
                raise ValueError("invalid_transition")
        else:
            raise ValueError("invalid_transition")
    elif event["event_type"] == "owner_approved":
        if state["status"] != "awaiting_approval":
            raise ValueError("invalid_transition")
        approval = _resolve_pending_approval(state, event, "approved")
        state["proposal"]["approval_status"] = "approved"
        state["status"] = "followup"
        followup_policy = playbook.get("followup_policy", {})
        max_attempts = int(followup_policy.get("max_attempts", 0))
        state["followup"] = {
            "attempts_sent": 0,
            "max_attempts": max_attempts,
            "status": "active",
            "schedule_key": _schedule_key(followup_policy, 0),
        }
        action = _action(event, 1, "send_proposal", False, {"proposal": state["proposal"]})
        action["approval_id"] = approval["approval_id"]
        actions.append(action)
        approvals.append(approval)
    elif event["event_type"] == "owner_rejected":
        if state["status"] != "awaiting_approval":
            raise ValueError("invalid_transition")
        approval = _resolve_pending_approval(state, event, "rejected")
        reason = event["payload"]["reason_code"]
        state["proposal"]["approval_status"] = "rejected"
        if reason == "needs_changes":
            _mark_next_revision(state)
            state["status"] = "collecting_brief"
        else:
            _cancel_pending(state)
            state["status"] = "lost"
            state["lost_reason"] = "owner_not_a_fit"
        approvals.append(approval)
    elif event["event_type"] == "followup_due":
        if state["status"] != "followup":
            raise ValueError("invalid_transition")
        followup = state["followup"]
        attempts = int(followup.get("attempts_sent", 0))
        max_attempts = int(followup.get("max_attempts", 0))
        if attempts < max_attempts:
            attempts += 1
            followup["attempts_sent"] = attempts
            followup["schedule_key"] = _schedule_key(playbook.get("followup_policy", {}), attempts)
            actions.append(
                _action(
                    event,
                    1,
                    "send_followup",
                    False,
                    {"attempt": attempts, "schedule_key": followup["schedule_key"]},
                )
            )
        else:
            state["status"] = "lost"
            state["lost_reason"] = "followup_exhausted"
    else:
        raise ValueError("invalid_transition")

    _append_processed(state, event, event_hash)
    state["last_event"] = {
        "event_id": event["event_id"],
        "event_type": event["event_type"],
        "occurred_at": event["occurred_at"],
    }
    state["revision"] = len(state["processed_events"])
    if not approvals and state.get("pending_approval"):
        approvals = [deepcopy(state["pending_approval"])]
    action_ids = [action["action_id"] for action in actions]
    approval_ids = [approval["approval_id"] for approval in approvals]
    audit_entry = {
        "seq": len(state["processed_events"]),
        "event_id": event["event_id"],
        "event_sha256": event_hash,
        "occurred_at": event["occurred_at"],
        "from_state": from_state,
        "transient_stages": transient,
        "to_state": state["status"],
        "decision": decision,
        "action_ids": action_ids,
        "approval_ids": approval_ids,
    }
    audit = [*audit, audit_entry]
    action_plan = {
        "schema_version": 1,
        "tenant_id": state["tenant_id"],
        "lead_id": state["lead_id"],
        "event_id": event["event_id"],
        "actions": actions,
    }
    approval_requests = {
        "schema_version": 1,
        "tenant_id": state["tenant_id"],
        "lead_id": state["lead_id"],
        "approvals": approvals,
    }
    return {
        "state": state,
        "files": {
            "PROCESS_STATE.json": canonical_json_bytes(state),
            "ACTION_PLAN.json": canonical_json_bytes(action_plan),
            "APPROVAL_REQUESTS.json": canonical_json_bytes(approval_requests),
            "AUDIT_LOG.jsonl": "".join(canonical_json_text(entry) for entry in audit).encode("utf-8"),
        },
    }


def _validate_process_identity(state: dict[str, Any], event: dict[str, Any]) -> None:
    if (
        state.get("tenant_id") != event["tenant_id"]
        or state.get("lead_id") != event["lead_id"]
        or state.get("process_type") != "lead_to_proposal"
    ):
        raise ValueError("process_identity_mismatch")


def _initial_state(event: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "tenant_id": event["tenant_id"],
        "lead_id": event["lead_id"],
        "process_type": "lead_to_proposal",
        "status": "qualification",
        "revision": 0,
        "last_event": {},
        "processed_events": [],
        "lead": {"lead_id": event["lead_id"]},
        "brief": {},
        "proposal": {},
        "followup": {},
    }


def _append_processed(state: dict[str, Any], event: dict[str, Any], event_hash: str) -> None:
    state["processed_events"].append(
        {
            "event_id": event["event_id"],
            "event_sha256": event_hash,
            "seq": len(state["processed_events"]) + 1,
        }
    )


def _merge_fields(state: dict[str, Any], fields: dict[str, Any]) -> bool:
    state.setdefault("lead", {})["lead_id"] = state["lead_id"]
    brief = state.setdefault("brief", {})
    current = brief.setdefault("fields", {})
    changed = False
    for key in sorted(fields):
        if current.get(key) != fields[key]:
            current[key] = fields[key]
            changed = True
    return changed


def _recompute_brief(state: dict[str, Any], playbook: dict[str, Any]) -> None:
    required = list(playbook["required_fields"])
    fields = state.setdefault("brief", {}).setdefault("fields", {})
    missing = [field for field in required if _is_empty(fields.get(field))]
    state["brief"] = {
        "required_fields": required,
        "fields": fields,
        "missing_fields": missing,
        "complete": not missing,
    }


def _is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, dict)):
        return not value
    return False


def _qualify_and_continue(
    state: dict[str, Any],
    business: dict[str, Any],
    playbook: dict[str, Any],
    event: dict[str, Any],
    provider: ProposalProvider,
    actions: list[dict[str, Any]],
    approvals: list[dict[str, Any]],
    transient: list[str],
) -> None:
    _recompute_brief(state, playbook)
    service = state["brief"]["fields"].get("service")
    if _is_empty(service):
        state["status"] = "collecting_brief"
        _request_missing_fields(state, event, provider, actions)
        return
    if not _service_supported(business, str(service)):
        state["status"] = "qualification"
        actions.append(
            _action(
                event,
                1,
                "request_owner_review",
                True,
                {"reason": "unsupported_service", "service": service},
            )
        )
        return
    if not state["brief"]["complete"]:
        state["status"] = "collecting_brief"
        _request_missing_fields(state, event, provider, actions)
        return
    _draft_and_request_approval(state, playbook, event, provider, actions, approvals, transient)


def _service_supported(business: dict[str, Any], requested: str) -> bool:
    normalized = requested.strip().casefold()
    for service in business.get("services", []):
        if isinstance(service, dict) and str(service.get("name", "")).strip().casefold() == normalized:
            return True
    return False


def _request_missing_fields(
    state: dict[str, Any],
    event: dict[str, Any],
    provider: ProposalProvider,
    actions: list[dict[str, Any]],
) -> None:
    for index, field in enumerate(state["brief"]["missing_fields"], start=1):
        actions.append(
            _action(
                event,
                index,
                "request_client_answer",
                False,
                provider.brief_question(field, {"lead_id": state["lead_id"], "brief": state["brief"]}),
            )
        )


def _draft_and_request_approval(
    state: dict[str, Any],
    playbook: dict[str, Any],
    event: dict[str, Any],
    provider: ProposalProvider,
    actions: list[dict[str, Any]],
    approvals: list[dict[str, Any]],
    transient: list[str],
) -> None:
    transient.append("proposal_draft")
    revision = int(state.get("proposal", {}).get("next_revision", state.get("proposal", {}).get("revision", 0) + 1))
    request = {
        "lead_id": state["lead_id"],
        "tenant_id": state["tenant_id"],
        "revision": revision,
        "brief": state["brief"],
    }
    proposal = provider.draft_proposal(request)
    proposal["approval_id"] = f"approval-{state['lead_id']}-{revision:03d}"
    state["proposal"] = proposal
    approval = {
        "approval_id": proposal["approval_id"],
        "proposal_id": proposal["draft_id"],
        "status": "pending",
        "payload": {"proposal": proposal},
    }
    state["pending_approval"] = approval
    approvals.append(deepcopy(approval))
    state["status"] = "awaiting_approval"


def _require_pending_approval(state: dict[str, Any], approval_id: str) -> None:
    pending = state.get("pending_approval")
    if not isinstance(pending, dict) or pending.get("approval_id") != approval_id:
        raise ValueError("invalid_transition")


def _resolve_pending_approval(state: dict[str, Any], event: dict[str, Any], status: str) -> dict[str, Any]:
    approval_id = event["payload"]["approval_id"]
    _require_pending_approval(state, approval_id)
    approval = deepcopy(state["pending_approval"])
    approval["status"] = status
    approval["decision_event_id"] = event["event_id"]
    approval["decided_at"] = event["occurred_at"]
    proposal = approval.get("payload", {}).get("proposal")
    if isinstance(proposal, dict):
        proposal["approval_status"] = status
    state["pending_approval"] = None
    return approval


def _cancel_pending(state: dict[str, Any]) -> None:
    state["pending_approval"] = None


def _mark_next_revision(state: dict[str, Any]) -> None:
    current = int(state.get("proposal", {}).get("revision", 0))
    state.setdefault("proposal", {})["next_revision"] = current + 1
    state["pending_approval"] = None


def _schedule_key(policy: dict[str, Any], index: int) -> str:
    schedule = policy.get("schedule", [])
    if isinstance(schedule, list) and schedule:
        if index < len(schedule):
            return str(schedule[index])
        return str(schedule[-1])
    return "manual"


def _action(
    event: dict[str, Any],
    index: int,
    action_type: str,
    requires_approval: bool,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return {
        "action_id": f"{event['event_id']}-action-{index:03d}",
        "type": action_type,
        "status": "planned",
        "requires_approval": requires_approval,
        "payload": payload,
    }
