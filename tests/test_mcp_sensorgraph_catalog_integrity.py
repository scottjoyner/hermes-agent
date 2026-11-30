"""Pin the recovered SensorGraph MCP catalog entry to its read-only surface.

Host x1-370 is unreachable. The committed catalog entry is the durable record
of what was recovered from it; these checks stop a later edit from silently
adding write/mutation capabilities or dropping the source commit refs.
"""

import base64
import binascii
import copy
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

MANIFEST = (
    Path(__file__).resolve().parent.parent
    / "optional-mcps"
    / "sensorgraph"
    / "manifest.yaml"
)

# The only capability backed by committed evidence (source commit 565d4addc).
READ_ONLY_TOOLS = frozenset({"sensing_status"})

# The only tool-selection section the recovered entry is allowed to declare.
# A future edit adding e.g. ``always_enabled`` / ``write_tools`` would bypass
# a check that looks only at ``default_enabled`` and silently enable an
# unverified (possibly mutating) capability.
ALLOWED_TOOL_SECTIONS = frozenset({"default_enabled"})

SOURCE_COMMITS = (
    "565d4addc0944a34e79f057de3ecbd62c2be7d14",
    "438c10902860038a105db97ad8fe8614d9b85798",
    "356b37dfa71a98d399f44ff73cd2b6d50feed9e9",
)

# Every provenance ref cited in the manifest text is a full git object id.
# ``git cat-file`` resolves these against the local object store only.
SOURCE_SHA_RE = re.compile(r"\b[0-9a-f]{40}\b")

# A cited ref that is absent from this checkout is acceptable only when its
# own description says it is external/unverified: x1-370 is unreachable, so
# such a source cannot be fetched or proven here.
EXTERNAL_SOURCE_MARKERS = ("external", "unverified")

WRITE_MARKERS = ("set_", "write_", "create_", "delete_", "update_", "ingest", "mutate")

# The recovered entry points at an unreachable host. Its address must be
# supplied by the operator at install time, never baked into a public catalog.
DEAD_HOST_MARKERS = ("x1-370",)

# Endpoint-shaped text anywhere in the committed file: an explicit URI
# scheme, a tailnet/MagicDNS host, the dead host with a port, or IPv4:port.
# Prose mentions of "x1-370" stay legal; only an address that could be wired
# into a connection is rejected.
LITERAL_ENDPOINT_RES = (
    re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.-]*://"),
    re.compile(r"\b[a-zA-Z0-9-]+\.ts\.net\b", re.IGNORECASE),
    re.compile(r"(?:\bx1-\d+(?::\d+))|(?:\b\d{1,3}(?:\.\d{1,3}){3}:\d+)"),
)

# Substrings that turn a manifest key into a credential carrier. The entry is
# committed and public, so no credential field may appear at any nesting level.
CREDENTIAL_KEY_MARKERS = (
    "password",
    "secret",
    "token",
    "api_key",
    "apikey",
    "credential",
    "authorization",
    "cookie",
)

# Only these top-level sections belong in the recovered entry. Every guard
# above scopes itself to a known section; an undeclared top-level key that the
# installer honors (``capabilities``, ``permissions``, ``install``, ``headers``)
# could widen the exposed surface without any of those checks seeing it.
ALLOWED_TOP_LEVEL_KEYS = frozenset({
    "manifest_version",
    "name",
    "description",
    "source",
    "transport",
    "auth",
    "tools",
    "post_install",
})


