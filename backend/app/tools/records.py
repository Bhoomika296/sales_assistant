"""Record lookup tools."""
from __future__ import annotations

from ..data.repository import Repository
from .common import UNTRUSTED_FIELDS, evidence_row


def get_records(
    repo: Repository,
    record_ids: list[str] | None = None,
    owner: str | None = None,
    stage: str | None = None,
    city: str | None = None,
    customer: str | None = None,
    open_only: bool = False,
    unassigned_only: bool = False,
) -> dict:
    """Filter records. All filters are optional and combined with AND."""
    ids = {i.strip().upper() for i in (record_ids or [])}
    matches = []
    for rec in repo.all():
        if ids and rec.record_id.upper() not in ids:
            continue
        if owner and owner.lower() not in (rec.owner_id.lower(), rec.owner_name.lower()):
            continue
        if stage and rec.deal_stage.lower() != stage.strip().lower():
            continue
        if city and rec.city.lower() != city.strip().lower():
            continue
        if customer and customer.lower() not in (rec.customer_id.lower(), rec.customer_name.lower()) \
                and customer.lower() not in rec.customer_name.lower():
            continue
        if open_only and not rec.is_open:
            continue
        if unassigned_only and rec.is_assigned:
            continue
        matches.append(evidence_row(rec))
    result = {"count": len(matches), "records": matches, "untrusted_fields": UNTRUSTED_FIELDS,
              "warnings": repo.load_warnings}
    if ids:
        missing = sorted(ids - {m["record_id"].upper() for m in matches})
        if missing:
            result["not_found"] = missing
    if not matches:
        result["message"] = "No records match these filters; do not guess."
    return result
