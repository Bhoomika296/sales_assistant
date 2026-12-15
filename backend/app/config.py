"""Application settings. Everything is overridable by environment variable."""
import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")  # optional; real environment variables win
FRONTEND_DIR = REPO_ROOT / "frontend"
DATA_DIR =Path(os.getenv("SALES_DATA_DIR", REPO_ROOT / "data"))

# Assessment default reference date; a question may override it.
DEFAULT_REF_DATE = date.fromisoformat(os.getenv("REFERENCE_DATE", "2026-12-11"))

# Optional audit trail of approval decisions (JSON lines). Set AUDIT_LOG_PATH="" to disable.
AUDIT_LOG_PATH = os.getenv("AUDIT_LOG_PATH", str(REPO_ROOT / "audit_log.jsonl")) or None

RECORDS_PATH =DATA_DIR / "sales_records.csv"
PLAYBOOK_PATH = DATA_DIR / "sales_playbook.txt"
