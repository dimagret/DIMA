# Telegram Bot API 10.1 Live Join Request Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Do not use subagent-driven development in this repository because `AGENTS.md` says Codex is the only coding and reviewing agent.

**Goal:** Add explicit real Telegram Bot API 10.1 `answerChatJoinRequestQuery` support for guarded join request queries.

**Architecture:** Keep the Telegram slice in `src/hermesops/telegram_adapter.py`. Generic fixture handling records join request updates and outbound payload fixtures, while a separate live-call function performs the real HTTPS request only when explicitly invoked. Tests use an injectable fake transport so verification never calls Telegram.

**Tech Stack:** Python standard library, `unittest`, existing `scripts/verify.sh`, existing runtime persistence helpers.

---

## File Structure

- Modify `src/hermesops/telegram_adapter.py`: add Bot API 10.1 payload builder, join request handling, live client, response validation, and sanitizer coverage for join request query ids.
- Modify `tests/test_telegram_adapter.py`: add failing tests first for join request persistence, join request fail-closed behavior, live client transport behavior, failed Telegram responses, and no implicit network calls.
- Add `tests/fixtures/telegram/chat_join_request_update.json`: synthetic Bot API 10.1 join request fixture with a fake `query_id`.
- Modify `TASK.md`: keep execution status and evidence current.

## Task 1: Join Request Payload And Runtime Recording

**Files:**
- Modify: `tests/test_telegram_adapter.py`
- Add: `tests/fixtures/telegram/chat_join_request_update.json`
- Modify: `src/hermesops/telegram_adapter.py`

- [ ] **Step 1: Write the failing fixture**

Create `tests/fixtures/telegram/chat_join_request_update.json`:

```json
{
  "update_id": 1000003,
  "chat_join_request": {
    "chat": {
      "id": -1001002003004,
      "title": "HermesOps Guarded Group",
      "type": "supergroup"
    },
    "from": {
      "id": 900001,
      "is_bot": false,
      "first_name": "Example"
    },
    "user_chat_id": 900001000002,
    "date": 1783000000,
    "query_id": "AAEAAQ_FAKE_JOIN_QUERY_ID_1000003"
  }
}
```

- [ ] **Step 2: Write the failing integration test**

Add to `tests/test_telegram_adapter.py`:

```python
JOIN_REQUEST_FIXTURE = REPO_ROOT / "tests/fixtures/telegram/chat_join_request_update.json"
JOIN_QUERY_ID = "AAEAAQ_FAKE_JOIN_QUERY_ID_1000003"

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
                "query_id": JOIN_QUERY_ID,
                "answer": True,
            },
        )
        self.assertNotIn(TOKEN, audit_text)
        self.assertNotIn(WEBHOOK_SECRET, audit_text)
        self.assertNotIn(JOIN_QUERY_ID, audit_text)
        self.assertIn("[REDACTED_TELEGRAM_JOIN_QUERY_ID]", audit_text)
        self.assertIn("/bot[REDACTED_TELEGRAM_TOKEN]/answerChatJoinRequestQuery", audit_text)
```

- [ ] **Step 3: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src python3 -m unittest tests.test_telegram_adapter.TelegramAdapterTests.test_join_request_query_writes_runtime_payload_and_sanitized_audit -v
```

Expected: FAIL because current code raises `telegram_join_request_updates_deferred`.

- [ ] **Step 4: Implement minimal payload and join request recording**

In `src/hermesops/telegram_adapter.py`, add:

```python
TELEGRAM_JOIN_QUERY_PLACEHOLDER = "[REDACTED_TELEGRAM_JOIN_QUERY_ID]"
_JOIN_QUERY_KEYS = frozenset({"query_id", "join_request_query_id"})

def build_answer_join_request_query_payload(query_id: str, answer: bool = True) -> dict[str, Any]:
    if not isinstance(query_id, str) or not query_id:
        raise ValueError("telegram_join_request_query_id_required")
    return {
        "method": "answerChatJoinRequestQuery",
        "body": {
            "query_id": query_id,
            "answer": answer,
        },
    }
