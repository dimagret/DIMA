import json
import re
import subprocess
import unittest
from hashlib import sha256
from pathlib import Path
from typing import Any

from hermesops.process_engine import SAFE_ID_RE, validate_event
from hermesops.security import reject_forbidden_keys, validate_tenant_id
from hermesops.validation import validate_business_profile, validate_playbook


REPO_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_TASK_008_SHA256 = "22668abd6327c95a7d63780777287cc0e47ac181d695a88aa8ca0e24c2f4570b"
TEMPLATE_PATHS = [
    REPO_ROOT / "pilot-templates/BUSINESS_INPUT.example.json",
    REPO_ROOT / "pilot-templates/PLAYBOOK_INPUT.example.json",
    REPO_ROOT / "pilot-templates/BASELINE.example.json",
    REPO_ROOT / "pilot-templates/CASE.example.json",
    REPO_ROOT / "pilot-templates/DATA_ATTESTATION.example.json",
]
DOC_PATHS = [
    REPO_ROOT / "docs/PILOT_RUNBOOK.md",
    REPO_ROOT / "docs/PILOT_DATA_POLICY.md",
    REPO_ROOT / "docs/PILOT_SCORECARD.md",
    REPO_ROOT / "docs/adr/ADR-009-first-real-shadow-pilot.md",
]
ATTESTATION_FIELDS = {
    "pilot_id",
    "prepared_by",
    "contains_real_names",
    "contains_real_phone_numbers",
    "contains_real_emails",
    "contains_client_secrets",
    "contains_api_keys",
    "contains_contracts",
    "contains_confidential_prices",
    "anonymization_method",
    "owner_confirmed",
    "notes",
}
ATTESTATION_BOOLEAN_FIELDS = {
    "contains_real_names",
    "contains_real_phone_numbers",
    "contains_real_emails",
    "contains_client_secrets",
    "contains_api_keys",
    "contains_contracts",
    "contains_confidential_prices",
    "owner_confirmed",
}
ATTESTATION_STRING_FIELDS = {
    "pilot_id",
    "prepared_by",
    "anonymization_method",
    "notes",
}
APPROVED_OWNER_STEPS = {
    "approve",
    "reject_needs_changes",
    "reject_not_a_fit",
    "mark_client_declined",
    "trigger_followup_due",
}


def read_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise AssertionError(f"JSON root must be object: {path}")
    return data


def walk(value: Any):
    yield value
    if isinstance(value, dict):
        for key, nested in value.items():
            yield key
            yield from walk(nested)
    elif isinstance(value, list):
        for nested in value:
            yield from walk(nested)


def assert_no_absolute_paths(testcase: unittest.TestCase, value: Any) -> None:
    for item in walk(value):
        if isinstance(item, str):
            testcase.assertFalse(item.startswith("/"), item)
            testcase.assertNotRegex(item, r"^[A-Za-z]:[\\/]")
            testcase.assertNotIn("~/", item)


def assert_no_real_domains_or_pii(testcase: unittest.TestCase, value: Any) -> None:
    for item in walk(value):
        if isinstance(item, str):
            emails = re.findall(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+)", item)
            for domain in emails:
                testcase.assertEqual(domain, "example.test")
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", item):
                testcase.assertNotRegex(item, r"\+?\d[\d(). -]{7,}\d")
            testcase.assertNotIn("Dmitry", item)
            testcase.assertNotIn("Demo Service", item)


def assert_attestation_strings_have_no_secret_values(testcase: unittest.TestCase, attestation: dict[str, Any]) -> None:
    secret_value_re = re.compile(r"(sk-|ghp_|xox[baprs]-|-----BEGIN|bearer\s+[A-Za-z0-9._-]+)", re.IGNORECASE)
    for field in ATTESTATION_STRING_FIELDS:
        value = attestation[field]
        testcase.assertIsInstance(value, str)
        testcase.assertNotRegex(value, secret_value_re)


