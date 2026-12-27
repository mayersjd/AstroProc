#!/usr/bin/env python3
"""Remove this copy of AstroProc from the computer (#1264), leaving your photos and results alone.

Normally you don't run this directly: double-click uninstall.bat in the Windows folder, or uninstall.command in the
macOS folder, or run ./Linux/uninstall.sh. They start this file with uv's Python (or another Python 3), which
sits outside the AstroProc folder, so the folder can go.

    uninstall_all.py              list what goes, with sizes, and ask once
    uninstall_all.py --dry-run    only list it; nothing changes
    uninstall_all.py --my-files   also delete your gear, site and finish-preset files, and the tools' settings
    uninstall_all.py --yes        don't ask (the list is still printed)

What it removes, only by name, and only what AstroProc made or ships:
  - in the AstroProc folder (the one above _tools): _tools, the setup folders' own scripts, the program
    (AstroProc.exe, AstroProc.app or AstroProc), the launcher setup writes, the Results link (as a link, first,
    never followed) and the files of the source (README.md, LICENSE, .git, ...). The folder itself goes only when
    nothing else is left in it.
  - the window's settings, profiles, queue and logs (%APPDATA%\\AstroProc or ~/.config/AstroProc, and the old
    AstroGUI folder beside it), unless they say they belong to another copy of AstroProc.
  - the desktop shortcut (Windows) or the application-menu entry and its icons (Linux), only when they start this
    copy.

What it never removes: your photos and results (_processed), the photo library chosen in AstroProc, anything at the
top of the AstroProc folder that isn't AstroProc's, and, unless you ask with --my-files, your gear, site and preset
files and the tools' own settings files. uv and the Python it downloaded stay too: other programs may use them, so
the end of the list says how to remove them.

Only the standard library is used.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

HERE = Path(__file__).resolve().parent          # the tools folder, _tools
ROOT = HERE.parent                              # the AstroProc folder
TOOLS_NAME = HERE.name
WINDOWS = os.name == "nt"

# the top of the AstroProc folder: what the repository holds (its .gitignore lists the same names) ...
SOURCE_NAMES = (".github", ".gitignore", "AGENTS.md", "CLAUDE.md", "CODE_OF_CONDUCT.md", "CONTRIBUTING.md",
                "DATA-CREDITS.md", "LICENSE", "README.md", "SECURITY.md", "zensical.toml")
# ... and what setup, git and the docs build add there
MADE_NAMES = (".git", "AstroProc.exe", "AstroProc.app", "AstroProc", "AstroProc.bat", "AstroProc.command",
              "AstroProc.sh", "THIRD-PARTY-LICENSES.txt", "_site")
RESULTS_LINK = "Results"                        # astrogui's core/resultslink.NAME
# each system's folder, and the scripts in it that are AstroProc's (#1275)
SETUP_FOLDERS = {"Windows": ("setup.bat", "uninstall.bat"), "macOS": ("setup.command", "uninstall.command"),
                 "Linux": ("setup.sh", "uninstall.sh")}
# your own files in _tools, kept unless --my-files: gear, site, presets, and the copies each save keeps (#29)
MY_FILES = ("astro_gear.json", "astro_site.json", "astro_presets.json", "_backup")
# files a system leaves in a folder by itself, which don't keep the folder
SYSTEM_JUNK = (".DS_Store", "Thumbs.db", "desktop.ini", ".directory")
PHOTOS = "_processed"


@dataclass
class Plan:
    remove: list[Path] = field(default_factory=list)     # in order; links first
    keep: list[tuple[Path, str]] = field(default_factory=list)
    folders: list[Path] = field(default_factory=list)    # removed only when empty, deepest first
    notes: list[str] = field(default_factory=list)


# ---- small helpers ---------------------------------------------------------------------------------
def is_link(p: Path) -> bool:
    """A symbolic link, or a Windows directory junction: removed as a link, never followed."""
    try:
        st = os.lstat(p)
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode) or getattr(st, "st_reparse_tag", 0) == 0xA0000003


def same_or_inside(p: Path, folder: Path) -> bool:
    try:
        a, b = os.path.normcase(os.path.abspath(p)), os.path.normcase(os.path.abspath(folder))
    except (OSError, ValueError):
        return False
    return a == b or a.startswith(b.rstrip(os.sep) + os.sep)


def size_of(p: Path) -> int:
    """Bytes in a file or a folder, links not followed."""
    if is_link(p) or not p.is_dir():
        try:
            return os.lstat(p).st_size
        except OSError:
            return 0
    total = 0
    for dirpath, dirs, files in os.walk(p):
        dirs[:] = [d for d in dirs if not is_link(Path(dirpath) / d)]
        for f in files:
            try:
                total += os.lstat(os.path.join(dirpath, f)).st_size
            except OSError:
                pass
    return total


def human(n: int) -> str:
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def data_dirs() -> list[Path]:
    """The window's own folder, and the one it had as AstroGUI (astrogui's core/paths)."""
    for var in ("ASTROPROC_HOME", "ASTROGUI_HOME"):
        if os.environ.get(var):
            return [Path(os.environ[var])]
    if WINDOWS and os.environ.get("APPDATA"):
        base = Path(os.environ["APPDATA"])
    else:
        base = Path.home() / ".config"
    return [base / "AstroProc", base / "AstroGUI"]


def read_settings(folder: Path) -> dict:
    try:
        data = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def protected(plan_root: Path, library: Path | None) -> Callable[[Path], str]:
    """A test for what must never go: the photo library chosen in AstroProc (and anything holding it), and any
    _processed folder outside the tools' own sample."""
    sample = plan_root / TOOLS_NAME / "sample_data"

    def check(p: Path) -> str:
        if library is not None and same_or_inside(library, p):       # removing p would remove the library
            return "your photo library"
        if p.name == PHOTOS and not same_or_inside(p, sample):
            return "your results"
        return ""
    return check


