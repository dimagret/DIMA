# Telegram Bot API 10.1 Join Request Query Contract Correction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Do not use subagent-driven development in this repository because `AGENTS.md` says Codex is the only coding and reviewing agent.

**Goal:** Correct `answerChatJoinRequestQuery` payloads to use Telegram Bot API 10.1 official fields with `queue` as the default result.

**Architecture:** Keep the change inside `src/hermesops/telegram_adapter.py`. Incoming updates continue to read `chat_join_request.query_id`, while outbound payloads use `chat_join_request_query_id` and `result`.

**Tech Stack:** Python standard library, `unittest`, existing `scripts/verify.sh`.

---

## File Structure

- Modify `TASK.md`: document `TASK-010C`, scope, acceptance criteria, and final evidence.
- Modify `tests/test_telegram_adapter.py`: update expected payloads and add invalid result coverage.
- Modify `tests/test_pilot_templates.py`: assert current task is `TASK-010C`.
- Modify `src/hermesops/telegram_adapter.py`: update payload builder, validation, and sanitizer key list.

## Task 1: Official Payload Shape

**Files:**
- Modify: `tests/test_telegram_adapter.py`
- Modify: `src/hermesops/telegram_adapter.py`

- [ ] **Step 1: Write the failing test**

Update join request payload assertions to expect:

```python
{
    "chat_join_request_query_id": JOIN_QUERY_ID,
    "result": "queue",
}
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src python3 -m unittest tests.test_telegram_adapter.TelegramAdapterTests.test_join_request_query_writes_runtime_payload_and_sanitized_audit -v
```

Expected: FAIL because current code writes `query_id` and `answer`.

- [ ] **Step 3: Implement minimal code**

Change `build_answer_join_request_query_payload` to accept `result: str = "queue"`, validate `result in {"approve", "decline", "queue"}`, and write `chat_join_request_query_id`.

- [ ] **Step 4: Run test to verify it passes**

Run:

```bash
PYTHONPATH=src python3 -m unittest tests.test_telegram_adapter.TelegramAdapterTests.test_join_request_query_writes_runtime_payload_and_sanitized_audit -v
```

Expected: PASS.

## Task 2: Validation And Live Client Expectations

**Files:**
- Modify: `tests/test_telegram_adapter.py`
- Modify: `src/hermesops/telegram_adapter.py`

- [ ] **Step 1: Write failing tests**

Add invalid result coverage for `build_answer_join_request_query_payload` and update live client transport expectations to use:

```python
{"chat_join_request_query_id": JOIN_QUERY_ID, "result": "queue"}
```

- [ ] **Step 2: Run targeted tests**

Run:

```bash
PYTHONPATH=src python3 -m unittest tests.test_telegram_adapter.TelegramAdapterTests -v
```

Expected: FAIL before implementation, PASS after implementation.

## Task 3: Verification

**Files:**
- Modify: `TASK.md`

- [ ] **Step 1: Run full verification**

Run:

```bash
scripts/verify.sh
git diff --check
```

Expected: both pass.

- [ ] **Step 2: Review diff**

Check that no runtime Telegram data is tracked and no network call was made.
