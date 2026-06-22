import unittest

from hermesops.validation import validate_business_profile, validate_playbook


VALID_BUSINESS = {
    "tenant_id": "demo-service",
    "business_name": "Demo Service",
    "vertical": "home_services",
    "language": "ru",
    "timezone": "Europe/Moscow",
    "owner": {"name": "Dmitry", "role": "owner"},
    "services": [{"name": "Consultation", "description": "Initial service review"}],
    "business_hours": {"monday": "09:00-18:00"},
    "communication_style": {"tone": "direct", "language": "ru"},
    "prohibited_promises": ["guaranteed outcome"],
    "approval_policy": {"proposal": "owner_required"},
}

VALID_PLAYBOOK = {
    "id": "lead-to-proposal",
    "version": "0.1",
    "process_type": "lead_to_proposal",
    "stages": [
        "intake",
        "qualification",
        "brief",
        "proposal_draft",
        "approval",
        "followup",
        "completed",
        "lost",
    ],
    "required_fields": ["name", "contact", "service"],
    "agents": ["intake", "proposal"],
    "autonomy": {"proposal_draft": "draft_only"},
    "followup_policy": {"max_attempts": 3},
    "reporting_policy": {"cadence": "weekly"},
}


class ValidationTests(unittest.TestCase):
    def test_valid_business_profile_passes(self):
        self.assertEqual(validate_business_profile(VALID_BUSINESS), VALID_BUSINESS)

    def test_valid_playbook_passes(self):
        self.assertEqual(validate_playbook(VALID_PLAYBOOK), VALID_PLAYBOOK)

    def test_missing_required_business_field_is_rejected(self):
        business = dict(VALID_BUSINESS)
        del business["owner"]

        with self.assertRaisesRegex(ValueError, "owner"):
            validate_business_profile(business)

    def test_invalid_tenant_id_is_rejected(self):
        business = dict(VALID_BUSINESS)
        business["tenant_id"] = "Demo_Service"

        with self.assertRaisesRegex(ValueError, "tenant_id"):
            validate_business_profile(business)

    def test_business_profile_rejects_invalid_nested_structures(self):
        invalid_profiles = [
            ("owner", {"owner": "Dmitry"}),
            ("owner.name", {"owner": {"name": "", "role": "owner"}}),
            ("services", {"services": ["Consultation"]}),
            (
                "services.name",
                {"services": [{"name": "", "description": "Initial service review"}]},
            ),
            ("business_hours", {"business_hours": ["09:00-18:00"]}),
            ("communication_style", {"communication_style": {"tone": ""}}),
            ("approval_policy", {"approval_policy": []}),
        ]

        for expected, updates in invalid_profiles:
            with self.subTest(expected=expected):
                business = dict(VALID_BUSINESS)
                business.update(updates)

                with self.assertRaisesRegex(ValueError, expected):
                    validate_business_profile(business)

    def test_business_profile_rejects_empty_required_strings(self):
        for field in ("business_name", "vertical", "language", "timezone"):
            with self.subTest(field=field):
                business = dict(VALID_BUSINESS)
                business[field] = ""

                with self.assertRaisesRegex(ValueError, field):
                    validate_business_profile(business)

    def test_playbook_rejects_invalid_nested_structures(self):
        invalid_playbooks = [
            ("required_fields", {"required_fields": ["name", ""]}),
            ("agents", {"agents": ["intake", ""]}),
            ("autonomy", {"autonomy": []}),
            ("autonomy.proposal_draft", {"autonomy": {"proposal_draft": ""}}),
            ("followup_policy", {"followup_policy": []}),
            ("reporting_policy", {"reporting_policy": []}),
        ]

        for expected, updates in invalid_playbooks:
            with self.subTest(expected=expected):
                playbook = dict(VALID_PLAYBOOK)
                playbook.update(updates)

                with self.assertRaisesRegex(ValueError, expected):
                    validate_playbook(playbook)


if __name__ == "__main__":
    unittest.main()
