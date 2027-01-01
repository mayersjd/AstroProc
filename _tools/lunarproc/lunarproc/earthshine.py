"""Earthshine (#326): bracketed exposures of a crescent merged into one picture (HDR), so the earthlit
part and the sunlit crescent show together.

`lunarproc earthshine RUN RUN [RUN ...]` takes the run folders of captures of one crescent at different
exposures (each with its stack_linear.tif and report.json, as `lunarproc run` or `file` left them):

1. order      by exposure (report.json's exposure_ms, times the gain when the gains differ in dB)
2. place      each stack on the longest's frame: the disc's centre from its limb (astrocore.disks.fit_limb:
              the crescent's arc in a short exposure, the whole earthlit disc in a long one), then the
              fraction of a pixel by phase correlation on the crescent's detail where neither is clipped
3. scale      each shorter exposure to the longest's level by the ratio of the two where both are
              reliable (above NOISE_K times the short one's noise and below CLIP of the long one's
              ceiling); with no such overlap, by the exposures' ratio
4. merge      from the longest down: each pixel takes the longest exposure that isn't clipped there,
              blended over a band below the clip so no seam shows; the result is linear and spans
              the crescent and the earthshine together (earthshine_linear.tif)
5. show       an asinh stretch with the earthlit part at EARTHLIT_LEVEL and the crescent's brightest at
              white, so both read in one picture (earthshine.png / .tif / .jpg)

The report gives the brightness ratio of the earthlit part to the sunlit crescent, which follows the
Earth's phase as seen from the Moon.

A normal run (`lunarproc run` and `process`) does this by itself (earthshine.enabled): after its captures it
looks for bracketed exposures among them (`bracket_sets`: crescents through the same filter, each starting
within earthshine.max_gap_min of the one before, whose longest exposure is at least
earthshine.min_exposure_ratio times the shortest) and merges each set into an earthshine_processed-* folder
beside the runs. That picture is turned to the Moon's north like the run's own pictures: by the angle the
longest exposure's run was turned (report.json's orientation.rotation_deg), as the merge is on its frame.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import cv2
import numpy as np

from astrocore import disks, layout
from astrocore.phaseshift import phase_correlate
from astrocore.finish import _solve_asinh
from astrocore.lucky.imgutil import to_lum

CLIP = 0.85             # above this share of an exposure's own ceiling, a pixel counts as clipped
NOISE_K = 5.0           # below this many times an exposure's noise, a pixel is too faint to scale by
EARTHLIT_LEVEL = 0.18   # where the earthlit part's middle lands in the picture (0..1)
MIN_OVERLAP = 200       # pixels both exposures must share to measure their ratio
NEAR_CLIP_PX = 3        # how far from a clipped part the ratio is not measured


def read_run(folder) -> dict:
    """A run folder: its stack back on the capture's own level (stack_linear.tif times report.json's
    linear.normalised_by, as the run divided it), its exposure, gain and scale."""
    from astrocore.lucky import sources
    folder = Path(folder)
    rep_path, stack_path = layout.at(folder, "report.json"), layout.at(folder, "stack_linear.tif")
    if not stack_path.is_file():
        raise ValueError(f"{folder} has no stack_linear.tif: give the folders that `lunarproc run` made")
    rep = json.loads(rep_path.read_text(encoding="utf-8")) if rep_path.is_file() else {}
    img = sources._imread(str(stack_path))
    if img is None:
        raise ValueError(f"cannot read {stack_path}")
    lin = rep.get("linear") or {}
    img = np.asarray(img, np.float32) * float(lin.get("normalised_by") or 1.0)
    exp = rep.get("exposure_ms")
    return {"folder": folder, "name": folder.name, "image": img, "exposure_ms": float(exp) if exp else None,
            "gain": rep.get("gain"), "scale": lin.get("scale"), "id": rep.get("id") or folder.name}


def effective_exposures(runs: list[dict]) -> list[float | None]:
    """Each run's exposure, times its gain's factor when the gains differ: the gain taken in 0.1 dB steps,
    as SharpCap and FireCapture report most planetary cameras' (ZWO, Player One, QHY). Only used when two
    exposures don't overlap enough to measure their ratio."""
    gains = [r.get("gain") for r in runs]
    same_gain = len({g for g in gains if g is not None}) <= 1
    out = []
    for r in runs:
        e = r.get("exposure_ms")
        if e is None:
            out.append(None)
            continue
        g = r.get("gain")
        out.append(e if same_gain or g is None else e * 10 ** (float(g) / 200.0))   # ZWO-style 0.1 dB units
    return out


