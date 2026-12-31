#!/usr/bin/env python3
"""How fast the tools are, at two versions of the code, on this computer (#1232).

    python dev/benchmark.py --a main                       # main against your working tree
    python dev/benchmark.py --a v1.5.0 --b main --repeat 5
    python dev/benchmark.py --a main --only planet         # one data set: deep-sky, planet
    python dev/benchmark.py --a main --size quick          # small data, for a first look
    python dev/benchmark.py --graphics                     # one version: a the processor, b the graphics card (#1266)

It makes its own data once, from fixed seeds, larger than the sample library (kept in --data, made
again only when it is missing):

  deep-sky   a deep-sky night at a real sensor's size (3008 x 3008, a ZWO ASI533MC Pro on a 100 mm
             refractor): 16 lights, 8 darks, 8 flats, 8 bias frames (dev/synthetic_night.py, made-up stars)
  planet     a planet library: a Jupiter capture of 2,000 frames, and a camera folder of raw calibration
             photos from a DSLR that took none of the captures, which the scan has to pass over (#1188)

Each version is checked out into a temporary git worktree (as dev/compare_runs.py does) and run with the
tools' own .venv from this checkout, with the same number of workers. The versions take turns: one run
of each first that doesn't count (the first run reads from the disk, later ones from memory), then
--repeat runs of each. Each stage's time is read from the run's own record of it (the `stage_done`
events, the same numbers as stage_times.json), and the whole run's time is measured too.

The table gives, for each step, the middle time and the spread (fastest to slowest) at both versions and
the change. A step is flagged SLOWER when its middle time grew by more than the spread of either
version, and by more than MIN_FLAG_S: on one computer, run to run, that's more than noise.

No network: the runs go through a proxy that isn't there, so a download can't swamp the times. eclipseproc
isn't run (it needs much memory). This is not a check for CI: GitHub's computers differ in speed from run
to run by more than most changes gain. It reports; it doesn't pass or fail anything.

Exit code: 0 nothing slower, 1 a step was flagged slower, 2 a run failed or the input was wrong.
--report FILE also writes every time as JSON.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS_DIR = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(TOOLS_DIR / "sample_data"))

MIN_FLAG_S = 0.5            # a step must be at least this much slower to be flagged
DEAD_PROXY = "http://127.0.0.1:9"     # nothing listens there: any download fails at once
WHOLE = "(whole run)"


# ============================================================================ the data
SIZES = {
    "full": {"deep_size": (3008, 3008), "deep_frames": 16, "deep_calib": 8, "planet_frames": 2000,
             "raw_photos": 60, "raw_size": (4000, 2664)},
    "quick": {"deep_size": (900, 600), "deep_frames": 8, "deep_calib": 4, "planet_frames": 200,
              "raw_photos": 8, "raw_size": (1200, 800)},
}
DATASETS = ("deep-sky", "planet")
TOOL = {"deep-sky": "deepskyproc", "planet": "planetproc"}


def make_deep_sky(out: Path, size: dict) -> tuple[Path, Path]:
    """A deep-sky night (dev/synthetic_night.py): (its library, its gear file)."""
    import synthetic_night as S
    n = S.Night(camera="ZWO ASI533MC Pro", optic="Sky-Watcher Esprit 100ED", size=size["deep_size"],
                frames=size["deep_frames"], darks=size["deep_calib"], flats=size["deep_calib"],
                bias=size["deep_calib"], random_stars=True, seed=1232)
    S.make_night(n, out)
    return out / "library", out / "synthetic_gear.json"


def make_planet(out: Path, size: dict) -> tuple[Path, Path]:
    """A Jupiter capture of many frames and a folder of raw DSLR calibration photos: (the library, the sample
    library's gear file, whose planet setup matches the capture's camera)."""
    import cv2
    import numpy as np

    import dng
    import make_sample_data as M
    from astrocore.lucky import sources
    rng = np.random.default_rng(1232)
    h, w, r = M.JUP_H, M.JUP_W, M.JUP_R
    sky = M.jupiter_truth(M.JUP_T0, h, w, r)
    looks = []
    for _ in range(64):                    # 64 different frames, repeated: seeing, drift and noise each
        m = np.float32([[1, 0, rng.normal(0, 3.0)], [0, 1, rng.normal(0, 3.0)]])
        img = cv2.GaussianBlur(cv2.warpAffine(sky, m, (w, h), flags=cv2.INTER_LINEAR), (0, 0),
                               float(rng.uniform(1.2, 3.0)))
        img = np.clip(img + rng.normal(0, 0.02, img.shape), 0, 1)
        raw = np.zeros(img.shape[:2], np.float32)
        raw[0::2, 0::2], raw[0::2, 1::2] = img[0::2, 0::2, 2], img[0::2, 1::2, 1]
        raw[1::2, 0::2], raw[1::2, 1::2] = img[1::2, 0::2, 1], img[1::2, 1::2, 0]
        looks.append((raw * 235).astype(np.uint8))
    day = out / "Jupiter" / "2026-01-10"
    day.mkdir(parents=True, exist_ok=True)
    n = size["planet_frames"]
    sources.write_ser(day / "2026-01-10-0300_0_.ser", (looks[i % len(looks)] for i in range(n)),
                      bayer="RGGB", instrument="ZWO ASI224MC")
    (day / "2026-01-10-0300_0_.CameraSettings.txt").write_text(
        "[ZWO ASI224MC]\nFrameType=Light\nColour Space=RAW8\nGain=300\nExposure=5.0000ms\n"
        f"StartCapture=2026-01-10T03:00:00.0000000Z\nFrameCount={n}\n")
    dk = out / "Cameras" / "ZWO ASI 224MC" / "Darks"
    dk.mkdir(parents=True, exist_ok=True)
    sources.write_ser(dk / "2026-01-09-2200_0_.ser",
                      (np.full((h, w), 3, np.uint8) + rng.integers(0, 2, (h, w)).astype(np.uint8) for _ in range(20)),
                      bayer="RGGB", instrument="ZWO ASI224MC")
    (dk / "2026-01-09-2200_0_.CameraSettings.txt").write_text(
        "[ZWO ASI224MC]\nFrameType=Dark\nColour Space=RAW8\nGain=300\nExposure=5.0000ms\n"
        "StartCapture=2026-01-09T22:00:00.0000000Z\nFrameCount=20\n")
    # deep-sky darks and flats from a DSLR, kept under Cameras as many people keep them
    rw, rh = size["raw_size"]
    t0 = dt.datetime(2026, 1, 5, 22, 0)
    for k in range(size["raw_photos"]):
        kind = "Darks" if k % 2 == 0 else "Flats"
        d = out / "Cameras" / "Canon EOS Sample" / kind
        d.mkdir(parents=True, exist_ok=True)
        level = 2100 if kind == "Darks" else 9000
        mosaic = np.full((rh, rw), level, np.uint16) + rng.integers(0, 16, (rh, rw)).astype(np.uint16)
        dng.write_dng(d / f"IMG_{k:04d}.DNG", mosaic, when=t0 + dt.timedelta(minutes=k), exposure_s=120.0
                      if kind == "Darks" else 0.5, iso=800)
    return out, TOOLS_DIR / "sample_data" / "sample_gear.json"


def ensure_data(base: Path, size_name: str, which) -> dict[str, tuple[Path, Path]]:
    """Each data set's library and gear file, made the first time (or when an earlier making stopped)."""
    size = SIZES[size_name]
    out = {}
    for name in which:
        lib = base / size_name / name
        done = lib / ".made"
        if not done.is_file():
            if lib.exists():
                shutil.rmtree(lib)
            lib.mkdir(parents=True)
            print(f"making the {name} data ({size_name}) in {lib} ...", flush=True)
            t = time.monotonic()
            library, gear = (make_deep_sky if name == "deep-sky" else make_planet)(lib, size)
            done.write_text(json.dumps({"library": str(library), "gear": str(gear)}), encoding="utf-8")
            print(f"  made in {time.monotonic() - t:.0f} s", flush=True)
        rec = json.loads(done.read_text(encoding="utf-8"))
        out[name] = (Path(rec["library"]), Path(rec["gear"]))
    return out


