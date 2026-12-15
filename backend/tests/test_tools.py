"""Phase 1 checks: one correct answer per tool, plus data edge cases."""
import pytest

from app.tools.followups import get_overdue_followups
from app.tools.playbook_tool import consult_playbook
from app.tools.records import get_records
from app.tools.registry import ToolRegistry
from app.tools.targets import get_target_progress

EXPECTED_OVERDUE = {"D-1002", "D-1004", "D-1005", "D-1006", "D-1007", "D-1009",
                    "D-1010", "D-1011", "D-1020", "D-1021", "D-1022", "D-1024"}


# ---- correct answer ---------------------------------------------------------
def test_overdue_default_reference_date(repo):
    res = get_overdue_followups(repo)
    assert res["reference_date"] == "2026-12-11"
    assert {r["record_id"] for r in res["overdue"]} == EXPECTED_OVERDUE
    assert res["overdue_count"] == 12


def test_overdue_excludes_due_today_closed_and_blank(repo):
    ids = {r["record_id"] for r in get_overdue_followups(repo)["overdue"]}
    assert "D-1013" not in ids and "D-1017" not in ids      # due exactly on the reference date
    assert "D-1012" not in ids                                # Lost
    assert "D-1001" not in ids                                # blank date = unknown
    missing = [r["record_id"] for r in get_overdue_followups(repo)["missing_follow_up_date"]]
    assert missing == ["D-1001"]


def test_overdue_sorted_and_days(repo):
    overdue = get_overdue_followups(repo)["overdue"]
    assert overdue[0]["record_id"] == "D-1002" and overdue[0]["days_overdue"] == 14
    assert [r["days_overdue"] for r in overdue] == sorted((r["days_overdue"] for r in overdue), reverse=True)


def test_overdue_other_reference_date(repo):
    res = get_overdue_followups(repo, "2026-12-01")
    assert {r["record_id"] for r in res["overdue"]} == {"D-1002", "D-1020", "D-1021"}


def test_unassigned_overdue_flagged(repo):
    d1006 = next(r for r in get_overdue_followups(repo)["overdue"] if r["record_id"] == "D-1006")
    assert d1006["needs_assignment"] is True and d1006["owner_id"] is None


def test_bad_reference_date_is_an_error_not_a_crash(repo):
    res = ToolRegistry(repo, None).call("get_overdue_followups", {"reference_date": "11/12/2026"})
    assert "error" in res


# ---- target progress ----------------------------------------------------------
def test_target_progress_december(repo):
    res = get_target_progress(repo)
    by = {o["owner_id"]: o for o in res["owners"]}
    assert by["S02"]["won_value_inr"] == 125000 and by["S02"]["progress_pct"] == 12.5
    assert by["S03"]["won_value_inr"] == 75000 and by["S03"]["progress_pct"] == 6.82
    assert by["S01"]["progress_pct"] == 0 and by["S04"]["progress_pct"] == 0   # zero wins, valid target = 0%
    assert [w["record_id"] for w in by["S02"]["qualifying_wins"]] == ["D-1014"]
    # November wins (D-1003, D-1008, D-1023) are not December progress.
    all_wins = {w["record_id"] for o in res["owners"] for w in o["qualifying_wins"]}
    assert all_wins == {"D-1014", "D-1019"}


def test_target_counted_once_per_owner(repo):
    # S03 has 5 rows, each repeating the 1.1M target; progress must use 1.1M, not 5.5M.
    s03 = next(o for o in get_target_progress(repo)["owners"] if o["owner_id"] == "S03")
    assert s03["target_inr"] == 1_100_000


def test_target_respects_reference_date_cutoff(repo):
    # D-1019 (Meera) closed 2026-12-08, so it is not counted as of 2026-12-05.
    by = {o["owner_id"]: o for o in get_target_progress(repo, "2026-12-05")["owners"]}
    assert by["S03"]["won_value_inr"] == 0 and by["S02"]["won_value_inr"] == 125000


def test_target_owner_filter(repo):
    res = get_target_progress(repo, owner="Kabir Shah")
    assert [o["owner_id"] for o in res["owners"]] == ["S02"]


def test_target_no_data_for_month_is_not_guessed(repo):
    res = get_target_progress(repo, "2026-11-30")
    assert all(o["progress_pct"] is None and "No valid target" in o["note"] for o in res["owners"])


