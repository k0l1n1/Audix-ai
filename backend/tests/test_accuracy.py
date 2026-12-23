from __future__ import annotations

from app.services.accuracy import normalize_words, score, word_error_rate


def test_normalize_words_ignores_case_punctuation_and_curly_apostrophes():
    assert normalize_words("  Hello, World!  It\u2019s fine.  ") == ["hello", "world", "it's", "fine"]


def test_word_error_rate_is_zero_for_identical_text():
    result = score("VoxAI hears every word.", "voxai hears every word")
    assert result.wer == 0.0
    assert (result.substitutions, result.deletions, result.insertions) == (0, 0, 0)
    assert result.reference_words == 4 and result.hypothesis_words == 4


def test_word_error_rate_counts_substitution_deletion_and_insertion():
    sub = score("a b c", "a x c")
    assert (sub.substitutions, sub.deletions, sub.insertions) == (1, 0, 0)
    assert sub.wer == 1 / 3

    deletion = score("a b c", "a c")
    assert (deletion.substitutions, deletion.deletions, deletion.insertions) == (0, 1, 0)

    insertion = score("a b", "a b extra words")
    assert (insertion.substitutions, insertion.deletions, insertion.insertions) == (0, 0, 2)
    assert insertion.wer == 1.0


def test_word_error_rate_handles_empty_hypothesis_and_empty_reference():
    assert word_error_rate("one two three", "") == 1.0
    assert word_error_rate("", "anything") == 0.0
