"""Contract tests for the committed MCP tool-listing research datasets.

The raw benchmark rows in mcp-research-data/ are the only durable record of
several expensive live experiments. These checks keep them parseable, keep a
stable column schema across rows, and keep the published summary in sync with
the rows it claims to aggregate. No network calls and no heavy imports.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

DATA_DIR = Path(__file__).resolve().parents[1] / "mcp-research-data"

ROW_FILES = (
    "ue_bench_rows.json",
    "ue_discovery_rows.json",
    "ue_hard_rows.json",
    "ue_hard_haiku_rows.json",
)

COMMON_COLUMNS = {"scenario_id", "mode", "rep", "success"}


def _load(name: str):
    with (DATA_DIR / name).open(encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture(scope="module", autouse=True)
def _data_present():
    if not DATA_DIR.is_dir():
        pytest.skip("mcp-research-data/ not present in this checkout")


@pytest.mark.parametrize("name", ROW_FILES)
def test_rows_have_stable_schema_and_sane_values(name):
    rows = _load(name)
    assert isinstance(rows, list) and rows, f"{name}: expected non-empty rows"

    keysets = {frozenset(row) for row in rows if isinstance(row, dict)}
    assert len(keysets) == 1, f"{name}: inconsistent row columns: {keysets}"
    columns = keysets.pop()
    assert COMMON_COLUMNS <= columns, f"{name}: missing columns {COMMON_COLUMNS - columns}"

    for row in rows:
        where = f"{name}: {(row.get('scenario_id'), row.get('mode'), row.get('rep'))}"
        assert isinstance(row["scenario_id"], str) and row["scenario_id"], where
        assert isinstance(row["rep"], int) and row["rep"] > 0, where
        assert isinstance(row["success"], bool), where
        if row["success"]:
            assert not row.get("error"), f"{where}: successful row has an error"
        for field in ("elapsed_seconds", "api_calls", "prompt_tokens_total"):
            value = row[field]
            assert isinstance(value, (int, float)) and value >= 0, f"{where}: bad {field}"


@pytest.mark.parametrize(
    "name", ("ue_discovery_rows.json", "ue_hard_rows.json", "ue_hard_haiku_rows.json")
)
def test_triples_unique_outside_multi_pass_bench(name):
    rows = _load(name)
    triples = [(r["scenario_id"], r["mode"], r["rep"]) for r in rows]
    assert len(triples) == len(set(triples)), f"{name}: duplicate scenario/mode/rep rows"


def test_bench_summary_matches_rows():
    rows = _load("ue_bench_rows.json")
    summary = _load("ue_bench_summary.json")
    assert isinstance(summary, dict) and summary

    grouped = {}
    for row in rows:
        grouped.setdefault(f"{row['scale']}|{row['mode']}", []).append(row)
    assert set(summary) == set(grouped), "summary cells and row groups disagree"

    for key, cell in sorted(summary.items()):
        group = grouped[key]
        assert cell["n"] == len(group), f"{key}: n mismatch"
        assert cell["succ"] == sum(bool(r["success_rescored"]) for r in group), (
            f"{key}: succ must count rescored verdicts"
        )
        assert cell["itok"] == round(
            sum(r["prompt_tokens_total"] for r in group) / len(group)
        ), f"{key}: itok mismatch"
        assert cell["api"] == pytest.approx(
            round(sum(r["api_calls"] for r in group) / len(group), 1)
        ), f"{key}: api mismatch"
        assert cell["sec"] == pytest.approx(
            round(sum(r["elapsed_seconds"] for r in group) / len(group), 1)
        ), f"{key}: sec mismatch"
        assert cell["usd"] == pytest.approx(
            round(cell["itok"] * 5e-6, 2), abs=0.01
        ), f"{key}: usd does not follow the documented $5/M rate"
