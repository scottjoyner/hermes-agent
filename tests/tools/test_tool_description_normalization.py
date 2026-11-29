"""Hermetic coverage for the pure tool-description normalizer used by the
tool-search catalog listing.

``tools.tool_search._short_desc`` turns a raw tool description into the terse
one-line form embedded in the ``tool_search`` bridge description. It is the
single normalization point between arbitrary author-supplied docstrings and
the model-visible catalog, so its contract is worth pinning down:

* blank/None descriptions normalize to the empty string
* all whitespace runs (spaces, tabs, CR/LF) collapse to one space
* the first sentence wins; a period is kept, ``!``/``?`` are dropped, and
  a newline is *not* a sentence boundary because it was already collapsed
* over-budget text is clipped on a word boundary (hard-clipped when the first
  word alone is too long), trailing ``,;:`` is stripped, and one Unicode
  ellipsis is appended
* the budget counts characters, not bytes, and is fully caller-controlled

The function reads only its string argument and the compiled regex module
constant: no client, credentials, network, filesystem, or global mutable state
is involved. These tests call it directly and assert only on its return value.
"""
from __future__ import annotations

import pytest

from tools.tool_search import _short_desc

_ELLIPSIS = "…"


# ── blank inputs ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("raw", [None, "", "   ", "\t\n", "  \r\n  "])
def test_blank_descriptions_normalize_to_empty_string(raw):
    assert _short_desc(raw) == ""


# ── whitespace normalization ────────────────────────────────────────────────


def test_all_whitespace_runs_collapse_to_single_spaces():
    assert _short_desc("  Open   an\tissue. \r\n Then  close it.  ") == "Open an issue."


def test_newline_is_not_a_sentence_boundary_after_collapse():
    # The sentence-end regex includes "\n", but whitespace is collapsed first,
    # so a newline behaves like a space rather than truncating the text.
    assert _short_desc("first line\nsecond line") == "first line second line"


def test_short_text_is_returned_verbatim_after_collapse():
    assert _short_desc("  Read a file  ") == "Read a file"


# ── first-sentence extraction ───────────────────────────────────────────────


def test_period_terminates_the_first_sentence_and_is_kept():
    assert _short_desc("Open an issue. Then close it.") == "Open an issue."


def test_bang_and_question_mark_terminate_without_the_punctuation():
    assert _short_desc("Do this! And that? Later.") == "Do this"
    assert _short_desc("Really? Yes.") == "Really"


def test_only_the_first_sentence_survives_even_when_it_is_long():
    first = "This is a very long first sentence that keeps going and going and going."
    assert _short_desc(first + " Second sentence that must not appear.") == (
        "This is a very long first sentence that keeps going and…"
    )


def test_repeated_punctuation_collapses_to_the_first_period():
    assert _short_desc("trailing... and more") == "trailing."


def test_decimal_point_and_abbreviation_split_at_the_first_dot():
    # Documented quirks: the helper splits on the first "." unconditionally,
    # so decimals and abbreviations truncate early. Pin the current behaviour
    # so a future change is deliberate rather than accidental.
    assert _short_desc("3.14 is pi.") == "3."
    assert _short_desc("e.g. something happens") == "e."


# ── clipping ────────────────────────────────────────────────────────────────


def test_over_budget_text_clips_on_a_word_boundary():
    result = _short_desc("word " * 40)
    assert result.endswith(_ELLIPSIS)
    assert result[:-1].split() == ["word"] * 12
    assert len(result) <= 61  # 60-char budget plus one ellipsis char


def test_single_word_longer_than_budget_is_hard_clipped():
    assert _short_desc("a" * 100) == "a" * 60 + _ELLIPSIS


def test_text_exactly_at_budget_is_not_ellipsized():
    assert _short_desc("a" * 60) == "a" * 60
    assert _short_desc("Hello world", 11) == "Hello world"


def test_trailing_separators_are_stripped_before_the_ellipsis():
    assert _short_desc("abcdefgh,ijklmnop", 9) == "abcdefgh" + _ELLIPSIS
    assert _short_desc("alpha, beta gamma", 7) == "alpha" + _ELLIPSIS
    assert _short_desc("one two; three four", 12) == "one two" + _ELLIPSIS


def test_custom_budget_controls_the_clip_point():
    text = "one two three four five"
    assert _short_desc(text, 10) == "one two" + _ELLIPSIS
    assert _short_desc(text, 100) == text
    assert len(_short_desc(text, 3)) == 4  # 3 chars + ellipsis


def test_zero_budget_yields_a_bare_ellipsis():
    assert _short_desc("some description", 0) == _ELLIPSIS


def test_ellipsis_is_added_once_and_only_when_clipped():
    assert _short_desc("short").count(_ELLIPSIS) == 0
    assert _short_desc("a" * 100).count(_ELLIPSIS) == 1


# ── character semantics / purity ────────────────────────────────────────────


def test_unicode_counts_as_characters_not_bytes():
    assert _short_desc("café naïve résumé", 8) == "café" + _ELLIPSIS
    assert _short_desc("😀" * 100, 4) == "😀" * 4 + _ELLIPSIS


def test_results_are_deterministic_across_calls():
    raw = "  Fetch a  user's profile. Then cache it. "
    assert _short_desc(raw) == _short_desc(raw) == _short_desc(raw)
