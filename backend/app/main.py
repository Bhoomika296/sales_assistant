"""FastAPI app: chat (agent), approvals, record lookup, model config."""
from __future__ import annotations

import os

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config
from .agent import Agent
from .approvals.service import ApprovalError, ApprovalService
from .data.playbook import Playbook
from .data.repository import Repository
from .llm.base import ConfigError, LLMClient, LLMError
from .llm.factory import build_llm
from .schemas import ChatRequest
from .tools.common import evidence_row
from .tools.registry import ToolRegistry


class ProposalRequest(BaseModel):
    """Direct (non-chat) way to create a proposal; still needs approval to apply."""
    record_id: str
    new_date: str
    reason: str = ""


def create_app(repo: Repository | None = None, playbook: Playbook | None = None,
               approvals: ApprovalService | None = None, llm: LLMClient | None = None) -> FastAPI:
    repo = repo or Repository.from_csv(config.RECORDS_PATH)
    playbook = playbook or Playbook.from_file(config.PLAYBOOK_PATH)
    approvals = approvals or ApprovalService(repo, config.AUDIT_LOG_PATH)
    tools = ToolRegistry(repo, playbook, approvals)

    app = FastAPI(title="Sales Operations AI Agent")
    app.state.repo, app.state.approvals, app.state.tools = repo, approvals, tools
    llm_holder: dict = {"llm": llm}

    def get_llm() -> LLMClient:
        # Built lazily so a missing key surfaces as a clear API error, not a crash at startup.
        if llm_holder["llm"] is None:
            llm_holder["llm"] = build_llm(repo)
        return llm_holder["llm"]

    def _fail(exc: ApprovalError):
        raise HTTPException(status_code=exc.status_code, detail=str(exc))

    @app.get("/api/config")
    def model_config():
        try:
            return {**get_llm().describe(), "default_reference_date": config.DEFAULT_REF_DATE.isoformat()}
        except LLMError as exc:
            return {"provider": os.getenv("LLM_PROVIDER", "demo"), "error": str(exc), "simulated": False}

    @app.post("/api/chat")
    def chat(body: ChatRequest):
        try:
            client = get_llm()
            result = Agent(client, tools).run(body.question, [h.model_dump() for h in body.history])
        except ConfigError as exc:
            raise HTTPException(503, str(exc))
        except LLMError as exc:
            raise HTTPException(502, str(exc))
        return result.to_dict()

    @app.get("/api/health")
    def health():
        return {"status": "ok", "records": len(repo.all())}

    @app.get("/api/records/{record_id}")
    def record(record_id: str):
        rec = repo.get(record_id)
        if rec is None:
            raise HTTPException(404, f"Record '{record_id}' not found.")
        return evidence_row(rec)

    @app.post("/api/approvals")
    def propose(body: ProposalRequest):
        try:
            return approvals.propose(body.record_id, body.new_date, body.reason).to_dict()
        except ApprovalError as exc:
            _fail(exc)

    @app.get("/api/approvals")
    def list_approvals(status: str | None = None):
        return [p.to_dict() for p in approvals.list(status)]

    @app.post("/api/approvals/{proposal_id}/approve")
    def approve(proposal_id: str):
        try:
            p = approvals.approve(proposal_id)
        except ApprovalError as exc:
            _fail(exc)
        return {"proposal": p.to_dict(), "record": evidence_row(repo.get(p.record_id))}

    @app.post("/api/approvals/{proposal_id}/reject")
    def reject(proposal_id: str):
        try:
            p = approvals.reject(proposal_id)
        except ApprovalError as exc:
            _fail(exc)
        return {"proposal": p.to_dict(), "record": evidence_row(repo.get(p.record_id))}

    # Serve the UI last so it never shadows an /api route.
    if config.FRONTEND_DIR.is_dir():
        app.mount("/", StaticFiles(directory=config.FRONTEND_DIR, html=True), name="frontend")

    return app


app = create_app()  # run with: uvicorn app.main:app
