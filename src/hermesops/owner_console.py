from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import load_json_object
from .process_engine import SAFE_ID_RE, UTC_RE, run_process, validate_event
from .process_io import canonical_json_bytes, current_repo_root, event_sha256, process_lock, resolve_repo_path
from .shadow_adapter import (
    _callback_options,
    _decision_event,
    _read_workspace_snapshot,
)
from .shadow_io import atomic_write_file


CONFIRMATION_FIELDS = {
    "confirmation_id",
    "preview_id",
    "source_snapshot_sha256",
    "process_revision",
    "option_id",
    "label",
    "resulting_event_type",
    "tenant_id",
    "lead_id",
    "requires_approval_id",
    "approval_id",
    "decision_id",
    "occurred_at",
}


def show_preview(
    workspace: str | Path,
    preview_dir: str | Path,
    audit_log: str | Path,
    occurred_at: str,
) -> dict[str, Any]:
    from .shadow_adapter import generate_shadow_preview

    repo_root = current_repo_root()
    workspace_path = resolve_repo_path(workspace, repo_root, "workspace")
    preview_path = resolve_repo_path(preview_dir, repo_root, "preview-dir")
    result = generate_shadow_preview(workspace, preview_dir)
    preview = load_json_object(preview_path / "OWNER_PREVIEW.json")
    options = load_json_object(preview_path / "CALLBACK_OPTIONS.json")["options"]
    planned_actions = preview["planned_actions"] or [
        {
            "action_id": "owner-console-review",
            "type": preview["next_recommended_owner_action"],
            "status": "display_only",
            "requires_approval": False,
        }
    ]
    presentation = {
        "message": result["message"],
        "preview_id": preview["preview_id"],
        "status": preview["process_status"],
        "brief_complete": preview["brief"]["complete"],
        "proposal_approval_status": preview.get("proposal_summary", {}).get("approval_status", ""),
        "planned_actions": planned_actions,
        "risk_flags": preview["risk_flags"],
        "options": [
            {
                "option_id": option["option_id"],
                "label": option["label"],
                "requires_approval_id": option["requires_approval_id"],
            }
            for option in options
        ],
        "next_allowed_step": "select <option_id>",
    }
    _append_audit(
        repo_root,
        audit_log,
        {
            "operation": "preview_shown",
            "occurred_at": _valid_utc(occurred_at),
            "preview_id": preview["preview_id"],
            "source_snapshot_sha256": preview["source_snapshot_sha256"],
            "process_revision": preview["revision"],
            "tenant_id": preview["tenant_id"],
            "lead_id": preview["lead_id"],
            "option_ids": [option["option_id"] for option in options],
        },
    )
    if not workspace_path.exists():
        raise ValueError("workspace_integrity_error: workspace missing")
    return presentation


def select_option(
    workspace: str | Path,
    preview_dir: str | Path,
    option_id: str,
    decision_id: str,
    occurred_at: str,
    audit_log: str | Path,
    owner_supplied: dict[str, Any] | None = None,
) -> dict[str, Any]:
    del owner_supplied
    repo_root = current_repo_root()
    workspace_path = resolve_repo_path(workspace, repo_root, "workspace")
    preview_path = resolve_repo_path(preview_dir, repo_root, "preview-dir")
    with process_lock(workspace_path):
        data, preview, selected = _verified_selection(workspace_path, preview_path, option_id)
        decision_id = _safe_decision_id(decision_id)
        occurred_at = _valid_utc(occurred_at)
        confirmation = _confirmation_payload(data["state"], selected, decision_id, occurred_at)
    _append_audit(
        repo_root,
        audit_log,
        {
            "operation": "option_selected",
            "occurred_at": occurred_at,
            "preview_id": preview["preview_id"],
            "source_snapshot_sha256": preview["source_snapshot_sha256"],
            "process_revision": preview["revision"],
            "option_id": option_id,
            "tenant_id": preview["tenant_id"],
            "lead_id": preview["lead_id"],
        },
    )
    _append_audit(
        repo_root,
        audit_log,
        {
            "operation": "confirmation_requested",
            "occurred_at": occurred_at,
            "confirmation_id": confirmation["confirmation_id"],
            "preview_id": confirmation["preview_id"],
            "source_snapshot_sha256": confirmation["source_snapshot_sha256"],
            "process_revision": confirmation["process_revision"],
            "option_id": confirmation["option_id"],
            "tenant_id": confirmation["tenant_id"],
            "lead_id": confirmation["lead_id"],
        },
    )
    return {
        "confirmation": confirmation,
        "next_allowed_step": f"confirm {confirmation['confirmation_id']}",
    }