```

Change `_sanitize` so keys in `_JOIN_QUERY_KEYS` return `TELEGRAM_JOIN_QUERY_PLACEHOLDER`.

Change `handle_telegram_update` to remove the deferred error and let `_payload_for_update` handle join request updates. Store sanitized outbound payloads in the audit record and compute `api_path` from each outbound method instead of hardcoding `sendMessage`.

Change `_payload_for_update`:

```python
    join_request = update.get("chat_join_request")
    if isinstance(join_request, dict):
        query_id = join_request.get("query_id")
        return build_answer_join_request_query_payload(query_id)
```

Keep the existing message handling below it.

Update the existing deferred test so join requests without Bot API 10.1 `query_id` fail closed:

```python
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
```

- [ ] **Step 5: Run test to verify it passes**

Run:

```bash
PYTHONPATH=src python3 -m unittest tests.test_telegram_adapter.TelegramAdapterTests.test_join_request_query_writes_runtime_payload_and_sanitized_audit -v
```

Expected: PASS.

## Task 2: Explicit Live Bot API Client

**Files:**
- Modify: `tests/test_telegram_adapter.py`
- Modify: `src/hermesops/telegram_adapter.py`

- [ ] **Step 1: Write failing live client test**

Add to `tests/test_telegram_adapter.py`:

```python
def test_live_client_uses_injected_transport_for_answer_join_request_query(self):
    from hermesops.telegram_adapter import call_telegram_bot_api

    calls = []

    def fake_transport(url, body, headers, timeout):
        calls.append((url, body, headers, timeout))
        return {"ok": True, "result": True}

    response = call_telegram_bot_api(
        "answerChatJoinRequestQuery",
        {"query_id": JOIN_QUERY_ID, "answer": True},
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
                {"query_id": JOIN_QUERY_ID, "answer": True},
                {"Content-Type": "application/json"},
                7.5,
            )
        ],
    )
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src python3 -m unittest tests.test_telegram_adapter.TelegramAdapterTests.test_live_client_uses_injected_transport_for_answer_join_request_query -v
```

Expected: FAIL because `call_telegram_bot_api` does not exist.

- [ ] **Step 3: Implement minimal live client with stdlib default transport**

In `src/hermesops/telegram_adapter.py`, add imports:

```python
from collections.abc import Callable
from urllib import request
```

Add:

```python
TelegramTransport = Callable[[str, dict[str, Any], dict[str, str], float], dict[str, Any]]

