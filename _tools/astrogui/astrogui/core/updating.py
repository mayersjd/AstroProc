"""Which kind of copy of AstroProc this is, and whether it can update itself (#1280). No Qt, and it changes nothing.

  CLONE     a git clone of this repository, on main, with nothing edited: `git pull --ff-only`, then setup
  RELEASE   a release's download: it carries a list of its own files (`_tools/release.json`, written when the
            release is packed), so an update can tell them from yours
  BY_HAND   anything else: a clone in another state, a source ZIP, a download from before 1.7.0. `why` says what stands
            in the way, and `todo` what to do

`look(tools_dir)` tells. Only the RELEASE list says which files belong to a download: the AstroProc folder can also be
the photo library, so a file that isn't on it is never AstroProc's to touch.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from .paths import CREATE_NO_WINDOW, outside_env
from .suite import version as suite_version

CLONE, RELEASE, BY_HAND = "clone", "release", "by hand"
REPO = "mayersjd/astroproc"
MANIFEST = "release.json"               # in _tools
FORMAT = 1
CACHE = "__pycache__"
PROGRAMS = {"windows": "AstroProc.exe", "macos": "AstroProc.app", "linux": "AstroProc"}
GIT_TIMEOUT_S = 30.0
# yours, whatever a list says: never replaced, moved or deleted by an update (paths under the AstroProc folder)
YOURS = ("_tools/astro_gear.json", "_tools/astro_site.json", "_tools/astro_presets.json", "_tools/*/*_settings.json",
         "_tools/_backup/*", "_tools/_update/*", "_tools/*/.venv/*", "_processed/*", "Results/*", ".git/*")


@dataclass(frozen=True)
class Copy:
    kind: str
    root: Path                          # the AstroProc folder: the one that holds _tools
    version: str                        # the suite's; "" when it isn't known
    why: str = ""                       # BY_HAND: what stands in the way, in a sentence
    todo: str = ""                      # ... and what to do about it
    release: Manifest | None = None     # RELEASE: the list of its files

    @property
    def can(self) -> bool:
        return self.kind != BY_HAND


# ------------------------------------------------------------------------------------ a download's list of files
@dataclass(frozen=True)
class Manifest:
    version: str
    system: str                         # windows, macos or linux
    files: dict[str, str] = field(default_factory=dict)      # path under the AstroProc folder, with "/": SHA-256

    @property
    def program(self) -> str:
        return PROGRAMS[self.system]


def this_system(platform: str | None = None) -> str:
    p = platform or sys.platform
    return "windows" if p.startswith("win") else "macos" if p == "darwin" else "linux"


def is_yours(rel: str) -> bool:
    """Whether a path is one of the files that an update leaves alone, whatever the lists say. Case doesn't count: on
    Windows and macOS it doesn't tell files apart."""
    return any(fnmatch.fnmatchcase(rel.lower(), p.lower()) for p in YOURS)


def safe_path(rel: str) -> bool:
    """A path that stays inside the folder on every system: relative, forward slashes, no "..", no drive, and no name
    that Windows can't have."""
    if not rel or "\\" in rel or ":" in rel or "\0" in rel or rel.startswith("/"):
        return False
    parts = rel.split("/")
    return all(p not in ("", ".", "..") and p == p.rstrip(". ") for p in parts)