def confirm_selection(
    workspace: str | Path,
    preview_dir: str | Path,
    confirmation: dict[str, Any] | None,
    confirmation_id: str,
    output_event: str | Path,
    audit_log: str | Path,
) -> dict[str, Any]:
    if not isinstance(confirmation, dict):
        raise ValueError("confirmation_expired_context")
    repo_root = current_repo_root()
    workspace_path = resolve_repo_path(workspace, repo_root, "workspace")
    preview_path = resolve_repo_path(preview_dir, repo_root, "preview-dir")
    event_path = resolve_repo_path(output_event, repo_root, "output-event")
    try:
        with process_lock(workspace_path):
            if confirmation.get("confirmation_id") != confirmation_id:
                raise ValueError("confirmation_mismatch")
            expected = _confirmation_id(_confirmation_id_payload(confirmation))
            if expected != confirmation_id:
                raise ValueError("confirmation_mismatch")
            _validate_confirmation_shape(confirmation)
            data, _preview, selected = _verified_selection(workspace_path, preview_path, confirmation["option_id"])
            _verify_confirmation(data["state"], selected, confirmation)
            event = _event_from_confirmation(data["state"], confirmation, selected)
            validate_event(event)
            message = atomic_write_file(event_path, canonical_json_bytes(event))
    except ValueError as exc:
        if str(exc) == "stale_preview":
            _append_audit(
                repo_root,
                audit_log,
                {
                    "operation": "stale_preview_rejected",
                    "occurred_at": confirmation.get("occurred_at", ""),
                    "confirmation_id": confirmation.get("confirmation_id", ""),
                    "preview_id": confirmation.get("preview_id", ""),
                    "source_snapshot_sha256": confirmation.get("source_snapshot_sha256", ""),
                    "process_revision": confirmation.get("process_revision", ""),
                    "option_id": confirmation.get("option_id", ""),
                    "tenant_id": confirmation.get("tenant_id", ""),
                    "lead_id": confirmation.get("lead_id", ""),
                },
            )
        raise
    event_hash = event_sha256(event)
    operation = "duplicate_decision_ignored" if message == "duplicate_decision_ignored" else "decision_event_created"
    _append_audit(
        repo_root,
        audit_log,
        {
            "operation": operation,
            "occurred_at": confirmation["occurred_at"],
            "confirmation_id": confirmation_id,
            "event_id": event["event_id"],
            "event_sha256": event_hash,
            "preview_id": confirmation["preview_id"],
            "source_snapshot_sha256": confirmation["source_snapshot_sha256"],
            "process_revision": confirmation["process_revision"],
            "option_id": confirmation["option_id"],
            "tenant_id": event["tenant_id"],
            "lead_id": event["lead_id"],
        },
    )
    return {
        "message": message,
        "event_id": event["event_id"],
        "event_sha256": event_hash,
        "next_allowed_step": f"apply {Path(output_event).as_posix()}",
    }


def apply_event(
    tenant_root: str | Path,
    workspace: str | Path,
    event: str | Path,
    audit_log: str | Path,
    occurred_at: str,
) -> dict[str, Any]:
    repo_root = current_repo_root()
    event_path = resolve_repo_path(event, repo_root, "event")
    runtime_events = (repo_root / "runtime" / "shadow-events").resolve(strict=False)
    try:
        event_path.relative_to(runtime_events)
    except ValueError as exc:
        raise ValueError("event path must stay inside runtime/shadow-events") from exc
    event_doc = validate_event(load_json_object(event_path))
    result = run_process(tenant_root, event, workspace)
    operation = "duplicate_event_ignored" if result.get("message") == "duplicate_event_ignored" else "process_event_applied"
    if operation == "process_event_applied":
        _append_audit(
            repo_root,
            audit_log,
            {
                "operation": "process_apply_requested",
                "occurred_at": _valid_utc(occurred_at),
                "event_id": event_doc["event_id"],
                "event_sha256": event_sha256(event_doc),
                "tenant_id": event_doc["tenant_id"],
                "lead_id": event_doc["lead_id"],
            },
        )
    _append_audit(
        repo_root,
        audit_log,
        {
            "operation": operation,
            "occurred_at": _valid_utc(occurred_at),
            "event_id": event_doc["event_id"],
            "event_sha256": event_sha256(event_doc),
            "tenant_id": event_doc["tenant_id"],
            "lead_id": event_doc["lead_id"],
        },
    )
    return result


