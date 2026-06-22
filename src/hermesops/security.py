from __future__ import annotations

import re
from pathlib import Path
from typing import Any


FORBIDDEN_KEYS = {"token", "api_key", "password", "secret", "auth"}
FORBIDDEN_KEY_TOKENS = {"token", "password", "secret", "auth"}
TENANT_ID_RE = re.compile(r"^[a-z0-9-]+$")
PROTECTED_PREFIXES = (
    Path.home() / ".hermes",
    Path.home() / ".codex",
    Path("/etc"),
    Path("/usr"),
)


def validate_tenant_id(tenant_id: Any) -> str:
    if not isinstance(tenant_id, str) or not TENANT_ID_RE.fullmatch(tenant_id):
        raise ValueError(
            "tenant_id must contain only lowercase letters, digits, and hyphen"
        )
    return tenant_id


def reject_forbidden_keys(value: Any) -> None:
    if isinstance(value, dict):
        for key, nested in value.items():
            if isinstance(key, str) and _is_forbidden_key(key):
                raise ValueError(f"forbidden key is not allowed: {key}")
            reject_forbidden_keys(nested)
    elif isinstance(value, list):
        for item in value:
            reject_forbidden_keys(item)


def _is_forbidden_key(key: str) -> bool:
    tokenized = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", key)
    parts = [part.lower() for part in re.split(r"[^A-Za-z0-9]+", tokenized) if part]
    normalized = "".join(parts)
    return (
        any(part in FORBIDDEN_KEY_TOKENS for part in parts)
        or normalized == "apikey"
        or key.lower() in FORBIDDEN_KEYS
    )


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def _contains_existing_symlink(path: Path) -> bool:
    current = Path.cwd() if not path.is_absolute() else Path(path.anchor)
    for part in path.parts:
        if part in ("", path.anchor):
            continue
        current = current / part
        if current.exists() and current.is_symlink():
            return True
    return False


def assert_safe_output_path(path: str | Path) -> Path:
    output = Path(path)
    if any(part == "~" or part.startswith("~/") for part in output.parts):
        raise ValueError("home expansion paths are not allowed")
    if any(part == ".." for part in output.parts):
        raise ValueError("path traversal is not allowed")

    resolved = output.expanduser().resolve(strict=False)
    for protected in PROTECTED_PREFIXES:
        if _is_relative_to(resolved, protected.resolve(strict=False)):
            raise ValueError(f"protected path is not allowed: {protected}")

    if _contains_existing_symlink(output):
        raise ValueError("symlink escape is not allowed")

    if output.is_absolute():
        raise ValueError("absolute output paths are not allowed")

    return resolved


def assert_within_directory(path: Path, directory: Path) -> None:
    if not _is_relative_to(path.resolve(strict=False), directory.resolve(strict=False)):
        raise ValueError("provisioner attempted to write outside output directory")
