"""Hermetic coverage for the dashboard plugin-name path sanitizer.

``hermes_cli.web_server._validate_plugin_name`` guards every
``/api/dashboard/agent-plugins/{name:path}`` and
``/api/dashboard/plugins/{name:path}/visibility`` route.  It is a pure
helper: it never touches the filesystem or config, it only normalizes the
URL path parameter or raises a 400.  Namespaced plugin keys (``owner/repo``,
``category/name``) legitimately contain one inner slash, so the check is
stricter than a plain "no slashes" rule.
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from hermes_cli import web_server


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("memory", "memory"),
        ("observability/langfuse", "observability/langfuse"),
        ("nested/deep/plugin", "nested/deep/plugin"),
        # Leading/trailing slashes come from the ``{name:path}`` route shape.
        ("/memory/", "memory"),
        ("/observability/langfuse/", "observability/langfuse"),
        ("//memory//", "memory"),
        # Dots are fine as long as they aren't a traversal segment.
        ("my.plugin", "my.plugin"),
        ("v1.2.3", "v1.2.3"),
        ("image_gen/openai-v2", "image_gen/openai-v2"),
    ],
)
def test_valid_plugin_names_are_returned_verbatim(raw, expected):
    assert web_server._validate_plugin_name(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "/",
        "//",
        # The plugins directory itself — would otherwise resolve to the
        # install root for update/remove routes.
        ".",
        "/./",
        "./",
        "/.",
        "..",
        "/../",
        "../",
        "/..",
        "../evil",
        "evil/..",
        "a/../b",
        "subdir/../../etc/passwd",
        # A substring ``..`` is refused even in a flat name (same rule as
        # plugins_cmd._sanitize_plugin_name).
        "a..b",
        "...",
        # NT-style separators are never valid plugin keys.
        "foo\\bar",
        "foo\\..\\bar",
        "\\",
    ],
)
def test_traversal_names_raise_400(raw):
    with pytest.raises(HTTPException) as excinfo:
        web_server._validate_plugin_name(raw)
    assert excinfo.value.status_code == 400
    assert excinfo.value.detail == "Invalid plugin name."


def test_dot_name_matches_cli_sanitizer_rejection(tmp_path):
    """Regression: the web helper used to accept ``.`` even though the
    CLI helper it feeds refuses it.  Keep the two layers consistent so a
    remove/update route can never address the plugins directory itself."""
    from hermes_cli.plugins_cmd import _sanitize_plugin_name

    with pytest.raises(HTTPException):
        web_server._validate_plugin_name(".")
    with pytest.raises(ValueError):
        _sanitize_plugin_name(".", tmp_path, allow_subdir=True)
