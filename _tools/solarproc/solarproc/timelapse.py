"""A time-lapse of one session: the Sun's whole-disc captures taken one after another, aligned and animated.

Prominences, filaments and active regions change in minutes, so a session of whole-disc captures a few
minutes apart shows them moving. After a run, `run_auto` finds such series among its capture folders
(`sessions`): finished whole-disc captures (not a mosaic's panels) through the same filter and camera, each
starting within `timelapse.max_gap_min` of the one before, at least `timelapse.min_captures` of them. Each
series becomes a timelapse_processed-* folder beside the captures' own:

    frames/frame_NNN.png   each capture's finished picture (final.tif) placed on the middle capture's: its disc
                           found (astrocore.disks.fit_limb), moved and scaled onto the middle one's, and its
                           brightness matched on the disc's middle, so the frames don't flicker
    timelapse.gif          the frames in time order, looping (`timelapse.fps`)
    report.json            the captures, their times, how each was placed, the span

The pictures are already turned to the Sun's north (finish.orientation), so the disc only moves and
changes size a little between captures. Over a session of an hour the Sun turns about half a degree, too
little to undo.

Across days (`timelapse.days`, `days_runs`): whole-disc captures on several days, one a day, show the Sun's
rotation, about 13 degrees a day. After a run, the Sun's results in the library (every date folder beside
this run's, each capture's newest run) are gathered; through the same filter and camera, turned to the Sun's
north (finish.orientation solar, so every day's picture has the Sun's axis up), the middle capture of each
UTC day is taken. Days at most `timelapse.days_max_gap` apart form a series of at least `timelapse.days_min`
days; a series that holds one of this run's captures becomes a rotation_processed-* folder beside the date
folders, with the same frames/, timelapse.gif and report.json (each day's date added).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from astrocore import layout

SUBDIR = "frames"


def _start(rep: dict) -> float | None:
    """A capture's start (report.json's start_utc) in seconds, or None."""
    t = rep.get("start_utc")
    if not t:
        return None
    try:
        return datetime.fromisoformat(str(t).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _usable(rep: dict) -> bool:
    """A finished whole-disc capture with a start time, not a mosaic's panel."""
    return (rep.get("status") == "ok" and not rep.get("mosaic") and (rep.get("frame_kind") or "disc") == "disc"
            and _start(rep) is not None)


def sessions(reports: list[dict], max_gap_min: float = 30.0, min_captures: int = 3) -> list[list[dict]]:
    """The series among a run's results (report.json contents with an "output" folder): whole-disc captures
    through the same filter with the same camera, each starting within max_gap_min of the one before, at
    least min_captures of them. Each series in time order."""
    by_kind: dict[tuple, list[dict]] = {}
    for r in reports:
        if _usable(r):
            by_kind.setdefault((str(r.get("filter") or ""), str(r.get("camera") or "")), []).append(r)
    out = []
    for rs in by_kind.values():
        rs.sort(key=_start)
        run = [rs[0]]
        for r in rs[1:] + [None]:
            if r is not None and _start(r) - _start(run[-1]) <= max_gap_min * 60:
                run.append(r)
                continue
            if len(run) >= min_captures:
                out.append(run)
            run = [r] if r is not None else []
    return sorted(out, key=lambda s: _start(s[0]))


def read_final(folder) -> np.ndarray:
    """A capture's finished picture (final.tif, 16-bit; else final.png) as float32 0..1, colour as RGB."""
    from astrocore.lucky import sources
    folder = Path(folder)
    for name in ("final.tif", "final.png"):
        p = layout.at(folder, name)
        if p.is_file():
            img = sources._imread(str(p))
            if img is not None:
                img = np.asarray(img)
                top = 65535.0 if img.dtype == np.uint16 else 255.0 if img.dtype == np.uint8 else 1.0
                return img.astype(np.float32) / top
    raise ValueError(f"{folder} has no final.tif or final.png")


def _lum(img: np.ndarray) -> np.ndarray:
    return img.mean(axis=2) if img.ndim == 3 else img


def _disc_level(lum: np.ndarray, fit: dict) -> float:
    """The median brightness inside the middle half of the disc's radius."""
    yy, xx = np.mgrid[0:lum.shape[0], 0:lum.shape[1]]
    inner = (xx - fit["cx"]) ** 2 + (yy - fit["cy"]) ** 2 <= (0.5 * fit["r"]) ** 2
    return float(np.median(lum[inner])) if inner.any() else float("nan")


