from __future__ import annotations

import errno
import fcntl
import hashlib
import json
import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from . import __version__
from .installer import (
    _contains_symlink_component,
    _find_git_root,
    _fingerprint_files,
    _sha256_file,
)
from .models import load_json_object
from .security import assert_within_directory, validate_tenant_id


OUTPUT_FILES = (
    "PROCESS_STATE.json",
    "ACTION_PLAN.json",
    "APPROVAL_REQUESTS.json",
    "AUDIT_LOG.jsonl",
)
TENANT_FILES = frozenset(
    (
        "SOUL.md",
        "AGENTS.md",
        "BUSINESS_PROFILE.json",
        "PLAYBOOK.json",
        "INSTALL_MANIFEST.json",
        "INSTALL_RECEIPT.json",
    )
)
TENANT_PAYLOAD_FILES = frozenset(
    (
        "SOUL.md",
        "AGENTS.md",
        "BUSINESS_PROFILE.json",
        "PLAYBOOK.json",
    )
)
TENANT_INSTALLED_FILES = TENANT_PAYLOAD_FILES | {"INSTALL_MANIFEST.json"}
RECEIPT_KEYS = frozenset(
    (
        "copied_files",
        "fingerprint",
        "install_plan_hash",
        "install_plan_path",
        "plan_dir",
        "repository_root",
        "rollback_plan_hash",
        "rollback_plan_path",
        "runtime_root",
        "target_path",
        "tenant_id",
    )
)


@contextmanager
def repository_cwd(path: Path) -> Iterator[None]:
    previous = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(previous)


def canonical_json_bytes(data: Any) -> bytes:
    return (
        json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n"
    ).encode("utf-8")


def canonical_json_text(data: Any) -> str:
    return canonical_json_bytes(data).decode("utf-8")


