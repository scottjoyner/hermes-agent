"""Hermetic coverage for the pure dotted-path config helpers.

``hermes_cli.config`` exposes helpers that navigate a nested dict/list
structure by a dotted key (``"agent.max_turns"``, ``"hooks.0.cmd"``, ...):

* ``_get_nested``           — read a leaf, returning an internal sentinel on miss
* ``_unset_nested``         — delete a leaf, pruning emptied dict parents
* ``_strip_dotted_keys``    — bulk-delete a set of leaves, reporting hits
* ``_default_value_for_key`` — look up a leaf in ``DEFAULT_CONFIG``

They are pure: they only touch the structure handed in (or the module-level
``DEFAULT_CONFIG`` constant) — no filesystem, env, config load, or network.
These tests keep the navigation contract (dict *and* list segments, missing
branches, sentinel-vs-``None``) pinned without any CLI state.
"""
from __future__ import annotations

import pytest

from hermes_cli.config import (
    DEFAULT_CONFIG,
    _MISSING,
    _default_value_for_key,
    _get_nested,
    _strip_dotted_keys,
    _unset_nested,
)


# ── _get_nested ────────────────────────────────────────────────────────────


def test_get_nested_dict_path():
    cfg = {"agent": {"max_turns": 500}}
    assert _get_nested(cfg, "agent.max_turns") == 500


def test_get_nested_top_level_leaf():
    assert _get_nested({"model": "gpt"}, "model") == "gpt"


def test_get_nested_navigates_lists():
    cfg = {"hooks": [{"cmd": "a"}, {"cmd": "b"}]}
    assert _get_nested(cfg, "hooks.1.cmd") == "b"
    assert _get_nested(cfg, "hooks.0") == {"cmd": "a"}


def test_get_nested_missing_key_returns_sentinel_not_none():
    cfg = {"agent": {"max_turns": None}}
    # An explicitly stored None is a real value; a missing key is _MISSING.
    assert _get_nested(cfg, "agent.max_turns") is None
    assert _get_nested(cfg, "agent.unknown") is _MISSING
    assert _get_nested(cfg, "no_such_section.leaf") is _MISSING


@pytest.mark.parametrize("path", ["hooks.x", "hooks.9"])
def test_get_nested_bad_list_index_returns_sentinel(path):
    cfg = {"hooks": [{"cmd": "a"}]}
    assert _get_nested(cfg, path) is _MISSING


def test_get_nested_negative_list_index_is_valid():
    # int("-1") indexes from the end, matching Python list semantics.
    cfg = {"hooks": [{"cmd": "a"}, {"cmd": "b"}]}
    assert _get_nested(cfg, "hooks.-1") == {"cmd": "b"}


def test_get_nested_scalar_in_path_returns_sentinel():
    assert _get_nested({"a": 1}, "a.b") is _MISSING


def test_get_nested_does_not_mutate_config():
    cfg = {"a": {"b": [1, 2]}}
    assert _get_nested(cfg, "a.b.0") == 1
    assert cfg == {"a": {"b": [1, 2]}}


# ── _unset_nested ──────────────────────────────────────────────────────────


def test_unset_nested_removes_dict_leaf():
    cfg = {"agent": {"max_turns": 500}, "model": "gpt"}
    assert _unset_nested(cfg, "agent.max_turns") is True
    # The emptied ``agent`` dict is pruned, unrelated top-level keys remain.
    assert cfg == {"model": "gpt"}


def test_unset_nested_prunes_emptied_dict_parents():
    cfg = {"a": {"b": {"c": 1}}}
    assert _unset_nested(cfg, "a.b.c") is True
    # Dict containers emptied by this deletion are dropped recursively.
    assert cfg == {}


def test_unset_nested_preserves_non_empty_siblings():
    cfg = {"a": {"b": {"c": 1, "d": 2}}}
    assert _unset_nested(cfg, "a.b.c") is True
    assert cfg == {"a": {"b": {"d": 2}}}


