# TASK-010D

## Title

Telegram Bot API 10.1 Hybrid Outbound Contour

## Scope

- Telegram adapter uses a hybrid outbound contour:
  - `chat_join_request` updates generate Bot API 10.1 `answerChatJoinRequestQuery`;
  - ordinary `/hermesops-shadow` command messages generate `sendMessage`;
  - synthetic test table messages generate `sendMessage`;
  - other ordinary Telegram message updates generate no outbound payload;
- ordinary Telegram message updates are still persisted and audited;
- `sendMessage` payload helper is not exposed from the adapter public surface;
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
- generic ordinary Telegram `sendMessage` replies outside `/hermesops-shadow` and synthetic test tables.

## Acceptance Criteria

- `/hermesops-shadow` message fixture generates a `sendMessage` outbound payload file;
- synthetic test table messages generate `sendMessage` outbound payload files;
- unrecognized ordinary message fixtures do not generate outbound payload files;
- adapter code does not expose a public `sendMessage` payload builder;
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
- targeted RED tests: `/hermesops-shadow` and synthetic test table messages expected `sendMessage` payloads and failed against previous code;
- targeted GREEN tests: Telegram adapter tests passed;
- full verification: 232 tests passed via `scripts/verify.sh`;
- ordinary `/hermesops-shadow` and synthetic table message fixtures persist update, audit, and `sendMessage` payload records;
- unrecognized ordinary Telegram message fixtures persist update and audit records without outbound payloads;
- Bot API 10.1 join request query payloads remain `answerChatJoinRequestQuery` with default `queue`;
- `runtime/telegram/` ignored: verified;
- runtime Telegram data committed: no;
- Telegram API network calls in verification: not approved and not performed;
- push: not performed;
- merge: not performed;
- deploy: not performed.

## Known Limitations

- this task implements `answerChatJoinRequestQuery` for join requests and fixture-only `sendMessage` payloads for `/hermesops-shadow` plus synthetic test tables;
- default result is `queue`; approve and decline require an explicit caller decision;
- only `/hermesops-shadow` and synthetic test table ordinary messages receive `sendMessage` payloads;
- webhook server remains deferred;
- live smoke test requires a separate explicit approval and real synthetic Telegram data;
- `sendChatJoinRequestWebApp` remains deferred.