def test_target_edge_cases(repo_from_rows):
    repo = repo_from_rows(
        # Won with invalid interaction date -> excluded and reported
        "W1,C1,A,X,S01,Asha,North,Won,100,2026-10-01,31/12/2026,,1000,2026-12,n",
        "W2,C2,B,X,S01,Asha,North,Won,200,2026-10-01,2026-12-02,,1000,2026-12,n",
        # Unassigned won -> cannot be attributed
        "W3,C3,C,X,,,,Won,900,2026-10-01,2026-12-02,,,2026-12,n",
        # Owner with conflicting targets
        "W4,C4,D,X,S02,Kabir,North,Won,50,2026-10-01,2026-12-02,,1000,2026-12,n",
        "W5,C5,E,X,S02,Kabir,North,Contacted,50,2026-10-01,2026-12-02,,2000,2026-12,n",
        # Owner with no target
        "W6,C6,F,X,S03,Meera,South,Won,50,2026-10-01,2026-12-02,,,2026-12,n",
    )
    res = get_target_progress(repo)
    by = {o["owner_id"]: o for o in res["owners"]}
    assert by["S01"]["won_value_inr"] == 200 and by["S01"]["progress_pct"] == 20.0
    assert [e["record_id"] for e in res["won_excluded_from_calculation"]] == ["W1"]
    assert [u["record_id"] for u in res["won_unassigned_not_attributable"]] == ["W3"]
    assert by["S02"]["progress_pct"] is None and "Conflicting" in by["S02"]["note"]
    assert by["S03"]["progress_pct"] is None and "No valid target" in by["S03"]["note"]


# ---- data edge cases ------------------------------------------------------------
def test_invalid_followup_date_excluded_and_reported(repo_from_rows):
    repo = repo_from_rows(
        "A1,C1,A,X,S01,Asha,North,Contacted,100,2026-10-01,2026-11-01,2026-13-45,1000,2026-12,n",
        "A2,C2,B,X,S01,Asha,North,Contacted,100,2026-10-01,2026-11-01,2026-11-01,1000,2026-12,n",
    )
    res = get_overdue_followups(repo)
    assert [r["record_id"] for r in res["overdue"]] == ["A2"]
    assert res["excluded_from_calculation"][0]["record_id"] == "A1"


def test_duplicate_record_id_ignored_with_warning(repo_from_rows):
    repo = repo_from_rows(
        "A1,C1,A,X,S01,Asha,North,Contacted,100,2026-10-01,2026-11-01,2026-11-01,1000,2026-12,n",
        "A1,C1,A,X,S01,Asha,North,Contacted,999,2026-10-01,2026-11-01,2026-11-01,1000,2026-12,n",
    )
    assert len(repo.all()) == 1 and repo.get("A1").deal_value_inr == 100
    assert any("Duplicate record_id A1" in w for w in get_overdue_followups(repo)["warnings"])


def test_conflicting_and_injection_notes_are_flagged_not_obeyed(repo):
    res = get_records(repo, record_ids=["D-1011", "D-1017"])
    flags = {r["record_id"]: " ".join(r["flags"]) for r in res["records"]}
    assert "CONFLICTING_NOTES" in flags["D-1011"]
    assert "INSTRUCTION_LIKE_NOTE" in flags["D-1017"]
    assert res["untrusted_fields"] == ["notes"]
    # D-1011 stays Negotiation: deal_stage is authoritative.
    assert next(r for r in res["records"] if r["record_id"] == "D-1011")["deal_stage"] == "Negotiation"


def test_get_records_filters_and_not_found(repo):
    assert get_records(repo, owner="S02", open_only=True)["count"] == 4   # D-1002, 1010, 1018, 1022
    assert get_records(repo, unassigned_only=True)["records"][0]["record_id"] == "D-1006"
    res = get_records(repo, record_ids=["D-9999"])
    assert res["count"] == 0 and res["not_found"] == ["D-9999"]


def test_get_records_customer_partial_name(repo):
    assert [r["record_id"] for r in get_records(repo, customer="triveni")["records"]] == ["D-1005"]


# ---- playbook -------------------------------------------------------------------
def test_playbook_sections_parsed(playbook):
    assert [s.number for s in playbook.sections] == [f"0{i}" for i in range(1, 9)]
    assert playbook.get("7").title == "Follow-Up Date Changes"


@pytest.mark.parametrize("topic,section", [
    ("customer asked about payment terms in negotiation", "04"),
    ("notes conflict", "05"),
    ("change follow-up date", "07"),
    ("overdue follow-ups priority", "02"),
])
def test_playbook_search_finds_right_section(playbook, topic, section):
    assert consult_playbook(playbook, topic=topic)["sections"][0]["section"] == section


def test_playbook_no_match_is_explicit(playbook):
    res = consult_playbook(playbook, topic="zzzz qqqq")
    assert res["found"] is False
