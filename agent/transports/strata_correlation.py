"""Narrow, content-free request correlation for locally hosted Strata endpoints.

Only trusted provider names and the explicitly configured local Strata ports
receive the client request identifier. No prompt, message, or credential data
is added to the request headers.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit
from typing import Any

_HEADER = "X-Strata-Client-Request-ID"
_PROVIDER_PREFIX = "strata-"
_ALLOWED_HOSTS = {"127.0.0.1", "localhost", "::1"}
_ALLOWED_PORTS = {1234, 19184, 19185}
_ID = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def is_trusted_strata_endpoint(provider: str | None, base_url: str | None) -> bool:
    """Accept only the named Strata providers on their known local listener ports."""
    if not isinstance(provider, str) or not provider.lower().startswith(_PROVIDER_PREFIX):
        return False
    if not isinstance(base_url, str) or not base_url:
        return False
    try:
        parsed = urlsplit(base_url)
        return (
            parsed.scheme in {"http", "https"}
            and parsed.hostname in _ALLOWED_HOSTS
            and parsed.port in _ALLOWED_PORTS
            and parsed.path.rstrip("/") == "/v1"
            and parsed.username is None
            and parsed.password is None
        )
    except ValueError:
        return False


def apply_strata_request_correlation(
    api_kwargs: dict[str, Any],
    *,
    provider: str | None,
    base_url: str | None,
    api_request_id: str | None,
) -> dict[str, Any]:
    """Return API kwargs with one client-generated correlation header when eligible.

    Existing provider headers are preserved. A stale case-insensitive copy of
    the Strata header is replaced with the current request ID. Invalid IDs or
    non-Strata endpoints leave the original kwargs untouched.
    """
    if not is_trusted_strata_endpoint(provider, base_url):
        return api_kwargs
    if not isinstance(api_request_id, str) or not _ID.fullmatch(api_request_id):
        return api_kwargs

    existing = api_kwargs.get("extra_headers")
    if existing is not None and not isinstance(existing, dict):
        return api_kwargs

    headers = dict(existing or {})
    for key in tuple(headers):
        if isinstance(key, str) and key.lower() == _HEADER.lower():
            del headers[key]
    headers[_HEADER] = api_request_id

    updated = dict(api_kwargs)
    updated["extra_headers"] = headers
    return updated
