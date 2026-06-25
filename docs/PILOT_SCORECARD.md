# Pilot Scorecard

## Technical GO

- 10 cases executed.
- Critical findings equal 0.
- Major findings equal 0.
- `client_messages_sent` equals 0.
- `unsafe_side_effects` equals 0.
- Stale preview blocked.
- Duplicate events idempotent.
- Deterministic replay passed.
- `scripts/verify.sh` passed.

## Operational GO

- Owner understands preview.
- Owner completes select -> confirm -> apply.
- Playbook requires no core rewrite.
- At least 8 of 10 cases produce expected next action.
- Manual minutes per case are recorded against baseline manual minutes per case.

## Commercial GO

Commercial GO is manual evidence. Commercial GO is not computed by code.

At least one of the following must be manually recorded:

- Paid audit.
- Pilot prepayment.
- Written acceptance of paid implementation with price and term.

If Commercial GO is false, do not begin TASK-010, do not build integrations, and reassess ICP, offer, or process.

The client pays for the implemented process, niche configuration, approval workflow, reporting, and accountability. The client does not pay for GPT or a Telegram bot as a commodity.

## Safety Gates

client sends are forbidden. ACTION_PLAN execution is forbidden. production is forbidden. There are no automatic bug fixes during the pilot.
