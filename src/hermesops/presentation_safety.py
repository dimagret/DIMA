from __future__ import annotations

import re
from typing import Any


SENSITIVE_PLACEHOLDER = "[REDACTED_SENSITIVE_CONTENT]"
UNSAFE_PLACEHOLDER = "[REDACTED_UNSAFE_CONTENT]"
SENSITIVE_REDACTION = "sensitive_content"
UNSAFE_REDACTION = "unsafe_content"

_REDACTION_ORDER = (SENSITIVE_REDACTION, UNSAFE_REDACTION)

_SENSITIVE_PATTERNS = (
    re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{30,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b", re.IGNORECASE),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b", re.IGNORECASE),
    re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    re.compile(r"\b[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----", re.IGNORECASE),
    re.compile(r"\b(?:token|api[_-]?key|password|secret|bot[_-]?token|chat[_-]?id)\s*[:=]", re.IGNORECASE),
)

_UNSAFE_PATTERNS = (
    re.compile(r"\brm\s+-[A-Za-z]*r[A-Za-z]*f\b", re.IGNORECASE),
    re.compile(r"\brm\s+-[A-Za-z]*f[A-Za-z]*r\b", re.IGNORECASE),
    re.compile(r"\bsudo\s+[A-Za-z0-9_./-]+", re.IGNORECASE),
    re.compile(r"\bcurl\b[^\n]*\|\s*(?:/usr/bin/|/bin/)?(?:sh|bash)\b", re.IGNORECASE),
    re.compile(r"\bwget\b[^\n]*\|\s*(?:/usr/bin/|/bin/)?(?:sh|bash)\b", re.IGNORECASE),
    re.compile(r"\b(?:bash|sh)\s+-c\b", re.IGNORECASE),
    re.compile(r"\bpowershell(?:\.exe)?\b", re.IGNORECASE),
    re.compile(r"\$\([^)\n]+\)"),
    re.compile(r"`[^`\n]+`"),
)


def sanitize_presentation_value(value: Any) -> tuple[Any, list[str]]:
    redactions: set[str] = set()
    sanitized = _sanitize(value, redactions)
    return sanitized, [name for name in _REDACTION_ORDER if name in redactions]


def _sanitize(value: Any, redactions: set[str]) -> Any:
    if isinstance(value, str):
        return _sanitize_string(value, redactions)
    if isinstance(value, list):
        return [_sanitize(item, redactions) for item in value]
    if isinstance(value, dict):
        return {key: _sanitize(nested, redactions) for key, nested in value.items()}
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)


def _sanitize_string(value: str, redactions: set[str]) -> str:
    if any(pattern.search(value) for pattern in _SENSITIVE_PATTERNS):
        redactions.add(SENSITIVE_REDACTION)
        return SENSITIVE_PLACEHOLDER
    if any(pattern.search(value) for pattern in _UNSAFE_PATTERNS):
        redactions.add(UNSAFE_REDACTION)
        return UNSAFE_PLACEHOLDER
    return value
