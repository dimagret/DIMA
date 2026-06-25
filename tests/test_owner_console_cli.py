import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.test_process_cli import cli_env
from tests.test_process_engine import ProcessScenario, new_request, read_json


def run_cli(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "hermesops.cli", *args],
        check=False,
        capture_output=True,
        text=True,
        cwd=cwd,
        env=cli_env(),
    )


class OwnerConsoleCliTests(unittest.TestCase):
    def test_owner_decision_rejects_option_id_without_text_confirmation(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        preview = run_cli(
            [
                "shadow-preview",
                "--workspace",
                str(scenario.workspace),
                "--output",
                "runtime/shadow-previews/demo-service/lead-0001",
            ],
            scenario.base,
        )
        option = read_json(scenario.base / "runtime/shadow-previews/demo-service/lead-0001/CALLBACK_OPTIONS.json")["options"][0]

        result = run_cli(
            [
                "owner-decision",
                "--workspace",
                str(scenario.workspace),
                "--preview-dir",
                "runtime/shadow-previews/demo-service/lead-0001",
                "--option-id",
                option["option_id"],
                "--decision-id",
                "decision-0001",
                "--occurred-at",
                "2026-06-23T00:00:00Z",
                "--output-event",
                "runtime/shadow-events/decision-0001.json",
            ],
            scenario.base,
        )

        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--decision", result.stderr)
        self.assertNotIn("traceback", result.stderr.lower())
        self.assertFalse((scenario.base / "runtime/shadow-events/decision-0001.json").exists())

    def test_owner_select_then_confirm_creates_event(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        preview = run_cli(
            [
                "shadow-preview",
                "--workspace",
                str(scenario.workspace),
                "--output",
                "runtime/shadow-previews/demo-service/lead-0001",
            ],
            scenario.base,
        )
        option = read_json(scenario.base / "runtime/shadow-previews/demo-service/lead-0001/CALLBACK_OPTIONS.json")["options"][0]

        selection = run_cli(
            [
                "owner-select",
                "--workspace",
                str(scenario.workspace),
                "--preview-dir",
                "runtime/shadow-previews/demo-service/lead-0001",
                "--option-id",
                option["option_id"],
                "--decision-id",
                "decision-0001",
                "--occurred-at",
                "2026-06-23T00:00:00Z",
                "--confirmation-output-dir",
                "runtime/shadow-confirmations",
            ],
            scenario.base,
        )

        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertEqual(selection.returncode, 0, selection.stderr)
        self.assertIn("owner selection ok", selection.stdout.lower())
        self.assertFalse((scenario.base / "runtime/shadow-events/decision-0001.json").exists())
        confirmation_path = next((scenario.base / "runtime/shadow-confirmations").glob("confirm-*.json"))
        confirmation = read_json(confirmation_path)
        self.assertRegex(confirmation["confirmation_id"], r"^confirm-[0-9a-f]{16}$")
        self.assertEqual(confirmation_path.name, f"{confirmation['confirmation_id']}.json")

        result = run_cli(
            [
                "owner-confirm",
                "--workspace",
                str(scenario.workspace),
                "--preview-dir",
                "runtime/shadow-previews/demo-service/lead-0001",
                "--confirmation",
                str(confirmation_path.relative_to(scenario.base)),
                "--confirmation-id",
                confirmation["confirmation_id"],
                "--output-dir",
                "runtime/shadow-events",
            ],
            scenario.base,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("owner confirmation ok", result.stdout.lower())
        expected_event_id = f"owner-{confirmation['confirmation_id']}"
        event_path = scenario.base / "runtime/shadow-events" / f"{expected_event_id}.json"
        event = read_json(event_path)
        self.assertEqual(event["event_id"], expected_event_id)
        self.assertEqual(event["tenant_id"], "demo-service")
        self.assertEqual(event["lead_id"], "lead-0001")
        self.assertIn(event["event_type"], {"owner_approved", "owner_rejected", "client_declined", "followup_due"})
        self.assertNotIn("payload", json.dumps(confirmation))

    def test_owner_select_rejects_arbitrary_confirmation_filename_without_traceback(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        preview = run_cli(
            [
                "shadow-preview",
                "--workspace",
                str(scenario.workspace),
                "--output",
                "runtime/shadow-previews/demo-service/lead-0001",
            ],
            scenario.base,
        )
        option = read_json(scenario.base / "runtime/shadow-previews/demo-service/lead-0001/CALLBACK_OPTIONS.json")["options"][0]

        result = run_cli(
            [
                "owner-select",
                "--workspace",
                str(scenario.workspace),
                "--preview-dir",
                "runtime/shadow-previews/demo-service/lead-0001",
                "--option-id",
                option["option_id"],
                "--decision-id",
                "decision-0001",
                "--occurred-at",
                "2026-06-23T00:00:00Z",
                "--confirmation-output",
                "runtime/shadow-confirmations/not-canonical.json",
            ],
            scenario.base,
        )

        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("confirmation path must use confirmation_id", result.stderr)
        self.assertNotIn("traceback", result.stderr.lower())
        self.assertFalse((scenario.base / "runtime/shadow-confirmations/not-canonical.json").exists())

    def test_owner_confirm_rejects_arbitrary_event_filename_without_traceback(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        preview = run_cli(
            [
                "shadow-preview",
                "--workspace",
                str(scenario.workspace),
                "--output",
                "runtime/shadow-previews/demo-service/lead-0001",
            ],
            scenario.base,
        )
        option = read_json(scenario.base / "runtime/shadow-previews/demo-service/lead-0001/CALLBACK_OPTIONS.json")["options"][0]
        selection = run_cli(
            [
                "owner-select",
                "--workspace",
                str(scenario.workspace),
                "--preview-dir",
                "runtime/shadow-previews/demo-service/lead-0001",
                "--option-id",
                option["option_id"],
                "--decision-id",
                "decision-0001",
                "--occurred-at",
                "2026-06-23T00:00:00Z",
                "--confirmation-output-dir",
                "runtime/shadow-confirmations",
            ],
            scenario.base,
        )
        confirmation_path = next((scenario.base / "runtime/shadow-confirmations").glob("confirm-*.json"))
        confirmation = read_json(confirmation_path)

        result = run_cli(
            [
                "owner-confirm",
                "--workspace",
                str(scenario.workspace),
                "--preview-dir",
                "runtime/shadow-previews/demo-service/lead-0001",
                "--confirmation",
                str(confirmation_path.relative_to(scenario.base)),
                "--confirmation-id",
                confirmation["confirmation_id"],
                "--output-event",
                "runtime/shadow-events/not-canonical.json",
            ],
            scenario.base,
        )

        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertEqual(selection.returncode, 0, selection.stderr)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("event path must use canonical event_id", result.stderr)
        self.assertNotIn("traceback", result.stderr.lower())
        self.assertFalse((scenario.base / "runtime/shadow-events/not-canonical.json").exists())

    def test_owner_decision_rejects_injected_identity_event_type_payload_and_has_no_traceback(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        preview = run_cli(
            [
                "shadow-preview",
                "--workspace",
                str(scenario.workspace),
                "--output",
                "runtime/shadow-previews/demo-service/lead-0001",
            ],
            scenario.base,
        )
        option = read_json(scenario.base / "runtime/shadow-previews/demo-service/lead-0001/CALLBACK_OPTIONS.json")["options"][0]

        result = run_cli(
            [
                "owner-decision",
                "--workspace",
                str(scenario.workspace),
                "--preview-dir",
                "runtime/shadow-previews/demo-service/lead-0001",
                "--option-id",
                option["option_id"],
                "--decision-id",
                "decision-0001",
                "--occurred-at",
                "2026-06-23T00:00:00Z",
                "--output-event",
                "runtime/shadow-events/decision-0001.json",
                "--tenant-id",
                "attacker",
                "--lead-id",
                "lead-9999",
                "--event-type",
                "owner_approved",
                "--payload",
                "{}",
            ],
            scenario.base,
        )

        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("traceback", result.stderr.lower())
        self.assertFalse((scenario.base / "runtime/shadow-events/decision-0001.json").exists())

    def test_owner_confirm_rejects_malformed_confirmation_without_traceback(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        preview = run_cli(
            [
                "shadow-preview",
                "--workspace",
                str(scenario.workspace),
                "--output",
                "runtime/shadow-previews/demo-service/lead-0001",
            ],
            scenario.base,
        )
        malformed = scenario.base / "runtime/shadow-events/malformed-confirmation.json"
        malformed.parent.mkdir(parents=True, exist_ok=True)
        malformed.write_text('{"confirmation_id":"confirm-deadbeefdeadbeef"}\n', encoding="utf-8")

        result = run_cli(
            [
                "owner-confirm",
                "--workspace",
                str(scenario.workspace),
                "--preview-dir",
                "runtime/shadow-previews/demo-service/lead-0001",
                "--confirmation",
                "runtime/shadow-events/malformed-confirmation.json",
                "--confirmation-id",
                "confirm-deadbeefdeadbeef",
                "--output-event",
                "runtime/shadow-events/decision-0001.json",
            ],
            scenario.base,
        )

        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("confirmation_mismatch", result.stderr)
        self.assertNotIn("traceback", result.stderr.lower())
        self.assertFalse((scenario.base / "runtime/shadow-events/decision-0001.json").exists())

    def tearDown(self):
        temp_root = Path(tempfile.gettempdir())
        for candidate in temp_root.glob("tmp*"):
            if (candidate / ".git").exists() and (candidate / "runtime").exists():
                shutil.rmtree(candidate, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
