#!/usr/bin/env python3
"""Set tool versions from changelog fragments just before a pull request merges, and the suite's at a release.

A pull request doesn't edit a tool's `__version__` or `CHANGELOG.md` by hand. For each tool it changes it adds
a fragment, `_tools/<tool>/changes/<name>.<level>.md`:

    <name>   anything that keeps it apart from other pull requests' fragments: the issue number is best (`15`)
    <level>  patch, minor or major (CONTRIBUTING.md, *Version numbers*)
    text     the CHANGELOG entry: what a user will notice, with its labels (CONTRIBUTING.md, *Labels*):
             **Results change:** and which ones, or "Results are unchanged." (not for astrogui, which makes none);
             **Breaking change:** and what to do about it, for a major one and only then

Just before merging, the maintainer runs this on the pull request's branch, brought up to date with `main`:

    python dev/bump.py --check        # what it would do, changing nothing
    python dev/bump.py                # raise each tool's version, move its fragments into CHANGELOG.md
    python dev/bump.py --verify       # (CI) fragments well formed; no tool code changed without a fragment or a
                                      # raised version; a raised version has its CHANGELOG section

A tool's new version is its version now raised by the largest level among its fragments. A tool still at 0.x
raises its minor number for a major or minor fragment and its patch number for a patch one (CONTRIBUTING.md).
The fragments become one section, `## <new version>`, at the top of CHANGELOG.md, in the order of their
names (numbers in numeric order), and are deleted. The last line printed is the tools and versions, for the
squash commit's title.

The suite has a version of its own, in _tools/VERSION (CONTRIBUTING.md, *Version numbers*). It is raised only at
a release, in a pull request of its own:

    python dev/bump.py --release          # the lowest version the release may have (1.5.0 after 1.4.0 when a tool
                                          # had a minor step or more, 1.4.1 when all had patches)
    python dev/bump.py --release 2.0.0    # this one; refused when it is too low

It also starts the release's section in _tools/CHANGELOG.md, with a line to replace by what the release brings, and
one each for the tools with breaking changes and those whose results change, by the labels: the release notes begin
with it, and --verify fails until it is written and names every tool with breaking changes.

The first plain run after a release that raises a tool's version turns 1.5.0 into 1.5.0+dev: that release plus
later changes.

--verify compares the branch with where it leaves `main` (`--base`, default origin/main): a tool whose package
code (`_tools/<tool>/<tool>/`) changed needs a fragment, or a version raised above the base's with a CHANGELOG
section of that version at the top. It also fails on a version that went down or stayed the same while its
CHANGELOG got a new section, on a badly named fragment, and on a suite version that went down, is too low for
its release, still has fragments waiting, or doesn't say +dev once a tool has moved past the release. Exit 0 when all is well, 1 with one line per problem.

Only the standard library and git are used.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from release_notes import (BREAKS_RE, CHANGES_RE, DEV, GUI, HEADING_RE, REPO, SUITE_FILE, SUITE_RE,  # noqa: E402
                           TOOLS, VERSION_RE, check, highlights, labelled, last_release, least_release, previous_tag,
                           raise_version, read_suite, sections, suite_version, tools, version_key, version_of,
                           versions)

LEVELS = ("patch", "minor", "major")
FRAGMENT_RE = re.compile(r"^(?P<name>[\w-]+(?:\.[\w-]+)*?)\.(?P<level>patch|minor|major)\.md$")
CHANGES = "changes"
UNCHANGED_RE = re.compile(r"\bresults\s+are\s+unchanged\b", re.I)


def _name_key(path: Path) -> tuple:
    name = FRAGMENT_RE.match(path.name).group("name")
    return (0, int(name), "") if name.isdigit() else (1, 0, name)


def label_problems(tool: str, level: str, text: str) -> list[str]:
    """What a fragment's text leaves out: whether results change, and what breaks (CONTRIBUTING.md, *Labels*)."""
    out = []
    if tool != GUI and not CHANGES_RE.search(text) and not UNCHANGED_RE.search(text):
        out.append('doesn\'t say whether results change: add "**Results change:** (which ones, and the stage to run '
                   'again from)" or "Results are unchanged."')
    breaks = bool(BREAKS_RE.search(text))
    if level == "major" and not breaks:
        out.append('is major, so it needs "**Breaking change:** (what stops working, and what to do)"')
    if breaks and level != "major":
        out.append(f"has a breaking change, so its level is major, not {level}")
    return out


