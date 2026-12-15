import textwrap

import pytest

from app.config import PLAYBOOK_PATH, RECORDS_PATH
from app.data.playbook import Playbook
from app.data.repository import Repository

HEADER = ("record_id,customer_id,customer_name,city,owner_id,owner_name,team,deal_stage,deal_value_inr,"
          "created_date,last_interaction_date,next_follow_up_date,monthly_target_inr,target_month,notes")


@pytest.fixture()
def repo():
    # Function-scoped: approval tests mutate the in-memory store.
    return Repository.from_csv(RECORDS_PATH)


@pytest.fixture(scope="session")
def playbook():
    return Playbook.from_file(PLAYBOOK_PATH)


@pytest.fixture()
def repo_from_rows(tmp_path):
    """Build a Repository from hand-written CSV rows (without header) for edge cases."""
    def make(*rows: str) -> Repository:
        p = tmp_path / "r.csv"
        p.write_text(HEADER + "\n" + textwrap.dedent("\n".join(rows)) + "\n", encoding="utf-8")
        return Repository.from_csv(p)
    return make
