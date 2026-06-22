from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from .models import canonical_json, load_json_object
from .provisioner import EXPECTED_FILES
from .security import assert_within_directory, validate_tenant_id


INSTALL_PLAN_FILE = "INSTALL_PLAN.json"
ROLLBACK_PLAN_FILE = "ROLLBACK_PLAN.json"
EXPECTED_PACKAGE_FILES = frozenset(EXPECTED_FILES)
INSTALL_PAYLOAD_FILES = tuple(EXPECTED_FILES)


def create_install_plan(
    package_path: str | Path,
    runtime_root: str | Path,
    output_path: str | Path,
) -> dict[str, Any]:
    repo_root = _find_git_root(Path.cwd())
    package_dir = _resolve_repo_path(package_path, repo_root, "package")
    runtime_root_dir = _resolve_repo_path(runtime_root, repo_root, "runtime-root")
    output_dir = _resolve_repo_path(output_path, repo_root, "output")

    if not package_dir.is_dir():
        raise ValueError(f"package path is not a directory: {package_dir}")
    _validate_package_shape(package_dir)

    manifest_path = package_dir / "INSTALL_MANIFEST.json"
    manifest = load_json_object(manifest_path)
    tenant_id = manifest.get("tenant_id")
    tenant_id = validate_tenant_id(tenant_id)
    generated_files = _validated_generated_file_paths(manifest, package_dir)

    target_path = runtime_root_dir / "tenants" / tenant_id
    target_relative = target_path.relative_to(repo_root)
    if _contains_symlink_component(repo_root, target_relative):
        raise ValueError("symlink escape is not allowed")
    if target_path.exists():
        raise ValueError(f"destination_exists: {target_path}")

    install_operations = _install_operations(package_dir, target_path)
    rollback_operations = _rollback_operations(install_operations)
    install_plan = {
        "mode": "dry-run",
        "tenant_id": tenant_id,
        "package_path": str(package_dir),
        "repository_root": str(repo_root),
        "runtime_root": str(runtime_root_dir),
        "target_path": str(target_path),
        "copy_files": generated_files,
        "operations": install_operations,
    }
    rollback_plan = {
        "mode": "dry-run",
        "tenant_id": tenant_id,
        "repository_root": str(repo_root),
        "target_path": str(target_path),
        "operations": rollback_operations,
    }

    _write_plans(output_dir, install_plan, rollback_plan)
    return install_plan


def _find_git_root(start: Path) -> Path:
    current = start.resolve(strict=False)
    for candidate in (current, *current.parents):
        if (candidate / ".git").exists():
            return candidate
    raise ValueError(f"git repository root not found from: {start}")


def _resolve_repo_path(path: str | Path, repo_root: Path, label: str) -> Path:
    raw = Path(path)
    if any(part == "~" or part.startswith("~/") for part in raw.parts):
        raise ValueError(f"home expansion paths are not allowed for {label}")
    if any(part == ".." for part in raw.parts):
        raise ValueError("path traversal is not allowed")
    if raw.is_absolute():
        if label == "output":
            raise ValueError("absolute output paths are not allowed")
        raise ValueError(f"absolute {label} paths are not allowed")
    if _contains_symlink_component(repo_root, raw):
        raise ValueError("symlink escape is not allowed")

    resolved = (repo_root / raw).resolve(strict=False)
    try:
        resolved.relative_to(repo_root)
    except ValueError as exc:
        raise ValueError(f"{label} path must stay inside repository root") from exc
    return resolved


def _contains_symlink_component(root: Path, relative_path: Path) -> bool:
    current = root
    for part in relative_path.parts:
        current = current / part
        if current.exists() and current.is_symlink():
            return True
    return False


def _validate_package_shape(package_dir: Path) -> None:
    entries = list(package_dir.iterdir())
    actual_names = {entry.name for entry in entries}
    if actual_names != EXPECTED_PACKAGE_FILES:
        expected = ", ".join(sorted(EXPECTED_PACKAGE_FILES))
        actual = ", ".join(sorted(actual_names)) or "<empty>"
        raise ValueError(
            f"package files must be exactly [{expected}], found [{actual}]"
        )
    for entry in entries:
        if entry.is_symlink():
            raise ValueError(f"symlink is not allowed inside package: {entry.name}")
        if not entry.is_file():
            raise ValueError(f"package files must be regular files: {entry.name}")


