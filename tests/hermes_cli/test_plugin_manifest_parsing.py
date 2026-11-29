"""Hermetic unit tests for the plugin-loader manifest parsing/validation helper.

``PluginManager._parse_manifest`` turns a ``plugin.yaml`` into a
:class:`PluginManifest`. It normalizes the declared ``kind``, derives the
registry ``key`` from the directory/prefix, applies the memory/model-provider
auto-detection heuristics for legacy manifests that omit ``kind``, and maps
the remaining fields. It performs only local file reads plus YAML parsing —
no gateway, network, config backend, or credentials — so tests can drive it
with a ``tmp_path`` directory and inspect the returned dataclass directly.
"""

from __future__ import annotations

import pytest

from hermes_cli import plugins
from hermes_cli.plugins import PluginManager


SOURCE = "user"


def _parse(tmp_path, manifest_text="", *, init_text=None, dirname="demo", prefix="", source=SOURCE):
    plugin_dir = tmp_path / dirname
    plugin_dir.mkdir(exist_ok=True)
    if init_text is not None:
        (plugin_dir / "__init__.py").write_text(init_text, encoding="utf-8")
    manifest_file = plugin_dir / "plugin.yaml"
    if manifest_text is not None:
        manifest_file.write_text(manifest_text, encoding="utf-8")
    return PluginManager()._parse_manifest(manifest_file, plugin_dir, source, prefix)


# ---------------------------------------------------------------------------
# name / key derivation
# ---------------------------------------------------------------------------


def test_name_falls_back_to_plugin_directory_name(tmp_path):
    manifest = _parse(tmp_path, "", dirname="my-plugin")
    assert manifest is not None
    assert manifest.name == "my-plugin"


def test_name_is_taken_from_manifest_when_present(tmp_path):
    manifest = _parse(tmp_path, "name: Fancy Name\n", dirname="dir-name")
    assert manifest is not None
    assert manifest.name == "Fancy Name"


def test_key_without_prefix_is_manifest_name(tmp_path):
    manifest = _parse(tmp_path, "name: solo\n", dirname="some-dir")
    assert manifest is not None
    assert manifest.key == "solo"


def test_key_with_prefix_is_path_derived(tmp_path):
    manifest = _parse(
        tmp_path,
        "name: OpenAI Provider\n",
        dirname="openai",
        prefix="model_providers",
    )
    assert manifest is not None
    assert manifest.key == "model_providers/openai"


def test_source_and_path_are_recorded(tmp_path):
    plugin_dir = tmp_path / "demo"
    manifest = _parse(tmp_path, "", source="project")
    assert manifest is not None
    assert manifest.source == "project"
    assert manifest.path == str(plugin_dir)


# ---------------------------------------------------------------------------
# kind normalization / validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("PLATFORM", "platform"),
        ("  backend  ", "backend"),
        ("Exclusive", "exclusive"),
        ("MODEL-PROVIDER", "model-provider"),
        ("standalone", "standalone"),
    ],
)
def test_kind_is_case_and_whitespace_normalized(tmp_path, raw, expected):
    manifest = _parse(tmp_path, f"kind: '{raw}'\n")
    assert manifest is not None
    assert manifest.kind == expected


def test_unknown_kind_falls_back_to_standalone(tmp_path):
    manifest = _parse(tmp_path, "kind: spaceship\n")
    assert manifest is not None
    assert manifest.kind == "standalone"


@pytest.mark.parametrize("raw", ["123", "true", "[a, b]", "{x: 1}"])
def test_non_string_kind_falls_back_to_standalone(tmp_path, raw):
    manifest = _parse(tmp_path, f"kind: {raw}\n")
    assert manifest is not None
    assert manifest.kind == "standalone"


def test_default_kind_is_standalone(tmp_path):
    manifest = _parse(tmp_path, "")
    assert manifest is not None
    assert manifest.kind == "standalone"


# ---------------------------------------------------------------------------
# legacy auto-coercion heuristics (only when ``kind`` is absent)
# ---------------------------------------------------------------------------


