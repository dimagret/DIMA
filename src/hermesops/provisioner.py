from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from . import __version__
from .models import JsonObject, canonical_json, load_json_object
from .security import assert_safe_output_path, assert_within_directory
from .validation import validate_business_profile, validate_playbook


EXPECTED_FILES = (
    "SOUL.md",
    "AGENTS.md",
    "BUSINESS_PROFILE.json",
    "PLAYBOOK.json",
    "INSTALL_MANIFEST.json",
)


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def _render_soul(business: JsonObject, playbook: JsonObject) -> str:
    return (
        f"# {business['business_name']} Tenant\n\n"
        f"- Tenant ID: {business['tenant_id']}\n"
        f"- Vertical: {business['vertical']}\n"
        f"- Language: {business['language']}\n"
        f"- Timezone: {business['timezone']}\n"
        f"- Process: {playbook['process_type']}\n"
        "\n"
        "This package is configuration only. It is not installed into live Hermes.\n"
    )


def _render_agents(business: JsonObject, playbook: JsonObject) -> str:
    agents = ", ".join(str(agent) for agent in playbook["agents"])
    return (
        f"# Tenant Agents: {business['tenant_id']}\n\n"
        "- HermesOps runtime executes tenant configuration.\n"
        "- Codex changes code only through approved development tasks.\n"
        "- This package is draft-only until owner approval.\n"
        f"- Configured agents: {agents}\n"
    )


def _write_file(output_dir: Path, name: str, content: str) -> None:
    target = output_dir / name
    assert_within_directory(target, output_dir)
    target.write_text(content, encoding="utf-8")


def _manifest_without_generated_hashes(
    tenant_id: str,
    business_path: Path,
    playbook_path: Path,
) -> JsonObject:
    return {
        "tenant_id": tenant_id,
        "platform_version": __version__,
        "business_profile_sha256": sha256_file(business_path),
        "playbook_sha256": sha256_file(playbook_path),
        "generated_files": {},
        "source_paths": {
            "business": str(business_path),
            "playbook": str(playbook_path),
        },
    }


def provision_tenant(
    business_path: str | Path,
    playbook_path: str | Path,
    output_path: str | Path,
) -> dict[str, Any]:
    business_source = Path(business_path)
    playbook_source = Path(playbook_path)
    output_dir = assert_safe_output_path(output_path)

    business = validate_business_profile(load_json_object(business_source))
    playbook = validate_playbook(load_json_object(playbook_source))

    if output_dir.exists() and not output_dir.is_dir():
        raise ValueError(f"output path exists and is not a directory: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    for existing in output_dir.iterdir():
        if existing.name not in EXPECTED_FILES:
            raise ValueError(f"unexpected file in output directory: {existing.name}")
        if not existing.is_file():
            raise ValueError(f"unexpected directory in output directory: {existing.name}")

    _write_file(output_dir, "SOUL.md", _render_soul(business, playbook))
    _write_file(output_dir, "AGENTS.md", _render_agents(business, playbook))
    _write_file(output_dir, "BUSINESS_PROFILE.json", canonical_json(business))
    _write_file(output_dir, "PLAYBOOK.json", canonical_json(playbook))

    manifest = _manifest_without_generated_hashes(
        business["tenant_id"], business_source, playbook_source
    )
    manifest["generated_files"] = {
        name: sha256_file(output_dir / name)
        for name in EXPECTED_FILES
        if name != "INSTALL_MANIFEST.json"
    }
    _write_file(output_dir, "INSTALL_MANIFEST.json", canonical_json(manifest))
    return manifest
