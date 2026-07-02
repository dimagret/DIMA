# Telegram Bot API 10.1 Join Request Query Contract Correction Design

## Goal

Correct the Bot API 10.1 `answerChatJoinRequestQuery` integration to match Telegram's official request contract while keeping all live behavior explicit.

## Context

`TASK-010B` added join request query handling, but the payload shape used `query_id` and `answer`. Telegram Bot API 10.1 documents `answerChatJoinRequestQuery` with `chat_join_request_query_id` and `result`, where `result` must be `approve`, `decline`, or `queue`.

## Design

The adapter keeps reading `chat_join_request.query_id` from incoming updates. When building an outbound `answerChatJoinRequestQuery` payload, it maps that value to `chat_join_request_query_id` and sets `result` to `queue` by default.

`queue` is the default because this repository does not yet contain business rules for automatically approving or declining real users. It answers the join request query contract while leaving the final decision to other administrators.

## Boundaries

No webhook server, deployment, real Telegram call, real client send, `sendChatJoinRequestWebApp`, rich messages, polls, CRM, database, queue, LLM, or billing work is included.

## Error Handling

Missing query ids fail closed with `telegram_join_request_query_id_required`. Unsupported result values fail closed with `telegram_join_request_result_invalid`. These errors occur before runtime files are written when they are triggered by update handling.

## Testing

Tests cover the official payload shape, default `queue` result, invalid result validation, live client transport with official body fields, sanitized audit records, and the existing no-implicit-live-call boundary.