def _validated_generated_file_paths(
    manifest: dict[str, Any], package_dir: Path
) -> list[str]:
    generated_files = manifest.get("generated_files", {})
    if not isinstance(generated_files, dict):
        raise ValueError("generated_files must be an object")

    paths = []
    for name, expected_hash in generated_files.items():
        if not isinstance(name, str) or not name:
            raise ValueError("generated file path must be a non-empty string")
        if not isinstance(expected_hash, str) or not expected_hash:
            raise ValueError(f"generated file hash must be a non-empty string: {name}")
        file_path = Path(name)
        if file_path.is_absolute() or any(part == ".." for part in file_path.parts):
            raise ValueError(f"unsafe generated file path: {name}")

    expected_generated = set(EXPECTED_PACKAGE_FILES - {"INSTALL_MANIFEST.json"})
    if set(generated_files) != expected_generated:
        expected = ", ".join(sorted(expected_generated))
        actual = ", ".join(sorted(generated_files)) or "<empty>"
        raise ValueError(
            f"generated_files must match package payload files [{expected}], found [{actual}]"
        )

    for name, expected_hash in generated_files.items():
        file_path = Path(name)
        target = package_dir / file_path
        assert_within_directory(target, package_dir)
        if not target.is_file():
            raise ValueError(f"generated file is missing: {name}")
        actual_hash = hashlib.sha256(target.read_bytes()).hexdigest()
        if actual_hash != expected_hash:
            raise ValueError(f"hash mismatch for generated file: {name}")
        paths.append(name)
    return sorted(paths)


def _install_operations(package_dir: Path, target_path: Path) -> list[dict[str, str]]:
    operations = [{"action": "create_directory", "path": str(target_path)}]
    for name in sorted(INSTALL_PAYLOAD_FILES):
        operations.append(
            {
                "action": "copy_file",
                "source": str(package_dir / name),
                "destination": str(target_path / name),
            }
        )
    return operations


def _rollback_operations(
    install_operations: list[dict[str, str]],
) -> list[dict[str, str]]:
    operations: list[dict[str, str]] = []
    for operation in reversed(install_operations):
        if operation["action"] == "copy_file":
            operations.append(
                {"action": "remove_file", "path": operation["destination"]}
            )
        elif operation["action"] == "create_directory":
            operations.append({"action": "remove_directory", "path": operation["path"]})
    return operations


def _write_plans(
    output_dir: Path, install_plan: dict[str, Any], rollback_plan: dict[str, Any]
) -> None:
    if output_dir.exists() and not output_dir.is_dir():
        raise ValueError(f"output path exists and is not a directory: {output_dir}")

    parent = output_dir.parent
    parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}.", dir=parent))
    backup: Path | None = None
    try:
        _write_plan(staging, INSTALL_PLAN_FILE, install_plan)
        _write_plan(staging, ROLLBACK_PLAN_FILE, rollback_plan)
        if output_dir.exists():
            for existing in output_dir.iterdir():
                if existing.name not in (INSTALL_PLAN_FILE, ROLLBACK_PLAN_FILE):
                    raise ValueError(f"unexpected file in output directory: {existing.name}")
                if existing.is_symlink():
                    raise ValueError(
                        f"symlink is not allowed inside output directory: {existing.name}"
                    )
                if not existing.is_file():
                    raise ValueError(
                        f"unexpected directory in output directory: {existing.name}"
                    )
            backup = Path(
                tempfile.mkdtemp(prefix=f".{output_dir.name}.backup.", dir=parent)
            )
            shutil.rmtree(backup)
            os.replace(output_dir, backup)
            try:
                os.replace(staging, output_dir)
                staging = output_dir
            except BaseException:
                if not output_dir.exists() and backup.exists():
                    os.replace(backup, output_dir)
                    backup = None
                raise
        else:
            os.replace(staging, output_dir)
            staging = output_dir
    finally:
        if staging.exists() and staging != output_dir:
            shutil.rmtree(staging)
        if backup is not None and backup.exists():
            shutil.rmtree(backup)


def _write_plan(output_dir: Path, name: str, content: dict[str, Any]) -> None:
    target = output_dir / name
    assert_within_directory(target, output_dir)
    _write_atomic(target, canonical_json(content))


def _write_atomic(target: Path, content: str) -> None:
    temporary = target.with_name(f".{target.name}.tmp")
    temporary.write_text(content, encoding="utf-8")
    os.replace(temporary, target)
