# TASK-003

## Title

Sandbox tenant installer and verified rollback

## Goal

Apply generated tenant install plans into an isolated runtime root and provide a
verified rollback path that can recover safely from interrupted operations.

## Required Commands

- `install-apply --plan-dir`
- `rollback-apply --plan-dir`

## Required Capabilities

- `fcntl locking` for tenant-level mutual exclusion at
  `runtime-root/.locks/<tenant_id>.lock`.
- `staging` before mutating the tenant destination.
- `atomic install` into the sandbox runtime root.
- `deterministic receipt` written after a verified install.
- `rollback preflight` before any rollback mutation.
- `quarantine recovery` for rolled-back tenant payloads.

## First Remediation Stage

- Replace stale file-existence locks with a shared `fcntl.flock` context manager.
- Ensure `install-apply --plan-dir` and `rollback-apply --plan-dir` use the same
  tenant lock path and lock implementation.
- Keep inactive lock files from blocking future operations.
- Preserve controlled CLI errors without tracebacks.

## Second Remediation Stage

- Copy install payloads into `runtime-root/.staging/` before creating the final
  tenant destination.
- Keep staging and destination on the same filesystem.
- Flush, fsync, and sha256-verify every staged file.
- Write and fsync `INSTALL_RECEIPT.json` in staging.
- Create the final destination only with `os.replace(staging_tenant, destination)`.
- Fsync the destination parent directory after replacement.
- Clean staging and leave destination absent for every pre-replace failure.

## Third Remediation Stage

- Add an internal test-only `after_install_replace` failure point that is not
  exposed through CLI arguments.
- Before install, compute the deterministic post-replace quarantine path:
  `runtime-root/.quarantine/install-<tenant_id>-<installation_fingerprint>`.
- Reject an existing install quarantine path with controlled `quarantine_exists`
  before creating staging or mutating destination.
- If failure occurs after successful `os.replace(staging_tenant, destination)`,
  move the full live destination to the computed quarantine path using one
  `os.replace(destination, quarantine_path)`.
- Leave the live destination absent and keep quarantine for manual recovery.
- Return controlled `install_recovery_required` with the relative quarantine path.
- Preserve tenant lock release and CLI errors without tracebacks.

## Out Of Scope For This Stage

- Production deploy.
- Network calls.
- Third-party dependencies.

## Checks

- `python3 -m unittest tests.test_locking -v`
- `python3 -m unittest tests.test_installer -v`
- `bash scripts/verify.sh`
- `git diff --check`

## Actual Result

- status: completed
- implementation commit: `cbf238135c5cb9e70f2390bdf7927fbc86ac7238`
- tests: 77 passed
- blocking review:
  - critical: 0
  - major: 0
- fcntl locking: verified
- atomic staging install: verified
- post-replace install quarantine: verified
- rollback conflict detection: verified
- rollback unknown-file detection: verified
- live Hermes modified: no
- push: not performed
- merge: not performed
- deploy: not performed
