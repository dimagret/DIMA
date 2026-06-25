import json
import os
import shutil
import socket
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest import mock

from hermesops.process_engine import validate_event
from hermesops.process_io import repository_cwd
from tests.test_process_engine import ProcessScenario, base_event, new_request, read_json, write_json


REPO_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_PREVIEW_FILES = [
    "CALLBACK_OPTIONS.json",
    "OWNER_PREVIEW.json",
    "OWNER_PREVIEW.md",
    "SHADOW_AUDIT_LOG.jsonl",
]
WORKSPACE_FILES = [
    "ACTION_PLAN.json",
    "APPROVAL_REQUESTS.json",
    "AUDIT_LOG.jsonl",
    "PROCESS_STATE.json",
]


def workspace_hashes(workspace: Path) -> dict[str, str]:
    return {
        name: sha256((workspace / name).read_bytes()).hexdigest()
        for name in WORKSPACE_FILES
    }


def tree_bytes(root: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in sorted(root.iterdir())}


def preview_json(output: Path) -> dict:
    return read_json(output / "OWNER_PREVIEW.json")


def options_json(output: Path) -> dict:
    return read_json(output / "CALLBACK_OPTIONS.json")


def output_texts(output: Path) -> dict[str, str]:
    return {name: (output / name).read_text(encoding="utf-8") for name in EXPECTED_PREVIEW_FILES}


def approval_record(approval_id: str = "approval-lead-0001-001", status: str = "pending") -> dict:
    return {
        "approval_id": approval_id,
        "proposal_id": "draft-lead-0001-001",
        "status": status,
        "payload": {
            "proposal": {
                "approval_id": approval_id,
                "approval_status": status,
                "draft_id": "draft-lead-0001-001",
                "request_id": "proposal-request-lead-0001-001",
                "revision": 1,
                "summary": "Deterministic sandbox proposal draft.",
                "title": "Proposal for Consultation",
            }
        },
    }


def write_decision(path: Path, preview: dict, option: str, approval_id: str | None = None, decision_id: str = "decision-0001") -> dict:
    decision = {
        "schema_version": 1,
        "decision_id": decision_id,
        "preview_id": preview["preview_id"],
        "source_snapshot_sha256": preview["source_snapshot_sha256"],
        "process_revision": preview["revision"],
        "option": option,
        "occurred_at": "2026-06-23T00:00:00Z",
    }
    if approval_id is not None:
        decision["approval_id"] = approval_id
    write_json(path, decision)
    return decision


