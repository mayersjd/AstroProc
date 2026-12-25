#!/usr/bin/env python3
"""The docs' links to other websites, checked: which are gone, which moved, which couldn't be checked (#1233).

    python dev/check_links.py                    # every Markdown page and docs/references/*.bib
    python dev/check_links.py --summary          # also into the GitHub Actions run's summary
    python dev/check_links.py --json links.json  # every address and its result

The docs cite their sources, about 140 addresses outside this repository. The docs site's build checks the
links between its own pages, and `refs.py --check` the pinned links to our code; this checks the rest. A
weekly workflow (.github/workflows/links.yml) runs it, and the documentation audit's step 7 starts from its
list (DOCS-AUDIT.md).

Each address is asked for once (HEAD, then GET where HEAD isn't answered), one request at a time to a
website with a pause between them, and asked a second time before it counts as gone. Results:

  Gone            404, 410, no such host                     look at it
  Moved for good  301, 308 (not a DOI, which redirects       update the address when convenient
                  by design)
  Couldn't check  403, 429, 5xx, a time-out, any other error open it by hand, at the latest in the
                                                             release audit

Left out: examples, addresses on one's own computer, and links into this repository. An address that
answers isn't proof that the source says what the doc claims; the documentation audit still checks that.

It reports and doesn't fail: the exit code is 0 whatever it finds (2 only when it couldn't run).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS_DIR = HERE.parent
REPO = TOOLS_DIR.parent
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "_processed", "site", "build", "dist", "__pycache__",
             "changes", ".pytest_cache"}
OWN = re.compile(r"^https?://(www\.)?github\.com/mayersjd/AstroProc(?=[/#?.]|$)", re.I)
EXAMPLE_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "example.com", "example.org", "example.net"}
DOI_HOSTS = {"doi.org", "dx.doi.org", "www.doi.org"}
URL = re.compile(r"https?://[^\s<>\"'`\]}|]+", re.I)
TRAIL = ".,;:!?*_'\""
USER_AGENT = "AstroProc-link-check/1.0 (+https://github.com/mayersjd/AstroProc)"
TIMEOUT_S = 20
PAUSE_S = 1.0               # between two requests to the same website
RETRY_PAUSE_S = 5.0         # before the second try of an address that looked gone or unchecked
MAX_REDIRECTS = 5
GONE, MOVED, UNCHECKED, OK = "gone", "moved", "couldn't check", "ok"


@dataclass
class Link:
    url: str
    where: list[str] = field(default_factory=list)     # "path:line", relative to the repository
    result: str = ""
    status: str = ""          # the HTTP status, or the error
    to: str = ""              # where a moved address went


# ============================================================================ collecting
def _skip(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    return (not host or host in EXAMPLE_HOSTS or host.endswith((".example", ".invalid", ".local", ".test"))
            or bool(OWN.match(url)) or "{" in url or "<" in url or "…" in url or "..." in url)


def _clean(url: str) -> str:
    url = url.rstrip(TRAIL)
    while url.endswith(")") and url.count("(") < url.count(")"):
        url = url[:-1].rstrip(TRAIL)
    return url


def urls_in(text: str) -> list[tuple[int, str]]:
    """(line, address) for each outside address in a text."""
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        for m in URL.finditer(line):
            u = _clean(m.group(0))
            if not _skip(u):
                out.append((n, u))
    return out


def _bib_urls(text: str) -> list[tuple[int, str]]:
    """Addresses in a .bib file: url, adsurl and links in its fields, and each doi as its doi.org address."""
    out = urls_in(text)
    for n, line in enumerate(text.splitlines(), 1):
        m = re.match(r"\s*doi\s*=\s*\{([^}]+)\}", line)
        if m:
            out.append((n, f"https://doi.org/{m.group(1).strip()}"))
    return out


def files(root: Path = REPO) -> list[Path]:
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for f in filenames:
            if f.endswith(".md") or (f.endswith(".bib") and Path(dirpath).name == "references"):
                found.append(Path(dirpath) / f)
    return sorted(found)


def collect(paths, root: Path = REPO) -> dict[str, Link]:
    """Every outside address in the pages, once, with each place that uses it."""
    links: dict[str, Link] = {}
    for p in paths:
        try:
            text = Path(p).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        rel = Path(p).relative_to(root).as_posix() if Path(p).is_relative_to(root) else str(p)
        for n, u in (_bib_urls(text) if str(p).endswith(".bib") else urls_in(text)):
            links.setdefault(u, Link(u)).where.append(f"{rel}:{n}")
    return links


# ============================================================================ checking
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _ask(url: str, method: str) -> tuple[int, str]:
    """(status, Location) of one request, redirects not followed. Raises URLError and the like."""
    req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    try:
        with _OPENER.open(req, timeout=TIMEOUT_S) as r:
            return r.status, ""
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Location", "") if e.headers else ""


def check_once(url: str) -> tuple[str, str, str]:
    """(result, status, where it moved): one look at an address, following temporary redirects."""
    cur, first_move = url, ""
    for _ in range(MAX_REDIRECTS + 1):
        try:
            status, loc = _ask(cur, "HEAD")
            if status in (403, 405, 501) or status >= 500:          # some websites answer only GET
                status, loc = _ask(cur, "GET")
        except urllib.error.URLError as e:
            reason = e.reason
            if isinstance(reason, socket.gaierror):
                return GONE, "no such host", ""
            if isinstance(reason, (TimeoutError, socket.timeout)):
                return UNCHECKED, "time-out", ""
            return UNCHECKED, str(reason)[:80], ""
        except (TimeoutError, socket.timeout):
            return UNCHECKED, "time-out", ""
        except (OSError, ValueError) as e:
            return UNCHECKED, f"{type(e).__name__}: {e}"[:80], ""
        if status in (301, 302, 303, 307, 308) and loc:
            nxt = urllib.parse.urljoin(cur, loc)
            host = (urllib.parse.urlsplit(cur).hostname or "").lower()
            if status in (301, 308) and host not in DOI_HOSTS and not first_move:
                first_move = nxt
            cur = nxt
            continue
        if 200 <= status < 300:
            return (MOVED, f"{301 if first_move else status}", first_move) if first_move else (OK, str(status), "")
        if status in (404, 410):
            return GONE, str(status), ""
        return UNCHECKED, str(status), ""
    return UNCHECKED, "too many redirects", ""


def check(links: dict[str, Link], pause: float = PAUSE_S, retry_pause: float = RETRY_PAUSE_S, say=print) -> None:
    """Each address once, one request at a time to a website, a pause between two to the same one; an address
    that looks gone or can't be checked is asked again before it counts."""
    last: dict[str, float] = {}

    def polite(url: str) -> tuple[str, str, str]:
        host = (urllib.parse.urlsplit(url).hostname or "").lower()
        wait = last.get(host, 0) + pause - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            return check_once(url)
        finally:
            last[host] = time.monotonic()

    todo = list(links.values())
    for i, ln in enumerate(todo, 1):
        ln.result, ln.status, ln.to = polite(ln.url)
        if say and i % 25 == 0:
            say(f"  {i} of {len(todo)} checked", flush=True)
    again = [ln for ln in todo if ln.result in (GONE, UNCHECKED)]
    if again:
        time.sleep(retry_pause)
        for ln in again:
            got = polite(ln.url)
            if got[0] in (OK, MOVED) or (got[0] == UNCHECKED and ln.result == GONE):
                ln.result, ln.status, ln.to = got


