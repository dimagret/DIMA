# TASK-001

## Goal

Create a minimal configurable HermesOps Platform core.

## Scope

- Accept one JSON business profile.
- Accept one JSON process playbook.
- Validate required structure and safety constraints.
- Generate a deterministic tenant configuration package.
- Use Python 3.11 standard library only.

## Out Of Scope

- Business agent behavior.
- Real customer integrations.
- FastAPI, PostgreSQL, Redis, or third-party libraries.
- Network calls.
- Production deploy.
- Installing packages into live Hermes.

## Constraints

- CLI uses `argparse`.
- Tests use `unittest`.
- Configuration format is JSON.
- Generated files must not contain current time.
- Same inputs must produce identical output.
- Do not change `~/.hermes` or `~/.codex`.

## Done Criteria

- Required project structure exists.
- Validation rejects missing fields, invalid tenant ids, unsafe paths, and
  forbidden keys.
- Provision creates only the expected tenant files.
- Manifest includes input hashes, generated file hashes, and source paths.
- Manual validate and provision commands work.
- `scripts/verify.sh` passes.

## Checks

- `python3 -m unittest discover -s tests -v`
- `bash -n scripts/verify.sh`
- `git diff --check`
- Manual `validate`
- Manual `provision`
- Repeated provision determinism check

## Rollback

Remove generated tenant output under `runtime/tenants/<tenant_id>` and revert
the task branch changes before commit.

## Actual Result

- status: completed
- commit: 96c403028b87a993a6e64c6ea540d8cdeece34fc
- commit message: feat: add configurable HermesOps tenant provisioner
- tests: 24 passed
- independent review: no remaining critical or major findings
- push: not performed
- merge: not performed
- deploy: not performed
- working tree after commit: clean
