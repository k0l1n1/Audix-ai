"""Word error rate (WER) scoring for speech-recognition accuracy checks."""
from __future__ import annotations

import re
from dataclasses import dataclass

_WORD_RE = re.compile(r"[a-z0-9']+")


def normalize_words(text: str) -> list[str]:
    """Lowercase, replace curly apostrophes and drop punctuation and extra spacing."""
    return _WORD_RE.findall((text or "").lower().replace("\u2019", "'"))


@dataclass(frozen=True)
class WERResult:
    wer: float
    substitutions: int
    deletions: int
    insertions: int
    reference_words: int
    hypothesis_words: int


def score(reference: str, hypothesis: str) -> WERResult:
    """Compare a reference transcript with a hypothesis using word-level edit distance."""
    ref = normalize_words(reference)
    hyp = normalize_words(hypothesis)
    if not ref:
        return WERResult(0.0, 0, 0, 0, 0, len(hyp))

    # dp[i][j] = (errors, substitutions, deletions, insertions) for ref[:i] -> hyp[:j].
    prev: list[tuple[int, int, int, int]] = [(j, 0, 0, j) for j in range(len(hyp) + 1)]
    for i in range(1, len(ref) + 1):
        current: list[tuple[int, int, int, int]] = [(i, 0, i, 0)] + [(0, 0, 0, 0)] * len(hyp)
        for j in range(1, len(hyp) + 1):
            sub_cost, sub, dels, ins = prev[j - 1]
            if ref[i - 1] == hyp[j - 1]:
                best = (sub_cost, sub, dels, ins)
            else:
                best = (sub_cost + 1, sub + 1, dels, ins)
            del_cost, del_s, del_d, del_i = prev[j]
            candidate = (del_cost + 1, del_s, del_d + 1, del_i)
            if candidate[0] < best[0]:
                best = candidate
            ins_cost, ins_s, ins_d, ins_i = current[j - 1]
            candidate = (ins_cost + 1, ins_s, ins_d, ins_i + 1)
            if candidate[0] < best[0]:
                best = candidate
            current[j] = best
        prev = current

    errors, subs, dels, ins = prev[-1]
    return WERResult(
        wer=errors / len(ref),
        substitutions=subs,
        deletions=dels,
        insertions=ins,
        reference_words=len(ref),
        hypothesis_words=len(hyp),
    )


def word_error_rate(reference: str, hypothesis: str) -> float:
    """Word error rate as a fraction (0.0 = perfect, 1.0 = every word wrong)."""
    return score(reference, hypothesis).wer
