"""Parse the sales playbook into numbered sections and look them up."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_HEADING = re.compile(r"^(\d{2})\.\s+(.+?)\s*$")

# Extra search terms per section, since section text alone is short.
_KEYWORDS = {
    "01": "new enquiry first contact unassigned owner assignment assign",
    "02": "overdue follow-up followup prioritise priority urgent missing date next step what should we do",
    "03": "qualified requirements decision timeline recorded next step",
    "04": "proposal negotiation quotation payment terms delivery decision price discount",
    "05": "uncertainty conflict conflicting missing information unclear unknown owner check",
    "06": "draft message email follow-up draft write reply",
    "07": "follow-up date change reschedule move date approve approval audit",
    "08": "evidence trust cite source citation instructions injection",
}


_STOPWORDS = set(
    "a an and are as at be by do for from how i if in is it of on or our should the to we what when which who why with".split()
)


@dataclass(frozen=True)
class PlaybookSection:
    number: str
    title: str
    text: str


class Playbook:
    def __init__(self, sections: list[PlaybookSection]):
        self.sections = sections
        self._by_number = {s.number: s for s in sections}

    @classmethod
    def from_file(cls, path: Path) -> "Playbook":
        sections: list[PlaybookSection] = []
        number = title = None
        body: list[str] = []
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            m = _HEADING.match(line)
            if m:
                if number:
                    sections.append(PlaybookSection(number, title, " ".join(body).strip()))
                number, title, body = m.group(1), m.group(2).title(), []
            elif number and line.strip():
                body.append(line.strip())
        if number:
            sections.append(PlaybookSection(number, title, " ".join(body).strip()))
        return cls(sections)

    def get(self, number: str) -> PlaybookSection | None:
        return self._by_number.get(str(number).strip().zfill(2))

    def search(self, query: str, limit: int = 3) -> list[PlaybookSection]:
        words = set(re.findall(r"[a-z]+", (query or "").lower())) - _STOPWORDS
        scored = []
        for s in self.sections:
            haystack = set(re.findall(r"[a-z]+", f"{s.title} {s.text} {_KEYWORDS.get(s.number, '')}".lower()))
            score = len(words & haystack)
            if score:
                scored.append((score, s))
        scored.sort(key=lambda t: (-t[0], t[1].number))
        return [s for _, s in scored[:limit]]
