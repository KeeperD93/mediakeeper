"""Drift guard: every third-party host hardcoded in the frontend must
either be present in ``CSP_DIRECTIVES`` (so the browser can fetch the
resource) or be explicitly allowlisted below as a non-browser-loaded
host (e.g. an ``<a href>`` link to GitHub, an external Terms-of-Use
URL).

Scope: this catches the kind of regression we hit when ``img.youtube.com``
was added to a backend module without updating the CSP — every page
crashed in enforce mode until the entry was wired in. Adding a new
hardcoded URL to a Vue template now fails this test if the host has
not been registered upstream.

Out of scope: dynamic URLs computed at runtime from environment
(``window.location.host``…) and URLs assembled by the backend before
shipping to the browser. Those are caught by the existing CSP
violation report endpoint instead.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from core.security_headers import CSP_DIRECTIVES


_FRONTEND_ROOT = Path(__file__).resolve().parent.parent.parent / "frontend" / "src"
_SCANNED_SUFFIXES = (".vue", ".html", ".ts", ".js", ".json", ".css")
_SKIPPED_DIR_NAMES = {"__tests__", "node_modules", "dist", ".vite", "coverage"}
# Storybook stories never ship in the production bundle — they are
# loaded only by the local Storybook dev server. URLs they reference
# (e.g. pravatar.cc placeholder avatars) are dev-tooling fixtures, not
# runtime browser fetches, so they must not gate the CSP drift guard.
_SKIPPED_FILENAME_INFIXES = (".stories.",)

# Match http(s) URLs with a hostname containing at least one dot. The
# trailing character class stops at the first whitespace, quote or
# template-literal delimiter so the captured host is always usable.
_URL_PATTERN = re.compile(r"https?://([a-zA-Z0-9.-]+\.[a-zA-Z]{2,})")

# Hosts that may legitimately appear in source files without being
# reachable from a CSP directive — typically external links opened in
# a new tab (`<a href target="_blank">`), placeholder strings shown to
# the user, or documentation URLs in code comments.
_NON_BROWSER_LOADED_HOSTS = frozenset({
    # Project home / repo / community links
    "github.com",
    "discord.gg",
    # Maintainer support / donation link surfaced as an <a> button
    # (window.open with target=_blank, noopener,noreferrer) — never
    # embedded as iframe/img/script in the MediaKeeper document.
    "ko-fi.com",
    # Third-party reference links surfaced to the user as <a href>
    "www.themoviedb.org",
    "www.imdb.com",
    "emby.media",
    "www.opensubtitles.com",
    "www.opensubtitles.org",
    "ffmpeg.org",
    # Discord webhook URL hosts (modern + legacy alias) — only used as
    # validation prefixes and as form placeholder text, never loaded as
    # an iframe/img/script.
    "discord.com",
    "discordapp.com",
    # SVG namespace literal in inline data: URIs.
    "www.w3.org",
    # RFC 5737 / IANA reserved example domains used in unit tests.
    "example.com",
    "example.org",
    "example.net",
    "x.test",
})


def _iter_frontend_files() -> list[Path]:
    files: list[Path] = []
    for path in _FRONTEND_ROOT.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix not in _SCANNED_SUFFIXES:
            continue
        if any(part in _SKIPPED_DIR_NAMES for part in path.parts):
            continue
        if any(infix in path.name for infix in _SKIPPED_FILENAME_INFIXES):
            continue
        files.append(path)
    return files


def _collect_hosts_referenced_in_frontend() -> set[str]:
    seen: set[str] = set()
    for file_path in _iter_frontend_files():
        try:
            text = file_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for match in _URL_PATTERN.finditer(text):
            seen.add(match.group(1).lower())
    return seen


def _hosts_present_in_csp() -> set[str]:
    return {
        match.group(1).lower()
        for match in _URL_PATTERN.finditer(CSP_DIRECTIVES)
    }


def _unknown_hosts() -> list[str]:
    known = _hosts_present_in_csp() | _NON_BROWSER_LOADED_HOSTS
    return sorted(_collect_hosts_referenced_in_frontend() - known)


@pytest.mark.parametrize("name, text", [
    ("Page.vue", '<a href="https://unknown.test/start" target="_blank">Start</a>'),
    ("links.ts", "export const START = 'https://unknown.test'"),
    ("en.json", '{"start": "See https://unknown.test/start"}'),
])
def test_a_link_to_an_unknown_host_is_refused(name, text, tmp_path, monkeypatch):
    (tmp_path / name).write_text(text, encoding="utf-8")
    monkeypatch.setattr(f"{__name__}._FRONTEND_ROOT", tmp_path)
    assert _unknown_hosts() == ["unknown.test"]


def test_no_third_party_host_drifts_outside_csp_or_allowlist():
    drift = _unknown_hosts()
    assert not drift, (
        "The following hostnames are referenced in the frontend codebase but "
        "are neither covered by CSP_DIRECTIVES nor by the non-browser-loaded "
        "allowlist in this test. Either add them to backend/core/"
        "security_headers.py:CSP_DIRECTIVES (if browser-loaded) or to "
        "_NON_BROWSER_LOADED_HOSTS in this file (if reached only via "
        "<a href> external link). Drift: " + ", ".join(drift)
    )


def test_the_addresses_of_the_project_are_written_in_one_file():
    address = re.compile(r"github\.com/keeperd93|discord\.gg/", re.IGNORECASE)
    holders = [
        path.name for path in _iter_frontend_files()
        if address.search(path.read_text(encoding="utf-8"))
    ]
    assert holders == ["links.ts"]
