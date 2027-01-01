#!/usr/bin/env python3
"""Run every tool's tests with one command.

    python run_all_tests.py                 all suites
    python run_all_tests.py --quick         skip the slow end-to-end runs (a few minutes each)
    python run_all_tests.py --quick --thorough     with the slowest quick tests, which --quick alone leaves out too
    python run_all_tests.py --only cometproc,astrocore
    python run_all_tests.py --install-pytest    add pytest to a tool's Python where it's missing
    python run_all_tests.py --python C:\\path\\to\\python.exe   one Python for everything
    python run_all_tests.py --limit 90      stop a step after 90 minutes (0: never), not after the usual limit
    python run_all_tests.py --jobs 1        one step at a time, on a computer that has other things to do

Put this file in _tools (next to astrocore, deepskyproc, cometproc, astroplan, planetproc,
solarproc, lunarproc, eclipseproc, astrogui). Each suite runs
with its tool's own Python, chosen the way AstroProc and the .bat files choose it: the tool's
.venv, else (astrocore, which has no .venv) a sibling tool's .venv, else the system Python.
Nothing here needs more than the standard library; the suites themselves need their tool's
packages, and the astrocore, cometproc and astroplan suites need pytest.

Steps run side by side, as many as the processor's threads and the free memory hold (_Room, need), the longest first
(SECONDS), below normal priority. pytest runs its tests side by side too where pytest-xdist is installed.

A step that doesn't end is stopped after a while (LIMIT_MIN), counted as failed, and the next one starts.

The temporary files of a step are removed when it has passed. Those of one that failed are kept for a week, and it
says where (step_folder).

Logs go to _tools/_test_logs/<date-time>/<suite>.log. A step's own output is in <suite>-<number>.log beside it while
it runs, and is added to the suite's log when it ends. Exit code 0 when everything passed.
Works on Windows, macOS and Linux.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import importlib
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"
# minutes after which a step is stopped: a quick one, and a slow one (several times what the longest takes)
LIMIT_MIN = (25.0, 90.0)

# name, folder, steps: (label, args after the Python, needs pytest, slow)
SUITES = [
    ("astrocore", "astrocore", [("unit tests", ["-m", "pytest", "-q", "tests"], True, False)]),
    ("deepskyproc", "deepskyproc", [("unit checks", ["tests/unit_check.py"], False, False),
                                    ("flat's edges", ["tests/flat_edges_check.py"], False, False),
                                    ("a mono camera's filters", ["-m", "pytest", "-q", "tests/test_channels.py"], True, False),
                                    ("changing the look", ["-m", "pytest", "-q", "tests/test_adjust.py"], True, False),
                                    ("finishing a run again", ["-m", "pytest", "-q", "tests/test_refinish.py"], True, False),
                                    ("the list command", ["-m", "pytest", "-q", "tests/test_list.py"], True, False),
                                    ("the unstretched pictures", ["-m", "pytest", "-q", "tests/test_linear.py"], True, False),
                                    ("a mosaic's panels", ["-m", "pytest", "-q", "tests/test_panels.py"], True, False),
                                    ("end-to-end (synthetic)", ["tests/synthetic_check.py"], False, True),
                                    ("FITS/JPEG/video inputs", ["tests/inputs_check.py"], False, True),
                                    ("gear check", ["tests/gear_check.py"], False, True)]),
    ("cometproc", "cometproc", [("unit tests", ["-m", "pytest", "-q", "tests", "--ignore=tests/test_synthetic.py"],
                                 True, False),
                                ("end-to-end (synthetic)", ["-m", "pytest", "-q", "tests/test_synthetic.py"], True, True)]),
    ("astroplan", "astroplan", [("unit tests", ["-m", "pytest", "-q", "tests"], True, False)]),
    ("planetproc", "planetproc", [("unit tests", ["-m", "pytest", "-q", "tests", "--ignore=tests/test_combine.py"],
                                   True, False),
                                  ("combined results", ["-m", "pytest", "-q", "tests/test_combine.py"], True, True),
                                  ("end-to-end (synthetic)", ["tests/synthetic_check.py"], False, True)]),
    ("sample_data", "sample_data", [("sample library builds", ["-m", "pytest", "-q", "test_sample_data.py"], True, False)]),
    ("dev", "dev", [("comparison tool and packaging", ["-m", "pytest", "-q", "tests"], True, False)]),
    ("solarproc", "solarproc", [("unit tests", ["-m", "pytest", "-q", "tests"], True, False),
                                ("end-to-end (synthetic)", ["tests/synthetic_check.py"], False, True),
                                ("H-alpha (synthetic)", ["tests/halpha_check.py"], False, True)]),
    ("lunarproc", "lunarproc", [("unit tests", ["-m", "pytest", "-q", "tests"], True, False),
                                ("end-to-end (synthetic)", ["tests/synthetic_check.py"], False, True)]),
    ("eclipseproc", "eclipseproc", [("ephemeris", ["tests/ephem_check.py"], False, False),
                                    ("interface", ["tests/interface_check.py"], False, False),
                                    ("calibration", ["tests/calibration_check.py"], False, False),
                                    ("phase composite", ["tests/composite_check.py"], False, False),
                                    ("phase composite, short lens", ["tests/composite_check.py", "--small"], False,
                                     False),
                                    ("small discs", ["tests/small_disc_check.py"], False, False),
                                    ("phase groups", ["tests/phase_groups_check.py"], False, False),
                                    ("phases stacked on the Sun", ["tests/sun_align_check.py"], False, False),
                                    ("phase with a doubtful Moon", ["tests/doubtful_moon_check.py"], False, False),
                                    ("solar sessions by date", ["tests/solar_date_check.py"], False, False),
                                    ("float32 retry work arrays", ["tests/retry_precision_check.py"], False, False),
                                    ("HDR render helpers", ["tests/render_check.py"], False, False),
                                    ("HDR Moon track", ["tests/align_track_check.py"], False, False),
                                    ("HDR Moon limb fits", ["tests/moon_radius_check.py"], False, False),
                                    ("HDR exposure factors", ["tests/exposure_factors_check.py"], False, False),
                                    ("HDR gain fields near the Moon", ["tests/gain_limb_check.py"], False, False),
                                    ("HDR merge taper", ["tests/merge_taper_check.py"], False, False),
                                    ("HDR noisy run weight", ["tests/noisy_run_check.py"], False, False),
                                    ("HDR Moon rim", ["tests/moon_rim_check.py"], False, False),
                                    ("HDR Moon edge blur", ["tests/moon_edge_check.py"], False, False),
                                    ("HDR Moon centre refinement", ["tests/moon_centre_check.py"], False, False),
                                    ("HDR Moon edge report", ["tests/moon_edge_report_check.py"], False, False),
                                    ("HDR brightness picture", ["tests/matching_picture_check.py"], False, False),
                                    ("HDR Moon direction", ["tests/moon_direction_check.py"], False, False),
                                    ("HDR Moon direction, two sources", ["tests/direction_choice_check.py"], False, False),
                                    ("HDR stacking memory", ["tests/stack_memory_check.py"], False, False),
                                    ("Workers of each step", ["tests/workers_check.py"], False, False),
                                    ("HDR runs' fade-in", ["tests/fade_in_check.py"], False, False),
                                    ("HDR earthshine Moon", ["tests/moon_match_check.py"], False, False),
                                    ("HDR within-run alignment", ["tests/within_run_check.py"], False, False),
                                    ("HDR corona", ["tests/hdr_check.py"], False, True),
                                    ("HDR corona on a tripod", ["tests/hdr_check.py", "--tripod"], False, True),
                                    ("HDR corona, short lens", ["tests/hdr_check.py", "--small"], False, True),
                                    ("bursts in the timelapse", ["tests/burst_steps_check.py"], False, False),
                                    ("contact places", ["tests/contact_place_check.py"], False, False),
                                    ("contact pictures", ["tests/contact_pictures_check.py"], False, False),
                                    ("time zone of the labels", ["tests/clock_zone_check.py"], False, False),
                                    ("contact photographs in the videos", ["tests/totality_hold_check.py"], False, False),
                                    ("contact pictures in the videos", ["tests/contact_video_check.py"], False, False),
                                    ("diamond ring pictures", ["tests/diamond_check.py"], False, False),
                                    ("streamers look", ["tests/streamers_check.py"], False, False),
                                    ("timelapse", ["tests/timelapse_check.py"], False, True),
                                    ("timelapse, short lens", ["tests/timelapse_check.py", "--small"], False, True),
                                    ("real-time video: its parts", ["tests/realtime_check.py"], False, False),
                                    ("real-time video", ["tests/realtime_check.py", "--video"], False, True),
                                    ("annular eclipse", ["tests/annular_check.py"], False, True),
                                    ("JPEG, TIFF and FITS frames", ["tests/formats_check.py"], False, True),
                                    ("an eclipse on a tripod", ["tests/annular_check.py", "--case", "tripod"], False,
                                     True),
                                    ("an annular eclipse through a short lens", ["tests/annular_check.py", "--case",
                                                                                 "small"], False, True),
                                    ("lunar eclipse", ["tests/lunar_check.py"], False, True),
                                    ("gear check", ["tests/gear_check.py"], False, True),
                                    ("site from GPS", ["tests/site_gps_check.py"], False, True),
                                    ("saved sites from GPS", ["tests/site_saved_check.py"], False, True),
                                    ("eclipse type from frames", ["tests/eclipse_type_check.py"], False, False),
                                    ("mirroring check", ["tests/mirror_check.py"], False, True),
                                    ("mixed dates in a folder", ["tests/mixed_dates_check.py"], False, True),
                                    ("focal length per frame", ["tests/frame_focal_check.py"], False, True),
                                    ("end-to-end (synthetic)", ["tests/synthetic_check.py"], False, True),
                                    ("end-to-end (realistic)", ["tests/realistic_check.py"], False, True)]),
    ("astrogui", "astrogui", [("core checks", ["tests/core_check.py"], False, False),
                              ("the suite's version", ["tests/suite_check.py"], False, False),
                              ("window checks", ["tests/ui_smoke.py"], False, False),
                              ("whole window (real Qt)", ["tests/window_check.py"], False, False),
                              ("gear in Results", ["tests/gearinfo_check.py"], False, False),
                              ("rename migration", ["tests/rename_check.py"], False, False),
                              ("Help documents and links", ["tests/help_check.py"], False, False),
                              ("window fits the screen", ["tests/fit_check.py"], False, False),
                              ("Planner tab (real Qt)", ["tests/planner_check.py"], False, False),
                              ("Gear tab (real Qt)", ["tests/gear_check.py"], False, False),
                              ("Site tab", ["tests/site_check.py"], False, False),
                              ("wheel over fields (real Qt)", ["tests/wheel_check.py"], False, False),
                              ("log keeps lines (real Qt)", ["tests/log_check.py"], False, False),
                              ("command line (real Qt)", ["tests/console_check.py"], False, False),
                              ("frame browser (real Qt)", ["tests/frames_check.py"], False, False),
                              ("a target over time (real Qt)", ["tests/overtime_check.py"], False, False),
                              ("a run's buttons on one line (real Qt)", ["tests/runrow_check.py"], False, False),
                              ("a run's files in their groups (real Qt)", ["tests/outputs_check.py"], False, False),
                              ("pause, reorder and start time (real Qt)", ["tests/hold_check.py"], False, False),
                              ("setup launcher", ["tests/launcher_check.py"], False, False),
                              ("programs outside get the system's libraries (real Qt)", ["tests/outsideenv_check.py"], False, False),
                              ("setup builds the program", ["tests/exe_check.py"], False, False),
                              ("the licences of what is packed", ["tests/licences_check.py"], False, False),
                              ("a downloaded release sets up its tools", ["tests/release_check.py"], False, False),
                              ("outputs easy to find", ["tests/results_check.py"], False, False),
                              ("the results gallery (real Qt)", ["tests/gallery_check.py"], False, False),
                              ("adjust a finished picture (real Qt)", ["tests/adjust_check.py"], False, False),
                              ("linear pictures to finish by hand (real Qt)", ["tests/linear_check.py"], False, False),
                              ("Guide me's questions (real Qt)", ["tests/guide_check.py"], False, False),
                              ("what opens when a run ends (real Qt)", ["tests/ending_check.py"], False, False),
                              ("compare two runs (real Qt)", ["tests/compare_check.py"], False, False),
                              ("optics history (real Qt)", ["tests/history_check.py"], False, False),
                              ("one photo library (real Qt)", ["tests/library_check.py"], False, False),
                              ("setup check (doctor)", ["tests/doctor_check.py"], False, False),
                              ("bug-report bundle", ["tests/bundle_check.py"], False, False),
                              ("free-space check before a run", ["tests/diskspace_check.py"], False, False),
                              ("photos in zip files", ["tests/unpacked_check.py"], False, False),
                              ("a stage far longer than usual", ["tests/stagewatch_check.py"], False, False),
                              ("a notice when a run ends, and time estimates", ["tests/runnotice_check.py"], False, False),
                              ("export for posting", ["tests/postexport_check.py"], False, False),
                              ("the update notice's rules", ["tests/updatecheck_check.py"], False, False),
                              ("CPU and memory in the status bar (real Qt)", ["tests/usage_check.py"], False, False),
                              ("resume the queue after quitting (real Qt)", ["tests/resume_check.py"], False, False),
                              ("same run again? (real Qt)", ["tests/duplicate_check.py"], False, False),
                              ("contact sheet: why a frame was rejected (real Qt)", ["tests/contactsheet_check.py"], False, False),
                              ("a click on a picture's known objects (real Qt)", ["tests/chartobjects_check.py"], False, False),
                              ("the file viewer: results opened in a tab each (real Qt)", ["tests/fileview_check.py"], False,
                               False),
                              ("adjustable columns (real Qt)", ["tests/columns_check.py"], False, False),
                              ("Framing picture resizes (real Qt)", ["tests/framing_resize_check.py"], False, False),
                              ("UI polish: fits, idle panel, UI scale (real Qt)", ["tests/polish_check.py"], False,
                               False),
                              ("icons and empty views (real Qt)", ["tests/look_check.py"], False, False),
                              ("the window from the keyboard (real Qt)", ["tests/keyboard_check.py"], False, False),
                              ("GUI audit fixes (real Qt)", ["tests/audit_check.py"], False, False),
                              ("greyed out: what doesn't apply (real Qt)", ["tests/grey_check.py"], False, False),
                              ("settings' ranges and needs", ["tests/settinglimits_check.py"], False, False),
                              ("which copy can update itself", ["tests/updating_check.py"], False, False),
                              ("a download's update and the way back", ["tests/releaseupdate_check.py"], False, False),
                              ("Update AstroProc (real Qt)", ["tests/updatedialog_check.py"], False, False),
                              ("first-time-user UX audit fixes (real Qt)", ["tests/ux_audit_check.py"], False, False),
                              ("Add photos (real Qt)", ["tests/addphotos_check.py"], False, False),
                              ("library overview (real Qt)", ["tests/overview_check.py"], False, False),
                              ("picture check in Results (real Qt)", ["tests/diagnosis_check.py"], False, False),
                              ("disk use (real Qt)", ["tests/diskuse_check.py"], False, False),
                              ("night mode (real Qt)", ["tests/nightmode_check.py"], False, False),
                              ("how the window looks, against saved pictures (real Qt)", ["tests/screenshots_check.py"], False,
                               False),
                              ("the first-run check (real Qt)", ["tests/firstrun_check.py"], False, False),
                              ("real sample photos: the download, its failures, the marks and the dialog", ["tests/realsample_check.py"], False, False),
                              ("first-run tour and the sample run (real Qt)", ["tests/tour_check.py"], False, False)]),
]
# quick steps that --quick runs only with --thorough, because others back them up: on GitHub on main, on Sundays and by
# hand, not on every push (#1636). A pytest test joins them with @pytest.mark.thorough. Beside each: what runs on every push
THOROUGH = {("astrogui", "the first-run check (real Qt)")}          # tour_check.py; First run on Windows runs the real one
# suites whose tests rely on fork(): they run on Linux/macOS (and on GitHub), not on Windows.
# None at present (eclipseproc's tests start fresh workers on every system).
POSIX_ONLY: set[str] = set()
# Suites without a .venv borrow one from a tool. The sample DNG check needs rawpy and exifread.
BORROW = {"astrocore": ["deepskyproc", "cometproc"], "sample_data": ["deepskyproc", "cometproc"],
          "dev": ["deepskyproc", "planetproc"]}
# seconds that the longer steps take on GitHub's Linux runner, roughly: only their order matters, the longest start first.
# A step that isn't here counts as SHORT (or SLOW), so a stale number costs a little time and nothing else
SECONDS = {("astrocore", "unit tests"): 210, ("planetproc", "unit tests"): 200, ("dev", "comparison tool and packaging"): 120,
           ("deepskyproc", "unit checks"): 70, ("astrogui", "the first-run check (real Qt)"): 50, ("astroplan", "unit tests"): 45,
           ("cometproc", "unit tests"): 45, ("deepskyproc", "flat's edges"): 30, ("eclipseproc", "streamers look"): 25,
           ("astrogui", "night mode (real Qt)"): 25, ("solarproc", "unit tests"): 25, ("eclipseproc", "phase composite"): 23,
           ("sample_data", "sample library builds"): 20, ("astrogui", "Planner tab (real Qt)"): 18,
           ("deepskyproc", "a mosaic's panels"): 17, ("eclipseproc", "phases stacked on the Sun"): 17,
           ("astrogui", "first-run tour and the sample run (real Qt)"): 17, ("lunarproc", "unit tests"): 16,
           ("eclipseproc", "annular eclipse"): 440, ("eclipseproc", "an eclipse on a tripod"): 320,
           ("eclipseproc", "JPEG, TIFF and FITS frames"): 220, ("eclipseproc", "an annular eclipse through a short lens"): 210,
           ("eclipseproc", "timelapse"): 190, ("eclipseproc", "focal length per frame"): 180,
           ("deepskyproc", "end-to-end (synthetic)"): 170, ("eclipseproc", "real-time video"): 145,
           ("eclipseproc", "lunar eclipse"): 140, ("eclipseproc", "gear check"): 140, ("eclipseproc", "mirroring check"): 140,
           ("eclipseproc", "HDR corona on a tripod"): 105, ("eclipseproc", "HDR corona"): 100}
SHORT, SLOW = 5, 60
# test files that run inside another one, so no step names them
RUN_BY_ANOTHER = {"cometproc/tests/synthetic_check.py": "tests/test_synthetic.py loads it"}


def unlisted_tests() -> list[str]:
    """Test files (test_*.py, *_check.py) that no step of SUITES runs, as 'folder/path'.

    A step covers a file when it names it, or when it runs pytest on the whole tests folder (which
    collects test_*.py, not the *_check.py scripts). This is how three finished tests went unrun
    for a while: planetproc and the sample data list their files one by one."""
    out = []
    for _name, sub, steps in SUITES:
        base = HERE / sub
        named = {a for _, args, _, _ in steps for a in args}
        whole_folder = any(a == "tests" for a in named)
        found = []
        for d in (base / "tests", base):
            if d.is_dir():
                found += [f for f in d.iterdir() if f.suffix == ".py" and
                          (f.name.startswith("test_") or f.name.endswith("_check.py"))]
        for f in sorted(set(found)):
            rel = f.relative_to(base).as_posix()
            if rel in named or f"{sub}/{rel}" in RUN_BY_ANOTHER:
                continue
            if whole_folder and f.name.startswith("test_") and f.parent.name == "tests":
                continue
            out.append(f"{sub}/{rel}")
    return out


def venv_python(folder: Path) -> Path:
    return folder / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")


def _runs(argv: list[str]) -> bool:
    try:
        return subprocess.run(argv + ["-c", "import sys"], capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def system_python() -> list[str]:
    if WINDOWS:
        py = shutil.which("py")
        if py:
            for ver in ("-3.13", "-3.12", "-3.11", "-3"):
                if _runs([py, ver]):
                    return [py, ver]
        for name in ("python", "python3"):
            exe = shutil.which(name)
            if exe and "WindowsApps" not in exe and _runs([exe]):
                return [exe]
    return [sys.executable]


def python_for(name: str, folder: Path, override: str | None) -> tuple[list[str], str]:
    if override:
        return [override], "--python"
    vp = venv_python(folder)
    if vp.exists():
        return [str(vp)], f"{folder.name}/.venv"
    for other in BORROW.get(name, []):
        vp = venv_python(HERE / other)
        if vp.exists():
            return [str(vp)], f"{other}/.venv"
    py = system_python()
    return py, " ".join([Path(py[0]).name] + py[1:])


def missing_requirements(py: list[str], folder: Path) -> list[str]:
    """Packages from the tool's requirements.txt that this Python hasn't installed."""
    try:
        lines = (folder / "requirements.txt").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    dists = []
    for ln in lines:
        ln = ln.split("#", 1)[0].strip()
        if ln and not ln.startswith("-"):
            dist = re.split(r"[<>=!~;\[ ]", ln, maxsplit=1)[0].strip()
            if dist:
                dists.append(dist)
    dists = list(dict.fromkeys(dists))     # once each: a name repeats with different markers
    if not dists:
        return []
    code = ("import sys; from importlib.metadata import version, PackageNotFoundError\n"
            "def has(d):\n"
            "    try: version(d); return True\n"
            "    except PackageNotFoundError: return False\n"
            "print(' '.join(d for d in sys.argv[1:] if not has(d)))")
    try:
        r = subprocess.run(py + ["-c", code] + dists, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return []
    return r.stdout.split() if r.returncode == 0 else []


def summary_line(text: str) -> str:
    """The line that says how it went: pytest's 'N passed ...' or a check script's last line."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for ln in reversed(lines):
        if re.search(r"\b\d+ (passed|failed|error)", ln):
            return ln.strip("= ")
    return lines[-1] if lines else "(no output)"