# ============================================================================ the runs
def stage_times(events: str) -> dict[str, float]:
    """Each stage's time from a run's --json events: the sum over its sessions of the stage_done seconds."""
    out: dict[str, float] = {}
    for line in events.splitlines():
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get("event") == "stage_done" and isinstance(ev.get("seconds"), (int, float)) and ev.get("stage"):
            out[ev["stage"]] = out.get(ev["stage"], 0.0) + float(ev["seconds"])
    return out


def run_once(co, tool: str, lib: Path, gear: Path, workers: int, timeout: int, more: list | None = None) -> dict[str, float]:
    """One run of a tool on a library, at one version: its stages' times and the whole run's. _processed
    is removed first, so every run starts from nothing."""
    import compare_runs as C
    processed = lib / "_processed"
    if processed.exists():
        shutil.rmtree(processed)
    env = dict(co.env(gear, TOOLS_DIR / "sample_data" / "sample_site.json"),
               HTTPS_PROXY=DEAD_PROXY, HTTP_PROXY=DEAD_PROXY, https_proxy=DEAD_PROXY, http_proxy=DEAD_PROXY,
               NO_PROXY="", no_proxy="")
    args = [C.venv_python(tool), "-m", tool, "run", "--root", str(lib), "--json", "--workers", str(workers),
            *(more or [])]
    t = time.monotonic()
    p = subprocess.run(args, cwd=co.tools / tool, env=env, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout)
    whole = time.monotonic() - t
    if processed.exists():
        shutil.rmtree(processed)
    if p.returncode != 0:
        raise RuntimeError(f"{tool} at {co.label} ({co.sha}) failed (exit {p.returncode}): {p.stderr.strip()[-400:]}")
    return {**stage_times(p.stdout), WHOLE: whole}


