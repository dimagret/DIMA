from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from .process_io import canonical_json_bytes, resolve_repo_path


CONFIRMATION_PREFIX = "confirm-"
OWNER_EVENT_PREFIX = "owner-"
CONFIRMATION_DIR = "runtime/shadow-confirmations"
EVENT_DIR = "runtime/shadow-events"


def confirmation_id_from_payload(payload: dict[str, Any]) -> str:
    digest = hashlib.sha256(canonical_json_bytes(payload).rstrip(b"\n")).hexdigest()
    return f"{CONFIRMATION_PREFIX}{digest[:16]}"


def confirmation_id_from_confirmation(confirmation: dict[str, Any]) -> str:
    return confirmation_id_from_payload({key: value for key, value in confirmation.items() if key != "confirmation_id"})


def confirmation_id_from_decision(decision: dict[str, Any]) -> str:
    return confirmation_id_from_payload(decision)


def canonical_event_id(confirmation_id: str) -> str:
    return f"{OWNER_EVENT_PREFIX}{confirmation_id}"


def canonical_confirmation_path(confirmation_id: str) -> str:
    return str(Path(CONFIRMATION_DIR) / f"{confirmation_id}.json")


def canonical_event_path(confirmation_id: str) -> str:
    return str(Path(EVENT_DIR) / f"{canonical_event_id(confirmation_id)}.json")


def resolve_canonical_artifact_path(
    requested: str | Path,
    canonical_rel: str,
    repo_root: Path,
    label: str,
    mismatch_message: str,
) -> Path:
    requested_path = resolve_repo_path(requested, repo_root, label)
    canonical_path = resolve_repo_path(canonical_rel, repo_root, label)
    raw = Path(requested)
    if raw.suffix == ".json":
        if requested_path != canonical_path:
            raise ValueError(mismatch_message)
        return canonical_path
    if requested_path != canonical_path.parent:
        raise ValueError(mismatch_message)
    return canonical_path


def build_confirmation_payload(
    state: dict[str, Any],
    selected: dict[str, Any],
    decision_id: str,
    occurred_at: str,
) -> dict[str, Any]:
    return {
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


def build_confirmation(
    state: dict[str, Any],
    selected: dict[str, Any],
    decision_id: str,
    occurred_at: str,
) -> dict[str, Any]:
    payload = build_confirmation_payload(state, selected, decision_id, occurred_at)
    return {"confirmation_id": confirmation_id_from_payload(payload), **payload}
