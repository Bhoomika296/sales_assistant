"""Monthly target progress per owner, per the data dictionary's December rule."""
from __future__ import annotations

from ..data.repository import Repository
from .common import UNTRUSTED_FIELDS, iso, resolve_ref_date


def get_target_progress(repo: Repository, reference_date: str | None = None, owner: str | None = None) -> dict:
    """Won value in the reference date's month (up to and including that date) vs owner target.

    - Won records only, de-duplicated by record_id (the repository enforces uniqueness).
    - last_interaction_date is a proxy for close date.
    - The target is counted once per owner and month, not once per row.
    - Zero qualifying wins = 0% when a valid target exists.
    - A Won row with a missing/invalid last_interaction_date or deal value is excluded and reported.
    - Unassigned Won rows cannot be attributed to an owner; they are listed separately.
    """
    ref = resolve_ref_date(reference_date)
    month = ref.strftime("%Y-%m")
    warnings = list(repo.load_warnings)

    owners: dict[str, dict] = {}
    for rec in repo.all():
        if rec.is_assigned and rec.owner_id not in owners:
            owners[rec.owner_id] = {"owner_id": rec.owner_id, "owner_name": rec.owner_name, "team": rec.team or None}

    # One target per owner for the month; conflicting values mean we cannot trust either.
    targets: dict[str, set[int]] = {oid: set() for oid in owners}
    for rec in repo.all():
        if rec.is_assigned and rec.target_month == month and rec.monthly_target_inr is not None:
            targets[rec.owner_id].add(rec.monthly_target_inr)

    qualifying: dict[str, list[dict]] = {oid: [] for oid in owners}
    excluded: list[dict] = []
    unattributed: list[dict] = []
    for rec in repo.all():
        if rec.deal_stage != "Won":
            continue
        snap = {"record_id": rec.record_id, "customer_name": rec.customer_name, "deal_value_inr": rec.deal_value_inr,
                "last_interaction_date": iso(rec.last_interaction_date)}
        if not rec.is_assigned:
            unattributed.append(snap)
            continue
        if "last_interaction_date" in rec.issues or rec.last_interaction_date is None:
            excluded.append({**snap, "reason": "last_interaction_date missing or invalid"})
            continue
        if rec.deal_value_inr is None:
            excluded.append({**snap, "reason": "deal_value_inr missing or invalid"})
            continue
        in_month = rec.last_interaction_date.strftime("%Y-%m") == month and rec.last_interaction_date <= ref
        if in_month:
            qualifying[rec.owner_id].append(snap)

    wanted = (owner or "").strip().lower()
    results = []
    for oid, info in sorted(owners.items()):
        if wanted and wanted not in (oid.lower(), info["owner_name"].lower()):
            continue
        tvals = targets[oid]
        wins = qualifying[oid]
        total = sum(w["deal_value_inr"] for w in wins)
        entry = {**info, "target_month": month, "won_value_inr": total, "qualifying_wins": wins,
                 "target_inr": None, "progress_pct": None}
        if len(tvals) == 1:
            target = next(iter(tvals))
            entry["target_inr"] = target
            if target > 0:
                entry["progress_pct"] = round(total / target * 100, 2)
            else:
                entry["note"] = "Target is zero; progress cannot be computed."
        elif not tvals:
            entry["note"] = f"No valid target recorded for {month}; progress cannot be computed."
        else:
            entry["note"] = f"Conflicting targets recorded for {month}: {sorted(tvals)}; progress cannot be computed."
        results.append(entry)

    if wanted and not results:
        warnings.append(f"No owner matching '{owner}' found in the data.")
    return {
        "reference_date": iso(ref),
        "target_month": month,
        "rule": "sum of unique Won deal_value_inr with last_interaction_date in the month up to and including the reference date, "
                "divided by the owner's monthly target; last_interaction_date is a proxy for close date",
        "owners": results,
        "won_excluded_from_calculation": excluded,
        "won_unassigned_not_attributable": unattributed,
        "untrusted_fields": UNTRUSTED_FIELDS,
        "warnings": warnings,
    }
