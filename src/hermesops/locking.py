from __future__ import annotations

import errno
import fcntl
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .security import assert_within_directory, validate_tenant_id


def lock_path_for_tenant(runtime_root: Path, tenant_id: str) -> Path:
    tenant_id = validate_tenant_id(tenant_id)
    return runtime_root / ".locks" / f"{tenant_id}.lock"


def _lock_error_is_contention(error: OSError) -> bool:
    return error.errno in {errno.EACCES, errno.EAGAIN}


@contextmanager
def tenant_lock(runtime_root: Path, tenant_id: str) -> Iterator[Path]:
    tenant_id = validate_tenant_id(tenant_id)
    locks_dir = runtime_root / ".locks"
    if locks_dir.is_symlink():
        raise ValueError("symlink is not allowed for runtime locks directory")
    if locks_dir.exists() and not locks_dir.is_dir():
        raise ValueError(f"runtime locks path is not a directory: {locks_dir}")
    locks_dir.mkdir(parents=True, exist_ok=True)

    lock_path = lock_path_for_tenant(runtime_root, tenant_id)
    assert_within_directory(lock_path, locks_dir)
    lock_file = lock_path.open("a+", encoding="utf-8")
    try:
        try:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if _lock_error_is_contention(exc):
                raise ValueError(f"tenant_locked: {lock_path}") from None
            raise
        try:
            yield lock_path
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    finally:
        lock_file.close()
