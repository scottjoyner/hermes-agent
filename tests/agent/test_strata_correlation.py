from agent.transports.strata_correlation import (
    apply_strata_request_correlation,
    is_trusted_strata_endpoint,
)

HEADER = "X-Strata-Client-Request-ID"


def test_trusted_r9700_and_xwing_endpoints():
    assert is_trusted_strata_endpoint("strata-r9700", "http://127.0.0.1:19185/v1")
    assert is_trusted_strata_endpoint("strata-xwing-tunnel", "http://127.0.0.1:19184/v1")
    assert is_trusted_strata_endpoint("strata-xwing", "http://127.0.0.1:1234/v1")


def test_non_strata_provider_never_receives_header():
    assert not is_trusted_strata_endpoint("qwen35-9b-local", "http://127.0.0.1:1234/v1")
    kwargs = {"model": "qwen", "extra_headers": {"x-initiator": "user"}}
    assert apply_strata_request_correlation(
        kwargs, provider="qwen35-9b-local",
        base_url="http://127.0.0.1:1234/v1", api_request_id="turn:api:1",
    ) is kwargs


def test_untrusted_host_port_scheme_and_path_rejected():
    for provider, url in (
        ("strata-xwing", "https://api.example.com:1234/v1"),
        ("strata-xwing", "http://100.108.99.47:1234/v1"),
        ("strata-xwing", "http://127.0.0.1:1235/v1"),
        ("strata-xwing", "ftp://127.0.0.1:1234/v1"),
        ("strata-xwing", "http://127.0.0.1:1234/v2"),
    ):
        assert not is_trusted_strata_endpoint(provider, url)


def test_request_id_is_validated():
    kwargs = {"model": "qwen"}
    for invalid in (None, "", "contains space", "bad\nvalue", "x" * 129, 123):
        assert apply_strata_request_correlation(
            kwargs, provider="strata-r9700",
            base_url="http://127.0.0.1:19185/v1", api_request_id=invalid,
        ) is kwargs


def test_header_added_without_prompt_or_content():
    kwargs = {"model": "qwen4", "messages": [{"role": "user", "content": "private"}]}
    out = apply_strata_request_correlation(
        kwargs, provider="strata-r9700",
        base_url="http://127.0.0.1:19185/v1", api_request_id="turn-123:api:4",
    )
    assert out["extra_headers"] == {HEADER: "turn-123:api:4"}
    assert out["messages"] is kwargs["messages"]
    assert "private" not in out["extra_headers"].values()


def test_existing_provider_headers_are_preserved():
    kwargs = {"extra_headers": {"x-initiator": "user", "Authorization": "Bearer test"}}
    out = apply_strata_request_correlation(
        kwargs, provider="strata-xwing",
        base_url="http://127.0.0.1:1234/v1", api_request_id="turn:api:9",
    )
    assert out["extra_headers"]["x-initiator"] == "user"
    assert out["extra_headers"]["Authorization"] == "Bearer test"
    assert out["extra_headers"][HEADER] == "turn:api:9"
    assert "X-Strata-Client-Request-ID" not in kwargs.get("extra_headers", {})


def test_stale_case_variant_is_replaced():
    kwargs = {"extra_headers": {"x-strata-client-request-id": "old", "x-other": "keep"}}
    out = apply_strata_request_correlation(
        kwargs, provider="strata-xwing",
        base_url="http://127.0.0.1:1234/v1", api_request_id="new:api:1",
    )
    assert out["extra_headers"] == {
        "x-other": "keep",
        HEADER: "new:api:1",
    }


def test_non_mapping_extra_headers_is_not_modified():
    kwargs = {"extra_headers": ["invalid"]}
    assert apply_strata_request_correlation(
        kwargs, provider="strata-xwing",
        base_url="http://127.0.0.1:1234/v1", api_request_id="turn:api:1",
    ) is kwargs


def test_original_kwargs_are_not_mutated():
    kwargs = {"model": "qwen", "extra_headers": {"x-initiator": "user"}}
    original = {"model": "qwen", "extra_headers": {"x-initiator": "user"}}
    out = apply_strata_request_correlation(
        kwargs, provider="strata-r9700",
        base_url="http://127.0.0.1:19185/v1", api_request_id="turn:api:2",
    )
    assert kwargs == original
    assert out is not kwargs
