# Security

TASK-001 is local-only and configuration-only.

## Rules

- `tenant_id` allows lowercase letters, digits, and hyphen only.
- Output paths must be relative.
- Path traversal is rejected.
- Existing symlink path components are rejected.
- Protected directories are rejected: `~/.hermes`, `~/.codex`, `/etc`, `/usr`.
- Forbidden JSON keys are rejected case-insensitively:
  `token`, `api_key`, `password`, `secret`, `auth`.
- JSON values are data only and are never executed.
- Templates are rendered as plain text only.
