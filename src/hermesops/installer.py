from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

from .locking import tenant_lock
from .models import canonical_json, load_json_object
from .provisioner import EXPECTED_FILES
from .security import assert_within_directory, validate_tenant_id


INSTALL_PLAN_FILE = "INSTALL_PLAN.json"
ROLLBACK_PLAN_FILE = "ROLLBACK_PLAN.json"
INSTALL_RECEIPT_FILE = "INSTALL_RECEIPT.json"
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


def apply_install_plan(plan_dir: str | Path) -> dict[str, Any]:
    repo_root = _find_git_root(Path.cwd())
    plan_dir_path = _resolve_plan_dir(plan_dir, repo_root)
    install_plan_path = plan_dir_path / INSTALL_PLAN_FILE
    rollback_plan_path = plan_dir_path / ROLLBACK_PLAN_FILE
    plan = load_json_object(install_plan_path)
    rollback_plan = load_json_object(rollback_plan_path)
    tenant_id = validate_tenant_id(plan.get("tenant_id"))
    runtime_root = _validated_plan_path(plan, "runtime_root", repo_root)
    target_path = _validated_plan_path(plan, "target_path", repo_root)

    with tenant_lock(runtime_root, tenant_id):
        _hold_lock_for_test()
        _validate_plan_pair(plan, rollback_plan, tenant_id, target_path)
        if target_path != runtime_root / "tenants" / tenant_id:
            raise ValueError("install plan target_path does not match runtime_root tenant")
        if target_path.exists():
            raise ValueError(f"destination_exists: {target_path}")
        copy_operations, copied_hashes = _validated_install_copy_operations(
            plan, target_path, repo_root
        )
        receipt = {
            "copied_files": sorted(copied_hashes),
            "fingerprint": {name: copied_hashes[name] for name in sorted(copied_hashes)},
            "install_plan_hash": _sha256_file(install_plan_path),
            "install_plan_path": str(install_plan_path),
            "plan_dir": str(plan_dir_path),
            "repository_root": str(repo_root),
            "rollback_plan_hash": _sha256_file(rollback_plan_path),
            "rollback_plan_path": str(rollback_plan_path),
            "runtime_root": str(runtime_root),
            "target_path": str(target_path),
            "tenant_id": tenant_id,
        }
        quarantine_relative = _install_quarantine_relative_path(tenant_id, receipt)
        quarantine_path = _install_quarantine_path(runtime_root, quarantine_relative)
        if quarantine_path.exists():
            raise ValueError(f"quarantine_exists: {quarantine_relative}")
        staging_tenant = _create_staging_tenant(runtime_root, tenant_id)
        replaced = False
        try:
            for source, destination_name in copy_operations:
                staging_destination = staging_tenant / destination_name
                _copy_file_synced(source, staging_destination)
            _write_install_receipt(staging_tenant / INSTALL_RECEIPT_FILE, receipt)
            _fsync_directory(staging_tenant)
            target_path.parent.mkdir(parents=True, exist_ok=True)
            os.replace(staging_tenant, target_path)
            replaced = True
            _raise_for_test_failure_point("after_install_replace")
            _fsync_directory(target_path.parent)
            return receipt
        except BaseException:
            if replaced and target_path.exists():
                _recover_replaced_install(target_path, quarantine_path)
                raise ValueError(
                    f"install_recovery_required: {quarantine_relative}"
                ) from None
            if not replaced and staging_tenant.exists():
                shutil.rmtree(staging_tenant)
            raise


