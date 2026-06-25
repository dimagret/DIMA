# TASK-008

## Title

Confirmation-scoped owner event identity

## Scope

- confirmation-scoped event identity;
- collision-free repeated options across process revisions;
- deterministic event IDs;
- deterministic confirmation/event artifact paths;
- backward-compatible legacy decision handling;
- event and decision idempotency;
- acceptance flow with repeated followup_due.

## Out of scope

- inline Telegram buttons;
- Telegram Gateway patch;
- new process archetype;
- ACTION_PLAN execution;
- client-facing messages;
- production;
- CRM;
- database.

## Actual Result

- status: completed;
- implementation commit: bc8b0a2e0949d0d435d89329c54c979dd2eef7f8;
- tests: 200 passed;
- acceptance lead: lead-0003;
- confirmation-scoped event identity: verified;
- same confirmation idempotency: verified;
- repeated option across revisions: verified;
- same external decision_id across revisions: verified;
- event_id collision: absent;
- canonical event paths: verified;
- duplicate event replay: verified;
- process_engine event_id_conflict guard: unchanged;
- client messages: not sent;
- ACTION_PLAN execution: not performed;
- live Hermes modified: no;
- push: not performed;
- merge: not performed;
- deploy: not performed.
- previous Actual Result before closure: pending.