def _verified_selection(
    workspace_path: Path,
    preview_path: Path,
    option_id: str,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    data = _read_workspace_snapshot(workspace_path)
    preview = load_json_object(preview_path / "OWNER_PREVIEW.json")
    options_doc = load_json_object(preview_path / "CALLBACK_OPTIONS.json")
    selected = _select_option_id(options_doc.get("options", []), option_id)
    if data["source_snapshot_sha256"] != preview.get("source_snapshot_sha256"):
        _raise_stale_preview()
    if data["source_snapshot_sha256"] != selected["source_snapshot_sha256"]:
        _raise_stale_preview()
    if preview.get("preview_id") != selected["preview_id"]:
        raise ValueError("stale_preview")
    if data["state"]["revision"] != preview.get("revision"):
        _raise_stale_preview()
    if data["state"]["revision"] != selected["process_revision"]:
        _raise_stale_preview()
    current_options = _callback_options(data["state"], data["action_plan"], data["approvals"], preview)
    current = _select_option_id(current_options, option_id)
    if current != selected:
        _raise_stale_preview()
    if options_doc.get("preview_id") != preview.get("preview_id"):
        raise ValueError("stale_preview")
    if options_doc.get("source_snapshot_sha256") != preview.get("source_snapshot_sha256"):
        raise ValueError("stale_preview")
    return data, preview, selected


def _select_option_id(options: Any, option_id: str) -> dict[str, Any]:
    if not isinstance(option_id, str):
        raise ValueError("option_not_available")
    if not isinstance(options, list):
        raise ValueError("option_not_available")
    selected = next((option for option in options if isinstance(option, dict) and option.get("option_id") == option_id), None)
    if selected is None:
        raise ValueError("option_not_available")
    return selected


def _confirmation_payload(
    state: dict[str, Any],
    selected: dict[str, Any],
    decision_id: str,
    occurred_at: str,
) -> dict[str, Any]:
    payload = {
        "preview_id": selected["preview_id"],
        "source_snapshot_sha256": selected["source_snapshot_sha256"],
        "process_revision": selected["process_revision"],
        "option_id": selected["option_id"],
        "label": selected["label"],
        "resulting_event_type": selected["resulting_event_type"],
        "tenant_id": state["tenant_id"],
        "lead_id": state["lead_id"],
        "requires_approval_id": selected["requires_approval_id"],
        "approval_id": selected.get("approval_id", ""),
        "decision_id": decision_id,
        "occurred_at": occurred_at,
    }
    return {"confirmation_id": _confirmation_id(payload), **payload}


def _confirmation_id(payload: dict[str, Any]) -> str:
    import hashlib

    digest = hashlib.sha256(canonical_json_bytes(payload).rstrip(b"\n")).hexdigest()
    return f"confirm-{digest[:16]}"


def _confirmation_id_payload(confirmation: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in confirmation.items() if key != "confirmation_id"}


def _validate_confirmation_shape(confirmation: dict[str, Any]) -> None:
    if set(confirmation) != CONFIRMATION_FIELDS:
        raise ValueError("confirmation_mismatch")


def _verify_confirmation(state: dict[str, Any], selected: dict[str, Any], confirmation: dict[str, Any]) -> None:
    expected = _confirmation_payload(
        state,
        selected,
        _safe_decision_id(confirmation.get("decision_id")),
        _valid_utc(confirmation.get("occurred_at")),
    )
    if expected != confirmation:
        if expected["source_snapshot_sha256"] != confirmation.get("source_snapshot_sha256"):
            _raise_stale_preview()
        raise ValueError("confirmation_mismatch")


def _event_from_confirmation(
    state: dict[str, Any],
    confirmation: dict[str, Any],
    selected: dict[str, Any],
) -> dict[str, Any]:
    decision = {
        "schema_version": 1,
        "decision_id": confirmation["decision_id"],
        "preview_id": confirmation["preview_id"],
        "source_snapshot_sha256": confirmation["source_snapshot_sha256"],
        "process_revision": confirmation["process_revision"],
        "option": selected["option"],
        "occurred_at": confirmation["occurred_at"],
    }
    if confirmation.get("approval_id"):
        decision["approval_id"] = confirmation["approval_id"]
    return _decision_event(state, decision, selected)


def _append_audit(repo_root: Path, audit_log: str | Path, record: dict[str, Any]) -> None:
    path = resolve_repo_path(audit_log, repo_root, "audit-log")
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    seq = 1 + len([line for line in existing.splitlines() if line.strip()])
    payload = {"seq": seq, **record}
    path.write_text(existing + canonical_json_bytes(payload).decode("utf-8"), encoding="utf-8")


def _safe_decision_id(value: Any) -> str:
    if not isinstance(value, str) or not SAFE_ID_RE.fullmatch(value):
        raise ValueError("invalid_decision")
    return value


def _valid_utc(value: Any) -> str:
    if not isinstance(value, str) or not UTC_RE.fullmatch(value):
        raise ValueError("invalid_decision")
    return value


def _raise_stale_preview() -> None:
    raise ValueError("stale_preview")
