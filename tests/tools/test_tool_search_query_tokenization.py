"""Hermetic coverage for the pure query-normalization primitive behind tool search.

``tools.tool_search._tokenize`` turns a raw search query (or an indexed tool
name/description blob) into the lower-cased word tokens consumed by BM25. It is
deliberately a plain function of its argument:

* empty / falsy input yields no tokens
* only ASCII word characters (``[A-Za-z0-9]``) are kept, everything else acts
  as a separator; tokens are lower-cased
* no CamelCase splitting is attempted — ``CamelCase123`` is one token
* non-ASCII letters are *not* word characters, so they split surrounding text

The helper touches no registry, client, credentials, network, filesystem, or
mutable global state. Every test below passes a tiny string literal and asserts
only on the returned token list.
"""
from __future__ import annotations

from tools.tool_search import _tokenize


# ── empty / falsy input ──────────────────────────────────────────────────────


def test_empty_string_returns_no_tokens():
    assert _tokenize("") == []


def test_none_returns_no_tokens():
    # The helper guards with ``if not text`` rather than assuming str.
    assert _tokenize(None) == []


def test_separator_only_input_returns_no_tokens():
    assert _tokenize("--- ... ::: ___ ///") == []


# ── normalization contract ───────────────────────────────────────────────────


def test_tokens_are_lowercased():
    assert _tokenize("Hello WORLD Mixed") == ["hello", "world", "mixed"]


def test_only_ascii_word_characters_are_kept():
    assert _tokenize("issue #123 v2.0 (beta)!") == [
        "issue", "123", "v2", "0", "beta",
    ]


def test_punctuation_and_whitespace_act_as_separators():
    assert _tokenize("  spaced   out\tand\nnewlines ") == [
        "spaced", "out", "and", "newlines",
    ]


def test_name_delimiters_split_into_words():
    # Underscores, dots, colons and hyphens all separate tokens so BM25 can
    # match a query term against part of a tool name such as "mcp_github".
    assert _tokenize("foo.bar:baz-qux") == ["foo", "bar", "baz", "qux"]
    assert _tokenize("A.B_C:D-E") == ["a", "b", "c", "d", "e"]


def test_digits_and_alphanumerics_are_preserved():
    assert _tokenize("123 abc123 0x1F") == ["123", "abc123", "0x1f"]


# ── documented quirks (pin behavior so callers can rely on it) ──────────────


def test_camelcase_is_not_split_only_lowercased():
    assert _tokenize("CamelCase123") == ["camelcase123"]


def test_non_ascii_letters_act_as_separators():
    # The regex is ASCII-only: accented letters split surrounding text rather
    # than being folded or retained.
    assert _tokenize("naïve café") == ["na", "ve", "caf"]


def test_tokenization_is_idempotent_over_its_own_output():
    tokens = _tokenize("Create_GitHub.Issue 42")
    assert tokens == ["create", "github", "issue", "42"]
    assert _tokenize(" ".join(tokens)) == tokens


def test_each_call_returns_a_fresh_list():
    first = _tokenize("shared text")
    second = _tokenize("shared text")
    assert first == second
    assert first is not second
