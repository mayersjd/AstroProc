#!/usr/bin/env python3
"""The suite's version, and what changed in a release, from the changelogs of every tool whose version moved.

    python dev/release_notes.py                     # since the newest v* tag before this one
    python dev/release_notes.py --previous v1.2.0   # since a given tag
    python dev/release_notes.py --output notes.md --changes changes.md     # ... and every change, in a file
    python dev/release_notes.py --check             # is the suite's version raised enough for this release?
    python dev/release_notes.py --check --tag v1.5.0    # ... and is it the version this tag names?
    python dev/release_notes.py --suite-version     # the suite's version, alone

The suite's version is the one line of _tools/VERSION: 1.5.0 on a release's commit, 1.5.0+dev after it (that
release plus later changes). dev/bump.py sets it. It is nobody's __version__: astrogui, the window, is a tool
like the others here.

The notes are short: the release's section of _tools/CHANGELOG.md, which its pull request writes, and a table of
the versions, each linked to its tool's changelog at the tag. GitHub refuses a release text over 125,000
characters, and the changelogs together have been longer (#896), so every change goes into a file of its own
(--changes), which the release has as a download. For each tool (a folder of _tools with a CHANGELOG.md and a
package with __version__) that file has every changelog section newer than its version at the previous tag, up to
its version now; a tool that didn't exist then is new. With no previous tag, each tool's newest section is given.

The release workflow (.github/workflows/release.yml) puts the download notes above this and GitHub's list of
merged pull requests below it, folded:

    python dev/release_notes.py --add-pulls pulls.md --output notes.md --changes changes.md
    python dev/release_notes.py --fits notes.md     # exit 1 when GitHub would refuse it

A list that doesn't fit goes to the end of the changes file instead.

--check applies the suite's version rule (CONTRIBUTING.md, *Version numbers*): a release is at least a minor
step when any tool had a minor or a major one since the previous release, or is new, and a patch step otherwise.
A major step is the maintainer's choice, so a tool's major step is named but doesn't ask for one. Exit 0 when
the version is high enough, 1 when it isn't, with a line for each tool either way. Between releases (+dev) it
says what the next release must be at least.

Only the standard library and git are used.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]           # _tools
REPO = TOOLS.parent
SUITE_FILE = "VERSION"                                  # in _tools: the suite's own version
SUITE_RE = re.compile(r"\d+\.\d+\.\d+(\+dev)?")
DEV = "+dev"                                            # after a release: that release plus later changes
SITE = "https://github.com/mayersjd/AstroProc"
BODY_MAX = 124_000              # characters in a release's text: GitHub's limit is 125,000
NO_HIGHLIGHTS = "(The release's pull request writes this part, in _tools/CHANGELOG.md.)"
GUI = "astrogui"                                        # the window: listed first
VERSION_RE = re.compile(r'^__version__\s*=\s*["\']([^"\']+)["\']', re.M)
HEADING_RE = re.compile(r"^## +(\S+)")
BREAKS_RE = re.compile(r"\*\*Breaking change:\*\*\s*\S", re.I)     # the labels of a changelog entry (CONTRIBUTING.md,
CHANGES_RE = re.compile(r"\*\*Results change:\*\*\s*\S", re.I)     # Labels), each with something said after it


def version_key(v: str) -> tuple:
    """1.10.0 after 1.9.3; a part that isn't a number sorts by its digits, then its text (so 1.5.0+dev comes
    after 1.5.0 and before 1.5.1)."""
    out = []
    for part in v.split("."):
        m = re.match(r"(\d*)(.*)", part)
        out.append((int(m.group(1) or 0), m.group(2)))
    return tuple(out)


def tools(root: Path = TOOLS) -> list[str]:
    """Tool folders with a changelog and a version, the window first, the rest by name."""
    found = [d.name for d in sorted(root.iterdir())
             if (d / "CHANGELOG.md").is_file() and (d / d.name / "__init__.py").is_file()]
    return sorted(found, key=lambda n: (n != GUI, n))


def version_of(text: str | None) -> str | None:
    m = VERSION_RE.search(text or "")
    return m.group(1) if m else None


def read_suite(text: str | None) -> str | None:
    """The version in a VERSION file's text, or None when it holds anything else. A byte-order mark and Windows
    line endings (an editor's doing) don't matter."""
    v = (text or "").lstrip("\ufeff").strip()
    return v if SUITE_RE.fullmatch(v) else None


def suite_version(root: Path = TOOLS) -> str | None:
    """The suite's version, from _tools/VERSION; None when it's missing or isn't X.Y.Z or X.Y.Z+dev."""
    f = root / SUITE_FILE
    return read_suite(f.read_text(encoding="utf-8")) if f.is_file() else None


def last_release(version: str) -> str:
    """The release a suite version is, or follows: 1.5.0 for both 1.5.0 and 1.5.0+dev."""
    return version.removesuffix(DEV)


def git(*args: str, repo: Path = REPO) -> str | None:
    r = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8")
    return r.stdout if r.returncode == 0 else None


def previous_tag(current: str, repo: Path = REPO) -> str | None:
    """The newest suite tag (v<version>) reachable from HEAD that isn't this release's own. Between releases
    (+dev), the last release's tag is the previous one."""
    out = git("tag", "--merged", "HEAD", "--list", "v*", repo=repo) or ""
    tags = [t for t in out.split() if re.fullmatch(r"v\d[\w.]*", t) and version_key(t[1:]) < version_key(current)]
    return max(tags, key=lambda t: version_key(t[1:])) if tags else None


def sections(changelog: str) -> list[tuple[str, str]]:
    """The changelog's (version, text) sections, in file order; the text without its heading."""
    out: list[tuple[str, list[str]]] = []
    for line in changelog.splitlines():
        m = HEADING_RE.match(line)
        if m:
            out.append((m.group(1), []))
        elif out:
            out[-1][1].append(line)
    return [(v, "\n".join(lines).strip()) for v, lines in out]


def changes(changelog: str, old: str | None, new: str) -> list[tuple[str, str]]:
    """The sections after `old` up to `new`, newest first. With no `old`, only `new`'s own."""
    picked = []
    for v, text in sections(changelog):
        k = version_key(v)
        if k > version_key(new):
            continue                    # a section written ahead of the release
        if old is None:
            if v == new:
                picked.append((v, text))
        elif k > version_key(old):
            picked.append((v, text))
    return picked


STEPS = ("none", "patch", "minor", "major")


def raise_version(version: str, level: str) -> str:
    """X.Y.Z raised by one level; a tool at 0.x takes a major or minor step as a minor one."""
    parts = [int(p) for p in re.findall(r"\d+", version)[:3]]
    parts += [0] * (3 - len(parts))
    major, minor, patch = parts
    if major == 0 and level == "major":
        level = "minor"
    if level == "major":
        return f"{major + 1}.0.0"
    if level == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def step(old: str | None, new: str) -> str:
    """How big a version change is: major (X), minor (Y) or patch (Z) of X.Y.Z; none when equal. A tool that
    is new, or that goes from 0.x to 1.0 (tested on real data, nothing broken), counts as minor."""
    if old is None:
        return "minor"
    a, b = version_key(old), version_key(new)
    if b <= a:
        return "none"
    if b[0] != a[0]:
        return "minor" if a[0][0] == 0 else "major"
    if len(b) > 1 and (len(a) < 2 or b[1] != a[1]):
        return "minor"
    return "patch"


def versions(previous: str | None, root: Path = TOOLS, repo: Path = REPO) -> dict[str, tuple[str | None, str]]:
    """Each tool's (version at the previous tag, version now); None before it existed or with no previous tag."""
    rel = root.relative_to(repo).as_posix()
    out = {}
    for n in tools(root):
        new = version_of((root / n / n / "__init__.py").read_text(encoding="utf-8"))
        if not new:
            continue
        old = version_of(git("show", f"{previous}:{rel}/{n}/{n}/__init__.py", repo=repo)) if previous else None
        out[n] = (old, new)
    return out


def labelled(label: re.Pattern, previous: str, root: Path = TOOLS, repo: Path = REPO) -> list[str]:
    """The tools with a changelog entry since the tag `previous` that has this label. A new tool has none: nobody
    used it before."""
    out = []
    for n, (old, new) in versions(previous, root, repo).items():
        if old and old != new:
            log = (root / n / "CHANGELOG.md").read_text(encoding="utf-8")
            if any(label.search(text) for _, text in changes(log, old, new)):
                out.append(n)
    return out


def least_release(previous: str, root: Path = TOOLS, repo: Path = REPO) -> tuple[str, list[str], list[str]]:
    """The lowest version the release after the tag `previous` may have, a line for each tool that moved, and
    the tools with breaking changes: a major step, or a labelled one in a tool at 0.x, which has no major step."""
    lines, major, need = [], [], "patch"
    for n, (old, new) in versions(previous, root, repo).items():
        s = step(old, new)
        if s == "none":
            continue
        lines.append(f"{n} {old or '(new)'} -> {new}: {s}")
        if s != "patch":
            need = "minor"
        if s == "major" or n in labelled(BREAKS_RE, previous, root, repo):
            major.append(n)
    return raise_version(previous[1:], need), lines, major


def check(previous: str | None, root: Path = TOOLS, repo: Path = REPO, current: str | None = None,
          tag: str | None = None) -> tuple[bool, list[str]]:
    """Is the suite's version (`current`, default _tools/VERSION's) high enough for a release after `previous`,
    and the one `tag` names? (ok, one line per tool that moved and a last line with the answer)"""
    current = current or suite_version(root)
    if not current:
        return False, [f"_tools/{SUITE_FILE} is missing, or isn't one line X.Y.Z or X.Y.Z{DEV}."]
    if tag and tag != f"v{current}":
        return False, [f"The tag is {tag}, but the suite's version here is {current} (_tools/{SUITE_FILE}). Set it "
                       f"with dev/bump.py --release {tag.removeprefix('v')} in a pull request, then tag that commit."]
    if previous is None:
        return True, [f"The suite is {current}. No earlier release to compare with: nothing to check."]
    least, lines, major = least_release(previous, root, repo)
    if major:
        lines.append(f"Breaking changes in {', '.join(major)}: the release notes must say so.")
    if current.endswith(DEV):
        if previous != f"v{last_release(current)}":
            return False, lines + [f"The suite is {current}, but the newest release tag here is {previous}: fetch the "
                                   f"tags (git fetch --tags), or tag v{last_release(current)}."]
        return True, lines + [f"The suite is {current}, between releases. The next release is {least} or higher."]
    if version_key(current) < version_key(least):
        return False, lines + [f"The suite's version is {current}, and this release must be {least} or higher: set it "
                               f"with dev/bump.py --release {least} in a pull request, then tag that commit."]
    return True, lines + [f"The suite is {current}, high enough (at least {least})."]


def _tool_head(n: str, old, new: str, previous: str | None) -> str:
    """A tool's heading in the notes: a new tool's, a changed tool's (old → new), or one with no earlier
    release to compare with."""
    if previous and old is None:
        return f"### {n} {new} (new)"
    if previous:
        return f"### {n} {old} → {new}"
    return f"### {n} {new}"


def _tool_notes(new: str, picked: list) -> list[str]:
    """A tool's changelog sections as lines of the notes, each version named when there are several."""
    lines = [] if picked else [f"(No changelog section for {new}.)", ""]
    for v, text in picked:
        if len(picked) > 1:
            lines += [f"**{v}**", ""]
        lines += [text or "(no notes)", ""]
    return lines


def highlights(version: str, root: Path = TOOLS) -> str:
    """What the suite's own changelog says about a release; "" when it has no section for it."""
    f = root / "CHANGELOG.md"
    return dict(sections(f.read_text(encoding="utf-8"))).get(version, "") if f.is_file() else ""


def notes(previous: str | None, root: Path = TOOLS, repo: Path = REPO) -> str:
    """The release's text in Markdown: what's new, and each tool's version with a link to its changelog."""
    current = suite_version(root) or ""
    at = "main" if not current or current.endswith(DEV) else f"v{current}"
    rel = root.relative_to(repo).as_posix()
    out = ["## What's new", "", highlights(current, root) or NO_HIGHLIGHTS, "",
           "## Versions", "", "Each tool has a version and a changelog of its own. astrogui is the AstroProc window, "
           "and astrocore the code the tools share. Every change in this release is in the `-changes.md` file below.",
           "", f"| Tool | {previous or 'Before'} | This release |", "|---|---|---|"]
    for n, (old, new) in versions(previous, root, repo).items():
        was = "new" if previous and old is None else old or ""
        now = f"{new} (unchanged)" if old == new else f"[{new}]({SITE}/blob/{at}/{rel}/{n}/CHANGELOG.md)"
        out.append(f"| {n} | {was} | {now} |")
    return "\n".join(out) + "\n"


def fits(text: str) -> bool:
    return len(text) <= BODY_MAX


def add_pulls(body: str, generated: str) -> tuple[str, str]:
    """GitHub's generated notes (the merged pull requests, the new contributors, a link comparing the tags) put
    below `body`, the pull requests folded. (the new body, and the pull requests when they didn't fit)"""
    lines = generated.replace("\r\n", "\n").strip().splitlines()
    pulls = [ln for ln in lines if re.match(r"\* .+ by @\S+ in https://\S+/pull/\d+\s*$", ln)]
    rest = [ln for ln in lines if ln not in set(pulls) and not re.match(r"## What.s Changed", ln)]
    tail = "\n".join(rest).strip()
    base = body.rstrip() + "\n"
    end = f"\n{tail}\n" if tail else ""
    if not pulls:
        return base + end, ""
    folded = (f"\n<details>\n<summary>Merged pull requests ({len(pulls)})</summary>\n\n" + "\n".join(pulls)
              + "\n\n</details>\n")
    if fits(base + folded + end):
        return base + folded + end, ""
    return (base + f"\nThe {len(pulls)} merged pull requests are listed in the `-changes.md` file below.\n" + end,
            "\n".join(pulls))


def all_changes(previous: str | None, root: Path = TOOLS, repo: Path = REPO) -> str:
    """Every tool's changelog sections since the previous release, in Markdown."""
    out = ["## What changed" + (f" since {previous}" if previous else ""), "",
           "Each tool has a version of its own; its full history is in its CHANGELOG.md. astrogui is the AstroProc "
           "window.", ""]
    unchanged = []
    for n, (old, new) in versions(previous, root, repo).items():
        if previous and old == new:
            unchanged.append(f"{n} {new}")
            continue
        log = (root / n / "CHANGELOG.md").read_text(encoding="utf-8")
        out += [_tool_head(n, old, new, previous), ""] + _tool_notes(new, changes(log, old if previous else None, new))
    if unchanged:
        out += ["Unchanged: " + ", ".join(unchanged) + "."]
    return "\n".join(out).rstrip() + "\n"


def _add_pulls_to(notes_file: Path, generated: Path, changes: str) -> int:
    """add_pulls on files: a list that didn't fit goes to the end of the `changes` file."""
    body, left = add_pulls(notes_file.read_text(encoding="utf-8"), generated.read_text(encoding="utf-8"))
    notes_file.write_text(body, encoding="utf-8", newline="\n")
    if left and changes:
        with open(changes, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(f"\n## Merged pull requests\n\n{left}\n")
    print(f"pull requests added to {changes if left and changes else notes_file}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="What changed in a suite release, from the changelogs.")
    ap.add_argument("--previous", default="", help="the previous release's tag (default: the newest v* tag before this)")
    ap.add_argument("--output", default="", help="write to this file instead of the screen")
    ap.add_argument("--changes", default="", help="also write every tool's changes since then to this file")
    ap.add_argument("--add-pulls", default="", metavar="FILE",
                    help="put GitHub's generated notes (this file) into the --output file, already written")
    ap.add_argument("--fits", default="", metavar="FILE", help="is this text short enough for a GitHub release?")
    ap.add_argument("--check", action="store_true",
                    help="check that the suite's version is high enough for this release (exit 1 if not)")
    ap.add_argument("--tag", default="", help="with --check: the tag being released, which must name that version")
    ap.add_argument("--suite-version", action="store_true", help="print the suite's version and nothing else")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")      # a Windows console or pipe without "→" shows "?" instead
    current = suite_version()
    if args.suite_version:
        print(current or "")
        return 0 if current else 1
    if args.fits:
        n = len(Path(args.fits).read_text(encoding="utf-8"))
        ok = n <= BODY_MAX
        print(f"The release text has {n:,} characters: " + ("fine." if ok else f"over the {BODY_MAX:,} that fit in a "
              f"GitHub release. Shorten this release's section of _tools/CHANGELOG.md."))
        return 0 if ok else 1
    if args.add_pulls:
        if not args.output:
            ap.error("--add-pulls needs --output, the notes to add to")
        return _add_pulls_to(Path(args.output), Path(args.add_pulls), args.changes)
    previous = args.previous or previous_tag(current or "0")
    if args.check:
        ok, lines = check(previous, tag=args.tag)
        print(f"Since {previous}:" if previous else "", *lines, sep="\n")
        return 0 if ok else 1
    text = notes(previous)
    if args.changes:
        Path(args.changes).write_text(all_changes(previous), encoding="utf-8", newline="\n")
        print(f"every change since {previous or '(no earlier release)'}: {args.changes}")
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8", newline="\n")
        print(f"release notes since {previous or '(no earlier release)'}: {args.output}")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
