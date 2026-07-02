#!/usr/bin/env bash
set -Eeuo pipefail

export PYTHONPATH=src

python3 -m unittest discover -s tests -v

while IFS= read -r shell_file; do
  bash -n "${shell_file}"
done < <(find . -type f -name "*.sh" | sort)

git diff --check

required_files=(
  "AGENTS.md"
  "README.md"
  "TASK.md"
  ".gitignore"
  "pyproject.toml"
  "docs/PRODUCT.md"
  "docs/ARCHITECTURE.md"
  "docs/MVP_SCOPE.md"
  "docs/SECURITY.md"
  "docs/DEPLOYMENT_MODEL.md"
  "docs/tasks/TASK-003.md"
  "docs/tasks/TASK-004.md"
  "docs/tasks/TASK-006.md"
  "docs/TEXT_OWNER_CONSOLE.md"
  "docs/tasks/TASK-008.md"
  "docs/PILOT_RUNBOOK.md"
  "docs/PILOT_DATA_POLICY.md"
  "docs/PILOT_SCORECARD.md"
  "docs/adr/ADR-001-platform-core.md"
  "docs/adr/ADR-002-hermes-and-codex-roles.md"
  "docs/adr/ADR-003-first-process-archetype.md"
  "docs/adr/ADR-006-lead-to-proposal-engine.md"
  "docs/adr/ADR-007-hermes-shadow-adapter.md"
  "docs/adr/ADR-008-text-owner-console.md"
  "docs/adr/ADR-009-first-real-shadow-pilot.md"
  "docs/LEAD_TO_PROPOSAL_ENGINE.md"
  "docs/HERMES_SHADOW_ADAPTER.md"
  "src/hermesops/__init__.py"
  "src/hermesops/cli.py"
  "src/hermesops/locking.py"
  "src/hermesops/models.py"
  "src/hermesops/process_engine.py"
  "src/hermesops/process_io.py"
  "src/hermesops/owner_console.py"
  "src/hermesops/process_providers.py"
  "src/hermesops/shadow_adapter.py"
  "src/hermesops/shadow_io.py"
  "src/hermesops/validation.py"
  "src/hermesops/provisioner.py"
  "src/hermesops/installer.py"
  "src/hermesops/security.py"
  "src/hermesops/telegram_adapter.py"
  "playbooks/lead-to-proposal/playbook.json"
  "pilot-templates/BUSINESS_INPUT.example.json"
  "pilot-templates/PLAYBOOK_INPUT.example.json"
  "pilot-templates/BASELINE.example.json"
  "pilot-templates/CASE.example.json"
  "pilot-templates/DATA_ATTESTATION.example.json"
  "examples/demo-service/business.json"
  "examples/events/new-lead.json"
  "examples/decisions/approve-proposal.json"
  "integrations/hermes/hermesops-shadow/SKILL.md"
  "templates/SOUL.md.template"
  "templates/AGENTS.md.template"
  "scripts/verify.sh"
  "tests/test_validation.py"
  "tests/test_provisioner.py"
  "tests/test_installer.py"
  "tests/test_locking.py"
  "tests/test_process_engine.py"
  "tests/test_process_io.py"
  "tests/test_process_cli.py"
  "tests/test_shadow_adapter.py"
  "tests/test_shadow_cli.py"
  "tests/test_shadow_io.py"
  "tests/test_shadow_skill.py"
  "tests/test_owner_console.py"
  "tests/test_owner_console_cli.py"
  "tests/test_pilot_templates.py"
  "tests/test_security.py"
  "tests/test_telegram_adapter.py"
  "tests/fixtures/telegram/message_update.json"
  "tests/test_cli.py"
  "runtime/tenants/.gitkeep"
)

for required_file in "${required_files[@]}"; do
  if [[ ! -f "${required_file}" ]]; then
    echo "missing required file: ${required_file}" >&2
    exit 1
  fi
done