def fragments(tool: str, root: Path = TOOLS) -> tuple[list[tuple[Path, str]], list[str]]:
    """A tool's fragments as (path, level), in order, and the problems with any file in its changes folder."""
    folder = root / tool / CHANGES
    good, bad = [], []
    if not folder.is_dir():
        return good, bad
    for f in sorted(folder.iterdir()):
        if f.name.startswith("."):
            continue
        m = FRAGMENT_RE.match(f.name)
        if not f.is_file() or not m:
            bad.append(f"{tool}: {CHANGES}/{f.name} is not <name>.<patch|minor|major>.md")
        elif not f.read_text(encoding="utf-8").strip():
            bad.append(f"{tool}: {CHANGES}/{f.name} is empty: write the CHANGELOG entry in it")
        else:
            missing = label_problems(tool, m.group("level"), f.read_text(encoding="utf-8"))
            bad += [f"{tool}: {CHANGES}/{f.name} {p}" for p in missing]
            good.append((f, m.group("level")))
    good.sort(key=lambda fl: _name_key(fl[0]))
    return good, bad


def entry(text: str) -> str:
    """A fragment's text as a CHANGELOG bullet (it may already be one, or several)."""
    text = text.strip()
    return text if text.startswith("- ") else "- " + text


def add_section(changelog: str, version: str, entries: list[str]) -> str:
    """CHANGELOG.md with a new `## version` section above its newest one (after any lines before it)."""
    lines = changelog.splitlines(keepends=True)
    at = next((i for i, line in enumerate(lines) if HEADING_RE.match(line)), len(lines))
    block = f"## {version}\n\n" + "\n".join(entries) + "\n\n"
    head = "".join(lines[:at])
    if head and not head.endswith("\n\n"):
        head = head.rstrip("\n") + "\n\n"
    return head + block + "".join(lines[at:])


def plan(root: Path = TOOLS) -> tuple[dict[str, dict], list[str]]:
    """What a bump would do: {tool: {old, new, level, fragments}}, and the problems found."""
    out, problems = {}, []
    for tool in tools(root):
        frags, bad = fragments(tool, root)
        problems += bad
        if not frags:
            continue
        init = root / tool / tool / "__init__.py"
        old = version_of(init.read_text(encoding="utf-8"))
        if not old:
            problems.append(f"{tool}: no __version__ in {init.relative_to(root)}")
            continue
        level = max((lv for _, lv in frags), key=LEVELS.index)
        out[tool] = {"old": old, "new": raise_version(old, level), "level": level, "fragments": frags}
    return out, problems


def apply(steps: dict[str, dict], root: Path = TOOLS) -> None:
    for tool, s in steps.items():
        init = root / tool / tool / "__init__.py"
        text = init.read_text(encoding="utf-8")
        init.write_text(VERSION_RE.sub(f'__version__ = "{s["new"]}"', text, count=1), encoding="utf-8")
        log = root / tool / "CHANGELOG.md"
        entries = [entry(f.read_text(encoding="utf-8")) for f, _ in s["fragments"]]
        log.write_text(add_section(log.read_text(encoding="utf-8"), s["new"], entries), encoding="utf-8")
        for f, _ in s["fragments"]:
            f.unlink()
        folder = root / tool / CHANGES
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()


def write_suite(version: str, root: Path = TOOLS) -> None:
    (root / SUITE_FILE).write_text(version + "\n", encoding="utf-8", newline="\n")


def mark_dev(root: Path = TOOLS) -> str | None:
    """After a release, say that the suite has moved on: 1.5.0 becomes 1.5.0+dev. The new version, or None when
    it already said so."""
    v = suite_version(root)
    if not v or v.endswith(DEV):
        return None
    write_suite(v + DEV, root)
    return v + DEV


def past_release(root: Path = TOOLS, repo: Path = REPO) -> bool:
    """Has any tool's version changed since the release VERSION names (when that release is tagged)? True for a
    branch bumped before a release and merged after it."""
    v = suite_version(root)
    if not v or v.endswith(DEV) or _git("rev-parse", "-q", "--verify", f"v{v}^{{commit}}", repo=repo) is None:
        return False
    return any(old != new for old, new in versions(f"v{v}", root, repo).values())


