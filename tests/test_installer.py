import fcntl
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from hashlib import sha256
from pathlib import Path
from unittest import mock

from tests.test_validation import VALID_BUSINESS, VALID_PLAYBOOK


REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"


def cli_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(SRC_ROOT)
    return env


def write_inputs(base: Path) -> tuple[Path, Path]:
    business_path = base / "business.json"
    playbook_path = base / "playbook.json"
    business_path.write_text(json.dumps(VALID_BUSINESS), encoding="utf-8")
    playbook_path.write_text(json.dumps(VALID_PLAYBOOK), encoding="utf-8")
    return business_path, playbook_path


def ensure_git_root(base: Path) -> None:
    (base / ".git").mkdir(exist_ok=True)


def run_cli(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "hermesops.cli", *args],
        check=False,
        capture_output=True,
        text=True,
        cwd=cwd,
        env=cli_env(),
    )


def command_with_output(
    package_path: Path | str = "tenant-package",
    runtime_root: Path | str = "runtime-root",
    output_path: Path | str = "install-plans/demo-service",
) -> list[str]:
    return [
        "install-plan",
        "--package",
        str(package_path),
        "--runtime-root",
        str(runtime_root),
        "--output",
        str(output_path),
    ]


def install_apply_command(
    plan_dir: Path | str = "install-plans/demo-service",
) -> list[str]:
    return [
        "install-apply",
        "--plan-dir",
        str(plan_dir),
    ]


def rollback_apply_command(
    plan_dir: Path | str = "install-plans/demo-service",
) -> list[str]:
    return [
        "rollback-apply",
        "--plan-dir",
        str(plan_dir),
    ]


def provision_package(base: Path, package_path: Path | str = "tenant-package") -> None:
    ensure_git_root(base)
    business_path, playbook_path = write_inputs(base)
    provision_result = run_cli(
        [
            "provision",
            "--business",
            str(business_path),
            "--playbook",
            str(playbook_path),
            "--output",
            str(package_path),
        ],
        base,
    )
    if provision_result.returncode != 0:
        raise AssertionError(provision_result.stderr)


def plan_hashes(output_dir: Path) -> tuple[str, str]:
    install_plan = output_dir / "INSTALL_PLAN.json"
    rollback_plan = output_dir / "ROLLBACK_PLAN.json"
    return (
        sha256(install_plan.read_bytes()).hexdigest(),
        sha256(rollback_plan.read_bytes()).hexdigest(),
    )


EXPECTED_PACKAGE_FILES = {
    "AGENTS.md",
    "BUSINESS_PROFILE.json",
    "INSTALL_MANIFEST.json",
    "PLAYBOOK.json",
    "SOUL.md",
}


def assert_staging_clean(test_case: unittest.TestCase, runtime_root: Path) -> None:
    staging_root = runtime_root / ".staging"
    if staging_root.exists():
        test_case.assertEqual([], list(staging_root.iterdir()))


def assert_quarantined_install_is_complete(
    test_case: unittest.TestCase,
    quarantine_path: Path,
) -> dict[str, object]:
    expected_names = sorted(EXPECTED_PACKAGE_FILES | {"INSTALL_RECEIPT.json"})
    test_case.assertTrue(quarantine_path.is_dir())
    test_case.assertEqual(
        expected_names,
        sorted(path.name for path in quarantine_path.iterdir()),
    )
    receipt = json.loads(
        (quarantine_path / "INSTALL_RECEIPT.json").read_text(encoding="utf-8")
    )
    test_case.assertEqual(sorted(EXPECTED_PACKAGE_FILES), receipt["copied_files"])
    test_case.assertEqual(sorted(EXPECTED_PACKAGE_FILES), sorted(receipt["fingerprint"]))
    for name, digest in receipt["fingerprint"].items():
        test_case.assertEqual(
            digest,
            sha256((quarantine_path / name).read_bytes()).hexdigest(),
            name,
        )
    return receipt


