"""Contract tests for the pure MCP config bool-normalization helper.

``_parse_boolish`` gates whether an MCP server is enabled and whether the
resources/prompts utility tools are exposed. Its string-token and fallback
semantics are therefore load-bearing at the MCP config boundary. These tests
are hermetic: no servers, SDK objects, or subprocesses are involved.
"""

import logging

import pytest


@pytest.mark.parametrize(
    "value",
    ["true", "TRUE", "True", " true ", "1", " 1 ", "yes", "YES", "on", "ON"],
)
def test_accepts_truthy_string_tokens_case_insensitively(value):
    from tools.mcp_tool import _parse_boolish

    assert _parse_boolish(value, default=False) is True


@pytest.mark.parametrize(
    "value",
    ["false", "FALSE", "False", " false ", "0", " 0 ", "no", "NO", "off", "OFF"],
)
def test_accepts_falsy_string_tokens_case_insensitively(value):
    from tools.mcp_tool import _parse_boolish

    assert _parse_boolish(value, default=True) is False


@pytest.mark.parametrize("value", [True, False])
def test_bool_values_pass_through_regardless_of_default(value):
    from tools.mcp_tool import _parse_boolish

    assert _parse_boolish(value, default=not value) is value


@pytest.mark.parametrize("default", [True, False])
def test_none_returns_default_without_warning(default, caplog):
    from tools.mcp_tool import _parse_boolish

    with caplog.at_level(logging.WARNING, logger="tools.mcp_tool"):
        assert _parse_boolish(None, default=default) is default
    assert not [r for r in caplog.records if "boolean-ish" in r.getMessage()]


@pytest.mark.parametrize(
    "value",
    [
        1,
        0,
        2,
        1.0,
        "",
        "   ",
        "maybe",
        "enabled",
        "y",
        "n",
        "t",
        "f",
        "2",
        "1.0",
        [],
        ["true"],
        {},
        {"enabled": True},
    ],
)
def test_unrecognized_values_fall_back_to_default_with_warning(value, caplog):
    from tools.mcp_tool import _parse_boolish

    for default in (True, False):
        with caplog.at_level(logging.WARNING, logger="tools.mcp_tool"):
            caplog.clear()
            assert _parse_boolish(value, default=default) is default
        assert any("boolean-ish" in r.getMessage() for r in caplog.records)


def test_warning_reports_offending_value_and_default(caplog):
    from tools.mcp_tool import _parse_boolish

    with caplog.at_level(logging.WARNING, logger="tools.mcp_tool"):
        assert _parse_boolish("sometimes", default=False) is False

    message = caplog.records[-1].getMessage()
    assert "sometimes" in message
    assert "default=False" in message