def rollback_install(plan_dir: str | Path) -> dict[str, Any]:
    repo_root = _find_git_root(Path.cwd())
    plan_dir_path = _resolve_plan_dir(plan_dir, repo_root)
    install_plan_path = plan_dir_path / INSTALL_PLAN_FILE
    rollback_plan_path = plan_dir_path / ROLLBACK_PLAN_FILE
    install_plan = load_json_object(install_plan_path)
    rollback_plan = load_json_object(rollback_plan_path)
    tenant_id = validate_tenant_id(rollback_plan.get("tenant_id"))
    target_path = _validated_plan_path(rollback_plan, "target_path", repo_root)
    _validate_plan_pair(install_plan, rollback_plan, tenant_id, target_path)
    runtime_root = _validated_plan_path(install_plan, "runtime_root", repo_root)
    install_receipt_path = target_path / INSTALL_RECEIPT_FILE
    receipt = load_json_object(install_receipt_path)
    receipt_tenant_id = validate_tenant_id(receipt.get("tenant_id"))
    if receipt_tenant_id != tenant_id:
        raise ValueError("receipt tenant_id does not match rollback plan")
    receipt_runtime_root = _validated_plan_path(receipt, "runtime_root", repo_root)
    receipt_target_path = _validated_plan_path(receipt, "target_path", repo_root)
    if receipt_runtime_root != runtime_root:
        raise ValueError("receipt runtime_root does not match install plan")
    if receipt_target_path != target_path:
        raise ValueError("receipt target_path does not match rollback plan")
    if target_path != runtime_root / "tenants" / tenant_id:
        raise ValueError("receipt target_path does not match runtime_root tenant")
    if receipt.get("plan_dir") != str(plan_dir_path):
        raise ValueError("receipt plan_dir does not match requested plan-dir")
    if receipt.get("install_plan_hash") != _sha256_file(install_plan_path):
        raise ValueError("receipt install_plan_hash does not match current plan")
    if receipt.get("rollback_plan_hash") != _sha256_file(rollback_plan_path):
        raise ValueError("receipt rollback_plan_hash does not match current plan")

    copied_files = receipt.get("copied_files")
    if not isinstance(copied_files, list) or not all(
        isinstance(name, str) and name and Path(name).name == name for name in copied_files
    ):
        raise ValueError("receipt copied_files must be a list of file names")
    fingerprint = receipt.get("fingerprint")
    if not isinstance(fingerprint, dict) or not all(
        isinstance(name, str)
        and isinstance(digest, str)
        and Path(name).name == name
        and digest
        for name, digest in fingerprint.items()
    ):
        raise ValueError("receipt fingerprint must map file names to hashes")
    if sorted(copied_files) != sorted(fingerprint):
        raise ValueError("receipt fingerprint does not match copied_files")

    with tenant_lock(runtime_root, tenant_id):
        _hold_lock_for_test()
        _validate_rollback_target(target_path, copied_files, fingerprint)
        quarantine_path = _next_quarantine_path(runtime_root, tenant_id)
        os.replace(target_path, quarantine_path)
        tenants_dir = runtime_root / "tenants"
        if tenants_dir.exists():
            try:
                tenants_dir.rmdir()
            except OSError:
                pass
        return {
            "quarantine_path": str(quarantine_path),
            "runtime_root": str(runtime_root),
            "target_path": str(target_path),
            "tenant_id": tenant_id,
        }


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


def _resolve_plan_dir(plan_dir: str | Path, repo_root: Path) -> Path:
    plan_dir_path = _resolve_repo_path(plan_dir, repo_root, "plan-dir")
    if not plan_dir_path.is_dir():
        raise ValueError(f"plan-dir path is not a directory: {plan_dir_path}")
    for name in (INSTALL_PLAN_FILE, ROLLBACK_PLAN_FILE):
        path = plan_dir_path / name
        if path.is_symlink():
            raise ValueError(f"symlink is not allowed inside plan-dir: {name}")
        if not path.is_file():
            raise ValueError(f"plan-dir is missing required file: {name}")
    return plan_dir_path


def _validate_plan_pair(
    install_plan: dict[str, Any],
    rollback_plan: dict[str, Any],
    tenant_id: str,
    target_path: Path,
) -> None:
    if rollback_plan.get("tenant_id") != tenant_id:
        raise ValueError("rollback plan tenant_id does not match install plan")
    if Path(str(rollback_plan.get("target_path", ""))) != target_path:
        raise ValueError("rollback plan target_path does not match install plan")
    install_operations = install_plan.get("operations")
    rollback_operations = rollback_plan.get("operations")
    if not isinstance(install_operations, list) or not isinstance(
        rollback_operations, list
    ):
        raise ValueError("install and rollback plan operations must be lists")
    if not all(isinstance(operation, dict) for operation in install_operations):
        raise ValueError("install plan operations must be objects")
    if rollback_operations != _rollback_operations(install_operations):
        raise ValueError("rollback plan operations do not match install plan")


