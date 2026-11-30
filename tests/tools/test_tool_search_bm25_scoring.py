"""Hermetic coverage for the pure BM25 ranking primitive behind tool search.

``tools.tool_search._bm25_score`` scores one query against one document. It is
the ranking primitive used by ``search_catalog`` to order deferrable tools, and
it is deliberately a plain function of its arguments:

* the query/doc tokens are already normalized by ``_tokenize`` (lower-cased,
  word-character tokens only) — this helper does no case folding of its own
* ``doc_freq`` is the corpus document frequency (number of *documents*
  containing each term), while ``tf`` is counted locally from ``doc_tokens``
* IDF falls as a term becomes common; TF saturates under ``k1``; longer docs
  are penalized under ``b``; the average-document-length input is floored at 1

The function touches only arithmetic on its arguments — no registry, client,
credentials, network, filesystem, or mutable global state. Every test below
builds tiny hand-written token lists and asserts only on the returned float.
"""
from __future__ import annotations

import math

import pytest

from tools.tool_search import _bm25_score

_K1 = 1.5
_B = 0.75


def _idf(n_docs: int, df: int) -> float:
    """The IDF formula the helper uses, kept here for independent expectations."""
    return math.log(1 + (n_docs - df + 0.5) / (df + 0.5))


def _tf_norm(tf: int, dl: int, avg_dl: float,
             k1: float = _K1, b: float = _B) -> float:
    """The TF/length normalization term of BM25, for cross-checking scores."""
    return tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / max(avg_dl, 1.0)))


# ── zero-score edges ────────────────────────────────────────────────────────


def test_empty_document_scores_zero():
    assert _bm25_score(["term"], [], [], 1.0, {"term": 1}, 1) == 0.0


def test_query_term_unknown_to_the_corpus_scores_zero():
    # df == 0 means no document contains the term: it carries no information.
    assert _bm25_score(
        ["missing"], ["term"], [1], 1.0, {"term": 1}, 1,
    ) == 0.0


def test_known_term_absent_from_this_document_scores_zero():
    # The term exists in the corpus (df > 0) but has tf == 0 in this document.
    assert _bm25_score(
        ["term"], ["other"], [1], 1.0, {"term": 1, "other": 1}, 2,
    ) == 0.0


def test_empty_query_scores_zero():
    assert _bm25_score([], ["term"], [1], 1.0, {"term": 1}, 1) == 0.0


# ── a single term, hand-computable ──────────────────────────────────────────


def test_single_term_single_document_matches_hand_computed_bm25():
    # n_docs == df == 1 -> idf = log(4/3); dl == avg_dl == 1 -> norm = 1.
    score = _bm25_score(
        ["issue"], ["issue"], [1], 1.0, {"issue": 1}, 1,
    )
    assert score == pytest.approx(math.log(4 / 3))


def test_multiple_query_terms_contribute_additively():
    q = ["alpha", "beta"]
    doc = ["alpha", "beta"]
    df = {"alpha": 1, "beta": 1}
    score = _bm25_score(q, doc, [2], 2.0, df, 1)
    assert score == pytest.approx(2 * _idf(1, 1) * _tf_norm(1, 2, 2.0))


def test_repeated_query_term_is_counted_once_per_occurrence():
    # The helper is fed pre-tokenized queries; it does not dedupe them.
    once = _bm25_score(["alpha"], ["alpha"], [1], 1.0, {"alpha": 1}, 1)
    twice = _bm25_score(["alpha", "alpha"], ["alpha"], [1], 1.0, {"alpha": 1}, 1)
    assert twice == pytest.approx(2 * once)


# ── corpus statistics ───────────────────────────────────────────────────────


def test_higher_document_frequency_lowers_the_score():
    # df counts documents containing the term: 1 of 10 is rarer than 5 of 10.
    rare = _bm25_score(["term"], ["term"], [1], 1.0, {"term": 1}, 10)
    common = _bm25_score(["term"], ["term"], [1], 1.0, {"term": 5}, 10)
    assert rare > common
    assert rare == pytest.approx(_idf(10, 1) * _tf_norm(1, 1, 1.0))
    assert common == pytest.approx(_idf(10, 5) * _tf_norm(1, 1, 1.0))


