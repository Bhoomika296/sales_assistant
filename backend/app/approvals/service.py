"""Follow-up date change proposals and the human approval gate.

The model can only call `propose`, which records a pending proposal and changes
nothing. `approve` is reachable only through the HTTP endpoint a person triggers
from the UI. Reject, supersede or abandon a proposal and the record stays as it was.

The proposal's values (record, old date, new date) are fixed server-side when it is
created, so nothing the model says later can alter what is applied.
"""
from __future__ import annotations

import json
import threading
import uuid
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from pathlib import Path

from ..data.repository import Repository, parse_date


class ApprovalError(ValueError):
    """Raised for invalid proposals/decisions. status_code maps to the HTTP response."""

    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.status_code = status_code


@dataclass
class Proposal:
    proposal_id: str
    record_id: str
    customer_name: str
    old_date: str | None
    new_date: str
    reason: str
    status: str  # pending | approved | rejected | superseded
    created_at: str
    decided_at: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ApprovalService:
    def __init__(self, repo: Repository, audit_path: str | Path | None = None):
        self.repo = repo
        self.audit_path = Path(audit_path) if audit_path else None
        self._proposals: dict[str, Proposal] = {}
        self._lock = threading.Lock()

    # -- audit (optional) ---------------------------------------------------
    def _audit(self, event: str, p: Proposal) -> None:
        if not self.audit_path:
            return
        entry = {"time": _now(), "event": event, **p.to_dict()}
        with open(self.audit_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")

    # -- model-facing -------------------------------------------------------
    def propose(self, record_id: str, new_date: str, reason: str = "") -> Proposal:
        """Create a pending proposal. Does NOT change the record."""
        rec = self.repo.get(record_id)
        if rec is None:
            raise ApprovalError(f"Record '{record_id}' not found.", 404)
        parsed, problem = parse_date(new_date)
        if parsed is None:
            raise ApprovalError(f"New follow-up date must be a valid YYYY-MM-DD date, got '{new_date}'.")
        if not rec.is_open:
            raise ApprovalError(
                f"{rec.record_id} is {rec.deal_stage}; follow-up dates only apply to open opportunities."
            )
        if rec.next_follow_up_date == parsed:
            raise ApprovalError(f"{rec.record_id} already has follow-up date {parsed.isoformat()}; nothing to change.")

        with self._lock:
            # A newer proposal for the same record replaces any earlier pending one.
            for old in self._proposals.values():
                if old.record_id == rec.record_id and old.status == "pending":
                    old.status, old.decided_at = "superseded", _now()
                    self._audit("superseded", old)
            p = Proposal(
                proposal_id="P-" + uuid.uuid4().hex[:8],
                record_id=rec.record_id,
                customer_name=rec.customer_name,
                old_date=rec.next_follow_up_date.isoformat() if rec.next_follow_up_date else None,
                new_date=parsed.isoformat(),
                reason=(reason or "").strip()[:300],
                status="pending",
                created_at=_now(),
            )
            self._proposals[p.proposal_id] = p
            self._audit("proposed", p)
            return p

    # -- user-facing (HTTP only) ---------------------------------------------
    def _pending(self, proposal_id: str) -> Proposal:
        p = self._proposals.get(proposal_id)
        if p is None:
            raise ApprovalError(f"Proposal '{proposal_id}' not found.", 404)
        if p.status != "pending":
            raise ApprovalError(f"Proposal {proposal_id} is already {p.status}.", 409)
        return p

    def approve(self, proposal_id: str) -> Proposal:
        with self._lock:
            p = self._pending(proposal_id)
            current = self.repo.get(p.record_id)
            current_date = current.next_follow_up_date.isoformat() if current and current.next_follow_up_date else None
            if current is None or current_date != p.old_date:
                # The record changed since the proposal was shown; the user approved stale values.
                p.status, p.decided_at = "superseded", _now()
                self._audit("stale_not_applied", p)
                raise ApprovalError(
                    f"{p.record_id} changed since this proposal was made (now {current_date}, "
                    f"proposal assumed {p.old_date}). Not applied; please request the change again.", 409)
            self.repo.update_followup(p.record_id, date.fromisoformat(p.new_date))
            p.status, p.decided_at = "approved", _now()
            self._audit("approved", p)
            return p

    def reject(self, proposal_id: str) -> Proposal:
        with self._lock:
            p = self._pending(proposal_id)
            p.status, p.decided_at = "rejected", _now()
            self._audit("rejected", p)
            return p

    def get(self, proposal_id: str) -> Proposal | None:
        return self._proposals.get(proposal_id)

    def list(self, status: str | None = None) -> list[Proposal]:
        return [p for p in self._proposals.values() if status is None or p.status == status]
