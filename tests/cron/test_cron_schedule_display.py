"""Hermetic coverage for pure cron job display-formatting helpers.

``cron.jobs._coerce_job_text`` and ``cron.jobs._schedule_display_for_job``
turn hand-edited/legacy job records into a string safe for UI and tool
formatting.  They are pure: no cron store, scheduler, model, or gateway calls.

No files are read or written; every case passes a plain dict straight to the
helper, so these tests are safe under parallel CI and offline runs.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from cron.jobs import _coerce_job_text, _schedule_display_for_job  # noqa: E402


class TestCoerceJobText:
    """Nullable/legacy job fields must never leak non-strings to formatters."""

    @pytest.mark.parametrize("value", [None, "", 0, False, [], {}])
    def test_none_uses_fallback_other_values_stringified(self, value):
        if value is None:
            assert _coerce_job_text(value) == ""
            assert _coerce_job_text(value, "unknown") == "unknown"
        else:
            assert _coerce_job_text(value) == str(value)
            assert _coerce_job_text(value, "unknown") == str(value)

    def test_preserves_already_valid_string(self):
        assert _coerce_job_text("  0 9 * * *  ") == "  0 9 * * *  "

    def test_custom_fallback_returned_verbatim(self):
        sentinel = object()
        assert _coerce_job_text(None, sentinel) is sentinel


class TestScheduleDisplayForJob:
    """Display precedence: top-level override, then schedule dict, then raw."""

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("every 30m", "every 30m"),
            ("  0 9 * * *  ", "0 9 * * *"),
            (123, "123"),
        ],
    )
    def test_top_level_schedule_display_wins(self, raw, expected):
        job = {
            "schedule_display": raw,
            "schedule": {"display": "should not be used"},
        }
        assert _schedule_display_for_job(job) == expected

    @pytest.mark.parametrize("blank", [None, "", "   ", "\t\n"])
    def test_blank_top_level_display_falls_back_to_schedule(self, blank):
        job = {"schedule_display": blank, "schedule": {"display": "0 9 * * *"}}
        assert _schedule_display_for_job(job) == "0 9 * * *"

    @pytest.mark.parametrize("key", ["display", "value", "expr", "run_at"])
    def test_recognized_schedule_dict_keys(self, key):
        assert _schedule_display_for_job({"schedule": {key: "0 9 * * *"}}) == "0 9 * * *"

    def test_schedule_dict_key_precedence(self):
        schedule = {
            "display": "  human readable  ",
            "value": "0 9 * * *",
            "expr": "ignored",
            "run_at": "ignored",
        }
        assert _schedule_display_for_job({"schedule": schedule}) == "human readable"

    def test_blank_dict_keys_are_skipped_in_favor_of_next_key(self):
        schedule = {"display": "   ", "value": None, "expr": "*/15 * * * *"}
        assert _schedule_display_for_job({"schedule": schedule}) == "*/15 * * * *"

    def test_unrecognized_dict_keys_fall_back_to_question_mark(self):
        assert _schedule_display_for_job({"schedule": {"kind": "cron"}}) == "?"

    @pytest.mark.parametrize(
        ("schedule", "expected"),
        [
            ("every 30m", "every 30m"),
            (0, "0"),  # not falsy-checked: scalar schedules are stringified
        ],
    )
    def test_non_dict_schedule_is_stringified(self, schedule, expected):
        assert _schedule_display_for_job({"schedule": schedule}) == expected

    @pytest.mark.parametrize("job", [{}, {"schedule": None}, {"schedule_display": None}])
    def test_missing_or_null_schedule_returns_question_mark(self, job):
        assert _schedule_display_for_job(job) == "?"