# ---- the plan --------------------------------------------------------------------------------------
def uncommitted(root: Path) -> list[str]:
    """In a clone, the files with changes that aren't committed (git status), named before anything goes."""
    if not (root / ".git").exists() or shutil.which("git") is None:
        return []
    try:
        out = subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return []
    return [line[3:] for line in out.stdout.splitlines() if line.strip()] if out.returncode == 0 else []


def _walk_tools(tools: Path, my_files: bool, plan: Plan, guard) -> None:
    """Everything in _tools goes but your own files (unless --my-files) and what the guard keeps."""
    tool_settings = set()
    for child in sorted(tools.iterdir()):
        if child.is_dir() and not is_link(child):
            own = child / f"{child.name}_settings.json"
            if own.is_file():
                tool_settings.add(own)
    for child in sorted(tools.iterdir()):
        why = guard(child)
        if why:
            plan.keep.append((child, why))
            continue
        if child.name in MY_FILES and not my_files:
            plan.keep.append((child, "your own file (gear, site or presets)"))
            continue
        if any(s.parent == child for s in tool_settings) and not my_files:
            for inner in sorted(child.iterdir()):
                if inner in tool_settings:
                    plan.keep.append((inner, "the tool's own settings, yours"))
                elif guard(inner):
                    plan.keep.append((inner, guard(inner)))
                else:
                    plan.remove.append(inner)
            plan.folders.append(child)
            continue
        plan.remove.append(child)
    plan.folders.append(tools)


def _plan_link(root: Path, plan: Plan) -> None:
    link = root / RESULTS_LINK
    if is_link(link):
        plan.remove.append(link)                       # first, as a link
    elif link.exists():
        plan.keep.append((link, "a real folder of yours named Results"))


def _plan_top(root: Path, plan: Plan, guard) -> None:
    """The suite's own files and folders at the top, and the setup folders' scripts."""
    for name in sorted(SOURCE_NAMES + MADE_NAMES, key=str.lower):
        p = root / name
        if not (p.exists() or is_link(p)):
            continue
        why = guard(p)
        if why:
            plan.keep.append((p, why))
        else:
            plan.remove.append(p)
    for system, scripts in SETUP_FOLDERS.items():
        folder = root / system
        if not folder.is_dir() or is_link(folder):
            continue
        for s in scripts:
            if (folder / s).is_file():
                plan.remove.append(folder / s)
        plan.folders.append(folder)


def _plan_others(root: Path, plan: Plan) -> None:
    others = [c for c in sorted(root.iterdir()) if c.name not in SYSTEM_JUNK
              and c not in plan.remove and c.name not in SETUP_FOLDERS and c.name != TOOLS_NAME
              and c.name != RESULTS_LINK] if root.is_dir() else []
    for c in others:
        plan.keep.append((c, "not AstroProc's"))


