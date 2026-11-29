"""Hermetic unit tests for the pure memory-provider plugin config field helpers.

The generic dashboard config panel submits every value as a string; these
helpers translate between that wire shape and the native JSON types the
provider config backends store. They do no I/O and touch no credentials, so
they can be exercised directly — no FastAPI client, no temp HERMES_HOME.
"""

import json

import pytest

from hermes_cli import web_server
from plugins.memory.config_schema import (
    KIND_BOOL,
    KIND_JSON,
    KIND_NUMBER,
    KIND_SECRET,
    KIND_SELECT,
    KIND_TEXT,
    ProviderField,
    ProviderFieldOption,
)


UNSET = web_server._UNSET


def _field(**overrides) -> ProviderField:
    attrs = {"key": "field", "label": "Field"}
    attrs.update(overrides)
    return ProviderField(**attrs)


# ---------------------------------------------------------------------------
# _coerce_field_value — select
# ---------------------------------------------------------------------------


def test_select_accepts_an_allowed_value():
    field = _field(kind=KIND_SELECT, options=(ProviderFieldOption("a", "A"), ProviderFieldOption("b", "B")))
    assert web_server._coerce_field_value(field, "b") == "b"


def test_select_blank_falls_back_to_declared_default():
    field = _field(
        kind=KIND_SELECT,
        default="local",
        options=(ProviderFieldOption("local", "Local"), ProviderFieldOption("cloud", "Cloud")),
    )
    assert web_server._coerce_field_value(field, "  ") == "local"


def test_select_rejects_value_outside_allowed_options():
    field = _field(kind=KIND_SELECT, options=(ProviderFieldOption("a", "A"),))
    with pytest.raises(ValueError, match="field"):
        web_server._coerce_field_value(field, "spaceship")


# ---------------------------------------------------------------------------
# _coerce_field_value — bool (shared truthy semantics)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("raw", ["true", "TRUE", "1", "yes", "on"])
def test_bool_truthy_strings(raw):
    assert web_server._coerce_field_value(_field(kind=KIND_BOOL), raw) is True


@pytest.mark.parametrize("raw", ["false", "FALSE", "0", "no", "off", "", "garbage"])
def test_bool_falsy_strings(raw):
    assert web_server._coerce_field_value(_field(kind=KIND_BOOL), raw) is False


# ---------------------------------------------------------------------------
# _coerce_field_value — number
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("42", 42), ("-7", -7), ("3.5", 3.5), ("42.0", 42)],
)
def test_number_coerces_to_int_or_float(raw, expected):
    result = web_server._coerce_field_value(_field(kind=KIND_NUMBER), raw)
    assert result == expected
    assert type(result) is type(expected)


def test_number_blank_is_unset():
    assert web_server._coerce_field_value(_field(kind=KIND_NUMBER), "  ") is UNSET


def test_number_malformed_raises():
    with pytest.raises(ValueError, match="field"):
        web_server._coerce_field_value(_field(kind=KIND_NUMBER), "many")


# ---------------------------------------------------------------------------
# _coerce_field_value — json
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    ['{"k": "v"}', '["a", "b"]', '{"nested": [1, 2]}'],
)
def test_json_decodes_object_and_array_strings(raw):
    assert web_server._coerce_field_value(_field(kind=KIND_JSON), raw) == json.loads(raw)


def test_json_blank_is_unset():
    assert web_server._coerce_field_value(_field(kind=KIND_JSON), "") is UNSET


def test_json_malformed_raises():
    with pytest.raises(ValueError, match="field"):
        web_server._coerce_field_value(_field(kind=KIND_JSON), "{nope")


@pytest.mark.parametrize("raw", ["5", '"text"', "null", "true"])
def test_json_rejects_scalar_values(raw):
    with pytest.raises(ValueError, match="object or array"):
        web_server._coerce_field_value(_field(kind=KIND_JSON), raw)


# ---------------------------------------------------------------------------
# _coerce_field_value — text / secret
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("kind", [KIND_TEXT, KIND_SECRET])
def test_text_and_secret_blank_clears_the_key(kind):
    assert web_server._coerce_field_value(_field(kind=kind), "  ") is UNSET


@pytest.mark.parametrize("kind", [KIND_TEXT, KIND_SECRET])
def test_text_and_secret_trim_whitespace(kind):
    assert web_server._coerce_field_value(_field(kind=kind), "  value  ") == "value"


def test_unset_sentinel_is_distinct_from_none():
    # Callers use identity against _UNSET to decide whether to delete a key;
    # it must never be confused with a real None value.
    assert UNSET is not None


# ---------------------------------------------------------------------------
# _serialize_field_value
# ---------------------------------------------------------------------------


def test_serialize_missing_value_returns_declared_default():
    field = _field(default="fallback", kind=KIND_NUMBER)
    assert web_server._serialize_field_value(field, None) == "fallback"


@pytest.mark.parametrize(
    ("stored", "expected"),
    [("yes", "true"), (True, "true"), ("off", "false"), (0, "false")],
)
def test_serialize_bool_always_yields_lowercase_boolean(stored, expected):
    assert web_server._serialize_field_value(_field(kind=KIND_BOOL), stored) == expected


@pytest.mark.parametrize(
    "stored",
    [{"k": "v"}, ["a", "b"]],
)
def test_serialize_json_reencodes_containers(stored):
    assert web_server._serialize_field_value(_field(kind=KIND_JSON), stored) == json.dumps(stored)


def test_serialize_json_scalar_falls_back_to_str():
    assert web_server._serialize_field_value(_field(kind=KIND_JSON), 5) == "5"


@pytest.mark.parametrize(
    ("kind", "stored", "expected"),
    [
        (KIND_NUMBER, 42, "42"),
        (KIND_NUMBER, 3.5, "3.5"),
        (KIND_TEXT, "value", "value"),
        (KIND_SECRET, "s3cret", "s3cret"),
    ],
)
def test_serialize_other_kinds_stringify(kind, stored, expected):
    assert web_server._serialize_field_value(_field(kind=kind), stored) == expected


# ---------------------------------------------------------------------------
# round-trip through both helpers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "raw", "canonical"),
    [
        (KIND_BOOL, "yes", "true"),
        (KIND_BOOL, "0", "false"),
        (KIND_NUMBER, "42", "42"),
        (KIND_NUMBER, "3.5", "3.5"),
        (KIND_JSON, '{"x": 1}', '{"x": 1}'),
        (KIND_JSON, '["a"]', '["a"]'),
        (KIND_TEXT, " hello ", "hello"),
        (KIND_SECRET, " key ", "key"),
    ],
)
def test_coerce_then_serialize_is_stable(kind, raw, canonical):
    field = _field(kind=kind)
    native = web_server._coerce_field_value(field, raw)
    assert web_server._serialize_field_value(field, native) == canonical


# ---------------------------------------------------------------------------
# _provider_field_entry — static UI descriptor
# ---------------------------------------------------------------------------


def test_provider_field_entry_exposes_declaration_without_values():
    field = _field(
        key="mode",
        label="Mode",
        kind=KIND_SELECT,
        description="Where to run",
        info="longer help",
        placeholder="pick one",
        inline=True,
        group="advanced",
        options=(ProviderFieldOption("a", "Alpha", "first"),),
    )
    entry = web_server._provider_field_entry(field)

    assert entry["key"] == "mode"
    assert entry["kind"] == KIND_SELECT
    assert entry["inline"] is True
    assert entry["group"] == "advanced"
    assert entry["info"] == "longer help"
    assert entry["options"] == [{"value": "a", "label": "Alpha", "description": "first"}]
    assert "default" not in entry
    assert "value" not in entry
