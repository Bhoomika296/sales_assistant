# Sales Operations AI Agent

A small web app that lets a sales manager ask questions about sales opportunities and get answers backed by evidence: record IDs with values for facts, playbook section numbers for advice, and an explicit "data is insufficient" when that is the truth. A follow-up date can be changed only after the user approves it.

- **Backend:** Python + FastAPI. A model-agnostic agent loop calls deterministic tools; the model never does arithmetic and cannot write records.
- **Frontend:** one static page (HTML/CSS/JS), served by the backend. No Node, no build step.
- **Models:** Anthropic (default `claude-opus-5-5`), OpenAI or any OpenAI-compatible endpoint, or a **demo mode** that needs no credentials.

Design notes, assumptions and known limitations are in [NOTES.md](NOTES.md). A script for the screen recording is in [DEMO_SCRIPT.md](DEMO_SCRIPT.md).

---

## Quick start (demo mode, no API key)

Requires **Python 3.10+** (developed and tested on 3.12).

**Windows (PowerShell)**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
Copy-Item .env.example .env          # LLM_PROVIDER=demo by default
cd backend
uvicorn app.main:app --reload
```

**macOS / Linux**
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt
cp .env.example .env
cd backend && uvicorn app.main:app --reload
```

Open **http://127.0.0.1:8000**. The badge at the top right reads **"DEMO – simulated model"**.

> Windows: if `python` opens the Microsoft Store, install Python from python.org (or `winget install Python.Python.3.12`) and open a new terminal. `py -m venv .venv` also works.

### What demo mode is
Demo mode is a rule-based stand-in for the model. It is **simulated and labelled as such** in three places: the badge, a banner at the start of every answer, and `"simulated": true` in the API response. What is simulated is only the model's *choices* (which tools to call) and *wording* (templates). Everything else is real: the tool calls, figures, evidence, playbook lookups and the approval flow. It understands four question types: overdue follow-ups (optionally "as of 5 December 2026"), progress against target (all salespeople or one), next steps for a record ID or customer name (optionally "draft a message"), and follow-up date changes. For anything else it says so; open-ended questions need a real model.

---

## Configure a real model

Copy `.env.example` to `.env` and edit it. **Never commit `.env`** (it is git-ignored). Real environment variables override `.env`. Restart the server after changing it.

| Variable | Meaning |
|---|---|
| `LLM_PROVIDER` | `demo` (default), `anthropic` or `openai` |
| `LLM_MODEL` | Model name. Optional for `anthropic` (default `claude-opus-5-5`); **required** for `openai` |
| `ANTHROPIC_API_KEY` | Your Anthropic key. Alternatively sign in with `ant auth login` and leave it blank |
| `ANTHROPIC_EFFORT` | Optional: `low`, `medium`, `high`, `xhigh`, `max` (blank = model default) |
| `ANTHROPIC_REFUSAL_FALLBACK` | `true` (default) lets the API re-run a request on a fallback model if a safety classifier declines it. Set `false` for models that do not support it |
| `OPENAI_API_KEY` | Your OpenAI key |
| `OPENAI_BASE_URL` | Optional: point the OpenAI client at an OpenAI-compatible server (for example a local one) |
| `REFERENCE_DATE` | Default "today" for overdue and target calculations (default `2026-12-11`) |
| `AUDIT_LOG_PATH` | Where approval decisions are logged (default `audit_log.jsonl` in the repo root; empty disables) |

**Anthropic**
```
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=<your key>
# LLM_MODEL=claude-sonnet-5-5     # optional override
```

**OpenAI or compatible**
```
LLM_PROVIDER=openai
LLM_MODEL=<a chat model that supports tool calling>
OPENAI_API_KEY=<your key>
# OPENAI_BASE_URL=http://localhost:11434/v1
```

The badge then shows `provider · model`. A missing key or wrong model name appears as a clear error in the chat (the server still starts). Keys are never logged or returned by the API.

The integration code is in `backend/app/llm/`: `base.py` (neutral interface), `anthropic_client.py`, `openai_client.py`, `demo_client.py`, and `factory.py` (reads the environment). Adding another provider means one new file implementing `LLMClient.complete`.

---

## Using the app

Click an example or type a question:

- *Which open follow-ups are overdue as of 11 December 2026?*
- *How is each salesperson performing against their December target?*
- *What should we do next for Sunvale Produce, and why?*
- *Change the follow-up date for D-1002 to 2026-12-20*

Each answer has the text, a **Records used** table (record ID, owner, stage, value, dates, data-quality flags), the **playbook sections** it relied on, and **How this was computed** (the tool calls). Warnings appear if the answer mentions a record ID or playbook section that no tool returned.

**Date changes:** ask in chat. The assistant proposes; a card shows the record ID, current date and proposed date with **Approve** and **Reject**. Nothing changes until you approve. Rejecting or ignoring leaves the record untouched; an undecided proposal reappears in "Waiting for your approval" after a page reload.

**Reference date:** default 11 December 2026. Name another date in the question ("as of 1 December 2026") to change it.

### What happens on restart
Records are loaded from `data/sales_records.csv` into memory at startup. Approved date changes and proposals live **in memory only**: restarting the server discards them and reloads the original CSV, which is never modified. The optional audit log (`audit_log.jsonl`) is the only thing that persists, and it is a record of decisions, not a source the app reloads.

---

## Tests and evaluation

```bash
cd backend
pytest                      # 93 tests, no network or API key needed
```
```bash
python evals/run_eval.py    # from the repo root; 10 golden questions through the real agent loop
python evals/run_eval.py --only targets
```
`run_eval.py` uses whatever `LLM_PROVIDER` is configured, so it also works as a check on a real model (it asserts figures, IDs, citations and "no warnings", not exact wording). Note a real run spends tokens.

| Focus | Where |
|---|---|
| Correct answers and data edge cases (overdue, targets, missing/invalid dates, duplicates, unassigned, conflicts) | `backend/tests/test_tools.py` |
| Approval / rejection flow | `backend/tests/test_approval_flow.py` |
| Agent loop, grounding warnings, injection, demo answers | `backend/tests/test_agent.py` |
| Model adapters and config (fake SDK clients) | `backend/tests/test_llm_adapters.py` |
| Frontend wiring | `backend/tests/test_frontend.py` |

---

## API

| Method and path | Purpose |
|---|---|
| `POST /api/chat` | `{question, history?}` → answer, evidence, playbook refs, proposals, warnings, tool trace |
| `GET /api/config` | Active provider/model and whether it is simulated |
| `POST /api/approvals` | Create a proposal directly `{record_id, new_date, reason?}` |
| `GET /api/approvals?status=pending` | List proposals |
| `POST /api/approvals/{id}/approve` | Apply the change (the only write path) |
| `POST /api/approvals/{id}/reject` | Reject; record unchanged |
| `GET /api/records/{record_id}` | One record |
| `GET /api/health` | Liveness |

Interactive docs: http://127.0.0.1:8000/docs

## Layout

```
data/                     sales_records.csv, data_dictionary.txt, sales_playbook.txt (supplied)
backend/app/
  main.py                 FastAPI app and routes
  agent.py                tool-calling loop, evidence collection, grounding checks
  data/                   repository (CSV → validated records) and playbook parser
  tools/                  overdue, target progress, record lookup, playbook lookup, registry
  approvals/service.py    proposals, approve/reject, stale-change guard, audit log
  llm/                    model interface, Anthropic, OpenAI-compatible, demo, factory, prompt
backend/tests/            pytest suite
frontend/                 index.html, styles.css, app.js
evals/run_eval.py         golden-question evaluation
```
