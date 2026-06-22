# HermesOps Platform Instructions

## Roles

- Hermes is runtime and orchestration.
- Codex is the only coding tool.
- Claude Code is not used.
- Hermes and Codex roles must not be mixed.

## Work Rules

- `TASK.md` is mandatory for non-trivial work.
- Work only on task branches, never directly on `main` or `master`.
- TDD is mandatory for behavior changes.
- Commit, push, merge, and deploy require explicit approval.
- Tests must not change `~/.hermes`.
- Real client data is forbidden.
- Do not claim completion without `scripts/verify.sh` and separate diff review.

## Safety

- Do not use network calls in TASK-001.
- Do not add production dependencies in TASK-001.
- Do not install generated tenant packages into live Hermes.