def _ceiling(lum: np.ndarray, disc: np.ndarray) -> float | None:
    """The level an exposure clips at, when it does: the top of the disc where a plateau of pixels sits
    at the same brightest level; None when nothing is clipped."""
    v = lum[disc]
    if v.size < 100:
        return None
    top = float(np.percentile(v, 99.9))
    near = float(np.mean(v >= 0.98 * top))
    return top if near > 0.002 else None


def _noise(lum: np.ndarray) -> float:
    """The pixel noise (robust, from the difference of neighbours over the frame)."""
    d = (lum[1:, 1:] - lum[:-1, :-1]).ravel()
    return float(1.4826 * np.median(np.abs(d - np.median(d))) / math.sqrt(2)) or 1e-9


def _shift(img: np.ndarray, dx: float, dy: float, shape) -> np.ndarray:
    m = np.float32([[1, 0, dx], [0, 1, dy]])
    return cv2.warpAffine(img, m, (shape[1], shape[0]), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT)


def place(base_lum: np.ndarray, base_fit: dict, lum: np.ndarray, fit: dict,
          usable: np.ndarray) -> tuple[float, float]:
    """The shift (dx, dy) that puts `lum` (its limb: `fit`) on the base's frame: from the two discs'
    centres, refined on the detail where `usable` (neither clipped nor too faint in either)."""
    dx, dy = base_fit["cx"] - fit["cx"], base_fit["cy"] - fit["cy"]
    moved = _shift(lum, dx, dy, base_lum.shape)
    win = cv2.GaussianBlur(usable.astype(np.float32), (0, 0), 3.0)

    def band(x):
        return ((cv2.GaussianBlur(x, (0, 0), 1.5) - cv2.GaussianBlur(x, (0, 0), 5.0)) * win).astype(np.float32)
    if usable.sum() >= MIN_OVERLAP:
        (ex, ey), resp = phase_correlate(band(moved), band(base_lum))       # even sizes: #1077
        if abs(ex) < 3 and abs(ey) < 3 and resp > 0.05:
            dx, dy = dx + ex, dy + ey
    return dx, dy


def _ordered(runs: list[dict]) -> tuple[list[dict], list[float | None]]:
    """The runs longest exposure first, with their exposures; checks they can be merged."""
    if len(runs) < 2:
        raise ValueError("earthshine needs two or more exposures of the crescent")
    if len({r.get("scale") for r in runs if r.get("scale")}) > 1:
        raise ValueError("the stacks were made at different scales (drizzle): give captures stacked alike")
    exps = effective_exposures(runs)
    order = sorted(range(len(runs)), key=lambda i: -(exps[i] or 0))
    return [runs[i] for i in order], [exps[i] for i in order]


def _factor(base_lum, lum, both, e0, e) -> tuple[float, str]:
    """The factor that brings an exposure to the base's level: measured where both are reliable,
    else the exposures' ratio."""
    if both.sum() >= MIN_OVERLAP:
        return (float(np.median(base_lum[both] / np.maximum(lum[both], 1e-12))),
                f"measured where both are reliable ({int(both.sum())} px)")
    if e0 and e:
        return e0 / e, "the exposures' ratio (too little overlap to measure)"
    raise ValueError("no overlap to measure the exposures' ratio, and no exposure times")


def _weight(lum: np.ndarray, clipped_level: float | None) -> np.ndarray:
    """How much of each pixel comes from the shorter exposure: 1 where the merged picture so far is
    clipped, 0 a quarter of the way below, blended between (and softened) so no seam shows."""
    if clipped_level is None:
        return np.zeros_like(lum)
    w = np.clip((lum - 0.75 * clipped_level) / (0.25 * clipped_level), 0, 1).astype(np.float32)
    return cv2.GaussianBlur(w, (0, 0), 1.0)


def _near_clipped(lum: np.ndarray, clipped_level: float | None) -> np.ndarray:
    """Where a picture is clipped or blended toward it, and a few pixels around: values there are
    mixed with clipped ones (by the shift's interpolation and the blend), so no ratio is measured there."""
    if clipped_level is None:
        return np.zeros(lum.shape, bool)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * NEAR_CLIP_PX + 1,) * 2)
    return cv2.dilate((lum >= 0.75 * clipped_level).astype(np.uint8), k).astype(bool)


