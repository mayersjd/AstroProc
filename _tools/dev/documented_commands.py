"""Runs each command that the docs give for a tool, as written, on a copy of the sample library: once with the library's
whole path and once with one relative to the tool's folder (the release audit, area 6).

    python dev/documented_commands.py --list                    # the commands it finds, without running them
    python dev/documented_commands.py                           # all of them; many minutes
    python dev/documented_commands.py --only planetproc,astroplan

Only the commands for this computer's system are run. Two things are put in their place: the docs' example library
(D:\\Astrophotography, /data/astro, D:\\Synth\\library) by the copy, and the Python by the tool's own (.venv, after the one-click
setup), or else by this one. The gear and the site are the sample's, never yours. A few commands ask an online service.

A command is right when it ends with exit code 0, or with 3 and prints the command that goes on, which is then run too; when
its results are inside the library; and when nothing new is in the tool's folder. Exit code 1 when one isn't.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import docs_audit as A

TOOLS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS_DIR / "sample_data"))

import run_samples  # noqa: E402

LIBRARIES = ("D:\\Synth\\library", "D:\\Astrophotography", "/data/astro")
PYTHON = r"(?:python3?|\.venv\\Scripts\\python\.exe|\.venv/bin/python)"
COMMAND = re.compile(rf"(?<![\w./\\]){PYTHON} -m (\w+) [^`\n]+")
GOES_ON = r'-m {tool} (run(?: --[a-z][\w-]*(?: "[^"]*"| [^\s"(-][^\s(]*)?)+)'
PAUSES = 5                                 # a run that still pauses after so many is taken for one that never ends


@dataclass(frozen=True)
class Command:
    doc: str
    line: int
    tool: str
    text: str                              # as the doc has it


def commands_in(text: str, doc: str, tools: Iterable[str], system: str = os.name) -> list[Command]:
    """The commands of a doc for a system: those in its code blocks and `spans` that run one of the tools. One that names
    the other system's Python (.venv\\Scripts, .venv/bin) is left out, unless the doc gives that system's alone."""
    windows, other = ".venv\\Scripts\\python.exe -m", ".venv/bin/python -m"
    skip = (other if system == "nt" else windows) if windows in text and other in text else None
    out, fenced = [], False
    for n, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        code = [line] if fenced else re.findall(r"`([^`]+)`", line)
        for c in code:
            m = COMMAND.search(c)
            if m and m.group(1) in tools and not (skip and m.group(0).startswith(skip)):
                out.append(Command(doc, n, m.group(1), m.group(0).strip()))
    return out


def split(text: str) -> list[str]:
    """A command's words, without their quotes. (shlex would take the \\ of a Windows path for an escape.)"""
    return [w.replace('"', "") for w in re.findall(r'(?:"[^"]*"|\S)+', text)]


def arguments(command: str, library: str) -> tuple[list[str], bool]:
    """What comes after `-m <tool>`, with `library` for the docs' example one, and whether the command names it."""
    text = command.split(" -m ", 1)[1].split(" ", 1)[1]
    named = any(x in text for x in LIBRARIES)
    words = split(text)
    for x in LIBRARIES:
        words = [w.replace(x, library) for w in words]
    return words, named


def files_in(folder: Path) -> set[str]:
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*")
            if p.is_file() and not {".venv", "__pycache__", ".pytest_cache"} & set(p.relative_to(folder).parts)} if folder.is_dir() else set()


def last(output: str) -> str:
    """The last lines of what a command printed, on one."""
    return " / ".join(x.strip() for x in output.strip().splitlines()[-4:]) or "nothing"


def try_command(c: Command, library: Path, relative: bool, tools_dir: Path = TOOLS_DIR) -> list[str]:
    """Run it; what went wrong, nothing when it did what the docs say."""
    cwd = tools_dir / c.tool
    args, named = arguments(c.text, os.path.relpath(library, cwd) if relative else str(library))
    env = dict(run_samples.sample_env(), PYTHONPATH=os.pathsep.join([str(cwd), str(tools_dir / "astrocore")]), PYTHONDONTWRITEBYTECODE="1")
    here, there = files_in(cwd), files_in(library)
    problems = []
    for _ in range(PAUSES):
        r = subprocess.run([A.tool_python(c.tool, tools_dir), "-m", c.tool, *args], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 3:
            break
        on = re.findall(GOES_ON.format(tool=c.tool), r.stdout)
        if not on:
            problems.append("it paused without the command that goes on")
            break
        args = split(on[-1])
    else:
        problems.append(f"it still pauses after {PAUSES} times")
    if r.returncode not in (0, 3):
        problems.append(f"exit code {r.returncode}: " + last(r.stdout))
    if named and not problems and files_in(library) == there:
        problems.append(f"nothing new is in the library. It said: {last(r.stdout)}")
    if new := sorted(files_in(cwd) - here):
        problems.append(f"it wrote in the tool's folder: {', '.join(new[:3])}{' ...' if len(new) > 3 else ''}")
    return problems


def try_tool(commands: list[Command], source: Path, tmp: Path) -> int:
    """Run one tool's commands on copies of the library of its own, and say how each went. How many went wrong."""
    wrong = 0
    for relative in (False, True):
        library = tmp / ("relative" if relative else "whole")
        shutil.copytree(source, library, ignore=shutil.ignore_patterns("_processed"))
        for c in commands:
            if relative and not arguments(c.text, "")[1]:
                continue                                           # it names no folder: once is enough
            problems = try_command(c, library, relative)
            wrong += bool(problems)
            print("\n".join([f"{'WRONG' if problems else 'ok   '}  {library.name:8}  {c.doc}:{c.line}: {c.text}",
                             *(f"         {p}" for p in problems)]), flush=True)
        shutil.rmtree(library, ignore_errors=True)
    return wrong


def documented(only: Iterable[str] | None = None, repo: Path = A.REPO, tools_dir: Path = TOOLS_DIR) -> list[Command]:
    tools = [t for t in run_samples.TOOLS if (tools_dir / t).is_dir() and (not only or t in only)]
    return [c for d in A._doc_pages(tools_dir, repo) for c in commands_in(d.read_text(encoding="utf-8"), d.relative_to(repo).as_posix(), tools)]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", metavar="TOOL,...", help="these tools' commands")
    ap.add_argument("--jobs", type=int, default=2, metavar="N", help="how many tools at once (default 2)")
    ap.add_argument("--list", action="store_true", help="list the commands, and run nothing")
    a = ap.parse_args(argv)
    only = a.only.split(",") if a.only else None
    if unknown := set(only or ()) - set(run_samples.TOOLS):
        ap.error(f"no such tool: {', '.join(sorted(unknown))}")
    commands = documented(only)
    if a.list:
        for c in commands:
            print(f"{c.doc}:{c.line}: {c.text}")
        return 0
    source = run_samples.library_folder()
    if code := run_samples.make_library(source, sorted({c.tool for c in commands})):
        return code
    elsewhere = Path(tempfile.gettempdir()).drive != TOOLS_DIR.drive           # Windows: no relative path to another drive
    with tempfile.TemporaryDirectory(prefix="documented_", ignore_cleanup_errors=True, dir=source.parent if elsewhere else None) as tmp:
        with ThreadPoolExecutor(max(1, a.jobs)) as pool:
            tools = sorted({c.tool for c in commands})
            wrong = sum(pool.map(lambda t: try_tool([c for c in commands if c.tool == t], source, Path(tmp) / t), tools))
    print(f"{wrong} went wrong." if wrong else "Every command did what the docs say.")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
