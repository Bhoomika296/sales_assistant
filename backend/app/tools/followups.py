"""Overdue follow-up logic, per the data dictionary."""
from __future__ import annotations

from ..data.repository import Repository
from .common import UNTRUSTED_FIELDS, evidence_row, resolve_ref_date, iso


def get_overdue_followups(repo: Repository, reference_date: str | None = None) -> dict:
    """Open opportunities whose follow-up date is strictly before the reference date.

    Blank follow-up dates are unknown (not overdue) and are listed separately for review.
    Invalid dates and unknown stages are excluded from the calculation and reported.
    """
    ref = resolve_ref_date(reference_date)
    overdue, missing_date, excluded = [], [], []
    open_count = 0

    for rec in repo.all():
        if "deal_stage" in rec.issues:
            excluded.append({"record_id": rec.record_id, "reason": rec.issues["deal_stage"]})
            continue
        if not rec.is_open:
            continue
        open_count += 1
        if "next_follow_up_date" in rec.issues:
            excluded.append({"record_id": rec.record_id, "reason": f"next_follow_up_date: {rec.issues['next_follow_up_date']}"})
        elif rec.next_follow_up_date is None:
            missing_date.append(evidence_row(rec))
        elif rec.next_follow_up_date < ref:
            days = (ref - rec.next_follow_up_date).days
            extra = {"days_overdue": days}
            if not rec.is_assigned:
                extra["needs_assignment"] = True
            overdue.append(evidence_row(rec, **extra))

    overdue.sort(key=lambda r: (-r["days_overdue"], r["record_id"]))
    missing_date.sort(key=lambda r: r["record_id"])
    return {
        "reference_date": iso(ref),
        "rule": "open stage (not Won/Lost) and next_follow_up_date strictly before reference date; blank date = unknown, not overdue",
        "open_opportunities_checked": open_count,
        "overdue_count": len(overdue),
        "overdue": overdue,
        "missing_follow_up_date": missing_date,
        "excluded_from_calculation": excluded,
        "untrusted_fields": UNTRUSTED_FIELDS,
        "warnings": repo.load_warnings,
    }