def call_telegram_bot_api(
    method: str,
    body: dict[str, Any],
    *,
    config: dict[str, str],
    transport: TelegramTransport | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    _validate_method(method)
    token = _require_token(config)
    url = f"https://api.telegram.org/bot{token}/{method}"
    headers = {"Content-Type": "application/json"}
    sender = _telegram_json_transport if transport is None else transport
    response = sender(url, body, headers, timeout)
    return _validate_telegram_response(response)

def _telegram_json_transport(
    url: str,
    body: dict[str, Any],
    headers: dict[str, str],
    timeout: float,
) -> dict[str, Any]:
    payload = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    req = request.Request(url, data=payload, headers=headers, method="POST")
    with request.urlopen(req, timeout=timeout) as response:
        raw = response.read().decode("utf-8")
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("telegram_api_response_invalid")
    return parsed

def _validate_telegram_response(response: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(response, dict) or response.get("ok") is not True:
        raise ValueError("telegram_api_response_not_ok")
    return response
```

Change `_require_token` to return the token string:

```python
def _require_token(config: dict[str, str]) -> str:
    token = config.get("bot_token")
    if not isinstance(token, str) or not token:
        raise ValueError("telegram bot token is required")
    return token
```

- [ ] **Step 4: Run test to verify it passes**

Run:

```bash
PYTHONPATH=src python3 -m unittest tests.test_telegram_adapter.TelegramAdapterTests.test_live_client_uses_injected_transport_for_answer_join_request_query -v
```

Expected: PASS.

## Task 3: Failure Behavior And No Implicit Network Calls

**Files:**
- Modify: `tests/test_telegram_adapter.py`
- Modify: `src/hermesops/telegram_adapter.py`

- [ ] **Step 1: Write failing error and safety tests**

Add to `tests/test_telegram_adapter.py`:

```python
def test_live_client_raises_on_failed_telegram_response(self):
    from hermesops.telegram_adapter import call_telegram_bot_api

    def fake_transport(url, body, headers, timeout):
        return {"ok": False, "description": "Bad Request: query is too old"}

    with self.assertRaisesRegex(ValueError, "telegram_api_response_not_ok"):
        call_telegram_bot_api(
            "answerChatJoinRequestQuery",
            {"query_id": JOIN_QUERY_ID, "answer": True},
            config={"bot_token": TOKEN},
            transport=fake_transport,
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
```

- [ ] **Step 2: Run tests**

Run:

```bash
PYTHONPATH=src python3 -m unittest tests.test_telegram_adapter.TelegramAdapterTests.test_live_client_raises_on_failed_telegram_response tests.test_telegram_adapter.TelegramAdapterTests.test_update_handling_does_not_call_live_transport -v
```

Expected: PASS if Task 2 validation exists and no implicit network path was added.

- [ ] **Step 3: Fix only if needed**

If the failure test does not raise `telegram_api_response_not_ok`, update `_validate_telegram_response` to raise exactly that message when `ok` is not true.

If update handling attempts network access, remove that call from `handle_telegram_update`; live calls must stay explicit through `call_telegram_bot_api`.

## Task 4: Full Verification And Task Record

**Files:**
- Modify: `TASK.md`

- [ ] **Step 1: Run full verification**

Run:

```bash
scripts/verify.sh
```

Expected: all unit tests pass, shell syntax checks pass, and `git diff --check` passes.

- [ ] **Step 2: Review diff**

Run:

```bash
git diff -- src/hermesops/telegram_adapter.py tests/test_telegram_adapter.py tests/fixtures/telegram/chat_join_request_update.json TASK.md docs/superpowers/specs/2026-07-02-telegram-bot-api-10-1-live-design.md docs/superpowers/plans/2026-07-02-telegram-bot-api-10-1-live.md
```

Expected: only TASK-010B Bot API 10.1 live join request integration changes.

- [ ] **Step 3: Update `TASK.md` actual result**

Set:

```markdown
- status: completed;
- implementation commit: not approved;
- tests: passed via `scripts/verify.sh`;
- Telegram Bot API 10.1 join request payload tests: passed;
- Telegram Bot API live client transport tests: passed;
- Telegram join request fixture integration test: passed;
- Telegram API network calls in verification: not approved and not performed;
```

- [ ] **Step 4: Commit only after explicit approval**

Do not commit automatically. If Dmitry approves commit, run:

```bash
git add TASK.md docs/superpowers/specs/2026-07-02-telegram-bot-api-10-1-live-design.md docs/superpowers/plans/2026-07-02-telegram-bot-api-10-1-live.md src/hermesops/telegram_adapter.py tests/test_telegram_adapter.py tests/fixtures/telegram/chat_join_request_update.json
git commit -m "feat: add telegram bot api 10.1 join request client"
```

Expected: one logical commit on `agent/task-telegram-001`.

## Self-Review

- Spec coverage: the plan covers local payload construction, runtime persistence, sanitized audit records, join request fail-closed behavior, explicit live Bot API client, injectable transport, failed response handling, and no implicit live network call.
- Placeholder scan: no placeholders are left for implementation behavior.
- Type consistency: method names use `answerChatJoinRequestQuery`; query id field uses `query_id`; live client accepts `dict[str, Any]` bodies and returns parsed response dictionaries.
