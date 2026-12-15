"""Approval flow: propose never writes; only an explicit approval does; reject/abandon leave data unchanged."""
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.approvals.service import ApprovalError, ApprovalService
from app.main import create_app
from app.tools.followups import get_overdue_followups
from app.tools.registry import ToolRegistry


@pytest.fixture()
def svc(repo, tmp_path):
    return ApprovalService(repo, tmp_path / "audit.jsonl")


@pytest.fixture()
def client(repo, playbook, svc):
    return TestClient(create_app(repo, playbook, svc))


def fu(repo, rid):
    d = repo.get(rid).next_follow_up_date
    return d.isoformat() if d else None


# ---- the three required behaviours -------------------------------------------
def test_proposal_shows_id_old_and_new_and_changes_nothing(repo, svc):
    p = svc.propose("D-1002", "2026-12-20", "customer asked to talk next week")
    assert (p.record_id, p.old_date, p.new_date, p.status) == ("D-1002", "2026-11-27", "2026-12-20", "pending")
    assert fu(repo, "D-1002") == "2026-11-27"          # not applied


def test_approve_applies_change(repo, svc):
    p = svc.propose("D-1002", "2026-12-20")
    svc.approve(p.proposal_id)
    assert fu(repo, "D-1002") == "2026-12-20" and svc.get(p.proposal_id).status == "approved"
    # Downstream calculations see it: D-1002 is no longer overdue.
    assert "D-1002" not in {r["record_id"] for r in get_overdue_followups(repo)["overdue"]}


def test_reject_leaves_record_unchanged(repo, svc):
    p = svc.propose("D-1002", "2026-12-20")
    svc.reject(p.proposal_id)
    assert fu(repo, "D-1002") == "2026-11-27" and svc.get(p.proposal_id).status == "rejected"
    with pytest.raises(ApprovalError):                  # a rejected proposal cannot be approved later
        svc.approve(p.proposal_id)
    assert fu(repo, "D-1002") == "2026-11-27"


def test_abandoned_proposal_leaves_record_unchanged(repo, svc):
    svc.propose("D-1002", "2026-12-20")                 # never decided
    assert fu(repo, "D-1002") == "2026-11-27"
    assert [p.status for p in svc.list()] == ["pending"]


# ---- guards ------------------------------------------------------------------
def test_cannot_approve_twice(repo, svc):
    p = svc.propose("D-1002", "2026-12-20")
    svc.approve(p.proposal_id)
    with pytest.raises(ApprovalError) as e:
        svc.approve(p.proposal_id)
    assert e.value.status_code == 409


def test_newer_proposal_supersedes_older(repo, svc):
    first = svc.propose("D-1002", "2026-12-20")
    second = svc.propose("D-1002", "2026-12-22")
    assert svc.get(first.proposal_id).status == "superseded"
    with pytest.raises(ApprovalError):
        svc.approve(first.proposal_id)
    svc.approve(second.proposal_id)
    assert fu(repo, "D-1002") == "2026-12-22"


def test_stale_proposal_is_not_applied(repo, svc):
    p = svc.propose("D-1002", "2026-12-20")
    repo.update_followup("D-1002", date(2026, 12, 15))   # record changed underneath
    with pytest.raises(ApprovalError) as e:
        svc.approve(p.proposal_id)
    assert e.value.status_code == 409 and fu(repo, "D-1002") == "2026-12-15"


@pytest.mark.parametrize("rid,new,code", [
    ("D-9999", "2026-12-20", 404),    # unknown record
    ("D-1002", "20/12/2026", 422),    # bad date format
    ("D-1002", "2026-02-31", 422),    # impossible date
    ("D-1002", "2026-11-27", 422),    # no-op
    ("D-1003", "2026-12-20", 422),    # Won: closed
    ("D-1012", "2026-12-20", 422),    # Lost: closed
])
def test_invalid_proposals_rejected(svc, rid, new, code):
    with pytest.raises(ApprovalError) as e:
        svc.propose(rid, new)
    assert e.value.status_code == code
    assert svc.list() == []


def test_blank_old_date_is_shown_as_none(repo, svc):
    p = svc.propose("D-1001", "2026-12-14")             # D-1001 has no follow-up date recorded
    assert p.old_date is None
    svc.approve(p.proposal_id)
    assert fu(repo, "D-1001") == "2026-12-14"


# ---- the model's side ----------------------------------------------------------
def test_model_tool_only_proposes(repo, playbook, svc):
    tools = ToolRegistry(repo, playbook, svc)
    names = {s["name"] for s in tools.specs}
    assert "propose_followup_change" in names
    assert not any("approve" in n or "apply" in n or "update" in n for n in names)
    res = tools.call("propose_followup_change", {"record_id": "D-1002", "new_date": "2026-12-20"})
    assert res["applied"] is False and res["proposal"]["status"] == "pending"
    assert fu(repo, "D-1002") == "2026-11-27"


def test_model_tool_errors_returned_as_data(repo, playbook, svc):
    res = ToolRegistry(repo, playbook, svc).call("propose_followup_change", {"record_id": "D-1003", "new_date": "2026-12-20"})
    assert "error" in res


def test_no_propose_tool_without_approval_service(repo, playbook):
    assert "propose_followup_change" not in {s["name"] for s in ToolRegistry(repo, playbook).specs}


# ---- HTTP ------------------------------------------------------------------------
def test_http_propose_approve_flow(client):
    p = client.post("/api/approvals", json={"record_id": "D-1005", "new_date": "2026-12-18"}).json()
    assert client.get("/api/records/D-1005").json()["next_follow_up_date"] == "2026-12-03"
    r = client.post(f"/api/approvals/{p['proposal_id']}/approve")
    assert r.status_code == 200
    assert r.json()["record"]["next_follow_up_date"] == "2026-12-18"
    assert client.post(f"/api/approvals/{p['proposal_id']}/approve").status_code == 409


def test_http_reject_flow(client):
    p = client.post("/api/approvals", json={"record_id": "D-1005", "new_date": "2026-12-18"}).json()
    r = client.post(f"/api/approvals/{p['proposal_id']}/reject")
    assert r.status_code == 200 and r.json()["proposal"]["status"] == "rejected"
    assert client.get("/api/records/D-1005").json()["next_follow_up_date"] == "2026-12-03"


def test_http_errors(client):
    assert client.post("/api/approvals/P-nope/approve").status_code == 404
    assert client.post("/api/approvals", json={"record_id": "D-1005", "new_date": "bad"}).status_code == 422
    assert client.get("/api/records/D-9999").status_code == 404


# ---- audit ------------------------------------------------------------------------
def test_audit_log_records_decisions(svc, tmp_path):
    a = svc.propose("D-1002", "2026-12-20")
    svc.reject(a.proposal_id)
    b = svc.propose("D-1002", "2026-12-21")
    svc.approve(b.proposal_id)
    events = [json.loads(line)["event"] for line in (tmp_path / "audit.jsonl").read_text().splitlines()]
    assert events == ["proposed", "rejected", "proposed", "approved"]
