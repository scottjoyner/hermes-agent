"""Pin the recovered SensorGraph MCP catalog entry to its read-only surface.

Host x1-370 is unreachable. The committed catalog entry is the durable record
of what was recovered from it; these checks stop a later edit from silently
adding write/mutation capabilities or dropping the source commit refs.
"""

from pathlib import Path

import yaml

MANIFEST = (
    Path(__file__).resolve().parent.parent
    / "optional-mcps"
    / "sensorgraph"
    / "manifest.yaml"
)

# The only capability backed by committed evidence (source commit 565d4addc).
READ_ONLY_TOOLS = frozenset({"sensing_status"})

SOURCE_COMMITS = (
    "565d4addc0944a34e79f057de3ecbd62c2be7d14",
    "438c10902860038a105db97ad8fe8614d9b85798",
    "356b37dfa71a98d399f44ff73cd2b6d50feed9e9",
)

WRITE_MARKERS = ("set_", "write_", "create_", "delete_", "update_", "ingest", "mutate")


def _manifest() -> dict:
    assert MANIFEST.is_file(), f"missing recovered catalog entry: {MANIFEST}"
    data = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_sensorgraph_entry_is_present_and_valid():
    data = _manifest()
    assert data["manifest_version"] == 1
    assert data["name"] == "sensorgraph"
    assert data["description"].strip()
    assert data["transport"]["type"] == "http"
    assert data["auth"]["type"] == "none"


def test_sensorgraph_defaults_are_read_only():
    data = _manifest()
    enabled = data["tools"]["default_enabled"]
    assert isinstance(enabled, list)
    assert enabled, "the recovered read-only tool must stay enabled"
    assert len(enabled) == len(set(enabled)), "duplicate tool names"
    assert set(enabled) <= READ_ONLY_TOOLS, (
        f"unverified tool capabilities in catalog entry: {set(enabled) - READ_ONLY_TOOLS}"
    )
    for name in enabled:
        assert not name.startswith(WRITE_MARKERS), f"mutating tool pinned: {name}"


def test_sensorgraph_entry_keeps_source_commit_refs():
    data = _manifest()
    source = data["source"]
    assert isinstance(source, str)
    for sha in SOURCE_COMMITS:
        assert sha in source, f"lost provenance ref {sha}"
