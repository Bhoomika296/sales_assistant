"""Tool schemas (provider-neutral JSON Schema) and a dispatcher.

The model sees only these read-only tools. The follow-up change tool is added in
the approval phase and can only *propose*; applying a change is not a model tool.
"""
from __future__ import annotations

from typing import Any

from ..approvals.service import ApprovalService
from ..data.playbook import Playbook
from ..data.repository import Repository
from .followups import get_overdue_followups
from .playbook_tool import consult_playbook
from .records import get_records
from .targets import get_target_progress

_REF = {"type": "string", "description": "Reference date YYYY-MM-DD. Omit to use the default 2026-12-11."}

TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "get_overdue_followups",
        "description": "List open opportunities whose follow-up date is strictly before the reference date, plus open ones with no follow-up date (unknown, not overdue).",
        "input_schema": {"type": "object", "properties": {"reference_date": _REF}},
    },
    {
        "name": "get_target_progress",
        "description": "Per-owner progress against the monthly target for the reference date's month, computed from Won records. Optionally filter to one owner (id or name).",
        "input_schema": {"type": "object", "properties": {"reference_date": _REF, "owner": {"type": "string"}}},
    },
    {
        "name": "get_records",
        "description": "Retrieve opportunity records by id, owner, stage, city or customer. Use for customer-specific questions.",
        "input_schema": {
            "type": "object",
            "properties": {
                "record_ids": {"type": "array", "items": {"type": "string"}},
                "owner": {"type": "string"},
                "stage": {"type": "string"},
                "city": {"type": "string"},
                "customer": {"type": "string", "description": "Customer id or part of the name"},
                "open_only": {"type": "boolean"},
                "unassigned_only": {"type": "boolean"},
            },
        },
    },
    {
        "name": "consult_playbook",
        "description": "Retrieve sales playbook guidance by topic or section number. Cite the returned section numbers in recommendations.",
        "input_schema": {"type": "object", "properties": {"topic": {"type": "string"}, "section": {"type": "string"}}},
    },
]


PROPOSE_SPEC: dict[str, Any] = {
    "name": "propose_followup_change",
    "description": "Propose a new follow-up date for an open opportunity. This ONLY creates a pending proposal for the user to approve or reject; "
                   "it never changes the record. After calling it, tell the user the change is not applied until they approve.",
    "input_schema": {
        "type": "object",
        "properties": {
            "record_id": {"type": "string"},
            "new_date": {"type": "string", "description": "YYYY-MM-DD"},
            "reason": {"type": "string"},
        },
        "required": ["record_id", "new_date"],
    },
}


class ToolRegistry:
    def __init__(self, repo: Repository, playbook: Playbook, approvals: ApprovalService | None = None):
        self.repo = repo
        self.playbook = playbook
        self.approvals = approvals
        self._impl = {
            "get_overdue_followups": lambda **kw: get_overdue_followups(repo, **kw),
            "get_target_progress": lambda **kw: get_target_progress(repo, **kw),
            "get_records": lambda **kw: get_records(repo, **kw),
            "consult_playbook": lambda **kw: consult_playbook(playbook, **kw),
        }
        if approvals is not None:
            self._impl["propose_followup_change"] = lambda **kw: self._propose(**kw)

    def _propose(self, record_id: str, new_date: str, reason: str = "") -> dict:
        p = self.approvals.propose(record_id, new_date, reason)
        return {
            "proposal": p.to_dict(),
            "applied": False,
            "message": "Pending user approval. The record has NOT been changed.",
        }

    @property
    def specs(self) -> list[dict[str, Any]]:
        return TOOL_SPECS + ([PROPOSE_SPEC] if self.approvals is not None else [])

    def call(self, name: str, arguments: dict | None) -> dict:
        """Run a tool. Errors are returned as data so the model can report them honestly."""
        impl = self._impl.get(name)
        if impl is None:
            return {"error": f"Unknown tool '{name}'"}
        try:
            return impl(**(arguments or {}))
        except (ValueError, TypeError) as exc:
            return {"error": str(exc)}
