# Telegram Bot API 10.1 Live Join Request Design

## Goal

Implement the first real Telegram Bot API 10.1 integration for join request queries while keeping live network calls explicit, testable, and separated from generic fixture handling.

## Context

TASK-010A added a local Telegram runtime adapter skeleton and intentionally deferred Bot API 10.1 join request updates. Telegram Bot API 10.1, published on June 11, 2026, added Join Request Queries: `ChatJoinRequest.query_id`, `answerChatJoinRequestQuery`, and `sendChatJoinRequestWebApp`. When a join request update contains `query_id`, a guard bot must answer the query within Telegram's short response window.

The repository currently has a local Telegram adapter in `src/hermesops/telegram_adapter.py`. It writes update fixtures, outbound payload fixtures, and sanitized audit records under `runtime/telegram/`. It does not make network calls.

## Scope

This task implements `answerChatJoinRequestQuery` for Bot API 10.1 join request queries.

It includes:

- local payload construction for `answerChatJoinRequestQuery`;
- local handling of `chat_join_request.query_id` updates;
- sanitized runtime persistence for update, payload, and audit records;
- a real Bot API HTTP client implemented with the Python standard library;
- injectable transport so tests never call Telegram;
- explicit live-call entry point that is not triggered by generic fixture handling.

It excludes:

- webhook server;
- production deploy;
- real client sends during verification;
- real Telegram data in tests or commits;
- `sendChatJoinRequestWebApp`;
- rich messages;
- polls;
- CRM, database, queue, LLM, billing, and live Hermes changes.

## Architecture

`src/hermesops/telegram_adapter.py` remains the only Telegram adapter module for this small slice. The module gains a payload builder for `answerChatJoinRequestQuery`, a live API caller with injectable transport, and join request update handling that records the event and outbound payload without automatically sending it.

The live caller builds the canonical Telegram endpoint from the token only at call time. Sanitized API paths and audit records must never contain the raw bot token, webhook secret, full bot URL, or raw join request query id.

## Data Flow

1. A `chat_join_request` update fixture enters `handle_telegram_update`.
2. The adapter validates `update_id` and extracts `chat_join_request.query_id`.
3. The raw update is persisted to `runtime/telegram/updates/update-<id>.json`.
4. The adapter writes an outbound fixture to `runtime/telegram/payloads/update-<id>-answerChatJoinRequestQuery.json`.
5. The adapter appends a sanitized audit record to `runtime/telegram/audit/TELEGRAM_AUDIT.jsonl`, including sanitized outbound payload metadata.
6. A separate live-call function can send the generated method/body to Telegram only when called explicitly with runtime config.

## Error Handling

If a join request update lacks `query_id`, the adapter fails closed with a clear `ValueError`. This prevents pretending that a Bot API 10.1 guarded join request was answered when no query id exists.

The live client validates Telegram's JSON response. It returns the parsed response when `ok` is true and raises `ValueError` when Telegram returns `ok: false`, malformed JSON, or an unexpected response shape.

## Testing

Tests are written first.

Coverage includes:

- payload builder excludes token, secret, full bot URL, and raw query id from logs;
- join request fixture writes update, payload, and sanitized audit records under `runtime/telegram/`;
- join request updates without `query_id` fail closed without runtime writes;
- generic update handling does not perform a live network call;
- live Bot API client uses injectable transport and sends the expected HTTPS URL, JSON body, and headers;
- failed Telegram responses raise a clear error;
- `scripts/verify.sh` and `git diff --check` pass.

## Approval Boundaries

Adding code for a real Bot API call is approved by the design confirmation. Running an actual live Telegram network call, using a real bot token, sending to real clients, deploying, pushing, opening PRs, or committing still requires separate explicit approval.