TO_WRITE = "(Write here what this release brings, for the people who use AstroProc: a few short points.)"
SAY_BREAKS = "(say what breaks and what to do)"
SAY_RESULTS = "(say which pictures, and whether to run again)"


def start_section(version: str, previous: str, major: list[str], results: list[str], root: Path = TOOLS) -> None:
    """The release's section at the top of the suite's changelog, to be written. One already there for this
    release (a second --release, perhaps with another number) is kept, under the new number."""
    log = root / "CHANGELOG.md"
    text = log.read_text(encoding="utf-8") if log.is_file() else "# Releases\n"
    top = next((v for v, _ in sections(text)), None)
    if top and version_key(top) > version_key(previous[1:]):
        text = re.sub(rf"^## +{re.escape(top)}", f"## {version}", text, count=1, flags=re.M)
    else:
        entries = [f"- {TO_WRITE}"] + [f"- **Breaking change** in {t}: {SAY_BREAKS}" for t in major]
        if results:
            entries.append(f"- **Results change** in {', '.join(results)}: {SAY_RESULTS}")
        text = add_section(text, version, entries)
    log.write_text(text, encoding="utf-8", newline="\n")


def section_problems(version: str, major: list[str], root: Path = TOOLS) -> list[str]:
    """What is missing from a release's section of the suite's changelog."""
    text = highlights(version, root)
    where = f"_tools/CHANGELOG.md, {version}:"
    if not text:
        return [f"{where} no section says what the release brings (dev/bump.py --release {version} starts one)"]
    if any(blank in text for blank in (TO_WRITE, SAY_BREAKS, SAY_RESULTS)):
        return [f"{where} a line is still to be written"]
    return [f"{where} {t} has breaking changes, and the section doesn't name it" for t in major if t not in text]


def release(wanted: str = "", root: Path = TOOLS, repo: Path = REPO) -> tuple[str | None, list[str]]:
    """Set the suite's version for a release: `wanted`, or the lowest the changes since the last one allow.
    (the version set, or None when refused; the lines to print)"""
    current = suite_version(root)
    if not current:
        return None, check(None, root, repo)[1]
    waiting = [t for t in tools(root) if any(fragments(t, root))]
    if waiting:
        return None, [f"Changelog fragments are waiting in {', '.join(waiting)}: run dev/bump.py first."]
    previous = previous_tag(current, repo)
    if previous is None or (current.endswith(DEV) and previous != f"v{last_release(current)}"):
        return None, [f"The last release's tag, v{last_release(current)}, isn't here: fetch the tags "
                      f"(git fetch --tags)."]
    version = wanted.removeprefix("v") or least_release(previous, root, repo)[0]
    if not SUITE_RE.fullmatch(version) or version.endswith(DEV):
        return None, [f"{version} isn't a release version: write it as X.Y.Z."]
    ok, lines = check(previous, root, repo, current=version)
    if not ok:
        return None, lines
    write_suite(version, root)
    start_section(version, previous, least_release(previous, root, repo)[2],
                  labelled(CHANGES_RE, previous, root, repo), root)
    return version, lines + [f"Now write what the release brings in _tools/CHANGELOG.md, under {version}."]


def title(steps: dict[str, dict]) -> str:
    return ", ".join(f"{t} {s['new']}" for t, s in steps.items())


def _git(*args: str, repo: Path = REPO) -> str | None:
    r = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8")
    return r.stdout if r.returncode == 0 else None


def _suite_problems(base: str, raised: list[str], root: Path, repo: Path) -> list[str]:
    """What is wrong with the suite's version on this branch: `raised` are the tools whose version rose."""
    now = suite_version(root)
    if not now:
        return check(None, root, repo)[1]
    rel = root.relative_to(repo).as_posix()
    was = read_suite(_git("show", f"{base}:{rel}/{SUITE_FILE}", repo=repo))
    if was and version_key(now) < version_key(was):
        return [f"the suite's version {now} is below {base}'s {was}: bring the branch up to date and set it again"]
    if now.endswith(DEV):
        return []
    if now == was:
        return [f"{', '.join(raised)} moved past release {now}: _tools/{SUITE_FILE} must say {now}{DEV} "
                f"(dev/bump.py writes it)"] if raised else []
    # a release's pull request
    waiting = [t for t in tools(root) if fragments(t, root)[0]]
    if waiting:
        return [f"release {now}: changelog fragments are still waiting in {', '.join(waiting)}: run dev/bump.py, "
                f"then dev/bump.py --release {now}"]
    previous = previous_tag(now, repo)
    ok, lines = check(previous, root, repo)
    major = least_release(previous, root, repo)[2] if previous else []
    return ([] if ok else lines[-1:]) + section_problems(now, major, root)