def test_unset_nested_preserves_user_authored_empty_list():
    cfg = {"a": {"b": {"c": 1}, "keep": []}}
    assert _unset_nested(cfg, "a.b.c") is True
    # The emptied dict ``b`` is pruned, the empty list ``keep`` is kept.
    assert cfg == {"a": {"keep": []}}


def test_unset_nested_pops_list_index_and_prunes_empty_parent():
    cfg = {"hooks": [{"cmd": "a"}]}
    assert _unset_nested(cfg, "hooks.0.cmd") is True
    # The now-empty dict at index 0 is removed from the user list.
    assert cfg == {"hooks": []}


def test_unset_nested_missing_paths_return_false():
    assert _unset_nested({"a": {"b": 1}}, "a.missing") is False
    assert _unset_nested({"a": {"b": 1}}, "x.y") is False
    assert _unset_nested({"hooks": [{"cmd": "a"}]}, "hooks.9") is False
    assert _unset_nested({"a": 1}, "a.b") is False


def test_unset_nested_never_mutates_on_miss():
    cfg = {"a": {"b": 1}}
    assert _unset_nested(cfg, "a.c") is False
    assert cfg == {"a": {"b": 1}}


# ── _strip_dotted_keys ─────────────────────────────────────────────────────


def test_strip_dotted_keys_removes_present_leaves_and_reports_them():
    cfg = {"agent": {"max_turns": 1, "gateway_timeout": 2}, "model": "x"}
    result, stripped = _strip_dotted_keys(
        cfg, {"agent.max_turns", "agent.gateway_timeout", "model", "absent.key"}
    )
    assert result is cfg  # in-place
    assert stripped == {"agent.max_turns", "agent.gateway_timeout", "model"}
    assert cfg == {"agent": {}}


def test_strip_dotted_keys_ignores_absent_and_non_leaf_paths():
    cfg = {"agent": {"max_turns": 1}, "model": "gpt"}
    result, stripped = _strip_dotted_keys(
        cfg, {"agent.nope", "x.y", "agent.max_turns.extra"}
    )
    assert result is cfg
    assert stripped == set()
    assert cfg == {"agent": {"max_turns": 1}, "model": "gpt"}


def test_strip_dotted_keys_removes_top_level_key():
    # A single-segment dotted key is a valid top-level leaf.
    cfg = {"agent": {"max_turns": 1}, "model": "gpt"}
    result, stripped = _strip_dotted_keys(cfg, {"agent"})
    assert result is cfg
    assert stripped == {"agent"}
    assert cfg == {"model": "gpt"}


def test_strip_dotted_keys_handles_list_traversal_safely():
    cfg = {"hooks": [{"cmd": "a"}]}
    result, stripped = _strip_dotted_keys(cfg, {"hooks.0.cmd", "hooks.9.x"})
    assert result is cfg
    # Only dict nodes are traversed; list segments are not supported here.
    assert stripped == set()
    assert cfg == {"hooks": [{"cmd": "a"}]}


def test_strip_dotted_keys_empty_input_is_noop():
    cfg = {"a": 1}
    result, stripped = _strip_dotted_keys(cfg, set())
    assert result is cfg
    assert stripped == set()
    assert cfg == {"a": 1}


# ── _default_value_for_key ─────────────────────────────────────────────────


def test_default_value_for_known_leaf():
    assert _default_value_for_key("model") == DEFAULT_CONFIG["model"]
    assert _default_value_for_key("agent.max_turns") == 500
    assert _default_value_for_key("max_live_sessions") == 16


@pytest.mark.parametrize("key", ["agent", "providers", "does.not.exist"])
def test_default_value_for_dict_node_or_unknown_returns_none(key):
    # Dict nodes and unknown keys both return None (best-effort coercion).
    assert _default_value_for_key(key) is None


def test_default_value_for_list_leaf_returns_the_list():
    # A list is a leaf, so it is returned as-is (only dict nodes yield None).
    assert _default_value_for_key("toolsets") == DEFAULT_CONFIG["toolsets"]
    assert _default_value_for_key("fallback_providers") == []