def _plan_homes(root: Path, plan: Plan, homes: list[Path]) -> None:
    for h in homes:
        if not h.is_dir():
            continue
        theirs = read_settings(h).get("tools_dir")
        if theirs and not same_or_inside(Path(theirs), root):
            plan.keep.append((h, f"AstroProc's settings, which another copy uses ({theirs})"))
        else:
            plan.remove.append(h)
            plan.notes.append(f"{h} holds the window's settings, which every copy of AstroProc on this computer "
                              "shares.")


def make_plan(root: Path = ROOT, my_files: bool = False, home_dirs: list[Path] | None = None,
              shortcuts: list[Path] | None = None) -> Plan:
    plan = Plan()
    root = Path(root)
    homes = data_dirs() if home_dirs is None else home_dirs
    settings = next((read_settings(h) for h in homes if (h / "settings.json").is_file()), {})
    library = Path(settings["library"]) if settings.get("library") else None
    guard = protected(root, library)

    _plan_link(root, plan)
    _plan_top(root, plan, guard)
    tools = root / TOOLS_NAME
    if tools.is_dir() and not is_link(tools):
        _walk_tools(tools, my_files, plan, guard)
    _plan_others(root, plan)
    plan.folders.append(root)

    _plan_homes(root, plan, homes)
    for s in (shortcuts if shortcuts is not None else find_shortcuts(root)):
        plan.remove.append(s)
    plan.notes.append("uv and the Python it downloaded stay, since other programs may use them. To remove them "
                      "too: uv python uninstall 3.13, then uv cache clean, then uv's own uninstall steps "
                      "(https://docs.astral.sh/uv/getting-started/installation/#uninstallation).")
    plan.folders.sort(key=lambda p: len(p.parts), reverse=True)
    return plan


# ---- shortcuts -------------------------------------------------------------------------------------
def starts_this_copy(target: str, root: Path) -> bool:
    return bool(target.strip()) and same_or_inside(Path(target.strip()), root)


def windows_shortcut_target(lnk: Path) -> str:
    script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
              f"(New-Object -ComObject WScript.Shell).CreateShortcut('{str(lnk).replace(chr(39), chr(39) * 2)}')"
              ".TargetPath")
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "ByPass", "-Command", script],
                              capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return ""
    return (done.stdout or b"").decode("utf-8", errors="replace").strip()


def linux_entry_starts(entry: Path, root: Path) -> bool:
    try:
        text = entry.read_text(encoding="utf-8")
    except OSError:
        return False
    for line in text.splitlines():
        if line.startswith("Path="):            # not quoted: the whole value, spaces and all
            if starts_this_copy(line[5:].strip(), root):
                return True
        elif line.startswith("Exec="):          # the program, quoted as setup writes it
            value = line[5:].strip()
            first = value[1:].split('"', 1)[0] if value.startswith('"') else value.split(" ", 1)[0]
            if starts_this_copy(first.replace("\\\\", "\\"), root):
                return True
    return False