def place(img: np.ndarray, fit: dict, ref_fit: dict, shape) -> np.ndarray:
    """img moved and scaled so its disc lands on the reference's, on a canvas of `shape`."""
    import cv2
    s = ref_fit["r"] / fit["r"]
    m = np.array([[s, 0.0, ref_fit["cx"] - s * fit["cx"]], [0.0, s, ref_fit["cy"] - s * fit["cy"]]], np.float64)
    return cv2.warpAffine(img, m, (shape[1], shape[0]), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT,
                          borderValue=0)


def align(pictures: list[np.ndarray]) -> tuple[list[np.ndarray], list[dict]]:
    """The pictures placed on the middle one's disc and brightness: (frames 0..1, how each was placed).
    Raises ValueError when a disc can't be found."""
    from astrocore import disks
    fits = []
    for k, p in enumerate(pictures):
        f = disks.fit_limb(_lum(p))
        if not f.get("ok"):
            raise ValueError(f"no disc found in picture {k + 1} ({f.get('reason')})")
        fits.append(f)
    mid = len(pictures) // 2
    ref, rf = pictures[mid], fits[mid]
    ref_level = _disc_level(_lum(ref), rf)
    frames, how = [], []
    for p, f in zip(pictures, fits, strict=True):
        placed = place(p, f, rf, ref.shape[:2])
        level = _disc_level(_lum(placed), rf)
        gain = ref_level / level if level > 0 and np.isfinite(level) else 1.0
        frames.append(np.clip(placed * gain, 0, 1))
        how.append({"shift_px": [round(float(rf["cx"] - f["cx"]), 2), round(float(rf["cy"] - f["cy"]), 2)],
                    "scale": round(float(rf["r"] / f["r"]), 4), "brightness": round(float(gain), 4)})
    return frames, how


def write_gif(path: Path, frames: list[np.ndarray], fps: float) -> None:
    """An animated GIF (looping) of 8-bit frames (RGB or grey), with Pillow."""
    from PIL import Image
    ims = [Image.fromarray(f).convert("P", palette=Image.Palette.ADAPTIVE, colors=255) for f in frames]
    ims[0].save(str(path), save_all=True, append_images=ims[1:], duration=int(round(1000 / max(fps, 0.5))),
                loop=0, optimize=False, disposal=2)


def _to8(img: np.ndarray) -> np.ndarray:
    return (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)