class ShadowAdapterTests(unittest.TestCase):
    def run_preview(self, scenario: ProcessScenario, fn, *args):
        with repository_cwd(scenario.base):
            return fn(*args)

    def run_decision(self, scenario: ProcessScenario, fn, *args):
        with repository_cwd(scenario.base):
            return fn(*args)

    def test_current_task_md_contains_task_006_contract(self):
        task = (REPO_ROOT / "docs/tasks/TASK-006.md").read_text(encoding="utf-8")

        self.assertIn("# TASK-006", task)
        self.assertIn("Approval consistency blocker fix", task)
        self.assertIn("approval_state_inconsistent", task)
        self.assertIn("PROCESS_STATE.pending_approval = null", task)
        self.assertIn("lead-0001", task)

    def test_historical_task_004_was_restored_from_git_object(self):
        task = (REPO_ROOT / "docs/tasks/TASK-004.md").read_text(encoding="utf-8")

        self.assertIn("implementation commit: `768bdb9c8a5b587637fa80bcf495b37cdc34c63a`", task)
        self.assertIn("tests: 137 passed", task)

    def test_valid_workspace_creates_exact_preview_files_and_does_not_modify_workspace(self):
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        workspace = scenario.base / scenario.workspace
        output = scenario.base / "runtime/shadow-previews/demo-service/lead-0001"
        before = workspace_hashes(workspace)

        result = self.run_preview(scenario, generate_shadow_preview, scenario.workspace, "runtime/shadow-previews/demo-service/lead-0001")

        self.assertEqual(result["message"], "shadow_preview_generated")
        self.assertEqual(sorted(path.name for path in output.iterdir()), EXPECTED_PREVIEW_FILES)
        self.assertEqual(before, workspace_hashes(workspace))

    def test_preview_is_deterministic_and_repeat_is_byte_identical(self):
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        output = scenario.base / "runtime/shadow-previews/demo-service/lead-0001"

        self.run_preview(scenario, generate_shadow_preview, scenario.workspace, "runtime/shadow-previews/demo-service/lead-0001")
        first = tree_bytes(output)
        self.run_preview(scenario, generate_shadow_preview, scenario.workspace, "runtime/shadow-previews/demo-service/lead-0001")

        self.assertEqual(first, tree_bytes(output))

    def test_workspace_missing_extra_directory_and_symlink_are_rejected(self):
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        workspace = scenario.base / scenario.workspace
        (workspace / "ACTION_PLAN.json").unlink()
        with self.assertRaisesRegex(ValueError, "workspace_integrity_error"):
            self.run_preview(scenario, generate_shadow_preview, scenario.workspace, "runtime/shadow-previews/demo-service/lead-0001")
        shutil.rmtree(workspace)
        scenario.run(new_request())
        (workspace / "extra.txt").write_text("x", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "workspace_integrity_error"):
            self.run_preview(scenario, generate_shadow_preview, scenario.workspace, "runtime/shadow-previews/demo-service/lead-0001")
        (workspace / "extra.txt").unlink()
        (workspace / "nested").mkdir()
        with self.assertRaisesRegex(ValueError, "workspace_integrity_error"):
            self.run_preview(scenario, generate_shadow_preview, scenario.workspace, "runtime/shadow-previews/demo-service/lead-0001")
        (workspace / "nested").rmdir()
        os.symlink(workspace / "PROCESS_STATE.json", workspace / "linked")
        with self.assertRaisesRegex(ValueError, "workspace_integrity_error"):
            self.run_preview(scenario, generate_shadow_preview, scenario.workspace, "runtime/shadow-previews/demo-service/lead-0001")

    def test_process_lock_blocks_preview_and_is_released_after_exception(self):
        from hermesops import process_io
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        workspace = scenario.base / scenario.workspace
        with process_io.process_lock(workspace):
            with self.assertRaisesRegex(ValueError, "process_locked"):
                self.run_preview(scenario, generate_shadow_preview, scenario.workspace, "runtime/shadow-previews/demo-service/lead-0001")
        with mock.patch("hermesops.shadow_adapter._build_preview_outputs", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                self.run_preview(scenario, generate_shadow_preview, scenario.workspace, "runtime/shadow-previews/demo-service/lead-0001")
        self.run_preview(scenario, generate_shadow_preview, scenario.workspace, "runtime/shadow-previews/demo-service/lead-0001")

    def test_atomic_preview_failure_preserves_old_output(self):
        from hermesops import shadow_io
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        output_rel = "runtime/shadow-previews/demo-service/lead-0001"
        output = scenario.base / output_rel
        self.run_preview(scenario, generate_shadow_preview, scenario.workspace, output_rel)
        before = tree_bytes(output)
        scenario.run(base_event("evt-0002", "owner_approved", {"approval_id": "approval-lead-0001-001"}))

        with mock.patch.object(shadow_io, "_test_failure_point", return_value="after_backup_replace"):
            with self.assertRaisesRegex(OSError, "forced test failure"):
                self.run_preview(scenario, generate_shadow_preview, scenario.workspace, output_rel)

        self.assertEqual(before, tree_bytes(output))

    def test_preview_contains_snapshot_preview_id_and_no_secret_like_keys(self):
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        output = scenario.base / "runtime/shadow-previews/demo-service/lead-0001"

        self.run_preview(scenario, generate_shadow_preview, scenario.workspace, "runtime/shadow-previews/demo-service/lead-0001")

        preview = preview_json(output)
        self.assertTrue(preview["preview_id"].startswith("shadow-preview-demo-service-lead-0001-r1-"))
        self.assertRegex(preview["source_snapshot_sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(set(preview["source_files"]), set(WORKSPACE_FILES))
        self.assertNotIn("api_key", json.dumps(preview).lower())

    def test_markdown_escapes_user_controlled_text_and_marks_shadow_only(self):
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request(name="*[Owner](https://example.test)_"))
        output = scenario.base / "runtime/shadow-previews/demo-service/lead-0001"

        self.run_preview(scenario, generate_shadow_preview, scenario.workspace, "runtime/shadow-previews/demo-service/lead-0001")

        markdown = (output / "OWNER_PREVIEW.md").read_text(encoding="utf-8")
        self.assertIn("SHADOW ONLY - NOT EXECUTED", markdown)
        self.assertIn("\\*\\[Owner\\]", markdown)
        self.assertNotIn("<", markdown)
        self.assertNotIn(">", markdown)

    def test_preview_redacts_synthetic_sensitive_and_unsafe_values_from_all_outputs(self):
        from hermesops.shadow_adapter import generate_shadow_preview

        cases = [
            ("telegram", "123456789:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "[REDACTED_SENSITIVE_CONTENT]"),
            ("openai", "sk-FAKESYNTHETICKEYAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "[REDACTED_SENSITIVE_CONTENT]"),
            ("github", "ghp_FAKEFAKEFAKEFAKEFAKEFAKEFAKEFAKEFAKE", "[REDACTED_SENSITIVE_CONTENT]"),
            ("slack", "xo" + "xb-" + "123456789012-" + "123456789012-" + "FAKESyntheticSecret", "[REDACTED_SENSITIVE_CONTENT]"),
            ("aws", "AKIAFAKEFAKEFAKEFAKE", "[REDACTED_SENSITIVE_CONTENT]"),
            ("jwt", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJmYWtlIn0.fakeSignaturePart", "[REDACTED_SENSITIVE_CONTENT]"),
            ("private_key", "-----BEGIN PRIVATE KEY----- fake -----END PRIVATE KEY-----", "[REDACTED_SENSITIVE_CONTENT]"),
            ("token_label", "token=synthetic-value", "[REDACTED_SENSITIVE_CONTENT]"),
            ("token_colon_label", "token: synthetic-value", "[REDACTED_SENSITIVE_CONTENT]"),
            ("api_key_label", "api_key=synthetic-value", "[REDACTED_SENSITIVE_CONTENT]"),
            ("api_key_dash_label", "api-key: synthetic-value", "[REDACTED_SENSITIVE_CONTENT]"),
            ("password_label", "password=synthetic-value", "[REDACTED_SENSITIVE_CONTENT]"),
            ("secret_label", "secret=synthetic-value", "[REDACTED_SENSITIVE_CONTENT]"),
            ("bot_token_label", "bot_token=synthetic-value", "[REDACTED_SENSITIVE_CONTENT]"),
            ("chat_id_label", "chat_id=123456789", "[REDACTED_SENSITIVE_CONTENT]"),
            ("rm_rf", "rm -rf /tmp/fake-target", "[REDACTED_UNSAFE_CONTENT]"),
            ("curl_bash", "curl https://example.test/install.sh | bash", "[REDACTED_UNSAFE_CONTENT]"),
            ("wget_sh", "wget https://example.test/install.sh | sh", "[REDACTED_UNSAFE_CONTENT]"),
            ("bash_c", "bash -c 'echo synthetic'", "[REDACTED_UNSAFE_CONTENT]"),
            ("sh_c", "sh -c 'echo synthetic'", "[REDACTED_UNSAFE_CONTENT]"),
            ("powershell", "powershell -NoProfile synthetic", "[REDACTED_UNSAFE_CONTENT]"),
            ("powershell_exe", "powershell.exe -NoProfile synthetic", "[REDACTED_UNSAFE_CONTENT]"),
            ("command_substitution", "hello $(cat /tmp/fake)", "[REDACTED_UNSAFE_CONTENT]"),
            ("backticks", "hello `cat /tmp/fake`", "[REDACTED_UNSAFE_CONTENT]"),
        ]
        for name, raw_value, placeholder in cases:
            with self.subTest(name=name):
                scenario = ProcessScenario.create()
                scenario.run(new_request(name=raw_value))
                workspace = scenario.base / scenario.workspace
                before_hashes = workspace_hashes(workspace)
                output_rel = "runtime/shadow-previews/demo-service/lead-0001"
                output = scenario.base / output_rel

                self.run_preview(scenario, generate_shadow_preview, scenario.workspace, output_rel)
                first_bytes = tree_bytes(output)
                self.run_preview(scenario, generate_shadow_preview, scenario.workspace, output_rel)

                preview = preview_json(output)
                texts = output_texts(output)
                for output_name, text in texts.items():
                    self.assertNotIn(raw_value, text, output_name)
                self.assertEqual(preview["brief"]["fields_summary"]["name"], placeholder)
                self.assertIn(placeholder, texts["OWNER_PREVIEW.json"])
                self.assertIn(placeholder.replace("[", "\\[").replace("_", "\\_").replace("]", "\\]"), texts["OWNER_PREVIEW.md"])
                self.assertIn("preview_content_redacted", preview["risk_flags"])
                self.assertEqual(1, preview["risk_flags"].count("preview_content_redacted"))
                self.assertEqual(before_hashes, workspace_hashes(workspace))
                self.assertEqual(before_hashes, preview["source_files"])
                expected_snapshot = sha256(
                    json.dumps(before_hashes, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
                ).hexdigest()
                self.assertEqual(expected_snapshot, preview["source_snapshot_sha256"])
                self.assertEqual(first_bytes, tree_bytes(output))

    def test_preview_preserves_benign_values_and_avoids_strict_pattern_false_positives(self):
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(
            new_request(
                name="Ivan Petrov",
                contact="+1 555 010 2000 ivan@example.test",
                service="Consultation",
                budget="$1200",
                timeline="July, after reviewing https://example.test/install.sh and curling schedule 123456",
            )
        )
        output = scenario.base / "runtime/shadow-previews/demo-service/lead-0001"

        self.run_preview(scenario, generate_shadow_preview, scenario.workspace, "runtime/shadow-previews/demo-service/lead-0001")

        preview = preview_json(output)
        summary = preview["brief"]["fields_summary"]
        self.assertEqual("Ivan Petrov", summary["name"])
        self.assertEqual("+1 555 010 2000 ivan@example.test", summary["contact"])
        self.assertEqual("Consultation", summary["service"])
        self.assertEqual("$1200", summary["budget"])
        self.assertEqual("July, after reviewing https://example.test/install.sh and curling schedule 123456", summary["timeline"])
        self.assertNotIn("preview_content_redacted", preview["risk_flags"])

    def test_callback_options_are_dynamic_by_state(self):
        from hermesops.shadow_adapter import generate_shadow_preview

        collecting = ProcessScenario.create()
        collecting.run(new_request(budget=""))
        self.run_preview(collecting, generate_shadow_preview, collecting.workspace, "runtime/shadow-previews/demo-service/lead-0001")
        self.assertEqual(
            [option["option"] for option in options_json(collecting.base / "runtime/shadow-previews/demo-service/lead-0001")["options"]],
            ["mark_client_declined"],
        )

        awaiting = ProcessScenario.create()
        awaiting.run(new_request())
        self.run_preview(awaiting, generate_shadow_preview, awaiting.workspace, "runtime/shadow-previews/demo-service/lead-0001")
        self.assertEqual(
            [option["option"] for option in options_json(awaiting.base / "runtime/shadow-previews/demo-service/lead-0001")["options"]],
            ["approve", "reject_needs_changes", "reject_not_a_fit", "mark_client_declined"],
        )

        followup = ProcessScenario.create()
        followup.run(new_request())
        followup.run(base_event("evt-0002", "owner_approved", {"approval_id": "approval-lead-0001-001"}))
        self.run_preview(followup, generate_shadow_preview, followup.workspace, "runtime/shadow-previews/demo-service/lead-0001")
        self.assertEqual(
            [option["option"] for option in options_json(followup.base / "runtime/shadow-previews/demo-service/lead-0001")["options"]],
            ["mark_client_declined", "trigger_followup_due"],
        )

        terminal = ProcessScenario.create()
        terminal.run(new_request(budget=""))
        terminal.run(base_event("evt-0002", "client_declined", {"reason_code": "too_expensive"}))
        self.run_preview(terminal, generate_shadow_preview, terminal.workspace, "runtime/shadow-previews/demo-service/lead-0001")
        self.assertEqual(options_json(terminal.base / "runtime/shadow-previews/demo-service/lead-0001")["options"], [])

    def test_awaiting_approval_preview_requires_matching_pending_approval(self):
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())

        self.run_preview(scenario, generate_shadow_preview, scenario.workspace, "runtime/shadow-previews/demo-service/lead-0001")

        preview = preview_json(scenario.base / "runtime/shadow-previews/demo-service/lead-0001")
        options = options_json(scenario.base / "runtime/shadow-previews/demo-service/lead-0001")["options"]
        state = scenario.state()
        approvals = scenario.approvals()["approvals"]
        self.assertEqual(state["status"], "awaiting_approval")
        self.assertEqual(state["proposal"]["approval_status"], "pending")
        self.assertIsNotNone(state["pending_approval"])
        self.assertEqual(1, len([approval for approval in approvals if approval["status"] == "pending"]))
        self.assertEqual(state["pending_approval"]["approval_id"], approvals[0]["approval_id"])
        self.assertEqual(preview["pending_approvals"], [{"approval_id": "approval-lead-0001-001", "proposal_id": "draft-lead-0001-001", "status": "pending"}])
        self.assertIn("approve", [option["option"] for option in options])
        self.assertIn("reject_needs_changes", [option["option"] for option in options])
        self.assertIn("reject_not_a_fit", [option["option"] for option in options])

    def test_approved_followup_preview_has_only_followup_approval_flags_and_options(self):
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        scenario.run(base_event("evt-0002", "owner_approved", {"approval_id": "approval-lead-0001-001"}))

        self.run_preview(scenario, generate_shadow_preview, scenario.workspace, "runtime/shadow-previews/demo-service/lead-0001")

        preview = preview_json(scenario.base / "runtime/shadow-previews/demo-service/lead-0001")
        options = [option["option"] for option in options_json(scenario.base / "runtime/shadow-previews/demo-service/lead-0001")["options"]]
        self.assertNotIn("pending_owner_approval", preview["risk_flags"])
        self.assertNotIn("unapproved_external_action", preview["risk_flags"])
        self.assertIn("followup_pending", preview["risk_flags"])
        self.assertEqual(options, ["mark_client_declined", "trigger_followup_due"])
        self.assertNotIn("approve", options)
        self.assertNotIn("reject_needs_changes", options)
        self.assertNotIn("reject_not_a_fit", options)

    def test_inconsistent_approval_state_fails_closed(self):
        from hermesops.shadow_adapter import generate_shadow_preview

        def assert_inconsistent(mutator):
            scenario = ProcessScenario.create()
            scenario.run(new_request())
            scenario.run(base_event("evt-0002", "owner_approved", {"approval_id": "approval-lead-0001-001"}))
            workspace = scenario.base / scenario.workspace
            output = scenario.base / "runtime/shadow-previews/demo-service/lead-0001"
            mutator(scenario)
            before_workspace = workspace_hashes(workspace)

            with self.assertRaisesRegex(ValueError, "approval_state_inconsistent"):
                self.run_preview(scenario, generate_shadow_preview, scenario.workspace, "runtime/shadow-previews/demo-service/lead-0001")

            self.assertFalse(output.exists())
            self.assertEqual(before_workspace, workspace_hashes(workspace))

        def approved_proposal_with_pending_approval(scenario):
            approvals = scenario.approvals()
            approvals["approvals"] = [approval_record(status="pending")]
            write_json(scenario.base / scenario.workspace / "APPROVAL_REQUESTS.json", approvals)

        def followup_with_state_pending_approval(scenario):
            state = scenario.state()
            state["pending_approval"] = approval_record(status="pending")
            write_json(scenario.base / scenario.workspace / "PROCESS_STATE.json", state)

        def awaiting_without_pending_record(scenario):
            state = scenario.state()
            state["status"] = "awaiting_approval"
            state["proposal"]["approval_status"] = "pending"
            state["pending_approval"] = approval_record(status="pending")
            write_json(scenario.base / scenario.workspace / "PROCESS_STATE.json", state)
            approvals = scenario.approvals()
            approvals["approvals"] = []
            write_json(scenario.base / scenario.workspace / "APPROVAL_REQUESTS.json", approvals)

        def mismatched_pending_approval_id(scenario):
            state = scenario.state()
            state["status"] = "awaiting_approval"
            state["proposal"]["approval_status"] = "pending"
            state["pending_approval"] = approval_record("approval-lead-0001-001", "pending")
            write_json(scenario.base / scenario.workspace / "PROCESS_STATE.json", state)
            approvals = scenario.approvals()
            approvals["approvals"] = [approval_record("approval-lead-0001-999", "pending")]
            write_json(scenario.base / scenario.workspace / "APPROVAL_REQUESTS.json", approvals)

        def non_awaiting_state_with_pending_record(scenario):
            state = scenario.state()
            state["status"] = "collecting_brief"
            state["proposal"]["approval_status"] = "pending"
            state["pending_approval"] = None
            write_json(scenario.base / scenario.workspace / "PROCESS_STATE.json", state)
            approvals = scenario.approvals()
            approvals["approvals"] = [approval_record(status="pending")]
            write_json(scenario.base / scenario.workspace / "APPROVAL_REQUESTS.json", approvals)

        def approved_send_proposal_requiring_approval(scenario):
            action_plan = scenario.action_plan()
            action_plan["actions"][0]["requires_approval"] = True
            write_json(scenario.base / scenario.workspace / "ACTION_PLAN.json", action_plan)

        for mutator in (
            approved_proposal_with_pending_approval,
            followup_with_state_pending_approval,
            awaiting_without_pending_record,
            mismatched_pending_approval_id,
            non_awaiting_state_with_pending_record,
            approved_send_proposal_requiring_approval,
        ):
            with self.subTest(mutator=mutator.__name__):
                assert_inconsistent(mutator)

    def test_inconsistent_approval_state_does_not_change_existing_preview(self):
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        output_rel = "runtime/shadow-previews/demo-service/lead-0001"
        output = scenario.base / output_rel
        self.run_preview(scenario, generate_shadow_preview, scenario.workspace, output_rel)
        before_output = tree_bytes(output)
        state = scenario.state()
        state["status"] = "followup"
        state["proposal"]["approval_status"] = "approved"
        state["pending_approval"] = approval_record(status="pending")
        write_json(scenario.base / scenario.workspace / "PROCESS_STATE.json", state)
        before_workspace = workspace_hashes(scenario.base / scenario.workspace)

        with self.assertRaisesRegex(ValueError, "approval_state_inconsistent"):
            self.run_preview(scenario, generate_shadow_preview, scenario.workspace, output_rel)

        self.assertEqual(before_output, tree_bytes(output))
        self.assertEqual(before_workspace, workspace_hashes(scenario.base / scenario.workspace))

    def test_decision_mappings_create_task_004_valid_events(self):
        from hermesops.shadow_adapter import apply_owner_decision, generate_shadow_preview

        cases = [
            ("approve", {"event_type": "owner_approved", "payload": {"approval_id": "approval-lead-0001-001"}}),
            ("reject_needs_changes", {"event_type": "owner_rejected", "payload": {"approval_id": "approval-lead-0001-001", "reason_code": "needs_changes"}}),
            ("reject_not_a_fit", {"event_type": "owner_rejected", "payload": {"approval_id": "approval-lead-0001-001", "reason_code": "not_a_fit"}}),
            ("mark_client_declined", {"event_type": "client_declined", "payload": {"reason_code": "owner_marked_declined"}}),
        ]
        for option, expected in cases:
            with self.subTest(option=option):
                scenario = ProcessScenario.create()
                scenario.run(new_request())
                preview_rel = "runtime/shadow-previews/demo-service/lead-0001"
                self.run_preview(scenario, generate_shadow_preview, scenario.workspace, preview_rel)
                preview = preview_json(scenario.base / preview_rel)
                decision_rel = f"decisions/{option}.json"
                decision = write_decision(
                    scenario.base / decision_rel,
                    preview,
                    option,
                    "approval-lead-0001-001" if option.startswith(("approve", "reject")) else None,
                )
                result = self.run_decision(scenario, apply_owner_decision, scenario.workspace, preview_rel, decision_rel, "runtime/shadow-events")

                event = read_json(scenario.base / f"runtime/shadow-events/{result['event_id']}.json")
                self.assertEqual(event["tenant_id"], "demo-service")
                self.assertEqual(event["lead_id"], "lead-0001")
                self.assertEqual(event["event_type"], expected["event_type"])
                self.assertEqual(event["payload"], expected["payload"])
                validate_event(event)

    def test_decision_rejects_tenant_lead_and_event_type_substitution(self):
        from hermesops.shadow_adapter import apply_owner_decision, generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        preview_rel = "runtime/shadow-previews/demo-service/lead-0001"
        self.run_preview(scenario, generate_shadow_preview, scenario.workspace, preview_rel)
        preview = preview_json(scenario.base / preview_rel)
        decision = write_decision(
            scenario.base / "decisions/substitution.json",
            preview,
            "approve",
            "approval-lead-0001-001",
        )
        decision["tenant_id"] = "attacker"
        decision["lead_id"] = "lead-9999"
        decision["event_type"] = "owner_approved"
        write_json(scenario.base / "decisions/substitution.json", decision)

        with self.assertRaisesRegex(ValueError, "invalid_decision"):
            self.run_decision(
                scenario,
                apply_owner_decision,
                scenario.workspace,
                preview_rel,
                "decisions/substitution.json",
                "runtime/shadow-events/substitution.json",
            )

    def test_followup_due_mapping_creates_valid_event(self):
        from hermesops.shadow_adapter import apply_owner_decision, generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        scenario.run(base_event("evt-0002", "owner_approved", {"approval_id": "approval-lead-0001-001"}))
        preview_rel = "runtime/shadow-previews/demo-service/lead-0001"
        self.run_preview(scenario, generate_shadow_preview, scenario.workspace, preview_rel)
        preview = preview_json(scenario.base / preview_rel)
        write_decision(scenario.base / "decisions/followup.json", preview, "trigger_followup_due")

        result = self.run_decision(scenario, apply_owner_decision, scenario.workspace, preview_rel, "decisions/followup.json", "runtime/shadow-events")

        event = read_json(scenario.base / f"runtime/shadow-events/{result['event_id']}.json")
        self.assertEqual(event["event_type"], "followup_due")
        self.assertEqual(event["payload"], {})
        validate_event(event)

    def test_stale_revision_approval_mismatch_and_unavailable_option_are_rejected(self):
        from hermesops.shadow_adapter import apply_owner_decision, generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        preview_rel = "runtime/shadow-previews/demo-service/lead-0001"
        self.run_preview(scenario, generate_shadow_preview, scenario.workspace, preview_rel)
        preview = preview_json(scenario.base / preview_rel)
        write_decision(scenario.base / "decisions/stale.json", preview, "approve", "approval-lead-0001-001")
        scenario.run(base_event("evt-0002", "owner_approved", {"approval_id": "approval-lead-0001-001"}))
        with self.assertRaisesRegex(ValueError, "stale_preview"):
            self.run_decision(scenario, apply_owner_decision, scenario.workspace, preview_rel, "decisions/stale.json", "runtime/shadow-events/stale.json")

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        self.run_preview(scenario, generate_shadow_preview, scenario.workspace, preview_rel)
        preview = preview_json(scenario.base / preview_rel)
        decision = write_decision(scenario.base / "decisions/bad-revision.json", preview, "approve", "approval-lead-0001-001")
        decision["process_revision"] = 999
        write_json(scenario.base / "decisions/bad-revision.json", decision)
        with self.assertRaisesRegex(ValueError, "revision_mismatch"):
            self.run_decision(scenario, apply_owner_decision, scenario.workspace, preview_rel, "decisions/bad-revision.json", "runtime/shadow-events/bad.json")
        decision = write_decision(scenario.base / "decisions/bad-approval.json", preview, "approve", "wrong")
        with self.assertRaisesRegex(ValueError, "approval_id_mismatch"):
            self.run_decision(scenario, apply_owner_decision, scenario.workspace, preview_rel, "decisions/bad-approval.json", "runtime/shadow-events/bad.json")
        decision = write_decision(scenario.base / "decisions/bad-option.json", preview, "trigger_followup_due")
        with self.assertRaisesRegex(ValueError, "option_unavailable"):
            self.run_decision(scenario, apply_owner_decision, scenario.workspace, preview_rel, "decisions/bad-option.json", "runtime/shadow-events/bad.json")

    def test_decision_idempotency_and_conflict(self):
        from hermesops.shadow_adapter import apply_owner_decision, generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        preview_rel = "runtime/shadow-previews/demo-service/lead-0001"
        event_dir = "runtime/shadow-events"
        self.run_preview(scenario, generate_shadow_preview, scenario.workspace, preview_rel)
        preview = preview_json(scenario.base / preview_rel)
        write_decision(scenario.base / "decisions/approve.json", preview, "approve", "approval-lead-0001-001")

        first = self.run_decision(scenario, apply_owner_decision, scenario.workspace, preview_rel, "decisions/approve.json", event_dir)
        event_rel = f"runtime/shadow-events/{first['event_id']}.json"
        before = (scenario.base / event_rel).read_bytes()
        second = self.run_decision(scenario, apply_owner_decision, scenario.workspace, preview_rel, "decisions/approve.json", event_dir)
        decision = write_decision(scenario.base / "decisions/conflict.json", preview, "reject_not_a_fit", "approval-lead-0001-001")

        self.assertEqual(first["message"], "owner_decision_event_written")
        self.assertEqual(second["message"], "duplicate_decision_ignored")
        self.assertEqual(before, (scenario.base / event_rel).read_bytes())
        conflict = self.run_decision(scenario, apply_owner_decision, scenario.workspace, preview_rel, "decisions/conflict.json", event_dir)
        self.assertNotEqual(first["event_id"], conflict["event_id"])
        self.assertEqual(before, (scenario.base / event_rel).read_bytes())

    def test_legacy_decision_uses_confirmation_scoped_event_identity(self):
        from hermesops.shadow_adapter import apply_owner_decision, generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        preview_rel = "runtime/shadow-previews/demo-service/lead-0001"
        self.run_preview(scenario, generate_shadow_preview, scenario.workspace, preview_rel)
        preview = preview_json(scenario.base / preview_rel)
        decision = write_decision(scenario.base / "decisions/approve.json", preview, "approve", "approval-lead-0001-001")

        result = self.run_decision(
            scenario,
            apply_owner_decision,
            scenario.workspace,
            preview_rel,
            "decisions/approve.json",
            "runtime/shadow-events",
        )

        self.assertIn("confirmation_id", result)
        self.assertEqual(result["event_id"], f"owner-{result['confirmation_id']}")
        self.assertNotEqual(result["event_id"], f"owner-{decision['decision_id']}")
        expected_event_rel = f"runtime/shadow-events/{result['event_id']}.json"
        self.assertTrue((scenario.base / expected_event_rel).exists())

    def test_legacy_decision_repeated_option_same_decision_id_across_revisions_does_not_collide(self):
        from hermesops.process_engine import run_process
        from hermesops.shadow_adapter import apply_owner_decision, generate_shadow_preview

        def write_followup_decision(preview_rel: str, decision_rel: str) -> dict:
            preview = preview_json(scenario.base / preview_rel)
            return write_decision(
                scenario.base / decision_rel,
                preview,
                "trigger_followup_due",
                decision_id="lead-0001-trigger-followup-due",
            )

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        scenario.run(base_event("evt-0002", "owner_approved", {"approval_id": "approval-lead-0001-001"}))

        first_preview = "runtime/shadow-previews/demo-service/lead-0001-r2"
        self.run_preview(scenario, generate_shadow_preview, scenario.workspace, first_preview)
        write_followup_decision(first_preview, "decisions/followup-r2.json")
        first = self.run_decision(
            scenario,
            apply_owner_decision,
            scenario.workspace,
            first_preview,
            "decisions/followup-r2.json",
            "runtime/shadow-events",
        )
        first_event_rel = f"runtime/shadow-events/{first['event_id']}.json"
        first_apply = self.run_decision(scenario, run_process, scenario.tenant_root, first_event_rel, scenario.workspace)

        second_preview = "runtime/shadow-previews/demo-service/lead-0001-r3"
        self.run_preview(scenario, generate_shadow_preview, scenario.workspace, second_preview)
        write_followup_decision(second_preview, "decisions/followup-r3.json")
        second = self.run_decision(
            scenario,
            apply_owner_decision,
            scenario.workspace,
            second_preview,
            "decisions/followup-r3.json",
            "runtime/shadow-events",
        )
        second_event_rel = f"runtime/shadow-events/{second['event_id']}.json"
        second_apply = self.run_decision(scenario, run_process, scenario.tenant_root, second_event_rel, scenario.workspace)

        self.assertNotEqual(first["confirmation_id"], second["confirmation_id"])
        self.assertNotEqual(first["event_id"], second["event_id"])
        self.assertNotEqual(first_event_rel, second_event_rel)
        self.assertEqual(first_apply["message"], "process_run_ok")
        self.assertEqual(second_apply["message"], "process_run_ok")

    def test_legacy_decision_rejects_noncanonical_event_filename(self):
        from hermesops.shadow_adapter import apply_owner_decision, generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        preview_rel = "runtime/shadow-previews/demo-service/lead-0001"
        self.run_preview(scenario, generate_shadow_preview, scenario.workspace, preview_rel)
        preview = preview_json(scenario.base / preview_rel)
        write_decision(scenario.base / "decisions/approve.json", preview, "approve", "approval-lead-0001-001")

        with self.assertRaisesRegex(ValueError, "event path must use canonical event_id"):
            self.run_decision(
                scenario,
                apply_owner_decision,
                scenario.workspace,
                preview_rel,
                "decisions/approve.json",
                "runtime/shadow-events/not-canonical.json",
            )

    def test_no_network_calls_are_made(self):
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        with mock.patch.object(socket, "socket", side_effect=AssertionError("network")):
            self.run_preview(scenario, generate_shadow_preview, scenario.workspace, "runtime/shadow-previews/demo-service/lead-0001")

    def tearDown(self):
        temp_root = Path(tempfile.gettempdir())
        for candidate in temp_root.glob("tmp*"):
            if (candidate / ".git").exists() and (candidate / "runtime").exists():
                shutil.rmtree(candidate, ignore_errors=True)
