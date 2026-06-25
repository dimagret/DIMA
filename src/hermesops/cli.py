from __future__ import annotations

import argparse
import sys

from .decision_identity import canonical_confirmation_path, canonical_event_path, resolve_canonical_artifact_path
from .models import load_json_object
from .installer import apply_install_plan, create_install_plan, rollback_install
from .owner_console import confirm_selection, select_option
from .process_engine import run_process
from .process_io import canonical_json_bytes, current_repo_root
from .provisioner import provision_tenant
from .shadow_adapter import apply_owner_decision, generate_shadow_preview
from .shadow_io import atomic_write_file
from .validation import validate_business_profile, validate_playbook


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hermesops")
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser("validate")
    validate.add_argument("--business", required=True)
    validate.add_argument("--playbook", required=True)

    provision = subparsers.add_parser("provision")
    provision.add_argument("--business", required=True)
    provision.add_argument("--playbook", required=True)
    provision.add_argument("--output", required=True)

    install_plan = subparsers.add_parser("install-plan")
    install_plan.add_argument("--package", required=True)
    install_plan.add_argument("--runtime-root", required=True)
    install_plan.add_argument("--output", required=True)

    install_apply = subparsers.add_parser("install-apply")
    install_apply.add_argument("--plan-dir", required=True)

    rollback_apply = subparsers.add_parser("rollback-apply")
    rollback_apply.add_argument("--plan-dir", required=True)

    process_run = subparsers.add_parser("process-run")
    process_run.add_argument("--tenant-root", required=True)
    process_run.add_argument("--event", required=True)
    process_run.add_argument("--workspace", required=True)

    shadow_preview = subparsers.add_parser("shadow-preview")
    shadow_preview.add_argument("--workspace", required=True)
    shadow_preview.add_argument("--output", required=True)

    owner_decision = subparsers.add_parser("owner-decision")
    owner_decision.add_argument("--workspace", required=True)
    owner_decision.add_argument("--preview-dir", required=True)
    owner_decision.add_argument("--decision", required=True)
    owner_decision.add_argument("--output-event", required=True)

    owner_select = subparsers.add_parser("owner-select")
    owner_select.add_argument("--workspace", required=True)
    owner_select.add_argument("--preview-dir", required=True)
    owner_select.add_argument("--option-id", required=True)
    owner_select.add_argument("--decision-id", required=True)
    owner_select.add_argument("--occurred-at", required=True)
    owner_select.add_argument("--confirmation-output")
    owner_select.add_argument("--confirmation-output-dir")
    owner_select.add_argument("--audit-log", default="runtime/shadow-events/OWNER_CONSOLE_AUDIT.jsonl")

    owner_confirm = subparsers.add_parser("owner-confirm")
    owner_confirm.add_argument("--workspace", required=True)
    owner_confirm.add_argument("--preview-dir", required=True)
    owner_confirm.add_argument("--confirmation", required=True)
    owner_confirm.add_argument("--confirmation-id", required=True)
    owner_confirm.add_argument("--output-event")
    owner_confirm.add_argument("--output-dir")
    owner_confirm.add_argument("--audit-log", default="runtime/shadow-events/OWNER_CONSOLE_AUDIT.jsonl")
    return parser


def run(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            validate_business_profile(load_json_object(args.business))
            validate_playbook(load_json_object(args.playbook))
            print("validation ok")
            return 0
        if args.command == "provision":
            manifest = provision_tenant(args.business, args.playbook, args.output)
            print(f"provision ok: {manifest['tenant_id']}")
            return 0
        if args.command == "install-plan":
            plan = create_install_plan(args.package, args.runtime_root, args.output)
            print(f"install plan ok: {plan['tenant_id']}")
            return 0
        if args.command == "install-apply":
            receipt = apply_install_plan(args.plan_dir)
            print(f"install apply ok: {receipt['tenant_id']}")
            return 0
        if args.command == "rollback-apply":
            rollback = rollback_install(args.plan_dir)
            print(f"rollback apply ok: {rollback['tenant_id']}")
            return 0
        if args.command == "process-run":
            result = run_process(args.tenant_root, args.event, args.workspace)
            if result.get("message") == "duplicate_event_ignored":
                print("duplicate_event_ignored")
            else:
                print(f"process run ok: {result['event_id']} {result['status']}")
            return 0
        if args.command == "shadow-preview":
            result = generate_shadow_preview(args.workspace, args.output)
            print(f"shadow preview ok: {result['preview_id']}")
            return 0
        if args.command == "owner-decision":
            result = apply_owner_decision(
                args.workspace,
                args.preview_dir,
                args.decision,
                args.output_event,
            )
            if result.get("message") == "duplicate_decision_ignored":
                print("duplicate_decision_ignored")
            else:
                print(f"owner decision ok: {result['event_id']}")
            return 0
        if args.command == "owner-select":
            result = select_option(
                args.workspace,
                args.preview_dir,
                args.option_id,
                args.decision_id,
                args.occurred_at,
                args.audit_log,
            )
            repo_root = current_repo_root()
            confirmation_output = args.confirmation_output_dir or args.confirmation_output
            if not confirmation_output:
                raise ValueError("confirmation output is required")
            confirmation_path = resolve_canonical_artifact_path(
                confirmation_output,
                canonical_confirmation_path(result["confirmation"]["confirmation_id"]),
                repo_root,
                "confirmation-output",
                "confirmation path must use confirmation_id",
            )
            atomic_write_file(confirmation_path, canonical_json_bytes(result["confirmation"]))
            print(f"owner selection ok: {result['confirmation']['confirmation_id']} {confirmation_path.relative_to(repo_root).as_posix()}")
            return 0
        if args.command == "owner-confirm":
            output_event = args.output_dir or args.output_event
            if not output_event:
                raise ValueError("event output is required")
            result = confirm_selection(
                args.workspace,
                args.preview_dir,
                load_json_object(args.confirmation),
                args.confirmation_id,
                output_event,
                args.audit_log,
            )
            if result.get("message") == "duplicate_decision_ignored":
                print("duplicate_decision_ignored")
            else:
                print(f"owner confirmation ok: {result['event_id']}")
            return 0
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    parser.error("unknown command")
    return 2


def main() -> None:
    raise SystemExit(run())


if __name__ == "__main__":
    main()