# ============================================================================ the table
def summary(times: list[float]) -> tuple[float, float]:
    """(middle, spread): the median and the fastest-to-slowest range."""
    return statistics.median(times), (max(times) - min(times)) if len(times) > 1 else 0.0


def compare(a: dict[str, list[float]], b: dict[str, list[float]]) -> list[dict]:
    """One row a step: its middle time and spread at both versions, the change, and whether b is slower by
    more than the spread of either (and MIN_FLAG_S)."""
    rows = []
    for step in sorted(set(a) | set(b), key=lambda s: (s == WHOLE, s)):
        if not a.get(step) or not b.get(step):
            rows.append({"step": step, "note": "only at " + ("a" if a.get(step) else "b")})
            continue
        ma, sa = summary(a[step])
        mb, sb = summary(b[step])
        change = mb - ma
        rows.append({"step": step, "a": round(ma, 3), "a_spread": round(sa, 3), "b": round(mb, 3),
                     "b_spread": round(sb, 3), "change_s": round(change, 3),
                     "change_pct": round(100 * change / ma, 1) if ma > 0 else None,
                     "slower": change > max(sa, sb, MIN_FLAG_S)})
    return rows


def table(name: str, rows: list[dict]) -> str:
    out = [f"\n{name}", f"  {'step':<22} {'a (middle ± spread)':>22} {'b (middle ± spread)':>22} {'change':>16}"]
    for r in rows:
        if "note" in r:
            out.append(f"  {r['step']:<22} {r['note']}")
            continue
        pct = f" ({r['change_pct']:+.0f}%)" if r["change_pct"] is not None else ""
        out.append(f"  {r['step']:<22} {r['a']:>12.2f} ± {r['a_spread']:<7.2f} {r['b']:>12.2f} ± {r['b_spread']:<7.2f} "
                   f"{r['change_s']:>+8.2f} s{pct}" + ("   SLOWER" if r["slower"] else ""))
    return "\n".join(out)


def machine(workers: int) -> dict:
    """What decides the times besides the code."""
    free = None
    try:
        import psutil
        free = psutil.virtual_memory().available
    except ImportError:
        try:
            for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
                if line.startswith("MemAvailable:"):
                    free = int(line.split()[1]) * 1024
        except OSError:
            pass
    return {"system": platform.platform(), "python": platform.python_version(), "cores": os.cpu_count(),
            "free_memory_gb": round(free / 2 ** 30, 1) if free else None, "workers": workers}


# ============================================================================ main
def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog="See the top of dev/benchmark.py for what it does and how to read the table.")
    ap.add_argument("--a", help="the version to compare against: a branch, tag or commit")
    ap.add_argument("--graphics", action="store_true", help="time --b's version twice instead, on the deep-sky set: stacking on "
                                                            "the processor (a) and on the graphics card (b)")
    ap.add_argument("--b", default=".", help='the version to time: as --a, or "." for the working tree (default)')
    ap.add_argument("--only", help="data sets, comma-separated: " + ", ".join(DATASETS))
    ap.add_argument("--repeat", type=int, default=3, help="timed runs of each version (default 3), after one "
                                                           "that doesn't count")
    ap.add_argument("--workers", type=int, default=2, help="workers for every run (default 2)")
    ap.add_argument("--size", choices=sorted(SIZES), default="full", help="the data's size (default full)")
    ap.add_argument("--data", type=Path, default=Path(tempfile.gettempdir()) / "astroproc-benchmark",
                    help="where the data is made and kept")
    ap.add_argument("--timeout", type=int, default=3600, help="seconds a run may take")
    ap.add_argument("--report", help="also write every time as JSON here")
    return ap


