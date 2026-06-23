import json
import os
import subprocess
import sys
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path

from tests.test_process_engine import ProcessScenario, base_event, new_request, write_json


REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"


def cli_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(SRC_ROOT)
    return env


def run_cli(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "hermesops.cli", *args],
        check=False,
        capture_output=True,
        text=True,
        cwd=cwd,
        env=cli_env(),
    )


def hashes(workspace: Path) -> dict[str, str]:
    return {
        path.name: sha256(path.read_bytes()).hexdigest()
        for path in sorted(workspace.iterdir())
    }


class ProcessCliTests(unittest.TestCase):
    def test_cli_process_run_public_command_succeeds(self):
        scenario = ProcessScenario.create()
        event_path = scenario.base / "examples/events/new-lead.json"
        write_json(event_path, new_request())

        result = run_cli(
            [
                "process-run",
                "--tenant-root",
                str(scenario.tenant_root),
                "--event",
                "examples/events/new-lead.json",
                "--workspace",
                str(scenario.workspace),
            ],
            scenario.base,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("process run ok", result.stdout.lower())
        self.assertTrue((scenario.base / scenario.workspace / "PROCESS_STATE.json").is_file())

    def test_cli_error_has_nonzero_exit_and_no_traceback(self):
        scenario = ProcessScenario.create()
        event_path = scenario.base / "events/event.json"
        event = new_request()
        event["payload"]["script"] = "echo no"
        write_json(event_path, event)

        result = run_cli(
            [
                "process-run",
                "--tenant-root",
                str(scenario.tenant_root),
                "--event",
                str(scenario.event_path),
                "--workspace",
                str(scenario.workspace),
            ],
            scenario.base,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("error:", result.stderr.lower())
        self.assertNotIn("traceback", result.stderr.lower())

    def test_duplicate_event_cli_prints_controlled_message(self):
        scenario = ProcessScenario.create()
        event_path = scenario.base / scenario.event_path
        event = new_request()
        write_json(event_path, event)
        first = run_cli(
            [
                "process-run",
                "--tenant-root",
                str(scenario.tenant_root),
                "--event",
                str(scenario.event_path),
                "--workspace",
                str(scenario.workspace),
            ],
            scenario.base,
        )
        before = hashes(scenario.base / scenario.workspace)

        second = run_cli(
            [
                "process-run",
                "--tenant-root",
                str(scenario.tenant_root),
                "--event",
                str(scenario.event_path),
                "--workspace",
                str(scenario.workspace),
            ],
            scenario.base,
        )

        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("duplicate_event_ignored", second.stdout)
        self.assertEqual(before, hashes(scenario.base / scenario.workspace))

    def test_invalid_transition_cli_is_controlled_error(self):
        scenario = ProcessScenario.create()
        write_json(scenario.base / scenario.event_path, new_request(budget=""))
        self.assertEqual(
            run_cli(
                [
                    "process-run",
                    "--tenant-root",
                    str(scenario.tenant_root),
                    "--event",
                    str(scenario.event_path),
                    "--workspace",
                    str(scenario.workspace),
                ],
                scenario.base,
            ).returncode,
            0,
        )
        write_json(
            scenario.base / scenario.event_path,
            base_event(
                "evt-0002",
                "owner_approved",
                {"approval_id": "approval-lead-0001-001"},
            ),
        )

        result = run_cli(
            [
                "process-run",
                "--tenant-root",
                str(scenario.tenant_root),
                "--event",
                str(scenario.event_path),
                "--workspace",
                str(scenario.workspace),
            ],
            scenario.base,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid_transition", result.stderr)
        self.assertNotIn("traceback", result.stderr.lower())

    def test_tenant_integrity_cli_error_has_no_traceback(self):
        scenario = ProcessScenario.create()
        write_json(scenario.base / scenario.event_path, new_request())
        target = scenario.base / scenario.tenant_root / "PLAYBOOK.json"
        target.write_text(target.read_text(encoding="utf-8") + "\n", encoding="utf-8")

        result = run_cli(
            [
                "process-run",
                "--tenant-root",
                str(scenario.tenant_root),
                "--event",
                str(scenario.event_path),
                "--workspace",
                str(scenario.workspace),
            ],
            scenario.base,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("tenant_integrity_error", result.stderr)
        self.assertNotIn("traceback", result.stderr.lower())


if __name__ == "__main__":
    unittest.main()
