#!/usr/bin/env python3
"""One-time setup: give every tool its own Python 3.13 environment (.venv) with uv.

Normally you don't run this directly: double-click setup.bat in the Windows folder, or setup.command
in the macOS folder, or run ./Linux/setup.sh. They install uv if it's missing, then run this file with
a Python 3.13 that uv downloads for you, so nothing needs to be installed beforehand.

    setup_all.py                 set up every tool that has no .venv yet, then start AstroProc
    setup_all.py --only cometproc,astrogui
    setup_all.py --rebuild       delete and recreate the .venv of every tool chosen
    setup_all.py --no-launch     don't start AstroProc at the end
    setup_all.py --no-shortcut   don't make the desktop shortcut / menu entry (see below)
    setup_all.py --rebuild-exe   build the AstroProc program again even if AstroProc hasn't changed
    setup_all.py --no-exe        don't build the program: leave a launcher script instead (see below)
    setup_all.py --keep-exe      keep the program that is already there (a downloaded release's): don't build
                                 it or set up astrogui's .venv; AstroProc's "Set up all tools" runs this
    setup_all.py --python 3.12   use another Python (3.11 - 3.13 work)
    setup_all.py --after PID     wait until this program has ended first (AstroProc's update: Windows can't
                                 replace a program that is running)

This file lives in _tools, inside your AstroProc folder (the clone). When AstroProc's environment is
ready it builds AstroProc itself into a program for this system, with PyInstaller, at the top of that
folder, one level up from here: AstroProc.exe on Windows, AstroProc.app on macOS, AstroProc on Linux
(astrogui/build_exe.py does it). It also makes a shortcut to it: on the Windows desktop, or in the
application menu on Linux. Run setup again after an update (git pull): it builds the program again only
when AstroProc itself changed, and tool updates never need that.

If the build can't be done (no internet for PyInstaller, binutils missing on Linux, ...) setup says why
and leaves a small launcher script instead (AstroProc.bat, AstroProc.command or AstroProc.sh), which
starts AstroProc with the .venv made here, so AstroProc still starts.

Only the standard library is used. Safe to run again: tools that are ready are skipped.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent          # the tools folder, _tools
ROOT = HERE.parent                              # the AstroProc folder: the launcher goes here
TOOLS_NAME = HERE.name                          # "_tools": the launcher's path to the tools
WINDOWS = os.name == "nt"
# astrocore has no .venv of its own: the tools built on it carry it (run_all_tests.py borrows one)
SKIP = {"astrocore"}
# pytest goes into every tool's .venv except astrogui (the GUI and its exe don't test themselves with it):
# run_all_tests.py skips its pytest steps without it, and some planetproc tests import it
TEST_PACKAGES = ["pytest>=7", "pytest-xdist"]       # (xdist runs pytest's tests side by side)
NO_TEST_PACKAGES = {"astrogui"}
# each tool's pinned versions (dev/locks.py writes them from its requirements.txt: #240)
LOCK = "requirements.lock"
# what building the program needs in astrogui's .venv besides its requirements
BUILD_PACKAGES = ["pyinstaller>=6.6"]


def venv_python(folder: Path) -> Path:
    return folder / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")


def find_uv() -> str | None:
    env = os.environ.get("UV")
    if env and Path(env).exists():
        return env
    found = shutil.which("uv")
    if found:
        return found
    home = Path.home()
    for cand in (home / ".local" / "bin", home / ".cargo" / "bin"):
        exe = cand / ("uv.exe" if WINDOWS else "uv")
        if exe.exists():
            return str(exe)
    return None


def tool_folders() -> list[Path]:
    """Folders next to this file with a requirements.txt, in a steady order (astrogui last)."""
    out = [d for d in sorted(HERE.iterdir())
           if d.is_dir() and d.name not in SKIP and (d / "requirements.txt").is_file()]
    return sorted(out, key=lambda d: d.name == "astrogui")


VERBOSE = False      # --verbose: echo every command in full (setup otherwise prints one line per step)


def run(argv: list[str], cwd: Path) -> int:
    if VERBOSE:
        print("  $ " + " ".join(argv), flush=True)
    return subprocess.call(argv, cwd=cwd)


def quiet_uv() -> None:
    """uv copies files instead of hard-linking them. Its cache is often on another drive than AstroProc (C:
    and D:), where a hard link can't be made, and uv then warned, for every tool, with Unix shell advice
    (#475). Copying is what it falls back to anyway. A UV_LINK_MODE you set yourself is kept."""
    os.environ.setdefault("UV_LINK_MODE", "copy")


def requirements_file(folder: Path) -> str:
    """What a tool's .venv is installed from: its lock file, the versions every setup gets (#240), or its
    requirements.txt when it has none (a tool of your own, say)."""
    return LOCK if (folder / LOCK).is_file() else "requirements.txt"


def setup_tool(uv: str, folder: Path, python: str, rebuild: bool, tests: bool = True) -> bool:
    vp = venv_python(folder)
    if not rebuild and too_old(have := venv_version(folder)):
        print(f"  its environment has Python {have}, and AstroProc needs 3.11 or newer now: made again with {python}")
        rebuild = True
    graphics = folder.name in GRAPHICS_TOOLS or has_graphics(folder)
    if rebuild and (folder / ".venv").exists():
        shutil.rmtree(folder / ".venv", ignore_errors=True)
    if not vp.exists():
        if run([uv, "venv", "--seed", "--python", python, ".venv"], folder) != 0:
            return False
    # (--seed puts pip in the .venv: run_all_tests.py --install-pytest and AstroProc use it)
    # reinstalling is cheap when everything is already there, and picks up a changed lock file
    if run([uv, "pip", "install", "--python", str(vp), "-r", requirements_file(folder)], folder) != 0:
        return False
    # a step of its own: a system that it has no package for still gets the tool (#1719)
    if graphics and GRAPHICS.is_file() and run([uv, "pip", "install", "--python", str(vp), "-r", str(GRAPHICS)], folder) != 0:
        print("  the package for the graphics card couldn't be added: everything works without it, on the processor")
    if tests and folder.name not in NO_TEST_PACKAGES:
        return run([uv, "pip", "install", "--python", str(vp), *TEST_PACKAGES], folder) == 0
    return True


GRAPHICS = HERE / "astrocore" / "requirements-gpu.txt"      # the package that the graphics card needs (#1266)
GRAPHICS_TOOLS = ("deepskyproc",)                           # the tools with stack.graphics_card


def has_graphics(folder: Path) -> bool:
    """Whether another tool's .venv (one of your own, say) has the package: then setup keeps it there, at the version that this
    AstroProc uses, also when the .venv is made again."""
    return any(
        True for where in ("Lib/site-packages/wgpu", "lib/python*/site-packages/wgpu") for _ in (folder / ".venv").glob(where))


OLDEST = (3, 11)            # every tool's requires-python (#1267)


def too_old(version: str) -> bool:
    """Whether this is a Python version that the tools no longer run on, such as "3.10" or "3.10.12". Anything else that
    uv takes (a path, "cpython@3.13") isn't judged."""
    m = re.match(r"\s*3\.?(\d+)(\.\d+)*\s*$", str(version))
    return bool(m) and (3, int(m.group(1))) < OLDEST


def venv_version(folder: Path) -> str:
    """The Python version of a tool's .venv, from its pyvenv.cfg (uv's version_info, Python's own version); "" when unknown."""
    try:
        text = (folder / ".venv" / "pyvenv.cfg").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    m = re.search(r"^version(?:_info)?\s*=\s*([\d.]+)", text, re.M)
    return m.group(1) if m else ""


# ---- the AstroProc program ------------------------------------------------------------------------

def exe_name(platform: str | None = None) -> str:
    """What the build leaves at the top of the AstroProc folder: AstroProc.exe, AstroProc.app or AstroProc."""
    key = platform or ("nt" if WINDOWS else "darwin" if sys.platform == "darwin" else "posix")
    return {"nt": "AstroProc.exe", "darwin": "AstroProc.app"}.get(key, "AstroProc")


def exe_program(root: Path = ROOT, platform: str | None = None) -> Path:
    """The file that runs: the program itself, or for a macOS bundle the one inside it."""
    path = root / exe_name(platform)
    key = platform or ("nt" if WINDOWS else "darwin" if sys.platform == "darwin" else "posix")
    return path / "Contents" / "MacOS" / "AstroProc" if key == "darwin" else path


def build_program(uv: str, gui: Path, force: bool = False, root: Path = ROOT) -> Path | None:
    """Build AstroProc into a program for this system (astrogui/build_exe.py, run with astrogui's .venv).

    Returns the program's path, or None when it couldn't be built (setup then leaves a launcher script)."""
    vp = venv_python(gui)
    script = gui / "build_exe.py"
    if not script.is_file():
        print("  (this copy has no astrogui/build_exe.py; leaving a launcher script)")
        return None
    if run([uv, "pip", "install", "--python", str(vp), *BUILD_PACKAGES], gui) != 0:
        print("  Could not install PyInstaller (internet connection?).")
        return None
    argv = [str(vp), str(script), "--root", str(root)] + (["--force"] if force else []) \
        + (["--verbose"] if VERBOSE else [])
    if run(argv, gui) != 0:
        return None
    path = root / exe_name()
    return path if path.exists() else None


# marks the launcher scripts setup writes, so an old one is only removed when setup made it
LAUNCHER_MARKS = ("Starts AstroProc with the .venv that", "Double-click this in Finder to start AstroProc (made by setup)")


def remove_old_launchers(root: Path = ROOT) -> list[Path]:
    """Delete the launcher scripts an earlier setup wrote, now that the program is built. A file with the
    same name that setup didn't write is left alone."""
    gone = []
    for name in LAUNCHER_NAMES.values():
        path = root / name
        try:
            if path.is_file() and any(m in path.read_text(encoding="utf-8", errors="replace")[:400] for m in LAUNCHER_MARKS):
                path.unlink()
                gone.append(path)
        except OSError:
            pass
    return gone


# ---- launcher and shortcut ------------------------------------------------------------------------

LAUNCHER_NAMES = {"nt": "AstroProc.bat", "darwin": "AstroProc.command", "posix": "AstroProc.sh"}


def launcher_name(platform: str | None = None) -> str:
    """The launcher file for a system: "nt" (Windows), "darwin" (macOS) or anything else (Linux)."""
    key = platform or ("nt" if WINDOWS else "darwin" if sys.platform == "darwin" else "posix")
    return LAUNCHER_NAMES.get(key, LAUNCHER_NAMES["posix"])


def launcher_text(platform: str | None = None, tools: str = TOOLS_NAME) -> str:
    """What the launcher file says. It sits in the AstroProc folder and uses only paths relative to
    itself (tools/astrogui), so moving the whole folder is fine."""
    key = platform or ("nt" if WINDOWS else "darwin" if sys.platform == "darwin" else "posix")
    if key == "nt":
        return ("@echo off\r\n"
                "rem Starts AstroProc with the .venv that Windows\\setup.bat made. Safe to copy a shortcut to this file.\r\n"
                "setlocal\r\n"
                f'cd /d "%~dp0{tools}\\astrogui"\r\n'
                'if not exist ".venv\\Scripts\\python.exe" (\r\n'
                "  echo AstroProc is not set up yet. Run setup.bat in the Windows folder first.\r\n"
                "  pause\r\n"
                "  exit /b 1\r\n"
                ")\r\n"
                'if exist ".venv\\Scripts\\pythonw.exe" (\r\n'
                '  start "" ".venv\\Scripts\\pythonw.exe" astrogui_main.py\r\n'
                ") else (\r\n"
                '  start "" ".venv\\Scripts\\python.exe" astrogui_main.py\r\n'
                ")\r\n")
    first = "#!/bin/sh\n"
    again = "setup.command in the macOS folder" if key == "darwin" else "./Linux/setup.sh"
    if key == "darwin":
        first += "# Double-click this in Finder to start AstroProc (made by setup).\n"
    else:
        first += "# Starts AstroProc with the .venv that ./Linux/setup.sh made.\n"
    return (first +
            f'cd "$(dirname "$0")/{tools}/astrogui" || exit 2\n'
            'if [ ! -x .venv/bin/python ]; then\n'
            f'  echo "AstroProc is not set up yet. Run {again} first."\n'
            '  [ -t 0 ] && { echo "Press Return to close."; read -r _; }\n'
            '  exit 1\n'
            'fi\n'
            'nohup .venv/bin/python astrogui_main.py >/dev/null 2>&1 &\n')


def write_launcher(root: Path = ROOT, platform: str | None = None) -> Path:
    """Write the launcher into root (replacing an older one) and return its path."""
    path = root / launcher_name(platform)
    # newline="" keeps the \r\n of the .bat as written
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(launcher_text(platform))
    if not (platform == "nt" or (platform is None and WINDOWS)):
        path.chmod(0o755)
    return path


# AstroProc's icon (astrogui/icons/README.md): Linux gets the PNG sizes and the SVG in the user's icon theme
ICON_DIR = HERE / "astrogui" / "icons"
ICON_NAME = "astroproc"


def install_linux_icons(base: Path, icons: Path = ICON_DIR) -> list[Path]:
    """Copy the icon into the user's hicolor theme under `base` (~/.local/share): each PNG size and the SVG,
    as astroproc.png / astroproc.svg, so a menu entry's Icon=astroproc finds it. Returns what was written."""
    made = []
    pairs = [(png, f"{png.stem.rsplit('-', 1)[1]}x{png.stem.rsplit('-', 1)[1]}", ".png")
             for png in sorted((icons / "linux").glob(f"{ICON_NAME}-*.png"))]
    if (icons / "AstroProc.svg").is_file():
        pairs.append((icons / "AstroProc.svg", "scalable", ".svg"))
    for src, size, ext in pairs:
        dest = base / "icons" / "hicolor" / size / "apps" / (ICON_NAME + ext)
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
            made.append(dest)
        except OSError as exc:
            print(f"  (could not install the icon {dest.name} ({size}): {exc})")
    return made


def desktop_entry_text(root: Path = ROOT, program: Path | None = None) -> str:
    """A freedesktop .desktop file (Linux application menu) that starts AstroProc from root: the built
    program when there is one, otherwise astrogui's .venv running astrogui_main.py."""
    gui = root / TOOLS_NAME / "astrogui"
    if program is not None:
        return ("[Desktop Entry]\nType=Application\nName=AstroProc\n"
                "Comment=Astrophotography processing tools\n"
                f"Icon={ICON_NAME}\nStartupWMClass=AstroProc\n"
                f"Exec={_desktop_quote(str(program))}\n"
                f"Path={root}\nTerminal=false\nCategories=Graphics;Science;\n")
    exe = str(gui / ".venv" / "bin" / "python")

    q = _desktop_quote
    return ("[Desktop Entry]\nType=Application\nName=AstroProc\n"
            "Comment=Astrophotography processing tools\n"
            f"Icon={ICON_NAME}\nStartupWMClass=AstroProc\n"
            f"Exec={q(exe)} {q(str(gui / 'astrogui_main.py'))}\n"
            f"Path={gui}\nTerminal=false\nCategories=Graphics;Science;\n")


def _desktop_quote(text: str) -> str:
    """Exec= quoting: wrap in double quotes, escape the specials."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$").replace("%", "%%") + '"'


def make_linux_menu_entry(root: Path = ROOT, program: Path | None = None) -> Path | None:
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    install_linux_icons(base)
    try:
        target = base / "applications" / "astroproc.desktop"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(desktop_entry_text(root, program), encoding="utf-8")
        target.chmod(0o755)
        return target
    except OSError as exc:
        print(f"  (could not add AstroProc to the application menu: {exc})")
        return None


def make_windows_shortcut(root: Path = ROOT, program: Path | None = None) -> tuple[bool, str]:
    """A desktop shortcut (AstroProc.lnk) to the program (or, without one, the launcher), with PowerShell's
    WScript.Shell. Returns whether it was made, and what an AstroProc shortcut already there started
    ("" when there was none)."""
    launcher = program if program is not None else root / launcher_name("nt")
    # the program carries its own icon; a shortcut to the launcher script takes AstroProc's from the icons folder
    icon = "" if program is not None else \
        f"$s.IconLocation='{_ps(str(root / TOOLS_NAME / 'astrogui' / 'icons' / 'AstroProc.ico'))},0';"
    script = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
        "$d=[Environment]::GetFolderPath('Desktop');$p=Join-Path $d 'AstroProc.lnk';"
        "$w=New-Object -ComObject WScript.Shell;"
        "if(Test-Path -LiteralPath $p){Write-Output ('OLD:'+$w.CreateShortcut($p).TargetPath)};"
        "$s=$w.CreateShortcut($p);"
        f"$s.TargetPath='{_ps(str(launcher))}';"
        f"$s.WorkingDirectory='{_ps(str(root / TOOLS_NAME / 'astrogui'))}';"
        f"$s.WindowStyle={1 if program is not None else 7};$s.Description='AstroProc';"
        f"{icon}$s.Save()")
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "ByPass", "-Command", script],
                              capture_output=True)
    except OSError:
        return False, ""
    out = (done.stdout or b"").decode("utf-8", errors="replace")
    old = next((line[4:].strip() for line in out.splitlines() if line.startswith("OLD:")), "")
    return done.returncode == 0, old


def shortcut_note(old: str, root: Path = ROOT, pathmod=os.path) -> str | None:
    """What to say about the AstroProc shortcut setup replaced: None when there was none, or when it started
    this copy too (an earlier setup's); otherwise which other copy it started, so someone with two copies
    knows which one the shortcut starts now (#485). `pathmod` is os.path (ntpath on Windows: case and
    slashes don't count); the checks pass ntpath to try Windows paths anywhere."""
    old = old.strip()
    if not old:
        return None
    theirs = pathmod.normcase(pathmod.normpath(old))
    ours = pathmod.normcase(pathmod.normpath(str(root)))
    if theirs == ours or theirs.startswith(ours.rstrip(pathmod.sep) + pathmod.sep):
        return None
    return (f"Replaced the desktop shortcut AstroProc, which started another copy: {old}\n"
            f"  It now starts this copy, in {root}.")


def _ps(text: str) -> str:
    """Escape for a single-quoted PowerShell string."""
    return text.replace("'", "''")


def make_launchers(root: Path = ROOT, program: Path | None = None) -> None:
    """Leave a way to start AstroProc: with the built `program`, a desktop/menu shortcut to it (and any old
    launcher script setup wrote is removed); without one, a launcher script in root as before, plus the
    shortcut where the system has a convention. Never fatal."""
    if program is None:
        try:
            path = write_launcher(root)
        except OSError as exc:
            print(f"Could not write the launcher: {exc}")
            return
        print(f"Launcher: {path}")
    else:
        for old in remove_old_launchers(root):
            print(f"Removed the old launcher {old.name} (the program replaces it).")
    if WINDOWS:
        made, old = make_windows_shortcut(root, program)
        if made:
            print("Desktop shortcut: AstroProc (double-click it to start).")
            note = shortcut_note(old, root)
            if note:
                print(note)
        else:
            print(f"Could not make a desktop shortcut; double-click {program.name if program else 'AstroProc.bat'} instead.")
    elif sys.platform != "darwin":
        entry = make_linux_menu_entry(root, program)
        if entry:
            print(f"Application menu entry: {entry}")


def launch_astroproc(program: Path | None = None) -> None:
    """Start AstroProc, detached: the built program when there is one, else astrogui_main.py in its .venv."""
    gui = HERE / "astrogui"
    if program is not None and program.exists():
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(program)])
        elif WINDOWS:
            subprocess.Popen([str(program)], cwd=ROOT, creationflags=0x00000008 | 0x00000200)
        else:
            subprocess.Popen([str(program)], cwd=ROOT, start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    py = venv_python(gui)
    if not py.exists():
        return
    if WINDOWS:
        pyw = py.with_name("pythonw.exe")
        subprocess.Popen([str(pyw if pyw.exists() else py), "astrogui_main.py"], cwd=gui,
                         creationflags=0x00000008 | 0x00000200)      # DETACHED_PROCESS | NEW_PROCESS_GROUP
    else:
        subprocess.Popen([str(py), "astrogui_main.py"], cwd=gui, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _running(pid: int) -> bool:
    """Whether a process with this number is still there."""
    if WINDOWS:
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x00100000, False, pid)                       # SYNCHRONIZE
        if not h:
            return False
        try:
            return k.WaitForSingleObject(ctypes.c_void_p(h), 0) == 0x102        # WAIT_TIMEOUT: it hasn't ended
        finally:
            k.CloseHandle(ctypes.c_void_p(h))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def wait_for(pids: list[int], timeout_s: float = 60.0, step_s: float = 0.2, running=_running) -> bool:
    """Wait until none of these processes is running any more. False when one still is after timeout_s."""
    end = time.monotonic() + timeout_s
    while left := [p for p in pids if running(p)]:
        if time.monotonic() > end:
            print(f"AstroProc is still running (process {', '.join(map(str, left))}). Close it, then run setup again.")
            return False
        time.sleep(step_s)
    return True


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    """setup's command line."""
    ap = argparse.ArgumentParser(description="Set up every tool's .venv with uv.")
    ap.add_argument("--only", default="", help="comma-separated tool folders")
    ap.add_argument("--rebuild", action="store_true", help="recreate the chosen tools' .venv from scratch")
    ap.add_argument("--no-launch", action="store_true", help="don't start AstroProc at the end")
    ap.add_argument("--no-shortcut", action="store_true",
                    help="don't make the AstroProc desktop shortcut / menu entry (or the launcher script)")
    ap.add_argument("--no-exe", action="store_true",
                    help="don't build the AstroProc program (exe, app or binary): leave a launcher script instead")
    ap.add_argument("--rebuild-exe", action="store_true",
                    help="build the AstroProc program again even if AstroProc hasn't changed since the last build")
    ap.add_argument("--keep-exe", action="store_true",
                    help="keep the AstroProc program that is already there (a downloaded release's): don't build it, "
                         "and don't set up astrogui's .venv, which only building needs")
    ap.add_argument("--no-tests", action="store_true",
                    help="don't install pytest (what run_all_tests.py needs) into the tools' .venv")
    ap.add_argument("--python", default="3.13", help="Python version uv should use (default 3.13)")
    ap.add_argument("--after", type=int, action="append", default=[], metavar="PID",
                    help="wait until the program with this process number has ended first (repeatable)")
    ap.add_argument("--verbose", action="store_true",
                    help="echo every command in full, and all of PyInstaller's messages")
    return ap.parse_args(argv)


def _chosen_folders(only: set[str], keep_exe: bool) -> list[Path] | None:
    """The tool folders to set up, or None (after saying so) when --only names a tool that isn't here."""
    folders = tool_folders()
    if only:
        unknown = only - {f.name for f in folders}
        if unknown:
            print(f"unknown tool(s): {', '.join(sorted(unknown))}. Known: {', '.join(f.name for f in folders)}")
            return None
        folders = [f for f in folders if f.name in only]
    if keep_exe:
        # the program carries its own Python: astrogui's .venv is only for building or running from source
        folders = [f for f in folders if f.name != "astrogui"]
    return folders


def _set_up_tools(uv: str, folders: list[Path], args: argparse.Namespace) -> list[str]:
    """Set up each tool's .venv in turn; the names of those that didn't finish."""
    failed = []
    for i, folder in enumerate(folders, 1):
        print(f"[{i}/{len(folders)}] {folder.name}", flush=True)
        if setup_tool(uv, folder, args.python, args.rebuild, not args.no_tests):
            print("  ready\n")
        else:
            print("  FAILED\n")
            failed.append(folder.name)
    return failed


def _kept_or_built_program(uv: str, args: argparse.Namespace, only: set[str]) -> tuple[Path | None, bool]:
    """The AstroProc program (kept or built, or None for a launcher script), and whether AstroProc itself was
    among the tools chosen, so that its shortcut is made and it is started."""
    gui_chosen = (not only or "astrogui" in only) and venv_python(HERE / "astrogui").exists()
    program = None
    if args.keep_exe:
        program = ROOT / exe_name()
        program = program if program.exists() else None
        gui_chosen = program is not None and not only
        if program is None:
            print("No AstroProc program here to keep (--keep-exe); run setup without it to build one.")
    elif gui_chosen and not args.no_exe:
        print("AstroProc program")
        program = build_program(uv, HERE / "astrogui", args.rebuild_exe)
        if program is None:
            print("  AstroProc could not be built into a program; a launcher script starts it instead.\n"
                  "  Fix what the messages above say and run setup again.\n")
    return program, gui_chosen


def main(argv: list[str] | None = None) -> int:
    args = _arguments(argv)
    global VERBOSE
    VERBOSE = args.verbose
    quiet_uv()

    uv = find_uv()
    if not uv:
        print("uv wasn't found. Run setup.bat in the Windows folder, setup.command in the macOS folder or "
              "./Linux/setup.sh: they install it first.")
        return 2
    only = {s.strip().lower() for s in args.only.split(",") if s.strip()}
    folders = _chosen_folders(only, args.keep_exe)
    if folders is None:
        return 2

    if too_old(args.python):
        print(f"AstroProc needs Python 3.11 or newer, not {args.python}. To use the default, 3.13, leave out --python.")
        return 2
    if args.after and not wait_for(args.after):
        return 1
    print(f"Setting up {len(folders)} tool(s) with Python {args.python} (uv downloads it if needed).\n")
    failed = _set_up_tools(uv, folders, args)
    print("-" * 60)
    if failed:
        print(f"Did not finish: {', '.join(failed)}. Check the messages above (internet connection?), "
              f"then run setup again; finished tools are skipped.")
        return 1
    print("Everything is set up.")
    program, gui_chosen = _kept_or_built_program(uv, args, only)
    if gui_chosen and not args.no_shortcut:
        make_launchers(ROOT, program)
    if gui_chosen and not args.no_launch:
        print("Starting AstroProc ...")
        launch_astroproc(program)
    return 0


if __name__ == "__main__":
    sys.exit(main())