# ============================================================================ the report
def report(links: dict[str, Link]) -> str:
    """The findings as Markdown: a count, then a table for each group that has any."""
    groups = [(GONE, "Gone", "Look at it."), (MOVED, "Moved for good", "Update the address when convenient."),
              (UNCHECKED, "Couldn't check", "Open it by hand, at the latest in the release audit.")]
    n = {g: sum(1 for ln in links.values() if ln.result == g) for g in (OK, GONE, MOVED, UNCHECKED)}
    out = ["# The docs' outside links", "",
           f"{len(links)} addresses: {n[OK]} answered, {n[GONE]} gone, {n[MOVED]} moved for good, "
           f"{n[UNCHECKED]} couldn't be checked."]
    for g, title, what in groups:
        rows = sorted((ln for ln in links.values() if ln.result == g), key=lambda x: x.url)
        if not rows:
            continue
        out += ["", f"## {title} ({len(rows)})", "", what, "", "| Address | Answer | Used in |", "|---|---|---|"]
        for ln in rows:
            where = ", ".join(ln.where[:3]) + (f" and {len(ln.where) - 3} more" if len(ln.where) > 3 else "")
            ans = ln.status + (f", now {ln.to}" if ln.to else "")
            out.append(f"| {ln.url} | {ans} | {where} |")
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 epilog="See the top of dev/check_links.py for the groups and what it leaves out.")
    ap.add_argument("--summary", action="store_true", help="also write the list into $GITHUB_STEP_SUMMARY")
    ap.add_argument("--json", help="write every address and its result here")
    ap.add_argument("--list", action="store_true", help="only list the addresses it would check")
    a = ap.parse_args(argv)
    links = collect(files())
    if not links:
        print("no outside addresses found")
        return 2
    if a.list:
        for u, ln in sorted(links.items()):
            print(f"{u}  ({ln.where[0]})")
        return 0
    print(f"checking {len(links)} addresses ...", flush=True)
    check(links)
    text = report(links)
    print(text)
    if a.summary and os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write(text)
    if a.json:
        Path(a.json).write_text(json.dumps([ln.__dict__ for ln in links.values()], indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
