import unittest


class DecisionIdentityTests(unittest.TestCase):
    def test_confirmation_scoped_event_identity_is_deterministic(self):
        from hermesops.decision_identity import (
            canonical_confirmation_path,
            canonical_event_id,
            canonical_event_path,
            confirmation_id_from_payload,
        )

        payload = {
            "preview_id": "shadow-preview-demo-service-lead-0001-r3-abcdef0123456789",
            "source_snapshot_sha256": "a" * 64,
            "process_revision": 3,
            "option_id": "b" * 24,
            "label": "Trigger follow-up due",
            "resulting_event_type": "followup_due",
            "tenant_id": "demo-service",
            "lead_id": "lead-0001",
            "requires_approval_id": False,
            "approval_id": "",
            "decision_id": "lead-0001-trigger-followup-due",
            "occurred_at": "2026-06-23T00:03:00Z",
        }

        first = confirmation_id_from_payload(payload)
        second = confirmation_id_from_payload(dict(reversed(list(payload.items()))))

        self.assertEqual(first, second)
        self.assertRegex(first, r"^confirm-[0-9a-f]{16}$")
        self.assertEqual(canonical_event_id(first), f"owner-{first}")
        self.assertNotEqual(canonical_event_id(first), f"owner-{payload['decision_id']}")
        self.assertEqual(canonical_confirmation_path(first), f"runtime/shadow-confirmations/{first}.json")
        self.assertEqual(canonical_event_path(first), f"runtime/shadow-events/owner-{first}.json")

    def test_confirmation_changes_when_preview_snapshot_revision_or_option_changes(self):
        from hermesops.decision_identity import confirmation_id_from_payload

        payload = {
            "preview_id": "shadow-preview-demo-service-lead-0001-r3-abcdef0123456789",
            "source_snapshot_sha256": "a" * 64,
            "process_revision": 3,
            "option_id": "b" * 24,
            "label": "Trigger follow-up due",
            "resulting_event_type": "followup_due",
            "tenant_id": "demo-service",
            "lead_id": "lead-0001",
            "requires_approval_id": False,
            "approval_id": "",
            "decision_id": "lead-0001-trigger-followup-due",
            "occurred_at": "2026-06-23T00:03:00Z",
        }
        baseline = confirmation_id_from_payload(payload)

        for key, value in {
            "preview_id": "shadow-preview-demo-service-lead-0001-r4-abcdef0123456789",
            "source_snapshot_sha256": "c" * 64,
            "process_revision": 4,
            "option_id": "d" * 24,
        }.items():
            with self.subTest(key=key):
                changed = dict(payload)
                changed[key] = value
                self.assertNotEqual(baseline, confirmation_id_from_payload(changed))


if __name__ == "__main__":
    unittest.main()