def write(out: Path, frames: list[np.ndarray], fps: float, report: dict) -> list[str]:
    """frames/frame_NNN.png, timelapse.gif and report.json in `out`; the pictures written (relative names)."""
    from astrocore.lucky import sources
    frames_dir = layout.at(out, SUBDIR)
    frames_dir.mkdir(parents=True, exist_ok=True)
    eight = [_to8(f) for f in frames]
    for k, f in enumerate(eight):
        sources.imwrite(frames_dir / f"frame_{k:03d}.png", f[..., ::-1] if f.ndim == 3 else f)   # imwrite: BGR
    write_gif(layout.to(out, "timelapse.gif"), eight, fps)
    layout.to(out, "report.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return [f"{layout.FINISHED}/timelapse.gif"]


def _folder(parent: Path, version: str, base: str = "timelapse") -> Path:
    out = parent / f"{base}_processed-{datetime.now():%Y%m%d-%H%M}_v{version}"
    k = 2
    while out.exists():
        out = parent / f"{base}_processed-{datetime.now():%Y%m%d-%H%M}-{k}_v{version}"
        k += 1
    return out


def _reports(folders) -> list[dict]:
    out = []
    for f in folders:
        try:
            r = json.loads(layout.at(f, "report.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({**r, "output": str(f)})
    return out


def _day(rep: dict) -> str:
    """A capture's UTC date, YYYY-MM-DD."""
    return datetime.fromtimestamp(_start(rep), timezone.utc).strftime("%Y-%m-%d")


def days_runs(reports: list[dict], max_gap_days: float = 3, min_days: int = 3) -> list[list[dict]]:
    """The series across days among a library's results (report.json contents with an "output" folder): one
    whole-disc capture a day (the day's middle one), through the same filter with the same camera, turned to
    the Sun's north, each day at most max_gap_days after the one before, at least min_days of them. Each
    series in time order."""
    by_kind: dict[tuple, dict[str, list[dict]]] = {}
    for r in reports:
        if _usable(r) and (r.get("orientation") or {}).get("asked") == "solar" \
                and (r.get("orientation") or {}).get("rotation_deg") is not None:
            key = (str(r.get("filter") or ""), str(r.get("camera") or ""))
            by_kind.setdefault(key, {}).setdefault(_day(r), []).append(r)
    out = []
    for by_day in by_kind.values():
        picks = []
        for day in sorted(by_day):
            rs = sorted(by_day[day], key=_start)
            picks.append(rs[len(rs) // 2])
        run = [picks[0]]
        for r in picks[1:] + [None]:
            if r is not None and (_start(r) - _start(run[-1])) / 86400 <= max_gap_days + 0.5:
                run.append(r)
                continue
            if len(run) >= min_days:
                out.append(run)
            run = [r] if r is not None else []
    return sorted(out, key=lambda s: _start(s[0]))


def _library_reports(roots) -> list[dict]:
    """Every capture's newest run under each Sun results folder (date folders, then runs), with its report."""
    from astrocore.lucky import runs as _runs
    newest: dict[str, Path] = {}
    for root in roots:
        for f in sorted(Path(root).glob("*/*_processed-*")):
            if f.is_dir() and layout.at(f, "report.json").is_file():
                key = str(_runs.base_of(f))
                if key not in newest or f.name > newest[key].name:
                    newest[key] = f
    return _reports(newest.values())


def run_days(folders, cfg: dict, rep, tool: str, version: str) -> list[dict]:
    """After a run: each series of whole-disc captures across days that holds one of this run's captures,
    aligned and animated into a rotation_processed-* folder beside the date folders. Returns one
    {"folder", "images", "runs"} for each made; a series that can't be aligned is a warning."""
    tc = cfg.get("timelapse") or {}
    if not tc.get("enabled", True) or not tc.get("days", True):
        return []
    mine = {str(Path(f)) for f in folders}
    roots = sorted({str(Path(f).parent.parent) for f in folders})
    made = []
    for s in days_runs(_library_reports(roots), float(tc.get("days_max_gap", 3)), int(tc.get("days_min", 3))):
        runs_ = [Path(r["output"]) for r in s]
        if not mine & {str(f) for f in runs_}:
            continue                                  # nothing new in it: made by an earlier run
        span = f"{len(s)} days from {_day(s[0])} to {_day(s[-1])}"
        try:
            frames, how = align([read_final(f) for f in runs_])
        except ValueError as e:
            rep.warning(f"time-lapse across days: the {span} could not be aligned: {e}")
            continue
        fps = float(tc.get("fps", 4.0))
        report = {"tool": tool, "version": version, "command": "run (time-lapse across days)",
                  "runs": [str(f) for f in runs_],
                  "captures": [{"id": r.get("id"), "date": _day(r), "start_utc": r.get("start_utc"), **h}
                               for r, h in zip(s, how, strict=True)],
                  "span_days": round((_start(s[-1]) - _start(s[0])) / 86400, 2), "fps": fps, "frames": SUBDIR,
                  "reference": str(runs_[len(runs_) // 2])}
        out = _folder(runs_[0].parent.parent, version, "rotation")
        images = write(out, frames, fps, report)
        rep.info(f"time-lapse across days: {span} aligned and animated; wrote {out}")
        made.append({"folder": str(out), "images": [str(out / i) for i in images], "runs": [str(f) for f in runs_]})
    return made


def run_auto(folders, cfg: dict, rep, tool: str, version: str) -> list[dict]:
    """After a run: each session of whole-disc captures among its capture folders aligned and animated, into a
    timelapse_processed-* folder beside them. Returns one {"folder", "images", "runs"} for each made; a session
    that can't be aligned is a warning, and the run goes on."""
    tc = cfg.get("timelapse") or {}
    if not tc.get("enabled", True):
        return []
    made = []
    for s in sessions(_reports(folders), float(tc.get("max_gap_min", 30.0)), int(tc.get("min_captures", 3))):
        runs_ = [Path(r["output"]) for r in s]
        t0, t1 = _start(s[0]), _start(s[-1])
        span = f"{len(s)} captures over {(t1 - t0) / 60:.0f} min"
        try:
            frames, how = align([read_final(f) for f in runs_])
        except ValueError as e:
            rep.warning(f"time-lapse: the session's {span} could not be aligned: {e}")
            continue
        fps = float(tc.get("fps", 4.0))
        report = {"tool": tool, "version": version, "command": "run (time-lapse)", "runs": [str(f) for f in runs_],
                  "captures": [{"id": r.get("id"), "start_utc": r.get("start_utc"), **h} for r, h in zip(s, how,
                                                                                                         strict=True)],
                  "span_min": round((t1 - t0) / 60, 1), "fps": fps, "frames": SUBDIR,
                  "reference": str(runs_[len(runs_) // 2])}
        out = _folder(runs_[0].parent, version)
        images = write(out, frames, fps, report)
        rep.info(f"time-lapse: {span} aligned and animated; wrote {out}")
        made.append({"folder": str(out), "images": [str(out / i) for i in images], "runs": [str(f) for f in runs_]})
    return made
