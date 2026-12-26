"""Per-owner contextual spelling model trained from explicit transcript edits."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from difflib import SequenceMatcher

import regex
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Recording, TranscriptSegment
from app.services.quality import protected_values
from app.services.transcription.base import TranscriptSegmentData

_TOKEN = regex.compile(r"[\p{L}\p{M}\p{N}]+(?:['’][\p{L}\p{M}]+)*")
Key = tuple[str, str, str]
Example = tuple[str, str, str]


def _keys(tokens: list[str], index: int) -> Iterable[Key]:
    for side, pos in (("left", index - 1), ("right", index + 1)):
        if 0 <= pos < len(tokens):
            yield tokens[index].casefold(), side, tokens[pos].casefold()


def train(examples: Iterable[Example]) -> dict[Key, str]:
    """Estimate substitution counts per context with one vote per recording.

    Abstain on any conflict, including an unchanged usage in reviewed material.
    """
    votes = defaultdict(lambda: defaultdict(set))
    for recording_id, raw, edited in examples:
        before, after = _TOKEN.findall(raw), _TOKEN.findall(edited)
        if len(before) != len(after) or len(before) > 150:
            continue
        changes = [i for i, (a, b) in enumerate(zip(before, after)) if a.casefold() != b.casefold()]
        if len(changes) > 1:
            continue
        for i, (a, b) in enumerate(zip(before, after)):
            if not (4 <= len(a) <= 40 and 4 <= len(b) <= 40):
                continue
            if protected_values(a) or protected_values(b):
                continue
            if SequenceMatcher(None, a.casefold(), b.casefold()).ratio() < .65:
                continue
            for key in _keys(before, i):
                votes[key][b].add(recording_id)
    return {key: target for key, choices in votes.items() if len(choices) == 1
            for target, sources in choices.items()
            if len(sources) >= 2 and key[0] != target.casefold()}


def fit_history(db: Session, recording: Recording) -> dict[Key, str]:
    if not recording.language:
        return {}
    rows = db.execute(
        select(TranscriptSegment.recording_id, TranscriptSegment.raw_text, TranscriptSegment.original_text)
        .join(Recording, Recording.id == TranscriptSegment.recording_id)
        .where(Recording.user_id == recording.user_id, Recording.id != recording.id,
               Recording.language == recording.language, Recording.status == "completed",
               TranscriptSegment.correction_source == "user", TranscriptSegment.raw_text.is_not(None))
        .order_by(Recording.created_at.desc(), TranscriptSegment.id)
        .limit(300)
    )
    return train((rid, raw, edited) for rid, raw, edited in rows)


def adapt(segment: TranscriptSegmentData, model: dict[Key, str]) -> bool:
    """Correct at most one uncertain word. Preserve the original audio alignment."""
    words = segment.words
    if not model or not words or segment.first_pass:
        return False
    if "".join(w.word for w in words).strip() != segment.text:
        return False
    matches = [list(_TOKEN.finditer(w.word)) for w in words]
    if any(len(m) != 1 for m in matches):
        return False
    tokens = [m[0].group() for m in matches]
    for i, word in enumerate(words):
        if word.probability is None or word.probability >= .65:
            continue
        candidates = {model[k] for k in _keys(tokens, i) if k in model}
        if len(candidates) != 1:
            continue
        match = matches[i][0]
        updated = word.word[:match.start()] + candidates.pop() + word.word[match.end():]
        text = "".join(updated if j == i else w.word for j, w in enumerate(words)).strip()
        if protected_values(text) != protected_values(segment.text):
            continue
        segment.first_pass = segment.text
        segment.text = text
        word.word = updated
        return True
    return False