def test_memory_provider_function_call_autocoerced_to_exclusive(tmp_path):
    init = "def register(ctx):\n    ctx.register_memory_provider(object())\n"
    manifest = _parse(tmp_path, "", init_text=init)
    assert manifest is not None
    assert manifest.kind == "exclusive"


def test_memory_provider_symbol_autocoerced_to_exclusive(tmp_path):
    init = "class MyMemoryProvider(MemoryProvider):\n    pass\n"
    manifest = _parse(tmp_path, "", init_text=init)
    assert manifest is not None
    assert manifest.kind == "exclusive"


def test_model_provider_autocoerced_to_model_provider(tmp_path):
    init = "from providers import register_provider, ProviderProfile\n"
    manifest = _parse(tmp_path, "", init_text=init)
    assert manifest is not None
    assert manifest.kind == "model-provider"


def test_register_provider_alone_does_not_autocoerce(tmp_path):
    init = "def register(ctx):\n    ctx.register_provider(something)\n"
    manifest = _parse(tmp_path, "", init_text=init)
    assert manifest is not None
    assert manifest.kind == "standalone"


def test_explicit_kind_suppresses_auto_coercion(tmp_path):
    init = "ctx.register_memory_provider(object())\n"
    manifest = _parse(tmp_path, "kind: standalone\n", init_text=init)
    assert manifest is not None
    assert manifest.kind == "standalone"


def test_unrecognized_explicit_kind_suppresses_auto_coercion(tmp_path):
    init = "ctx.register_memory_provider(object())\n"
    manifest = _parse(tmp_path, "kind: mystery\n", init_text=init)
    assert manifest is not None
    assert manifest.kind == "standalone"


def test_missing_init_file_is_harmless(tmp_path):
    manifest = _parse(tmp_path, "")
    assert manifest is not None
    assert manifest.kind == "standalone"


# ---------------------------------------------------------------------------
# remaining field mapping
# ---------------------------------------------------------------------------


def test_fields_are_mapped_from_manifest(tmp_path):
    text = (
        "name: demo\n"
        "version: 1.2.3\n"
        "description: A demo plugin\n"
        "author: tester\n"
        "requires_env:\n"
        "  - API_KEY\n"
        "  - name: OPTIONAL_FLAG\n"
        "    required: false\n"
        "provides_tools: [alpha, beta]\n"
        "provides_hooks: [on_message]\n"
    )
    manifest = _parse(tmp_path, text)
    assert manifest is not None
    assert manifest.version == "1.2.3"
    assert manifest.description == "A demo plugin"
    assert manifest.author == "tester"
    assert manifest.requires_env == ["API_KEY", {"name": "OPTIONAL_FLAG", "required": False}]
    assert manifest.provides_tools == ["alpha", "beta"]
    assert manifest.provides_hooks == ["on_message"]


def test_numeric_version_is_stringified(tmp_path):
    manifest = _parse(tmp_path, "version: 42\n")
    assert manifest is not None
    assert manifest.version == "42"
    assert isinstance(manifest.version, str)


def test_non_list_fields_pass_through_unchanged(tmp_path):
    manifest = _parse(tmp_path, "requires_env: nope\nprovides_tools: 7\n")
    assert manifest is not None
    assert manifest.requires_env == "nope"
    assert manifest.provides_tools == 7


# ---------------------------------------------------------------------------
# failure modes
# ---------------------------------------------------------------------------


def test_malformed_yaml_returns_none(tmp_path):
    manifest = _parse(tmp_path, "name: [unclosed\n")
    assert manifest is None


def test_missing_manifest_file_returns_none(tmp_path):
    plugin_dir = tmp_path / "demo"
    plugin_dir.mkdir()
    manifest = PluginManager()._parse_manifest(
        plugin_dir / "plugin.yaml", plugin_dir, SOURCE, ""
    )
    assert manifest is None


def test_yaml_document_that_is_not_a_mapping_returns_none(tmp_path):
    manifest = _parse(tmp_path, "- just\n- a\n- list\n")
    assert manifest is None


def test_yaml_unavailable_returns_none(tmp_path, monkeypatch):
    monkeypatch.setattr(plugins, "yaml", None)
    manifest = _parse(tmp_path, "name: anything\n")
    assert manifest is None