class PilotTemplatesTests(unittest.TestCase):
    def test_current_task_md_declares_task_010c(self):
        task = (REPO_ROOT / "TASK.md").read_text(encoding="utf-8")

        self.assertIn("# TASK-010C", task)
        self.assertIn("Telegram Bot API 10.1 Join Request Query Contract Correction", task)
        self.assertIn("Actual Result", task)
        self.assertIn("implementation commit: not approved", task)

    def test_historical_task_008_archive_has_expected_sha256(self):
        digest = sha256((REPO_ROOT / "docs/tasks/TASK-008.md").read_bytes()).hexdigest()

        self.assertEqual(digest, EXPECTED_TASK_008_SHA256)

    def test_all_pilot_templates_are_json_objects(self):
        for path in TEMPLATE_PATHS:
            with self.subTest(path=path):
                self.assertIsInstance(read_json(path), dict)

    def test_business_input_template_passes_production_validator(self):
        business = read_json(REPO_ROOT / "pilot-templates/BUSINESS_INPUT.example.json")

        self.assertEqual(validate_business_profile(business), business)

    def test_playbook_input_template_passes_production_validator(self):
        playbook = read_json(REPO_ROOT / "pilot-templates/PLAYBOOK_INPUT.example.json")

        self.assertEqual(validate_playbook(playbook), playbook)

    def test_case_event_sequence_passes_task_004_event_validation(self):
        case = read_json(REPO_ROOT / "pilot-templates/CASE.example.json")

        self.assertIsInstance(case["event_sequence"], list)
        self.assertGreater(len(case["event_sequence"]), 0)
        for event in case["event_sequence"]:
            with self.subTest(event_id=event.get("event_id")):
                self.assertEqual(validate_event(event), event)

    def test_case_events_include_full_identity_contract(self):
        case = read_json(REPO_ROOT / "pilot-templates/CASE.example.json")

        for event in case["event_sequence"]:
            with self.subTest(event_id=event.get("event_id")):
                self.assertEqual(
                    set(event),
                    {
                        "schema_version",
                        "event_id",
                        "event_type",
                        "occurred_at",
                        "source",
                        "tenant_id",
                        "lead_id",
                        "payload",
                    },
                )
                self.assertEqual(event["schema_version"], 1)
                self.assertEqual(event["source"], "sandbox")
                self.assertEqual(event["tenant_id"], case["tenant_id"])
                self.assertEqual(event["lead_id"], case["lead_id"])

    def test_templates_do_not_contain_absolute_paths(self):
        for path in TEMPLATE_PATHS:
            with self.subTest(path=path):
                assert_no_absolute_paths(self, read_json(path))

    def test_templates_do_not_contain_real_domains_or_pii(self):
        for path in TEMPLATE_PATHS:
            with self.subTest(path=path):
                assert_no_real_domains_or_pii(self, read_json(path))

    def test_template_emails_use_example_test_domain(self):
        seen_email = False
        for path in TEMPLATE_PATHS:
            for item in walk(read_json(path)):
                if isinstance(item, str) and "@" in item:
                    seen_email = True
                    self.assertRegex(item, r"^[A-Za-z0-9._%+-]+@example\.test$")
        self.assertTrue(seen_email, "expected at least one synthetic email")

    def test_synthetic_identifiers_match_existing_rules(self):
        business = read_json(REPO_ROOT / "pilot-templates/BUSINESS_INPUT.example.json")
        case = read_json(REPO_ROOT / "pilot-templates/CASE.example.json")

        validate_tenant_id(business["tenant_id"])
        validate_tenant_id(case["tenant_id"])
        self.assertRegex(case["case_id"], SAFE_ID_RE)
        self.assertRegex(case["lead_id"], SAFE_ID_RE)
        for event in case["event_sequence"]:
            self.assertRegex(event["event_id"], SAFE_ID_RE)

    def test_case_owner_steps_are_semantic_only(self):
        case = read_json(REPO_ROOT / "pilot-templates/CASE.example.json")

        self.assertIsInstance(case["required_owner_steps"], list)
        self.assertGreater(len(case["required_owner_steps"]), 0)
        for step in case["required_owner_steps"]:
            self.assertIn(step, APPROVED_OWNER_STEPS)
        forbidden = json.dumps(case, sort_keys=True)
        self.assertNotIn("option_id", forbidden)
        self.assertNotIn("confirmation_id", forbidden)
        self.assertNotIn("owner_event_id", forbidden)

    def test_data_attestation_has_exact_schema(self):
        attestation = read_json(REPO_ROOT / "pilot-templates/DATA_ATTESTATION.example.json")

        self.assertEqual(set(attestation), ATTESTATION_FIELDS)

    def test_data_attestation_contains_flags_are_boolean(self):
        attestation = read_json(REPO_ROOT / "pilot-templates/DATA_ATTESTATION.example.json")

        for field in ATTESTATION_BOOLEAN_FIELDS:
            with self.subTest(field=field):
                self.assertIs(type(attestation[field]), bool)

    def test_data_attestation_owner_confirmed_defaults_false(self):
        attestation = read_json(REPO_ROOT / "pilot-templates/DATA_ATTESTATION.example.json")

        self.assertIs(attestation["owner_confirmed"], False)

    def test_data_attestation_strings_do_not_contain_secret_values(self):
        attestation = read_json(REPO_ROOT / "pilot-templates/DATA_ATTESTATION.example.json")

        assert_attestation_strings_have_no_secret_values(self, attestation)

    def test_templates_do_not_contain_forbidden_secret_like_keys_except_attestation_flags(self):
        for path in TEMPLATE_PATHS:
            data = read_json(path)
            with self.subTest(path=path):
                if path.name == "DATA_ATTESTATION.example.json":
                    non_boolean_contract = {key: data[key] for key in ATTESTATION_STRING_FIELDS}
                    reject_forbidden_keys(non_boolean_contract)
                else:
                    reject_forbidden_keys(data)

    def test_runtime_pilots_is_gitignored_and_has_no_committed_files(self):
        gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("runtime/pilots/", gitignore.splitlines())

        result = subprocess.run(
            ["git", "ls-files", "runtime/pilots"],
            cwd=REPO_ROOT,
            check=True,
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.stdout, "")
        self.assertFalse((REPO_ROOT / "runtime/pilots").exists())

    def test_documentation_contains_go_contracts_and_manual_commercial_evidence(self):
        docs = "\n".join(path.read_text(encoding="utf-8") for path in DOC_PATHS)

        for phrase in ("Technical GO", "Operational GO", "Commercial GO"):
            self.assertIn(phrase, docs)
        self.assertIn("manual evidence", docs)
        self.assertIn("Commercial GO is not computed by code", docs)

    def test_documentation_forbids_pilot_side_effects_and_automatic_bug_fixes(self):
        docs = "\n".join(path.read_text(encoding="utf-8") for path in DOC_PATHS)

        self.assertIn("no automatic bug fixes during the pilot", docs)
        self.assertIn("client sends are forbidden", docs)
        self.assertIn("ACTION_PLAN execution is forbidden", docs)
        self.assertIn("production is forbidden", docs)


if __name__ == "__main__":
    unittest.main()
