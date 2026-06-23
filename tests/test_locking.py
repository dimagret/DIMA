import errno
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"


def cli_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(SRC_ROOT)
    return env


class TenantLockingTests(unittest.TestCase):
    def test_stale_lock_file_does_not_block_new_operation(self):
        from hermesops.locking import lock_path_for_tenant, tenant_lock

        with tempfile.TemporaryDirectory() as temp_dir:
            runtime_root = Path(temp_dir) / "runtime-root"
            lock_path = lock_path_for_tenant(runtime_root, "demo-service")
            lock_path.parent.mkdir(parents=True)
            lock_path.write_text("stale\n", encoding="utf-8")

            with tenant_lock(runtime_root, "demo-service") as acquired_path:
                self.assertEqual(lock_path, acquired_path)

            self.assertTrue(lock_path.is_file())

    def test_interprocess_flock_reports_tenant_locked_without_traceback(self):
        from hermesops.locking import tenant_lock

        with tempfile.TemporaryDirectory() as temp_dir:
            runtime_root = Path(temp_dir) / "runtime-root"
            with tenant_lock(runtime_root, "demo-service"):
                result = subprocess.run(
                    [
                        sys.executable,
                        "-c",
                        (
                            "from pathlib import Path\n"
                            "from hermesops.locking import tenant_lock\n"
                            f"runtime_root = Path({str(runtime_root)!r})\n"
                            "try:\n"
                            "    with tenant_lock(runtime_root, 'demo-service'):\n"
                            "        pass\n"
                            "except ValueError as exc:\n"
                            "    print(exc)\n"
                            "    raise SystemExit(1)\n"
                        ),
                    ],
                    check=False,
                    capture_output=True,
                    text=True,
                    env=cli_env(),
                )

            self.assertEqual(result.returncode, 1)
            self.assertIn("tenant_locked", result.stdout)
            self.assertNotIn("Traceback", result.stderr)

    def test_lock_released_after_successful_operation(self):
        from hermesops.locking import tenant_lock

        with tempfile.TemporaryDirectory() as temp_dir:
            runtime_root = Path(temp_dir) / "runtime-root"

            with tenant_lock(runtime_root, "demo-service"):
                pass
            with tenant_lock(runtime_root, "demo-service"):
                pass

    def test_lock_released_after_exception(self):
        from hermesops.locking import tenant_lock

        with tempfile.TemporaryDirectory() as temp_dir:
            runtime_root = Path(temp_dir) / "runtime-root"

            with self.assertRaises(RuntimeError):
                with tenant_lock(runtime_root, "demo-service"):
                    raise RuntimeError("forced failure")
            with tenant_lock(runtime_root, "demo-service"):
                pass

    def test_lock_contention_maps_eacces_and_eagain_to_tenant_locked(self):
        from hermesops.locking import _lock_error_is_contention

        self.assertTrue(_lock_error_is_contention(OSError(errno.EACCES, "denied")))
        self.assertTrue(_lock_error_is_contention(OSError(errno.EAGAIN, "again")))
        self.assertFalse(_lock_error_is_contention(OSError(errno.ENOENT, "missing")))

    def test_lock_path_contract(self):
        from hermesops.locking import lock_path_for_tenant

        self.assertEqual(
            Path("/tmp/runtime-root/.locks/demo-service.lock"),
            lock_path_for_tenant(Path("/tmp/runtime-root"), "demo-service"),
        )


if __name__ == "__main__":
    unittest.main()
