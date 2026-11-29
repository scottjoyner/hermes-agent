"""Hermetic coverage for the pure Anthropic tool input-schema normalizer.

``agent.anthropic_adapter._normalize_tool_input_schema`` is the last-line
guard that keeps tool input schemas acceptable to Anthropic's strict
validator.  It is pure: no client, credentials, network, or filesystem — it
only reshapes the schema fragment handed in.  These tests pin that contract:

* falsy / non-dict input degrades to a plain object schema
* nullable ``anyOf``/``oneOf`` unions collapse to the non-null branch with
  ``keep_nullable_hint=False`` (no OpenAPI ``nullable`` extension leaks out)
* metadata on the union node is carried over to the surviving branch
* meaningful (non-nullable) unions nested under properties survive untouched
* top-level ``oneOf``/``allOf``/``anyOf`` are stripped and a plain object
  type is supplied when the root had no ``type``
* an object-typed root without a dict ``properties`` gets ``properties: {}``
* the caller's input is never mutated
"""
from __future__ import annotations

import copy

import pytest

from agent.anthropic_adapter import _normalize_tool_input_schema


_DEFAULT = {"type": "object", "properties": {}}


# ── falsy / non-dict inputs degrade to a plain object schema ───────────────


@pytest.mark.parametrize("schema", [None, {}, "", 0, False, []])
def test_falsy_or_non_dict_schema_falls_back_to_plain_object(schema):
    assert _normalize_tool_input_schema(schema) == _DEFAULT


# ── well-formed schemas are preserved ──────────────────────────────────────


def test_plain_object_schema_passes_through():
    schema = {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    }
    assert _normalize_tool_input_schema(schema) == schema


def test_non_object_root_keeps_its_type_without_properties():
    # A scalar root schema is legal; ``properties`` is only injected for
    # object roots, so a plain string schema must come back unchanged.
    assert _normalize_tool_input_schema({"type": "string"}) == {"type": "string"}


# ── nullable union collapsing ──────────────────────────────────────────────


@pytest.mark.parametrize("union_key", ["anyOf", "oneOf"])
def test_nullable_union_collapses_to_non_null_branch(union_key):
    schema = {
        "type": "object",
        "properties": {
            "query": {union_key: [{"type": "string"}, {"type": "null"}]},
        },
        "required": ["query"],
    }
    out = _normalize_tool_input_schema(schema)
    assert out["properties"]["query"] == {"type": "string"}
    assert out["required"] == ["query"]


def test_nullable_hint_is_not_emitted():
    # Anthropic's strict converters reject the OpenAPI-style ``nullable``
    # keyword, so collapsing must leave no hint behind.
    schema = {
        "type": "object",
        "properties": {
            "maybe": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
        },
    }
    collapsed = _normalize_tool_input_schema(schema)["properties"]["maybe"]
    assert "nullable" not in collapsed
    assert "anyOf" not in collapsed


def test_union_node_metadata_is_carried_onto_surviving_branch():
    schema = {
        "type": "object",
        "properties": {
            "x": {
                "oneOf": [{"type": "integer"}, {"type": "null"}],
                "title": "X",
                "description": "an int",
                "default": None,
                "examples": [1],
            },
        },
    }
    out = _normalize_tool_input_schema(schema)["properties"]["x"]
    assert out == {
        "type": "integer",
        "title": "X",
        "description": "an int",
        "default": None,
        "examples": [1],
    }


def test_nullable_union_inside_array_items_is_collapsed():
    schema = {
        "type": "array",
        "items": {"anyOf": [{"type": "string"}, {"type": "null"}]},
    }
    assert _normalize_tool_input_schema(schema) == {
        "type": "array",
        "items": {"type": "string"},
    }


def test_meaningful_non_nullable_union_is_left_alone():
    # Two non-null branches is a real union, not an optional marker; only
    # the root-level combinators are banned, nested ones must survive.
    union = {"anyOf": [{"type": "string"}, {"type": "integer"}]}
    schema = {"type": "object", "properties": {"a": union}}
    out = _normalize_tool_input_schema(schema)
    assert out["properties"]["a"] == union


# ── top-level combinators are stripped ─────────────────────────────────────


@pytest.mark.parametrize("banned", ["anyOf", "oneOf", "allOf"])
def test_top_level_combinator_is_stripped_and_type_defaulted(banned):
    schema = {banned: [{"type": "object"}]}
    assert _normalize_tool_input_schema(schema) == _DEFAULT


def test_top_level_combinator_preserves_sibling_metadata():
    schema = {
        "description": "a union",
        "title": "Thing",
        "anyOf": [{"type": "string"}, {"type": "integer"}],
    }
    assert _normalize_tool_input_schema(schema) == {
        "description": "a union",
        "title": "Thing",
        "type": "object",
        "properties": {},
    }


def test_top_level_combinator_keeps_explicit_type():
    schema = {"type": "object", "oneOf": [{"properties": {"a": {"type": "string"}}}],
              "properties": {"a": {"type": "string"}}}
    out = _normalize_tool_input_schema(schema)
    assert "oneOf" not in out
    assert out["type"] == "object"
    assert out["properties"] == {"a": {"type": "string"}}


# ── object roots always get a properties mapping ───────────────────────────


def test_object_root_without_properties_gets_empty_mapping():
    assert _normalize_tool_input_schema({"type": "object", "description": "d"}) == {
        "type": "object",
        "description": "d",
        "properties": {},
    }


def test_object_root_with_non_dict_properties_is_repaired():
    assert _normalize_tool_input_schema({"type": "object", "properties": "bad"}) == {
        "type": "object",
        "properties": {},
    }


# ── purity ──────────────────────────────────────────────────────────────────


def test_input_schema_is_not_mutated():
    schema = {
        "type": "object",
        "properties": {
            "a": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        },
        "required": ["a"],
    }
    before = copy.deepcopy(schema)
    out = _normalize_tool_input_schema(schema)
    assert schema == before
    assert out is not schema
