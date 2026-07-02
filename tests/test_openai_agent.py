import json
import unittest


OPENAI_KEY = "sk-FAKESYNTHETICKEYAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
TELEGRAM_TOKEN = "123456789:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"


class OpenAIAgentTests(unittest.TestCase):
    def test_generate_lead_ticket_uses_strict_json_schema_payload(self):
        from hermesops.openai_agent import generate_lead_ticket

        calls = []

        def fake_transport(url, body, headers, timeout):
            calls.append((url, body, headers, timeout))
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "client_name": "Dmitry",
                                    "contact": "@dmitry",
                                    "intent": "Нужна интеграция",
                                    "priority": "High",
                                    "summary": "Клиент просит внедрить OpenAI в Telegram pipeline.",
                                }
                            )
                        }
                    }
                ]
            }

        ticket = generate_lead_ticket(
            [{"role": "user", "content": "Я Дмитрий, нужен OpenAI бот, срочно. @dmitry"}],
            config={"api_key": OPENAI_KEY},
            transport=fake_transport,
            timeout=6.0,
        )

        self.assertEqual(ticket["priority"], "High")
        self.assertEqual(len(calls), 1)
        url, body, headers, timeout = calls[0]
        self.assertEqual(url, "https://api.openai.com/v1/chat/completions")
        self.assertEqual(headers["Authorization"], f"Bearer {OPENAI_KEY}")
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(timeout, 6.0)
        self.assertEqual(body["response_format"]["type"], "json_schema")
        self.assertTrue(body["response_format"]["json_schema"]["strict"])
        self.assertEqual(body["response_format"]["json_schema"]["name"], "lead_ticket_schema")
        self.assertFalse(body["response_format"]["json_schema"]["schema"]["additionalProperties"])
        self.assertEqual(body["messages"][0]["role"], "system")
        self.assertEqual(body["messages"][1]["role"], "user")

    def test_generate_lead_ticket_fails_closed_on_invalid_model_content(self):
        from hermesops.openai_agent import generate_lead_ticket

        def fake_transport(url, body, headers, timeout):
            return {"choices": [{"message": {"content": "not json"}}]}

        with self.assertRaisesRegex(ValueError, "openai_structured_output_invalid_json"):
            generate_lead_ticket(
                [{"role": "user", "content": "hello"}],
                config={"api_key": OPENAI_KEY},
                transport=fake_transport,
            )

    def test_generate_lead_ticket_rejects_missing_required_ticket_fields(self):
        from hermesops.openai_agent import generate_lead_ticket

        def fake_transport(url, body, headers, timeout):
            return {"choices": [{"message": {"content": json.dumps({"client_name": "Dmitry"})}}]}

        with self.assertRaisesRegex(ValueError, "openai_lead_ticket_field_required"):
            generate_lead_ticket(
                [{"role": "user", "content": "hello"}],
                config={"api_key": OPENAI_KEY},
                transport=fake_transport,
            )

    def test_openai_config_from_env_requires_api_key_without_leaking_value(self):
        from hermesops.openai_agent import openai_config_from_env

        with self.assertRaisesRegex(ValueError, "OPENAI_API_KEY is required"):
            openai_config_from_env({})

        self.assertEqual(openai_config_from_env({"OPENAI_API_KEY": OPENAI_KEY}), {"api_key": OPENAI_KEY})

    def test_lead_processing_pipeline_sends_plain_telegram_message(self):
        from hermesops.openai_agent import run_lead_processing_pipeline

        openai_calls = []
        telegram_calls = []

        def fake_openai_transport(url, body, headers, timeout):
            openai_calls.append((url, body, headers, timeout))
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "client_name": "Dmitry",
                                    "contact": "@dmitry",
                                    "intent": "Внедрить OpenAI",
                                    "priority": "Medium",
                                    "summary": "Нужно добавить структурированное извлечение заявки.",
                                }
                            )
                        }
                    }
                ]
            }

        def fake_telegram_transport(url, body, headers, timeout):
            telegram_calls.append((url, body, headers, timeout))
            return {"ok": True, "result": {"message_id": 100}}

        result = run_lead_processing_pipeline(
            [{"role": "user", "content": "Дмитрий @dmitry, нужна заявка через OpenAI"}],
            target_chat_id=420001,
            openai_config={"api_key": OPENAI_KEY},
            telegram_config={"bot_token": TELEGRAM_TOKEN},
            openai_transport=fake_openai_transport,
            telegram_transport=fake_telegram_transport,
            timeout=4.0,
        )

        self.assertEqual(result["message"], "lead_ticket_sent")
        self.assertEqual(result["ticket"]["intent"], "Внедрить OpenAI")
        self.assertEqual(len(openai_calls), 1)
        self.assertEqual(len(telegram_calls), 1)
        telegram_url, telegram_body, telegram_headers, telegram_timeout = telegram_calls[0]
        self.assertEqual(telegram_url, f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage")
        self.assertEqual(telegram_headers, {"Content-Type": "application/json"})
        self.assertEqual(telegram_timeout, 4.0)
        self.assertEqual(telegram_body["chat_id"], 420001)
        self.assertIn("Заявка: Внедрить OpenAI", telegram_body["text"])
        self.assertIn("Приоритет: Medium", telegram_body["text"])
        self.assertIn("Суть обращения: Нужно добавить структурированное извлечение заявки.", telegram_body["text"])


if __name__ == "__main__":
    unittest.main()
