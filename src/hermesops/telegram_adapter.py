from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from .process_io import canonical_json_bytes, current_repo_root, resolve_repo_path
from .shadow_io import atomic_write_file


TELEGRAM_AUDIT_LOG = "TELEGRAM_AUDIT.jsonl"
TELEGRAM_TOKEN_PLACEHOLDER = "[REDACTED_TELEGRAM_TOKEN]"
TELEGRAM_SECRET_PLACEHOLDER = "[REDACTED_TELEGRAM_SECRET]"

_METHOD_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]*$")
_TELEGRAM_TOKEN_RE = re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{30,}\b")
_TELEGRAM_BOT_URL_TOKEN_RE = re.compile(r"(/bot)(\d{6,12}:[A-Za-z0-9_-]{30,})(/)")
_SECRET_KEYS = frozenset({"webhook_secret", "telegram_secret", "secret"})
_TOKEN_KEYS = frozenset({"bot_token", "telegram_token", "token"})


def telegram_config_from_env(env: dict[str, str] | None = None) -> dict[str, str]:
    source = os.environ if env is None else env
    token = source.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise ValueError("TELEGRAM_BOT_TOKEN is required")
    config = {"bot_token": token}
    webhook_secret = source.get("TELEGRAM_WEBHOOK_SECRET")
    if webhook_secret:
        config["webhook_secret"] = webhook_secret
    return config


def telegram_api_path(method: str, config: dict[str, str]) -> str:
    _validate_method(method)
    _require_token(config)
    return f"/bot{TELEGRAM_TOKEN_PLACEHOLDER}/{method}"


def build_send_message_payload(
    chat_id: int,
    text: str,
    *,
    reply_to_message_id: int | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "chat_id": chat_id,
        "text": text,
    }
    if reply_to_message_id is not None:
        body["reply_to_message_id"] = reply_to_message_id
    return {
        "method": "sendMessage",
        "body": body,
    }


def sanitize_telegram_log_value(value: Any) -> Any:
    return _sanitize(value, parent_key="")


def handle_telegram_update(
    update: dict[str, Any],
    *,
    config: dict[str, str],
    runtime_root: str | Path = "runtime",
    received_at: str | None = None,
) -> dict[str, Any]:
    _require_token(config)
    if "chat_join_request" in update:
        raise ValueError("telegram_join_request_updates_deferred")

    update_id = _update_id(update)
    repo_root = current_repo_root()
    runtime_path = resolve_repo_path(runtime_root, repo_root, "runtime-root")
    telegram_root = runtime_path / "telegram"
    updates_dir = telegram_root / "updates"
    payloads_dir = telegram_root / "payloads"
    audit_dir = telegram_root / "audit"

    update_path = updates_dir / f"update-{update_id}.json"
    atomic_write_file(update_path, canonical_json_bytes(update))

    payload_paths: list[Path] = []
    outbound = _payload_for_update(update)
    if outbound is not None:
        payload_path = payloads_dir / f"update-{update_id}-{outbound['method']}.json"
        atomic_write_file(payload_path, canonical_json_bytes(outbound))
        payload_paths.append(payload_path)

    audit_path = audit_dir / TELEGRAM_AUDIT_LOG
    _append_audit(
        audit_path,
        {
            "operation": "telegram_update_recorded",
            "received_at": received_at,
            "update_id": update_id,
            "update_path": _relative(update_path, repo_root),
            "payload_paths": [_relative(path, repo_root) for path in payload_paths],
            "api_path": telegram_api_path("sendMessage", config) if payload_paths else None,
            "config": sanitize_telegram_log_value(config),
        },
    )
    return {
        "message": "telegram_update_recorded",
        "update_path": _relative(update_path, repo_root),
        "payload_paths": [_relative(path, repo_root) for path in payload_paths],
        "audit_path": _relative(audit_path, repo_root),
    }


def _payload_for_update(update: dict[str, Any]) -> dict[str, Any] | None:
    message = update.get("message")
    if not isinstance(message, dict):
        return None
    text = message.get("text")
    if text != "/hermesops-shadow":
        return None
    chat = message.get("chat")
    if not isinstance(chat, dict) or not isinstance(chat.get("id"), int):
        raise ValueError("telegram_update_invalid_chat")
    message_id = message.get("message_id")
    reply_to = message_id if isinstance(message_id, int) else None
    return build_send_message_payload(
        chat["id"],
        "SHADOW ONLY - NOT EXECUTED. Telegram update recorded for HermesOps runtime adapter.",
        reply_to_message_id=reply_to,
    )


def _append_audit(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sanitized = sanitize_telegram_log_value(record)
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    line = json.dumps(sanitized, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    path.write_text(existing + line, encoding="utf-8")


def _sanitize(value: Any, *, parent_key: str) -> Any:
    normalized_key = parent_key.lower()
    if normalized_key in _TOKEN_KEYS:
        return TELEGRAM_TOKEN_PLACEHOLDER
    if normalized_key in _SECRET_KEYS:
        return TELEGRAM_SECRET_PLACEHOLDER
    if isinstance(value, str):
        return _sanitize_string(value)
    if isinstance(value, list):
        return [_sanitize(item, parent_key="") for item in value]
    if isinstance(value, dict):
        return {key: _sanitize(nested, parent_key=str(key)) for key, nested in value.items()}
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return _sanitize_string(str(value))


def _sanitize_string(value: str) -> str:
    value = _TELEGRAM_BOT_URL_TOKEN_RE.sub(rf"\1{TELEGRAM_TOKEN_PLACEHOLDER}\3", value)
    value = _TELEGRAM_TOKEN_RE.sub(TELEGRAM_TOKEN_PLACEHOLDER, value)
    value = re.sub(
        r"\b(webhook[_-]?secret|telegram[_-]?secret)\s*[:=]\s*[^\s,;}]+",
        lambda match: f"{match.group(1)}={TELEGRAM_SECRET_PLACEHOLDER}",
        value,
        flags=re.IGNORECASE,
    )
    return value


def _update_id(update: dict[str, Any]) -> int:
    update_id = update.get("update_id")
    if not isinstance(update_id, int):
        raise ValueError("telegram_update_id_required")
    return update_id


def _require_token(config: dict[str, str]) -> None:
    token = config.get("bot_token")
    if not isinstance(token, str) or not token:
        raise ValueError("telegram bot token is required")


def _validate_method(method: str) -> None:
    if not _METHOD_RE.fullmatch(method):
        raise ValueError("telegram method is invalid")


def _relative(path: Path, repo_root: Path) -> str:
    return path.relative_to(repo_root).as_posix()
