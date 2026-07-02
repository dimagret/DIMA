# TASK-010C

## Title

Telegram Bot API 10.1 Join Request Query Contract Correction

## Scope

- official Bot API 10.1 `answerChatJoinRequestQuery` request body:
  - `chat_join_request_query_id`;
  - `result`;
- default join request query result is `queue`;
- result validation allows only `approve`, `decline`, or `queue`;
- `chat_join_request.query_id` from updates is mapped to `chat_join_request_query_id` in outbound payloads;
- sanitizer coverage for `chat_join_request_query_id` and join request query ids;
- existing real Bot API HTTP client remains explicit and uses stdlib only;
- injected transport tests use the official payload shape;
- runtime-only Telegram persistence paths:
  - `runtime/telegram/payloads/`;
  - `runtime/telegram/updates/`;
  - `runtime/telegram/audit/`;
- `TASK-010B` implementation remains the base and is corrected in place.

## Out of scope

- webhook server;
- production deploy;
- real client sends;
- real Telegram data;
- inline Telegram buttons;
- CRM, database, queue, LLM, billing;
- live Hermes changes.
- automatic live call from generic fixture/update handling;
- `sendChatJoinRequestWebApp`;
- automatic approve or decline business rules;
- rich messages;
- polls.

## Acceptance Criteria

- generated `answerChatJoinRequestQuery` outbound payload fixtures use `chat_join_request_query_id` and `result`;
- default `answerChatJoinRequestQuery` payload result is `queue`;
- invalid result values fail closed before runtime writes;
- `chat_join_request.query_id` update fixtures are persisted only under `runtime/telegram/updates/`;
- generated outbound payload fixtures are persisted only under `runtime/telegram/payloads/`;
- audit records are persisted only under `runtime/telegram/audit/` and are sanitized;
- audit records do not include bot token, webhook secret, full Telegram bot URLs, or raw join request query ids;
- live Bot API calls require an explicit function call with config and are not triggered by generic fixture handling;
- live Bot API client validates Telegram `ok` responses and raises on failed responses;
- no production dependency is added;
- `runtime/telegram/` is ignored by Git;
- no runtime Telegram data is committed;
- `scripts/verify.sh` passes or any pre-existing blocker is reported with evidence;
- `git diff --check` passes.

## Actual Result

- status: completed;
- implementation commit: not approved;
- tests: 231 passed via `scripts/verify.sh`;
- Telegram Bot API 10.1 official join request payload tests: passed;
- Telegram Bot API live client official payload transport tests: passed;
- Telegram join request fixture integration test: passed;
- invalid join request result validation: passed;
- `runtime/telegram/` ignored: verified;
- runtime Telegram data committed: no;
- Telegram API network calls in verification: not approved and not performed;
- push: not performed;
- merge: not performed;
- deploy: not performed.

## Known Limitations

- this task implements `answerChatJoinRequestQuery` only;
- default result is `queue`; approve and decline require an explicit caller decision;
- webhook server remains deferred;
- live smoke test requires a separate explicit approval and real synthetic Telegram data;
- `sendChatJoinRequestWebApp` remains deferred.
