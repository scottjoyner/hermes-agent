"""Hermetic contract tests for the Firecrawl plugin's pure response normalizers.

SDK objects, the direct REST API, and the managed tool gateway all return
slightly different shapes for the same search/scrape payload. These helpers
collapse those differences before the provider reads results. They are pure
(no I/O, no config, no credentials), so we exercise them directly with plain
python fixtures and minimal stand-ins for SDK models.
"""

from __future__ import annotations

from plugins.web.firecrawl.provider import (
    _extract_scrape_payload,
    _extract_web_search_results,
    _normalize_result_list,
    _to_plain_object,
)


class _ModelDump:
    """Stand-in for a pydantic-style SDK model."""

    def __init__(self, **data: object) -> None:
        self._data = data

    def model_dump(self) -> dict:
        return dict(self._data)


class _ModelDumpRaises:
    """model_dump() that explodes — should fall through to __dict__."""

    def __init__(self) -> None:
        self.visible = "kept"
        self._hidden = "dropped"

    def model_dump(self) -> dict:
        raise RuntimeError("boom")


class _PlainAttrs:
    """Stand-in for a non-pydantic SDK object."""

    def __init__(self) -> None:
        self.url = "https://example.com"
        self.title = "Example"
        self._internal = "not part of the payload"


class _NoDict:
    """Object with neither model_dump nor a usable __dict__ (slots)."""

    __slots__ = ()


# ---------------------------------------------------------------------------
# _to_plain_object
# ---------------------------------------------------------------------------


def test_to_plain_object_passes_none_and_primitives_through():
    for value in (None, "text", 7, 1.5, True, [1, 2], {"a": 1}):
        assert _to_plain_object(value) is value


def test_to_plain_object_uses_model_dump_when_available():
    obj = _ModelDump(url="https://example.com", score=0.9)
    assert _to_plain_object(obj) == {"url": "https://example.com", "score": 0.9}


def test_to_plain_object_falls_back_to_public_dict_attrs():
    obj = _PlainAttrs()
    assert _to_plain_object(obj) == {
        "url": "https://example.com",
        "title": "Example",
    }


def test_to_plain_object_model_dump_error_falls_back_to_dict_attrs():
    obj = _ModelDumpRaises()
    assert _to_plain_object(obj) == {"visible": "kept"}


def test_to_plain_object_returns_unconvertible_object_unchanged():
    obj = _NoDict()
    assert _to_plain_object(obj) is obj


# ---------------------------------------------------------------------------
# _normalize_result_list
# ---------------------------------------------------------------------------


def test_normalize_result_list_rejects_non_lists():
    for value in (None, "result", {"web": []}, 42):
        assert _normalize_result_list(value) == []


def test_normalize_result_list_keeps_only_dicts():
    values = [
        {"url": "a"},
        "not a result",
        None,
        17,
        {"url": "b"},
        ["nested"],
    ]
    assert _normalize_result_list(values) == [{"url": "a"}, {"url": "b"}]


def test_normalize_result_list_converts_sdk_objects():
    values = [_ModelDump(url="sdk"), _PlainAttrs()]
    assert _normalize_result_list(values) == [
        {"url": "sdk"},
        {"url": "https://example.com", "title": "Example"},
    ]


def test_normalize_result_list_empty_input():
    assert _normalize_result_list([]) == []


# ---------------------------------------------------------------------------
# _extract_web_search_results
# ---------------------------------------------------------------------------


def test_extract_from_data_list():
    response = {"data": [{"url": "one"}, {"url": "two"}]}
    assert _extract_web_search_results(response) == [
        {"url": "one"},
        {"url": "two"},
    ]


def test_extract_from_data_web_then_data_results():
    assert _extract_web_search_results(
        {"data": {"web": [{"url": "web"}]}}
    ) == [{"url": "web"}]
    assert _extract_web_search_results(
        {"data": {"results": [{"url": "results"}]}}
    ) == [{"url": "results"}]


def test_extract_prefers_data_web_over_data_results():
    response = {
        "data": {
            "web": [{"url": "web"}],
            "results": [{"url": "results"}],
        }
    }
    assert _extract_web_search_results(response) == [{"url": "web"}]


def test_extract_falls_back_to_top_level_web_and_results():
    assert _extract_web_search_results(
        {"web": [{"url": "top-web"}]}
    ) == [{"url": "top-web"}]
    assert _extract_web_search_results(
        {"results": [{"url": "top-results"}]}
    ) == [{"url": "top-results"}]


def test_extract_prefers_data_over_top_level():
    response = {
        "data": [{"url": "data"}],
        "web": [{"url": "top-web"}],
    }
    assert _extract_web_search_results(response) == [{"url": "data"}]


def test_extract_from_sdk_object_with_web_attribute():
    class _Response:
        web = [_ModelDump(url="sdk-result")]

    assert _extract_web_search_results(_Response()) == [{"url": "sdk-result"}]


def test_extract_unknown_shapes_return_empty_list():
    for response in (None, 42, "text", {}, {"data": "nope"}, _NoDict()):
        assert _extract_web_search_results(response) == []


# ---------------------------------------------------------------------------
# _extract_scrape_payload
# ---------------------------------------------------------------------------


def test_scrape_payload_unwraps_nested_data():
    assert _extract_scrape_payload(
        {"data": {"markdown": "hello"}, "extra": "ignored"}
    ) == {"markdown": "hello"}


def test_scrape_payload_plain_dict_passthrough():
    payload = {"markdown": "hello", "metadata": {"statusCode": 200}}
    assert _extract_scrape_payload(payload) is payload


def test_scrape_payload_accepts_sdk_model():
    assert _extract_scrape_payload(
        _ModelDump(markdown="from SDK")
    ) == {"markdown": "from SDK"}


def test_scrape_payload_non_dict_data_is_ignored():
    assert _extract_scrape_payload({"data": "not a dict", "markdown": "direct"}) == {
        "data": "not a dict",
        "markdown": "direct",
    }


def test_scrape_payload_invalid_input_returns_empty_dict():
    for value in (None, 42, "text", _NoDict()):
        assert _extract_scrape_payload(value) == {}
