"""Regression coverage for a timed-out call to an unreachable remote MCP.

When a hosted MCP that supplies graph/sensing tools goes away, tool calls do
not always fail fast at the transport layer — the RPC round-trip can hang
until the server's configured ``timeout`` elapses.  There was no handler-level
test for that case.  ``_make_tool_handler`` must turn the resulting
``TimeoutError`` into a structured ``{"error": ...}`` result (never raise into
the agent loop) and charge the circuit breaker, so repeated timeouts against
a dead host eventually stop the model from retrying forever.
"""

import json
from unittest.mock import MagicMock

from tools import mcp_tool
from tools.mcp_tool import _make_tool_handler


def test_timed_out_call_to_unreachable_mcp_returns_json_error_and_charges_breaker(
    monkeypatch,
):
    server = mcp_tool.MCPServerTask("remote-graph-mcp")
    server.session = MagicMock()
    monkeypatch.setitem(mcp_tool._servers, "remote-graph-mcp", server)
    monkeypatch.setitem(mcp_tool._server_error_counts, "remote-graph-mcp", 0)
    monkeypatch.delitem(
        mcp_tool._server_breaker_opened_at, "remote-graph-mcp", raising=False
    )

    def _timed_out(coro_or_factory, timeout=None):
        if callable(coro_or_factory):
            coro_or_factory().close()
        raise TimeoutError(
            f"MCP call timed out after {timeout}s (configured timeout: {timeout}s)"
        )

    monkeypatch.setattr(mcp_tool, "_run_on_mcp_loop", _timed_out)

    handler = _make_tool_handler("remote-graph-mcp", "sensing_status", 5.0)
    result = json.loads(handler({}))

    assert "error" in result, result
    assert "timed out" in result["error"].lower(), result
    assert mcp_tool._server_error_counts["remote-graph-mcp"] == 1, (
        "a timed-out call must count toward the circuit breaker so repeated "
        "timeouts eventually stop the model from retrying a dead server"
    )
