# TASK-010A

## Title

Telegram Runtime Adapter Skeleton

## Scope

- local Telegram adapter payload builder;
- local Telegram update handling from fixture JSON;
- runtime-only Telegram paths:
  - `runtime/telegram/payloads/`;
  - `runtime/telegram/updates/`;
  - `runtime/telegram/audit/`;
- token and webhook secret handling only through env/runtime config;
- sanitizer coverage for Telegram bot token, `/bot<TOKEN>/` URLs, and webhook secrets;
- unit tests for adapter payloads and update handling;
- integration test with fixture update.

## Out of scope

- Telegram API network calls;
- webhook server;
- production deploy;
- real client sends;
- real Telegram data;
- inline Telegram buttons;
- Telegram join request updates 10.1;
- CRM, database, queue, LLM, billing;
- live Hermes changes.

## Acceptance Criteria

- adapter payloads do not include bot token, webhook secret, or full Telegram bot URLs;
- incoming update fixtures are persisted only under `runtime/telegram/updates/`;
- generated outbound payload fixtures are persisted only under `runtime/telegram/payloads/`;
- audit records are persisted only under `runtime/telegram/audit/` and are sanitized;
- `chat_join_request` updates fail closed until a business scenario exists;
- `runtime/telegram/` is ignored by Git;
- no runtime Telegram data is committed;
- `scripts/verify.sh` passes or any pre-existing blocker is reported with evidence.

## Actual Result

- status: completed;
- implementation commit: pending;
- tests: 225 passed via `scripts/verify.sh`;
- Telegram adapter payload tests: passed;
- Telegram update fixture integration test: passed;
- Telegram token, bot URL, and webhook secret sanitizer tests: passed;
- `runtime/telegram/` ignored: verified;
- runtime Telegram data committed: no;
- Telegram API network calls: not implemented and not performed;
- join request updates 10.1: deferred;
- push: not performed;
- merge: not performed;
- deploy: not performed.

## Known Limitations

- this task creates a local adapter skeleton only;
- no Telegram network call is allowed;
- join request updates require a later business scenario.