def event_sha256(event: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(
            event,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def resolve_repo_path(path: str | Path, repo_root: Path, label: str) -> Path:
    raw = Path(path)
    if any(part == "~" or part.startswith("~/") for part in raw.parts):
        raise ValueError(f"home expansion paths are not allowed for {label}")
    if any(part == ".." for part in raw.parts):
        raise ValueError("path traversal is not allowed")
    if raw.is_absolute():
        raise ValueError(f"absolute {label} paths are not allowed")
    if _contains_symlink_component(repo_root, raw):
        raise ValueError("symlink escape is not allowed")
    resolved = (repo_root / raw).resolve(strict=False)
    try:
        resolved.relative_to(repo_root)
    except ValueError as exc:
        raise ValueError(f"{label} path must stay inside repository root") from exc
    return resolved


def current_repo_root() -> Path:
    return _find_git_root(Path.cwd())


def verify_tenant_root(tenant_root: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    try:
        repo_root = current_repo_root()
        if not tenant_root.is_dir() or tenant_root.is_symlink():
            raise ValueError("tenant root must be a directory")
        entries = list(tenant_root.iterdir())
        names = {entry.name for entry in entries}
        if names != TENANT_FILES:
            raise ValueError("tenant file set mismatch")
        for entry in entries:
            if entry.name.startswith("."):
                raise ValueError("hidden files are not allowed")
            if entry.is_symlink() or not entry.is_file():
                raise ValueError("tenant entries must be regular files")
        manifest = load_json_object(tenant_root / "INSTALL_MANIFEST.json")
        receipt = load_json_object(tenant_root / "INSTALL_RECEIPT.json")
        business = load_json_object(tenant_root / "BUSINESS_PROFILE.json")
        playbook = load_json_object(tenant_root / "PLAYBOOK.json")

        tenant_id = validate_tenant_id(manifest.get("tenant_id"))
        if receipt.get("tenant_id") != tenant_id or business.get("tenant_id") != tenant_id:
            raise ValueError("tenant_id mismatch")
        if manifest.get("platform_version") != __version__:
            raise ValueError("platform_version mismatch")
        if playbook.get("process_type") != "lead_to_proposal":
            raise ValueError("process_type mismatch")
        generated = manifest.get("generated_files")
        fingerprint = receipt.get("fingerprint")
        copied_files = receipt.get("copied_files")
        if (
            set(receipt) != RECEIPT_KEYS
            or not isinstance(generated, dict)
            or not isinstance(fingerprint, dict)
            or not isinstance(copied_files, list)
        ):
            raise ValueError("missing installation fingerprint")
        if (
            set(generated) != TENANT_PAYLOAD_FILES
            or set(fingerprint) != TENANT_INSTALLED_FILES
            or copied_files != sorted(TENANT_INSTALLED_FILES)
        ):
            raise ValueError("installation fingerprint mismatch")
        if receipt.get("repository_root") != str(repo_root):
            raise ValueError("receipt repository_root mismatch")
        if receipt.get("target_path") != str(tenant_root):
            raise ValueError("receipt target_path mismatch")
        runtime_root = tenant_root.parent.parent
        if receipt.get("runtime_root") != str(runtime_root):
            raise ValueError("receipt runtime_root mismatch")

        actual_installed = _fingerprint_files(
            tenant_root, sorted(TENANT_INSTALLED_FILES)
        )
        if fingerprint != actual_installed:
            raise ValueError("installation fingerprint mismatch")
        for name in sorted(TENANT_PAYLOAD_FILES):
            digest = actual_installed[name]
            if generated.get(name) != digest:
                raise ValueError(f"hash mismatch: {name}")
        return business, playbook
    except ValueError as exc:
        if str(exc).startswith("tenant_integrity_error"):
            raise
        raise ValueError(f"tenant_integrity_error: {exc}") from None
    except OSError as exc:
        raise ValueError(f"tenant_integrity_error: {exc}") from None


def validate_workspace_shape(workspace: Path) -> None:
    try:
        if not workspace.exists():
            return
        if workspace.is_symlink() or not workspace.is_dir():
            raise ValueError("workspace must be a directory")
        entries = list(workspace.iterdir())
        names = {entry.name for entry in entries}
        if names != set(OUTPUT_FILES):
            raise ValueError("workspace file set mismatch")
        for entry in entries:
            if entry.name.startswith("."):
                raise ValueError("hidden files are not allowed")
            if entry.is_symlink() or not entry.is_file():
                raise ValueError("workspace entries must be regular files")
    except ValueError as exc:
        if str(exc).startswith("workspace_integrity_error"):
            raise
        raise ValueError(f"workspace_integrity_error: {exc}") from None
    except OSError as exc:
        raise ValueError(f"workspace_integrity_error: {exc}") from None


def load_workspace(workspace: Path) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    validate_workspace_shape(workspace)
    if not workspace.exists():
        return None, []
    state = load_json_object(workspace / "PROCESS_STATE.json")
    audit_lines = []
    for line in (workspace / "AUDIT_LOG.jsonl").read_text(encoding="utf-8").splitlines():
        audit_lines.append(json.loads(line))
    return state, audit_lines


def assert_workspace_output_path(path: Path, workspace: Path) -> None:
    assert_within_directory(path, workspace)
    if path.parent != workspace:
        raise ValueError("workspace output must be a direct child")


def lock_path_for_workspace(workspace: Path) -> Path:
    return workspace.parent / ".locks" / f"{workspace.name}.lock"


@contextmanager
def process_lock(workspace: Path) -> Iterator[Path]:
    locks_dir = workspace.parent / ".locks"
    if locks_dir.is_symlink():
        raise ValueError("workspace_integrity_error: symlink locks directory")
    if locks_dir.exists() and not locks_dir.is_dir():
        raise ValueError("workspace_integrity_error: locks path is not a directory")
    locks_dir.mkdir(parents=True, exist_ok=True)
    lock_path = lock_path_for_workspace(workspace)
    assert_within_directory(lock_path, locks_dir)
    lock_file = lock_path.open("a+", encoding="utf-8")
    try:
        try:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in {errno.EACCES, errno.EAGAIN}:
                raise ValueError("process_locked") from None
            raise
        try:
            yield lock_path
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    finally:
        lock_file.close()


def _test_failure_point() -> str | None:
    return None


def _raise_for_test_failure_point(name: str) -> None:
    if _test_failure_point() == name:
        raise OSError(f"forced test failure: {name}")


def write_snapshot(workspace: Path, outputs: dict[str, bytes]) -> None:
    if set(outputs) != set(OUTPUT_FILES):
        raise ValueError("workspace_integrity_error: incomplete snapshot")
    workspace.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{workspace.name}.staging.", dir=workspace.parent))
    backup: Path | None = None
    try:
        for index, name in enumerate(OUTPUT_FILES, start=1):
            if index == 2:
                _raise_for_test_failure_point("second_output_write")
            target = staging / name
            assert_workspace_output_path(target, staging)
            with target.open("xb") as handle:
                handle.write(outputs[name])
                handle.flush()
                os.fsync(handle.fileno())
        _fsync_directory(staging)
        if workspace.exists():
            backup = Path(tempfile.mkdtemp(prefix=f".{workspace.name}.backup.", dir=workspace.parent))
            shutil.rmtree(backup)
            os.replace(workspace, backup)
            _raise_for_test_failure_point("after_backup_replace")
            try:
                os.replace(staging, workspace)
                staging = workspace
            except BaseException:
                if not workspace.exists() and backup.exists():
                    os.replace(backup, workspace)
                    backup = None
                raise
        else:
            os.replace(staging, workspace)
            staging = workspace
        _fsync_directory(workspace.parent)
    except BaseException:
        if backup is not None and backup.exists() and not workspace.exists():
            os.replace(backup, workspace)
            backup = None
        raise
    finally:
        if staging.exists() and staging != workspace:
            shutil.rmtree(staging)
        if backup is not None and backup.exists():
            shutil.rmtree(backup)


def _fsync_directory(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
