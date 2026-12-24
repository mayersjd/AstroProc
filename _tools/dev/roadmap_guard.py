#!/usr/bin/env python3
"""Fail a pull request that closes an issue the roadmap still lists (AGENTS.md, *Keeping the roadmap current*).

    python dev/roadmap_guard.py                     # in CI: reads the pull request from $GITHUB_EVENT_PATH
    python dev/roadmap_guard.py --body-file FILE    # a description saved to a file

The issues are those GitHub would close on merge: "Closes #12", "Fixes #12" or "Resolves #12" in the
description, one keyword for each issue. A line "Roadmap: keeps #12" lets a roadmap line that names #12 only
as background stay. Exit codes: 0 ok, 1 the roadmap still lists a closed issue, 2 no description to read.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

ROADMAP = Path(__file__).resolve().parents[1] / "ROADMAP.md"

_REPO = r"mayersjd/AstroProc"
# "#12", "owner/repo#12" or the issue's address, for this repository only
_CLOSING = re.compile(
    rf"(?<![\w-])(?:close[sd]?|fix(?:es|ed)?|resolve[sd]?)(?![\w-])[ \t]*:?[ \t]+"
    rf"(?:(?:{_REPO})?#|https://github\.com/{_REPO}/issues/)(\d+)", re.IGNORECASE)
_KEEPS = re.compile(r"^[ \t]*(?:[-*][ \t]+)?Roadmap:[ \t]*keeps[ \t]+(#\d+(?:[ \t]*(?:,|and)?[ \t]*#\d+)*)",
                    re.IGNORECASE | re.MULTILINE)
# text GitHub closes nothing from: comments, fenced blocks and inline code
_IGNORED = re.compile(r"<!--.*?-->|^[ \t]*(```|~~~).*?^[ \t]*\1[^\n]*$|`[^`\n]*`", re.DOTALL | re.MULTILINE)


def visible(body: str) -> str:
    return _IGNORED.sub(" ", body.replace("\r\n", "\n"))


def closed_issues(body: str) -> list[int]:
    return sorted({int(n) for n in _CLOSING.findall(visible(body))})


def kept_issues(body: str) -> set[int]:
    return {int(n) for found in _KEEPS.findall(visible(body)) for n in re.findall(r"#(\d+)", found)}


def listed(roadmap: str, issue: int) -> list[tuple[int, str]]:
    """The roadmap's lines that name this issue, as (line number, text)."""
    named = re.compile(rf"(?:(?<![\w/])#|{_REPO}#|{_REPO}/issues/|\.\./issues/){issue}(?!\d)", re.IGNORECASE)
    return [(i, line.strip()) for i, line in enumerate(roadmap.splitlines(), 1) if named.search(line)]


def check(body: str, roadmap: str) -> list[str]:
    """What is wrong, one message a line; empty when the roadmap agrees with the description."""
    kept = kept_issues(body)
    return [f"ROADMAP.md line {number} still lists #{issue}: {text}"
            for issue in closed_issues(body) if issue not in kept
            for number, text in listed(roadmap, issue)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--body-file", type=Path, help="the pull request's description, saved to a file")
    parser.add_argument("--roadmap", type=Path, default=ROADMAP)
    args = parser.parse_args(argv)
    # a Windows console may not be able to print every character of a roadmap line
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    if args.body_file:
        body = args.body_file.read_text(encoding="utf-8-sig")
    else:
        event = os.environ.get("GITHUB_EVENT_PATH")
        pr = json.loads(Path(event).read_text(encoding="utf-8")).get("pull_request") if event else None
        if pr is None:
            print("no pull request to check: give --body-file")
            return 2
        body = pr.get("body") or ""

    problems = check(body, args.roadmap.read_text(encoding="utf-8"))
    for problem in problems:
        print(problem)
    if problems:
        print("Take the finished line out, or rewrite it to say what is left (AGENTS.md, Keeping the roadmap "
              "current). If it names the issue only as background, add \"Roadmap: keeps #<issue>\" to the "
              "pull request's description.")
        return 1
    print(f"roadmap: ok ({len(closed_issues(body))} closed issue(s) checked)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