def read_manifest(text: str) -> Manifest | None:
    """The list of a release's files; None when it can't be read, or names a path that no release has."""
    try:
        d = json.loads(text)
        files = d["files"]
        if d["format"] != FORMAT or d["system"] not in PROGRAMS or not isinstance(files, dict) or not files:
            return None
        if not re.fullmatch(r"\d+\.\d+\.\d+(\+dev)?", d["version"]):
            return None
        if not all(isinstance(h, str) and re.fullmatch(r"[0-9a-f]{64}", h) and safe_path(p) and not is_yours(p)
                   and CACHE not in p.split("/")
                   for p, h in files.items()):
            return None
        return Manifest(d["version"], d["system"], dict(files))
    except (ValueError, KeyError, TypeError):
        return None


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def list_files(root: Path, version: str, system: str) -> dict:
    """The list for a release's folder, just put together: every file but the program, the list itself and what Python
    keeps for itself (__pycache__)."""
    program = PROGRAMS[system]
    files = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        parts = PurePosixPath(rel).parts
        if p.is_file() and parts[0] != program and rel != f"_tools/{MANIFEST}" and CACHE not in parts:
            files[rel] = sha256(p)
    return {"format": FORMAT, "version": version, "system": system, "files": files}


def edited(root: Path, m: Manifest) -> list[str]:
    """The release's files that aren't as they came: changed since (an update keeps your version aside). A missing one
    isn't edited."""
    out = []
    for rel, want in m.files.items():
        p = root / rel
        try:
            if p.is_file() and sha256(p) != want:
                out.append(rel)
        except OSError:
            out.append(rel)
    return out