GRAPHICS = {"a": ["--set", "stack.graphics_card=off"], "b": ["--set", "stack.graphics_card=auto"]}


def time_both(cos: list, name: str, tool: str, lib, gear, a) -> dict:
    """Each step's times at a and b over a.repeat runs each, after one run of each that isn't counted."""
    times = {"a": {}, "b": {}}
    for k in range(a.repeat + 1):
        for co in (cos if k % 2 == 0 else cos[::-1]):          # take turns, starting with each in turn
            print(f"  {name}: {tool} at {co.label}, run {k + 1} of {a.repeat + 1}"
                  + (" (not counted)" if k == 0 else ""), flush=True)
            got = run_once(co, tool, lib, gear, a.workers, a.timeout, GRAPHICS[co.label] if a.graphics else None)
            if k:
                for step, s in got.items():
                    times[co.label].setdefault(step, []).append(s)
    return times


def _asked(a) -> tuple[list[str], str]:
    """(the data sets to time, what is wrong with the command); --graphics fills in what it needs."""
    if a.graphics:
        a.a, a.only = a.a or a.b, a.only or "deep-sky"
    if not a.a:
        return [], "say what to compare with: --a, or --graphics"
    if a.graphics and (a.a != a.b or a.only != "deep-sky"):
        return [], "--graphics times one version (--b) on the deep-sky set"
    which = [s.strip() for s in a.only.split(",")] if a.only else list(DATASETS)
    bad = [w for w in which if w not in DATASETS]
    if bad:
        return [], f"unknown data set {bad}: pick from {', '.join(DATASETS)}"
    return which, "" if a.repeat >= 1 else "--repeat must be 1 or more"


def _time_sets(which: list[str], data: dict, cos: list, a, result: dict) -> bool:
    """Each data set timed at both versions, its table printed and its times kept in `result`. True when a step is slower at b."""
    flagged = False
    for name in which:
        lib, gear = data[name]
        tool = TOOL[name]
        times = time_both(cos, name, tool, lib, gear, a)
        rows = compare(times["a"], times["b"])
        flagged |= any(r.get("slower") for r in rows)
        print(table(f"{name} ({tool}): seconds", rows), flush=True)
        result["sets"][name] = {"tool": tool, "times": times, "rows": rows}
    return flagged


def main(argv=None) -> int:
    a = _parser().parse_args(argv)
    which, wrong = _asked(a)
    if wrong:
        print(wrong)
        return 2
    import compare_runs as C
    info = machine(a.workers)
    print("this computer: " + ", ".join(f"{k} {v}" for k, v in info.items()), flush=True)
    if a.graphics and subprocess.run([C.venv_python("deepskyproc"), "-m", "deepskyproc", "graphics"],
                                     cwd=TOOLS_DIR / "deepskyproc").returncode != 0:
        return 2                            # it has said why
    data = ensure_data(a.data, a.size, which)
    tmp = Path(tempfile.mkdtemp(prefix="astroproc-bench-"))
    cos = []
    result = {"machine": info, "a": a.a, "b": a.b, "size": a.size, "repeat": a.repeat, "sets": {}}
    try:
        cos = [C.Checkout(a.a, tmp, "a"), C.Checkout(a.b, tmp, "b")]
        print(f"a = the processor, b = the graphics card, at {a.b} ({cos[1].sha})" if a.graphics else
              f"a = {a.a} ({cos[0].sha}), b = {a.b} ({cos[1].sha})", flush=True)
        flagged = _time_sets(which, data, cos, a, result)
    except (RuntimeError, subprocess.SubprocessError, subprocess.CalledProcessError) as e:
        print(f"\nstopped: {e}")
        return 2
    finally:
        for co in cos:
            co.close()
        shutil.rmtree(tmp, ignore_errors=True)
        if a.report:
            Path(a.report).write_text(json.dumps(result, indent=1), encoding="utf-8")
    print("\n" + ("A step is slower at b than the spread of either version: see SLOWER above."
                  if flagged else "Nothing is slower at b by more than the spread."))
    return 1 if flagged else 0


if __name__ == "__main__":
    raise SystemExit(main())
