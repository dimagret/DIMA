import json
import shutil
import tempfile
import unittest
from pathlib import Path

from hermesops.process_io import repository_cwd


REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE = REPO_ROOT / "tests/fixtures/telegram/message_update.json"
TOKEN = "123456789:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
WEBHOOK_SECRET = "synthetic-webhook-secret"


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class TelegramAdapterTests(unittest.TestCase):
    def test_send_message_payload_excludes_token_secret_and_full_bot_url(self):
        from hermesops.telegram_adapter import build_send_message_payload, telegram_api_path

        config = {"bot_token": TOKEN, "webhook_secret": WEBHOOK_SECRET}

        payload = build_send_message_payload(420001, "Shadow preview recorded", reply_to_message_id=77)
        api_path = telegram_api_path("sendMessage", config)
        serialized_payload = json.dumps(payload, sort_keys=True)

        self.assertEqual(api_path, "/bot[REDACTED_TELEGRAM_TOKEN]/sendMessage")
        self.assertEqual(
            payload,
            {
                "method": "sendMessage",
                "body": {
                    "chat_id": 420001,
                    "reply_to_message_id": 77,
                    "text": "Shadow preview recorded",
                },
            },
        )
        self.assertNotIn(TOKEN, serialized_payload)
        self.assertNotIn(WEBHOOK_SECRET, serialized_payload)
        self.assertNotIn(f"/bot{TOKEN}/", api_path)

    def test_sanitizer_redacts_telegram_token_full_url_and_webhook_secret(self):
        from hermesops.telegram_adapter import sanitize_telegram_log_value

        raw = {
            "token": TOKEN,
            "url": f"https://api.telegram.org/bot{TOKEN}/sendMessage",
            "webhook_secret": WEBHOOK_SECRET,
        }

        sanitized = sanitize_telegram_log_value(raw)
        serialized = json.dumps(sanitized, sort_keys=True)

        self.assertNotIn(TOKEN, serialized)
        self.assertNotIn(WEBHOOK_SECRET, serialized)
        self.assertNotIn("/bot123456789:", serialized)
        self.assertIn("[REDACTED_TELEGRAM_TOKEN]", serialized)
        self.assertIn("[REDACTED_TELEGRAM_SECRET]", serialized)

    def test_fixture_update_writes_runtime_update_payload_and_sanitized_audit(self):
        from hermesops.telegram_adapter import handle_telegram_update

        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            (base / ".git").mkdir()
            (base / "runtime").mkdir()
            update = read_json(FIXTURE)

            with repository_cwd(base):
                result = handle_telegram_update(
                    update,
                    config={"bot_token": TOKEN, "webhook_secret": WEBHOOK_SECRET},
                    received_at="2026-07-02T13:00:00Z",
                )

            self.assertEqual(result["message"], "telegram_update_recorded")
            self.assertEqual(result["update_path"], "runtime/telegram/updates/update-1000001.json")
            self.assertEqual(result["payload_paths"], ["runtime/telegram/payloads/update-1000001-sendMessage.json"])
            self.assertEqual(result["audit_path"], "runtime/telegram/audit/TELEGRAM_AUDIT.jsonl")

            persisted_update = read_json(base / result["update_path"])
            persisted_payload = read_json(base / result["payload_paths"][0])
            audit_text = (base / result["audit_path"]).read_text(encoding="utf-8")

            self.assertEqual(persisted_update["update_id"], 1000001)
            self.assertEqual(persisted_payload["method"], "sendMessage")
            self.assertEqual(persisted_payload["body"]["chat_id"], 420001)
            self.assertIn("SHADOW ONLY - NOT EXECUTED", persisted_payload["body"]["text"])
            self.assertNotIn(TOKEN, audit_text)
            self.assertNotIn(WEBHOOK_SECRET, audit_text)
            self.assertNotIn("/bot123456789:", audit_text)

    def test_join_request_updates_are_deferred_until_business_scenario_exists(self):
        from hermesops.telegram_adapter import handle_telegram_update

        update = {
            "update_id": 1000002,
            "chat_join_request": {
                "chat": {"id": -1001, "type": "supergroup"},
                "from": {"id": 900001, "is_bot": False, "first_name": "Example"},
            },
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            (base / ".git").mkdir()
            (base / "runtime").mkdir()
            with repository_cwd(base):
                with self.assertRaisesRegex(ValueError, "telegram_join_request_updates_deferred"):
                    handle_telegram_update(update, config={"bot_token": TOKEN})

            self.assertFalse((base / "runtime/telegram").exists())

    def test_runtime_telegram_is_gitignored_and_has_no_committed_files(self):
        gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")

        self.assertIn("runtime/telegram/", gitignore.splitlines())
        self.assertFalse((REPO_ROOT / "runtime/telegram").exists())

    def tearDown(self):
        temp_root = Path(tempfile.gettempdir())
        for candidate in temp_root.glob("tmp*"):
            if (candidate / ".git").exists() and (candidate / "runtime").exists():
                shutil.rmtree(candidate, ignore_errors=True)
