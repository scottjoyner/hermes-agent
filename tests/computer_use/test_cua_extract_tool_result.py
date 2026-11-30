"""Hermetic coverage for the pure MCP tool-result flattening helper.

``tools.computer_use.cua_backend._extract_tool_result`` converts an MCP
``CallToolResult``-shaped object into a plain dict that the cua backend can
consume. It is deliberately a plain function of its argument:

* text content parts are joined (blank parts dropped) and parsed as JSON only
  when the joined text starts with ``{`` or ``[``
* image parts become parallel ``images`` / ``image_mime_types`` lists
* ``structuredContent`` is passed through (empty value becomes ``None``)
* ``isError`` is detected by identity with ``True`` (no truthiness coercion)

The helper touches no subprocess, event loop, filesystem, credentials,
network, or mutable global state. Every test below passes a tiny
``SimpleNamespace`` stand-in and asserts only on the returned dict.
"""
from __future__ import annotations

from types import SimpleNamespace

from tools.computer_use.cua_backend import _extract_tool_result


# ── empty / minimal results ─────────────────────────────────────────────────


def test_bare_result_yields_all_defaults():
    assert _extract_tool_result(SimpleNamespace()) == {
        "data": None,
        "images": [],
        "image_mime_types": [],
        "structuredContent": None,
        "isError": False,
    }


def test_none_content_is_treated_as_empty():
    out = _extract_tool_result(SimpleNamespace(content=None))
    assert out["data"] is None
    assert out["images"] == []


def test_unknown_part_types_are_ignored():
    out = _extract_tool_result(SimpleNamespace(
        content=[
            SimpleNamespace(type="audio", data="QUJD"),
            SimpleNamespace(type="resource", uri="file:///tmp/x"),
            SimpleNamespace(),  # no .type at all
        ]
    ))
    assert out == {
        "data": None,
        "images": [],
        "image_mime_types": [],
        "structuredContent": None,
        "isError": False,
    }


# ── text parts ──────────────────────────────────────────────────────────────


def test_text_parts_joined_with_newline_and_blanks_dropped():
    out = _extract_tool_result(SimpleNamespace(
        content=[
            SimpleNamespace(type="text", text="first"),
            SimpleNamespace(type="text", text=""),
            SimpleNamespace(type="text", text=None),
            SimpleNamespace(type="text", text="second"),
        ]
    ))
    assert out["data"] == "first\nsecond"


def test_text_part_with_missing_text_attribute_is_blank():
    out = _extract_tool_result(SimpleNamespace(
        content=[SimpleNamespace(type="text")]
    ))
    assert out["data"] == ""


def test_json_object_text_is_parsed():
    out = _extract_tool_result(SimpleNamespace(
        content=[SimpleNamespace(type="text", text='{"ok": true, "n": 2}')]
    ))
    assert out["data"] == {"ok": True, "n": 2}


def test_json_array_text_is_parsed():
    out = _extract_tool_result(SimpleNamespace(
        content=[SimpleNamespace(type="text", text="[1, 2, 3]")]
    ))
    assert out["data"] == [1, 2, 3]


def test_json_scalar_text_stays_a_string():
    # Only {" or [ triggers parsing — a bare number is plain text.
    out = _extract_tool_result(SimpleNamespace(
        content=[SimpleNamespace(type="text", text="42")]
    ))
    assert out["data"] == "42"


def test_malformed_json_text_falls_back_to_raw_string():
    raw = '{"unclosed":'
    out = _extract_tool_result(SimpleNamespace(
        content=[SimpleNamespace(type="text", text=raw)]
    ))
    assert out["data"] == raw


def test_leading_whitespace_does_not_prevent_json_parsing():
    out = _extract_tool_result(SimpleNamespace(
        content=[SimpleNamespace(type="text", text='  \n{"x": 1}')]
    ))
    assert out["data"] == {"x": 1}


# ── image parts ─────────────────────────────────────────────────────────────


def test_image_parts_produce_parallel_lists():
    out = _extract_tool_result(SimpleNamespace(
        content=[
            SimpleNamespace(type="image", data="QUJD", mimeType="image/png"),
            SimpleNamespace(type="image", data="REVG"),
        ]
    ))
    assert out["images"] == ["QUJD", "REVG"]
    assert out["image_mime_types"] == ["image/png", ""]


def test_image_part_without_data_is_dropped():
    out = _extract_tool_result(SimpleNamespace(
        content=[
            SimpleNamespace(type="image", data=None, mimeType="image/png"),
            SimpleNamespace(type="image", data="QUJD", mimeType="image/jpeg"),
        ]
    ))
    assert out["images"] == ["QUJD"]
    assert out["image_mime_types"] == ["image/jpeg"]


# ── structuredContent / isError identity ────────────────────────────────────


def test_structured_content_is_passed_through():
    structured = {"windows": [{"id": 1}]}
    out = _extract_tool_result(SimpleNamespace(structuredContent=structured))
    assert out["structuredContent"] is structured


def test_empty_structured_content_normalizes_to_none():
    for empty in ({}, [], "", 0, None):
        out = _extract_tool_result(SimpleNamespace(structuredContent=empty))
        assert out["structuredContent"] is None


def test_is_error_requires_identity_with_true():
    for value in (True, 1, "true", ["x"]):
        out = _extract_tool_result(SimpleNamespace(isError=value))
        assert out["isError"] is (value is True)


def test_each_call_returns_fresh_containers():
    result = SimpleNamespace(
        content=[
            SimpleNamespace(type="text", text="hi"),
            SimpleNamespace(type="image", data="QUJD"),
        ]
    )
    first = _extract_tool_result(result)
    second = _extract_tool_result(result)
    assert first == second
    assert first["images"] is not second["images"]
    assert first["image_mime_types"] is not second["image_mime_types"]
