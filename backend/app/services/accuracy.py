"""Unicode-aware scoring. Empty references follow jiwer 4 insertion semantics."""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass

import jiwer
import regex
from text_to_num import alpha2digit

_TOKEN = regex.compile(r"\p{N}+(?:[.:]\p{N}+)+|[\p{L}\p{M}\p{N}]+(?:'[\p{L}\p{M}\p{N}]+)*")


def normalize_words(text: str, *, normalize_numbers: bool = False) -> list[str]:
    cleaned = unicodedata.normalize("NFC", text or "").casefold().replace("’", "'")
    if normalize_numbers:
        cleaned = alpha2digit(cleaned, "en", threshold=0)
        cleaned = regex.sub(r"(\d)\s*%", r"\1 percent", cleaned)
    return _TOKEN.findall(cleaned)


@dataclass(frozen=True)
class WERResult:
    wer: float
    substitutions: int
    deletions: int
    insertions: int
    reference_words: int
    hypothesis_words: int


def _normalized(text: str, normalize_numbers: bool) -> str:
    return " ".join(normalize_words(text, normalize_numbers=normalize_numbers))


def score(reference: str, hypothesis: str, *, normalize_numbers: bool = False) -> WERResult:
    out = jiwer.process_words(_normalized(reference, normalize_numbers), _normalized(hypothesis, normalize_numbers))
    return WERResult(out.wer, out.substitutions, out.deletions, out.insertions,
                     len(out.references[0]), len(out.hypotheses[0]))


def word_error_rate(reference: str, hypothesis: str, *, normalize_numbers: bool = False) -> float:
    return score(reference, hypothesis, normalize_numbers=normalize_numbers).wer


def char_error_rate(reference: str, hypothesis: str, *, normalize_numbers: bool = False) -> float:
    return jiwer.cer(_normalized(reference, normalize_numbers), _normalized(hypothesis, normalize_numbers))
