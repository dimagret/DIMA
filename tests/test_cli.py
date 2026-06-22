import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.test_validation import VALID_BUSINESS, VALID_PLAYBOOK


REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"


def cli_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(SRC_ROOT)
    return env


class CliTests(unittest.TestCase):
    def test_cli_validate_returns_zero_for_valid_inputs(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            business_path = base / "business.json"
            playbook_path = base / "playbook.json"
            business_path.write_text(json.dumps(VALID_BUSINESS), encoding="utf-8")
            playbook_path.write_text(json.dumps(VALID_PLAYBOOK), encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "hermesops.cli",
                    "validate",
                    "--business",
                    str(business_path),
                    "--playbook",
                    str(playbook_path),
                ],
                check=False,
                capture_output=True,
                text=True,
                cwd=base,
                env=cli_env(),
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("validation ok", result.stdout.lower())

    def test_cli_error_returns_nonzero_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            business = dict(VALID_BUSINESS)
            business["tenant_id"] = "Bad_Tenant"
            business_path = base / "business.json"
            playbook_path = base / "playbook.json"
            business_path.write_text(json.dumps(business), encoding="utf-8")
            playbook_path.write_text(json.dumps(VALID_PLAYBOOK), encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "hermesops.cli",
                    "validate",
                    "--business",
                    str(business_path),
                    "--playbook",
                    str(playbook_path),
                ],
                check=False,
                capture_output=True,
                text=True,
                cwd=base,
                env=cli_env(),
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("error:", result.stderr.lower())
            self.assertNotIn("traceback", result.stderr.lower())

    def test_cli_business_directory_returns_nonzero_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            business_path = base / "business"
            playbook_path = base / "playbook.json"
            business_path.mkdir()
            playbook_path.write_text(json.dumps(VALID_PLAYBOOK), encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "hermesops.cli",
                    "validate",
                    "--business",
                    str(business_path),
                    "--playbook",
                    str(playbook_path),
                ],
                check=False,
                capture_output=True,
                text=True,
                cwd=base,
                env=cli_env(),
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("error:", result.stderr.lower())
            self.assertNotIn("traceback", result.stderr.lower())

    def test_cli_output_existing_file_returns_nonzero_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            business_path = base / "business.json"
            playbook_path = base / "playbook.json"
            output_path = Path("tenant")
            business_path.write_text(json.dumps(VALID_BUSINESS), encoding="utf-8")
            playbook_path.write_text(json.dumps(VALID_PLAYBOOK), encoding="utf-8")
            (base / output_path).write_text("conflict", encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "hermesops.cli",
                    "provision",
                    "--business",
                    str(business_path),
                    "--playbook",
                    str(playbook_path),
                    "--output",
                    str(output_path),
                ],
                check=False,
                capture_output=True,
                text=True,
                cwd=base,
                env=cli_env(),
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("error:", result.stderr.lower())
            self.assertNotIn("traceback", result.stderr.lower())

    def test_cli_provision_creates_package(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            business_path = base / "business.json"
            playbook_path = base / "playbook.json"
            output_path = Path("tenant")
            business_path.write_text(json.dumps(VALID_BUSINESS), encoding="utf-8")
            playbook_path.write_text(json.dumps(VALID_PLAYBOOK), encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "hermesops.cli",
                    "provision",
                    "--business",
                    str(business_path),
                    "--playbook",
                    str(playbook_path),
                    "--output",
                    str(output_path),
                ],
                check=False,
                capture_output=True,
                text=True,
                cwd=base,
                env=cli_env(),
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((base / output_path / "INSTALL_MANIFEST.json").exists())
            self.assertIn("provision ok", result.stdout.lower())


if __name__ == "__main__":
    unittest.main()
