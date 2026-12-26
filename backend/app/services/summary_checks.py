"""Conservative checks on verifiable details in English-language meeting summaries."""
from __future__ import annotations

import re

from app.services.analysis import MeetingAnalysis
from app.services.llm.base import LLMError

_AMOUNT = re.compile(r"(?<!\w)(?:[$£€₹]\s*)?\d+(?:[.,:]\d+)*(?:%|\b)")
_APPROVAL = re.compile(r"\b(?:approv(?:e[ds]?|al|ing)|sign(?:ed)?[ -]off|greenlit)\b", re.I)
_BUDGET = re.compile(r"\b(?:budget|funding|expenditure|spending)\b", re.I)
_UNCERTAIN = re.compile(
    r"\b(?:no|not|never|pending|awaiting|awaits?|requires?|needs?|needed|seeking|seek|"
    r"requested|request|if|may|might|could|would|should|will|proposed|deferred|rejected|"
    r"unapproved|without|denied|whether|discussed|considered)\b|n['’]t\b|\?", re.I
)
_PENDING = re.compile(
    r"\b(?:no|not|never|pending|awaiting|awaits?|requires?|needs?|needed|seeking|seek|"
    r"requested|request|proposed|deferred|rejected|without|denied|whether)\b|n['’]t\b|\?", re.I
)
_LINE = re.compile(r"^\[\d+(?::\d+)+\]\s*[^:\n]*:\s*", re.M)


class UnsupportedClaim(LLMError):
    """A generated detail lacks support in the actual model input."""


def _amounts(text: str) -> set[str]:
    return {re.sub(r"\s", "", match) for match in _AMOUNT.findall(text)}


def check_summary(report: MeetingAnalysis, transcript: str) -> None:
    # Time markers and generated speaker IDs cannot justify claims about quantities.
    speech = _LINE.sub("", transcript)
    amounts = _amounts(speech)
    evidence = re.split(r"(?<=[.!?;])\s+|\n+|\s+(?:but|whereas)\s+", speech, flags=re.I)
    approvals = [s for s in evidence if _APPROVAL.search(s) and not _UNCERTAIN.search(s)]
    fields = [report.short_summary, report.detailed_summary, report.suggested_title,
              *report.decisions, *report.key_points, *report.topics, *report.announcements,
              *report.open_questions, *report.problems]
    for task in report.action_items:
        fields.extend([task.title, task.description, task.deadline])
        if task.assigned_to and not re.search(r"(?<!\w)" + re.escape(task.assigned_to) + r"(?!\w)",
                                              transcript, re.I):
            raise UnsupportedClaim("Unrecognized assignee")
    for field in fields:
        if not field:
            continue
        if _amounts(field) - amounts:
            raise UnsupportedClaim("Unrecognized number or amount")
        for clause in re.split(r"(?<=[.!?;])\s+|\n+|\s+(?:but|whereas)\s+", field, flags=re.I):
            if not _APPROVAL.search(clause) or _PENDING.search(clause):
                continue
            if not approvals or (_BUDGET.search(clause) and not any(_BUDGET.search(s) for s in approvals)):
                raise UnsupportedClaim("Unconfirmed approval")
