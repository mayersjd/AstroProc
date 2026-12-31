"""Passages that a merge took out of a doc and that the docs no longer have. A merge can drop a paragraph without a
conflict, or with one that was settled the wrong way (the release audit, area 6).

    python dev/lost_passages.py --since v1.9.0          # every merge since that tag, against the current commit
    python dev/lost_passages.py --since v1.9.0 --to main

For each merge, git makes the merge again by itself and shows what the recorded one has otherwise (`git show
--remerge-diff`, git 2.35 or newer). A line that the recorded merge took out of a Markdown file is listed when no Markdown
file has its words any more. Citation numbers, the numbered reference lists (dev/refs.py writes them), line breaks and marks
for a list or a quote are left out of the comparison, and a line counts as kept when most of its runs of five words are.

A person reads the list: a line that was reworded in the merge on purpose is in it too. Exit code 0, also with lines listed.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CITATION = re.compile(r"\s*\[\[\d+\]\(#[^)]*\)(?:\s*,\s*\[\d+\]\(#[^)]*\))*\]")
CONFLICT = re.compile(r"^(<{7}|={7}|>{7}|\|{7})")
REFERENCE = re.compile(r'^\d+\. <a id="ref-')          # a line of the list that dev/refs.py writes
RUN, KEPT = 5, 0.6                                      # words in a run, and the share of a line's runs that keeps it
HUNK = re.compile(r"^@@@* -(\d+)")


def git(*args: str, repo: Path = REPO) -> str:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True).stdout


def words(text: str) -> str:
    """The text's words on one line, without what a merge changes for no reader: citation numbers, line breaks, list marks."""
    lines = [re.sub(r"^\s*(?:>\s*)*(?:[-*+]\s+|\d+\.\s+)?", "", x) for x in text.splitlines()]
    return re.sub(r"\s+", " ", CITATION.sub("", " ".join(lines))).strip()


def taken_out(diff: str) -> list[tuple[str, int, str]]:
    """(file, line, text) of each line that a remerge diff takes out, conflict marks and empty lines aside."""
    out, name, at = [], "", 0
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            name, at = "", 0
        elif not at and line.startswith("--- "):
            name = line[4:].removeprefix("a/")
        elif m := HUNK.match(line):
            at = int(m.group(1))
        elif at and line.startswith("-"):
            text = line[1:]
            if words(text) and not CONFLICT.match(text) and not REFERENCE.match(text):
                out.append((name, at, text.strip()))
            at += 1
        elif at and line.startswith(" "):
            at += 1
    return out


def docs_at(commit: str, repo: Path = REPO) -> str:
    """The words of every Markdown file at a commit."""
    names = [n for n in git("ls-tree", "-r", "--name-only", "-z", commit, repo=repo).split("\0") if n.endswith(".md")]
    return "\n".join(words(git("show", f"{commit}:{n}", repo=repo)) for n in names)


def kept(text: str, now: str) -> bool:
    """Whether the docs (`now`, docs_at) still have a line's words, perhaps broken into other lines."""
    w = words(text).split()
    runs = [" ".join(w[i:i + RUN]) for i in range(max(1, len(w) - RUN + 1))]
    return sum(x in now for x in runs) >= KEPT * len(runs)


def lost(since: str, to: str = "HEAD", repo: Path = REPO) -> dict[str, list[tuple[str, int, str]]]:
    """{merge: its lines that no doc has at `to`}, the newest merge first. A line that several merges took out, as in a
    stack of branches, is under the newest."""
    now, seen, out = docs_at(to, repo), set(), {}
    for merge in git("rev-list", "--merges", f"{since}..{to}", repo=repo).split():
        diff = git("show", "--remerge-diff", "--format=", merge, "--", "*.md", repo=repo)
        gone = [x for x in taken_out(diff) if (x[0], words(x[2])) not in seen and not kept(x[2], now)]
        seen |= {(name, words(text)) for name, _, text in gone}
        if gone:
            out[merge] = gone
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--since", required=True, metavar="TAG", help="the last release's tag")
    ap.add_argument("--to", default="HEAD", metavar="COMMIT", help="the commit to look at (default: the current one)")
    a = ap.parse_args(argv)
    try:
        found = lost(a.since, a.to)
    except subprocess.CalledProcessError as e:
        print(f"git {' '.join(e.cmd[1:3])}: {(e.stderr or '').strip()}")
        return 2
    for merge, lines in found.items():
        print(git("log", "-1", "--format=%h %s", merge).strip())
        for name, at, text in lines:
            print(f"  {name}:{at}: {text}")
    n = sum(map(len, found.values()))
    print(f"{n} line{'' if n == 1 else 's'} taken out by a merge that no doc has now." if n else "No merge took a line out that the docs lack now.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
