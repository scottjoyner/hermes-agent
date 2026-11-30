"""Hermetic contracts for the pure ``_model_sort_key`` ranking primitive.

``_model_sort_key`` turns a model id into a tuple used as a sort key during
alias resolution. It is pure (string in, tuple out) and its tie-breaking rules
decide which variant ``/model <alias>`` resolves to, so regressions here are
silent and user-visible. No config, network, or provider catalog is involved.
"""

import pytest

from hermes_cli.model_switch import _model_sort_key


class TestDocumentedExamples:
    """The worked examples in the helper's docstring are the contract."""

    @pytest.mark.parametrize(
        "model_id, prefix, expected",
        [
            ("mimo-v2.5-pro", "mimo", (-2.5, 0, "pro")),
            ("mimo-v2.5", "mimo", (-2.5, 1, "")),
            ("mimo-v2-pro", "mimo", (-2.0, 0, "pro")),
            ("mimo-v2-omni", "mimo", (-2.0, 1, "omni")),
            ("mimo-v2-flash", "mimo", (-2.0, 1, "flash")),
        ],
    )
    def test_docstring_examples(self, model_id, prefix, expected):
        assert _model_sort_key(model_id, prefix) == expected


class TestVersionOrdering:
    """Higher versions sort first because version components are negated."""

    def test_higher_version_sorts_first(self):
        models = ["mimo-v2-pro", "mimo-v2.5-pro", "mimo-v1-pro"]
        models.sort(key=lambda m: _model_sort_key(m, "mimo"))
        assert models == ["mimo-v2.5-pro", "mimo-v2-pro", "mimo-v1-pro"]

    def test_multicomponent_version_participates_in_order(self):
        # "5.4.2" is parsed as components (-5.4, -2.0), so it outranks plain
        # "5.4" (-5.4) whose shorter key sorts later once the shared prefix ties.
        assert _model_sort_key("gpt-5.4.2", "gpt") == (-5.4, -2.0, 1, "")
        assert _model_sort_key("gpt-5.4", "gpt") == (-5.4, 1, "")
        assert _model_sort_key("gpt-5.4.2", "gpt") < _model_sort_key(
            "gpt-5.4", "gpt"
        )

    def test_trailing_dot_does_not_create_a_component(self):
        assert _model_sort_key("gpt-5.4.", "gpt") == _model_sort_key(
            "gpt-5.4", "gpt"
        )


class TestSuffixTieBreak:
    """Suffix quality tier is the tie-breaker when versions are equal."""

    @pytest.mark.parametrize("suffix", ["pro", "max", "plus", "turbo", "sol"])
    def test_preferred_suffixes_rank_zero(self, suffix):
        model = f"gpt-5.6-{suffix}"
        assert _model_sort_key(model, "gpt")[1] == 0

    @pytest.mark.parametrize("suffix", ["omni", "flash", "mini", "lite", "custom"])
    def test_other_suffixes_rank_one(self, suffix):
        model = f"gpt-5.6-{suffix}"
        assert _model_sort_key(model, "gpt")[1] == 1

    def test_preferred_suffix_beats_other_at_same_version(self):
        models = ["gpt-5.6-flash", "gpt-5.6-pro"]
        models.sort(key=lambda m: _model_sort_key(m, "gpt"))
        assert models[0] == "gpt-5.6-pro"

    def test_bare_model_keeps_empty_suffix(self):
        assert _model_sort_key("gpt-5.6", "gpt") == (-5.6, 1, "")


class TestPrefixHandling:
    def test_aggregator_slash_is_stripped(self):
        assert _model_sort_key("openai/gpt-5.6-sol", "openai/gpt") == (
            -5.6,
            0,
            "sol",
        )

    def test_separators_before_version_are_ignored(self):
        assert _model_sort_key("gpt--5.6-sol", "gpt") == _model_sort_key(
            "gpt-5.6-sol", "gpt"
        )

    def test_bare_prefix_has_no_version_components(self):
        # No digits after the prefix -> empty version tuple, so the key is
        # just the suffix tier and suffix text.
        assert _model_sort_key("gpt", "gpt") == (1, "")
        assert _model_sort_key("gpt-max", "gpt") == (0, "max")
