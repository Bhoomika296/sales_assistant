"""In-memory store for sales records, parsed and validated per the data dictionary.

Data is loaded from CSV once at startup. Edits (follow-up date changes) live in
memory only and are lost on restart; the CSV on disk is never modified.
"""
from __future__ import annotations

import csv
import re
import threading
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

OPEN_STAGES = ("New", "Contacted", "Qualified", "Proposal Sent", "Negotiation")
CLOSED_STAGES = ("Won", "Lost")
ALL_STAGES = OPEN_STAGES + CLOSED_STAGES

_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_date(value: str) -> tuple[date | None, str | None]:
    """Return (date, problem). Blank is (None, None): unknown, not invalid."""
    v = (value or "").strip()
    if not v:
        return None, None
    if not _ISO.match(v):
        return None, f"invalid date '{v}'"
    try:
        return date.fromisoformat(v), None
    except ValueError:
        return None, f"invalid date '{v}'"


def _parse_int(value: str) -> tuple[int | None, str | None]:
    v = (value or "").strip()
    if not v:
        return None, None
    try:
        n = int(v)
    except ValueError:
        return None, f"invalid number '{v}'"
    return (n, None) if n >= 0 else (None, f"invalid number '{v}'")


@dataclass(frozen=True)
class Record:
    record_id: str
    customer_id: str
    customer_name: str
    city: str
    owner_id: str
    owner_name: str
    team: str
    deal_stage: str
    deal_value_inr: int | None
    created_date: date | None
    last_interaction_date: date | None
    next_follow_up_date: date | None
    monthly_target_inr: int | None
    target_month: str
    notes: str
    # Data-quality problems found while parsing, keyed by field name.
    issues: dict[str, str] = field(default_factory=dict)

    @property
    def is_open(self) -> bool:
        return self.deal_stage in OPEN_STAGES

    @property
    def is_assigned(self) -> bool:
        return bool(self.owner_id)


def _build_record(row: dict[str, str]) -> Record:
    issues: dict[str, str] = {}

    def d(name: str) -> date | None:
        parsed, problem = parse_date(row.get(name, ""))
        if problem:
            issues[name] = problem
        return parsed

    def n(name: str) -> int | None:
        parsed, problem = _parse_int(row.get(name, ""))
        if problem:
            issues[name] = problem
        return parsed

    g = lambda k: (row.get(k) or "").strip()  # noqa: E731
    stage = g("deal_stage")
    if stage not in ALL_STAGES:
        issues["deal_stage"] = f"unknown stage '{stage}'"
    return Record(
        record_id=g("record_id"),
        customer_id=g("customer_id"),
        customer_name=g("customer_name"),
        city=g("city"),
        owner_id=g("owner_id"),
        owner_name=g("owner_name"),
        team=g("team"),
        deal_stage=stage,
        deal_value_inr=n("deal_value_inr"),
        created_date=d("created_date"),
        last_interaction_date=d("last_interaction_date"),
        next_follow_up_date=d("next_follow_up_date"),
        monthly_target_inr=n("monthly_target_inr"),
        target_month=g("target_month"),
        notes=g("notes"),
        issues=issues,
    )


class Repository:
    def __init__(self, records: list[Record], load_warnings: list[str] | None = None):
        self._records: dict[str, Record] = {}
        self.load_warnings: list[str] = list(load_warnings or [])
        self._lock = threading.Lock()
        for r in records:
            if not r.record_id:
                self.load_warnings.append("Skipped a row with no record_id.")
            elif r.record_id in self._records:
                # record_id is documented as unique; keep the first, report the rest.
                self.load_warnings.append(f"Duplicate record_id {r.record_id} ignored (first row kept).")
            else:
                self._records[r.record_id] = r

    @classmethod
    def from_csv(cls, path: Path) -> "Repository":
        with open(path, newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh))
        return cls([_build_record(r) for r in rows])

    def all(self) -> list[Record]:
        with self._lock:
            return list(self._records.values())

    def get(self, record_id: str) -> Record | None:
        with self._lock:
            return self._records.get((record_id or "").strip().upper())

    def update_followup(self, record_id: str, new_date: date) -> tuple[date | None, date]:
        """Apply a follow-up date change. Caller must have obtained user approval."""
        with self._lock:
            rec = self._records.get(record_id)
            if rec is None:
                raise KeyError(f"Unknown record {record_id}")
            old = rec.next_follow_up_date
            issues = {k: v for k, v in rec.issues.items() if k != "next_follow_up_date"}
            self._records[record_id] = replace(rec, next_follow_up_date=new_date, issues=issues)
            return old, new_date
