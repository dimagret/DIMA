import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL = REPO_ROOT / "integrations/hermes/hermesops-shadow/SKILL.md"


class ShadowSkillTests(unittest.TestCase):
    def test_skill_source_exists_and_contains_required_commands(self):
        text = SKILL.read_text(encoding="utf-8")

        self.assertIn("shadow-preview", text)
        self.assertIn("owner-select", text)
        self.assertIn("owner-confirm", text)
        self.assertIn("process-run", text)
        self.assertIn("select <option_id>", text.lower())
        self.assertIn("confirm <confirmation_id>", text.lower())
        self.assertIn("apply <event_id>", text.lower())
        self.assertIn("runtime/", text)

    def test_skill_source_contains_only_sandbox_workflow(self):
        text = SKILL.read_text(encoding="utf-8").lower()

        self.assertIn("do not execute action_plan", text)
        self.assertIn("do not send messages to clients", text)
        self.assertIn("do not install", text)
        self.assertIn("codex", text)
        self.assertIn("do not use claude", text)
        self.assertIn("select does not create an event", text)
        self.assertIn("confirm does not call `process-run`", text)
        self.assertIn("apply requires the separate owner command", text)
        self.assertIn("confirmation_id", text)
        self.assertIn("event_id", text)
        self.assertIn("runtime/shadow-confirmations/<confirmation_id>.json", text)
        self.assertIn("runtime/shadow-events/<event_id>.json", text)
        self.assertIn("do not build identity from lead_id + option", text)

    def test_skill_source_excludes_forbidden_operations(self):
        text = SKILL.read_text(encoding="utf-8").lower()
        forbidden = [
            "sudo",
            "rm -rf",
            "curl",
            "wget",
            "ssh",
            "git push",
            "hermes gateway",
            "~/.hermes",
            "telegram api",
            "sendmessage",
            "network call",
            "commit",
            "git ",
            "merge",
            "deploy",
        ]

        for token in forbidden:
            with self.subTest(token=token):
                self.assertNotIn(token, text)
