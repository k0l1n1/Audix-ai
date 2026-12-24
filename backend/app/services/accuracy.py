"""Word error rate (WER) and character error rate (CER) scoring for speech recognition."""
from __future__ import annotations

import re
from dataclasses import dataclass

_WORD_RE = re.compile(r"[a-z0-9']+")
_PERCENT_RE = re.compile(r"(\d+)\s*%")
_NUMBER_WORDS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
    "eleven": "11", "twelve": "12", "thirteen": "13", "fourteen": "14", "fifteen": "15",
    "sixteen": "16", "seventeen": "17", "eighteen": "18", "nineteen": "19",
    "twenty": "20", "thirty": "30", "forty": "40", "fifty": "50",
    "sixty": "60", "seventy": "70", "eighty": "80", "ninety": "90", "hundred": "100",
}


def normalize_words(text: str, *, normalize_numbers: bool = False) -> list[str]:
    """Lowercase, replace curly apostrophes and drop punctuation and extra spacing."""
    cleaned = (text or "").lower().replace("\u2019", "'")
    if normalize_numbers:
        cleaned = _PERCENT_RE.sub(r"\1 percent", cleaned)
    words = _WORD_RE.findall(cleaned)
    if normalize_numbers:
        return [_NUMBER_WORDS.get(w, w) for w in words]
    return words


@dataclass(frozen=True)
class WERResult:
    wer: float
    substitutions: int
    deletions: int
    insertions: int
    reference_words: int
    hypothesis_words: int


def score(reference: str, hypothesis: str, *, normalize_numbers: bool = False) -> WERResult:
    """Compare a reference transcript with a hypothesis using word-level edit distance."""
    ref = normalize_words(reference, normalize_numbers=normalize_numbers)
    hyp = normalize_words(hypothesis, normalize_numbers=normalize_numbers)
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


def word_error_rate(reference: str, hypothesis: str, *, normalize_numbers: bool = False) -> float:
    """Word error rate as a fraction (0.0 = perfect, 1.0 = every word wrong)."""
    return score(reference, hypothesis, normalize_numbers=normalize_numbers).wer


def char_error_rate(reference: str, hypothesis: str, *, normalize_numbers: bool = False) -> float:
    """Character error rate over normalized word strings (0.0 = exact match)."""
    ref = " ".join(normalize_words(reference, normalize_numbers=normalize_numbers))
    hyp = " ".join(normalize_words(hypothesis, normalize_numbers=normalize_numbers))
    if not ref:
        return 0.0
    prev = list(range(len(hyp) + 1))
    for i, rc in enumerate(ref, 1):
        curr = [i] + [0] * len(hyp)
        for j, hc in enumerate(hyp, 1):
            curr[j] = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + (0 if rc == hc else 1))
        prev = curr
    return prev[-1] / len(ref)