def _flatten_keys(node):
    """Yield every mapping key in a nested YAML structure."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _flatten_keys(value)
    elif isinstance(node, list):
        for value in node:
            yield from _flatten_keys(value)


def _manifest() -> dict:
    assert MANIFEST.is_file(), f"missing recovered catalog entry: {MANIFEST}"
    data = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_sensorgraph_entry_is_present_and_valid():
    data = _manifest()
    assert data["manifest_version"] == 1
    assert data["name"] == "sensorgraph"
    assert data["description"].strip()
    assert data["transport"]["type"] == "http"
    assert data["auth"]["type"] == "none"


def test_sensorgraph_defaults_are_read_only():
    data = _manifest()
    enabled = data["tools"]["default_enabled"]
    assert isinstance(enabled, list)
    assert enabled, "the recovered read-only tool must stay enabled"
    assert len(enabled) == len(set(enabled)), "duplicate tool names"
    assert set(enabled) <= READ_ONLY_TOOLS, (
        f"unverified tool capabilities in catalog entry: {set(enabled) - READ_ONLY_TOOLS}"
    )
    for name in enabled:
        assert not name.startswith(WRITE_MARKERS), f"mutating tool pinned: {name}"


def test_sensorgraph_declares_no_other_tool_surface():
    """No tool section beyond ``default_enabled`` may smuggle in capabilities.

    Pinning only ``default_enabled`` is not enough: a regression could add a
    second selection key (``always_enabled``, ``write_tools``, ...) that the
    installer honors while the existing allowlist check never sees it. This
    guard rejects any undeclared tool surface and re-checks every name under
    every surviving section against the read-only allowlist.
    """
    data = _manifest()
    tools = data["tools"]
    assert isinstance(tools, dict)
    assert set(tools) <= ALLOWED_TOOL_SECTIONS, (
        f"unrecognized tool surface(s): {set(tools) - ALLOWED_TOOL_SECTIONS}"
    )
    for section, names in tools.items():
        assert isinstance(names, list), f"{section} is not a list"
        for name in names:
            assert isinstance(name, str)
            assert name in READ_ONLY_TOOLS, f"unverified tool in {section}: {name}"
            assert not name.startswith(WRITE_MARKERS), f"mutating tool in {section}: {name}"


def test_sensorgraph_entry_keeps_source_commit_refs():
    data = _manifest()
    source = data["source"]
    assert isinstance(source, str)
    for sha in SOURCE_COMMITS:
        assert sha in source, f"lost provenance ref {sha}"


def test_sensorgraph_endpoint_is_operator_supplied():
    """The dead host's address must be supplied at install time, not committed.

    A literal URL would either point at the unreachable x1-370 host or embed a
    live endpoint (and possibly credentials) in a public catalog entry. The
    placeholder must be documented in ``post_install`` so operators can set it.
    """
    data = _manifest()
    url = data["transport"]["url"]
    assert isinstance(url, str) and url, "missing operator-supplied endpoint"
    assert url.startswith("${") and url.endswith("}"), (
        f"endpoint must be an env placeholder, got {url!r}"
    )
    assert "://" not in url, f"hardcoded endpoint in catalog entry: {url!r}"
    for marker in DEAD_HOST_MARKERS:
        assert marker.lower() not in url.lower(), (
            f"unreachable host baked into endpoint: {url!r}"
        )
    env_name = url[2:-1]
    assert env_name.isidentifier(), f"bad placeholder name: {url!r}"
    assert f"Set {env_name}" in data["post_install"], (
        f"endpoint placeholder {env_name!r} not documented for operators"
    )


def test_sensorgraph_declares_no_credentials():
    """No credential field may be added anywhere in the public catalog entry.

    ``auth.type: none`` alone is not enough: a later edit could add a token,
    secret or header next to it (or nest one under ``transport``) while the
    existing presence check still passes. Reject credential-shaped keys
    recursively so the entry stays safe to ship and review.
    """
    data = _manifest()
    assert data["auth"] == {"type": "none"}, (
        f"auth must stay credential-free: {data['auth']!r}"
    )
    for key in _flatten_keys(data):
        assert isinstance(key, str)
        lowered = key.lower()
        for marker in CREDENTIAL_KEY_MARKERS:
            assert marker not in lowered, f"credential field in catalog entry: {key!r}"


def test_sensorgraph_declares_no_extra_top_level_surface():
    """No top-level section beyond the known recovery fields may be added.

    Pinning ``tools``, ``auth`` and ``transport`` is not enough: a regression
    could add a new top-level key that the installer honors (extra write
    capabilities, an install hook, request headers) while every existing
    section-scoped check still passes. Reject the whole undeclared surface.
    """
    data = _manifest()
    assert set(data) <= ALLOWED_TOP_LEVEL_KEYS, (
        f"unrecognized catalog section(s): {set(data) - ALLOWED_TOP_LEVEL_KEYS}"
    )


def test_sensorgraph_cannot_gain_auth_or_write_capabilities(monkeypatch):
    """Capability-gain edits must break the contract, not slip in silently.

    The guards above pin the top-level ``auth``, ``tools.default_enabled``,
    extra tool sections and top-level keys. One concrete drift path is still
    open: ``transport.auth`` lives inside the allowed ``transport`` section
    and ``auth`` is not a credential-shaped *key*, so the recursive credential
    scan cannot see it. A later edit could add network auth there, or append
    a second (mutating) tool / a ``write_tools`` section, while every guard
    above stays green.

    This test mocks the manifest reader -- it never touches the committed
    file, the network or a model -- feeds the whole contract three
    capability-gain candidates, and requires that each is rejected while the
    committed entry still satisfies the contract.
    """
    committed = _manifest()

    def run_contract(candidate):
        # Point every guard's file read at the candidate mapping.
        monkeypatch.setattr(sys.modules[__name__], "_manifest", lambda: candidate)
        transport = candidate["transport"]
        assert "auth" not in transport, (
            f"transport-level auth would add network credentials: {transport!r}"
        )
        for check in (
            test_sensorgraph_entry_is_present_and_valid,
            test_sensorgraph_defaults_are_read_only,
            test_sensorgraph_declares_no_other_tool_surface,
            test_sensorgraph_entry_keeps_source_commit_refs,
            test_sensorgraph_endpoint_is_operator_supplied,
            test_sensorgraph_declares_no_credentials,
            test_sensorgraph_declares_no_extra_top_level_surface,
        ):
            check()

    # Baseline: the committed entry still satisfies the entire contract.
    run_contract(committed)

    drifts = {
        "network auth under transport": lambda d: d["transport"].update(
            auth={"type": "oauth2"}
        ),
        "second default-enabled tool": lambda d: d["tools"]["default_enabled"].append(
            "set_graph"
        ),
        "write_tools section": lambda d: d["tools"].update(write_tools=["set_graph"]),
    }
    for label, apply in drifts.items():
        candidate = copy.deepcopy(committed)
        apply(candidate)
        with pytest.raises(AssertionError) as excinfo:
            run_contract(candidate)
        assert str(excinfo.value), f"{label} was rejected without a reason"


def test_sensorgraph_advertised_tool_set_is_exactly_sensing_status(monkeypatch):
    """Pin the advertised tool set itself, not just its allowlisted subset.

    The guards above check subsets (``enabled <= READ_ONLY_TOOLS``) and
    section names, but never assert the exact set of tools an operator is
    offered. A later edit could add a second, innocuous-looking tool under a
    future ``always_enabled`` selection key -- which the current manifest
    loader silently ignores -- while leaving ``default_enabled`` untouched and
    every existing guard green.

    This test reads the committed manifest as text through the shared reader
    (no network, file edits or model loads), asserts the advertised set is
    exactly ``{"sensing_status"}``, and proves with in-memory candidates that
    an ``always_enabled`` section or any second advertised tool breaks the
    contract.
    """
    committed = _manifest()

    def advertised(data):
        tools = data["tools"]
        assert isinstance(tools, dict), f"tools must be a mapping: {tools!r}"
        assert set(tools) <= ALLOWED_TOOL_SECTIONS, (
            f"unrecognized tool-selection section(s): "
            f"{set(tools) - ALLOWED_TOOL_SECTIONS}"
        )
        names = []
        for section, section_names in tools.items():
            assert isinstance(section_names, list), f"{section} is not a list"
            names.extend(section_names)
        return names

    def run_contract(candidate):
        # Point the guards' file read at this in-memory candidate.
        monkeypatch.setattr(sys.modules[__name__], "_manifest", lambda: candidate)
        test_sensorgraph_defaults_are_read_only()
        test_sensorgraph_declares_no_other_tool_surface()
        names = advertised(candidate)
        assert len(names) == len(READ_ONLY_TOOLS), (
            f"advertised tool set widened: {names!r}"
        )
        assert set(names) == READ_ONLY_TOOLS, (
            f"advertised tool set drifted: {set(names) - READ_ONLY_TOOLS}"
        )
        assert "always_enabled" not in candidate["tools"], (
            "always_enabled would advertise tools outside the default set"
        )
        return names

    # Baseline: the committed entry advertises exactly one read-only tool.
    assert run_contract(committed) == ["sensing_status"]

    drifts = {
        "always_enabled advertising the known tool": lambda d: d["tools"].update(
            always_enabled=["sensing_status"]
        ),
        "always_enabled advertising a second tool": lambda d: d["tools"].update(
            always_enabled=["graph_status"]
        ),
        "second default-enabled tool": lambda d: d["tools"]["default_enabled"].append(
            "graph_status"
        ),
    }
    for label, apply in drifts.items():
        candidate = copy.deepcopy(committed)
        apply(candidate)
        with pytest.raises(AssertionError) as excinfo:
            run_contract(candidate)
        assert str(excinfo.value), f"{label} was rejected without a reason"


def test_sensorgraph_cited_source_refs_resolve_in_checkout():
    """Every source ref cited in the manifest text must resolve locally.

    The guards above pin ``auth``/``tools`` but never check provenance. A
    later edit could cite a SHA from the unreachable x1-370 harvest that no
    commit in this repo contains, leaving an unverifiable citation in a
    public catalog entry. This test reads the manifest as plain text (no
    YAML coercion, no network, no model loads) and requires each cited
    40-hex ref to resolve to a commit object in the local checkout. A ref
    that does not resolve is accepted only when its own description
    explicitly marks it external/unverified.
    """
    checkout = Path(__file__).resolve().parent.parent

    def resolves(sha):
        # cat-file reads the local object store; it never contacts a remote.
        proc = subprocess.run(
            ["git", "-C", str(checkout), "cat-file", "-e", f"{sha}^{{commit}}"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        return proc.returncode == 0

    def check(text):
        refs = list(SOURCE_SHA_RE.finditer(text))
        assert refs, "manifest no longer cites any source commit ref"
        for match in refs:
            sha = match.group()
            if resolves(sha):
                continue
            # Only this citation's description may exempt a missing ref; a
            # marker elsewhere in the file must not silently cover it.
            description = text[match.end(): match.end() + 200].lower()
            assert any(marker in description for marker in EXTERNAL_SOURCE_MARKERS), (
                f"cited source {sha} does not resolve in this checkout "
                "and is not marked external/unverified"
            )

    committed = MANIFEST.read_text(encoding="utf-8")

    # Baseline: every ref cited by the committed entry resolves locally.
    check(committed)

    missing = "f" * 40  # well-formed ref, absent from every checkout
    assert not resolves(missing)

    # An unmarked, unresolvable citation must be rejected.
    with pytest.raises(AssertionError, match="does not resolve in this checkout"):
        check(committed + f"{missing} (harvested from x1-370),\n")

    # The same citation is allowed once explicitly marked external/unverified.
    check(committed + f"{missing} (external/unverified, x1-370; not in repo),\n")


def test_sensorgraph_manifest_text_has_no_literal_endpoint():
    """The committed entry must never bake in a tailnet/HTTP endpoint.

    ``test_sensorgraph_endpoint_is_operator_supplied`` checks only the parsed
    ``transport.url`` placeholder. A literal address could still be added in a
    comment, in ``post_install`` or in any other text field and silently point
    operators at the dead x1-370 host or an unauthorized live bridge. This test
    reads the manifest as plain text (no YAML coercion, no network, no model
    loads) and rejects any endpoint-shaped address while allowing prose
    mentions of the dead host.
    """
    def has_literal_endpoint(text):
        return any(pattern.search(text) for pattern in LITERAL_ENDPOINT_RES)

    committed = MANIFEST.read_text(encoding="utf-8")
    assert not has_literal_endpoint(committed), (
        "committed catalog entry contains a literal endpoint"
    )

    # In-memory negative controls: every concrete endpoint shape is detected.
    for label, text in {
        "http URL with dead host": "url: http://x1-370:8080\n",
        "https URL with tailnet host": (
            "post_install: set https://x1-370.ts.net/mcp\n"
        ),
        "bare tailnet host": "# try x1-370.ts.net instead\n",
        "bare dead-host port": "# reachable at x1-370:8443\n",
        "IPv4 endpoint": "url: 10.0.0.5:9000\n",
    }.items():
        assert has_literal_endpoint(text), f"literal endpoint not detected: {label}"

    # Prose about the dead host remains legal.
    assert not has_literal_endpoint("Host x1-370 is unreachable.\n")


def test_sensorgraph_manifest_text_never_declares_always_enabled():
    """The real manifest must contain no ``always_enabled`` key anywhere.

    The guards above reject ``always_enabled`` only in in-memory candidates
    fed through the mocked ``_manifest`` reader, and only under ``tools``.
    A future config edit could add the key to the committed YAML at another
    nesting level (or in a comment/install note) and silently auto-enable an
    unverified tool while every parsed-section guard stays green. This test
    reads the real file as plain text (no YAML coercion, no network, no model
    loads) and rejects the key anywhere in it.
    """
    def declares_always_enabled(text):
        return re.search(r"\balways_enabled\b", text) is not None

    committed = MANIFEST.read_text(encoding="utf-8")
    assert not declares_always_enabled(committed), (
        "committed catalog entry declares an always_enabled section"
    )

    # In-memory negative controls: the key is detected as a YAML key and in
    # free text, so the guard cannot pass vacuously.
    assert declares_always_enabled(
        "tools:\n  always_enabled:\n    - sensing_status\n"
    )
    assert declares_always_enabled("# always_enabled was added for convenience\n")


def test_sensorgraph_manifest_text_advertises_exactly_one_tool():
    """The committed manifest must advertise exactly one tool in raw text.

    The parsed-section guards above rely on YAML coercion and a mocked
    ``_manifest`` reader, and the text guards check only specific keys
    (``always_enabled``) or endpoint shapes. None of them counts the tools an
    operator is actually offered. A later edit could slip a second tool into
    ``tools:`` -- under ``default_enabled`` or a brand-new selection key --
    while every existing guard stays green. This test reads the committed
    file as plain text (no YAML coercion, no network, no model loads), counts
    the list-item tool entries under ``tools:``, and requires the count to be
    exactly one and the name to be ``sensing_status``. In-memory negative
    controls prove that adding a second tool entry anywhere under ``tools:``
    breaks the count guard.
    """
    def advertised_tool_names(text):
        """Return names listed as YAML list items under the ``tools:`` section."""
        names = []
        in_tools = False
        for line in text.splitlines():
            if re.match(r"^tools:\s*$", line):
                in_tools = True
                continue
            if in_tools:
                # A new top-level key (no leading whitespace) ends the block.
                if line and not line[0].isspace():
                    break
                match = re.match(r"^\s+-\s+(\S+)\s*$", line)
                if match:
                    names.append(match.group(1))
        return names

    def check(text):
        names = advertised_tool_names(text)
        assert names, "no advertised tool entries found in manifest text"
        assert len(names) == 1, (
            f"committed manifest must advertise exactly one tool, "
            f"found {len(names)}: {names!r}"
        )
        assert set(names) == READ_ONLY_TOOLS, (
            f"advertised tool drifted: {names!r}"
        )
        return names

    committed = MANIFEST.read_text(encoding="utf-8")

    # Baseline: the committed entry advertises exactly one read-only tool.
    assert check(committed) == ["sensing_status"]

    # In-memory negative controls: a second tool under the existing section,
    # and a second tool under a newly added selection section, both widen the
    # raw-text count and must be rejected.
    in_default = committed.replace(
        "    - sensing_status\n",
        "    - sensing_status\n    - graph_status\n",
    )
    assert in_default != committed, "default_enabled negative control did not apply"
    with pytest.raises(AssertionError, match="exactly one tool"):
        check(in_default)

    new_section = committed.replace(
        "post_install: |",
        "  always_enabled:\n    - graph_status\npost_install: |",
    )
    assert new_section != committed, "new-section negative control did not apply"
    with pytest.raises(AssertionError, match="exactly one tool"):
        check(new_section)


def test_sensorgraph_manifest_text_has_no_encoded_endpoint():
    """The committed entry must not hide an endpoint behind simple encoding.

    ``test_sensorgraph_manifest_text_has_no_literal_endpoint`` rejects only
    literal shapes (``scheme://``, ``*.ts.net``, ``x1-370:PORT``, IPv4:port).
    A later edit could smuggle the dead host past that scan by percent-encoding
    the scheme, base64-encoding the host, or writing a bare port beside the
    host without a colon. This test reads the committed file as plain text (no
    YAML coercion, no network, no model loads) and rejects those evasions while
    keeping the legal prose mention of the dead host.
    """
    # Percent-encoded URI scheme/slashes (e.g. ``http%3A%2F%2F``), case
    # insensitive, with either fully encoded or literal slashes.
    encoded_scheme = re.compile(r"%3a(?://|%2f%2f)", re.IGNORECASE)
    # The dead host beside a port with no colon (which the literal guard
    # already covers), in either order and with an optional "port" word.
    bare_port = re.compile(
        r"(?:x1-370[^\S\n]*(?:port[^\S\n]*)?\b\d{2,5}\b"
        r"|\b\d{2,5}\b[^\S\n]*x1-370)",
        re.IGNORECASE,
    )
    # Base64-looking tokens that decode to a wireable endpoint marker.
    b64_token = re.compile(r"[A-Za-z0-9+/]{8,}={0,2}")
    decoded_markers = (b"x1-370", b".ts.net", b"://")

    def has_encoded_endpoint(text):
        if encoded_scheme.search(text):
            return True
        if bare_port.search(text):
            return True
        for token in b64_token.findall(text):
            padded = token + "=" * (-len(token) % 4)
            try:
                decoded = base64.b64decode(padded, validate=True)
            except (binascii.Error, ValueError):
                continue
            if any(marker in decoded.lower() for marker in decoded_markers):
                return True
        return False

    committed = MANIFEST.read_text(encoding="utf-8")
    assert not has_encoded_endpoint(committed), (
        "committed catalog entry contains an encoded endpoint"
    )

    # In-memory negative controls: each evasion shape is detected, so the
    # guard cannot pass vacuously against the clean committed text.
    for label, text in {
        "percent-encoded scheme": "url: http%3A%2F%2Fx1-370.invalid%2Fmcp\n",
        "base64 dead host": "# bridge host eDEtMzcw\n",
        "base64 full URL": "# endpoint aHR0cDovL3gxLTM3MDoxMjM2L21jcA==\n",
        "bare port after host": "# reachable at x1-370 port 1236\n",
        "bare port before host": "# on 1236 x1-370\n",
    }.items():
        assert has_encoded_endpoint(text), f"encoded endpoint not detected: {label}"

    # Prose about the dead host (no port, no encoding) remains legal.
    assert not has_encoded_endpoint("Host x1-370 is unreachable.\n")