def _add(st: dict, r: dict, e: float | None, e0: float | None) -> dict:
    """One shorter exposure merged into the state `st` (out, lum, fit, disc, clipped); returns its line
    of the report."""
    lum = to_lum(r["image"])
    rn = _noise(lum)
    bfit, disc = st["fit"], st["disc"]
    fit = disks.fit_limb(lum, r_range=(0.9 * bfit["r"], 1.1 * bfit["r"]))
    if not fit.get("ok"):
        raise ValueError(f"no limb found in {r['name']}: is it the same Moon, at the same scale?")
    bright = _shift((lum > NOISE_K * rn).astype(np.float32), bfit["cx"] - fit["cx"], bfit["cy"] - fit["cy"],
                    disc.shape) > 0.5
    good = disc & bright & ~_near_clipped(st["lum"], st["clipped"])
    dx, dy = place(st["lum"], bfit, lum, fit, good)
    # the shift's interpolation can overshoot past a clipped plateau: kept within the stack's own range
    moved = np.clip(_shift(r["image"].astype(np.float32), dx, dy, disc.shape), 0, float(r["image"].max()))
    mlum = to_lum(moved)
    try:
        k, how = _factor(st["lum"], mlum, good & (mlum > NOISE_K * rn), e0, e)
    except ValueError as err:
        raise ValueError(f"{r['name']}: {err}") from None
    w = _weight(st["lum"], st["clipped"])
    wb = w[..., None] if st["out"].ndim == 3 else w
    st["out"] = (1 - wb) * st["out"] + wb * (moved * k)
    st["lum"] = to_lum(st["out"])
    c2 = _ceiling(lum, disks.circle_mask(lum.shape, fit["cx"], fit["cy"], fit["r"]))
    st["clipped"] = None if c2 is None else CLIP * c2 * k
    share = float(w[disc].mean())
    return {"name": r["name"], "factor": round(k, 4), "factor_how": how,
            "exposure_ratio": round(e0 / e, 4) if e0 and e else None,
            "shift_px": [round(dx, 2), round(dy, 2)], "replaced_share": round(share, 4)}


def merge(runs: list[dict], log=print) -> tuple[np.ndarray, dict]:
    """The runs (read_run's, two or more) merged into one linear picture on the longest exposure's level,
    on its frame. Returns (picture, report)."""
    runs, exps = _ordered(runs)
    base = runs[0]["image"].astype(np.float32)
    blum = to_lum(base)
    bfit = disks.fit_limb(blum)
    if not bfit.get("ok"):
        raise ValueError(f"no limb found in the longest exposure ({runs[0]['name']})")
    disc = disks.circle_mask(blum.shape, bfit["cx"], bfit["cy"], bfit["r"])
    ceil = _ceiling(blum, disc)
    st = {"out": base.copy(), "lum": blum, "fit": bfit, "disc": disc,
          "clipped": None if ceil is None else CLIP * ceil}
    rep = {"runs": [], "longest": runs[0]["name"]}
    for r, e in zip(runs[1:], exps[1:], strict=True):
        line = _add(st, r, e, exps[0])
        rep["runs"].append(line)
        log(f"    {line['name']}: x{line['factor']:.1f} ({line['factor_how']}), shifted "
            f"({line['shift_px'][0]:+.1f}, {line['shift_px'][1]:+.1f}) px, "
            f"{100 * line['replaced_share']:.1f} % of the disc taken from it")
    rep["clipped_left"] = st["clipped"] is not None and bool((st["lum"][disc] > st["clipped"]).any())
    rep["limb"] = {k: round(float(bfit[k]), 2) for k in ("cx", "cy", "r")}
    return st["out"], rep


def lit_and_earthlit(lum: np.ndarray, fit: dict) -> tuple[np.ndarray, np.ndarray]:
    """The sunlit crescent and the earthlit part of a merged picture's disc (the earthlit part: the disc
    below a tenth of the crescent's brightness, off its edge)."""
    disc = disks.circle_mask(lum.shape, fit["cx"], fit["cy"], 0.95 * fit["r"])
    top = float(np.percentile(lum[disc], 99.5))
    lit = disc & (lum > 0.25 * top)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    near_lit = cv2.dilate(lit.astype(np.uint8), k, iterations=3).astype(bool)
    earth = disc & ~near_lit & (lum < 0.1 * top)
    return lit, earth


