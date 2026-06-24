# TASK-007A

## Title

Text Owner Console for HermesOps Shadow Mode

## Scope

- display owner preview in Telegram through the existing Hermes skill;
- accept only opaque `option_id` from owner selection;
- require two-step text confirmation;
- repeat server-side preview verification before event creation;
- create a normalized sandbox event only after confirmation;
- preserve event idempotency;
- reject stale previews fail-closed;
- require separate approval before process-run apply;
- write a sandbox audit trail.

## Out of scope

- inline Telegram buttons;
- Telegram `callback_query`;
- patching Hermes Gateway;
- separate sidecar bot;
- client-facing messages;
- `ACTION_PLAN` execution;
- automatic process-run;
- live Hermes modification;
- production;
- CRM;
- second process archetype.

## Flow

1. Preview: owner calls `/hermesops-shadow` with tenant and lead. Hermes runs shadow preview and displays status, brief completeness, proposal status, planned actions, risk flags, and options with opaque `option_id`.
2. Selection: owner sends `select <option_id>`. Server re-reads `CALLBACK_OPTIONS.json`, recomputes workspace snapshot, verifies preview identity, and shows a confirmation summary. No event is created.
3. Confirmation: owner sends exact `confirm <confirmation_id>`. Server repeats stale and identity checks, then creates one normalized sandbox event.
4. Apply: process-run remains forbidden until owner separately sends `apply <event_id>`.

## Safety Contract

- owner selection cannot provide `tenant_id`, `lead_id`, `event_type`, `payload`, path, shell, or arbitrary JSON;
- `tenant_id`, `lead_id`, `event_type`, payload, and approval id are derived from verified workspace and selected callback option;
- confirmation id is deterministic: `confirm-<first-16-sha256-canonical-confirmation-payload>`;
- stale or mismatched preview, snapshot, revision, option, approval id, or confirmation fails closed;
- repeated identical confirmation returns `duplicate_decision_ignored`;
- same decision id with different event bytes returns `decision_id_conflict`;
- repeated process apply with same event returns `duplicate_event_ignored`.

## Checks

- `python3 -m unittest tests.test_owner_console -v`
- `python3 -m unittest tests.test_owner_console_cli -v`
- `python3 -m unittest tests.test_shadow_adapter -v`
- `python3 -m unittest tests.test_shadow_cli -v`
- `python3 -m unittest tests.test_shadow_skill -v`
- `python3 -m unittest tests.test_process_engine -v`
- `python3 -m unittest tests.test_process_cli -v`
- `bash scripts/verify.sh`
- `git diff --check`

## Actual Result

- status: completed;
- tests: 187 passed;
- owner preview shows opaque option ids and does not modify workspace;
- selection accepts only existing opaque `option_id`;
- selection creates no event and does not modify workspace;
- confirmation requires exact deterministic `confirmation_id`;
- confirmation repeats snapshot, revision, preview, option, and approval checks;
- confirmation creates one normalized sandbox event;
- duplicate confirmation returns `duplicate_decision_ignored`;
- same decision id with different event bytes returns `decision_id_conflict`;
- stale preview and unavailable options fail closed;
- apply requires separate event path inside `runtime/shadow-events`;
- repeated process apply returns `duplicate_event_ignored`;
- sandbox audit trail is written for preview, selection, confirmation, stale rejection, and apply;
- Hermes skill flow uses text-only `select`, `confirm`, and separate `apply`;
- direct `owner-decision --option-id` CLI shortcut rejected;
- legacy JSON `owner-decision --decision` remains supported for compatibility;
- ACTION_PLAN execution: not performed;
- client messages: not sent;
- Telegram API calls: none;
- network calls: none;
- live Hermes modified: no;
- push: not performed;
- merge: not performed;
- deploy: not performed.

## Known Limitations

- sandbox/shadow-only;
- text-only owner console;
- inline buttons are deferred;
- process-run apply still requires separate explicit owner approval;
- no production, CRM, LLM, database, queue, or Telegram API integration.
