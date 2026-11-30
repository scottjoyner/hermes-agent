"""Pure, offline contract tests for the systemd MainPID props helper.

``_systemd_main_pid_from_props`` is a lookup/filter primitive: it extracts a
positive PID from a parsed ``systemctl show`` property dict and fails closed
(returns ``None``) on missing, empty, non-numeric or non-positive values. It
touches no DB, service, unit file or process — the dict is the stubbed input.
"""

import pytest

pytest.importorskip("pwd")
pytest.importorskip("grp")

import hermes_cli.gateway as gateway_cli


class TestSystemdMainPidFromProps:
    """Pin the lookup/filter and fail-closed behaviour of MainPID parsing."""

    @pytest.mark.parametrize(
        "props,expected",
        [
            ({"MainPID": "12345"}, 12345),
            ({"MainPID": "  678  "}, 678),
            ({"MainPID": "12345", "ActiveState": "active"}, 12345),
            ({"ActiveState": "active"}, None),          # key absent
            ({"MainPID": ""}, None),                    # empty -> "0"
            ({"MainPID": None}, None),                  # None -> "0"
            ({"MainPID": "0"}, None),                   # non-positive
            ({"MainPID": "-1"}, None),                  # crashed service sentinel
            ({"MainPID": "not-a-pid"}, None),           # non-numeric
            ({"MainPID": object()}, None),              # TypeError from int()
        ],
    )
    def test_main_pid_lookup_is_fail_closed(self, props, expected):
        assert gateway_cli._systemd_main_pid_from_props(props) == expected
