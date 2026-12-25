"""Is a newer AstroProc out? The comparison and the once-a-day rule for the update notice (#1231). No Qt.

AstroProc asks GitHub for the newest published release (drafts and pre-releases don't count), at most once
a day, off the window's thread, with a short time limit. When it is newer than the suite's version
(_tools/VERSION, core/suite.py), the window shows a quiet line with links to what's new (the release's page)
and how to update (INSTALL.md); Skip this version hides it until the next one. Nothing about the computer or
the library is sent: it is one request to GitHub's public API, which sees the address it comes from.

A version ending in +dev is that release plus later changes (a clone of main): it is compared as the release
it builds on, so a clone of main isn't told to go back. No internet, a proxy, a certificate problem, GitHub's
rate limit or an answer that can't be read: no notice and no delay, and the next try is the next day.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timedelta

API = "https://api.github.com/repos/mayersjd/AstroProc/releases/latest"
INSTALL = "https://github.com/mayersjd/AstroProc/blob/main/INSTALL.md"
TIMEOUT_S = 5.0
EVERY = timedelta(days=1)
_V = re.compile(r"v?(\d+)\.(\d+)\.(\d+)(\+dev)?")
LAST_KEY, SKIP_KEY, SEEN_KEY = "update_checked", "update_skip", "update_seen"   # AstroProc's settings


def parse(v: str) -> tuple[int, int, int] | None:
    """(major, minor, patch) of "1.5.0", "v1.5.0" or "1.5.0+dev" (the release it builds on); None otherwise."""
    m = _V.fullmatch((v or "").strip())
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


def newer(latest: str, current: str) -> bool:
    """Is `latest` a newer release than `current`? False when either can't be read."""
    a, b = parse(latest), parse(current)
    return bool(a and b and a > b)


def due(last: str | None, now: datetime | None = None) -> bool:
    """Is a check due: none yet, or the last one (an ISO time) a day or more ago, or in the future (a clock
    that was put back)?"""
    now = now or datetime.now()
    try:
        t = datetime.fromisoformat(last) if last else None
    except (TypeError, ValueError):
        t = None
    return t is None or t > now or now - t >= EVERY


def release_of(answer: bytes | str) -> dict | None:
    """The release in GitHub's answer: {"version", "url"}; None for a draft, a pre-release or an answer that
    can't be read."""
    try:
        d = json.loads(answer)
    except (TypeError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("draft") or d.get("prerelease"):
        return None
    tag, url = d.get("tag_name"), d.get("html_url")
    if not isinstance(tag, str) or parse(tag) is None or not isinstance(url, str) or not url.startswith("https://"):
        return None
    return {"version": tag.lstrip("v").split("+")[0], "url": url}


def fetch(url: str = API, timeout: float = TIMEOUT_S, opener=None) -> dict | None:
    """The newest published release, or None on any failure (no internet, a proxy, a certificate problem, the
    rate limit, a time-out, an answer that can't be read). Run it off the window's thread."""
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": "AstroProc-update-check"})
    try:
        with (opener or urllib.request.build_opener()).open(req, timeout=timeout) as r:
            if r.status != 200:
                return None
            return release_of(r.read(1 << 20))
    except (urllib.error.URLError, OSError, ValueError):
        return None


def notice(release: dict | None, current: str, skipped: str = "") -> dict | None:
    """What the window says: {"version", "text", "whats_new", "how_to_update"} when `release` is newer than
    `current` and not the version the person skipped; else None."""
    if not release or not newer(release["version"], current) or release["version"] == skipped:
        return None
    return {"version": release["version"],
            "text": f"AstroProc {release['version']} is out (you have {current}).",
            "whats_new": release["url"], "how_to_update": INSTALL}
