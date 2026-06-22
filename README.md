# HermesOps Platform

Minimal configurable core for generating deterministic tenant configuration
packages from JSON business profiles and JSON process playbooks.

TASK-001 is a foundation slice. It validates input shape and safety, then writes
a tenant package to a local output directory. It does not install anything into
live Hermes and does not modify `~/.hermes`.

## Commands

```bash
PYTHONPATH=src python3 -m hermesops.cli validate \
  --business examples/demo-service/business.json \
  --playbook playbooks/lead-to-proposal/playbook.json

PYTHONPATH=src python3 -m hermesops.cli provision \
  --business examples/demo-service/business.json \
  --playbook playbooks/lead-to-proposal/playbook.json \
  --output runtime/tenants/demo-service
```

## Verify

```bash
./scripts/verify.sh
```
