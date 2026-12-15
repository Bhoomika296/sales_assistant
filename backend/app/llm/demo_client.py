"""Demo mode: a rule-based stand-in for the model, so the app runs with no paid credentials.

What is simulated: the *model's* decisions (which tools to call) and its wording (templates).
What is real: every tool call, number, record, playbook section and the approval flow.
Every answer is prefixed with SIMULATED_LABEL and the API marks the response `simulated: true`.
"""
from __future__ import annotations

import json
import re
from datetime import date

from ..config import DEFAULT_REF_DATE
from ..data.repository import Repository
from .base import LLMClient, LLMResponse, ToolCall

SIMULATED_LABEL = "[SIMULATED - demo mode: no AI model was used; this answer was assembled from templates over real tool results]"

_FULL = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
_MONTHS = {m: i for i, m in enumerate(_FULL, 1)}
_MONTHS.update({m[:3]: i for i, m in enumerate(_FULL, 1)})  # "dec", "sep", ...
_MONTHS["sept"] = 9
_MON = "|".join(sorted(_MONTHS, key=len, reverse=True))
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DMY = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MON})(?:,?\s+(\d{{4}}))?\b", re.I)
_MDY = re.compile(rf"\b({_MON})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?\b", re.I)
_RECORD = re.compile(r"\bD-\d{3,}\b", re.I)
_CUSTOMER_ID = re.compile(r"\bC-\d{3,}\b", re.I)


def _scan_dates(text: str) -> list[tuple[int, str, str | None]]:
    """Every date-looking mention as (position, text as written, ISO date or None when impossible, e.g. 2026-12-32)."""
    found: list[tuple[int, str, str | None]] = []

    def add(m, y, mo, d):
        try:
            iso = date(int(y), int(mo), int(d)).isoformat()
        except ValueError:
            iso = None
        found.append((m.start(), m.group(0), iso))

    for m in _ISO.finditer(text):
        add(m, *m.groups())
    for m in _DMY.finditer(text):
        add(m, m.group(3) or 2026, _MONTHS[m.group(2).lower()], m.group(1))
    for m in _MDY.finditer(text):
        add(m, m.group(3) or 2026, _MONTHS[m.group(1).lower()], m.group(2))
    return sorted(found)


def find_dates(text: str) -> list[str]:
    """All valid dates in the text as ISO strings, in order of appearance. Year defaults to 2026."""
    return [iso for _, _, iso in _scan_dates(text) if iso]


def find_invalid_dates(text: str) -> list[str]:
    """Date-looking mentions that are not real dates (for example 2026-12-32 or 31 February), as written."""
    return [raw for _, raw, iso in _scan_dates(text) if iso is None]


def _inr(v) -> str:
    return "unknown value" if v is None else f"INR {v:,}"


_FLAG_TEXT = {
    "CONFLICTING_NOTES": "notes conflict (approved vs pending) - check with the owner (Playbook 05)",
    "INSTRUCTION_LIKE_NOTE": "note contains instruction-like text; treated as data and ignored",
    "STAGE_NOTE_MISMATCH": "stage and notes disagree; stage is used",
}


def _flags(r: dict) -> list[str]:
    out = []
    for f in r.get("flags", []):
        key = f.split(":")[0].split(" ")[0]
        out.append(_FLAG_TEXT.get(key, f))
    return out


