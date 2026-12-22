#!/usr/bin/env python3
"""Each tool's lock file (requirements.lock), so every .venv can be rebuilt with the same versions (#240).

    python dev/locks.py                  # bring each lock file up to date with its requirements.txt
    python dev/locks.py --upgrade        # also move every pinned package to its newest allowed version
    python dev/locks.py --check          # exit 1 when a lock file is missing or out of date (CI runs this)
    python dev/locks.py --only planetproc

A lock file pins every package a tool's requirements.txt needs, and what those need, to one version. It is
written by `uv pip compile --universal`, so one file holds the versions for every system and every Python
from 3.10 up. Setup (`setup_all.py`) and AstroProc's own Set up environment install from it when it is
there, and from requirements.txt when it isn't. CI's tests still install from requirements.txt, so a new
release of a package that breaks a tool shows there before anyone's lock file moves to it.

Bringing a lock file up to date keeps the versions it already has wherever requirements.txt still allows
them; only `--upgrade` moves them. astrocore has no lock file: it has no .venv of its own, and the tools
built on it list its packages in their own requirements.txt.

Needs uv (`python -m pip install uv`) and the internet, to read the package index.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent.parent
LOCK = "requirements.lock"
SKIP = {"astrocore"}            # no .venv of its own (setup_all.py's SKIP)
OLDEST_PYTHON = "3.10"          # every tool's requires-python
COMMAND = "python dev/locks.py"


def tool_folders(only: set[str] | None = None) -> list[Path]:
    """The tools with a requirements.txt that get a lock file, in name order."""
    return [d for d in sorted(TOOLS_DIR.iterdir())
            if d.is_dir() and d.name not in SKIP and (d / "requirements.txt").is_file()
            and (not only or d.name in only)]


def find_uv() -> list[str] | None:
    """uv on the PATH, or as a module of this Python."""
    exe = shutil.which("uv")
    if exe:
        return [exe]
    try:
        import uv  # noqa: F401
    except ImportError:
        return None
    return [sys.executable, "-m", "uv"]


def compile_argv(uv: list[str], out: Path, upgrade: bool = False) -> list[str]:
    """The uv command that writes a lock file at `out` from the requirements.txt in the current folder."""
    argv = [*uv, "pip", "compile", "requirements.txt", "--universal", "--python-version", OLDEST_PYTHON,
            "--output-file", str(out), "--custom-compile-command", COMMAND, "--quiet", "--no-progress"]
    if upgrade:
        argv.append("--upgrade")
    return argv


def body(text: str) -> str:
    """A lock file without its comment lines, which name the command and the packages that asked for each."""
    return "\n".join(ln.rstrip() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#"))


def lock_tool(uv: list[str], folder: Path, upgrade: bool = False) -> bool:
    """Write the tool's lock file. False (with uv's message shown) when uv failed."""
    r = subprocess.run(compile_argv(uv, folder / LOCK, upgrade), cwd=folder)
    return r.returncode == 0


def check_tool(uv: list[str], folder: Path) -> str | None:
    """What is wrong with the tool's lock file, or None when it is up to date."""
    lock = folder / LOCK
    if not lock.is_file():
        return f"{folder.name}: no {LOCK}"
    with tempfile.TemporaryDirectory() as tmp:
        fresh = Path(tmp) / LOCK
        shutil.copyfile(lock, fresh)            # its versions are kept wherever they still fit
        r = subprocess.run(compile_argv(uv, fresh), cwd=folder, capture_output=True, text=True)
        if r.returncode != 0:
            return f"{folder.name}: uv could not resolve requirements.txt\n{r.stderr.strip()}"
        old, new = body(lock.read_text(encoding="utf-8")), body(fresh.read_text(encoding="utf-8"))
    if old != new:
        return f"{folder.name}: {LOCK} is out of date with requirements.txt"
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Each tool's requirements.lock, from its requirements.txt.")
    ap.add_argument("--check", action="store_true", help="only report lock files that are missing or out of date")
    ap.add_argument("--upgrade", action="store_true", help="move every package to its newest allowed version")
    ap.add_argument("--only", action="append", default=[], metavar="TOOL", help="only this tool (repeatable)")
    args = ap.parse_args(argv)
    uv = find_uv()
    if uv is None:
        print("uv wasn't found: python -m pip install uv")
        return 2
    folders = tool_folders(set(args.only))
    if args.check:
        problems = [p for p in (check_tool(uv, f) for f in folders) if p]
        for p in problems:
            print(p)
        if problems:
            print(f"Run `{COMMAND}` in _tools and commit the lock files.")
            return 1
        print(f"lock files: ok ({len(folders)})")
        return 0
    failed = [f.name for f in folders if not lock_tool(uv, f, args.upgrade)]
    if failed:
        print("uv failed for: " + ", ".join(failed))
        return 1
    print(f"lock files written: {', '.join(f.name for f in folders)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