def find_shortcuts(root: Path) -> list[Path]:
    """The shortcut that setup made, only when it starts this copy (another copy's stays)."""
    if WINDOWS:
        out = []
        for desktop in {Path.home() / "Desktop", Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"}:
            lnk = desktop / "AstroProc.lnk"
            if lnk.is_file() and starts_this_copy(windows_shortcut_target(lnk), root):
                out.append(lnk)
        return out
    if sys.platform == "darwin":
        return []
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    entry = base / "applications" / "astroproc.desktop"
    if not linux_entry_starts(entry, root):
        return []
    icons = sorted((base / "icons" / "hicolor").glob("*/apps/astroproc.*"))
    return [entry, *icons]


# ---- doing it --------------------------------------------------------------------------------------
def remove(p: Path) -> None:
    """A link as a link; a folder with what's in it, links inside it as links."""
    if is_link(p):
        if p.is_dir() and WINDOWS:
            os.rmdir(p)                 # a junction, or a link to a folder: the link only
        else:
            os.unlink(p)
        return
    if p.is_dir():
        for child in p.iterdir():
            remove(child)
        os.rmdir(p)
        return

    try:
        os.unlink(p)
    except PermissionError:
        os.chmod(p, stat.S_IWRITE)      # read-only files (git's objects on Windows)
        os.unlink(p)


def remove_if_empty(folder: Path) -> bool:
    """Remove a folder that holds nothing but the files a system leaves by itself (.DS_Store, Thumbs.db)."""
    try:
        rest = [c for c in folder.iterdir() if c.name not in SYSTEM_JUNK]
        if rest:
            return False
        for c in folder.iterdir():
            os.unlink(c)
        os.rmdir(folder)
        return True
    except OSError:
        return False


def carry_out(plan: Plan, later: set[Path] = frozenset()) -> list[tuple[Path, str]]:
    """Remove what the plan lists, except `later`; returns what couldn't be removed, and why."""
    failed = []
    for p in plan.remove:
        if p in later:
            continue
        try:
            if p.exists() or is_link(p):
                remove(p)
        except OSError as exc:
            failed.append((p, str(exc)))
    for f in plan.folders:
        if f not in later and f.is_dir() and not is_link(f):
            remove_if_empty(f)
    return failed


def windows_later(plan: Plan, script_dir: Path, root: Path) -> set[Path]:
    """On Windows the uninstall script and the folders it runs from can't go while it runs: they go a few
    seconds after this ends, from a command started on its own (an empty folder only: rd without /s)."""
    return {p for p in plan.remove if same_or_inside(p, script_dir)} | {script_dir, root}


def start_windows_cleanup(files: list[Path], folders: list[Path]) -> None:
    parts = ["ping -n 4 127.0.0.1 >nul"]
    parts += [f'del /f /q "{f}"' for f in files]
    parts += [f'rd "{d}"' for d in folders]
    subprocess.Popen(["cmd", "/d", "/c", " & ".join(parts) + " 2>nul"], cwd=str(ROOT.parent),
                     creationflags=0x00000008 | 0x00000200, close_fds=True)   # DETACHED_PROCESS, NEW_PROCESS_GROUP


def describe(plan: Plan, dirty: list[str]) -> str:
    lines = []
    if dirty:
        lines.append("This copy is a clone with changes that aren't committed; they will be lost:")
        lines += [f"  {d}" for d in dirty[:20]] + ([f"  ... and {len(dirty) - 20} more"] if len(dirty) > 20 else [])
        lines.append("")
    total = 0
    lines.append("Will remove:")
    for p in plan.remove:
        n = size_of(p)
        total += n
        what = " (a link: only the link)" if is_link(p) else ""
        lines.append(f"  {p}  {human(n)}{what}")
    lines.append(f"  In all: {human(total)}")
    if plan.keep:
        lines.append("")
        lines.append("Kept:")
        lines += [f"  {p}: {why}" for p, why in plan.keep]
    if plan.notes:
        lines.append("")
        lines += plan.notes
    return "\n".join(lines)


def _confirmed() -> bool:
    try:
        answer = input("\nRemove these? Type yes to go on: ").strip().lower()
    except EOFError:
        answer = ""
    return answer in ("yes", "y")


def _report(plan: Plan, failed: list, later: set) -> None:
    if failed:
        print("\nCouldn't remove:")
        for p, why in failed:
            print(f"  {p}: {why}")
        print("Close AstroProc (and any window showing that folder), then run the uninstaller again.")
    else:
        print("\nAstroProc is removed." + (" The rest of its folder goes when this window closes." if later else ""))
        if plan.keep:
            print("What was kept is listed above.")


def _pause() -> None:
    try:
        input("\nPress Return to close.")       # a double-clicked script's window closes when this ends
    except EOFError:
        pass


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Remove this copy of AstroProc; photos and results stay.")
    ap.add_argument("--dry-run", action="store_true", help="only list what would be removed")
    ap.add_argument("--my-files", action="store_true",
                    help="also delete your gear, site and finish-preset files, and the tools' own settings files")
    ap.add_argument("--yes", action="store_true", help="don't ask (the list is still printed)")
    args = ap.parse_args(argv)

    plan = make_plan(ROOT, my_files=args.my_files)
    print(f"Removing AstroProc from {ROOT}\n")
    print(describe(plan, uncommitted(ROOT)))
    if not args.my_files:
        print("\nYour gear, site and preset files stay; run with --my-files to delete them too.")
    if args.dry_run:
        print("\nDry run: nothing was changed.")
        return 0
    if not args.yes and not _confirmed():
        print("Nothing was changed.")
        return 1
    os.chdir(ROOT.parent)                    # not inside the folder that goes
    script_dir = Path(os.environ.get("ASTROPROC_UNINSTALL_FROM") or "")
    later = windows_later(plan, script_dir, ROOT) if WINDOWS and script_dir.name else set()
    failed = carry_out(plan, later)
    _report(plan, failed, later)
    if os.environ.get("ASTROPROC_UNINSTALL_PAUSE") and sys.stdin.isatty():
        _pause()
    if later:
        start_windows_cleanup([p for p in later if p.is_file()],
                              sorted((p for p in later if p.is_dir()), key=lambda p: len(p.parts), reverse=True))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
