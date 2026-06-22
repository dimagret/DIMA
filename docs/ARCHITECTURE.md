# Architecture

TASK-001 has a local-only architecture:

- CLI reads JSON files from disk.
- Validation checks required structure and safety constraints.
- Provisioner writes a deterministic tenant package into a relative output path.
- Manifest records sha256 hashes for source and generated files.

No network calls, databases, queues, or production services are used.

## Separation

Development control plane is Dmitry's Telegram -> Hermes -> Codex app-server.

HermesOps runtime is a future tenant system with isolated configuration,
playbooks, skills, approvals, and tenant data.
