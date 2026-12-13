"""The cameras and focal lengths your runs saw (#234), for the Gear tab's offers.

Every processing tool records what its frames' EXIF or FITS headers said, beside what its gear
check found (core/gearinfo.py reads the same records):

* cometproc, eclipseproc, deepskyproc: `gear.json` in the run folder, "frames": [{"camera",
  "lens_focal_mm", "count"}] (deepskyproc: also under each light group in "groups");
* planetproc, solarproc, lunarproc: "gear" in each capture's `session.json` or `report.json`, with
  "capture_camera" and "lens_focal_mm" (one capture each).

`sightings(processed)` reads the newest runs and returns them in astrocore.gear.gear_offers'
shape: {"camera", "focal_mm", "count", "run"}. Qt-free; never raises on odd files.
"""
from __future__ import annotations

from pathlib import Path

from . import gearinfo, runs

MAX_RUNS = 30                       # the newest runs looked at
MAX_CAPTURES = 40                   # capture folders looked at in one run


def _frames_of(rec: dict) -> list[dict]:
    out = []
    for f in rec.get("frames") or []:
        if isinstance(f, dict):
            out.append(f)
    groups = rec.get("groups")
    if not out and isinstance(groups, dict):           # deepskyproc: per light group
        for e in groups.values():
            if isinstance(e, dict):
                out += [f for f in e.get("frames") or [] if isinstance(f, dict)]
    if not out and rec.get("capture_camera"):
        out.append({"camera": rec.get("capture_camera"), "lens_focal_mm": rec.get("lens_focal_mm"), "count": 0})  # a video: runs, not frames
    return out


def _records(run_folder: Path) -> list[dict]:
    hit = gearinfo._record_in(run_folder)
    if hit:
        return [hit[0]]
    out = []
    try:
        subs = sorted(p for p in run_folder.iterdir() if p.is_dir())[:MAX_CAPTURES]
    except OSError:
        return []
    for d in subs:
        hit = gearinfo._record_in(d)
        if hit:
            out.append(hit[0])
    return out


def sightings(processed: Path, limit: int = MAX_RUNS) -> list[dict]:
    """What the newest runs under `processed` saw: one entry per (run, camera, focal length)."""
    out: list[dict] = []
    try:
        found = runs.find_runs(Path(processed), limit=limit)
    except OSError:
        return []
    for run in found:
        seen: dict = {}
        for rec in _records(run.path):
            if not isinstance(rec, dict):
                continue
            for f in _frames_of(rec):
                cam = str(f.get("camera") or "").strip()
                if not cam:
                    continue
                foc = f.get("lens_focal_mm")
                try:
                    foc = float(foc) if foc not in (None, "") else None
                except (TypeError, ValueError):
                    foc = None
                try:
                    n = int(f.get("count") or 0)
                except (TypeError, ValueError):
                    n = 0
                k = (cam, foc)
                seen[k] = seen.get(k, 0) + n
        for (cam, foc), n in seen.items():
            out.append({"camera": cam, "focal_mm": foc, "count": n, "run": run.label})
    return out