class InstallerPlanTests(unittest.TestCase):
    def test_task_md_documents_task_003_sandbox_installer_contract(self):
        task = (REPO_ROOT / "docs" / "tasks" / "TASK-003.md").read_text(
            encoding="utf-8"
        )

        self.assertIn("# TASK-003", task)
        self.assertIn("Sandbox tenant installer and verified rollback", task)
        self.assertIn("install-apply --plan-dir", task)
        self.assertIn("rollback-apply --plan-dir", task)
        self.assertIn("fcntl locking", task)
        self.assertIn("staging", task)
        self.assertIn("atomic install", task)
        self.assertIn("deterministic receipt", task)
        self.assertIn("rollback preflight", task)
        self.assertIn("quarantine recovery", task)
        self.assertIn("Third Remediation Stage", task)
        self.assertIn("after_install_replace", task)
        self.assertIn("install_recovery_required", task)
        self.assertIn("quarantine_exists", task)
        self.assertIn("runtime-root/.quarantine/", task)
        self.assertIn("## Actual Result", task)
        self.assertIn("status: completed", task)
        self.assertIn("tests: 77 passed", task)
        self.assertNotIn("# TASK-002", task)

    def test_verify_script_requires_tracked_sources_not_ignored_runtime_install_plans(self):
        verify = (REPO_ROOT / "scripts" / "verify.sh").read_text(encoding="utf-8")

        self.assertIn("src/hermesops/installer.py", verify)
        self.assertIn("src/hermesops/locking.py", verify)
        self.assertIn("tests/test_installer.py", verify)
        self.assertIn("tests/test_locking.py", verify)
        self.assertIn("src/hermesops/telegram_adapter.py", verify)
        self.assertIn("tests/test_telegram_adapter.py", verify)
        self.assertNotIn("runtime/install-plans/demo-service/INSTALL_PLAN.json", verify)
        self.assertNotIn("runtime/install-plans/demo-service/ROLLBACK_PLAN.json", verify)

    def test_cli_install_plan_accepts_exact_output_command(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("runtime/tenants/demo-service")
            runtime_root = Path("runtime/sandbox-root")
            output_path = Path("runtime/install-plans/demo-service")
            provision_package(base, package_path)

            result = run_cli(
                command_with_output(package_path, runtime_root, output_path),
                base,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("install plan ok", result.stdout.lower())
            self.assertTrue((base / output_path / "INSTALL_PLAN.json").is_file())
            self.assertTrue((base / output_path / "ROLLBACK_PLAN.json").is_file())

    def test_cli_install_plan_creates_plan_files_in_output_without_runtime_root(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            provision_package(base, package_path)

            result = run_cli(
                command_with_output(package_path, runtime_root, output_path),
                base,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("install plan ok", result.stdout.lower())
            self.assertFalse((base / runtime_root).exists())
            self.assertFalse((base / runtime_root / "tenants" / "demo-service").exists())
            self.assertFalse((base / package_path / "INSTALL_PLAN.json").exists())
            self.assertFalse((base / package_path / "ROLLBACK_PLAN.json").exists())
            self.assertTrue((base / output_path / "INSTALL_PLAN.json").is_file())
            self.assertTrue((base / output_path / "ROLLBACK_PLAN.json").is_file())
            install_plan = json.loads(
                (base / output_path / "INSTALL_PLAN.json").read_text(encoding="utf-8")
            )
            rollback_plan = json.loads(
                (base / output_path / "ROLLBACK_PLAN.json").read_text(encoding="utf-8")
            )
            self.assertEqual(install_plan["tenant_id"], "demo-service")
            self.assertEqual(install_plan["runtime_root"], str(base / runtime_root))
            self.assertEqual(install_plan["package_path"], str(base / package_path))
            self.assertEqual(
                install_plan["target_path"],
                str(base / runtime_root / "tenants" / "demo-service"),
            )
            self.assertEqual(install_plan["mode"], "dry-run")
            self.assertIn("operations", install_plan)
            self.assertEqual(
                [operation["action"] for operation in install_plan["operations"]],
                [
                    "create_directory",
                    "copy_file",
                    "copy_file",
                    "copy_file",
                    "copy_file",
                    "copy_file",
                ],
            )
            self.assertEqual(rollback_plan["tenant_id"], "demo-service")
            self.assertIn("operations", rollback_plan)
            self.assertEqual(
                [operation["action"] for operation in rollback_plan["operations"]],
                [
                    "remove_file",
                    "remove_file",
                    "remove_file",
                    "remove_file",
                    "remove_file",
                    "remove_directory",
                ],
            )

    def test_cli_install_plan_is_deterministic_on_repeated_runs(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            provision_package(base, package_path)

            first = run_cli(
                command_with_output(package_path, runtime_root, output_path),
                base,
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            first_hashes = plan_hashes(base / output_path)

            second = run_cli(
                command_with_output(package_path, runtime_root, output_path),
                base,
            )
            self.assertEqual(second.returncode, 0, second.stderr)

            self.assertEqual(first_hashes, plan_hashes(base / output_path))
            self.assertFalse((base / runtime_root).exists())

    def test_cli_install_plan_help_includes_output(self):
        result = run_cli(["install-plan", "--help"], REPO_ROOT)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--output", result.stdout)

    def test_cli_install_plan_requires_output_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            provision_package(base)

            result = run_cli(
                [
                    "install-plan",
                    "--package",
                    "tenant-package",
                    "--runtime-root",
                    "runtime-root",
                ],
                base,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("--output", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_cli_install_plan_rejects_absolute_output_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            provision_package(base)

            result = run_cli(
                command_with_output(
                    "tenant-package", "runtime-root", base / "install-plan"
                ),
                base,
            )

            self.assertEqual(result.returncode, 1)
            self.assertIn("absolute output paths", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse((base / "runtime-root").exists())

    def test_cli_install_plan_rejects_output_traversal_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            provision_package(base)

            result = run_cli(
                command_with_output("tenant-package", "runtime-root", "../escape"),
                base,
            )

            self.assertEqual(result.returncode, 1)
            self.assertIn("path traversal", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse((base.parent / "escape").exists())
            self.assertFalse((base / "runtime-root").exists())

    def test_cli_install_plan_rejects_symlink_escape_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            outside = base / "outside"
            outside.mkdir()
            (base / "link").symlink_to(outside, target_is_directory=True)
            provision_package(base)

            result = run_cli(
                command_with_output("tenant-package", "runtime-root", "link/plans"),
                base,
            )

            self.assertEqual(result.returncode, 1)
            self.assertIn("symlink escape", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse((outside / "plans").exists())
            self.assertFalse((base / "runtime-root").exists())

    def test_create_install_plan_second_atomic_write_error_leaves_no_partial_output(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            provision_package(base, package_path)

            with mock.patch("hermesops.installer.os.replace") as replace:
                replace.side_effect = [None, OSError("forced rollback write failure")]
                from hermesops.installer import create_install_plan

                current = Path.cwd()
                try:
                    os.chdir(base)
                    with self.assertRaises(OSError):
                        create_install_plan(package_path, runtime_root, output_path)
                finally:
                    os.chdir(current)

            self.assertFalse((base / output_path).exists())
            self.assertFalse((base / runtime_root).exists())

    def test_cli_install_plan_rejects_invalid_manifest_tenant_id(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            provision_package(base, package_path)

            manifest_path = base / package_path / "INSTALL_MANIFEST.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["tenant_id"] = "../demo-service"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

            result = run_cli(
                command_with_output(package_path, "runtime-root"),
                base,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("tenant_id", result.stderr)
            self.assertFalse((base / "install-plans").exists())
            self.assertFalse((base / "runtime-root").exists())

    def test_cli_install_plan_rejects_missing_expected_package_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            provision_package(base, package_path)
            (base / package_path / "SOUL.md").unlink()

            result = run_cli(
                command_with_output(package_path, "runtime-root"),
                base,
            )

            self.assertEqual(result.returncode, 1)
            self.assertIn("package files", result.stderr)
            self.assertFalse((base / "install-plans").exists())
            self.assertFalse((base / "runtime-root").exists())

    def test_cli_install_plan_rejects_extra_package_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            provision_package(base, package_path)
            (base / package_path / "extra.txt").write_text("extra\n", encoding="utf-8")

            result = run_cli(
                command_with_output(package_path, "runtime-root"),
                base,
            )

            self.assertEqual(result.returncode, 1)
            self.assertIn("package files", result.stderr)
            self.assertFalse((base / "install-plans").exists())
            self.assertFalse((base / "runtime-root").exists())

    def test_cli_install_plan_rejects_hidden_package_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            provision_package(base, package_path)
            (base / package_path / ".hidden").write_text("hidden\n", encoding="utf-8")

            result = run_cli(
                command_with_output(package_path, "runtime-root"),
                base,
            )

            self.assertEqual(result.returncode, 1)
            self.assertIn("package files", result.stderr)
            self.assertFalse((base / "install-plans").exists())
            self.assertFalse((base / "runtime-root").exists())

    def test_cli_install_plan_rejects_package_directory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            provision_package(base, package_path)
            (base / package_path / "nested").mkdir()

            result = run_cli(
                command_with_output(package_path, "runtime-root"),
                base,
            )

            self.assertEqual(result.returncode, 1)
            self.assertIn("package files", result.stderr)
            self.assertFalse((base / "install-plans").exists())
            self.assertFalse((base / "runtime-root").exists())

    def test_cli_install_plan_rejects_package_file_symlink(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            provision_package(base, package_path)
            (base / package_path / "SOUL.md").unlink()
            (base / package_path / "SOUL.md").symlink_to(base / "outside.md")

            result = run_cli(
                command_with_output(package_path, "runtime-root"),
                base,
            )

            self.assertEqual(result.returncode, 1)
            self.assertIn("symlink", result.stderr)
            self.assertFalse((base / "install-plans").exists())
            self.assertFalse((base / "runtime-root").exists())

    def test_cli_install_plan_rejects_package_path_symlink(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            provision_package(base, package_path)
            (base / "package-link").symlink_to(base / package_path, target_is_directory=True)

            result = run_cli(
                command_with_output("package-link", "runtime-root"),
                base,
            )

            self.assertEqual(result.returncode, 1)
            self.assertIn("symlink", result.stderr)
            self.assertFalse((base / "install-plans").exists())
            self.assertFalse((base / "runtime-root").exists())

    def test_cli_install_plan_reports_existing_tenant_destination(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            provision_package(base, package_path)
            (base / runtime_root / "tenants" / "demo-service").mkdir(parents=True)

            result = run_cli(
                command_with_output(package_path, runtime_root),
                base,
            )

            self.assertEqual(result.returncode, 1)
            self.assertIn("destination_exists", result.stderr)
            self.assertFalse((base / "install-plans").exists())

    def test_cli_install_plan_rejects_runtime_tenants_symlink(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            outside = base / "outside-runtime"
            provision_package(base, package_path)
            outside.mkdir()
            (base / runtime_root).mkdir()
            (base / runtime_root / "tenants").symlink_to(
                outside, target_is_directory=True
            )

            result = run_cli(
                command_with_output(package_path, runtime_root),
                base,
            )

            self.assertEqual(result.returncode, 1)
            self.assertIn("symlink", result.stderr)
            self.assertFalse((base / "install-plans").exists())
            self.assertFalse((outside / "demo-service").exists())

    def test_cli_install_plan_rejects_existing_output_plan_symlink(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            output_path = Path("install-plans/demo-service")
            outside = base / "outside-plan.json"
            provision_package(base, package_path)
            outside.write_text("outside\n", encoding="utf-8")
            (base / output_path).mkdir(parents=True)
            (base / output_path / "INSTALL_PLAN.json").symlink_to(outside)
            (base / output_path / "ROLLBACK_PLAN.json").write_text(
                "{}\n", encoding="utf-8"
            )

            result = run_cli(
                command_with_output(package_path, "runtime-root", output_path),
                base,
            )

            self.assertEqual(result.returncode, 1)
            self.assertIn("symlink", result.stderr)
            self.assertEqual("outside\n", outside.read_text(encoding="utf-8"))
            self.assertFalse((base / "runtime-root").exists())

    def test_create_install_plan_existing_output_second_replace_failure_preserves_pair(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            provision_package(base, package_path)
            first = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(first.returncode, 0, first.stderr)
            original_hashes = plan_hashes(base / output_path)

            manifest_path = base / package_path / "INSTALL_MANIFEST.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["tenant_id"] = "demo-service-v2"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

            with mock.patch("hermesops.installer.os.replace") as replace:
                replace.side_effect = [
                    None,
                    None,
                    None,
                    OSError("forced rollback replace failure"),
                ]
                from hermesops.installer import create_install_plan

                current = Path.cwd()
                try:
                    os.chdir(base)
                    with self.assertRaises(OSError):
                        create_install_plan(package_path, runtime_root, output_path)
                finally:
                    os.chdir(current)

            self.assertEqual(original_hashes, plan_hashes(base / output_path))
            install_plan = json.loads(
                (base / output_path / "INSTALL_PLAN.json").read_text(encoding="utf-8")
            )
            rollback_plan = json.loads(
                (base / output_path / "ROLLBACK_PLAN.json").read_text(encoding="utf-8")
            )
            self.assertEqual(install_plan["tenant_id"], "demo-service")
            self.assertEqual(rollback_plan["tenant_id"], "demo-service")

    def test_cli_install_plan_os_error_returns_controlled_error_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            ensure_git_root(base)
            package_path = Path("tenant-package")
            (base / package_path).mkdir()

            result = run_cli(
                command_with_output(package_path, "runtime-root"),
                base,
            )

            self.assertEqual(result.returncode, 1)
            self.assertIn("error:", result.stderr.lower())
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse((base / "runtime-root").exists())

    def test_cli_install_plan_binds_paths_to_git_root_not_cwd(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            provision_package(base, package_path)
            subdir = base / "subdir"
            subdir.mkdir()

            result = run_cli(
                command_with_output(package_path, runtime_root, output_path),
                subdir,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((base / output_path / "INSTALL_PLAN.json").is_file())
            self.assertFalse((subdir / output_path).exists())
            self.assertFalse((base / runtime_root).exists())

    def test_cli_install_plan_rejects_unsafe_manifest_generated_file_paths(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            provision_package(base, package_path)

            manifest_path = base / package_path / "INSTALL_MANIFEST.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["generated_files"]["../escape.txt"] = "0" * 64
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

            result = run_cli(
                command_with_output(package_path, "runtime-root"),
                base,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("generated file path", result.stderr)
            self.assertFalse((base / "install-plans").exists())
            self.assertFalse((base / "runtime-root").exists())

    def test_cli_install_plan_rejects_tampered_generated_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            provision_package(base, package_path)

            (base / package_path / "SOUL.md").write_text("tampered\n", encoding="utf-8")

            result = run_cli(
                command_with_output(package_path, "runtime-root"),
                base,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("hash mismatch", result.stderr)
            self.assertFalse((base / "install-plans").exists())
            self.assertFalse((base / "runtime-root").exists())

    def test_cli_install_apply_writes_receipt_and_rollback_preserves_runtime_locks(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            tenant_path = base / runtime_root / "tenants" / "demo-service"
            receipt_path = tenant_path / "INSTALL_RECEIPT.json"
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)

            install = run_cli(install_apply_command(output_path), base)

            self.assertEqual(install.returncode, 0, install.stderr)
            self.assertIn("install apply ok", install.stdout.lower())
            for name in sorted(EXPECTED_PACKAGE_FILES - {"INSTALL_MANIFEST.json"}):
                self.assertTrue((tenant_path / name).is_file(), name)
                self.assertEqual(
                    (base / package_path / name).read_bytes(),
                    (tenant_path / name).read_bytes(),
                )
            self.assertTrue(receipt_path.is_file())
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            self.assertEqual(receipt["tenant_id"], "demo-service")
            self.assertEqual(receipt["runtime_root"], str(base / runtime_root))
            self.assertEqual(receipt["target_path"], str(tenant_path))
            self.assertEqual(receipt["install_plan_path"], str(base / output_path / "INSTALL_PLAN.json"))
            self.assertEqual(receipt["copied_files"], sorted(EXPECTED_PACKAGE_FILES))
            self.assertEqual(sorted(receipt["fingerprint"]), sorted(EXPECTED_PACKAGE_FILES))
            for name, digest in receipt["fingerprint"].items():
                self.assertEqual(
                    digest,
                    sha256((tenant_path / name).read_bytes()).hexdigest(),
                    name,
                )
            self.assertTrue((base / runtime_root / ".locks").is_dir())

            rollback = run_cli(rollback_apply_command(output_path), base)

            self.assertEqual(rollback.returncode, 0, rollback.stderr)
            self.assertIn("rollback apply ok", rollback.stdout.lower())
            self.assertFalse(tenant_path.exists())
            quarantine_root = base / runtime_root / "quarantine"
            quarantined = list(quarantine_root.iterdir())
            self.assertEqual(1, len(quarantined))
            self.assertEqual(
                sorted(EXPECTED_PACKAGE_FILES | {"INSTALL_RECEIPT.json"}),
                sorted(path.name for path in quarantined[0].iterdir()),
            )
            self.assertTrue((base / runtime_root).is_dir())
            self.assertTrue((base / runtime_root / ".locks").is_dir())

    def test_install_apply_copies_files_to_staging_before_destination_exists(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            tenant_path = base / runtime_root / "tenants" / "demo-service"
            staging_root = base / runtime_root / ".staging"
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)

            from hermesops.installer import apply_install_plan

            copy_destinations: list[Path] = []
            def copy_and_assert_staging(source: Path | str, destination: Path | str) -> str:
                destination_path = Path(destination)
                self.assertFalse(tenant_path.exists())
                self.assertTrue(
                    destination_path.parent.is_relative_to(staging_root),
                    destination_path,
                )
                self.assertNotEqual(tenant_path, destination_path.parent)
                copy_destinations.append(destination_path)
                destination_path.write_bytes(Path(source).read_bytes())
                return sha256(destination_path.read_bytes()).hexdigest()

            current = Path.cwd()
            try:
                os.chdir(base)
                with mock.patch(
                    "hermesops.installer._copy_file_synced",
                    side_effect=copy_and_assert_staging,
                    create=True,
                ):
                    receipt = apply_install_plan(output_path)
            finally:
                os.chdir(current)

            self.assertEqual(sorted(EXPECTED_PACKAGE_FILES), sorted(receipt["copied_files"]))
            self.assertEqual(len(EXPECTED_PACKAGE_FILES), len(copy_destinations))
            self.assertTrue(tenant_path.is_dir())
            assert_staging_clean(self, base / runtime_root)

    def test_install_apply_os_replace_moves_staging_tenant_to_destination(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            tenant_path = base / runtime_root / "tenants" / "demo-service"
            staging_root = base / runtime_root / ".staging"
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)

            from hermesops.installer import apply_install_plan

            replace_calls: list[tuple[Path, Path]] = []
            real_replace = os.replace

            def record_replace(source: Path | str, destination: Path | str) -> None:
                source_path = Path(source)
                destination_path = Path(destination)
                if destination_path == tenant_path:
                    replace_calls.append((source_path, destination_path))
                    self.assertTrue(source_path.parent.is_relative_to(staging_root))
                    self.assertFalse(tenant_path.exists())
                real_replace(source, destination)

            current = Path.cwd()
            try:
                os.chdir(base)
                with mock.patch("hermesops.installer.os.replace", side_effect=record_replace):
                    apply_install_plan(output_path)
            finally:
                os.chdir(current)

            self.assertEqual(1, len(replace_calls))
            self.assertTrue(tenant_path.is_dir())
            assert_staging_clean(self, base / runtime_root)

    def test_install_apply_copy_failure_leaves_no_destination_and_cleans_staging(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            tenant_path = base / runtime_root / "tenants" / "demo-service"
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)

            from hermesops.installer import apply_install_plan

            copied = 0

            def copy_once_then_fail(source: Path | str, destination: Path | str) -> str:
                nonlocal copied
                copied += 1
                if copied == 1:
                    Path(destination).write_bytes(Path(source).read_bytes())
                    return sha256(Path(destination).read_bytes()).hexdigest()
                raise OSError("forced copy failure")

            current = Path.cwd()
            try:
                os.chdir(base)
                with mock.patch(
                    "hermesops.installer._copy_file_synced",
                    side_effect=copy_once_then_fail,
                    create=True,
                ):
                    with self.assertRaises(OSError):
                        apply_install_plan(output_path)
            finally:
                os.chdir(current)

            self.assertFalse(tenant_path.exists())
            assert_staging_clean(self, base / runtime_root)

    def test_install_apply_receipt_failure_leaves_no_destination_and_cleans_staging(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            tenant_path = base / runtime_root / "tenants" / "demo-service"
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)

            from hermesops.installer import apply_install_plan

            current = Path.cwd()
            try:
                os.chdir(base)
                with mock.patch(
                    "hermesops.installer._write_install_receipt",
                    side_effect=OSError("forced receipt failure"),
                    create=True,
                ):
                    with self.assertRaises(OSError):
                        apply_install_plan(output_path)
            finally:
                os.chdir(current)

            self.assertFalse(tenant_path.exists())
            assert_staging_clean(self, base / runtime_root)

    def test_install_apply_replace_failure_leaves_no_destination_and_cleans_staging(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            tenant_path = base / runtime_root / "tenants" / "demo-service"
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)

            from hermesops.installer import apply_install_plan

            real_replace = os.replace
            attempted_final_replace = False

            def fail_final_replace(source: Path | str, destination: Path | str) -> None:
                nonlocal attempted_final_replace
                if Path(destination) == tenant_path:
                    attempted_final_replace = True
                    raise OSError("forced final replace failure")
                real_replace(source, destination)

            current = Path.cwd()
            try:
                os.chdir(base)
                with mock.patch("hermesops.installer.os.replace", side_effect=fail_final_replace):
                    with self.assertRaises(OSError):
                        apply_install_plan(output_path)
            finally:
                os.chdir(current)

            self.assertTrue(attempted_final_replace)
            self.assertFalse(tenant_path.exists())
            assert_staging_clean(self, base / runtime_root)

    def test_install_post_replace_failure_quarantines_full_tenant_and_releases_lock(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            tenant_path = base / runtime_root / "tenants" / "demo-service"
            lock_path = base / runtime_root / ".locks" / "demo-service.lock"
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)

            from hermesops.installer import apply_install_plan
            from hermesops.locking import tenant_lock

            current = Path.cwd()
            try:
                os.chdir(base)
                with mock.patch(
                    "hermesops.installer._test_failure_point",
                    return_value="after_install_replace",
                    create=True,
                ):
                    with self.assertRaises(ValueError) as raised:
                        apply_install_plan(output_path)
            finally:
                os.chdir(current)

            message = str(raised.exception)
            self.assertIn("install_recovery_required", message)
            relative_quarantine = message.split(":", 1)[1].strip()
            self.assertTrue(relative_quarantine.startswith(".quarantine/install-demo-service-"))
            quarantine_path = base / runtime_root / relative_quarantine
            self.assertFalse(tenant_path.exists())
            self.assertTrue(lock_path.is_file())
            with tenant_lock(base / runtime_root, "demo-service"):
                pass
            receipt = assert_quarantined_install_is_complete(self, quarantine_path)
            self.assertEqual(str(tenant_path), receipt["target_path"])
            assert_staging_clean(self, base / runtime_root)
            self.assertFalse(any((base / runtime_root / "tenants").glob("**/*")))

    def test_install_apply_rejects_existing_quarantine_without_overwrite_or_traceback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            tenant_path = base / runtime_root / "tenants" / "demo-service"
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)

            from hermesops.installer import apply_install_plan

            current = Path.cwd()
            try:
                os.chdir(base)
                with mock.patch(
                    "hermesops.installer._test_failure_point",
                    return_value="after_install_replace",
                    create=True,
                ):
                    with self.assertRaises(ValueError) as raised:
                        apply_install_plan(output_path)
            finally:
                os.chdir(current)

            relative_quarantine = str(raised.exception).split(":", 1)[1].strip()
            quarantine_path = base / runtime_root / relative_quarantine
            before = {
                path.name: sha256(path.read_bytes()).hexdigest()
                for path in quarantine_path.iterdir()
                if path.is_file()
            }

            result = run_cli(install_apply_command(output_path), base)

            self.assertEqual(result.returncode, 1)
            self.assertIn("quarantine_exists", result.stderr)
            self.assertIn(relative_quarantine, result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse(tenant_path.exists())
            self.assertEqual(
                before,
                {
                    path.name: sha256(path.read_bytes()).hexdigest()
                    for path in quarantine_path.iterdir()
                    if path.is_file()
                },
            )
            assert_quarantined_install_is_complete(self, quarantine_path)
            assert_staging_clean(self, base / runtime_root)

    def test_rollback_apply_rejects_modified_file_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            tenant_path = base / runtime_root / "tenants" / "demo-service"
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)
            install = run_cli(install_apply_command(output_path), base)
            self.assertEqual(install.returncode, 0, install.stderr)
            (tenant_path / "SOUL.md").write_text("local edit\n", encoding="utf-8")

            rollback = run_cli(rollback_apply_command(output_path), base)

            self.assertEqual(rollback.returncode, 1)
            self.assertIn("rollback_conflict", rollback.stderr)
            self.assertIn("SOUL.md", rollback.stderr)
            self.assertNotIn("Traceback", rollback.stderr)
            self.assertTrue((tenant_path / "INSTALL_RECEIPT.json").is_file())
            self.assertFalse((base / runtime_root / "quarantine").exists())

    def test_rollback_apply_rejects_unknown_file_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            tenant_path = base / runtime_root / "tenants" / "demo-service"
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)
            install = run_cli(install_apply_command(output_path), base)
            self.assertEqual(install.returncode, 0, install.stderr)
            (tenant_path / "local.txt").write_text("local file\n", encoding="utf-8")

            rollback = run_cli(rollback_apply_command(output_path), base)

            self.assertEqual(rollback.returncode, 1)
            self.assertIn("rollback_unknown_file", rollback.stderr)
            self.assertIn("local.txt", rollback.stderr)
            self.assertNotIn("Traceback", rollback.stderr)
            self.assertTrue((tenant_path / "INSTALL_RECEIPT.json").is_file())
            self.assertFalse((base / runtime_root / "quarantine").exists())

    def test_cli_install_apply_rejects_second_install_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)
            first = run_cli(install_apply_command(output_path), base)
            self.assertEqual(first.returncode, 0, first.stderr)

            second = run_cli(install_apply_command(output_path), base)

            self.assertEqual(second.returncode, 1)
            self.assertIn("destination_exists", second.stderr)
            self.assertNotIn("Traceback", second.stderr)

    def test_conflict_install_apply_rejects_mismatched_rollback_plan_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)
            rollback_path = base / output_path / "ROLLBACK_PLAN.json"
            rollback = json.loads(rollback_path.read_text(encoding="utf-8"))
            rollback["target_path"] = str(base / runtime_root / "tenants" / "other")
            rollback_path.write_text(json.dumps(rollback), encoding="utf-8")

            result = run_cli(install_apply_command(output_path), base)

            self.assertEqual(result.returncode, 1)
            self.assertIn("rollback plan target_path", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse((base / runtime_root / "tenants" / "demo-service").exists())

    def test_concurrency_install_apply_ignores_stale_lock_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            lock_path = base / runtime_root / ".locks" / "demo-service.lock"
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)
            lock_path.parent.mkdir(parents=True)
            lock_path.write_text("busy\n", encoding="utf-8")

            result = run_cli(install_apply_command(output_path), base)

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("install apply ok", result.stdout.lower())
            self.assertEqual("busy\n", lock_path.read_text(encoding="utf-8"))
            self.assertTrue((base / runtime_root / "tenants" / "demo-service").is_dir())

    def test_interprocess_install_apply_reports_tenant_locked_while_lock_is_held(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            lock_path = base / runtime_root / ".locks" / "demo-service.lock"
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)
            env = cli_env()
            env["HERMESOPS_TEST_HOLD_LOCK_SECONDS"] = "2"
            first = subprocess.Popen(
                [sys.executable, "-m", "hermesops.cli", *install_apply_command(output_path)],
                cwd=base,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline and not lock_path.exists():
                    if first.poll() is not None:
                        break
                    time.sleep(0.05)

                second = run_cli(install_apply_command(output_path), base)

                self.assertEqual(second.returncode, 1)
                self.assertIn("tenant_locked", second.stderr)
                self.assertNotIn("Traceback", second.stderr)
            finally:
                stdout, stderr = first.communicate(timeout=10)
            self.assertEqual(first.returncode, 0, stderr)
            self.assertIn("install apply ok", stdout.lower())
            self.assertTrue(lock_path.is_file())

    def test_rollback_apply_uses_same_lock_path_as_install_apply(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            tenant_path = base / runtime_root / "tenants" / "demo-service"
            lock_path = base / runtime_root / ".locks" / "demo-service.lock"
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)
            install = run_cli(install_apply_command(output_path), base)
            self.assertEqual(install.returncode, 0, install.stderr)

            with lock_path.open("a+", encoding="utf-8") as lock_file:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                try:
                    rollback = run_cli(rollback_apply_command(output_path), base)
                finally:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

            self.assertEqual(rollback.returncode, 1)
            self.assertIn("tenant_locked", rollback.stderr)
            self.assertNotIn("Traceback", rollback.stderr)
            self.assertTrue(tenant_path.is_dir())

    def test_conflict_install_apply_rejects_runtime_locks_symlink_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            outside = base / "outside-locks"
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)
            outside.mkdir()
            (base / runtime_root).mkdir()
            (base / runtime_root / ".locks").symlink_to(outside, target_is_directory=True)

            result = run_cli(install_apply_command(output_path), base)

            self.assertEqual(result.returncode, 1)
            self.assertIn("symlink", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse((outside / "demo-service.lock").exists())
            self.assertFalse((base / runtime_root / "tenants" / "demo-service").exists())

    def test_apply_install_plan_copy_failure_removes_partial_tenant_and_preserves_locks(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)

            from hermesops.installer import apply_install_plan

            current = Path.cwd()
            try:
                os.chdir(base)
                with mock.patch("hermesops.installer._copy_file_synced") as copy_file:
                    copy_file.side_effect = ["abc", OSError("forced copy failure")]
                    with self.assertRaises(OSError):
                        apply_install_plan(output_path)
            finally:
                os.chdir(current)

            self.assertFalse((base / runtime_root / "tenants" / "demo-service").exists())
            self.assertTrue((base / runtime_root).is_dir())
            self.assertTrue((base / runtime_root / ".locks").is_dir())
            self.assertTrue((base / runtime_root / ".locks" / "demo-service.lock").is_file())

    def test_failure_injection_install_apply_receipt_write_failure_removes_partial_tenant_and_preserves_locks(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)

            from hermesops.installer import apply_install_plan

            current = Path.cwd()
            try:
                os.chdir(base)
                with mock.patch("hermesops.installer._write_install_receipt") as write_receipt:
                    write_receipt.side_effect = OSError("forced receipt write failure")
                    with self.assertRaises(OSError):
                        apply_install_plan(output_path)
            finally:
                os.chdir(current)

            self.assertFalse((base / runtime_root / "tenants" / "demo-service").exists())
            self.assertTrue((base / runtime_root).is_dir())
            self.assertTrue((base / runtime_root / ".locks").is_dir())
            self.assertTrue((base / runtime_root / ".locks" / "demo-service.lock").is_file())

    def test_receipt_rollback_rejects_tampered_install_plan_hash_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)
            install = run_cli(install_apply_command(output_path), base)
            self.assertEqual(install.returncode, 0, install.stderr)
            install_plan_path = base / output_path / "INSTALL_PLAN.json"
            install_plan = json.loads(install_plan_path.read_text(encoding="utf-8"))
            install_plan["mode"] = "tampered"
            install_plan_path.write_text(json.dumps(install_plan), encoding="utf-8")

            rollback = run_cli(rollback_apply_command(output_path), base)

            self.assertEqual(rollback.returncode, 1)
            self.assertIn("install_plan_hash", rollback.stderr)
            self.assertNotIn("Traceback", rollback.stderr)
            self.assertTrue((base / runtime_root / "tenants" / "demo-service").is_dir())
            self.assertTrue(
                (base / runtime_root / "tenants" / "demo-service" / "INSTALL_RECEIPT.json").is_file()
            )

    def test_rollback_apply_failure_keeps_receipt_and_preserves_runtime_locks(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            tenant_path = base / runtime_root / "tenants" / "demo-service"
            receipt_path = tenant_path / "INSTALL_RECEIPT.json"
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)
            install = run_cli(install_apply_command(output_path), base)
            self.assertEqual(install.returncode, 0, install.stderr)

            from hermesops.installer import rollback_install

            current = Path.cwd()
            try:
                os.chdir(base)
                with mock.patch("hermesops.installer.os.replace") as replace:
                    replace.side_effect = OSError("forced quarantine failure")
                    with self.assertRaises(OSError):
                        rollback_install(output_path)
            finally:
                os.chdir(current)

            self.assertTrue(receipt_path.is_file())
            self.assertTrue(tenant_path.is_dir())
            self.assertFalse((base / runtime_root / "quarantine" / "demo-service").exists())
            self.assertTrue((base / runtime_root).is_dir())
            self.assertTrue((base / runtime_root / ".locks").is_dir())
            self.assertTrue((base / runtime_root / ".locks" / "demo-service.lock").is_file())

    def test_rollback_post_replace_failure_keeps_full_tenant_in_quarantine_and_releases_lock(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            package_path = Path("tenant-package")
            runtime_root = Path("runtime-root")
            output_path = Path("install-plans/demo-service")
            tenant_path = base / runtime_root / "tenants" / "demo-service"
            quarantine_path = base / runtime_root / "quarantine" / "demo-service"
            lock_path = base / runtime_root / ".locks" / "demo-service.lock"
            provision_package(base, package_path)
            plan = run_cli(command_with_output(package_path, runtime_root, output_path), base)
            self.assertEqual(plan.returncode, 0, plan.stderr)
            install = run_cli(install_apply_command(output_path), base)
            self.assertEqual(install.returncode, 0, install.stderr)

            from hermesops.installer import rollback_install

            current = Path.cwd()
            try:
                os.chdir(base)
                real_replace = os.replace

                def replace_then_fail(source: Path | str, destination: Path | str) -> None:
                    real_replace(source, destination)
                    raise OSError("forced post-replace failure")

                with mock.patch("hermesops.installer.os.replace", side_effect=replace_then_fail):
                    with self.assertRaises(OSError):
                        rollback_install(output_path)
            finally:
                os.chdir(current)

            self.assertFalse(tenant_path.exists())
            self.assertTrue(quarantine_path.is_dir())
            self.assertEqual(
                sorted(EXPECTED_PACKAGE_FILES | {"INSTALL_RECEIPT.json"}),
                sorted(path.name for path in quarantine_path.iterdir()),
            )
            self.assertTrue(lock_path.is_file())


if __name__ == "__main__":
    unittest.main()
