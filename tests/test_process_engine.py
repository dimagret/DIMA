import json
import os
import socket
import tempfile
import unittest
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from unittest import mock

from hermesops.installer import apply_install_plan, create_install_plan
from hermesops.process_engine import run_process
from hermesops.process_providers import DeterministicSandboxProvider
from hermesops.provisioner import provision_tenant
from tests.test_validation import VALID_BUSINESS, VALID_PLAYBOOK


REPO_ROOT = Path(__file__).resolve().parents[1]
TENANT_PAYLOAD_FILES = {
    "SOUL.md",
    "AGENTS.md",
    "BUSINESS_PROFILE.json",
    "PLAYBOOK.json",
}
TENANT_INSTALLED_FILES = TENANT_PAYLOAD_FILES | {"INSTALL_MANIFEST.json"}
TENANT_ROOT_FILES = TENANT_INSTALLED_FILES | {"INSTALL_RECEIPT.json"}


@contextmanager
def chdir(path: Path):
    previous = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(previous)


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def process_file_hashes(workspace: Path) -> dict[str, str]:
    return {
        path.name: sha256(path.read_bytes()).hexdigest()
        for path in sorted(workspace.iterdir())
    }


def process_file_bytes(workspace: Path) -> dict[str, bytes]:
    return {
        path.name: path.read_bytes()
        for path in sorted(workspace.iterdir())
    }