def test_term_frequency_saturates_under_k1():
    # Both documents have the same length (2 tokens) so only tf differs.
    one = _bm25_score(["term"], ["term", "filler"], [2], 2.0,
                      {"term": 1, "filler": 1}, 2)
    two = _bm25_score(["term"], ["term", "term"], [2], 2.0,
                      {"term": 1}, 2)
    assert two > one
    assert two < 2 * one  # saturation: doubling tf does not double the score


def test_k1_zero_removes_term_frequency_saturation():
    # With k1 == 0 the TF factor is 1 for any positive tf: presence only.
    one = _bm25_score(["term"], ["term", "filler"], [2], 2.0,
                      {"term": 1, "filler": 1}, 2, k1=0.0)
    two = _bm25_score(["term"], ["term", "term"], [2], 2.0,
                      {"term": 1}, 2, k1=0.0)
    assert one == pytest.approx(two)
    assert one == pytest.approx(_idf(2, 1))


def test_larger_k1_rewards_repeated_terms_more():
    df = {"term": 1, "filler": 1}
    low = _bm25_score(["term"], ["term", "term"], [2], 2.0, df, 2, k1=0.5)
    high = _bm25_score(["term"], ["term", "term"], [2], 2.0, df, 2, k1=3.0)
    assert high > low


# ── length normalization ────────────────────────────────────────────────────


def test_longer_document_is_penalized_when_b_is_positive():
    short = _bm25_score(["term"], ["term", "a", "b", "c"], [4], 4.0,
                        {"term": 1}, 1)
    long = _bm25_score(
        ["term"], ["term"] + ["x"] * 19, [20], 4.0, {"term": 1}, 1,
    )
    assert short > long
    assert short == pytest.approx(_idf(1, 1) * _tf_norm(1, 4, 4.0))
    assert long == pytest.approx(_idf(1, 1) * _tf_norm(1, 20, 4.0))


def test_b_zero_disables_length_normalization():
    short = _bm25_score(["term"], ["term"], [1], 4.0, {"term": 1}, 1, b=0.0)
    long = _bm25_score(
        ["term"], ["term"] + ["x"] * 19, [20], 4.0, {"term": 1}, 1, b=0.0,
    )
    assert short == pytest.approx(long)
    assert short == pytest.approx(_idf(1, 1) * _tf_norm(1, 1, 4.0, b=0.0))


def test_average_document_length_is_floored_at_one():
    # avg_dl of 0 must not divide by zero; it behaves exactly like avg_dl == 1.
    zero = _bm25_score(["term"], ["term"], [1], 0.0, {"term": 1}, 1)
    one = _bm25_score(["term"], ["term"], [1], 1.0, {"term": 1}, 1)
    assert zero == pytest.approx(one)


# ── documented contracts / quirks ───────────────────────────────────────────


def test_tokens_are_matched_case_sensitively_by_this_helper():
    # Callers are expected to pass _tokenize() output. The helper itself does
    # not fold case, so a differently-cased query term simply does not match.
    assert _bm25_score(
        ["Issue"], ["issue"], [1], 1.0, {"issue": 1}, 1,
    ) == 0.0


def test_score_is_derived_from_doc_tokens_not_the_doc_lengths_argument():
    # The implementation computes dl = len(doc_tokens). The parallel
    # doc_lengths vector is accepted for API symmetry but does not affect the
    # result; pin that behavior so a caller cannot rely on it changing scores.
    a = _bm25_score(["term"], ["term"], [1], 4.0, {"term": 1}, 1)
    b = _bm25_score(["term"], ["term"], [9999], 4.0, {"term": 1}, 1)
    assert a == pytest.approx(b)


def test_all_scores_are_non_negative():
    # BM25 is a sum of positive IDF times positive TF normalization terms.
    for df, n_docs in ((1, 1), (1, 10), (5, 10)):
        score = _bm25_score(["a", "b"], ["a", "a", "b"], [3], 3.0,
                            {"a": df, "b": df}, n_docs)
        assert score >= 0.0
        assert math.isfinite(score)