def _validated_install_copy_operations(
    install_plan: dict[str, Any],
    target_path: Path,
    repo_root: Path,
) -> tuple[list[tuple[Path, str]], dict[str, str]]:
    copy_operations: list[tuple[Path, str]] = []
    copied_hashes: dict[str, str] = {}
    for operation in install_plan.get("operations", []):
        action = operation.get("action")
        if action == "create_directory":
            if Path(operation.get("path", "")) != target_path:
                raise ValueError("install plan create_directory path mismatch")
            continue
        if action != "copy_file":
            raise ValueError(f"unsupported install operation: {action}")
        source = _validated_operation_path(operation, "source", repo_root)
        destination = _validated_operation_path(operation, "destination", repo_root)
        if destination.parent != target_path:
            raise ValueError("install plan copy destination must be inside tenant")
        if destination.name == INSTALL_RECEIPT_FILE:
            raise ValueError("install plan cannot copy receipt file")
        if source.is_symlink():
            raise ValueError("symlink is not allowed inside install plan source")
        if destination.name in copied_hashes:
            raise ValueError(f"duplicate install destination: {destination.name}")
        copy_operations.append((source, destination.name))
        copied_hashes[destination.name] = _sha256_file(source)
    return copy_operations, copied_hashes


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fingerprint_files(directory: Path, names: list[str]) -> dict[str, str]:
    return {name: _sha256_file(directory / name) for name in sorted(names)}


def _install_quarantine_relative_path(
    tenant_id: str, receipt: dict[str, Any]
) -> Path:
    fingerprint = hashlib.sha256(canonical_json(receipt).encode("utf-8")).hexdigest()
    return Path(".quarantine") / f"install-{tenant_id}-{fingerprint}"


def _install_quarantine_path(runtime_root: Path, relative_path: Path) -> Path:
    quarantine_root = runtime_root / ".quarantine"
    if quarantine_root.is_symlink():
        raise ValueError("symlink is not allowed for runtime quarantine directory")
    if quarantine_root.exists() and not quarantine_root.is_dir():
        raise ValueError(f"runtime quarantine path is not a directory: {quarantine_root}")
    quarantine_path = runtime_root / relative_path
    assert_within_directory(quarantine_path, quarantine_root)
    return quarantine_path


def _recover_replaced_install(target_path: Path, quarantine_path: Path) -> None:
    if quarantine_path.exists():
        raise ValueError(
            f"quarantine_exists: {quarantine_path.relative_to(quarantine_path.parent.parent)}"
        )
    quarantine_path.parent.mkdir(parents=True, exist_ok=True)
    os.replace(target_path, quarantine_path)
    _fsync_directory(quarantine_path.parent)
    _fsync_directory(target_path.parent)


def _test_failure_point() -> str | None:
    return None


def _raise_for_test_failure_point(name: str) -> None:
    if _test_failure_point() == name:
        raise OSError(f"forced test failure point: {name}")


def _create_staging_tenant(runtime_root: Path, tenant_id: str) -> Path:
    staging_root = runtime_root / ".staging"
    if staging_root.is_symlink():
        raise ValueError("symlink is not allowed for runtime staging directory")
    if staging_root.exists() and not staging_root.is_dir():
        raise ValueError(f"runtime staging path is not a directory: {staging_root}")
    staging_root.mkdir(parents=True, exist_ok=True)
    if os.stat(runtime_root).st_dev != os.stat(staging_root).st_dev:
        raise ValueError("staging and destination must be on the same filesystem")
    staging_tenant = Path(tempfile.mkdtemp(prefix=f"{tenant_id}.", dir=staging_root))
    assert_within_directory(staging_tenant, staging_root)
    return staging_tenant


def _copy_file_synced(source: Path, destination: Path) -> str:
    if source.is_symlink():
        raise ValueError("symlink is not allowed inside install plan source")
    if destination.exists():
        raise ValueError(f"staging destination already exists: {destination}")
    source_hash = hashlib.sha256()
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    source_fd = os.open(source, os.O_RDONLY | nofollow)
    try:
        destination_fd = os.open(
            destination,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | nofollow,
            0o666,
        )
    except BaseException:
        os.close(source_fd)
        raise

    with os.fdopen(source_fd, "rb") as source_file, os.fdopen(
        destination_fd, "wb"
    ) as destination_file:
        while True:
            chunk = source_file.read(1024 * 1024)
            if not chunk:
                break
            source_hash.update(chunk)
            destination_file.write(chunk)
        destination_file.flush()
        os.fsync(destination_file.fileno())
    digest = source_hash.hexdigest()
    if _sha256_file(destination) != digest:
        raise ValueError(f"hash mismatch after install copy: {source.name}")
    return digest