def skips_in(text: str) -> list[str]:
    """What a step left out: each check script's 'SKIP: reason' lines, and pytest's 'N skipped'.

    A check that can't do its work (no PySide6, no astroplan environment, no sample library) says
    so on a line starting 'SKIP:' and exits 0; counted as passed, a broken install would look green.
    What is meant for another system says so with a reason that starts 'platform:', in both, and isn't
    counted (#1429, #1600)."""
    out = [ln.strip()[5:].strip() for ln in text.splitlines() if ln.strip().startswith("SKIP:")]
    out = [why for why in out if not why.startswith("platform:")]
    for ln in reversed([ln for ln in text.splitlines() if ln.strip()]):
        m = re.search(r"\b(\d+) skipped\b", ln)
        if m and re.search(r"\b\d+ (passed|failed|error)", ln):
            n = int(m.group(1)) - sum(int(k) for k in re.findall(r"^SKIPPED \[(\d+)\] .*?: platform: ", text, re.M))
            if n > 0:
                out.append(f"{n} pytest test{'s' if n != 1 else ''} skipped (pytest -rs says why)")
            break
    return out


def failure_lines(text: str, last: int = 25) -> list[str]:
    """What to print of a failed step: the end of its output, and before that every earlier line that says which
    check failed ('FAIL what', pytest's 'FAILED file::test'), which a long script leaves far behind (#1111)."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    early = [ln for ln in lines[:-last] if re.match(r"\s*(FAIL\s|FAILED \S+::)", ln)]
    return early + (["..."] if early else []) + lines[-last:]


TEMP_PREFIX = "astroproc-t-"        # each step's folder in the system's temporary folder (short: Windows' paths end at 260)
KEEP_DAYS = 7


def _remove(folder: Path) -> bool:
    """A folder with all that is in it; whether it is gone. What is read-only (git's files are) is made writable first,
    and links are taken away without a look at what they lead to. A file can stay open for a moment after a step has
    ended, and Windows doesn't remove it until then: tried again."""
    top = os.path.abspath(folder)

    def writable(remove, path, _error):
        for p in (os.path.dirname(path), path):
            inside = p == top or os.path.abspath(p).startswith(top + os.sep)
            if inside and not os.path.islink(p) and not _is_junction(p):
                with contextlib.suppress(OSError):
                    os.chmod(p, stat.S_IMODE(os.lstat(p).st_mode) | stat.S_IRWXU)
        if remove in (os.unlink, os.remove, os.rmdir):
            with contextlib.suppress(OSError):              # what stays doesn't keep the rest from going
                remove(path)

    how = {"onexc": writable} if sys.version_info >= (3, 12) else {"onerror": writable}
    for wait in (0, 1, 3):
        time.sleep(wait)
        with contextlib.suppress(OSError):
            shutil.rmtree(folder, **how)
        if not os.path.lexists(folder):
            return True
    return False


def _is_junction(path: str) -> bool:
    """Windows' other kind of link to a folder."""
    try:
        return getattr(os.lstat(path), "st_reparse_tag", 0) == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)
    except OSError:
        return False


