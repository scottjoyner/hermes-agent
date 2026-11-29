"""Contract tests pinning the tool catalog behind the MCP gauntlet datasets.

The adversarial gauntlet rows record which tool surface each run saw. These
checks pin that surface (catalog sizes and exposure modes), keep the Opus and
Haiku cohorts directly comparable, and validate the per-row call ledger. They
are hermetic: JSON files only, no network and no heavy imports.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

DATA_DIR = Path(__file__).resolve().parents[1] / "mcp-research-data"

# The gauntlet runs against the full 830-tool catalog; the small bench scale
# uses the 62-tool editor catalog. Pin these so a relabelled dataset cannot
# silently change what the published numbers mean.
GAUNTLET_CATALOG_SIZE = 830
EDITOR_CATALOG_SIZE = 62
BENCH_MODES = {"eager", "bridge", "listing"}
GAUNTLET_BASE_MODES = {"bridge", "listing"}

GAUNTLET_FILES = ("ue_hard_rows.json", "ue_hard_haiku_rows.json")


def _load(name: str):
    with (DATA_DIR / name).open(encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture(scope="module", autouse=True)
def _data_present():
    if not DATA_DIR.is_dir():
        pytest.skip("mcp-research-data/ not present in this checkout")


@pytest.mark.parametrize("name", GAUNTLET_FILES)
def test_gauntlet_rows_pin_tool_catalog_and_modes(name):
    rows = _load(name)
    sizes = {row["n_tools_registered"] for row in rows}
    assert sizes == {GAUNTLET_CATALOG_SIZE}, f"{name}: unexpected catalog sizes {sizes}"

    modes = {row["mode"] for row in rows}
    expected = GAUNTLET_BASE_MODES | ({"eager"} if name == "ue_hard_rows.json" else set())
    assert modes == expected, f"{name}: expected modes {expected}, got {modes}"


def test_gauntlet_cohorts_cover_the_same_scenarios():
    hard = _load("ue_hard_rows.json")
    haiku = _load("ue_hard_haiku_rows.json")

    def pairs(rows):
        return {(row["scenario_id"], row["rep"]) for row in rows}

    def triples(rows):
        return {(row["scenario_id"], row["mode"], row["rep"]) for row in rows}

    hard_pairs, haiku_pairs = pairs(hard), pairs(haiku)
    assert hard_pairs == haiku_pairs, "Opus and Haiku gauntlets must run the same tasks"
    assert len(hard_pairs) == 20, f"expected 10 scenarios x 2 reps, got {len(hard_pairs)}"
    assert {rep for _, rep in hard_pairs} == {1, 2}

    # Every task is run in bridge and listing mode; the Opus cohort also has a
    # rep-1 eager arm (all tools exposed, no discovery). Haiku only has the two
    # directly comparable bridge/listing arms.
    expected_hard = {
        (scenario, mode, rep)
        for scenario, rep in hard_pairs
        for mode in GAUNTLET_BASE_MODES
    } | {(scenario, "eager", 1) for scenario, _ in hard_pairs}
    assert triples(hard) == expected_hard, "ue_hard_rows.json: incomplete arm coverage"
    assert triples(haiku) == {
        (scenario, mode, rep)
        for scenario, rep in haiku_pairs
        for mode in GAUNTLET_BASE_MODES
    }, "ue_hard_haiku_rows.json: incomplete arm coverage"
    assert triples(haiku) <= triples(hard), "Haiku arms must be a subset of the Opus arms"


@pytest.mark.parametrize("name", GAUNTLET_FILES)
def test_gauntlet_call_ledgers_are_consistent(name):
    for row in _load(name):
        where = f"{name}: {(row['scenario_id'], row['mode'], row['rep'])}"
        ue_calls, bridge_calls = row["ue_calls"], row["bridge_calls"]
        assert isinstance(ue_calls, list), where
        assert all(isinstance(name, str) for name in ue_calls), where
        assert isinstance(bridge_calls, list), where
        assert all(
            isinstance(entry, list)
            and len(entry) == 2
            and all(isinstance(part, str) for part in entry)
            for entry in bridge_calls
        ), f"{where}: bridge ledger entries must be [verb, query] pairs"
        assert bool(row["first_tool"]) == bool(ue_calls), f"{where}: first_tool/calls disagree"
        assert isinstance(row["wrong_calls"], int), where
        assert 0 <= row["wrong_calls"] <= len(ue_calls), f"{where}: bad wrong_calls"
        assert not row["first_correct"] or row["final_correct"], f"{where}: verdict regressed"
        if row["success"]:
            assert row["final_correct"], f"{where}: success without a correct final answer"
            assert row["wrong_calls"] == 0, f"{where}: success with wrong calls"
            assert not row["error"], f"{where}: success with an error"


@pytest.mark.parametrize("name", GAUNTLET_FILES)
def test_eager_arm_never_uses_bridge_discovery(name):
    eager = [row for row in _load(name) if row["mode"] == "eager"]
    if not eager:
        pytest.skip(f"{name}: no eager arm")
    for row in eager:
        where = f"{name}: {(row['scenario_id'], row['rep'])}"
        assert not row["bridge_calls"], f"{where}: eager arm used bridge discovery"
        assert not any("tool_search" in name for name in row["ue_calls"]), (
            f"{where}: eager arm searched for tools despite full exposure"
        )


def test_bench_scale_pins_catalog_size():
    rows = _load("ue_bench_rows.json")
    observed = {(row["scale"], row["n_tools_registered"]) for row in rows}
    assert observed == {
        ("editor", EDITOR_CATALOG_SIZE),
        ("full", GAUNTLET_CATALOG_SIZE),
    }, f"unexpected scale/catalog mapping: {observed}"

    cells = {(row["scale"], row["mode"]) for row in rows}
    assert cells == {
        (scale, mode) for scale in ("editor", "full") for mode in BENCH_MODES
    }, f"incomplete bench cells: {cells}"
