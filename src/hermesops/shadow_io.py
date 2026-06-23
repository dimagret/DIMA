from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path


PREVIEW_FILES = (
    "OWNER_PREVIEW.json",
    "OWNER_PREVIEW.md",
    "CALLBACK_OPTIONS.json",
    "SHADOW_AUDIT_LOG.jsonl",
)


def _fsync_directory(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _test_failure_point() -> str | None:
    return None


def _raise_for_test_failure_point(name: str) -> None:
    if _test_failure_point() == name:
        raise OSError(f"forced test failure: {name}")


def _check_preview_shape(path: Path) -> None:
    if path.is_symlink() or not path.is_dir():
        raise ValueError("preview_integrity_error: preview output must be a directory")
    entries = list(path.iterdir())
    names = {entry.name for entry in entries}
    if names != set(PREVIEW_FILES):
        raise ValueError("preview_integrity_error: preview file set mismatch")
    for entry in entries:
        if entry.name.startswith(".") or entry.is_symlink() or not entry.is_file():
            raise ValueError("preview_integrity_error: invalid preview entry")


def atomic_write_preview(output: Path, outputs: dict[str, bytes]) -> str:
    if set(outputs) != set(PREVIEW_FILES):
        raise ValueError("preview_integrity_error: incomplete preview")
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{output.name}.staging.", dir=output.parent))
    backup: Path | None = None
    try:
        for name in PREVIEW_FILES:
            target = staging / name
            with target.open("xb") as handle:
                handle.write(outputs[name])
                handle.flush()
                os.fsync(handle.fileno())
        _fsync_directory(staging)
        if output.exists():
            _check_preview_shape(output)
            current = {name: (output / name).read_bytes() for name in PREVIEW_FILES}
            if current == outputs:
                shutil.rmtree(staging)
                _fsync_directory(output.parent)
                return "shadow_preview_idempotent"
            backup = Path(tempfile.mkdtemp(prefix=f".{output.name}.backup.", dir=output.parent))
            shutil.rmtree(backup)
            os.replace(output, backup)
            _raise_for_test_failure_point("after_backup_replace")
            try:
                os.replace(staging, output)
                staging = output
            except BaseException:
                if not output.exists() and backup.exists():
                    os.replace(backup, output)
                    backup = None
                raise
        else:
            os.replace(staging, output)
            staging = output
        _fsync_directory(output.parent)
        return "shadow_preview_generated"
    except BaseException:
        if backup is not None and backup.exists() and not output.exists():
            os.replace(backup, output)
            backup = None
        raise
    finally:
        if staging.exists() and staging != output:
            shutil.rmtree(staging)
        if backup is not None and backup.exists():
            shutil.rmtree(backup)


def atomic_write_file(path: Path, data: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.is_symlink() or not path.is_file():
            raise ValueError("decision_id_conflict")
        if path.read_bytes() == data:
            return "duplicate_decision_ignored"
        raise ValueError("decision_id_conflict")
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temp = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        _raise_for_test_failure_point("before_replace")
        os.replace(temp, path)
        _fsync_directory(path.parent)
        return "owner_decision_event_written"
    finally:
        if temp.exists():
            temp.unlink()
