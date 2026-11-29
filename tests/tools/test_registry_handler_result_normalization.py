"""Hermetic contract tests for the pure ``ToolRegistry._normalize_handler_result`` helper.

``tools.registry`` normalizes whatever a tool handler returns into one of the
two shapes the agent tool pipeline can safely consume: a plain string, or the
single structured exception — the multimodal envelope
(``{"_multimodal": True, "content": [...]}``). Everything else is converted
into a JSON-encoded, structured error string so logging, hooks, budgeting and
persistence never receive a value they cannot slice or size.

``_normalize_handler_result`` is a ``@staticmethod``: it performs no I/O, reads
no global config and takes only ``(name, result)``. These tests pin down its
accept/reject boundary and the exact error contract without registering tools
or dispatching anything, so they stay hermetic even if the registry's runtime
dependencies change.
"""

from __future__ import annotations

import json

import pytest

from tools.registry import ToolRegistry

normalize = ToolRegistry._normalize_handler_result


class TestPassThrough:
    """Already-supported results must be returned unchanged (by identity)."""

    @pytest.mark.parametrize(
        "text",
        [
            "",
            "ok",
            "line one\nline two",
            "unicode ✓ 漢字 🚀",
            '{"already": "json"}',
        ],
    )
    def test_string_result_is_returned_identically(self, text):
        assert normalize("tool", text) is text

    def test_multimodal_envelope_is_returned_identically(self):
        envelope = {
            "_multimodal": True,
            "content": [{"type": "text", "text": "captured"}],
            "text_summary": "captured",
            "extra_key": object(),  # arbitrary extra keys must survive
        }
        assert normalize("computer_use", envelope) is envelope

    def test_multimodal_with_empty_content_list_is_accepted(self):
        envelope = {"_multimodal": True, "content": []}
        assert normalize("capture", envelope) is envelope

    def test_multimodal_content_list_can_hold_any_items(self):
        envelope = {"_multimodal": True, "content": [None, 0, "text", {"x": 1}]}
        assert normalize("capture", envelope) is envelope

    def test_pass_through_does_not_mutate_the_envelope(self):
        content = [{"type": "text", "text": "keep"}]
        envelope = {"_multimodal": True, "content": content, "text_summary": "keep"}
        normalize("capture", envelope)
        assert envelope == {
            "_multimodal": True,
            "content": [{"type": "text", "text": "keep"}],
            "text_summary": "keep",
        }
        assert envelope["content"] is content


class TestUnsupportedResultsBecomeStructuredErrors:
    """Every other result type degrades to a JSON error string, never raises."""

    @pytest.mark.parametrize(
        "result,expected_type",
        [
            (None, "NoneType"),
            (42, "int"),
            (3.5, "float"),
            (True, "bool"),
            (b"bytes", "bytes"),
            ([1, 2], "list"),
            ((1, 2), "tuple"),
            ({1, 2}, "set"),
            ({"ok": True}, "dict"),
        ],
    )
    def test_unsupported_type_yields_structured_error(self, result, expected_type):
        raw = normalize("bad_tool", result)

        assert isinstance(raw, str)
        payload = json.loads(raw)
        assert payload == {
            "error": f"Tool handler returned unsupported result type: {expected_type}",
            "error_type": "tool_result_contract",
            "tool": "bad_tool",
            "result_type": expected_type,
        }

    @pytest.mark.parametrize(
        "envelope",
        [
            {"_multimodal": True},                              # missing content
            {"_multimodal": True, "content": None},
            {"_multimodal": True, "content": "not a list"},
            {"_multimodal": True, "content": (1, 2)},           # tuple, not list
            {"_multimodal": 1, "content": []},                  # truthy but not True
            {"_multimodal": "yes", "content": []},
            {"_multimodal": False, "content": []},
            {"multimodal": True, "content": []},                # wrong key
        ],
    )
    def test_near_miss_multimodal_envelopes_are_rejected(self, envelope):
        raw = normalize("capture", envelope)
        payload = json.loads(raw)
        assert payload["error_type"] == "tool_result_contract"
        assert payload["result_type"] == "dict"
        assert payload["tool"] == "capture"

    def test_custom_object_type_name_is_reported(self):
        class MyResult:
            pass

        payload = json.loads(normalize("custom", MyResult()))
        assert payload["result_type"] == "MyResult"

    def test_error_message_mentions_unsupported_result_type(self):
        payload = json.loads(normalize("t", 42))
        assert "unsupported result type" in payload["error"]

    def test_tool_name_is_embedded_verbatim(self):
        name = "mcp__weird/server:tool"
        assert json.loads(normalize(name, 1))["tool"] == name

    def test_non_ascii_tool_name_is_not_escaped(self):
        raw = normalize("工具", 1)
        assert "工具" in raw
        assert "\\u" not in raw

    def test_result_is_deterministic_for_same_input(self):
        assert normalize("t", 42) == normalize("t", 42)


class TestLogging:
    """Rejections are logged once at ERROR with tool and type for diagnosis."""

    def test_rejection_logs_tool_name_and_type(self, caplog):
        import logging

        with caplog.at_level(logging.ERROR, logger="tools.registry"):
            normalize("logged_tool", 42)

        errors = [r for r in caplog.records if r.levelno == logging.ERROR]
        assert len(errors) == 1
        assert "logged_tool" in errors[0].getMessage()
        assert "int" in errors[0].getMessage()

    def test_pass_through_does_not_log(self, caplog):
        import logging

        with caplog.at_level(logging.ERROR, logger="tools.registry"):
            normalize("ok_tool", "fine")
        assert not [r for r in caplog.records if r.levelno == logging.ERROR]
