# MCP tool-listing research data

Raw, committed results from the Unreal Engine MCP tool-listing benchmarks.
The loaders that produced these files live in
`scripts/tool_search_livetest_ue.py`, `scripts/tool_search_livetest_ue_disc.py`,
and `scripts/tool_search_livetest_ue_hard.py`. Raw rows are kept in git so an
experiment can be re-scored or audited without re-running expensive live
sessions (and without depending on an unreachable machine).

## Files

| File | Contents |
| --- | --- |
| `ue_bench_rows.json` | 76 benchmark rows across `scale` (`editor` / `full`) and `mode` (`eager` / `bridge` / `listing`). `success_rescored` is the post-hoc-corrected verdict. |
| `ue_bench_summary.json` | Six `scale|mode` cells aggregated from `ue_bench_rows.json`. |
| `ue_discovery_rows.json` | 54 discovery-bound rows (paraphrase, absence, and capability-survey tasks). `searches_used` and `bridge_queries` measure discovery cost. |
| `ue_hard_rows.json` | 50 rows of the adversarial 830-tool gauntlet (Opus 4.8). |
| `ue_hard_haiku_rows.json` | 40 rows of the same gauntlet on Haiku. |

Every `*_rows.json` file is a list of flat row objects with a stable key set.
Common fields:

- `scenario_id`, `mode`, `rep` — task, tool-exposure mode, and repetition.
- `elapsed_seconds`, `api_calls`, `prompt_tokens_total` — cost measurements.
- `success`, `error` — outcome; a successful row has no error text.
- `ue_calls` / `underlying_tools_called`, `bridge_calls` / `bridge_queries` —
  the actual tool calls, so verdicts can be re-checked.

`ue_bench_summary.json` cells are derived from `ue_bench_rows.json`:

- `n` = row count for the cell; `succ` = count of `success_rescored == true`.
- `api`, `sec` = mean `api_calls` / `elapsed_seconds`, rounded to 1 decimal.
- `itok` = mean `prompt_tokens_total` (integer); `usd` = `itok * 5e-6`,
  rounded to 2 decimals.

`tests/test_mcp_research_data_integrity.py` checks these contracts so edits to
the datasets cannot silently break the aggregates or drop columns.

## Pinned tool catalog and gauntlet cohorts

`tests/test_mcp_gauntlet_catalog_integrity.py` pins what tool surface each row
was measured against, so a relabelled dataset cannot change the meaning of the
published numbers:

- Every hard-gauntlet row (`ue_hard_rows.json`, `ue_hard_haiku_rows.json`)
  records `n_tools_registered == 830`, the full adversarial catalog. Bench rows
  map `scale` to catalog size: `editor` = 62 tools, `full` = 830 tools, with all
  three exposure modes (`eager` / `bridge` / `listing`) present in both scales.
- The two gauntlet cohorts cover the same 10 scenarios x 2 reps. All tasks have
  `bridge` and `listing` arms; the Opus cohort additionally has an `eager` arm
  on rep 1 only (50 rows), while Haiku has just the two directly comparable
  arms (40 rows). Haiku triples are a strict subset of the Opus triples.
- Ledger shape is fixed: `ue_calls` is a list of tool-name strings,
  `bridge_calls` is a list of `[verb, query]` pairs, `first_tool` is populated
  iff `ue_calls` is, `wrong_calls` is bounded by the number of UE calls, and a
  verdict never regresses (`first_correct` implies `final_correct`; `success`
  implies a correct final answer, no wrong calls and no error text).
- The `eager` arm never uses bridge discovery (no `bridge_calls`, no
  `tool_search` in `ue_calls`), since all tools are exposed up front.
