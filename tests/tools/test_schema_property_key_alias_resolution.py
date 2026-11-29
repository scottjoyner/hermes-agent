"""Hermetic coverage for the pure tool-schema property-key alias resolver.

``tools.schema_sanitizer._rename_property_keys`` computes the
``{wire_name: model_visible_name}`` map for one ``properties`` dict. It is the
single source of truth for the schema-rewrite side of property-key aliasing:
``_sanitize_node`` renames model-facing keys with it, and
``unrename_tool_args`` independently recomputes the reverse map at dispatch
time so a model can only ever emit keys that resolve back to the wire names.

The helper is pure — it only reads the dict handed in and returns a new dict;
no client, credentials, network, or filesystem is involved. These tests pin
the contract that the rewrite and dispatch sides must agree on:

* conforming keys are left alone and never appear as rename sources
* illegal characters map deterministically to conforming names
* collisions are deduped with numeric suffixes in insertion order, and
  existing conforming keys always win the name they already own
* truncation to 64 chars leaves room for the collision suffix
* empty / unicode / punctuation-only keys have stable fallbacks
* results are order-independent where the contract says they are, and
  deliberately order-dependent for two competing illegal keys
"""
from __future__ import annotations

import re

from tools.schema_sanitizer import _rename_property_keys, unrename_tool_args

_CONFORMING = re.compile(r"^[a-zA-Z0-9_.-]{1,64}$")


# ── no-op inputs ────────────────────────────────────────────────────────────


def test_empty_properties_dict_has_no_aliases():
    assert _rename_property_keys({}, "<tool>.properties") == {}


def test_all_conforming_keys_are_omitted_from_alias_map():
    props = {"normal": 1, "nested.key": 2, "dash-key_3": 3, "A" * 64: 4}
    assert _rename_property_keys(props, "<tool>.properties") == {}


# ── basic aliasing ──────────────────────────────────────────────────────────


def test_illegal_chars_are_replaced_with_underscores():
    props = {"issue_class~neq": 1, "meta.<field>[<operator>]": 2}
    aliases = _rename_property_keys(props, "<tool>.properties")
    assert aliases == {
        "issue_class~neq": "issue_class_neq",
        "meta.<field>[<operator>]": "meta._field___operator__",
    }
    assert all(_CONFORMING.match(v) for v in aliases.values())


def test_non_ascii_characters_become_underscores():
    assert _rename_property_keys({"café/price": 1}, "p") == {"café/price": "caf__price"}


def test_punctuation_only_key_sanitizes_to_underscores():
    # "~~~" is itself non-conforming, but its sanitized form "___" is valid.
    assert _rename_property_keys({"~~~": 1}, "p") == {"~~~": "___"}


def test_empty_key_falls_back_to_param():
    assert _rename_property_keys({"": 1}, "p") == {"": "param"}


# ── collision handling ──────────────────────────────────────────────────────


def test_existing_conforming_key_wins_its_name_regardless_of_order():
    # "a_b" is already legal, so an illegal key that sanitizes to it must be
    # suffixed — even when the illegal key comes first in insertion order.
    expected = {"a~b": "a_b_2"}
    assert _rename_property_keys({"a~b": 1, "a_b": 2}, "p") == expected
    assert _rename_property_keys({"a_b": 2, "a~b": 1}, "p") == expected


def test_two_illegal_keys_colliding_are_deduped_in_insertion_order():
    first = _rename_property_keys({"a~b": 1, "a b": 2}, "p")
    assert first == {"a~b": "a_b", "a b": "a_b_2"}
    reverse = _rename_property_keys({"a b": 2, "a~b": 1}, "p")
    assert reverse == {"a b": "a_b", "a~b": "a_b_2"}


def test_empty_key_collision_uses_param_suffix():
    assert _rename_property_keys({"": 1, "param": 2}, "p") == {"": "param_2"}


def test_three_way_collision_increments_suffixes():
    props = {"a~b": 1, "a b": 2, "a+b": 3}
    aliases = _rename_property_keys(props, "p")
    assert set(aliases.values()) == {"a_b", "a_b_2", "a_b_3"}
    assert len(set(aliases.values())) == 3


def test_truncation_leaves_room_for_collision_suffix():
    # A sanitized base at the 64-char ceiling must still fit a suffix without
    # exceeding the provider key-length limit.
    long_a, long_b = "L" * 70 + "~", "L" * 70 + " "
    aliases = _rename_property_keys({long_a: 1, long_b: 2}, "p")
    assert aliases == {long_a: "L" * 64, long_b: "L" * 62 + "_2"}
    assert all(len(v) <= 64 and _CONFORMING.match(v) for v in aliases.values())


# ── determinism / purity ────────────────────────────────────────────────────


def test_results_are_deterministic_across_calls():
    props = {"a~b": 1, "a b": 2, "meta.<x>": 3, "ok": 4}
    assert _rename_property_keys(props, "p") == _rename_property_keys(props, "p")


def test_path_argument_only_affects_logging_not_the_result():
    props = {"a~b": 1, "ok": 2}
    assert _rename_property_keys(props, "<tool>.properties") == _rename_property_keys(props, "other")


def test_input_properties_dict_is_not_mutated():
    props = {"issue_class~neq": 1, "normal": 2}
    before = dict(props)
    _rename_property_keys(props, "p")
    assert props == before


# ── rewrite / dispatch agreement ────────────────────────────────────────────


def test_alias_map_round_trips_through_unrename_tool_args():
    # The dispatch-side reverse map is computed independently from the ORIGINAL
    # schema; it must resolve every model-visible alias back to its wire name.
    props = {
        "issue_class~neq": {"type": "string"},
        "a~b": {"type": "integer"},
        "a b": {"type": "number"},
        "normal": {"type": "string"},
    }
    aliases = _rename_property_keys(props, "p")
    original_params = {"type": "object", "properties": props}
    model_args = {alias: 1 for alias in aliases.values()}
    model_args["normal"] = "ok"
    assert unrename_tool_args(original_params, model_args) == {
        "issue_class~neq": 1,
        "a~b": 1,
        "a b": 1,
        "normal": "ok",
    }
