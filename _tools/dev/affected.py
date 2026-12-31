#!/usr/bin/env python3
"""Which test suites a branch in the middle of a stack of pull requests needs (#1635).

    python dev/affected.py --repo mayersjd/AstroProc --branch fix/12-example

GitHub's tests ask this on a push. A stack goes into main in one go, and its top branch holds everything that the lower
ones do. So the top runs every suite, and a lower branch only those that its own changes touch. Prints a line that says
which and why, and, on GitHub, writes `only=<suites>` for run_all_tests.py --only (empty: every suite).

Every suite runs when
  * the branch has no open pull request, or none is stacked on it (it is the top);
  * a changed file is one that every tool shares, or one that no rule here knows;
  * GitHub doesn't answer, or answers something unexpected.

Needs only the standard library. GITHUB_TOKEN, when it is set, is used to ask.
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.parse
import urllib.request

API = "https://api.github.com"
# tools that no other tool's code or tests use (test_affected.py checks). astrogui shows every tool, and dev's tests look
# at every tool's files and run some, so both go with each
TOOLS = ("deepskyproc", "cometproc", "astroplan", "planetproc", "solarproc", "lunarproc", "eclipseproc")
TEXT = (".md", ".bib")
MAX_FILES = 3000                    # GitHub lists no more of a pull request's files


def suites_for(path: str) -> set[str] | None:
    """The suites that a changed file needs; None: every one."""
    top, _, rest = path.partition("/")
    if path.endswith(TEXT):
        return {"dev", "astrogui"}                      # the docs' own tests, and the window's Help tab
    if top != "_tools" or "/" not in rest:
        return None
    folder, inside = rest.split("/", 1)
    if folder in TOOLS:
        return {folder, "dev"} if inside.startswith("tests/") else {folder, "dev", "astrogui"}
    if folder == "astrocore" and inside.startswith("tests/"):
        return {"astrocore", "dev"}
    if folder == "astrogui" and not inside.startswith("tests/gear_records/"):       # (astrocore's tests read those)
        return {"astrogui", "dev"}
    if folder == "dev":
        return {"dev", "astrocore", "astrogui"}         # both use some of its scripts
    return None


def suites(files: list[str]) -> tuple[set[str] | None, str]:
    """The suites for all changed files (None: every one), and why."""
    need: set[str] = set()
    for path in files:
        some = suites_for(path)
        if some is None:
            return None, f"{path} can matter to every tool"
        need |= some
    return (need, "it changes nothing else") if need else (None, "no changed file was found")


def ask(path: str, **query) -> list:
    req = urllib.request.Request(f"{API}/{path}?{urllib.parse.urlencode(query)}", headers={"Accept": "application/vnd.github+json"})
    if token := os.environ.get("GITHUB_TOKEN"):
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as r:
        got = json.load(r)
    if not isinstance(got, list):
        raise ValueError(f"{path}: not a list")
    return got


def decide(repo: str, branch: str, get=ask) -> tuple[set[str] | None, str]:
    """The suites that this branch needs (None: every one), and why."""
    own = get(f"repos/{repo}/pulls", state="open", head=f"{repo.split('/')[0]}:{branch}")
    if len(own) != 1:
        return None, "the branch has no open pull request" if not own else "the branch has several pull requests"
    above = get(f"repos/{repo}/pulls", state="open", base=branch)
    if not above:
        return None, "no pull request is stacked on it"
    number, files = own[0]["number"], []
    for page in range(1, MAX_FILES // 100 + 1):
        some = get(f"repos/{repo}/pulls/{number}/files", per_page=100, page=page)
        # a file that moved is a change where it was, too
        files += [f[k] for f in some for k in ("filename", "previous_filename") if f.get(k)]
        if len(some) < 100:
            break
    else:
        return None, "it changes too many files to list"
    need, why = suites(files)
    return need, f"#{above[0]['number']} is stacked on #{number}, and {why}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Which test suites a branch in the middle of a stack needs.")
    ap.add_argument("--repo", required=True, help="owner/name")
    ap.add_argument("--branch", required=True)
    ap.add_argument("--within", default="", help="only these suites run here anyway (comma-separated)")
    args = ap.parse_args(argv)
    try:
        need, why = decide(args.repo, args.branch)
    except Exception as e:  # noqa: BLE001 - whatever goes wrong, every suite runs
        need, why = None, f"GitHub couldn't be asked ({type(e).__name__})"
    within = {s for s in args.within.split(",") if s}
    run = within if need is None else (need & within if within else need)
    print(f"{'every suite' if not run else ', '.join(sorted(run))}: {why}")
    if out := os.environ.get("GITHUB_OUTPUT"):
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(f"only={','.join(sorted(run))}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
