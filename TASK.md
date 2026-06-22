# TASK-002

## Goal

Add a deterministic `install-plan` dry-run command for generated tenant packages.

## Scope

- Read one tenant package produced by TASK-001.
- Validate the package without installing it into live Hermes.
- Write deterministic `INSTALL_PLAN.json` and `ROLLBACK_PLAN.json` files.
- Keep all CLI paths bound to the real Git repository root.
- Use Python 3.11 standard library only.

## Install-Plan Contract

Command:

```text
python3 -m hermesops.cli install-plan \
  --package runtime/tenants/<tenant_id> \
  --runtime-root runtime/sandbox-root \
  --output runtime/install-plans/<tenant_id>
```

Package contract:

- Package contains exactly five files:
  `AGENTS.md`, `BUSINESS_PROFILE.json`, `INSTALL_MANIFEST.json`, `PLAYBOOK.json`,
  and `SOUL.md`.
- Missing files, extra files, hidden files, and directories are rejected.
- Any symlink inside the package or in the package/runtime/output path is rejected.
- `INSTALL_MANIFEST.json` must contain a valid `tenant_id` and matching hashes for
  the generated payload files.

Path and destination contract:

- Relative CLI paths are resolved from the real Git repository root, not the
  process working directory.
- Absolute paths, traversal, home expansion, and symlink escapes are rejected.
- Existing tenant destination returns a controlled `destination_exists` error.
- The command must not create or modify `--runtime-root`.

Output contract:

- `INSTALL_PLAN.json` contains explicit operations:
  `create_directory` followed by deterministic `copy_file` operations.
- `ROLLBACK_PLAN.json` contains reverse operations:
  deterministic `remove_file` operations followed by `remove_directory`.
- Updating an existing output directory is transactional: it must not leave mixed
  versions of `INSTALL_PLAN.json` and `ROLLBACK_PLAN.json`.
- Expected `OSError` failures return a controlled CLI `error:` message without a
  traceback.
- Repeated runs with identical inputs produce identical plan hashes.

## Out Of Scope

- Installing files into live Hermes.
- Creating or mutating a real runtime tenant destination.
- Network calls.
- Production deploy.
- Third-party dependencies.

## Constraints

- CLI uses `argparse`.
- Tests use `unittest`.
- JSON output is canonical and deterministic.
- Do not change `~/.hermes` or `~/.codex`.
- Do not create persistent `review-smoke` artifacts; dynamic checks use
  `tempfile.TemporaryDirectory`.

## Done Criteria

- Regression tests cover all confirmed TASK-002 major findings.
- Manual `install-plan` writes only plan files under
  `runtime/install-plans/demo-service`.
- `runtime-root` is absent after dry-run checks.
- `scripts/verify.sh` passes.

## Checks

- `python3 -m unittest tests.test_installer -v`
- `python3 -m unittest discover -s tests -v`
- `bash scripts/verify.sh`
- `git diff --check`
- Manual `install-plan`
- Repeated install-plan determinism check

## Rollback

Remove generated install-plan output under `runtime/install-plans/<tenant_id>` and
revert the task branch changes before commit.

## Actual Result

- status: completed
- branch: `agent/task-002-installer-dry-run`
- tests: `python3 -m unittest tests.test_installer -v` passed, 24 tests
- tests: `python3 -m unittest discover -s tests -v` passed, 48 tests
- verify: `bash scripts/verify.sh` passed
- manual install-plan: passed in `tempfile.TemporaryDirectory`
- determinism: repeated install-plan hashes matched
- runtime-root: absent after dry-run checks
- commit: not performed
- push: not performed
- merge: not performed
- deploy: not performed