def verify(base: str, root: Path = TOOLS, repo: Path = REPO) -> list[str]:
    """Problems on this branch against `base` (see the module's docstring); empty when all is well."""
    problems = plan(root)[1]
    fork = (_git("merge-base", base, "HEAD", repo=repo) or "").strip()
    if not fork:
        return problems + [f"can't find where this branch leaves {base}: fetch it (git fetch origin main)"]
    rel = root.relative_to(repo).as_posix()
    changed = (_git("diff", "--name-only", fork, "--", rel, repo=repo) or "").split()
    untracked = (_git("ls-files", "--others", "--exclude-standard", "--", rel, repo=repo) or "").split()
    changed = set(changed) | set(untracked)
    moved = []
    for tool in tools(root):
        frags, _ = fragments(tool, root)
        code = any(p.startswith(f"{rel}/{tool}/{tool}/") for p in changed)
        log_changed = f"{rel}/{tool}/CHANGELOG.md" in changed
        new = version_of((root / tool / tool / "__init__.py").read_text(encoding="utf-8"))
        old = version_of(_git("show", f"{base}:{rel}/{tool}/{tool}/__init__.py", repo=repo))
        raised = bool(old and new and version_key(new) > version_key(old))
        if new and old and version_key(new) < version_key(old):
            problems.append(f"{tool}: version {new} is below {base}'s {old}: bring the branch up to date and "
                            f"take the next version (dev/bump.py)")
            continue
        if raised:
            moved.append(tool)
            top = next((m.group(1) for line in (root / tool / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
                        if (m := HEADING_RE.match(line))), None)
            if top != new:
                problems.append(f"{tool}: version raised to {new}, but CHANGELOG.md's newest section is {top}")
            continue
        if code and not frags:
            problems.append(f"{tool}: its code changed but it has no fragment in {tool}/{CHANGES}/ and its version "
                            f"wasn't raised ({new}, as on {base}). Add {tool}/{CHANGES}/<issue>.<level>.md")
        elif log_changed and not frags:
            problems.append(f"{tool}: CHANGELOG.md changed but the version stayed {new}: write a fragment in "
                            f"{tool}/{CHANGES}/ instead, and leave the numbers to dev/bump.py")
    return problems + _suite_problems(base, moved, root, repo)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="say what would change, change nothing")
    g.add_argument("--verify", action="store_true", help="CI: fragments, versions and changelogs agree")
    g.add_argument("--release", nargs="?", const="", metavar="VERSION",
                   help="set the suite's version for a release (default: the lowest the changes allow)")
    ap.add_argument("--base", default="origin/main", help="what --verify compares with (default origin/main)")
    a = ap.parse_args(argv)
    if a.verify:
        problems = verify(a.base)
        for p in problems:
            print(f"ERROR: {p}")
        print("versions and fragments: " + ("ok" if not problems else f"{len(problems)} problem(s)"))
        return 1 if problems else 0
    if a.release is not None:
        version, lines = release(a.release)
        print(*lines, sep="\n")
        print(f"set: AstroProc {version}" if version else "nothing set")
        return 0 if version else 1
    steps, problems = plan()
    for p in problems:
        print(f"ERROR: {p}")
    if problems:
        return 1
    if not steps:
        print("no fragments: nothing to raise")
        if past_release() and not a.check:
            print(f"the suite is now {mark_dev()}: a tool has moved past the release")
        return 0
    for tool, s in steps.items():
        names = ", ".join(f.name for f, _ in s["fragments"])
        print(f"{tool}: {s['old']} -> {s['new']} ({s['level']}; {names})")
    if not a.check:
        apply(steps)
        if dev := mark_dev():
            print(f"the suite is now {dev}: {last_release(dev)} plus later changes")
    print(("would set: " if a.check else "set: ") + title(steps))
    return 0


if __name__ == "__main__":
    sys.exit(main())
