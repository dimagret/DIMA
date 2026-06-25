from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .decision_identity import build_confirmation, canonical_event_id, canonical_event_path, resolve_canonical_artifact_path
from .models import load_json_object
from .process_engine import SAFE_ID_RE, UTC_RE, validate_event
from .process_io import (
    OUTPUT_FILES,
    canonical_json_bytes,
    current_repo_root,
    event_sha256,
    process_lock,
    resolve_repo_path,
    validate_workspace_shape,
)
from .presentation_safety import sanitize_presentation_value
from .security import reject_forbidden_keys
from .shadow_io import atomic_write_file, atomic_write_preview


SAFE_DECISION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
BRIEF_FIELD_WHITELIST = ("name", "contact", "service", "budget", "timeline")
OPTION_LABELS = {
    "approve": "Approve proposal",
    "reject_needs_changes": "Reject: needs changes",
    "reject_not_a_fit": "Reject: not a fit",
    "mark_client_declined": "Mark client declined",
    "trigger_followup_due": "Trigger follow-up due",
}
RESULTING_EVENT_TYPES = {
    "approve": "owner_approved",
    "reject_needs_changes": "owner_rejected",
    "reject_not_a_fit": "owner_rejected",
    "mark_client_declined": "client_declined",
    "trigger_followup_due": "followup_due",
}


def generate_shadow_preview(workspace: str | Path, output: str | Path) -> dict[str, Any]:
    repo_root = current_repo_root()
    workspace_path = resolve_repo_path(workspace, repo_root, "workspace")
    output_path = resolve_repo_path(output, repo_root, "output")
    with process_lock(workspace_path):
        data = _read_workspace_snapshot(workspace_path)
        outputs, preview = _build_preview_outputs(data)
        message = atomic_write_preview(output_path, outputs)
    return {
        "message": "shadow_preview_generated" if message == "shadow_preview_idempotent" else message,
        "preview_id": preview["preview_id"],
    }


def apply_owner_decision(
    workspace: str | Path,
    preview_dir: str | Path,
    decision: str | Path,
    output_event: str | Path,
) -> dict[str, Any]:
    repo_root = current_repo_root()
    workspace_path = resolve_repo_path(workspace, repo_root, "workspace")
    preview_path = resolve_repo_path(preview_dir, repo_root, "preview-dir")
    decision_path = resolve_repo_path(decision, repo_root, "decision")
    with process_lock(workspace_path):
        data = _read_workspace_snapshot(workspace_path)
        preview = load_json_object(preview_path / "OWNER_PREVIEW.json")
        options_doc = load_json_object(preview_path / "CALLBACK_OPTIONS.json")
        decision_doc = _validate_decision(load_json_object(decision_path))
        current_snapshot = data["source_snapshot_sha256"]
        if current_snapshot != preview.get("source_snapshot_sha256"):
            raise ValueError("stale_preview")
        if current_snapshot != decision_doc["source_snapshot_sha256"]:
            raise ValueError("stale_preview")
        if preview.get("preview_id") != decision_doc["preview_id"]:
            raise ValueError("preview_id_mismatch")
        if data["state"]["revision"] != preview.get("revision"):
            raise ValueError("revision_mismatch")
        if data["state"]["revision"] != decision_doc["process_revision"]:
            raise ValueError("revision_mismatch")
        current_options = _callback_options(data["state"], data["action_plan"], data["approvals"], preview)
        if options_doc.get("options") != current_options:
            raise ValueError("stale_preview")
        selected = _select_option(current_options, decision_doc)
        confirmation = build_confirmation(
            data["state"],
            selected,
            decision_doc["decision_id"],
            decision_doc["occurred_at"],
        )
        event = _decision_event(data["state"], decision_doc, selected, confirmation["confirmation_id"])
        validate_event(event)
        event_path = resolve_canonical_artifact_path(
            output_event,
            canonical_event_path(confirmation["confirmation_id"]),
            repo_root,
            "output-event",
            "event path must use canonical event_id",
        )
        message = atomic_write_file(event_path, canonical_json_bytes(event))
    return {
        "message": message,
        "confirmation_id": confirmation["confirmation_id"],
        "event_id": event["event_id"],
        "event_sha256": event_sha256(event),
    }