def _write_install_receipt(path: Path, receipt: dict[str, Any]) -> None:
    with path.open("x", encoding="utf-8") as receipt_file:
        receipt_file.write(canonical_json(receipt))
        receipt_file.flush()
        os.fsync(receipt_file.fileno())


def _fsync_directory(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _validate_rollback_target(
    target_path: Path, copied_files: list[str], fingerprint: dict[str, str]
) -> None:
    expected_names = set(copied_files) | {INSTALL_RECEIPT_FILE}
    actual_names = set()
    for entry in target_path.iterdir():
        if entry.is_symlink():
            raise ValueError(f"rollback_conflict: {entry.name}")
        if not entry.is_file():
            raise ValueError(f"rollback_unknown_file: {entry.name}")
        actual_names.add(entry.name)

    unknown = sorted(actual_names - expected_names)
    if unknown:
        raise ValueError(f"rollback_unknown_file: {unknown[0]}")

    for name in sorted(copied_files):
        file_path = target_path / name
        assert_within_directory(file_path, target_path)
        if name not in actual_names:
            raise ValueError(f"rollback_conflict: {name}")
        if _sha256_file(file_path) != fingerprint[name]:
            raise ValueError(f"rollback_conflict: {name}")


def _next_quarantine_path(runtime_root: Path, tenant_id: str) -> Path:
    quarantine_root = runtime_root / "quarantine"
    if quarantine_root.is_symlink():
        raise ValueError("symlink is not allowed for runtime quarantine directory")
    if quarantine_root.exists() and not quarantine_root.is_dir():
        raise ValueError(f"runtime quarantine path is not a directory: {quarantine_root}")
    quarantine_root.mkdir(parents=True, exist_ok=True)
    for index in range(1000):
        suffix = "" if index == 0 else f"-{index}"
        candidate = quarantine_root / f"{tenant_id}{suffix}"
        assert_within_directory(candidate, quarantine_root)
        if not candidate.exists():
            return candidate
    raise ValueError(f"quarantine path is unavailable for tenant: {tenant_id}")


def _validated_plan_path(
    payload: dict[str, Any], key: str, repo_root: Path
) -> Path:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} must be a non-empty string")
    path = Path(value)
    if not path.is_absolute():
        raise ValueError(f"{key} must be absolute in plan")
    try:
        relative_path = path.relative_to(repo_root)
    except ValueError as exc:
        raise ValueError(f"{key} must stay inside repository root") from exc
    if _contains_symlink_component(repo_root, relative_path):
        raise ValueError("symlink escape is not allowed")
    return path


def _validated_operation_path(
    operation: dict[str, Any], key: str, repo_root: Path
) -> Path:
    value = operation.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"install operation {key} must be a non-empty string")
    path = Path(value)
    if not path.is_absolute():
        raise ValueError(f"install operation {key} must be absolute")
    try:
        relative_path = path.relative_to(repo_root)
    except ValueError as exc:
        raise ValueError(f"install operation {key} must stay inside repository root") from exc
    if _contains_symlink_component(repo_root, relative_path):
        raise ValueError("symlink escape is not allowed")
    return path


def _hold_lock_for_test() -> None:
    hold_seconds = os.environ.get("HERMESOPS_TEST_HOLD_LOCK_SECONDS")
    if hold_seconds is None:
        return
    try:
        seconds = float(hold_seconds)
    except ValueError as exc:
        raise ValueError("HERMESOPS_TEST_HOLD_LOCK_SECONDS must be numeric") from exc
    if seconds > 0:
        time.sleep(seconds)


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
        action = operation.get("action")
        if action == "copy_file":
            destination = operation.get("destination")
            if not isinstance(destination, str) or not destination:
                raise ValueError("install copy_file operation destination is required")
            operations.append(
                {"action": "remove_file", "path": destination}
            )
        elif action == "create_directory":
            path = operation.get("path")
            if not isinstance(path, str) or not path:
                raise ValueError("install create_directory operation path is required")
            operations.append({"action": "remove_directory", "path": path})
        else:
            raise ValueError(f"unsupported install operation: {action}")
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