def show(hdr: np.ndarray, fit: dict) -> tuple[np.ndarray, dict]:
    """The merged picture stretched (asinh) with the earthlit part at EARTHLIT_LEVEL and the crescent's
    brightest at white: 0..1."""
    lum = to_lum(hdr)
    lit, earth = lit_and_earthlit(lum, fit)
    sky = float(np.median(lum[~disks.circle_mask(lum.shape, fit["cx"], fit["cy"], 1.05 * fit["r"])])) \
        if (~disks.circle_mask(lum.shape, fit["cx"], fit["cy"], 1.05 * fit["r"])).sum() > 100 else 0.0
    white = float(np.percentile(lum[lit], 99.9)) - sky if lit.any() else float(lum.max()) - sky
    e_mid = (float(np.median(lum[earth])) - sky) if earth.sum() > 100 else 0.01 * white
    x0 = max(e_mid / max(white, 1e-12), 1e-6)
    a = _solve_asinh(x0, EARTHLIT_LEVEL)
    x = np.clip((hdr - sky) / max(white, 1e-12), 0, None)
    y = np.clip(np.arcsinh(a * x) / math.asinh(a), 0, 1).astype(np.float32)
    rep = {"earthlit_to_sunlit": round(e_mid / max(white, 1e-12), 6), "asinh": round(a, 2),
           "sky": round(sky, 6), "white": round(white, 6)}
    return y, rep