def step_folder(env: dict | None) -> tuple[Path, dict]:
    """A new temporary folder for one step, and the environment that sends its temporary files there: many tests leave
    theirs behind (#1601)."""
    folder = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX))
    return folder, dict(os.environ if env is None else env, TMPDIR=str(folder), TEMP=str(folder), TMP=str(folder))


def remove_old_folders(days: float = KEEP_DAYS) -> None:
    """What steps that failed left in earlier runs, once it is this old. Only folders that step_folder names."""
    for f in Path(tempfile.gettempdir()).glob(TEMP_PREFIX + "*"):
        with contextlib.suppress(OSError):
            if f.is_dir() and not f.is_symlink() and time.time() - f.stat().st_mtime > days * 86400:
                _remove(f)


def _processes() -> list[tuple[int, int, float, str]]:
    """Every process on this computer: (its number, its parent's, when it started, its command line). Empty when the
    system won't say. The start is told only on Windows (_family)."""
    if WINDOWS:
        argv = ["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-CimInstance "
                "Win32_Process | ForEach-Object { \"$($_.ProcessId) $($_.ParentProcessId) $($_.CreationDate.Ticks) $($_.Name) "
                "$($_.CommandLine)\" }"]
    else:
        argv = ["ps", "-A", "-ww", "-o", "pid=,ppid=,args="]            # -ww: whole command lines, however narrow the terminal
    try:
        text = subprocess.run(argv, capture_output=True, encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    out = []
    for ln in text.splitlines():
        m = re.match(r"\s*(\d+)\s+(\d+)\s+" + (r"(\d+)\s+" if WINDOWS else "()") + r"(\S.*)", ln)
        if m:
            out.append((int(m[1]), int(m[2]), float(m[3] or 0), m[4]))
    return out


def _family(pid: int) -> list[tuple[int, int, float, str]]:
    """A process and all that it started, and those started in turn, as far as the system still knows. Windows gives a
    number out again and doesn't correct the parent's number of what is left: only what started after its parent is
    that parent's, so that nobody else's program is taken for the step's."""
    every = {r[0]: r for r in _processes()}
    inside = {pid} & set(every)
    while more := {p for p, (_, parent, began, _) in every.items()
                   if p not in inside and parent in inside and began >= every[parent][2]}:
        inside |= more
    return [every[p] for p in sorted(inside)]


def _stop(p: subprocess.Popen) -> list[str]:
    """End a step with all that it started. Returns what was running, a line each: it often says what the step waited
    for (#1590)."""
    first = family = _family(p.pid)
    for _ in range(3):                          # (again for what was started in the meantime)
        for pid in {p.pid, *(r[0] for r in family)} if p.poll() is None else {r[0] for r in family}:
            try:
                os.kill(pid, signal.SIGTERM if WINDOWS else signal.SIGKILL)     # (Windows: it ends at once, too)
            except OSError:
                pass                                                            # ended already
        try:
            p.wait(timeout=10)
            break
        except subprocess.TimeoutExpired:       # Windows can keep one that is stuck on its way out: go on without it
            family = _family(p.pid)
    return [f"{pid} (from {parent}) {cmd}" for pid, parent, _, cmd in first]


_RUNNING: set[subprocess.Popen] = set()


def _stop_all() -> None:
    """Ctrl+C: every step that runs is ended, with all that it started."""
    for p in list(_RUNNING):
        _stop(p)


def run_step(py: list[str], args: list[str], cwd: Path, log: Path, env: dict | None,
             limit_min: float = 0.0) -> tuple[int, str, float]:
    """One step, its output written to the log as it comes. (exit code, output, seconds). One that hasn't ended after
    limit_min minutes (0: no limit) is stopped with all that it started, and its output says so. The output goes to the
    file itself, not through a pipe: a pipe ends only when everything that the step started has ended (#1590)."""
    if args[:2] == ["-m", "pytest"]:
        args = [*args, "-rs"]                       # each skip's reason, which skips_in reads
    t0 = time.time()
    with open(log, "ab") as fh:
        fh.write(f"$ {' '.join(py + args)}   (in {cwd})\n".encode("utf-8", "replace"))
        fh.flush()
        start = fh.tell()
        p = subprocess.Popen([*py, "-u", *args], cwd=cwd, env=env, stdout=fh, stderr=subprocess.STDOUT)      # -u: all it said is there
        _RUNNING.add(p)
        try:
            code = p.wait(timeout=limit_min * 60 or None)
        except subprocess.TimeoutExpired:
            code = 1
            running = _stop(p)
            said = ["What was running:", *(f"      {r}" for r in running)] if running else []
            said.append(f"FAIL  not ended after {limit_min:g} minutes: stopped, with all that it had started")
            with open(log, "ab") as end:            # (after whatever it wrote last)
                end.write(("\n" + "\n".join(said) + "\n").encode("utf-8", "replace"))
        except BaseException:                       # Ctrl+C: nothing of it goes on
            _stop(p)
            raise
        finally:
            _RUNNING.discard(p)
    if code < 0:                                    # (Linux and macOS: what it wrote last doesn't say why)
        with open(log, "ab") as end:
            end.write(f"\n{_ended_by(-code)}\n".encode())
    with open(log, "rb") as fh:
        fh.seek(start)
        out = fh.read().decode("utf-8", errors="replace").replace("\r\n", "\n")
    with open(log, "ab") as fh:
        fh.write(f"\n[exit {code}]\n\n".encode())
    return code, out, time.time() - t0


def _ended_by(number: int) -> str:
    """The line for a step that a signal ended: the system sends SIGKILL to a program when the memory runs out (#1777)."""
    name = signal.Signals(number).name if number in {s.value for s in signal.Signals} else f"signal {number}"
    why = ": the computer probably ran out of memory. Run it alone, or with a smaller --jobs" if name == "SIGKILL" else ""
    return f"FAIL  ended from outside ({name}){why}"


def _print_anything() -> None:
    """Characters the output can't show (a file or pipe on Windows is cp1252) are printed as '?': a failed
    check's text must not stop the run (#1116)."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


def main(argv: list[str] | None = None) -> int:
    _print_anything()
    args = _parse(argv)
    only = {s.strip().lower() for s in args.only.split(",") if s.strip()}
    unknown = only - {s[0] for s in SUITES}
    if unknown:
        print(f"unknown suite(s): {', '.join(sorted(unknown))}")
        return 2
    logs = HERE / "_test_logs" / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    logs.mkdir(parents=True, exist_ok=True)
    remove_old_folders()
    env = _test_env(logs, args.quick)

    results = []          # (suite, step, status, detail, seconds)
    steps = []
    if not only:
        loose = unlisted_tests()
        if loose:
            results.append(("runner", "every test listed", "FAILED", "not run by any step: " + ", ".join(loose), 0.0))
            print("\n== runner   FAILED: test files no step runs (add them to SUITES): " + ", ".join(loose))
    for name, sub, its in SUITES:
        if not only or name in only:
            steps += _plan_suite(name, HERE / sub, its, args, results)
    cores, memory = _this_computer()
    jobs = args.jobs or cores
    if jobs > 1:
        print(f"\n{len(steps)} steps, side by side on {jobs} threads and {memory:.0f} GB of memory (--jobs 1: one at a time)\n", flush=True)
        _step_back()
    t0 = time.time()
    _run_steps(steps, jobs, memory, env, logs, args.limit, results)
    print(f"\n{len(steps)} steps in {(time.time() - t0) / 60:.1f} minutes")
    return _verdict(results, args, logs)


def _parse(argv: list[str] | None) -> argparse.Namespace:
    """The command line; a --python given as a path made absolute, since each suite runs in its own
    folder (not resolve(): a venv's python is a link)."""
    ap = argparse.ArgumentParser(description="Run every tool's tests.")
    ap.add_argument("--quick", action="store_true", help="skip the slow end-to-end runs")
    ap.add_argument("--thorough", action="store_true",
                    help="with --quick: also the slowest quick tests, which others back up (GitHub runs them on main, "
                         "on Sundays and by hand)")
    ap.add_argument("--only", default="", help="comma-separated suites: " + ", ".join(s[0] for s in SUITES))
    ap.add_argument("--python", default=None, help="use this Python for every suite")
    ap.add_argument("--install-pytest", action="store_true", help="pip install pytest where it's missing")
    ap.add_argument("--allow-skips", action="store_true",
                    help="exit 0 even when checks skipped part of their work (they are still listed)")
    ap.add_argument("--limit", type=float, default=None, metavar="MINUTES",
                    help=f"stop a step that hasn't ended after this long and go on with the next; 0: never "
                         f"(default: {LIMIT_MIN[0]:g}, or {LIMIT_MIN[1]:g} for a slow step)")
    ap.add_argument("--jobs", type=int, default=0, metavar="N",
                    help="processor threads that steps running side by side share; 1: one step at a time, as "
                         "listed (default: all but one in eight, and only as many steps as fit in the free memory)")
    args = ap.parse_args(argv)
    if args.jobs < 0:
        ap.error("--jobs: 1 or more")
    if args.python and os.sep in args.python.replace("/", os.sep) and Path(args.python).exists():
        args.python = os.path.abspath(args.python)
    return args


DEAD_PROXY = "http://127.0.0.1:9"     # nothing listens there: a request fails at once


def offline(env: dict) -> dict:
    """The environment with every web request sent to a dead address, those to this computer aside (tests start servers of
    their own). A test that needs a website fails, and none waits for one (#1631)."""
    here = "localhost,127.0.0.1,::1"
    return dict(env, HTTPS_PROXY=DEAD_PROXY, HTTP_PROXY=DEAD_PROXY, https_proxy=DEAD_PROXY, http_proxy=DEAD_PROXY,
                NO_PROXY=here, no_proxy=here)


def _step_back() -> None:
    """Below normal priority, which the steps take over: other programs come first."""
    _astrocore("workers").step_back()


def _test_env(logs: Path, quick: bool) -> dict:
    """The tests' environment: UTF-8, the shared code's folder, offscreen Qt, no websites, and an observing
    site file that doesn't exist, so the tests never read this computer's."""
    env = dict(offline(dict(os.environ)), PYTHONIOENCODING="utf-8", PYTHONUTF8="1", ASTROCORE_PATH=str(HERE / "astrocore"),
               QT_QPA_PLATFORM="offscreen", ASTROGUI_NO_OPEN="1")
    env.setdefault("OMP_NUM_THREADS", "2")
    if WINDOWS:     # offscreen Qt finds no fonts by itself there (astrogui/tests/realfonts.py)
        env.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
    # the tests never read the observing site on this computer (_tools\astro_site.json)
    env["ASTRO_SITE"] = str(logs / "no_astro_site.json")
    if quick:
        env["ASTRO_TESTS_QUICK"] = "1"    # tests may try fewer cases (cometproc's unrelated fields)
    return env


def _suite_python(name: str, folder: Path, args) -> tuple[list, str, str, str]:
    """(its Python, where that is, state, why not): a state other than "" says that the suite can't run here."""
    if not folder.is_dir():
        return [], "", "missing", f"no folder {folder}"
    if WINDOWS and name in POSIX_ONLY:
        print(f"{name}   skipped: its tests need Linux or macOS (GitHub runs them)")
        return [], "", "skipped", "Linux/macOS only (runs on GitHub)"
    py, where = python_for(name, folder, args.python)
    gone = missing_requirements(py, folder) if not args.python and "/.venv" not in where else []
    if not gone:
        return py, where, "", ""
    fix = ("Windows\\setup.bat" if WINDOWS else "macOS/setup.command" if sys.platform == "darwin" else "./Linux/setup.sh")
    why = f"no .venv, and {where} lacks {', '.join(gone)}: run {fix} in the AstroProc folder (above _tools) to set up every tool"
    print(f"{name}   NOT RUN: {why}")
    return py, where, "not run", why


def _steps_left_out(name: str, steps: list, args) -> set[str]:
    """The labels of the steps that --quick leaves out, unless --thorough asks for them."""
    if not args.quick:
        return set()
    return {st[0] for st in steps if st[3] or (not args.thorough and (name, st[0]) in THOROUGH)}


def _needs_pytest(py: list, name: str, label: str, results: list) -> None:
    cmd = " ".join(f'"{a}"' if " " in a else a for a in py) + " -m pip install pytest"
    results.append((name, label, "not run", f"pytest missing: {cmd}  (or --install-pytest)", 0.0))


def _plan_suite(name: str, folder: Path, steps: list, args, results: list) -> list[Step]:
    """One tool's steps to run, with its own Python; each has its place in `results`. A suite whose folder
    is missing, that can't run on this system, or whose Python lacks its requirements is listed
    as such, and so is a step that is left out."""
    py, where, state, why = _suite_python(name, folder, args)
    if state:
        results.append((name, "", state, why, 0.0))
        return []
    less = args.quick and not args.thorough
    out_of = _steps_left_out(name, steps, args)
    run = [st for st in steps if st[0] not in out_of]
    ready = not any(st[2] for st in run) or _pytest_ready(py, where, args)
    xdist = ready and any(st[1][:2] == ["-m", "pytest"] for st in run) and _has(py, "xdist")
    out = []
    for label, step_args, needs_pytest, slow in steps:
        if label in out_of:
            results.append((name, label, "skipped", "--quick", 0.0))
        elif needs_pytest and not ready:
            _needs_pytest(py, name, label, results)
        else:
            is_pytest = step_args[:2] == ["-m", "pytest"]
            more = ["-m", "not thorough"] if is_pytest and less else []
            out.append(Step(len(results), name, label, py, [*step_args, *more], folder, slow, xdist and is_pytest))
            results.append((name, label, "not run", "", 0.0))
    if not ready:
        print(f"{name}   its pytest steps are NOT RUN: pytest isn't installed for {where} (run again with --install-pytest)")
    left = len(steps) - len(run)
    print(f"{name:<12} {len(out)} step{'s' if len(out) != 1 else ''}   (Python: {where}" + (f"; {left} left out by --quick)" if left else ")"))
    return out


def _has(py: list[str], module: str) -> bool:
    return subprocess.run(py + ["-c", f"import {module}"], capture_output=True).returncode == 0


def _pytest_ready(py: list, where: str, args) -> bool:
    """Whether pytest is there for this Python, installing it first with --install-pytest."""
    if args.install_pytest and not (_has(py, "pytest") and _has(py, "xdist")):
        print(f"   installing pytest into {where} ...")
        subprocess.run(py + ["-m", "pip", "install", "-q", "pytest", "pytest-xdist"])    # (not offline, as the tests are)
    return _has(py, "pytest")


class Step(NamedTuple):
    at: int                 # its place in the results
    suite: str
    label: str
    py: list
    args: list
    folder: Path
    slow: bool
    xdist: bool             # pytest can run its tests side by side


def need(step: Step, cores: int) -> tuple[int, float]:
    """(processor threads, GB of memory) that a step takes of this computer's, when `cores` threads are shared out.
    pytest: a process for each thread, but not all of them for one suite: its last test often runs alone. A slow check
    runs a tool's whole pipeline: measured at 2 GB with one worker (eclipseproc's), and more for each further one."""
    if step.xdist:
        n = max(1, min(8, cores // 2))
        return n, 0.7 * n
    if step.slow:
        n = max(1, min(4, cores // 4))
        return n, 2.0 + 0.4 * n
    return 1, 0.7


class _Room:
    """What the steps that run may still take. One step always may start, whatever it needs."""

    def __init__(self, cores: int, memory: float):
        self.cores, self.memory, self.running = cores, memory, 0

    def take(self, cores: int, memory: float) -> bool:
        if self.running and (cores > self.cores or memory > self.memory):
            return False
        self.cores, self.memory, self.running = self.cores - cores, self.memory - memory, self.running + 1
        return True

    def give(self, cores: int, memory: float) -> None:
        self.cores, self.memory, self.running = self.cores + cores, self.memory + memory, self.running - 1


def _astrocore(module: str):
    """One of astrocore's modules that need nothing installed."""
    where = str(Path(__file__).resolve().parent / "astrocore")
    if where not in sys.path:
        sys.path.append(where)
    return importlib.import_module("astrocore." + module)


def _this_computer() -> tuple[int, float]:
    """(threads, GB of free memory) to use: as the tools do, with some of both left for whoever uses the computer."""
    resources = _astrocore("resources")
    n = os.cpu_count() or 2
    free = resources.available_ram()
    return n - n // 8, resources.memory_to_use(free) / 1e9 if free else 8.0


def _expected(step: Step) -> float:
    return SECONDS.get((step.suite, step.label), SLOW if step.slow else SHORT)


def _run_steps(steps: list[Step], jobs: int, memory: float, env: dict, logs: Path, limit: float | None, results: list) -> None:
    """Every step, side by side while `jobs` threads and `memory` GB hold them, the longest first. Each result goes to
    its place in `results`."""
    room, done = _Room(jobs, memory), threading.Condition()
    waiting = sorted(steps, key=_expected, reverse=True) if jobs > 1 else list(steps)
    broken: list[BaseException] = []

    def run(step: Step, share: tuple[int, float]) -> None:
        try:
            result = _run_apart(step, share[0], jobs, env, logs, LIMIT_MIN[step.slow] if limit is None else limit)
            results[step.at] = result
        except BaseException as e:  # noqa: BLE001 - raised again in the main thread
            broken.append(e)
        with done:
            room.give(*share)
            done.notify()

    try:
        while (waiting or room.running) and not broken:
            with done:
                for step in list(waiting):
                    share = need(step, jobs)
                    if room.take(*share):
                        waiting.remove(step)
                        threading.Thread(target=run, args=(step, share), daemon=True).start()
                done.wait(0.5)                      # (a wait without an end doesn't hear Ctrl+C on Windows)
    except BaseException:
        _stop_all()
        raise
    if broken:
        _stop_all()
        raise broken[0]


def _run_apart(step: Step, threads: int, jobs: int, env: dict, logs: Path, limit: float) -> tuple:
    """One step with a log of its own, which is added to its suite's when it has ended."""
    args = [*step.args]
    if jobs > 1:
        # a tool in the step starts as many workers as it would on a computer of this size (Python 3.13 and newer)
        env = dict(env, PYTHON_CPU_COUNT=str(max(2, threads)))
    if step.xdist and threads > 1 and "-n" not in env.get("PYTEST_ADDOPTS", "").split():
        args += ["-n", str(threads)]
    own = logs / f"{step.suite}-{step.at:03d}.log"
    result = _run_one(step.suite, step.label, step.py, args, step.folder, own, env, limit)
    with _SAY, open(logs / f"{step.suite}.log", "ab") as whole:
        whole.write(own.read_bytes())
    own.unlink()
    return result


_SAY = threading.Lock()                 # one step's lines at a time, on the screen and in a suite's log


def _run_one(name: str, label: str, py: list, step_args, folder: Path, log: Path, env: dict | None,
             limit_min: float = 0.0) -> tuple:
    """One step run and said: (suite, step, status, detail, seconds). A step that passed but
    skipped part of its checks is INCOMPLETE; a failure prints what failed, the end of its output,
    and where its temporary files are."""
    temp, env = step_folder(env)
    try:
        code, out, secs = run_step(py, step_args, folder, log, env, limit_min)
    except BaseException:                           # Ctrl+C: nobody asked to keep them
        _remove(temp)
        raise
    kept = any(temp.iterdir()) if code else not _remove(temp)
    if code and not kept:
        _remove(temp)
    skipped = skips_in(out) if code == 0 else []
    status = "passed" if code == 0 and not skipped else "INCOMPLETE" if code == 0 else "FAILED"
    detail = summary_line(out) if not skipped else "skipped: " + "; ".join(skipped)
    said = [f"   {name + ':':<13}{label:<24} {status} in {secs:.0f} s: {detail}"]
    if code != 0:
        said += [f"      {ln}" for ln in failure_lines(out)]
    if kept:
        said.append(f"      Its temporary files {'are kept for a week' if code else 'could not all be removed'}: {temp}")
    with _SAY:
        print("\n".join(said), flush=True)
    return name, label, status, detail, secs


def _verdict(results: list, args, logs: Path) -> int:
    """The table of every step and the verdict; 1 when a step didn't pass, or skipped part of its
    checks without --allow-skips."""
    bad = [r for r in results if r[2] in ("FAILED", "missing", "not run")]
    incomplete = [r for r in results if r[2] == "INCOMPLETE"]
    print("\n" + "-" * 72)
    for suite, label, status, detail, _secs in results:
        print(f"{suite:<12} {label:<24} {status:<10} {detail}")
    print("-" * 72)
    if incomplete:
        print(f"{len(incomplete)} step(s) passed but skipped part of their checks (INCOMPLETE above): what they "
              "need is missing here, so they tested less than they should" +
              (" (allowed: --allow-skips)" if args.allow_skips else ""))
    if bad:
        verdict = f"{len(bad)} step(s) did not pass"
    elif incomplete:
        verdict = "NOT EVERYTHING RAN"
    else:
        verdict = "ALL PASSED"
    print(verdict + f"   logs: {logs}")
    return 1 if bad or (incomplete and not args.allow_skips) else 0


if __name__ == "__main__":
    sys.exit(main())
