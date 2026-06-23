# TASK-005

## Title

Hermes shadow mode preview and owner decision adapter

## Scope

- read-only TASK-004 workspace inspection;
- deterministic owner preview;
- Telegram-safe Markdown preview;
- dynamic callback options as data;
- stale-preview protection;
- normalized owner decision event;
- Hermes SKILL.md source;
- process locking;
- atomic preview output;
- idempotency;
- audit record.

## Out of scope

- live Hermes skill installation;
- hermes-skill installer CLI;
- Telegram API;
- callback_query handling;
- client message sending;
- action execution;
- LLM;
- CRM;
- database;
- queue;
- production.

## Public CLI

```bash
PYTHONPATH=src python3 -m hermesops.cli shadow-preview \
  --workspace runtime/process-runs/demo-service/lead-0001 \
  --output runtime/shadow-previews/demo-service/lead-0001

PYTHONPATH=src python3 -m hermesops.cli owner-decision \
  --workspace runtime/process-runs/demo-service/lead-0001 \
  --preview-dir runtime/shadow-previews/demo-service/lead-0001 \
  --decision examples/decisions/approve-proposal.json \
  --output-event runtime/shadow-events/decision-0001.json
```

## Checks

- `python3 -m unittest tests.test_shadow_adapter -v`
- `python3 -m unittest tests.test_shadow_io -v`
- `python3 -m unittest tests.test_shadow_cli -v`
- `python3 -m unittest tests.test_shadow_skill -v`
- `bash scripts/verify.sh`
- `git diff --check`

## Actual Result

pending

## Known Limitations

- sandbox-only
- one process archetype
- preview and owner decision only
- no live Hermes installation
- no Telegram API