def write(out: Path, hdr: np.ndarray, picture: np.ndarray, report: dict) -> list[str]:
    """earthshine_linear.tif (32-bit float), earthshine.tif (16-bit), .png and .jpg, and report.json."""
    from astrocore import dither
    from astrocore.lucky import sources
    from astrocore.lucky.imgutil import to_uint8, to_uint16
    out.mkdir(parents=True, exist_ok=True)
    sources.imwrite(layout.to(out, "earthshine_linear.tif"), hdr.astype(np.float32))
    sources.imwrite(layout.to(out, "earthshine.tif"), to_uint16(picture))
    sources.imwrite(layout.to(out, "earthshine.png"), to_uint8(picture))
    sources.imwrite(layout.to(out, "earthshine.jpg"), dither.to_uint8(picture))
    layout.to(out, "report.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return [*(f"{layout.FINISHED}/earthshine.{kind}" for kind in ("jpg", "png", "tif")), f"{layout.LINEAR}/earthshine_linear.tif"]


def _start(rep: dict) -> float | None:
    """A capture's start (report.json's start_utc) in seconds, or None."""
    from datetime import datetime
    t = rep.get("start_utc")
    if not t:
        return None
    try:
        return datetime.fromisoformat(str(t).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _bracketable(rep: dict, max_lit: float) -> bool:
    """A crescent's whole-disc capture that finished, with its exposure and time (not a mosaic panel)."""
    lit = (rep.get("moon") or {}).get("illuminated")
    return (rep.get("status") == "ok" and not rep.get("mosaic") and bool(rep.get("exposure_ms"))
            and lit is not None and float(lit) <= max_lit and _start(rep) is not None)


def bracket_sets(reports: list[dict], max_gap_min: float = 10.0, min_ratio: float = 2.0,
                 max_lit: float = 0.4) -> list[list[dict]]:
    """The night's bracketed exposures of a crescent among a run's results (report.json contents with an
    "output" folder): crescents through the same filter, each starting within max_gap_min of the one before,
    with at least two different exposures, the longest at least min_ratio times the shortest. Each set in
    time order; a capture is in one set at most."""
    by_filter: dict[str, list[dict]] = {}
    for r in reports:
        if _bracketable(r, max_lit):
            by_filter.setdefault(str(r.get("filter") or ""), []).append(r)
    out = []
    for rs in by_filter.values():
        rs.sort(key=_start)
        run = [rs[0]]
        for r in rs[1:] + [None]:
            if r is not None and _start(r) - _start(run[-1]) <= max_gap_min * 60:
                run.append(r)
                continue
            exps = [float(x["exposure_ms"]) for x in run]
            if len(run) >= 2 and max(exps) >= min_ratio * min(exps):
                out.append(run)
            run = [r] if r is not None else []
    return sorted(out, key=lambda s: _start(s[0]))


def merge_folders(folders, log=print) -> tuple[np.ndarray, dict, dict, np.ndarray, dict]:
    """The run folders merged: (hdr, merge report, the merged disc's fit, the picture, its report).
    Raises ValueError."""
    runs = [read_run(f) for f in folders]
    hdr, mrep = merge(runs, log)
    fit = disks.fit_limb(to_lum(hdr))
    if not fit.get("ok"):
        raise ValueError("no limb found in the merged picture")
    picture, srep = show(hdr, fit)
    return hdr, mrep, fit, picture, srep


def turn_to_north(picture: np.ndarray, fit: dict, rotation_deg: float | None, margin: float):
    """The picture turned by the angle its frame's run was turned (to the Moon's north, or as the run's
    orientation asked) and cropped round the disc like the run's own pictures; (picture, report)."""
    from astrocore.lucky import orient
    return orient.rotate_crop(picture, fit, rotation_deg, margin)


def _longest(reports: list[dict]) -> dict:
    return max(reports, key=lambda r: float(r.get("exposure_ms") or 0))


def run_auto(folders, cfg: dict, rep, tool: str, version: str) -> list[dict]:
    """After a run: each set of bracketed exposures among its capture folders merged and turned to north, into
    an earthshine_processed-* folder beside them. Returns one {"folder", "images", "runs"} for each set made;
    a set that can't be merged is a warning, and the run goes on."""
    from datetime import datetime
    ec = cfg.get("earthshine") or {}
    if not ec.get("enabled", True):
        return []
    reports = []
    for f in folders:
        try:
            r = json.loads(layout.at(f, "report.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        reports.append({**r, "output": str(f)})
    made = []
    for s in bracket_sets(reports, float(ec.get("max_gap_min", 10.0)), float(ec.get("min_exposure_ratio", 2.0)),
                          float(ec.get("max_illuminated", 0.4))):
        runs_ = [Path(r["output"]) for r in s]
        names = ", ".join(f"{r.get('exposure_ms')} ms" for r in s)
        try:
            hdr, mrep, fit, picture, srep = merge_folders(runs_, rep.info)
        except ValueError as e:
            rep.warning(f"earthshine: the bracketed exposures ({names}) could not be merged: {e}")
            continue
        rot = (_longest(s).get("orientation") or {}).get("rotation_deg")
        picture, orep = turn_to_north(picture, fit, rot, float((cfg.get("finish") or {}).get("margin", 0.08)))
        out = runs_[0].parent / f"earthshine_processed-{datetime.now():%Y%m%d-%H%M}_v{version}"
        k = 2
        while out.exists():
            out = runs_[0].parent / f"earthshine_processed-{datetime.now():%Y%m%d-%H%M}-{k}_v{version}"
            k += 1
        report = {"tool": tool, "version": version, "command": "run (earthshine)", "runs": [str(f) for f in runs_],
                  "merge": mrep, "picture": srep,
                  "orientation": {"rotation_deg": orep.get("rotation_deg"),
                                  "from": str(_longest(s).get("output"))}}
        if mrep["clipped_left"]:
            rep.warning("earthshine: the shortest exposure is clipped too, so the brightest part of the crescent "
                        "stays flat. Add a shorter exposure")
        images = write(out, hdr, picture, report)
        rep.info(f"earthshine: {names} merged; earthlit part / sunlit crescent {srep['earthlit_to_sunlit']:.2e}; "
                 f"wrote {out}")
        made.append({"folder": str(out), "images": [str(out / i) for i in images], "runs": [str(f) for f in runs_]})
    return made


def run_cli(args, reporter, tool: str, version: str) -> int:
    """`lunarproc earthshine RUN RUN [...]`: the runs merged and written (see the module's notes).
    Returns the exit code."""
    from datetime import datetime

    from astrocore.lucky.discargs import EXIT_ARGS, EXIT_FAILED, EXIT_OK
    rep = reporter(tool, json_mode=args.json)

    def error(message, code=EXIT_ARGS):
        rep.error(message)
        rep.run_done("error", {})
        return code
    folders = [Path(f) for f in args.runs]
    missing = [str(f) for f in folders if not f.is_dir()]
    if missing:
        return error(f"not a folder: {', '.join(missing)}")
    out = Path(args.out) if args.out else \
        folders[0].parent / f"earthshine_processed-{datetime.now():%Y%m%d-%H%M}_v{version}"
    rep.run_start(["earthshine"], folders[0].parent, out, [f.name for f in folders])
    rep.stage_start("earthshine", total=None, text=f"{len(folders)} exposure{'s' if len(folders) != 1 else ''}")
    try:
        hdr, mrep, fit, picture, srep = merge_folders(folders, rep.info)
    except ValueError as e:
        return error(str(e), EXIT_FAILED)
    report = {"tool": tool, "version": version, "command": "earthshine", "runs": [str(f) for f in folders],
              "merge": mrep, "picture": srep, "orientation": "as shot (the stacks' own, not turned)"}
    if mrep["clipped_left"]:
        rep.warning("the shortest exposure is clipped too: the brightest part of the crescent stays flat. "
                    "Add a shorter exposure")
    images = write(out, hdr, picture, report)
    rep.info(f"earthlit part / sunlit crescent: {srep['earthlit_to_sunlit']:.2e}; wrote {out}")
    rep.stage_done({"earthlit_to_sunlit": srep["earthlit_to_sunlit"], "exposures": len(folders)},
                   {"folder": str(out), "images": images})
    rep.run_done("ok", {"folder": str(out)})
    return EXIT_OK
