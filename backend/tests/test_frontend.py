"""The UI is plain static files; check they are served and wired consistently."""
import re

import pytest
from fastapi.testclient import TestClient

from app.approvals.service import ApprovalService
from app.config import FRONTEND_DIR
from app.llm.demo_client import DemoClient
from app.main import create_app


@pytest.fixture()
def client(repo, playbook, tmp_path):
    return TestClient(create_app(repo, playbook, ApprovalService(repo, None), llm=DemoClient(repo)))


def test_ui_files_are_served(client):
    page = client.get("/")
    assert page.status_code == 200 and "Sales Operations Assistant" in page.text
    assert client.get("/app.js").status_code == 200 and client.get("/styles.css").status_code == 200


def test_api_routes_are_not_shadowed_by_the_ui(client):
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/api/nope").status_code == 404


def test_every_element_id_used_by_the_script_exists_in_the_page():
    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    js = (FRONTEND_DIR / "app.js").read_text(encoding="utf-8")
    used = set(re.findall(r"\$\(\"([\w-]+)\"\)", js))
    defined = set(re.findall(r'id="([\w-]+)"', html))
    assert used and used <= defined, used - defined


def test_script_never_injects_untrusted_text_as_html():
    js = (FRONTEND_DIR / "app.js").read_text(encoding="utf-8")
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(", js)