# ------------------------------------------------------------------------------------ a clone
def git_run(args: list[str], root: Path, timeout: float = GIT_TIMEOUT_S) -> tuple[int, str]:
    """(exit code, output) of a git command that never asks for anything; (-1, why) when it can't run."""
    exe = shutil.which("git")
    if not exe:
        return -1, "no git"
    env = {**outside_env(), "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "LC_ALL": "C", "GIT_OPTIONAL_LOCKS": "0"}
    try:
        r = subprocess.run([exe, *args], cwd=root, env=env, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, creationflags=CREATE_NO_WINDOW, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        return -1, type(e).__name__
    return r.returncode, r.stdout.rstrip("\n") if r.returncode == 0 else (r.stderr or r.stdout).strip()


def follows_this_repository(url: str) -> bool:
    """Whether a remote's address is this repository on GitHub, over HTTPS or SSH."""
    m = re.fullmatch(r"(?:https://(?:[^/@]+@)?github\.com/|(?:ssh://)?git@github\.com[:/])([^/]+/[^/]+?)(?:\.git)?/?",
                     url.strip(), re.IGNORECASE)
    return bool(m) and m[1].lower() == REPO


def _in_the_way(root: Path, git) -> tuple[str, str]:
    """(what keeps a clone from being updated, what to do), or ("", "") when nothing does."""
    code, top = git(["rev-parse", "--show-toplevel"], root)
    if (code, top) == (-1, "no git"):
        return ("This copy is a git clone, and Git wasn't found on this computer.",
                "Install Git, or update with the program you cloned it with, then run setup.")
    if code or not _same_folder(Path(top), root):
        return ("Git can't read this copy" + (f": {top.splitlines()[0]}" if code and top else "."),
                "Run git status in the AstroProc folder to see what it says.")
    code, url = git(["remote", "get-url", "origin"], root)
    if code or not follows_this_repository(url):
        return ("This clone doesn't follow mayersjd/AstroProc (it may be a fork).",
                "Bring in the new version from its own repository, then run setup.")
    code, branch = git(["symbolic-ref", "--short", "-q", "HEAD"], root)
    if code or branch != "main":
        return (f"This clone is on the branch {branch}, not on main." if not code else "This clone isn't on a branch.",
                "Switch to main (git switch main), then try again.")
    code, changed = git(["status", "--porcelain", "--untracked-files=no"], root)
    if code or changed:
        names = [ln[3:] for ln in changed.splitlines()] if not code else []
        some = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
        return (f"Files of this clone were changed: {some}." if names else "Git can't tell whether files were changed.",
                "Commit, stash or undo the changes, then try again.")
    code, ahead = git(["rev-list", "--count", "refs/remotes/origin/main..HEAD"], root)
    if not code and ahead != "0":
        return ("This clone has commits of its own on main.", "Merge or rebase it yourself (git pull), then run setup.")
    return "", ""


def head(root: Path, git=git_run) -> str:
    """The commit a clone is at; "" when git can't tell."""
    code, out = git(["rev-parse", "HEAD"], root)
    return out if not code else ""


def window_changed(root: Path, before: str, git=git_run) -> bool:
    """Whether AstroProc's own window changed since the commit `before`: then its program has to be built again, which
    needs it closed. True when git can't tell."""
    if not before:
        return True
    code, out = git(["diff", "--name-only", before, "HEAD", "--", "_tools/astrogui"], root)
    return bool(code or [f for f in out.splitlines() if not f.endswith(".md")])


def our_pids(frozen: bool, platform: str | None = None) -> list[int]:
    """The processes to wait for until this program can be replaced: this one, and in the one-file program on Windows
    and Linux the one that unpacked it and started it, which keeps the file open."""
    onefile = frozen and this_system(platform) != "macos"
    return [os.getpid(), *([os.getppid()] if onefile else [])]


def terminal_command(argv: list[str], cwd: Path, folder: Path, platform: str | None = None) -> tuple[list[str], dict] | None:
    """How to run a command in a terminal window of its own: (argv, Popen's keywords), or None where no terminal is sure
    to be there (Linux). On macOS, Terminal runs a small script, written into `folder`."""
    system = this_system(platform)
    if system == "windows":
        return argv, {"cwd": str(cwd), "creationflags": 0x00000010}                     # CREATE_NEW_CONSOLE
    if system == "macos":
        script = folder / "finish-update.command"
        script.write_text(f"#!/bin/sh\ncd {shlex.quote(str(cwd))} || exit 2\nexec {shlex.join(argv)}\n", encoding="utf-8")
        script.chmod(0o755)
        return ["open", "-a", "Terminal", str(script)], {"cwd": str(cwd)}
    return None


def _same_folder(a: Path, b: Path) -> bool:
    try:
        return a.samefile(b)
    except OSError:
        return False


# ------------------------------------------------------------------------------------ the answer
def look(tools_dir: Path | str, git=git_run, system: str | None = None, runs: Path | None = None) -> Copy:
    """What kind of copy the one with this tools folder is, and what stands in the way of updating it. Reads only; run
    it off the window's thread (git, and a download's files). runs: the program that is running, which has to be the
    download's own (not checked when None)."""
    tools = Path(tools_dir)
    root, version = tools.parent, suite_version(tools)

    def by_hand(why: str, todo: str) -> Copy:
        return Copy(BY_HAND, root, version, why, todo)
    if (root / ".git").exists():
        why, todo = _in_the_way(root, git)
        return by_hand(why, todo) if why else Copy(CLONE, root, version)
    guide = "Download the new version and copy your files over, as the install guide says under Updating."
    listed = tools / MANIFEST
    if not listed.is_file():
        return by_hand("This copy wasn't made by a release's download or by git clone, so AstroProc can't tell its own "
                       "files from yours.", guide)
    try:
        m = read_manifest(listed.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        m = None
    if m is None:
        return by_hand("The list of this download's files (_tools/release.json) can't be read.", guide)
    if m.version != version:
        return by_hand(f"This copy says that it is {version or 'no known version'}, but its list of files is for {m.version}.",
                       guide)
    if m.system != (system or this_system()):
        return by_hand(f"This is the {m.system} download, on another system.", guide)
    if not (root / m.program).exists():
        return by_hand(f"{m.program} isn't in the AstroProc folder any more.", guide)
    if runs is not None and (root / m.program) not in (runs, *runs.parents) and not any(
            _same_folder(p, root / m.program) for p in (runs, *runs.parents)):
        return by_hand("The AstroProc that is running isn't the one in this copy's folder.",
                       f"Start {m.program} in the AstroProc folder, then try again.")
    return Copy(RELEASE, root, version, release=m)
