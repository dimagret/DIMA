from __future__ import annotations

from typing import Protocol


class ProposalProvider(Protocol):
    def draft_proposal(self, request: dict) -> dict:
        ...

    def brief_question(self, missing_field: str, context: dict) -> dict:
        ...


class DeterministicSandboxProvider:
    def draft_proposal(self, request: dict) -> dict:
        lead_id = str(request["lead_id"])
        revision = int(request["revision"])
        brief = request.get("brief", {})
        fields = brief.get("fields", {}) if isinstance(brief, dict) else {}
        service = fields.get("service", "")
        return {
            "draft_id": f"draft-{lead_id}-{revision:03d}",
            "request_id": f"proposal-request-{lead_id}-{revision:03d}",
            "revision": revision,
            "title": f"Proposal for {service}",
            "summary": "Deterministic sandbox proposal draft.",
            "approval_status": "pending",
        }

    def brief_question(self, missing_field: str, context: dict) -> dict:
        lead_id = str(context.get("lead_id", "lead"))
        return {
            "missing_field": missing_field,
            "prompt": f"Please provide {missing_field} for {lead_id}.",
        }