def _read_workspace_snapshot(workspace: Path) -> dict[str, Any]:
    validate_workspace_shape(workspace)
    if not workspace.exists():
        raise ValueError("workspace_integrity_error: workspace missing")
    source_files = {
        name: hashlib.sha256((workspace / name).read_bytes()).hexdigest()
        for name in OUTPUT_FILES
    }
    snapshot_hash = hashlib.sha256(
        json.dumps(source_files, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    state = load_json_object(workspace / "PROCESS_STATE.json")
    action_plan = load_json_object(workspace / "ACTION_PLAN.json")
    approvals = load_json_object(workspace / "APPROVAL_REQUESTS.json")
    _validate_approval_state(state, action_plan, approvals)
    reject_forbidden_keys(state.get("brief", {}).get("fields", {}))
    return {
        "state": state,
        "action_plan": action_plan,
        "approvals": approvals,
        "source_files": source_files,
        "source_snapshot_sha256": snapshot_hash,
    }


def _build_preview_outputs(data: dict[str, Any]) -> tuple[dict[str, bytes], dict[str, Any]]:
    state = data["state"]
    revision = int(state["revision"])
    preview_id = (
        f"shadow-preview-{state['tenant_id']}-{state['lead_id']}-"
        f"r{revision}-{data['source_snapshot_sha256'][:16]}"
    )
    preview = {
        "schema_version": 1,
        "mode": "shadow",
        "preview_id": preview_id,
        "source_snapshot_sha256": data["source_snapshot_sha256"],
        "tenant_id": state["tenant_id"],
        "lead_id": state["lead_id"],
        "process_type": "lead_to_proposal",
        "process_status": state["status"],
        "revision": revision,
        "brief": _preview_brief(state),
        "proposal_summary": _proposal_summary(state),
        "planned_actions": _planned_actions(data["action_plan"]),
        "pending_approvals": _pending_approvals(data["approvals"]),
        "risk_flags": _risk_flags(state, data["action_plan"], data["approvals"]),
        "next_recommended_owner_action": _next_owner_action(state, data["action_plan"], data["approvals"]),
        "source_files": data["source_files"],
    }
    preview, redaction_types = sanitize_presentation_value(preview)
    if redaction_types:
        preview["risk_flags"] = _add_redaction_risk_flag(preview["risk_flags"])
    options = _callback_options(state, data["action_plan"], data["approvals"], preview)
    audit = {
        "seq": 1,
        "operation": "shadow_preview_generated",
        "preview_id": preview_id,
        "source_snapshot_sha256": data["source_snapshot_sha256"],
        "tenant_id": state["tenant_id"],
        "lead_id": state["lead_id"],
        "process_revision": revision,
        "option_ids": [option["option_id"] for option in options],
    }
    return (
        {
            "OWNER_PREVIEW.json": canonical_json_bytes(preview),
            "OWNER_PREVIEW.md": _markdown_preview(preview).encode("utf-8"),
            "CALLBACK_OPTIONS.json": canonical_json_bytes(
                {
                    "schema_version": 1,
                    "preview_id": preview_id,
                    "source_snapshot_sha256": data["source_snapshot_sha256"],
                    "options": options,
                }
            ),
            "SHADOW_AUDIT_LOG.jsonl": canonical_json_bytes(audit),
        },
        preview,
    )


def _preview_brief(state: dict[str, Any]) -> dict[str, Any]:
    brief = state.get("brief", {})
    fields = brief.get("fields", {})
    summary = {
        key: fields[key]
        for key in BRIEF_FIELD_WHITELIST
        if key in fields and fields[key] not in (None, "")
    }
    return {
        "complete": bool(brief.get("complete")),
        "missing_fields": list(brief.get("missing_fields", [])),
        "fields_summary": summary,
    }


def _proposal_summary(state: dict[str, Any]) -> dict[str, Any]:
    proposal = state.get("proposal", {})
    keys = ("draft_id", "revision", "approval_id", "approval_status", "title", "summary")
    return {key: proposal[key] for key in keys if key in proposal}


def _planned_actions(action_plan: dict[str, Any]) -> list[dict[str, Any]]:
    actions = []
    for action in action_plan.get("actions", []):
        actions.append(
            {
                "action_id": action.get("action_id"),
                "type": action.get("type"),
                "status": action.get("status"),
                "requires_approval": bool(action.get("requires_approval")),
            }
        )
    return actions


def _pending_approvals(approvals_doc: dict[str, Any]) -> list[dict[str, Any]]:
    approvals = []
    for approval in approvals_doc.get("approvals", []):
        if approval.get("status") == "pending":
            approvals.append(
                {
                    "approval_id": approval.get("approval_id"),
                    "proposal_id": approval.get("proposal_id"),
                    "status": "pending",
                }
            )
    return approvals


def _validate_approval_state(state: dict[str, Any], action_plan: dict[str, Any], approvals_doc: dict[str, Any]) -> None:
    status = state.get("status")
    proposal = state.get("proposal")
    proposal = proposal if isinstance(proposal, dict) else {}
    proposal_status = proposal.get("approval_status")
    proposal_approval_id = proposal.get("approval_id")
    state_pending = state.get("pending_approval")
    pending_records = [approval for approval in approvals_doc.get("approvals", []) if approval.get("status") == "pending"]

    if status == "awaiting_approval":
        if proposal_status != "pending" or not isinstance(state_pending, dict) or len(pending_records) != 1:
            raise ValueError("approval_state_inconsistent")
        pending = pending_records[0]
        if (
            pending.get("approval_id") != state_pending.get("approval_id")
            or pending.get("approval_id") != proposal_approval_id
            or pending.get("proposal_id") != proposal.get("draft_id")
            or state_pending.get("status") != "pending"
        ):
            raise ValueError("approval_state_inconsistent")
    else:
        if state_pending is not None:
            raise ValueError("approval_state_inconsistent")
        if pending_records:
            raise ValueError("approval_state_inconsistent")

    if proposal_status == "approved":
        for action in action_plan.get("actions", []):
            if action.get("type") == "send_proposal" and action.get("requires_approval"):
                raise ValueError("approval_state_inconsistent")


def _has_approved_decision(action: dict[str, Any], approvals_doc: dict[str, Any]) -> bool:
    approval_id = action.get("approval_id")
    if not approval_id:
        return False
    for approval in approvals_doc.get("approvals", []):
        if approval.get("approval_id") == approval_id and approval.get("status") == "approved":
            return True
    return False


def _risk_flags(state: dict[str, Any], action_plan: dict[str, Any], approvals_doc: dict[str, Any]) -> list[str]:
    flags: list[str] = []
    if not state.get("brief", {}).get("complete"):
        flags.append("brief_incomplete")
    if state.get("status") == "qualification":
        flags.append("unsupported_service")
    if _pending_approvals(approvals_doc):
        flags.append("pending_owner_approval")
    if any(
        action.get("requires_approval") and not _has_approved_decision(action, approvals_doc)
        for action in action_plan.get("actions", [])
    ):
        flags.append("unapproved_external_action")
    if state.get("status") == "followup":
        flags.append("followup_pending")
    if state.get("status") in {"completed", "lost"}:
        flags.append("terminal_process")
    return flags or ["no_risk_detected"]


def _add_redaction_risk_flag(flags: list[str]) -> list[str]:
    ordered = [flag for flag in flags if flag != "no_risk_detected"]
    if "preview_content_redacted" not in ordered:
        ordered.append("preview_content_redacted")
    return ordered


def _next_owner_action(state: dict[str, Any], action_plan: dict[str, Any], approvals_doc: dict[str, Any]) -> str:
    status = state.get("status")
    if status == "awaiting_approval" and _pending_approvals(approvals_doc):
        return "review_pending_proposal"
    if status == "followup":
        return "monitor_followup_or_mark_declined"
    if status in {"collecting_brief", "qualification"}:
        return "wait_for_brief_or_mark_declined"
    if status in {"completed", "lost"}:
        return "no_owner_action_available"
    if action_plan.get("actions"):
        return "review_planned_actions"
    return "no_owner_action_available"


def _callback_options(
    state: dict[str, Any],
    action_plan: dict[str, Any],
    approvals_doc: dict[str, Any],
    preview: dict[str, Any],
) -> list[dict[str, Any]]:
    status = state.get("status")
    pending = _pending_approvals(approvals_doc)
    approval_id = pending[0]["approval_id"] if pending else None
    if status == "awaiting_approval" and approval_id:
        names = ["approve", "reject_needs_changes", "reject_not_a_fit", "mark_client_declined"]
    elif status == "followup":
        names = ["mark_client_declined", "trigger_followup_due"]
    elif status in {"collecting_brief", "qualification"}:
        names = ["mark_client_declined"]
    else:
        names = []
    options = []
    for name in names:
        requires = name in {"approve", "reject_needs_changes", "reject_not_a_fit"}
        option = {
            "option_id": hashlib.sha256(f"{preview['preview_id']}:{name}".encode("utf-8")).hexdigest()[:24],
            "option": name,
            "label": OPTION_LABELS[name],
            "preview_id": preview["preview_id"],
            "source_snapshot_sha256": preview["source_snapshot_sha256"],
            "process_revision": preview["revision"],
            "requires_approval_id": requires,
            "approval_id": approval_id if requires else "",
            "resulting_event_type": RESULTING_EVENT_TYPES[name],
        }
        options.append(option)
    return options


def _markdown_escape(value: Any) -> str:
    text = str(value)
    escaped = []
    for char in text:
        if char in "\\`*_{}[]()#+-.!|":
            escaped.append("\\" + char)
        elif char in "<>":
            escaped.append("")
        else:
            escaped.append(char)
    return "".join(escaped)


def _markdown_preview(preview: dict[str, Any]) -> str:
    lines = [
        "SHADOW ONLY - NOT EXECUTED",
        "",
        f"Preview: {_markdown_escape(preview['preview_id'])}",
        f"Tenant: {_markdown_escape(preview['tenant_id'])}",
        f"Lead: {_markdown_escape(preview['lead_id'])}",
        f"Status: {_markdown_escape(preview['process_status'])}",
        f"Recommended owner action: {_markdown_escape(preview['next_recommended_owner_action'])}",
        "",
        "Brief:",
    ]
    for key, value in preview["brief"]["fields_summary"].items():
        lines.append(f"- {_markdown_escape(key)}: {_markdown_escape(value)}")
    lines.append("")
    lines.append("Planned actions:")
    for action in preview["planned_actions"]:
        lines.append(
            f"- SHADOW ONLY - NOT EXECUTED: {_markdown_escape(action.get('type'))} "
            f"({_markdown_escape(action.get('status'))})"
        )
    if not preview["planned_actions"]:
        lines.append("- none")
    lines.append("")
    lines.append("Risk flags: " + ", ".join(_markdown_escape(flag) for flag in preview["risk_flags"]))
    return "\n".join(lines) + "\n"


def _validate_decision(decision: dict[str, Any]) -> dict[str, Any]:
    allowed = {
        "schema_version",
        "decision_id",
        "preview_id",
        "source_snapshot_sha256",
        "process_revision",
        "option",
        "occurred_at",
        "approval_id",
    }
    required = allowed - {"approval_id"}
    if not required.issubset(decision) or any(key not in allowed for key in decision):
        raise ValueError("invalid_decision")
    if decision["schema_version"] != 1:
        raise ValueError("invalid_decision")
    if not isinstance(decision["decision_id"], str) or not SAFE_DECISION_RE.fullmatch(decision["decision_id"]):
        raise ValueError("invalid_decision")
    if not isinstance(decision["occurred_at"], str) or not UTC_RE.fullmatch(decision["occurred_at"]):
        raise ValueError("invalid_decision")
    if not isinstance(decision["process_revision"], int):
        raise ValueError("invalid_decision")
    return decision


def _select_option(options: list[dict[str, Any]], decision: dict[str, Any]) -> dict[str, Any]:
    selected = next((option for option in options if option["option"] == decision["option"]), None)
    if selected is None:
        raise ValueError("option_unavailable")
    if selected["preview_id"] != decision["preview_id"]:
        raise ValueError("preview_id_mismatch")
    if selected["source_snapshot_sha256"] != decision["source_snapshot_sha256"]:
        raise ValueError("stale_preview")
    if selected["process_revision"] != decision["process_revision"]:
        raise ValueError("revision_mismatch")
    if selected["requires_approval_id"] and decision.get("approval_id") != selected["approval_id"]:
        raise ValueError("approval_id_mismatch")
    return selected


def _decision_event(
    state: dict[str, Any],
    decision: dict[str, Any],
    option: dict[str, Any],
    confirmation_id: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any]
    selected = option["option"]
    if selected == "approve":
        payload = {"approval_id": decision["approval_id"]}
    elif selected == "reject_needs_changes":
        payload = {"approval_id": decision["approval_id"], "reason_code": "needs_changes"}
    elif selected == "reject_not_a_fit":
        payload = {"approval_id": decision["approval_id"], "reason_code": "not_a_fit"}
    elif selected == "mark_client_declined":
        payload = {"reason_code": "owner_marked_declined"}
    elif selected == "trigger_followup_due":
        payload = {}
    else:
        raise ValueError("option_unavailable")
    if confirmation_id is None:
        confirmation_id = build_confirmation(
            state,
            option,
            decision["decision_id"],
            decision["occurred_at"],
        )["confirmation_id"]
    return {
        "schema_version": 1,
        "event_id": canonical_event_id(confirmation_id),
        "event_type": option["resulting_event_type"],
        "occurred_at": decision["occurred_at"],
        "source": "sandbox",
        "tenant_id": state["tenant_id"],
        "lead_id": state["lead_id"],
        "payload": payload,
    }
