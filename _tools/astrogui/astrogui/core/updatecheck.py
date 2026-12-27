"""Is a newer AstroProc out? The comparison and the once-a-day rule for the update notice (#1231). No Qt.

AstroProc asks GitHub for the newest published release (drafts and pre-releases don't count), at most once
a day, off the window's thread, with a short time limit. When it is newer than the suite's version
(_tools/VERSION, core/suite.py), the window shows a quiet line with links to what's new (the release's page)
and to Update AstroProc… (ui/update_dialog.py); Skip this version hides it until the next one. Nothing about the computer or
the library is sent: it is one request to GitHub's public API, which sees the address it comes from.

A version ending in +dev is that release plus later changes (a clone of main): it is compared as the release
it builds on, so a clone of main isn't told to go back. No internet, a proxy, a certificate problem, GitHub's
rate limit or an answer that can't be read: no notice and no delay, and the next try is the next day.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime, timedelta

API = "https://api.github.com/repos/mayersjd/AstroProc/releases/latest"
INSTALL_DOC = "_tools/docs/INSTALL.md"   # the install guide, from the repository's top
INSTALL = f"https://github.com/mayersjd/AstroProc/blob/main/{INSTALL_DOC}"
HOW_TO_UPDATE = {True: "Updating the download", False: "Updating the source"}   # INSTALL's headings, by download or not
TIMEOUT_S = 5.0
EVERY = timedelta(days=1)
_V = re.compile(r"v?(\d+)\.(\d+)\.(\d+)(\+dev)?")
LAST_KEY, SKIP_KEY, SEEN_KEY = "update_checked", "update_skip", "update_seen"   # AstroProc's settings
ON_KEY = "update_check"          # the setting that turns the check off; on from the start (decided Dec 24, 2026)
OFF_ENV = "ASTROGUI_NO_OPEN"     # the test suite: nothing is opened and nothing is asked of GitHub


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


def ask(url: str = API, timeout: float = TIMEOUT_S, opener=None) -> bytes:
    """GitHub's answer about the newest published release, as it came; b"" on any failure (no internet, a proxy, a
    certificate problem, the rate limit, a time-out). Run it off the window's thread."""
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": "AstroProc-update-check"})
    try:
        with (opener or urllib.request.build_opener()).open(req, timeout=timeout) as r:
            return r.read(1 << 20) if r.status == 200 else b""
    except (urllib.error.URLError, OSError, ValueError):
        return b""


def fetch(url: str = API, timeout: float = TIMEOUT_S, opener=None) -> dict | None:
    """The newest published release, or None when there is no answer (see `ask`) or it can't be read."""
    return release_of(ask(url, timeout, opener))


def anchor(heading: str) -> str:
    """The anchor GitHub gives a Markdown heading: lower case, punctuation dropped, spaces as hyphens."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def how_to_update(download: bool) -> str:
    """The part of the install guide that says how to update: the download's or the source's."""
    return f"{INSTALL}#{anchor(HOW_TO_UPDATE[bool(download)])}"


def notice(release: dict | None, current: str, skipped: str = "", download: bool | None = None) -> dict | None:
    """What the window says: {"version", "text", "whats_new", "how_to_update"} when `release` is newer than
    `current` and not the version the person skipped; else None. `download`: a built program (the download)
    rather than a clone; by default, whether this is the built program."""
    if not release or not newer(release["version"], current) or release["version"] == skipped:
        return None
    if download is None:
        from .paths import is_frozen
        download = is_frozen()
    return {"version": release["version"],
            "text": f"AstroProc {release['version']} is out (you have {current}).",
            "whats_new": release["url"], "how_to_update": how_to_update(download)}


def on(settings) -> bool:
    """Does AstroProc look for a new version? The setting (on unless turned off), and never in the test suite."""
    return bool(settings.get(ON_KEY, True)) and not os.environ.get(OFF_ENV)


def _kept(release) -> dict | None:
    """A release remembered in the settings, if it still reads as one."""
    if (isinstance(release, dict) and isinstance(release.get("version"), str) and parse(release["version"])
            and isinstance(release.get("url"), str) and release["url"].startswith("https://")):
        return {"version": release["version"], "url": release["url"]}
    return None


def shown(settings, current: str) -> dict | None:
    """The notice to show now, from the release found by the last check: none while the check is off."""
    if not bool(settings.get(ON_KEY, True)):
        return None
    return notice(_kept(settings.get(SEEN_KEY)), current, str(settings.get(SKIP_KEY) or ""))


def remember(settings, release: dict | None, now: datetime | None = None) -> None:
    """After a check: when it ran (the next is a day later), and the release it found, if any. A failed check
    keeps the release found before, so the notice doesn't come and go with the internet."""
    settings.set(LAST_KEY, (now or datetime.now()).isoformat(timespec="seconds"))
    if release:
        settings.set(SEEN_KEY, {"version": release["version"], "url": release["url"]})


def skip(settings, version: str) -> None:
    """Skip this version: its notice is hidden until a newer one is out."""
    settings.set(SKIP_KEY, version)
