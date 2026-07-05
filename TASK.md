# TASK-011

## Title

Telegram Bot API 10.1 Rich Message Payload Support

## Scope

- confirm the latest official Telegram Bot API version before implementation;
- expose the supported Telegram Bot API version from the adapter;
- add a local Bot API 10.1 `sendRichMessage` payload builder;
- support `InputRichMessage.html` and `InputRichMessage.markdown`;
- validate that exactly one rich message markup source is provided;
- support optional `InputRichMessage.is_rtl` and `InputRichMessage.skip_entity_detection`;
- support reply linkage through Bot API 10.1 `reply_parameters`;
- keep live Telegram API calls explicit through `call_telegram_bot_api`;
- keep runtime fixture handling behavior unchanged;
- keep implementation stdlib-only.

## Out of Scope

- live Telegram sends;
- webhook server;
- production deploy or restart;
- real Telegram data;
- `sendRichMessageDraft`;
- media blocks and uploaded files;
- automatic conversion from plain text to rich messages;
- changing ordinary `/hermesops-shadow` fixture replies from `sendMessage` to `sendRichMessage`;
- new production dependencies.

## Acceptance Criteria

- adapter declares supported Bot API version `10.1`;
- `build_rich_message_payload` generates method `sendRichMessage`;
- generated payload body uses official `rich_message` request field;
- generated `InputRichMessage` accepts `html` or `markdown`, but not both;
- missing rich message source fails closed before runtime writes;
- invalid chat id fails closed;
- existing Bot API 10.1 join request behavior remains unchanged;
- no live Telegram network call is performed by generic update handling;
- no production dependency is added;
- `scripts/verify.sh` passes or any blocker is reported with evidence;
- `git diff --check` passes.

## Actual Result

- status: completed;
- official latest checked: Bot API 10.1, June 11, 2026;
- implementation commit: approved on 2026-07-05;
- targeted RED tests: `sendRichMessage` payload support and fail-closed validation failed before implementation;
- targeted GREEN tests: Telegram adapter tests passed;
- full verification: 242 tests passed via `scripts/verify.sh`;
- `git diff --check`: passed;
- live Telegram smoke test: passed manually against a synthetic Telegram chat with `sendRichMessage`;
- live smoke evidence: first HTML message `ok=true`, `message_id=101`; second Markdown reply `ok=true`, `message_id=102`;
- runtime Telegram fixture behavior changed: no;
- production dependencies added: no;
- push: not performed;
- merge: not performed;
- deploy: not performed.
