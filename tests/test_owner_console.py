import json
import shutil
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest import mock

from hermesops.process_io import event_sha256, repository_cwd
from tests.test_process_engine import ProcessScenario, base_event, new_request, read_json, write_json
from tests.test_shadow_adapter import workspace_hashes


def preview_rel() -> str:
    return "runtime/shadow-previews/demo-service/lead-0001"


def event_rel(decision_id: str = "decision-0001") -> str:
    return f"runtime/shadow-events/{decision_id}.json"


def canonical_event_rel(confirmation: dict) -> str:
    return f"runtime/shadow-events/owner-{confirmation['confirmation_id']}.json"


def audit_rel() -> str:
    return "runtime/shadow-events/OWNER_CONSOLE_AUDIT.jsonl"


def first_option(base: Path, name: str = "approve") -> dict:
    options = read_json(base / preview_rel() / "CALLBACK_OPTIONS.json")["options"]
    return next(option for option in options if option["option"] == name)


def read_audit(base: Path) -> list[dict]:
    audit = base / audit_rel()
    if not audit.exists():
        return []
    return [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]


def run_in_repo(scenario: ProcessScenario, fn, *args, **kwargs):
    with repository_cwd(scenario.base):
        return fn(*args, **kwargs)


class OwnerConsoleTests(unittest.TestCase):
    def test_task_lifecycle_uses_archived_task_008_and_archived_task_007a(self):
        repo = Path(__file__).resolve().parents[1]
        archived_008 = (repo / "docs/tasks/TASK-008.md").read_text(encoding="utf-8")
        archived_007a = (repo / "docs/tasks/TASK-007A.md").read_text(encoding="utf-8")
        archived = (repo / "docs/tasks/TASK-006.md").read_text(encoding="utf-8")

        self.assertIn("# TASK-008", archived_008)
        self.assertIn("Confirmation-scoped owner event identity", archived_008)
        self.assertIn("Actual Result", archived_008)
        self.assertIn("status: completed", archived_008)
        self.assertIn("# TASK-007A", archived_007a)
        self.assertIn("Text Owner Console for HermesOps Shadow Mode", archived_007a)
        self.assertIn("status: completed", archived_007a)
        self.assertIn("direct `owner-decision --option-id` CLI shortcut rejected", archived_007a)
        self.assertIn("# TASK-006", archived)
        self.assertIn("Approval consistency blocker fix", archived)
        self.assertIn("status: completed", archived)

    def test_preview_shows_opaque_option_ids_and_does_not_modify_workspace(self):
        from hermesops.owner_console import show_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        workspace = scenario.base / scenario.workspace
        before = workspace_hashes(workspace)

        result = run_in_repo(
            scenario,
            show_preview,
            scenario.workspace,
            preview_rel(),
            audit_rel(),
            "2026-06-23T00:00:00Z",
        )

        self.assertEqual(before, workspace_hashes(workspace))
        self.assertEqual(result["next_allowed_step"], "select <option_id>")
        self.assertEqual(result["status"], "awaiting_approval")
        self.assertEqual(result["brief_complete"], True)
        self.assertEqual(result["proposal_approval_status"], "pending")
        self.assertTrue(result["planned_actions"])
        self.assertIn("pending_owner_approval", result["risk_flags"])
        for option in result["options"]:
            self.assertRegex(option["option_id"], r"^[0-9a-f]{24}$")
            self.assertNotEqual(option["option_id"], option["label"])
            self.assertNotIn("event_type", option)
            self.assertNotIn("payload", option)
        self.assertEqual(read_audit(scenario.base)[-1]["operation"], "preview_shown")

    def test_select_accepts_only_existing_option_id_and_creates_no_event_or_workspace_change(self):
        from hermesops.owner_console import select_option
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        run_in_repo(scenario, generate_shadow_preview, scenario.workspace, preview_rel())
        option = first_option(scenario.base, "approve")
        workspace = scenario.base / scenario.workspace
        before = workspace_hashes(workspace)

        result = run_in_repo(
            scenario,
            select_option,
            scenario.workspace,
            preview_rel(),
            option["option_id"],
            "decision-0001",
            "2026-06-23T00:00:00Z",
            audit_rel(),
        )

        self.assertEqual(before, workspace_hashes(workspace))
        self.assertFalse((scenario.base / event_rel()).exists())
        self.assertEqual(result["next_allowed_step"], f"confirm {result['confirmation']['confirmation_id']}")
        self.assertEqual(result["confirmation"]["option_id"], option["option_id"])
        self.assertEqual(result["confirmation"]["preview_id"], option["preview_id"])
        self.assertEqual(result["confirmation"]["source_snapshot_sha256"], option["source_snapshot_sha256"])
        self.assertEqual(result["confirmation"]["process_revision"], option["process_revision"])
        self.assertEqual(result["confirmation"]["resulting_event_type"], "owner_approved")
        self.assertEqual(result["confirmation"]["tenant_id"], "demo-service")
        self.assertEqual(result["confirmation"]["lead_id"], "lead-0001")
        self.assertEqual(result["confirmation"]["approval_id"], "approval-lead-0001-001")
        self.assertRegex(result["confirmation"]["confirmation_id"], r"^confirm-[0-9a-f]{16}$")
        self.assertEqual(read_audit(scenario.base)[-2]["operation"], "option_selected")
        self.assertEqual(read_audit(scenario.base)[-1]["operation"], "confirmation_requested")

        with self.assertRaisesRegex(ValueError, "option_not_available"):
            run_in_repo(
                scenario,
                select_option,
                scenario.workspace,
                preview_rel(),
                "not-an-option",
                "decision-0002",
                "2026-06-23T00:00:00Z",
                audit_rel(),
            )

    def test_confirm_rejects_invalid_confirmation_and_creates_normalized_event(self):
        from hermesops.owner_console import confirm_selection, select_option
        from hermesops.process_engine import validate_event
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        run_in_repo(scenario, generate_shadow_preview, scenario.workspace, preview_rel())
        option = first_option(scenario.base, "approve")
        selection = run_in_repo(
            scenario,
            select_option,
            scenario.workspace,
            preview_rel(),
            option["option_id"],
            "decision-0001",
            "2026-06-23T00:00:00Z",
            audit_rel(),
        )

        with self.assertRaisesRegex(ValueError, "confirmation_mismatch"):
            run_in_repo(
                scenario,
                confirm_selection,
                scenario.workspace,
                preview_rel(),
                selection["confirmation"],
                "confirm-wrong",
                event_rel(),
                audit_rel(),
            )

        result = run_in_repo(
            scenario,
            confirm_selection,
            scenario.workspace,
            preview_rel(),
            selection["confirmation"],
            selection["confirmation"]["confirmation_id"],
            canonical_event_rel(selection["confirmation"]),
            audit_rel(),
        )

        event = read_json(scenario.base / canonical_event_rel(selection["confirmation"]))
        self.assertEqual(result["message"], "owner_decision_event_written")
        self.assertEqual(result["event_id"], f"owner-{selection['confirmation']['confirmation_id']}")
        self.assertEqual(result["event_sha256"], event_sha256(event))
        self.assertEqual(result["next_allowed_step"], f"apply {canonical_event_rel(selection['confirmation'])}")
        self.assertEqual(event["event_type"], "owner_approved")
        self.assertEqual(event["tenant_id"], "demo-service")
        self.assertEqual(event["lead_id"], "lead-0001")
        self.assertEqual(event["payload"], {"approval_id": "approval-lead-0001-001"})
        validate_event(event)
        self.assertEqual(read_audit(scenario.base)[-1]["operation"], "decision_event_created")

    def test_confirm_uses_confirmation_scoped_event_identity_and_canonical_path(self):
        from hermesops.owner_console import confirm_selection, select_option
        from hermesops.process_engine import validate_event
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        run_in_repo(scenario, generate_shadow_preview, scenario.workspace, preview_rel())
        option = first_option(scenario.base, "approve")
        selection = run_in_repo(
            scenario,
            select_option,
            scenario.workspace,
            preview_rel(),
            option["option_id"],
            "decision-0001",
            "2026-06-23T00:00:00Z",
            audit_rel(),
        )
        confirmation_id = selection["confirmation"]["confirmation_id"]
        expected_event_id = f"owner-{confirmation_id}"
        canonical_event_rel = f"runtime/shadow-events/{expected_event_id}.json"

        result = run_in_repo(
            scenario,
            confirm_selection,
            scenario.workspace,
            preview_rel(),
            selection["confirmation"],
            confirmation_id,
            canonical_event_rel,
            audit_rel(),
        )

        event = read_json(scenario.base / canonical_event_rel)
        self.assertEqual(result["event_id"], expected_event_id)
        self.assertEqual(event["event_id"], expected_event_id)
        self.assertNotEqual(event["event_id"], "owner-decision-0001")
        self.assertEqual(result["next_allowed_step"], f"apply {canonical_event_rel}")
        self.assertTrue((scenario.base / canonical_event_rel).exists())
        validate_event(event)

    def test_audit_records_external_decision_id_only_as_correlation_value(self):
        from hermesops.owner_console import confirm_selection, select_option
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        run_in_repo(scenario, generate_shadow_preview, scenario.workspace, preview_rel())
        option = first_option(scenario.base, "approve")
        external_decision_id = "external-decision-0001"
        selection = run_in_repo(
            scenario,
            select_option,
            scenario.workspace,
            preview_rel(),
            option["option_id"],
            external_decision_id,
            "2026-06-23T00:00:00Z",
            audit_rel(),
        )
        confirmation_id = selection["confirmation"]["confirmation_id"]

        result = run_in_repo(
            scenario,
            confirm_selection,
            scenario.workspace,
            preview_rel(),
            selection["confirmation"],
            confirmation_id,
            canonical_event_rel(selection["confirmation"]),
            audit_rel(),
        )

        audit = read_audit(scenario.base)
        option_selected = next(record for record in audit if record["operation"] == "option_selected")
        confirmation_requested = next(record for record in audit if record["operation"] == "confirmation_requested")
        decision_event_created = next(record for record in audit if record["operation"] == "decision_event_created")
        for record in (option_selected, confirmation_requested, decision_event_created):
            self.assertEqual(record["decision_id"], external_decision_id)
        self.assertEqual(result["event_id"], f"owner-{confirmation_id}")
        self.assertNotEqual(result["event_id"], f"owner-{external_decision_id}")

    def test_confirm_rejects_noncanonical_event_filename(self):
        from hermesops.owner_console import confirm_selection, select_option
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        run_in_repo(scenario, generate_shadow_preview, scenario.workspace, preview_rel())
        option = first_option(scenario.base, "approve")
        selection = run_in_repo(
            scenario,
            select_option,
            scenario.workspace,
            preview_rel(),
            option["option_id"],
            "decision-0001",
            "2026-06-23T00:00:00Z",
            audit_rel(),
        )

        with self.assertRaisesRegex(ValueError, "event path must use canonical event_id"):
            run_in_repo(
                scenario,
                confirm_selection,
                scenario.workspace,
                preview_rel(),
                selection["confirmation"],
                selection["confirmation"]["confirmation_id"],
                "runtime/shadow-events/decision-0001.json",
                audit_rel(),
            )
        self.assertFalse((scenario.base / "runtime/shadow-events/decision-0001.json").exists())

    def test_duplicate_confirmation_and_decision_id_conflict_are_detected(self):
        from hermesops.owner_console import confirm_selection, select_option
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        run_in_repo(scenario, generate_shadow_preview, scenario.workspace, preview_rel())
        approve = first_option(scenario.base, "approve")
        reject = first_option(scenario.base, "reject_not_a_fit")
        approval = run_in_repo(
            scenario,
            select_option,
            scenario.workspace,
            preview_rel(),
            approve["option_id"],
            "decision-0001",
            "2026-06-23T00:00:00Z",
            audit_rel(),
        )

        run_in_repo(
            scenario,
            confirm_selection,
            scenario.workspace,
            preview_rel(),
            approval["confirmation"],
            approval["confirmation"]["confirmation_id"],
            canonical_event_rel(approval["confirmation"]),
            audit_rel(),
        )
        before = (scenario.base / canonical_event_rel(approval["confirmation"])).read_bytes()
        duplicate = run_in_repo(
            scenario,
            confirm_selection,
            scenario.workspace,
            preview_rel(),
            approval["confirmation"],
            approval["confirmation"]["confirmation_id"],
            canonical_event_rel(approval["confirmation"]),
            audit_rel(),
        )

        self.assertEqual(duplicate["message"], "duplicate_decision_ignored")
        self.assertEqual(before, (scenario.base / canonical_event_rel(approval["confirmation"])).read_bytes())
        self.assertEqual(read_audit(scenario.base)[-1]["operation"], "duplicate_decision_ignored")

        rejection = run_in_repo(
            scenario,
            select_option,
            scenario.workspace,
            preview_rel(),
            reject["option_id"],
            "decision-0001",
            "2026-06-23T00:00:00Z",
            audit_rel(),
        )
        rejection_event_rel = canonical_event_rel(rejection["confirmation"])
        run_in_repo(
            scenario,
            confirm_selection,
            scenario.workspace,
            preview_rel(),
            rejection["confirmation"],
            rejection["confirmation"]["confirmation_id"],
            rejection_event_rel,
            audit_rel(),
        )
        self.assertNotEqual(canonical_event_rel(approval["confirmation"]), rejection_event_rel)
        self.assertTrue((scenario.base / rejection_event_rel).exists())

    def test_repeated_followup_option_same_external_decision_gets_unique_identity(self):
        from hermesops.owner_console import confirm_selection, select_option
        from hermesops.process_engine import run_process
        from hermesops.shadow_adapter import generate_shadow_preview

        def select_and_confirm(preview_path: str, occurred_at: str) -> tuple[dict, str, bytes]:
            options = read_json(scenario.base / preview_path / "CALLBACK_OPTIONS.json")["options"]
            option = next(item for item in options if item["option"] == "trigger_followup_due")
            selection = run_in_repo(
                scenario,
                select_option,
                scenario.workspace,
                preview_path,
                option["option_id"],
                "lead-0001-trigger-followup-due",
                occurred_at,
                audit_rel(),
            )
            confirmation_id = selection["confirmation"]["confirmation_id"]
            event_rel_path = f"runtime/shadow-events/owner-{confirmation_id}.json"
            result = run_in_repo(
                scenario,
                confirm_selection,
                scenario.workspace,
                preview_path,
                selection["confirmation"],
                confirmation_id,
                event_rel_path,
                audit_rel(),
            )
            return result, event_rel_path, (scenario.base / event_rel_path).read_bytes()

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        scenario.run(base_event("evt-0002", "owner_approved", {"approval_id": "approval-lead-0001-001"}))
        first_preview = "runtime/shadow-previews/demo-service/lead-0001-r2"
        run_in_repo(scenario, generate_shadow_preview, scenario.workspace, first_preview)
        first, first_event_rel, first_bytes = select_and_confirm(first_preview, "2026-06-23T00:02:00Z")
        first_apply = run_in_repo(scenario, run_process, scenario.tenant_root, first_event_rel, scenario.workspace)
        first_hashes = workspace_hashes(scenario.base / scenario.workspace)
        first_duplicate = run_in_repo(scenario, run_process, scenario.tenant_root, first_event_rel, scenario.workspace)
        self.assertEqual(first_hashes, workspace_hashes(scenario.base / scenario.workspace))

        second_preview = "runtime/shadow-previews/demo-service/lead-0001-r3"
        run_in_repo(scenario, generate_shadow_preview, scenario.workspace, second_preview)
        second, second_event_rel, second_bytes = select_and_confirm(second_preview, "2026-06-23T00:03:00Z")
        second_apply = run_in_repo(scenario, run_process, scenario.tenant_root, second_event_rel, scenario.workspace)
        second_hashes = workspace_hashes(scenario.base / scenario.workspace)
        second_duplicate = run_in_repo(scenario, run_process, scenario.tenant_root, second_event_rel, scenario.workspace)
        self.assertEqual(second_hashes, workspace_hashes(scenario.base / scenario.workspace))

        self.assertNotEqual(first["event_id"], second["event_id"])
        self.assertNotEqual(first_event_rel, second_event_rel)
        self.assertNotEqual(first_bytes, second_bytes)
        self.assertEqual(first_apply["message"], "process_run_ok")
        self.assertEqual(second_apply["message"], "process_run_ok")
        self.assertEqual(first_duplicate["message"], "duplicate_event_ignored")
        self.assertEqual(second_duplicate["message"], "duplicate_event_ignored")
        self.assertEqual(scenario.state()["followup"]["attempts_sent"], 2)

    def test_stale_preview_and_unavailable_current_option_are_rejected_without_event(self):
        from hermesops.owner_console import confirm_selection, select_option
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        run_in_repo(scenario, generate_shadow_preview, scenario.workspace, preview_rel())
        option = first_option(scenario.base, "approve")
        selection = run_in_repo(
            scenario,
            select_option,
            scenario.workspace,
            preview_rel(),
            option["option_id"],
            "decision-0001",
            "2026-06-23T00:00:00Z",
            audit_rel(),
        )
        scenario.run(base_event("evt-0002", "owner_approved", {"approval_id": "approval-lead-0001-001"}))

        with self.assertRaisesRegex(ValueError, "stale_preview"):
            run_in_repo(
                scenario,
                confirm_selection,
                scenario.workspace,
                preview_rel(),
                selection["confirmation"],
                selection["confirmation"]["confirmation_id"],
                event_rel(),
                audit_rel(),
            )
        self.assertFalse((scenario.base / event_rel()).exists())
        self.assertEqual(read_audit(scenario.base)[-1]["operation"], "stale_preview_rejected")

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        run_in_repo(scenario, generate_shadow_preview, scenario.workspace, preview_rel())
        options_path = scenario.base / preview_rel() / "CALLBACK_OPTIONS.json"
        options_doc = read_json(options_path)
        option = next(item for item in options_doc["options"] if item["option"] == "approve")
        selection = run_in_repo(
            scenario,
            select_option,
            scenario.workspace,
            preview_rel(),
            option["option_id"],
            "decision-0002",
            "2026-06-23T00:00:00Z",
            audit_rel(),
        )
        options_doc["options"] = [item for item in options_doc["options"] if item["option"] != "approve"]
        write_json(options_path, options_doc)

        with self.assertRaisesRegex(ValueError, "option_not_available"):
            run_in_repo(
                scenario,
                confirm_selection,
                scenario.workspace,
                preview_rel(),
                selection["confirmation"],
                selection["confirmation"]["confirmation_id"],
                "runtime/shadow-events/decision-0002.json",
                audit_rel(),
            )

    def test_apply_requires_separate_event_path_inside_runtime_and_is_idempotent(self):
        from hermesops.owner_console import apply_event, confirm_selection, select_option
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        run_in_repo(scenario, generate_shadow_preview, scenario.workspace, preview_rel())
        option = first_option(scenario.base, "approve")
        selection = run_in_repo(
            scenario,
            select_option,
            scenario.workspace,
            preview_rel(),
            option["option_id"],
            "decision-0001",
            "2026-06-23T00:00:00Z",
            audit_rel(),
        )
        run_in_repo(
            scenario,
            confirm_selection,
            scenario.workspace,
            preview_rel(),
            selection["confirmation"],
            selection["confirmation"]["confirmation_id"],
            canonical_event_rel(selection["confirmation"]),
            audit_rel(),
        )
        workspace_before_apply = workspace_hashes(scenario.base / scenario.workspace)

        with self.assertRaisesRegex(ValueError, "event path must stay inside runtime/shadow-events"):
            run_in_repo(
                scenario,
                apply_event,
                scenario.tenant_root,
                scenario.workspace,
                "events/event.json",
                audit_rel(),
                "2026-06-23T00:00:00Z",
            )

        result = run_in_repo(
            scenario,
            apply_event,
            scenario.tenant_root,
            scenario.workspace,
            canonical_event_rel(selection["confirmation"]),
            audit_rel(),
            "2026-06-23T00:00:00Z",
        )
        duplicate = run_in_repo(
            scenario,
            apply_event,
            scenario.tenant_root,
            scenario.workspace,
            canonical_event_rel(selection["confirmation"]),
            audit_rel(),
            "2026-06-23T00:00:01Z",
        )

        self.assertEqual(result["message"], "process_run_ok")
        self.assertEqual(duplicate["message"], "duplicate_event_ignored")
        self.assertNotEqual(workspace_before_apply, workspace_hashes(scenario.base / scenario.workspace))
        self.assertEqual(read_audit(scenario.base)[-3]["operation"], "process_apply_requested")
        self.assertEqual(read_audit(scenario.base)[-2]["operation"], "process_event_applied")
        self.assertEqual(read_audit(scenario.base)[-1]["operation"], "duplicate_event_ignored")

    def test_owner_cannot_inject_identity_event_type_or_payload(self):
        from hermesops.owner_console import confirm_selection, select_option
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        run_in_repo(scenario, generate_shadow_preview, scenario.workspace, preview_rel())
        option = first_option(scenario.base, "mark_client_declined")

        injected = {
            "tenant_id": "attacker",
            "lead_id": "lead-9999",
            "event_type": "owner_approved",
            "payload": {"approval_id": "approval-attacker"},
            "path": "/tmp/outside",
            "shell": "echo no",
        }
        selection = run_in_repo(
            scenario,
            select_option,
            scenario.workspace,
            preview_rel(),
            option["option_id"],
            "decision-0001",
            "2026-06-23T00:00:00Z",
            audit_rel(),
            owner_supplied=injected,
        )
        run_in_repo(
            scenario,
            confirm_selection,
            scenario.workspace,
            preview_rel(),
            selection["confirmation"],
            selection["confirmation"]["confirmation_id"],
            canonical_event_rel(selection["confirmation"]),
            audit_rel(),
        )

        event = read_json(scenario.base / canonical_event_rel(selection["confirmation"]))
        self.assertEqual(event["tenant_id"], "demo-service")
        self.assertEqual(event["lead_id"], "lead-0001")
        self.assertEqual(event["event_type"], "client_declined")
        self.assertEqual(event["payload"], {"reason_code": "owner_marked_declined"})
        self.assertNotIn("attacker", json.dumps(event))
        self.assertNotIn("shell", json.dumps(event))

    def test_confirm_fails_closed_when_context_is_missing_or_lock_is_held(self):
        from hermesops import process_io
        from hermesops.owner_console import confirm_selection

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        with self.assertRaisesRegex(ValueError, "confirmation_expired_context"):
            run_in_repo(
                scenario,
                confirm_selection,
                scenario.workspace,
                preview_rel(),
                None,
                "confirm-deadbeefdeadbeef",
                event_rel(),
                audit_rel(),
            )

        with process_io.process_lock(scenario.base / scenario.workspace):
            with self.assertRaisesRegex(ValueError, "process_locked"):
                run_in_repo(
                    scenario,
                    confirm_selection,
                    scenario.workspace,
                    preview_rel(),
                    {"confirmation_id": "confirm-deadbeefdeadbeef"},
                    "confirm-deadbeefdeadbeef",
                    event_rel(),
                    audit_rel(),
                )

    def test_confirm_rejects_malformed_confirmation_without_key_error(self):
        from hermesops.owner_console import _confirmation_id, confirm_selection, select_option
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        run_in_repo(scenario, generate_shadow_preview, scenario.workspace, preview_rel())
        option = first_option(scenario.base, "approve")
        selection = run_in_repo(
            scenario,
            select_option,
            scenario.workspace,
            preview_rel(),
            option["option_id"],
            "decision-0001",
            "2026-06-23T00:00:00Z",
            audit_rel(),
        )
        malformed = dict(selection["confirmation"])
        del malformed["option_id"]
        malformed["confirmation_id"] = _confirmation_id(
            {key: value for key, value in malformed.items() if key != "confirmation_id"}
        )

        with self.assertRaisesRegex(ValueError, "confirmation_mismatch"):
            run_in_repo(
                scenario,
                confirm_selection,
                scenario.workspace,
                preview_rel(),
                malformed,
                malformed["confirmation_id"],
                event_rel(),
                audit_rel(),
            )
        self.assertFalse((scenario.base / event_rel()).exists())

    def test_no_network_calls_are_made(self):
        from hermesops.owner_console import show_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        with mock.patch("socket.socket", side_effect=AssertionError("network")):
            run_in_repo(
                scenario,
                show_preview,
                scenario.workspace,
                preview_rel(),
                audit_rel(),
                "2026-06-23T00:00:00Z",
            )

    def tearDown(self):
        temp_root = Path(tempfile.gettempdir())
        for candidate in temp_root.glob("tmp*"):
            if (candidate / ".git").exists() and (candidate / "runtime").exists():
                shutil.rmtree(candidate, ignore_errors=True)