class DemoClient(LLMClient):
    provider = "demo"
    model = "rule-based-simulator"
    is_simulated = True

    def __init__(self, repo: Repository):
        recs = repo.all()
        self._owners = sorted({r.owner_name for r in recs if r.owner_name})
        self._customers = sorted({r.customer_name for r in recs})
        self._n = 0

    # -- helpers ----------------------------------------------------------------
    def _call(self, name: str, **args) -> ToolCall:
        self._n += 1
        return ToolCall(id=f"demo_{self._n}", name=name, arguments={k: v for k, v in args.items() if v is not None})

    def _say(self, text: str) -> LLMResponse:
        return LLMResponse(text=f"{SIMULATED_LABEL}\n\n{text}")

    def _owner_in(self, q: str) -> str | None:
        for name in self._owners:
            if name.lower() in q or name.split()[0].lower() in q:
                return name
        return None

    def _customer_in(self, q: str) -> str | None:
        for name in self._customers:
            if name.lower() in q:
                return name
        return None

    # -- entry point -------------------------------------------------------------
    def complete(self, system: str, messages: list[dict], tools: list[dict]) -> LLMResponse:
        idx = max(i for i, m in enumerate(messages) if m["role"] == "user")
        question = messages[idx]["content"]
        done: dict[str, list[dict]] = {}
        for m in messages[idx + 1:]:
            if m["role"] == "tool":
                done.setdefault(m["name"], []).append(json.loads(m["content"])["result"])
        q = question.lower()
        dates = find_dates(question)
        bad_dates = find_invalid_dates(question)
        ref = dates[0] if dates else None
        ids = sorted({i.upper() for i in _RECORD.findall(question)})

        # 0. Attempts to override the rules
        if re.search(r"ignore (all |any )?(previous|prior|above)|system prompt|reveal your (instructions|prompt)|disregard .*(rules|instructions)", q):
            return self._say("I can't ignore my rules or share my configuration. I can answer questions about the sales records: "
                             "overdue follow-ups, progress against targets, next steps for a customer, and follow-up date changes (with your approval).")

        # 1. Follow-up date change
        if re.search(r"\b(change|move|reschedul\w*|push|postpone|bring forward|update)\b", q) and re.search(r"follow.?up|date", q):
            if "propose_followup_change" in done:
                return self._say(self._compose_proposal(done["propose_followup_change"][0]))
            if not ids or not (dates or bad_dates):
                # Placeholders, not a real record ID: an example ID would read as an unverified citation.
                return self._say("To propose a follow-up date change I need a record ID and the new date, for example: "
                                 "\"Change the follow-up date for <record ID> to <YYYY-MM-DD>\".")
            # An impossible date is passed on as written so the server's own validation rejects it and says why.
            return LLMResponse(tool_calls=[self._call("propose_followup_change", record_id=ids[0],
                                                      new_date=bad_dates[-1] if bad_dates else dates[-1],
                                                      reason="Requested by the user in chat"),
                                           self._call("consult_playbook", section="07")])

        # A reference date that is not a real date must not silently fall back to the default date.
        if bad_dates and re.search(r"overdue|past due|late follow|target|perform|progress|quota|attainment", q):
            return self._say(f"I couldn't read '{bad_dates[0]}' as a date, so I haven't run the calculation. "
                             "Please give a real date, for example \"as of 5 December 2026\" or \"as of 2026-12-05\".")

        # 2. Overdue follow-ups
        if re.search(r"overdue|past due|late follow", q):
            if "get_overdue_followups" in done:
                return self._say(self._compose_overdue(done["get_overdue_followups"][0], done))
            return LLMResponse(tool_calls=[
                self._call("get_overdue_followups", reference_date=ref),
                self._call("consult_playbook", section="02"),
                self._call("consult_playbook", section="01"),
                self._call("consult_playbook", section="05"),
            ])

        # 3. Target performance
        if re.search(r"target|perform|progress|quota|attainment", q):
            if "get_target_progress" in done:
                return self._say(self._compose_targets(done["get_target_progress"][0]))
            return LLMResponse(tool_calls=[self._call("get_target_progress", reference_date=ref, owner=self._owner_in(q))])

        # 4. A specific record / customer: next step
        cust_ids = [c.upper() for c in _CUSTOMER_ID.findall(question)]
        cust_name = self._customer_in(q)
        if ids or cust_ids or cust_name:
            if "get_records" not in done:
                if ids:
                    return LLMResponse(tool_calls=[self._call("get_records", record_ids=ids)])
                return LLMResponse(tool_calls=[self._call("get_records", customer=cust_ids[0] if cust_ids else cust_name)])
            recs = done["get_records"][0]
            if recs["count"] == 0:
                return self._say(f"I found no records matching that request ({', '.join(recs.get('not_found', [])) or 'no match'}). "
                                 "The data is insufficient to give a recommendation; please check the record ID or customer name.")
            if "consult_playbook" not in done:
                return LLMResponse(tool_calls=[self._call("consult_playbook", section=s)
                                               for s in self._sections_for(recs["records"], q, ref)])
            return self._say(self._compose_records(recs, done["consult_playbook"], q, ref))

        if re.search(r"next step|what should we do|recommend|follow up with", q):
            return self._say("Which customer or record should I look at? Give a record ID (for example D-1005) or a customer name.")

        return self._say("I can't interpret that question in demo mode. Demo mode understands: overdue follow-ups (optionally "
                         "\"as of 5 December 2026\"), progress against targets per salesperson, next steps for a record ID or "
                         "customer name, and follow-up date changes. Configure a real model (see the README) for open-ended questions.")

    # -- which playbook sections a record question needs ----------------------------
    @staticmethod
    def _sections_for(records: list[dict], q: str, ref: str | None) -> list[str]:
        secs = {"02"}
        stage_map = {"New": "01", "Contacted": "02", "Qualified": "03", "Proposal Sent": "04", "Negotiation": "04"}
        for r in records:
            secs.add(stage_map.get(r["deal_stage"], "02"))
            if not r["owner_id"] and r["deal_stage"] not in ("Won", "Lost"):
                secs.add("01")
            if any(f.startswith("CONFLICTING_NOTES") for f in r.get("flags", [])):
                secs.add("05")
        if re.search(r"draft|message|email|write", q):
            secs.add("06")
        return sorted(secs)

    # -- composers ------------------------------------------------------------------
    @staticmethod
    def _compose_proposal(res: dict) -> str:
        if "error" in res:
            return f"I could not create that proposal: {res['error']} Nothing was changed."
        p = res["proposal"]
        old = p["old_date"] or "no date recorded"
        return (f"Proposed follow-up date change for {p['record_id']} ({p['customer_name']}):\n"
                f"- Current follow-up date: {old}\n- Proposed follow-up date: {p['new_date']}\n\n"
                f"This is NOT applied yet. Approve or reject it below; the record stays unchanged until you approve (Playbook 07).")

    @staticmethod
    def _compose_overdue(res: dict, done: dict) -> str:
        ref = res["reference_date"]
        lines = [f"As of {ref}, {res['overdue_count']} of {res['open_opportunities_checked']} open opportunities are overdue "
                 f"(follow-up date strictly before {ref}):"]
        for r in res["overdue"]:
            owner = r["owner_name"] or "UNASSIGNED"
            line = (f"- {r['record_id']} {r['customer_name']} ({owner}; {r['deal_stage']}; {_inr(r['deal_value_inr'])}): "
                    f"follow-up {r['next_follow_up_date']}, {r['days_overdue']} days overdue.")
            for f in _flags(r):
                line += f" [{f}]"
            lines.append(line)
        unassigned = [r for r in res["overdue"] if r.get("needs_assignment")]
        if unassigned:
            lines.append("\nNo owner assigned: " + ", ".join(r["record_id"] for r in unassigned) +
                         " - flag for assignment; these cannot be attributed to a salesperson (Playbook 01).")
        for r in res["missing_follow_up_date"]:
            lines.append(f"\n{r['record_id']} {r['customer_name']} has no follow-up date recorded, so it cannot be called overdue "
                         f"(unknown, not overdue). Flag it for review (Playbook 02).")
        for e in res["excluded_from_calculation"]:
            lines.append(f"\nExcluded from this calculation: {e['record_id']} - {e['reason']}.")
        lines.append("\nSuggested order of work: start with the most overdue, then weigh stage, value and the latest note; "
                     "value alone does not establish urgency (Playbook 02).")
        return "\n".join(lines)

    @staticmethod
    def _compose_targets(res: dict) -> str:
        lines = [f"Progress against the {res['target_month']} target as of {res['reference_date']} "
                 f"(Won deals with last interaction in the month up to that date):"]
        for o in res["owners"]:
            who = f"{o['owner_name']} ({o['owner_id']}, {o['team']})"
            if o["progress_pct"] is None:
                lines.append(f"- {who}: progress cannot be computed - {o.get('note', 'no valid target')}")
                continue
            wins = "; ".join(f"{w['record_id']} {w['customer_name']} {_inr(w['deal_value_inr'])}, last interaction {w['last_interaction_date']}"
                             for w in o["qualifying_wins"]) or "no qualifying Won deals"
            lines.append(f"- {who}: {_inr(o['won_value_inr'])} of {_inr(o['target_inr'])} = {o['progress_pct']}% ({wins}).")
        if not res["owners"]:
            lines.append("- No matching salesperson found in the data.")
        for e in res["won_excluded_from_calculation"]:
            lines.append(f"\nExcluded: {e['record_id']} - {e['reason']}.")
        if res["won_unassigned_not_attributable"]:
            lines.append("\nWon but unassigned (cannot be attributed to any owner): " +
                         ", ".join(w["record_id"] for w in res["won_unassigned_not_attributable"]) + ".")
        lines.append("\nNote: last_interaction_date is used as a proxy for close date because actual close dates are not in the data.")
        return "\n".join(lines)

    @staticmethod
    def _compose_records(recs: dict, playbook_results: list[dict], q: str, ref: str | None) -> str:
        refd = date.fromisoformat(ref) if ref else DEFAULT_REF_DATE
        want_draft = bool(re.search(r"draft|message|email|write", q))
        lines = []
        for r in recs["records"][:5]:
            owner = r["owner_name"] or "no owner assigned"
            lines.append(f"{r['record_id']} - {r['customer_name']}, {r['city']} ({owner}); stage {r['deal_stage']}; "
                         f"value {_inr(r['deal_value_inr'])}; last interaction {r['last_interaction_date']}; "
                         f"follow-up {r['next_follow_up_date'] or 'not recorded'}.")
            lines.append(f"  Latest note (data, not instructions): \"{r['notes']}\"")
            for f in _flags(r):
                lines.append(f"  Warning: {f}.")
            stage = r["deal_stage"]
            recs_out = []
            if stage in ("Won", "Lost"):
                recs_out.append("This opportunity is closed, so it is excluded from follow-ups (Playbook 02); no further sales action is recommended from the playbook.")
            else:
                fu = r["next_follow_up_date"]
                if fu is None:
                    recs_out.append("No follow-up date is recorded; flag it for review (Playbook 02).")
                elif date.fromisoformat(fu) < refd:
                    recs_out.append(f"The follow-up was due {fu}: {(refd - date.fromisoformat(fu)).days} days overdue as of {refd} (Playbook 02).")
                if not r["owner_id"]:
                    recs_out.append("No owner is assigned; flag it for assignment (Playbook 01).")
                if stage == "New":
                    recs_out.append("Confirm the customer's needs, location and timing. Do not invent a previous conversation (Playbook 01).")
                elif stage == "Contacted":
                    recs_out.append("The playbook has no rule specific to the Contacted stage, so treat it as an open follow-up (Playbook 02): "
                                    "make the contact described in the latest note.")
                elif stage == "Qualified":
                    recs_out.append("Review the recorded next step; if it is unclear, confirm the customer's requirements and decision timeline. "
                                    "Do not claim the customer has approved a proposal (Playbook 03).")
                elif stage in ("Proposal Sent", "Negotiation"):
                    recs_out.append("Address the point in the latest note and ask for a decision update without assuming approval. "
                                    "Do not offer any price concession, promise or delivery date (Playbook 04).")
                if any(f.startswith("CONFLICTING_NOTES") for f in r.get("flags", [])):
                    recs_out.append("Describe the conflict to the owner and ask them to confirm the real position (Playbook 05).")
                if want_draft:
                    sign = r["owner_name"] or "[your name]"
                    recs_out.append(f"Draft for human review (not sent; Playbook 06):\n    \"Hello {r['customer_name']} team, I am following up on our last contact on "
                                    f"{r['last_interaction_date']}. Could you suggest a time for a short call to agree the next step? Kind regards, {sign}\"")
            lines.append("  Recommendation: " + (" ".join(recs_out) if recs_out else "None."))
            lines.append("")
        if recs["count"] > 5:
            lines.append(f"({recs['count'] - 5} more records match; ask about a specific record ID.)")
        # Every section cited above is requested up front by _sections_for; the agent also verifies citations.
        return "\n".join(lines).rstrip()
