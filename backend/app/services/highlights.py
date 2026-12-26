"""Rank verbatim excerpts locally when generative analysis is unavailable."""
from __future__ import annotations

from collections import defaultdict
from math import sqrt

import regex

from app.services.formatting import format_timestamp
from app.services.llm.base import LLMError

# These cues influence sentence selection only. Never infer assignments or approvals.
_OUTCOME = regex.compile(
    r"\b(?:decided|agreed|rejected|approved|cancelled|canceled|postponed|deadline|due|"
    r"blocked|next steps?|action items?|will (?:send|review|prepare|deliver|update|share))\b",
    regex.I,
)
_FILLER = regex.compile(r"(?i)^(?:ok(?:ay)?|yes|no|thanks|thank you|hello|hi|good morning)[.! ]*$")
_FOCUS = {
    "standup": regex.compile(r"(?i)\b(?:yesterday|today|tomorrow|finished|blocked|blockers?|stuck)\b"),
    "client-call": regex.compile(r"(?i)\b(?:client|contract|requirements?|price|budget|delivery|timeline)\b"),
    "interview": regex.compile(r"(?i)\b(?:experience|candidate|skills?|projects?|strengths?|hiring)\b"),
    "1on1": regex.compile(r"(?i)\b(?:feedback|support|growth|goals?|progress|coaching)\b"),
}


def ranked_excerpts(segments, speakers, *, template="general"):
    """Rank sentences with a sparse TextRank graph, then restore chronological order."""
    focus = _FOCUS.get(template)
    rows, terms, seen, boosts = [], [], set(), []
    for seg in segments:
        for sentence in regex.split(r"(?<=[.!?।。！？])\s+|\n+", seg.original_text or ""):
            sentence = sentence.strip()
            tokens = regex.findall(r"[\p{L}\p{M}\p{N}]+", sentence.casefold())
            key = " ".join(sentence.casefold().split())
            if not tokens or key in seen:
                continue
            seen.add(key)
            speaker = speakers.get(getattr(seg, "speaker_id", None), "Speaker")
            rows.append((sentence, f"[{format_timestamp(seg.start_time)}] {speaker}: {sentence}"))
            terms.append(set(tokens[:80]))
            boost = 0.4 if sentence.endswith(("?", "？")) else 0.0
            if _OUTCOME.search(sentence):
                boost += 2.0
            if focus and focus.search(sentence):
                boost += 1.5
            boosts.append(-1.0 if _FILLER.fullmatch(sentence) else boost)
    if not rows:
        raise LLMError("No transcript words to summarize.")
    # Sample across the full duration to bound graph size on long meetings.
    if len(rows) > 400:
        # Keep a salient sentence from every chronological interval, including the end.
        indices = [max(range(i * len(rows) // 400, (i + 1) * len(rows) // 400),
                       key=lambda j: (boosts[j], min(len(terms[j]), 8), j)) for i in range(400)]
        boosts = [boosts[i] for i in indices]
        rows = [rows[i] for i in indices]
        terms = [terms[i] for i in indices]
    postings = defaultdict(list)
    for i, words in enumerate(terms):
        for word in sorted(words):
            postings[word].append(i)
    graph = [defaultdict(float) for _ in rows]
    for ids in postings.values():
        if len(ids) > min(28, max(2, len(rows) * 0.6)):
            continue
        for pos, i in enumerate(ids):
            for j in ids[:pos]:
                weight = 1 / sqrt(len(terms[i]) * len(terms[j]))
                graph[i][j] += weight
                graph[j][i] += weight
    totals = [sum(edges.values()) or 1 for edges in graph]
    scores = [1.0] * len(rows)
    for _ in range(12):
        scores = [0.15 + 0.85 * sum(scores[j] * w / totals[j] for j, w in edges.items())
                  for edges in graph]
    # Reward coverage of new material. Exact duplicates were removed earlier.
    selected: list[int] = []
    remaining = set(range(len(rows)))
    novelty = [1.0] * len(rows)
    while remaining and len(selected) < 7:
        best = max(remaining, key=lambda i: (
            (min(scores[i], 2.0) + boosts[i]) * novelty[i],
            min(len(terms[i]), 8), -i,
        ))
        selected.append(best)
        remaining.remove(best)
        for i in remaining:
            overlap = len(terms[i] & terms[best]) / len(terms[i] | terms[best])
            novelty[i] = min(novelty[i], 1 - overlap)
    return rows, selected
