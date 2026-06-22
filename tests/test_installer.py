import json
import os
import subprocess
import sys
import tempfile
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


class InstallerPlanTests(unittest.TestCase):
    def test_task_md_documents_task_002_install_plan_contract(self):
        task = (REPO_ROOT / "TASK.md").read_text(encoding="utf-8")

        self.assertIn("# TASK-002", task)
        self.assertIn("install-plan", task)
        self.assertIn("INSTALL_PLAN.json", task)
        self.assertIn("ROLLBACK_PLAN.json", task)
        self.assertIn("operations", task)
        self.assertIn("destination_exists", task)
        self.assertIn("Package contains exactly five files", task)

    def test_verify_script_requires_task_002_files(self):
        verify = (REPO_ROOT / "scripts" / "verify.sh").read_text(encoding="utf-8")

        self.assertIn("src/hermesops/installer.py", verify)
        self.assertIn("tests/test_installer.py", verify)
        self.assertIn("runtime/install-plans/demo-service/INSTALL_PLAN.json", verify)
        self.assertIn("runtime/install-plans/demo-service/ROLLBACK_PLAN.json", verify)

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


if __name__ == "__main__":
    unittest.main()