def tenant_file_hash(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def base_event(event_id: str, event_type: str, payload: dict) -> dict:
    return {
        "schema_version": 1,
        "event_id": event_id,
        "event_type": event_type,
        "occurred_at": "2026-06-23T00:00:00Z",
        "source": "sandbox",
        "tenant_id": "demo-service",
        "lead_id": "lead-0001",
        "payload": payload,
    }


def new_request(event_id: str = "evt-0001", **fields: str) -> dict:
    defaults = {
        "name": "Ivan",
        "contact": "ivan@example.test",
        "service": "Consultation",
        "budget": "1000",
        "timeline": "July",
    }
    defaults.update(fields)
    return base_event(event_id, "new_request", {"fields": defaults})


class ProcessScenario:
    def __init__(self, base: Path):
        self.base = base
        self.tenant_root = Path("runtime/sandbox-root/tenants/demo-service")
        self.workspace = Path("runtime/process-runs/demo-service/lead-0001")
        self.event_path = Path("events/event.json")

    @classmethod
    def create(cls) -> "ProcessScenario":
        base = Path(tempfile.mkdtemp())
        (base / ".git").mkdir()
        business = dict(VALID_BUSINESS)
        business["services"] = [
            {"name": "Consultation", "description": "Initial service review"},
            {"name": "Proposal", "description": "Draft proposal"},
        ]
        playbook = dict(VALID_PLAYBOOK)
        playbook["required_fields"] = [
            "name",
            "contact",
            "service",
            "budget",
            "timeline",
        ]
        playbook["followup_policy"] = {
            "max_attempts": 2,
            "schedule": ["next_business_day", "three_business_days"],
        }
        write_json(base / "business.json", business)
        write_json(base / "playbook.json", playbook)
        with chdir(base):
            provision_tenant("business.json", "playbook.json", "tenant-package")
            create_install_plan(
                "tenant-package",
                "runtime/sandbox-root",
                "install-plans/demo-service",
            )
            apply_install_plan("install-plans/demo-service")
        return cls(base)

    def run(self, event: dict) -> dict:
        write_json(self.base / self.event_path, event)
        with chdir(self.base):
            return run_process(self.tenant_root, self.event_path, self.workspace)

    def state(self) -> dict:
        return read_json(self.base / self.workspace / "PROCESS_STATE.json")

    def action_plan(self) -> dict:
        return read_json(self.base / self.workspace / "ACTION_PLAN.json")

    def approvals(self) -> dict:
        return read_json(self.base / self.workspace / "APPROVAL_REQUESTS.json")

    def audit_lines(self) -> list[dict]:
        audit = self.base / self.workspace / "AUDIT_LOG.jsonl"
        return [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]

    def manifest(self) -> dict:
        return read_json(self.base / self.tenant_root / "INSTALL_MANIFEST.json")

    def receipt(self) -> dict:
        return read_json(self.base / self.tenant_root / "INSTALL_RECEIPT.json")

    def tenant_path(self) -> Path:
        return self.base / self.tenant_root


class ProcessEngineTests(unittest.TestCase):
    def test_task_md_contains_task_004_contract(self):
        task = (REPO_ROOT / "docs/tasks/TASK-004.md").read_text(encoding="utf-8")

        self.assertIn("# TASK-004", task)
        self.assertIn("Lead-to-Proposal sandbox process engine", task)
        self.assertIn("process-run", task)
        self.assertIn("Actual Result", task)
        self.assertIn("status: completed", task)

    def test_valid_new_request_creates_four_outputs(self):
        scenario = ProcessScenario.create()

        result = scenario.run(new_request())

        self.assertEqual(result["status"], "awaiting_approval")
        self.assertEqual(
            sorted(path.name for path in (scenario.base / scenario.workspace).iterdir()),
            [
                "ACTION_PLAN.json",
                "APPROVAL_REQUESTS.json",
                "AUDIT_LOG.jsonl",
                "PROCESS_STATE.json",
            ],
        )

    def test_new_request_with_missing_fields_collects_brief(self):
        scenario = ProcessScenario.create()
        event = new_request(budget="")

        scenario.run(event)

        state = scenario.state()
        self.assertEqual(state["status"], "collecting_brief")
        self.assertEqual(state["brief"]["missing_fields"], ["budget"])
        self.assertEqual(
            [action["type"] for action in scenario.action_plan()["actions"]],
            ["request_client_answer"],
        )

    def test_complete_brief_moves_to_awaiting_approval(self):
        scenario = ProcessScenario.create()

        scenario.run(new_request())

        state = scenario.state()
        self.assertEqual(state["status"], "awaiting_approval")
        self.assertEqual(state["proposal"]["draft_id"], "draft-lead-0001-001")
        self.assertEqual(
            scenario.approvals()["approvals"][0]["approval_id"],
            "approval-lead-0001-001",
        )

    def test_unsupported_service_stays_in_qualification_not_lost(self):
        scenario = ProcessScenario.create()

        scenario.run(new_request(service="Unsupported"))

        state = scenario.state()
        self.assertEqual(state["status"], "qualification")
        self.assertNotEqual(state["status"], "lost")
        self.assertEqual(scenario.action_plan()["actions"][0]["type"], "request_owner_review")

    def test_client_answer_completes_brief(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request(budget="", timeline=""))

        scenario.run(
            base_event(
                "evt-0002",
                "client_answer",
                {
                    "response_type": "provide_info",
                    "fields": {"budget": "1000", "timeline": "July"},
                },
            )
        )

        self.assertEqual(scenario.state()["status"], "awaiting_approval")

    def test_owner_approved_moves_to_followup(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())

        scenario.run(
            base_event(
                "evt-0002",
                "owner_approved",
                {"approval_id": "approval-lead-0001-001"},
            )
        )

        state = scenario.state()
        self.assertEqual(state["status"], "followup")
        self.assertEqual(state["proposal"]["approval_status"], "approved")
        self.assertEqual(state["followup"]["attempts_sent"], 0)

    def test_owner_approved_resolves_pending_approval_contract(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        event = base_event(
            "evt-0002",
            "owner_approved",
            {"approval_id": "approval-lead-0001-001"},
        )

        scenario.run(event)

        state = scenario.state()
        approval = scenario.approvals()["approvals"][0]
        action = scenario.action_plan()["actions"][0]
        self.assertEqual(state["status"], "followup")
        self.assertEqual(state["proposal"]["approval_status"], "approved")
        self.assertIn("pending_approval", state)
        self.assertIsNone(state["pending_approval"])
        self.assertEqual(approval["approval_id"], "approval-lead-0001-001")
        self.assertEqual(approval["status"], "approved")
        self.assertEqual(approval["decision_event_id"], event["event_id"])
        self.assertEqual(approval["decided_at"], event["occurred_at"])
        self.assertEqual(action["type"], "send_proposal")
        self.assertEqual(action["status"], "planned")
        self.assertFalse(action["requires_approval"])
        self.assertEqual(action["approval_id"], "approval-lead-0001-001")

    def test_owner_rejected_needs_changes_returns_to_collecting_brief(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())

        scenario.run(
            base_event(
                "evt-0002",
                "owner_rejected",
                {
                    "approval_id": "approval-lead-0001-001",
                    "reason_code": "needs_changes",
                },
            )
        )

        state = scenario.state()
        self.assertEqual(state["status"], "collecting_brief")
        self.assertEqual(state["proposal"]["approval_status"], "rejected")
        self.assertEqual(state["proposal"]["next_revision"], 2)

    def test_owner_rejected_needs_changes_resolves_pending_approval_contract(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        event = base_event(
            "evt-0002",
            "owner_rejected",
            {
                "approval_id": "approval-lead-0001-001",
                "reason_code": "needs_changes",
            },
        )

        scenario.run(event)

        state = scenario.state()
        approval = scenario.approvals()["approvals"][0]
        self.assertEqual(state["status"], "collecting_brief")
        self.assertIn("pending_approval", state)
        self.assertIsNone(state["pending_approval"])
        self.assertEqual(approval["approval_id"], "approval-lead-0001-001")
        self.assertEqual(approval["status"], "rejected")
        self.assertEqual(approval["decision_event_id"], event["event_id"])
        self.assertEqual(approval["decided_at"], event["occurred_at"])

    def test_owner_rejected_not_a_fit_loses_process(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())

        scenario.run(
            base_event(
                "evt-0002",
                "owner_rejected",
                {
                    "approval_id": "approval-lead-0001-001",
                    "reason_code": "not_a_fit",
                },
            )
        )

        state = scenario.state()
        self.assertEqual(state["status"], "lost")
        self.assertEqual(state["lost_reason"], "owner_not_a_fit")

    def test_owner_rejected_not_a_fit_resolves_pending_approval_contract(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        event = base_event(
            "evt-0002",
            "owner_rejected",
            {
                "approval_id": "approval-lead-0001-001",
                "reason_code": "not_a_fit",
            },
        )

        scenario.run(event)

        state = scenario.state()
        approval = scenario.approvals()["approvals"][0]
        self.assertEqual(state["status"], "lost")
        self.assertEqual(state["lost_reason"], "owner_not_a_fit")
        self.assertIn("pending_approval", state)
        self.assertIsNone(state["pending_approval"])
        self.assertEqual(approval["approval_id"], "approval-lead-0001-001")
        self.assertEqual(approval["status"], "rejected")
        self.assertEqual(approval["decision_event_id"], event["event_id"])
        self.assertEqual(approval["decided_at"], event["occurred_at"])

    def test_followup_client_accept_completes_process(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        scenario.run(base_event("evt-0002", "owner_approved", {"approval_id": "approval-lead-0001-001"}))

        scenario.run(
            base_event(
                "evt-0003",
                "client_answer",
                {"response_type": "accept_proposal", "fields": {}},
            )
        )

        self.assertEqual(scenario.state()["status"], "completed")

    def test_followup_request_changes_returns_to_collecting_brief(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        scenario.run(base_event("evt-0002", "owner_approved", {"approval_id": "approval-lead-0001-001"}))

        scenario.run(
            base_event(
                "evt-0003",
                "client_answer",
                {"response_type": "request_changes", "fields": {"budget": "1200"}},
            )
        )

        state = scenario.state()
        self.assertEqual(state["status"], "collecting_brief")
        self.assertEqual(state["proposal"]["next_revision"], 2)

    def test_followup_due_creates_attempts_until_max(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        scenario.run(base_event("evt-0002", "owner_approved", {"approval_id": "approval-lead-0001-001"}))

        scenario.run(base_event("evt-0003", "followup_due", {}))

        state = scenario.state()
        self.assertEqual(state["status"], "followup")
        self.assertEqual(state["followup"]["attempts_sent"], 1)
        self.assertEqual(scenario.action_plan()["actions"][0]["type"], "send_followup")

    def test_followup_exhausted_moves_to_lost(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        scenario.run(base_event("evt-0002", "owner_approved", {"approval_id": "approval-lead-0001-001"}))
        scenario.run(base_event("evt-0003", "followup_due", {}))
        scenario.run(base_event("evt-0004", "followup_due", {}))

        scenario.run(base_event("evt-0005", "followup_due", {}))

        state = scenario.state()
        self.assertEqual(state["status"], "lost")
        self.assertEqual(state["lost_reason"], "followup_exhausted")
        self.assertEqual(scenario.action_plan()["actions"], [])

    def test_client_declined_from_active_state_loses_process(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request(budget=""))

        scenario.run(base_event("evt-0002", "client_declined", {"reason_code": "too_expensive"}))

        state = scenario.state()
        self.assertEqual(state["status"], "lost")
        self.assertEqual(state["lost_reason"], "too_expensive")

    def test_terminal_state_mutating_event_is_rejected(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request(budget=""))
        scenario.run(base_event("evt-0002", "client_declined", {"reason_code": "too_expensive"}))

        with self.assertRaisesRegex(ValueError, "terminal_state"):
            scenario.run(base_event("evt-0003", "client_declined", {"reason_code": "again"}))

    def test_invalid_transition_is_controlled_error(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request(budget=""))

        with self.assertRaisesRegex(ValueError, "invalid_transition"):
            scenario.run(
                base_event(
                    "evt-0002",
                    "owner_approved",
                    {"approval_id": "approval-lead-0001-001"},
                )
            )

    def test_duplicate_event_same_hash_does_not_change_outputs(self):
        scenario = ProcessScenario.create()
        event = new_request()
        scenario.run(event)
        before = process_file_hashes(scenario.base / scenario.workspace)

        result = scenario.run(event)

        self.assertEqual(result["message"], "duplicate_event_ignored")
        self.assertEqual(before, process_file_hashes(scenario.base / scenario.workspace))
        self.assertEqual(len(scenario.audit_lines()), 1)

    def test_duplicate_owner_approved_event_does_not_change_outputs(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        event = base_event("evt-0002", "owner_approved", {"approval_id": "approval-lead-0001-001"})
        scenario.run(event)
        before = process_file_bytes(scenario.base / scenario.workspace)
        before_audit = scenario.audit_lines()

        result = scenario.run(event)

        self.assertEqual(result["message"], "duplicate_event_ignored")
        self.assertEqual(before, process_file_bytes(scenario.base / scenario.workspace))
        self.assertEqual(before_audit, scenario.audit_lines())

    def test_duplicate_event_different_hash_is_rejected(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())

        with self.assertRaisesRegex(ValueError, "event_id_conflict"):
            scenario.run(new_request(name="Changed"))

    def test_event_tenant_mismatch_is_rejected(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        event = new_request("evt-0002")
        event["tenant_id"] = "other-tenant"

        with self.assertRaisesRegex(ValueError, "process_identity_mismatch"):
            scenario.run(event)

    def test_event_lead_mismatch_is_rejected(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        event = new_request("evt-0002")
        event["lead_id"] = "lead-9999"

        with self.assertRaisesRegex(ValueError, "process_identity_mismatch"):
            scenario.run(event)

    def test_missing_or_invalid_event_fields_are_rejected(self):
        scenario = ProcessScenario.create()
        invalid_events = [
            {},
            {"schema_version": 1},
            dict(new_request(event_id="")),
            {**new_request(), "payload": []},
            {**new_request(), "occurred_at": "2026-06-23T00:00:00+00:00"},
        ]

        for event in invalid_events:
            with self.subTest(event=event):
                with self.assertRaises(ValueError):
                    scenario.run(event)

    def test_executable_keys_are_rejected(self):
        scenario = ProcessScenario.create()
        event = new_request()
        event["payload"]["fields"]["command"] = "echo no"

        with self.assertRaisesRegex(ValueError, "executable_key"):
            scenario.run(event)

    def test_forbidden_secret_keys_are_rejected(self):
        scenario = ProcessScenario.create()
        event = new_request()
        event["payload"]["fields"]["api_key"] = "secret"

        with self.assertRaisesRegex(ValueError, "forbidden key"):
            scenario.run(event)

    def test_tenant_integrity_is_verified(self):
        scenario = ProcessScenario.create()

        scenario.run(new_request())

        self.assertEqual(scenario.state()["tenant_id"], "demo-service")

    def test_tenant_manifest_describes_only_payload_files(self):
        scenario = ProcessScenario.create()

        manifest = scenario.manifest()

        self.assertEqual(set(manifest["generated_files"]), TENANT_PAYLOAD_FILES)
        self.assertNotIn("INSTALL_MANIFEST.json", manifest["generated_files"])
        self.assertNotIn("INSTALL_RECEIPT.json", manifest["generated_files"])

    def test_tenant_receipt_describes_installed_files_including_manifest(self):
        scenario = ProcessScenario.create()

        receipt = scenario.receipt()

        self.assertEqual(set(receipt["copied_files"]), TENANT_INSTALLED_FILES)
        self.assertEqual(set(receipt["fingerprint"]), TENANT_INSTALLED_FILES)
        self.assertIn("INSTALL_MANIFEST.json", receipt["copied_files"])
        self.assertNotIn("INSTALL_RECEIPT.json", receipt["copied_files"])
        self.assertNotIn("INSTALL_RECEIPT.json", receipt["fingerprint"])

    def test_tenant_root_contains_exact_installed_files_and_receipt(self):
        scenario = ProcessScenario.create()

        self.assertEqual(
            {path.name for path in scenario.tenant_path().iterdir()},
            TENANT_ROOT_FILES,
        )

    def test_tenant_integrity_matches_manifest_and_receipt_hashes(self):
        scenario = ProcessScenario.create()

        scenario.run(new_request())

        manifest = scenario.manifest()
        receipt = scenario.receipt()
        for name in sorted(TENANT_PAYLOAD_FILES):
            actual = tenant_file_hash(scenario.tenant_path() / name)
            self.assertEqual(actual, manifest["generated_files"][name])
            self.assertEqual(actual, receipt["fingerprint"][name])
        self.assertEqual(
            tenant_file_hash(scenario.tenant_path() / "INSTALL_MANIFEST.json"),
            receipt["fingerprint"]["INSTALL_MANIFEST.json"],
        )

    def test_mutated_tenant_is_rejected(self):
        scenario = ProcessScenario.create()
        target = scenario.base / scenario.tenant_root / "PLAYBOOK.json"
        target.write_text(target.read_text(encoding="utf-8") + "\n", encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "tenant_integrity_error"):
            scenario.run(new_request())

    def test_mutated_install_manifest_is_rejected(self):
        scenario = ProcessScenario.create()
        manifest_path = scenario.tenant_path() / "INSTALL_MANIFEST.json"
        manifest = read_json(manifest_path)
        manifest["platform_version"] = "tampered"
        write_json(manifest_path, manifest)

        with self.assertRaisesRegex(ValueError, "tenant_integrity_error"):
            scenario.run(new_request())

    def test_receipt_missing_manifest_is_rejected(self):
        scenario = ProcessScenario.create()
        receipt_path = scenario.tenant_path() / "INSTALL_RECEIPT.json"
        receipt = read_json(receipt_path)
        receipt["copied_files"].remove("INSTALL_MANIFEST.json")
        receipt["fingerprint"].pop("INSTALL_MANIFEST.json")
        write_json(receipt_path, receipt)

        with self.assertRaisesRegex(ValueError, "tenant_integrity_error"):
            scenario.run(new_request())

    def test_receipt_self_reference_is_rejected(self):
        scenario = ProcessScenario.create()
        receipt_path = scenario.tenant_path() / "INSTALL_RECEIPT.json"
        receipt = read_json(receipt_path)
        receipt["copied_files"].append("INSTALL_RECEIPT.json")
        receipt["fingerprint"]["INSTALL_RECEIPT.json"] = tenant_file_hash(receipt_path)
        write_json(receipt_path, receipt)

        with self.assertRaisesRegex(ValueError, "tenant_integrity_error"):
            scenario.run(new_request())

    def test_missing_tenant_root_file_is_rejected(self):
        scenario = ProcessScenario.create()
        (scenario.tenant_path() / "SOUL.md").unlink()

        with self.assertRaisesRegex(ValueError, "tenant_integrity_error"):
            scenario.run(new_request())

    def test_extra_tenant_root_file_is_rejected(self):
        scenario = ProcessScenario.create()
        (scenario.tenant_path() / "EXTRA.txt").write_text("extra\n", encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "tenant_integrity_error"):
            scenario.run(new_request())

    def test_hidden_tenant_root_file_is_rejected(self):
        scenario = ProcessScenario.create()
        (scenario.tenant_path() / ".hidden").write_text("hidden\n", encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "tenant_integrity_error"):
            scenario.run(new_request())

    def test_tenant_root_directory_is_rejected(self):
        scenario = ProcessScenario.create()
        (scenario.tenant_path() / "EXTRA_DIR").mkdir()

        with self.assertRaisesRegex(ValueError, "tenant_integrity_error"):
            scenario.run(new_request())

    def test_tenant_root_symlink_file_is_rejected(self):
        scenario = ProcessScenario.create()
        (scenario.tenant_path() / "SOUL.md").unlink()
        (scenario.tenant_path() / "SOUL.md").symlink_to("AGENTS.md")

        with self.assertRaisesRegex(ValueError, "tenant_integrity_error"):
            scenario.run(new_request())

    def test_invalid_installation_fingerprint_is_rejected(self):
        scenario = ProcessScenario.create()
        receipt_path = scenario.tenant_path() / "INSTALL_RECEIPT.json"
        receipt = read_json(receipt_path)
        receipt["fingerprint"]["PLAYBOOK.json"] = "0" * 64
        write_json(receipt_path, receipt)

        with self.assertRaisesRegex(ValueError, "tenant_integrity_error"):
            scenario.run(new_request())

    def test_mutated_receipt_is_rejected(self):
        scenario = ProcessScenario.create()
        receipt_path = scenario.tenant_path() / "INSTALL_RECEIPT.json"
        receipt = read_json(receipt_path)
        receipt["runtime_root"] = str(scenario.base / "other-runtime")
        write_json(receipt_path, receipt)

        with self.assertRaisesRegex(ValueError, "tenant_integrity_error"):
            scenario.run(new_request())

    def test_no_network_calls_are_made(self):
        scenario = ProcessScenario.create()
        with mock.patch.object(socket, "socket", side_effect=AssertionError("network")):
            scenario.run(new_request())

        self.assertEqual(scenario.state()["status"], "awaiting_approval")

    def test_same_fresh_input_creates_identical_hashes(self):
        one = ProcessScenario.create()
        two = ProcessScenario.create()
        event = new_request()

        one.run(event)
        two.run(event)

        self.assertEqual(
            process_file_hashes(one.base / one.workspace),
            process_file_hashes(two.base / two.workspace),
        )

    def test_audit_seq_is_deterministic_and_uses_event_time(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        scenario.run(
            base_event(
                "evt-0002",
                "owner_approved",
                {"approval_id": "approval-lead-0001-001"},
            )
        )

        audit = scenario.audit_lines()
        self.assertEqual([entry["seq"] for entry in audit], [1, 2])
        self.assertEqual(audit[0]["occurred_at"], "2026-06-23T00:00:00Z")
        self.assertNotIn("created_at", audit[0])

    def test_provider_is_deterministic(self):
        provider = DeterministicSandboxProvider()
        request = {"lead_id": "lead-0001", "revision": 1, "brief": {"fields": {}}}

        self.assertEqual(provider.draft_proposal(request), provider.draft_proposal(request))
        self.assertEqual(
            provider.brief_question("budget", {"lead_id": "lead-0001"}),
            provider.brief_question("budget", {"lead_id": "lead-0001"}),
        )


if __name__ == "__main__":
    unittest.main()
