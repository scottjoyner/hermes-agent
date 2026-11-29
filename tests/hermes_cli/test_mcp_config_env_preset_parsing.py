"""Hermetic contract tests for pure MCP server config parsing helpers.

``_parse_env_assignments`` turns ``--env KEY=VALUE`` CLI arguments into the
env map stored on an MCP server, ``_bearer_auth_headers`` builds the persisted
header template, and ``_apply_mcp_preset`` fills omitted transport details.
All three are pure: no config files, servers, or subprocesses are involved.
"""

import pytest


class TestParseEnvAssignments:
    def test_none_and_empty_input_return_empty_map(self):
        from hermes_cli.mcp_config import _parse_env_assignments

        assert _parse_env_assignments(None) == {}
        assert _parse_env_assignments([]) == {}

    def test_blank_items_are_skipped(self):
        from hermes_cli.mcp_config import _parse_env_assignments

        assert _parse_env_assignments(["", "   ", "  TOKEN=abc  "]) == {
            "TOKEN": "abc"
        }

    def test_splits_on_first_equals_only_and_keeps_value_verbatim(self):
        from hermes_cli.mcp_config import _parse_env_assignments

        # Only the whole item is stripped; text after the first '=' is kept,
        # including further '=' characters and its leading whitespace.
        assert _parse_env_assignments(["  API_KEY = a=b = c  "]) == {
            "API_KEY": " a=b = c"
        }

    def test_empty_value_is_allowed(self):
        from hermes_cli.mcp_config import _parse_env_assignments

        assert _parse_env_assignments(["EMPTY="]) == {"EMPTY": ""}

    def test_duplicate_key_last_one_wins(self):
        from hermes_cli.mcp_config import _parse_env_assignments

        assert _parse_env_assignments(["KEY=first", "KEY=second"]) == {
            "KEY": "second"
        }

    def test_non_string_items_are_coerced(self):
        from hermes_cli.mcp_config import _parse_env_assignments

        class _StrLike:
            def __str__(self):
                return "COUNT=3"

        assert _parse_env_assignments([_StrLike()]) == {"COUNT": "3"}

    @pytest.mark.parametrize("raw", ["NO_EQUALS", " =value"])
    def test_malformed_items_are_rejected(self, raw):
        from hermes_cli.mcp_config import _parse_env_assignments

        with pytest.raises(ValueError, match="Invalid --env value"):
            _parse_env_assignments([raw])

    @pytest.mark.parametrize(
        "key", ["1KEY", "A-B", "A.B", "A/B", "A B", "$TOKEN", "key with space"]
    )
    def test_invalid_env_variable_names_are_rejected(self, key):
        from hermes_cli.mcp_config import _parse_env_assignments

        with pytest.raises(ValueError, match="Invalid --env variable name"):
            _parse_env_assignments([f"{key}=value"])


class TestBearerAuthHeaders:
    def test_template_uses_normalized_env_key(self):
        from hermes_cli.mcp_config import _bearer_auth_headers

        assert _bearer_auth_headers("My Server") == {
            "Authorization": "Bearer ${MCP_MY_SERVER_API_KEY}"
        }


class TestApplyMcpPreset:
    @staticmethod
    def _apply(**kwargs):
        from hermes_cli.mcp_config import _apply_mcp_preset

        defaults = {
            "name": "srv",
            "preset_name": None,
            "url": None,
            "command": None,
            "cmd_args": [],
            "server_config": {},
        }
        defaults.update(kwargs)
        return _apply_mcp_preset(**defaults)

    def test_no_preset_leaves_inputs_unchanged(self):
        config = {}
        url, command, args, applied = self._apply(
            url="http://x/mcp", command="cmd", cmd_args=["a"], server_config=config
        )
        assert (url, command, args, applied) == ("http://x/mcp", "cmd", ["a"], False)
        assert config == {}

    def test_unknown_preset_raises(self):
        with pytest.raises(ValueError, match="Unknown MCP preset"):
            self._apply(preset_name="does-not-exist")

    def test_preset_fills_omitted_transport_details(self):
        config = {}
        url, command, args, applied = self._apply(
            preset_name="codex", server_config=config
        )
        assert (url, command, args, applied) == (None, "codex", ["mcp-server"], True)
        assert config == {"command": "codex", "args": ["mcp-server"]}

    @pytest.mark.parametrize(
        "kwargs", [{"url": "http://x/mcp"}, {"command": "custom"}]
    )
    def test_explicit_transport_wins_over_preset(self, kwargs):
        config = {}
        url, command, args, applied = self._apply(
            preset_name="codex", server_config=config, **kwargs
        )
        assert (url, command, args, applied) == (
            kwargs.get("url"),
            kwargs.get("command"),
            [],
            False,
        )
        assert config == {}

    def test_preset_args_are_a_copy(self):
        _, _, args, _ = self._apply(preset_name="codex", server_config={})
        args.append("extra")
        _, _, fresh_args, _ = self._apply(preset_name="codex", server_config={})
        assert fresh_args == ["mcp-server"]
