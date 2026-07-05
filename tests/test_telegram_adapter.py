import json
import shutil
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from hermesops.process_io import repository_cwd


REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE = REPO_ROOT / "tests/fixtures/telegram/message_update.json"
JOIN_REQUEST_FIXTURE = REPO_ROOT / "tests/fixtures/telegram/chat_join_request_update.json"
TOKEN = "123456789:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
WEBHOOK_SECRET = "synthetic-webhook-secret"
JOIN_QUERY_ID = "AAEAAQ_FAKE_JOIN_QUERY_ID_1000003"


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class TelegramAdapterTests(unittest.TestCase):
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

    def test_shadow_command_writes_send_message_payload(self):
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
            self.assertEqual(
                persisted_payload["body"],
                {
                    "chat_id": 420001,
                    "reply_to_message_id": 77,
                    "text": "SHADOW ONLY - NOT EXECUTED. Telegram update recorded for HermesOps runtime adapter.",
                },
            )
            self.assertNotIn(TOKEN, audit_text)
            self.assertNotIn(WEBHOOK_SECRET, audit_text)
            self.assertNotIn("/bot123456789:", audit_text)
            self.assertIn("/bot[REDACTED_TELEGRAM_TOKEN]/sendMessage", audit_text)

    def test_test_table_message_writes_send_message_payload(self):
        from hermesops.telegram_adapter import handle_telegram_update

        table_text = "| field | value |\n| --- | --- |\n| status | shadow |"
        update = {
            "update_id": 1000004,
            "message": {
                "message_id": 78,
                "chat": {"id": 420001, "type": "private"},
                "from": {"id": 900001, "is_bot": False, "first_name": "Example"},
                "date": 1782997300,
                "text": table_text,
            },
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            (base / ".git").mkdir()
            (base / "runtime").mkdir()

            with repository_cwd(base):
                result = handle_telegram_update(update, config={"bot_token": TOKEN})

            self.assertEqual(result["payload_paths"], ["runtime/telegram/payloads/update-1000004-sendMessage.json"])
            persisted_payload = read_json(base / result["payload_paths"][0])

            self.assertEqual(persisted_payload["method"], "sendMessage")
            self.assertEqual(
                persisted_payload["body"],
                {
                    "chat_id": 420001,
                    "reply_to_message_id": 78,
                    "text": table_text,
                },
            )

    def test_unrecognized_message_update_writes_no_outbound_payload(self):
        from hermesops.telegram_adapter import handle_telegram_update

        update = {
            "update_id": 1000005,
            "message": {
                "message_id": 79,
                "chat": {"id": 420001, "type": "private"},
                "from": {"id": 900001, "is_bot": False, "first_name": "Example"},
                "date": 1782997400,
                "text": "hello",
            },
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            (base / ".git").mkdir()
            (base / "runtime").mkdir()

            with repository_cwd(base):
                result = handle_telegram_update(update, config={"bot_token": TOKEN})

            self.assertEqual(result["payload_paths"], [])
            audit_text = (base / result["audit_path"]).read_text(encoding="utf-8")
            self.assertNotIn("sendMessage", audit_text)

    def test_join_request_query_writes_runtime_payload_and_sanitized_audit(self):
        from hermesops.telegram_adapter import handle_telegram_update

        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            (base / ".git").mkdir()
            (base / "runtime").mkdir()
            update = read_json(JOIN_REQUEST_FIXTURE)

            with repository_cwd(base):
                result = handle_telegram_update(
                    update,
                    config={"bot_token": TOKEN, "webhook_secret": WEBHOOK_SECRET},
                    received_at="2026-07-02T14:00:00Z",
                )

            self.assertEqual(result["message"], "telegram_update_recorded")
            self.assertEqual(result["update_path"], "runtime/telegram/updates/update-1000003.json")
            self.assertEqual(
                result["payload_paths"],
                ["runtime/telegram/payloads/update-1000003-answerChatJoinRequestQuery.json"],
            )

            persisted_payload = read_json(base / result["payload_paths"][0])
            audit_text = (base / result["audit_path"]).read_text(encoding="utf-8")

            self.assertEqual(persisted_payload["method"], "answerChatJoinRequestQuery")
            self.assertEqual(
                persisted_payload["body"],
                {
                    "chat_join_request_query_id": JOIN_QUERY_ID,
                    "result": "queue",
                },
            )
            self.assertNotIn(TOKEN, audit_text)
            self.assertNotIn(WEBHOOK_SECRET, audit_text)
            self.assertNotIn(JOIN_QUERY_ID, audit_text)
            self.assertIn("[REDACTED_TELEGRAM_JOIN_QUERY_ID]", audit_text)
            self.assertIn("/bot[REDACTED_TELEGRAM_TOKEN]/answerChatJoinRequestQuery", audit_text)

    def test_join_request_without_query_id_fails_closed(self):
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
                with self.assertRaisesRegex(ValueError, "telegram_join_request_query_id_required"):
                    handle_telegram_update(update, config={"bot_token": TOKEN})

            self.assertFalse((base / "runtime/telegram").exists())

    def test_live_client_uses_injected_transport_for_answer_join_request_query(self):
        from hermesops.telegram_adapter import call_telegram_bot_api

        calls = []

        def fake_transport(url, body, headers, timeout):
            calls.append((url, body, headers, timeout))
            return {"ok": True, "result": True}

        response = call_telegram_bot_api(
            "answerChatJoinRequestQuery",
            {"chat_join_request_query_id": JOIN_QUERY_ID, "result": "queue"},
            config={"bot_token": TOKEN},
            transport=fake_transport,
            timeout=7.5,
        )

        self.assertEqual(response, {"ok": True, "result": True})
        self.assertEqual(
            calls,
            [
                (
                    f"https://api.telegram.org/bot{TOKEN}/answerChatJoinRequestQuery",
                    {"chat_join_request_query_id": JOIN_QUERY_ID, "result": "queue"},
                    {"Content-Type": "application/json"},
                    7.5,
                )
            ],
        )

    def test_latest_supported_bot_api_version_is_10_1(self):
        import hermesops.telegram_adapter as telegram_adapter

        self.assertEqual(telegram_adapter.TELEGRAM_BOT_API_VERSION, "10.1")

    def test_rich_message_payload_uses_bot_api_10_1_shape(self):
        from hermesops.telegram_adapter import build_rich_message_payload

        html = "<h3>Источник дня</h3><ul><li>Action: проверить заявки</li></ul>"

        payload = build_rich_message_payload(420001, html=html, reply_to_message_id=77)

        self.assertEqual(
            payload,
            {
                "method": "sendRichMessage",
                "body": {
                    "chat_id": 420001,
                    "rich_message": {
                        "html": html,
                    },
                    "reply_parameters": {
                        "message_id": 77,
                    },
                },
            },
        )

    def test_rich_message_payload_requires_exactly_one_markup_source(self):
        from hermesops.telegram_adapter import build_rich_message_payload

        with self.assertRaisesRegex(ValueError, "telegram_rich_message_source_invalid"):
            build_rich_message_payload(420001)

        with self.assertRaisesRegex(ValueError, "telegram_rich_message_source_invalid"):
            build_rich_message_payload(420001, html="<p>one</p>", markdown="**one**")

    def test_rich_message_payload_rejects_invalid_chat_id(self):
        from hermesops.telegram_adapter import build_rich_message_payload

        with self.assertRaisesRegex(ValueError, "telegram_chat_id_required"):
            build_rich_message_payload(True, html="<p>one</p>")

    def test_rich_message_payload_rejects_invalid_optional_fields(self):
        from hermesops.telegram_adapter import build_rich_message_payload

        with self.assertRaisesRegex(ValueError, "telegram_rich_message_is_rtl_invalid"):
            build_rich_message_payload(420001, html="<p>one</p>", is_rtl="yes")

        with self.assertRaisesRegex(ValueError, "telegram_rich_message_skip_entity_detection_invalid"):
            build_rich_message_payload(420001, html="<p>one</p>", skip_entity_detection="yes")

        with self.assertRaisesRegex(ValueError, "telegram_reply_to_message_id_invalid"):
            build_rich_message_payload(420001, html="<p>one</p>", reply_to_message_id=True)

    def test_answer_join_request_query_rejects_invalid_result(self):
        from hermesops.telegram_adapter import build_answer_join_request_query_payload

        with self.assertRaisesRegex(ValueError, "telegram_join_request_result_invalid"):
            build_answer_join_request_query_payload(JOIN_QUERY_ID, "maybe")

    def test_live_client_raises_on_failed_telegram_response(self):
        from hermesops.telegram_adapter import call_telegram_bot_api

        def fake_transport(url, body, headers, timeout):
            return {"ok": False, "description": "Bad Request: query is too old"}

        with self.assertRaisesRegex(ValueError, "telegram_api_response_not_ok"):
            call_telegram_bot_api(
                "answerChatJoinRequestQuery",
                {"chat_join_request_query_id": JOIN_QUERY_ID, "result": "queue"},
                config={"bot_token": TOKEN},
                transport=fake_transport,
            )

    def test_live_client_parses_http_error_json_response(self):
        from hermesops.telegram_adapter import call_telegram_bot_api

        error_body = b'{"ok":false,"description":"Bad Request: query is too old"}'
        http_error = HTTPError(
            f"https://api.telegram.org/bot{TOKEN}/answerChatJoinRequestQuery",
            400,
            "Bad Request",
            {},
            BytesIO(error_body),
        )

        with patch("hermesops.telegram_adapter.request.urlopen", side_effect=http_error):
            with self.assertRaisesRegex(ValueError, "telegram_api_response_not_ok"):
                call_telegram_bot_api(
                    "answerChatJoinRequestQuery",
                    {"chat_join_request_query_id": JOIN_QUERY_ID, "result": "queue"},
                    config={"bot_token": TOKEN},
                )

    def test_update_handling_does_not_call_live_transport(self):
        from hermesops.telegram_adapter import handle_telegram_update

        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            (base / ".git").mkdir()
            (base / "runtime").mkdir()
            update = read_json(JOIN_REQUEST_FIXTURE)

            with repository_cwd(base):
                result = handle_telegram_update(update, config={"bot_token": TOKEN})

        self.assertEqual(
            result["payload_paths"],
            ["runtime/telegram/payloads/update-1000003-answerChatJoinRequestQuery.json"],
        )

    def test_runtime_telegram_is_gitignored_and_has_no_committed_files(self):
        gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")

        self.assertIn("runtime/telegram/", gitignore.splitlines())
        self.assertFalse((REPO_ROOT / "runtime/telegram").exists())

    def tearDown(self):
        temp_root = Path(tempfile.gettempdir())
        for candidate in temp_root.glob("tmp*"):
            if (candidate / ".git").exists() and (candidate / "runtime").exists():
                shutil.rmtree(candidate, ignore_errors=True)
