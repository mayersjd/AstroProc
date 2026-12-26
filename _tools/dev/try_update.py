#!/usr/bin/env python3
"""A release's file tried as an update, with the real programs (#1280).

    python _tools/dev/try_update.py dist/AstroProc-1.8.0-windows.zip --system windows

It unpacks the file twice over: once as the copy in use, made to look older, with somebody's own files in it, and once as
what AstroProc's update fetches (from the disk here, not from GitHub). The old window is open while the update waits for
it. Then it checks the new version and goes back, at the next start, with AstroProc opened twice. `release.yml` runs
this on each system before a release is drafted. Runs on the system that the file is for; exit code 0 when all went well.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "astrogui"))
from astrogui.core import releaseupdate as R
from astrogui.core import updating as U

OLD = "0.0.1"
MINE = {"_tools/astro_gear.json": "{}\n", "_tools/cometproc/cometproc_settings.json": "{}\n", "Orion/IMG_1.CR2": "photo\n"}


class FromDisk:
    """GitHub's place: the file from the disk, for any address."""

    def __init__(self, file: Path):
        self.file = file

    def open(self, _request, timeout=None):
        return open(self.file, "rb")


def made_older(top: Path) -> None:
    """The unpacked release as an earlier one: another version, one file different, one more, one fewer."""
    listed = json.loads((top / R.LISTED).read_text(encoding="utf-8"))
    listed["version"] = OLD
    changes = {"_tools/VERSION": OLD + "\n", "README.md": "an older README\n", "_tools/gone.txt": "only in the old one\n"}
    for rel, text in changes.items():
        (top / rel).write_text(text, encoding="utf-8", newline="\n")
        listed["files"][rel] = U.sha256(top / rel)
    del listed["files"]["LICENSE"]
    (top / "LICENSE").unlink()
    (top / R.LISTED).write_text(json.dumps(listed), encoding="utf-8")
    for rel, text in MINE.items():
        (top / rel).parent.mkdir(parents=True, exist_ok=True)
        (top / rel).write_text(text, encoding="utf-8", newline="\n")


def close_later(p: subprocess.Popen, after_s: float) -> None:
    """End a program with everything it started."""
    def end():
        time.sleep(after_s)
        print(f"  the window is {'still open: closed now' if p.poll() is None else 'gone already'}", flush=True)
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
        else:
            try:
                os.killpg(p.pid, 9)
            except ProcessLookupError:
                pass
        p.wait()
    threading.Thread(target=end).start()


def says(top: Path, system: str) -> str:
    """The version in the title of the window that the program at the top opens."""
    report = top.parent / "report.txt"
    subprocess.run([str(R.program_inside(top, system)), "--selftest", str(report)], env=R.fresh_env(), timeout=300)
    text = report.read_text(encoding="utf-8")
    if "selftest ok" not in text:
        raise SystemExit(f"FAILED: the program doesn't start\n{text}")
    return next(ln for ln in text.splitlines() if ln.startswith("title:")).split()[-1]


def open_window(top: Path, system: str) -> subprocess.Popen:
    return subprocess.Popen([str(R.program_inside(top, system))], cwd=top, env=R.fresh_env(), start_new_session=os.name != "nt")


def restart_now(top: Path, window: subprocess.Popen) -> None:
    """The new program finishes what is ready, while the window that runs now is open for its first seconds."""
    argv, cwd = R.finish_command(top / "_tools", [window.pid])
    close_later(window, 8)
    t = time.monotonic()
    r = subprocess.run(argv, cwd=cwd, env=R.fresh_env(), timeout=300, capture_output=True, text=True, errors="replace")
    print(f"  finished in {time.monotonic() - t:.0f} s: exit code {r.returncode}", flush=True)
    if r.returncode:
        raise SystemExit(f"FAILED: {R.read_state(top / '_tools')}\n{r.stdout}{r.stderr}")


def at_the_next_start(top: Path, system: str) -> None:
    """AstroProc is opened, and a moment later once more: it hands over to the new program and closes itself."""
    t, first = time.monotonic(), open_window(top, system)
    time.sleep(1)
    second = open_window(top, system)
    while R.read_state(top / "_tools").get("phase") in (R.READY, R.SWAPPING) and time.monotonic() - t < 180:
        first.poll(), second.poll()                      # (else one that has ended stays listed as running, off Windows)
        time.sleep(0.5)
    print(f"  finished in {time.monotonic() - t:.0f} s", flush=True)
    while (R.work_dir(top / "_tools") / R.AT_IT).exists() and time.monotonic() - t < 200:
        time.sleep(0.5)
    for w in (first, second):                            # (the second may have come too late, and be the old version's window)
        close_later(w, 5)
    for w in (first, second):
        w.wait()


def look_at(top: Path, system: str, want: str) -> None:
    state = R.read_state(top / "_tools")
    print(f"  {state}", flush=True)
    if state.get("changed"):
        raise SystemExit(f"FAILED: files that nobody changed are called changed: {state['changed'][:5]}")
    if state.get("phase") != R.DONE:
        raise SystemExit("FAILED: it isn't done")
    if (now := says(top, system)) != want:
        raise SystemExit(f"FAILED: the window says {now}, not {want}")
    if any((top / rel).read_text(encoding="utf-8") != text for rel, text in MINE.items()):
        raise SystemExit("FAILED: a file of the person's own changed")
    R.tidy(top / "_tools")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("file", type=Path)
    ap.add_argument("--system", choices=sorted(U.PROGRAMS), required=True)
    a = ap.parse_args(argv)
    os.environ.update(QT_QPA_PLATFORM="offscreen", ASTROGUI_NO_OPEN="1")
    with tempfile.TemporaryDirectory(prefix="try update ", ignore_cleanup_errors=True) as tmp:
        os.environ["ASTROPROC_HOME"] = str(Path(tmp) / "home")
        top = Path(tmp) / "Astro Proc"
        print("The copy in use", flush=True)
        R.unpack(a.file, top, a.system)
        version = U.read_manifest((top / R.LISTED).read_text(encoding="utf-8")).version
        R.check_unpacked(top, version, a.system)
        made_older(top)
        copy = U.look(top / "_tools", system=a.system)
        if not copy.can:
            raise SystemExit(f"FAILED: {copy.why}")
        print(f"The update from {copy.version} to {version}", flush=True)
        asset = R.Asset(version, a.file.name, "https://github.com/", a.file.stat().st_size, U.sha256(a.file))
        window = open_window(top, a.system)
        R.prepare(copy, asset, opener=FromDisk(a.file), say=lambda s: print(f"  {s}", flush=True))
        restart_now(top, window)
        look_at(top, a.system, version)
        if (top / "_tools" / "gone.txt").exists() or not (top / "LICENSE").exists():
            raise SystemExit("FAILED: the files aren't the new version's")
        print("Going back, at the next start", flush=True)
        R.go_back(top / "_tools")
        at_the_next_start(top, a.system)
        look_at(top, a.system, OLD)
        if not (top / "_tools" / "gone.txt").exists() or (top / "LICENSE").exists():
            raise SystemExit("FAILED: the files aren't the old version's")
    print("The update and the way back work.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
