"""Stage 3: HDR corona.

  1. prepare   every totality frame: calibrate, measure the Moon, build a
               small registration image (parallel)
  2. align     Sun-fixed solution (align.solve): within runs, chained across
               exposures, checked and gap-filled with the Moon's track
  3. stack     each exposure run at full resolution: warp onto the reference,
               sigma-clipped mean, excluding pixels that were saturated,
               outside the image circle or behind the Moon in that frame
  4. merge     measure each run's true exposure from overlaps with its
               neighbours, then a noise-weighted HDR merge -> linear radiance
  5. render    natural and structure-enhanced looks, black or earthshine Moon,
               plus the contact (diamond ring / beads) images (render.py)

The pictures go to the session's finished folder, the linear ones to linear and the records to
details/hdr (astrocore.layout). Run stacks are temporary (details/hdr/_work) unless hdr.keep_work is set.
"""
from __future__ import annotations

import csv
import functools
import json
import math
import shutil
from concurrent.futures import as_completed
from pathlib import Path

import cv2
import numpy as np
from astrocore import layout as _layout
from astrocore import resources as R
from astrocore.values import to_float as _to_float

from . import drift
from . import frames as _frames
from . import imaging as im
from .align import convert, limb_direction, limb_view, reg_image, solve
from .calibrate import CAL_DIR, Calibrator
from .imaging import smoothstep as _smoothstep
from .workers import count as worker_count
from .workers import pool as worker_pool

HDR_DIR = "hdr"
WORK_WIDTH = 1300            # registration grid width (px)

_CAL: dict = {}


def _calibrator(cal) -> tuple[Calibrator, float]:
    """cal: calibration folder, or (folder, flat_iso_match, min_flat, dark_tolerance)."""
    key = tuple(cal) if isinstance(cal, (tuple, list)) else (cal, False, 0.0, 0.15)
    if key not in _CAL:
        _CAL[key] = Calibrator(Path(key[0]), dark_tolerance=key[3], flat_iso_match=key[1])
    return _CAL[key], key[2]


_f = _to_float          # a number, or the default (nan) if it can't be read: astrocore.values


def load_calibrated(path: str, iso: int, exp: float, cal, split: bool = False, level: bool = False):
    """Calibrated mosaic, Bayer-level 'bad' mask (saturated or outside image circle), meta.

    split=True returns the mask as (saturated, outside_image_circle).
    level=True also returns the raw level (0 = black, 1 = clipping) per Bayer pixel.
    """
    raw, meta = _frames.read_mosaic(Path(path))
    sat = im.saturation_mosaic(raw, meta)
    calib, min_flat = _calibrator(cal)
    img, fmask, _ = calib.apply(raw, iso, exp, meta, min_flat=min_flat)
    outside = np.zeros_like(sat) if fmask is None else ~fmask
    mask = (sat, outside) if split else (sat | outside)
    if level:
        lv = im.raw_level(raw, meta)
        return img, mask, meta, lv
    return img, mask, meta


def noise_estimate(x: np.ndarray, valid: np.ndarray) -> float:
    d = (x[:, 1:] - x[:, :-1])[valid[:, 1:] & valid[:, :-1]]
    if d.size < 100:
        return float(np.std(x)) or 1.0
    return float(1.4826 * np.median(np.abs(d - np.median(d))) / math.sqrt(2)) or 1e-6


# --------------------------------------------------------------------------- 1. prepare

# A fit whose radius differs from the set's median by more than this has found something other
# than the limb (a prominence, the chromosphere, the edge of a saturated area): the Moon's apparent
# size changes by far less than 0.1 % during totality.
MOON_RADIUS_TOL = 0.01
MOON_RADIUS_TOL_PX = 0.3      # ...but never below this: a small Moon's fits differ by a fixed fraction of a pixel (#318)


def radius_tol(r: float) -> float:
    """How far (px) a Moon fit's radius may be from the set's radius r."""
    return max(MOON_RADIUS_TOL * r, MOON_RADIUS_TOL_PX)


def _work_arrays(path, iso, exp, cal_dir, b) -> dict:
    """A frame calibrated and block-averaged onto the work grid: its brightness for registration
    (wl, valid wv) and for the Moon fit (wl_m, wv_m, where saturated pixels count as bright)."""
    img, (sat, outside), meta = load_calibrated(path, iso, exp, cal_dir, split=True)
    sp = im.superpixel_rgb(img, meta["cfa"])
    lum = im.luminance(sp)
    sat_sp = im.mask_to_rgb_grid(sat, full=False)
    out_sp = im.mask_to_rgb_grid(outside, full=False)
    bad_sp = sat_sp | out_sp
    # saturated pixels are bright: fine for finding the limb, so the Moon fit
    # only ignores what lies outside the image circle (saturated -> treated as peak)
    lum_m = np.where(sat_sp, max(float(lum.max()), 1.0), lum)
    return {"wl": im.block_mean(lum, b).astype(np.float32),
            "wl_m": im.block_mean(lum_m, b).astype(np.float32),
            "wv": im.block_mean((~bad_sp).astype(np.float32), b) > 0.99,
            "wv_m": im.block_mean((~out_sp).astype(np.float32), b) > 0.99,
            "shape_raw": img.shape, "cfa": meta["cfa"],
            "bad_frac": float(bad_sp.mean()), "sat_frac": float(sat_sp.mean()),
            "lum_sp": lum, "bad_sp": bad_sp}


def refine_on_work_grid(moon: dict, lum_sp: np.ndarray, bad_sp: np.ndarray, b: int) -> None:
    """Refine a Moon fit on the work grid (block b of the half-resolution grid) from its dark edge on the
    half-resolution grid, in place. The coarse centre is kept as moon["coarse"]; moon["refined"] holds the
    move and scatter in work-grid pixels, or False when the edge didn't give a reliable centre."""
    def to_sp(v):
        return (v + 0.5) * b - 0.5
    ref = refine_moon_centre(lum_sp, bad_sp, to_sp(moon["cx"]), to_sp(moon["cy"]), moon["r"] * b)
    if ref is None:
        moon["refined"] = False
        return
    moon["coarse"] = [float(moon["cx"]), float(moon["cy"])]
    moon["cx"] = (ref["cx"] + 0.5) / b - 0.5
    moon["cy"] = (ref["cy"] + 0.5) / b - 0.5
    moon["refined"] = {"move": ref["move"] / b, "rms": ref["rms"] / b, "sectors": ref["sectors"]}


def share_refinement(prepared: dict, run_of: dict) -> dict:
    """Move every fitted frame of a run by the run's median refinement, when at least half of the run's
    fitted frames were refined from their own edge. A run's frames share the coarse fit's bias, while
    each frame's own refinement carries its noise: in the faintest runs of a real set, frames scattered by
    about 2 px about a run median that a brighter run pins to a few tenths. Frames whose fit came from a
    neighbour's position, or whose own edge was unclear, move with their run too. A run with fewer
    refined frames keeps each frame's own refinement. Returns counts and moves (work-grid pixels):
    refined, shared, the median move, and each run's median move."""
    by_run: dict = {}
    for fid in prepared:
        by_run.setdefault(run_of.get(fid), []).append(fid)
    refined, shared, moves, run_moves = 0, 0, [], {}
    for key, fids in by_run.items():
        fitted = [f for f in fids if prepared[f]["moon"].get("ok")]
        done = [f for f in fitted if prepared[f]["moon"].get("refined")]
        refined += len(done)
        moves += [prepared[f]["moon"]["refined"]["move"] for f in done]
        if not done:
            continue
        own = {f: (prepared[f]["moon"]["cx"] - prepared[f]["moon"]["coarse"][0],
                   prepared[f]["moon"]["cy"] - prepared[f]["moon"]["coarse"][1]) for f in done}
        dx = float(np.median([v[0] for v in own.values()]))
        dy = float(np.median([v[1] for v in own.values()]))
        run_moves[key] = float(np.hypot(dx, dy))
        if len(done) * 2 < len(fitted):
            continue
        for f in fitted:
            mo = prepared[f]["moon"]
            if f in own:
                cx0, cy0 = mo["coarse"]
                mo["refined"]["own"] = [float(own[f][0]), float(own[f][1])]
            else:
                cx0, cy0 = float(mo["cx"]), float(mo["cy"])
                mo["coarse"] = [cx0, cy0]
                mo["refined"] = {"from_run": True}
                shared += 1
            mo["cx"], mo["cy"] = cx0 + dx, cy0 + dy
            mo["refined"]["move"] = float(np.hypot(dx, dy))
    return {"refined": refined, "shared": shared, "median": float(np.median(moves)) if moves else 0.0,
            "by_run": run_moves}


def _refine_rescued_one(args) -> tuple:
    """One frame whose Moon fit came from a neighbour's position: its Moon refined from its own edge, and
    its registration image, which masks the Moon, made again (None when the Moon didn't move)."""
    path, iso, exp, cal_dir, b, moon, noise = args
    w = _work_arrays(path, iso, exp, cal_dir, b)
    refine_on_work_grid(moon, w["lum_sp"], w["bad_sp"], b)
    if not moon["refined"]:
        return moon, None
    reg = reg_image(w["wl"], w["wv"], (moon["cx"], moon["cy"], moon["r"]), noise)
    return moon, (reg[0].astype(np.float16), reg[1])


def refine_rescued(prepared: dict, frames_in: list, cal, b: int, run_map=map) -> int:
    """Refine the frames whose Moon fit came after _prepare, from a neighbour's position. They are the ones
    that need it most: the short exposures, where the coarse fit fails or finds a wrong radius, so their
    centre is only as good as their neighbour's. Each is read again, rather than kept in memory since
    _prepare. Returns how many were refined from their own edge."""
    todo = [f for f in frames_in if prepared[f["id"]]["moon"].get("ok") and "refined" not in prepared[f["id"]]["moon"]]
    args = [(f["path"], f["iso"], f["exp"], cal, b, prepared[f["id"]]["moon"], prepared[f["id"]]["noise"])
            for f in todo]
    for f, (moon, reg) in zip(todo, run_map(_refine_rescued_one, args), strict=True):
        prepared[f["id"]]["moon"] = moon
        if reg is not None:
            prepared[f["id"]]["reg"] = reg
    return sum(bool(prepared[f["id"]]["moon"]["refined"]) for f in todo)


def _refine_report(prepared: dict, frames_in: list, s_: float) -> dict:
    """report.json's summary of the Moon-centre refinement (#868), in output pixels: how many frames were
    refined from their own edge or moved with their run, and each run's median move."""
    by_run: dict = {}
    n_own = n_run = 0
    for f in frames_in:
        ref = prepared[f["id"]]["moon"].get("refined")
        if not ref:
            continue
        n_run += bool(ref.get("from_run"))
        n_own += not ref.get("from_run")
        by_run.setdefault(f["run"], []).append(ref["move"] * s_)
    return {"from_own_edge": n_own, "from_run": n_run,
            "median_move_px_by_run": {k: round(float(np.median(v)), 2) for k, v in sorted(by_run.items())}}


def _prepare(args) -> dict:
    fid, path, iso, exp, cal_dir, b, r_guess, refine = args
    w = _work_arrays(path, iso, exp, cal_dir, b)
    wl, wv, wl_m, wv_m = w["wl"], w["wv"], w["wl_m"], w["wv_m"]
    noise = noise_estimate(wl, wv)
    moon = fit_moon_checked(wl_m, wv_m, r_guess)
    if refine and moon["ok"]:
        refine_on_work_grid(moon, w["lum_sp"], w["bad_sp"], b)
    reg = reg_image(wl, wv, (moon["cx"], moon["cy"], moon["r"]) if moon["ok"] else None, noise)
    return {"id": fid, "reg": (reg[0].astype(np.float16), reg[1]), "moon": moon, "noise": noise,
            "shape_work": wl.shape, "shape_raw": w["shape_raw"], "cfa": w["cfa"],
            "level": float(np.percentile(wl[wv], 99.5)) if wv.any() else 0.0,
            "bad_frac": w["bad_frac"], "sat_frac": w["sat_frac"],
            # Retain original precision only when a failed fit may need a retry.
            "work": (wl, wv, wl_m, wv_m) if not moon["ok"] else None}


def odd_radius_fits(radii: dict, tol: float = MOON_RADIUS_TOL) -> tuple[float | None, list]:
    """The set's Moon radius (median of the good fits) and the fits whose radius is off it by more
    than tol (a fraction), or MOON_RADIUS_TOL_PX on a small Moon: those have found something other
    than the limb."""
    if not radii:
        return None, []
    r0 = float(np.median(list(radii.values())))
    odd = [i for i, r in radii.items() if abs(r - r0) > max(tol * r0, MOON_RADIUS_TOL_PX)]
    if odd and len(odd) < len(radii):
        r0 = float(np.median([r for i, r in radii.items() if i not in odd]))
    return r0, odd


REFINE_SECTORS = 120          # sectors around the limb for the centre refinement (#868)
REFINE_RAYS = 8               # rays averaged per sector, for faint short exposures
REFINE_MIN_SECTORS = 0.5      # share of sectors that must give an edge for the refined centre to be used
REFINE_MAX_RMS = 0.006        # largest scatter of the sectors' edges about the circle (of the radius)
REFINE_MAX_MOVE = 0.03        # largest move from the coarse fit (of the radius)
REFINE_MIN_R = 40.0           # px on the half-resolution grid: smaller Moons keep their coarse fit


def moon_edge_points(lum: np.ndarray, bad: np.ndarray, cx: float, cy: float, r: float) -> tuple:
    """Where the Moon's dark edge is, sector by sector: (angles, distance past the circle (cx, cy, r)).
    Each sector's radial profile is averaged over REFINE_RAYS rays, and its edge is where it crosses half
    way from the Moon's level to the corona's just outside. That needs no slope, so it holds in short
    exposures where the corona next to the Moon is faint. A sector touching saturated or unusable pixels,
    or with no clear step, gives NaN."""
    span = max(0.08 * r, 12.0)
    ds = np.arange(-span, span + 0.01, 0.25, dtype=np.float32)
    th = np.linspace(0, 2 * np.pi, REFINE_SECTORS * REFINE_RAYS, endpoint=False)
    x = (cx + (r + ds[None, :]) * np.cos(th[:, None])).astype(np.float32)
    y = (cy + (r + ds[None, :]) * np.sin(th[:, None])).astype(np.float32)
    p = cv2.remap(lum.astype(np.float32), x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=np.nan)
    b = cv2.remap(bad.astype(np.float32), x, y, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=1)
    p = np.where(b > 0, np.nan, p).reshape(REFINE_SECTORS, REFINE_RAYS, -1)
    n = np.isfinite(p).sum(axis=1)
    prof = np.where(n > 0, np.nansum(p, axis=1) / np.maximum(n, 1), np.nan)
    ins = (ds > -span) & (ds < -0.03 * r - 3)          # on the Moon, clear of the blurred edge
    out = (ds > 0.016 * r + 2) & (ds < 0.027 * r + 4)   # the corona just outside
    near = (ds > -0.03 * r - 3) & (ds < 0.02 * r + 2)
    k = np.ones(5, np.float32) / 5
    edge = np.full(REFINE_SECTORS, np.nan)
    for i, q in enumerate(prof):
        if np.isnan(q).any():
            continue
        lo, hi = float(np.median(q[ins])), float(np.median(q[out]))
        if not hi > lo + 3 * max(float(np.std(q[ins])), 1e-9):
            continue
        half = 0.5 * (lo + hi)
        qs = np.convolve(q, k, "same")
        j = np.flatnonzero((qs[:-1] < half) & (qs[1:] >= half) & near[:-1])
        if j.size:
            j = j[-1]
            edge[i] = ds[j] + (half - qs[j]) / (qs[j + 1] - qs[j]) * 0.25
    return th.reshape(REFINE_SECTORS, REFINE_RAYS).mean(axis=1), edge


def refine_moon_centre(lum: np.ndarray, bad: np.ndarray, cx: float, cy: float, r: float) -> dict | None:
    """The Moon's centre from its dark edge at the frame's own resolution, for a coarse fit (cx, cy, r) on
    the same grid; the radius is kept. The coarse fit runs on a grid 4 to 8 times coarser, where the
    bright chromosphere on one side can pull it: a few pixels off-centre put the dark edge farther out
    than fitted on one side and closer in on the other, so the corona next to the Moon was corrected too
    little on one side and too much on the other (#868). None when too few sectors show an edge, they
    scatter too much, or the centre would move too far."""
    from scipy.optimize import least_squares
    if r < REFINE_MIN_R:
        return None
    th, e = moon_edge_points(lum, bad, cx, cy, r)
    ok = np.isfinite(e)
    if ok.mean() < REFINE_MIN_SECTORS:
        return None
    px, py = cx + (r + e) * np.cos(th), cy + (r + e) * np.sin(th)
    c = np.array([cx, cy])
    sd = 0.0
    for _ in range(3):                                   # robust: prominences and lunar mountains drop out
        qx, qy = px[ok], py[ok]

        def res(q, qx=qx, qy=qy):
            return np.hypot(qx - q[0], qy - q[1]) - r - q[2]
        sol = least_squares(res, [c[0], c[1], 0.0], loss="soft_l1", f_scale=1.0)
        c = sol.x[:2]
        rr = np.hypot(px - c[0], py - c[1]) - r - sol.x[2]
        sd = 1.4826 * float(np.median(np.abs(rr[ok])))
        ok &= np.abs(rr) < 3 * max(sd, 0.3)
        if ok.mean() < REFINE_MIN_SECTORS:
            return None
    move = float(np.hypot(c[0] - cx, c[1] - cy))
    if sd > REFINE_MAX_RMS * r or move > REFINE_MAX_MOVE * r:
        return None
    return {"cx": float(c[0]), "cy": float(c[1]), "move": move, "rms": sd, "sectors": int(ok.sum()),
            "edge_offset": float(sol.x[2])}


def fit_moon_checked(wl_m, wv_m, r_guess, guesses=None, r_known=None) -> dict:
    """Fit the Moon from the frame's own dark-disk guess, or from given guesses."""
    tried = []
    cands = _moon_guesses(wl_m, wv_m, r_guess) if guesses is None else [("neighbour frame", g) for g in guesses]
    best = m = None
    for src, g in cands:
        m = im.fit_moon(wl_m.astype(np.float32), g, wv_m)
        _check_radius(m, r_guess, r_known)
        m["guess"] = [float(g[0]), float(g[1]), float(g[2])]
        m["guess_source"] = src
        tried.append(f"{src}: {'ok' if m['ok'] else m.get('reason', 'failed')}")
        best = _better(best, m)
    if best is None and r_known:                 # partial limb: hold the radius, fit the centre
        for src, g in cands:
            m = im.fit_moon_fixed_radius(wl_m.astype(np.float32), (g[0], g[1]), r_known, wv_m)
            m["guess"] = [float(g[0]), float(g[1]), float(r_known)]
            m["guess_source"] = src + ", fixed radius"
            tried.append(f"{src}, fixed radius: {'ok' if m['ok'] else m.get('reason', 'failed')}")
            best = _better(best, m)
    out = best or m
    out["attempts"] = tried
    return out


def _moon_guesses(wl_m, wv_m, r_guess) -> list[tuple]:
    """Where to start the Moon's fit from the frame itself: its dark disk (with the expected radius
    when the disk's is far off), else the frame's centre."""
    g = im.initial_moon(wl_m, wv_m)
    if g is not None and 0.6 * r_guess < g[2] < 1.4 * r_guess:
        return [("dark disk", g)]
    if g is not None:
        return [("dark disk, expected radius", (g[0], g[1], r_guess))]
    return [("frame centre", (wl_m.shape[1] / 2, wl_m.shape[0] / 2, r_guess))]


def _check_radius(m: dict, r_guess: float, r_known) -> None:
    """Mark a Moon fit failed when its radius is off the set's (when known) or far from expected."""
    if m["ok"] and r_known and abs(m["r"] - r_known) > radius_tol(r_known):
        m["ok"] = False
        m["reason"] = f"radius {m['r']:.1f} px off the set's {r_known:.1f}"
    elif m["ok"] and not (0.85 * r_guess < m["r"] < 1.15 * r_guess):
        m["ok"] = False
        m["reason"] = f"radius {m['r']:.0f} px far from expected {r_guess:.0f}"


def _better(best: dict | None, m: dict) -> dict | None:
    """The better of two Moon fits: a good fit with more limb points."""
    return m if m["ok"] and (best is None or m["inliers"] > best["inliers"]) else best


# --------------------------------------------------------------------------- 3. stack

def _finite(o):
    """JSON-safe copy: numpy types to Python, NaN/inf to null (strict JSON for a GUI)."""
    if isinstance(o, dict):
        return {str(k): _finite(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_finite(v) for v in o]
    if isinstance(o, np.ndarray):
        return _finite(o.tolist())
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        return float(o) if math.isfinite(o) else None
    return o


SMALL_F = 8          # block size of the small per-run maps


MOON_RIM_MIN_PX = 2.0        # the rim is never narrower than this, whatever the Moon's size


def moon_rim_weight(shape: tuple, mc: tuple, margin: float, rim_frac: float) -> np.ndarray | None:
    """A frame's weight next to its Moon: 0 out to `margin` past the Moon's edge, then rising smoothly to 1
    over `rim_frac` of the Moon's radius (at least MOON_RIM_MIN_PX). Seeing and the optics blur the Moon's
    dark edge into the corona, so the corona just past it reads low; a run whose data there kept full
    weight drew a thin dark arc along its Moon's edge in the merge. With the weight lowered, the run's
    count falls there and the merge takes the corona from runs whose Moon was elsewhere. None when
    rim_frac is 0."""
    if rim_frac <= 0:
        return None
    h, w = shape
    cx, cy, r = mc
    rim = max(rim_frac * r, MOON_RIM_MIN_PX)
    out = np.ones((h, w), np.float32)
    reach = r + margin + rim
    x0, x1 = max(int(np.floor(cx - reach)), 0), min(int(np.ceil(cx + reach)) + 1, w)
    y0, y1 = max(int(np.floor(cy - reach)), 0), min(int(np.ceil(cy + reach)) + 1, h)
    if x0 >= x1 or y0 >= y1:
        return out
    yy, xx = np.ogrid[y0:y1, x0:x1]
    d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) - (r + margin)
    out[y0:y1, x0:x1] = _smoothstep(d / rim)
    return out


# ---- the Moon's blurred edge (#558). Seeing and the optics spread the dark Moon into the corona next to it,
# so each frame reads low just past its Moon's edge. Where no other run sees that corona clear, the merge
# keeps the low data and a dark ring hugs the black Moon. The blur is measured where one run's rim overlaps
# corona another run sees clear (its Moon was elsewhere), as an edge spread: a Gaussian core and exponential
# wings, with a shift for a fitted edge that falls short of the dark one. Each frame is then divided by the
# fraction of the corona the blurred Moon leaves.
MOON_EDGE_FAR = 0.04         # past this (lunar radii, at least 12 px) from its Moon, a frame counts as clear
MOON_EDGE_FLOOR = 0.4        # never divide by less than this (the corona deep in the blur stays as it is)
MOON_EDGE_MIN_BINS = 10      # half-pixel distance bins with data needed for a fit
MOON_EDGE_MAX_RMS = 0.04     # a fit leaving more than this rms misfit is not trusted
MOON_EDGE_MIN_UNITS = 6      # comparisons (frame pair x 30 degree sector) a run needs for a blur of its own
MOON_EDGE_NEAR = 3.0         # px past the margin by which a run's data must start to fit its blur freely
MOON_EDGE_ANCHOR = 0.005     # else each px of blur or shift off the other runs' costs like this much misfit
MOON_EDGE_BIN = 0.5          # px: width of the distance bins of an edge profile
MOON_EDGE_SECTORS = 12       # sectors around the limb, each compared on its own


def moon_edge_spread(d, p: dict) -> np.ndarray:
    """Fraction of the corona lost to the dark Moon at `d` px past the fitted edge, for the blur `p`."""
    from scipy.special import erfc
    x = np.asarray(d, np.float64) - p["shift_px"]
    core = 0.5 * erfc(x / (p["sigma_px"] * math.sqrt(2)))
    lam = max(p["wing_px"], 1e-3)
    wing = np.where(x >= 0, 0.5 * np.exp(-np.maximum(x, 0) / lam), 1 - 0.5 * np.exp(np.minimum(x, 0) / lam))
    return (1 - p["wing"]) * core + p["wing"] * wing


def moon_edge_factor(shape: tuple, mc: tuple, p: dict) -> np.ndarray | None:
    """What to divide a frame by next to its Moon: the fraction of the corona the blurred Moon leaves,
    never below MOON_EDGE_FLOOR, and 1 where the blur no longer reaches."""
    h, w = shape
    cx, cy, r = mc
    reach = r + p["shift_px"] + 6 * p["sigma_px"] + 8 * p["wing_px"]
    x0, x1 = max(int(np.floor(cx - reach)), 0), min(int(np.ceil(cx + reach)) + 1, w)
    y0, y1 = max(int(np.floor(cy - reach)), 0), min(int(np.ceil(cy + reach)) + 1, h)
    if x0 >= x1 or y0 >= y1:
        return None
    yy, xx = np.ogrid[y0:y1, x0:x1]
    d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) - r
    out = np.ones((h, w), np.float32)
    out[y0:y1, x0:x1] = np.maximum(1 - moon_edge_spread(d, p), MOON_EDGE_FLOOR)
    return out


def _edge_fit_frame(it, cal, full, shape, box):
    """One frame on the output grid's annulus `box` (y0, x0, h, w): luminance above the dark Moon's level (NaN
    where unusable), the distance past its own Moon's edge, and where it is bright enough to compare others
    with. The Moon's level is taken off because in the shortest exposures a black level off by one ADU
    would be several percent of the corona."""
    img, (sat, outside), meta, lv = load_calibrated(it["path"], it["iso"], it["exp"], cal, split=True, level=True)
    rgb = im.demosaic_bilinear(img, meta["cfa"]) if full else im.superpixel_rgb(img, meta["cfa"])
    h, w = shape
    rgb = rgb[:h, :w]
    ok = ~(im.mask_to_rgb_grid(sat, full) | im.mask_to_rgb_grid(outside, full))[:h, :w]
    lvg = im.level_to_rgb_grid(lv, full)[:h, :w]
    y0, x0, bh, bw = box
    m = np.asarray(it["m"], np.float64)[:2].copy()
    m[:, 2] += m[:, :2] @ np.array([x0, y0], np.float64)    # the crop's origin
    flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    mf = m.astype(np.float32)
    lum = im.luminance(cv2.warpAffine(rgb, mf, (bw, bh), flags=flags, borderMode=cv2.BORDER_CONSTANT, borderValue=0))
    okw = cv2.warpAffine(ok.astype(np.float32), mf, (bw, bh), flags=flags, borderMode=cv2.BORDER_CONSTANT,
                         borderValue=0) > 0.999
    lw = cv2.warpAffine(lvg, mf, (bw, bh), flags=flags, borderMode=cv2.BORDER_CONSTANT, borderValue=1)
    yy, xx = np.mgrid[0:bh, 0:bw].astype(np.float64)
    fx = m[0, 0] * xx + m[0, 1] * yy + m[0, 2]
    fy = m[1, 0] * xx + m[1, 1] * yy + m[1, 2]
    cx, cy, r = it["moon"]
    d = (np.hypot(fx - cx, fy - cy) - r).astype(np.float32)
    usable = okw & (lw < 0.5)
    dark = usable & (d < -MOON_EDGE_FAR * r) & (d > -4 * MOON_EDGE_FAR * r)
    if dark.sum() >= 300:
        lum = lum - float(np.mean(lum[dark]))
    return np.where(usable, lum, np.nan).astype(np.float32), d, usable & (lw > 0.01) & (lum > 0)


WING_REPORT_MIN = 0.005       # wings carrying less of the light than this go unmentioned in the log


def moon_edge_message(edge: dict) -> str:
    """The log line for a fitted Moon-edge blur. The wings' share has one decimal place, and is left out
    when it rounds below WING_REPORT_MIN: "0% in wings reaching about 20 px" read as a contradiction."""
    wings = ""
    if edge["wing"] >= WING_REPORT_MIN:
        wings = f", with {edge['wing'] * 100:.1f}% of the light in wings reaching about {edge['wing_px']:.0f} px"
    text = (f"the Moon's edge is blurred by {edge['sigma_px']:.1f} px{wings}; each frame's corona next to its "
            f"Moon is corrected for it ({edge['loss_at_margin'] * 100:.0f}% at the margin)")
    runs = edge.get("runs")
    if runs:
        text += "; by run: " + ", ".join(f"{k} {p['sigma_px']:.1f} px ({p['loss_at_margin'] * 100:.0f}%)"
                                         for k, p in sorted(runs.items())) + "; the others use the shared blur"
    return text


def edge_profiles(la, da, lb, db, ang, far: float) -> list:
    """One picture's brightness over another's against the distance `da` past the first's own Moon edge,
    where the second's Moon is clear (`db` >= far): one profile per sector of the limb, in bins of
    MOON_EDGE_BIN px out to far + 40 (NaN where a bin has too few pixels).

    Each is the ratio of the two sums in a bin, not the median of pixel ratios, and pixels are chosen by
    the second picture alone, so noise in a faint first picture averages out instead of biasing it. Each
    is then divided by a straight line fitted from far / 2 on, beyond the blur's reach: haze gradients and
    exposure differences between the two would otherwise pass for blur."""
    n = int(round((far + 40) / MOON_EDGE_BIN))
    ok = np.isfinite(la) & np.isfinite(lb) & (db >= far) & (da >= 0) & (da < n * MOON_EDGE_BIN)
    if ok.sum() < 300:
        return []
    ib = np.minimum((da[ok] / MOON_EDGE_BIN).astype(np.int64), n - 1)
    sec = (ang[ok] / (360.0 / MOON_EDGE_SECTORS)).astype(np.int64) % MOON_EDGE_SECTORS
    idx = sec * n + ib
    size = MOON_EDGE_SECTORS * n
    sa = np.bincount(idx, la[ok].astype(np.float64), size).reshape(-1, n)
    sb = np.bincount(idx, lb[ok].astype(np.float64), size).reshape(-1, n)
    cnt = np.bincount(idx, minlength=size).reshape(-1, n)
    x = (np.arange(n) + 0.5) * MOON_EDGE_BIN
    out = []
    for a, b, c in zip(sa, sb, cnt, strict=True):
        good = (c >= 40) & (b > 0)
        trend = good & (x >= far / 2)
        if trend.sum() < 0.6 * (x >= far / 2).sum() or (good & (x < far / 2)).sum() < 5:
            continue
        q = np.where(good, a / np.where(b > 0, b, 1), np.nan)
        line = np.polyval(np.polyfit(x[trend], q[trend], 1, w=np.sqrt(c[trend])), x)
        if not (line > 0).all():
            continue
        out.append(q / line)
    return out


def _edge_frames(jobs: list) -> dict | None:
    """The first and middle frame of each run on a ring around the Moons, for comparing their Moon edges:
    luminance, distance past its own Moon's edge, and position angle. None when fewer than two runs have a
    Moon in the frame."""
    frames = []
    for j in jobs:
        key, items, cal, full, shape = j[:5]
        withm = [it for it in items if it.get("moon") is not None]
        for it in {id(x): x for x in (withm[:1] + withm[len(withm) // 2:len(withm) // 2 + 1])}.values():
            frames.append((key, it, cal, full, shape))
    if len({f[0] for f in frames}) < 2:
        return None
    r = float(np.median([f[1]["moon"][2] for f in frames]))
    far = max(MOON_EDGE_FAR * r, 12.0)
    ring = moon_ring([moon_on_output(f[1]) for f in frames], r, far, frames[0][4])
    if ring is None:
        return None
    data = []
    for key, it, cal, full, shp in frames:
        lum, d, bright = _edge_fit_frame(it, cal, full, shp, ring["box"])
        lum = lum[ring["mask"]]
        data.append((key, lum, np.where(bright[ring["mask"]], lum, np.nan), d[ring["mask"]].astype(np.float16)))
    return {"data": data, "r": r, "far": far, "ang": ring["ang"]}


def moon_on_output(it: dict) -> np.ndarray:
    """Where a frame's Moon centre falls on the output grid."""
    m = np.asarray(it["m"], np.float64)[:2]
    return np.linalg.solve(m[:, :2], np.asarray(it["moon"][:2], np.float64) - m[:, 2])


def moon_ring(centres: list, r: float, far: float, shape: tuple) -> dict | None:
    """The part of the output grid within far + 40 px of some Moon's edge, for Moons at `centres`: its
    bounding box (y0, x0, h, w), the mask within it, and the masked pixels' position angles (degrees)."""
    cs = np.array(centres)
    spread = float(np.max(np.hypot(*(cs - np.median(cs, axis=0)).T))) + 4
    reach = r + far + 40 + spread
    cx, cy = np.median(cs, axis=0)
    y0, y1 = max(int(cy - reach), 0), min(int(cy + reach) + 1, shape[0])
    x0, x1 = max(int(cx - reach), 0), min(int(cx + reach) + 1, shape[1])
    if y0 >= y1 or x0 >= x1:
        return None
    yy, xx = np.mgrid[y0:y1, x0:x1]
    rr = np.hypot(xx - cx, yy - cy)
    mask = (rr > r - spread) & (rr < reach)
    ang = (np.degrees(np.arctan2(yy - cy, xx - cx))[mask] % 360).astype(np.float32)
    return {"box": (y0, x0, y1 - y0, x1 - x0), "mask": mask, "ang": ang}


def _fit_edge_profile(units: list, r: float, far: float, margin: float, wings: tuple | None = None,
                      anchor: tuple | None = None) -> dict | None:
    """The edge spread fitted to the median of `units` (edge_profiles). With `wings` (share, reach) given,
    only the core and the shift are fitted: the wings are the optics' and the same for every run, and one
    run's few comparisons can't tell faint wings from haze. `anchor` (core, shift) holds the fit loosely to
    those values, for a run with no data close to the edge. None when too few bins have data."""
    from scipy.optimize import least_squares
    n = len(units[0])
    x = (np.arange(n) + 0.5) * MOON_EDGE_BIN
    u = np.array(units)
    cnt = np.isfinite(u).sum(axis=0)
    use = (cnt >= max(2, 0.3 * len(units))) & (x < far) if len(units) > 1 else (cnt > 0) & (x < far)
    if use.sum() < MOON_EDGE_MIN_BINS or (use & (x < far / 2)).sum() < 5:
        return None
    xb, yb = x[use], np.nanmedian(u[:, use], axis=0)
    names = ("sigma_px", "shift_px", "wing", "wing_px")

    def spread_of(v):
        return dict(zip(names, (*v, *wings) if wings else v, strict=True))

    def misfit(v):
        return 1 - moon_edge_spread(xb, spread_of(v)) - yb

    def resid(v):
        if anchor is None:
            return misfit(v)
        return np.append(misfit(v), MOON_EDGE_ANCHOR * math.sqrt(len(xb)) * (np.array(v[:2]) - np.array(anchor)))

    lo = [0.3, -0.01 * r - 1, 0.0, 1.0]
    hi = [0.015 * r + 1, 0.01 * r + 1, 0.5, far / 2]
    starts = ([0.003 * r + 0.5, 0.0, 0.05, far / 6], [0.006 * r + 0.5, 0.002 * r, 0.15, far / 3])
    k = 2 if wings else 4
    best = None
    for v0 in starts:
        v0 = np.clip(v0[:k], np.array(lo[:k]) + 1e-6, np.array(hi[:k]) - 1e-6)
        res = least_squares(resid, v0, bounds=(lo[:k], hi[:k]), loss="soft_l1", f_scale=0.02)
        if best is None or res.cost < best.cost:
            best = res
    p = {a: float(b) for a, b in spread_of(best.x).items()}
    p.update({"rms": float(np.sqrt(np.mean(misfit(best.x) ** 2))), "nearest_px": float(xb[0]), "bins": int(use.sum()), "comparisons": len(units),
              "radius_px": r, "loss_at_margin": float(moon_edge_spread(margin, p))})
    if p["rms"] > MOON_EDGE_MAX_RMS:
        p["rejected"] = True
    return p


def fit_moon_edge(jobs: list, margin: float) -> dict | None:
    """The blur of the Moon's edge, fitted where one run's frames see the corona next to their Moon and
    another run's frames see the same corona clear of theirs. `jobs` are _stack_run's arguments. None when
    the runs' Moons never overlap that way.

    One blur is fitted to all the runs together, and then, under "runs", each run's own core and shift
    where the run has at least MOON_EDGE_MIN_UNITS comparisons and the fit holds. Runs do differ (#868):
    the seeing changes, a long exposure adds the mount's drift, and the Moon's fitted radius falls short of
    the dark edge by more in a short exposure. Under one blur for all, some runs are corrected too
    little next to their Moon and others too much."""
    e = _edge_frames(jobs)
    if e is None:
        return None
    by_run: dict = {}
    for ka, la, _, da in e["data"]:
        for kb, _, lb, db in e["data"]:
            if ka != kb:
                by_run.setdefault(ka, []).extend(edge_profiles(la, da, lb, db, e["ang"], e["far"]))
    every = [u for us in by_run.values() for u in us]
    if not every:
        return None
    p = _fit_edge_profile(every, e["r"], e["far"], margin)
    if p is None or p.get("rejected"):
        return p
    wings = (p["wing"], p["wing_px"])
    fits = {}
    for k, us in by_run.items():
        if len(us) >= MOON_EDGE_MIN_UNITS:
            q = _fit_edge_profile(us, e["r"], e["far"], margin, wings)
            if q is not None and not q.get("rejected"):
                fits[k] = q
    near = {k: q for k, q in fits.items() if q["nearest_px"] <= margin + MOON_EDGE_NEAR}
    # A long exposure is saturated right at its Moon's edge. From the blur's tail alone, a wide core with the
    # edge far inside fits as well as the true one, and corrects wildly closer in: hold it near the others'.
    base = near.values() or [p]
    anchor = tuple(float(np.median([q[n] for q in base])) for n in ("sigma_px", "shift_px"))
    for k in fits.keys() - near.keys():
        q = _fit_edge_profile(by_run[k], e["r"], e["far"], margin, wings, anchor)
        q["anchored"] = True
        fits[k] = q
    p["runs"] = dict(sorted(fits.items()))
    return p


EDGE_CHECK_RANGES = (0.10, 0.17, 0.25, 0.35, 0.50, 0.75)   # of MOON_EDGE_FAR's reach: about 4 to 30 px at r = 1000


def _edge_run_data(x: dict, work: Path, factors: dict, mid, r: float, ring: dict) -> tuple:
    """One run's pixels in the ring round the Moons: (run, its brightness where it is near enough
    full and unsaturated, its brightness where it is clear and well exposed, distance past its own
    Moon's edge)."""
    k = x["key"]
    y0, x0, h, w = ring["box"]
    iy, ix = np.nonzero(ring["mask"])

    def part(name):
        return np.load(work / f"run_{k}_{name}.npy", mmap_mode="r")[y0:y0 + h, x0:x0 + w][ring["mask"]]
    c, lv = part("count").astype(np.float32), part("level").astype(np.float32)
    lum = im.luminance(part("stack")[None])[0] / (x["t_eff"] * factors[k])
    d = np.hypot(ix + x0 - mid[0], iy + y0 - mid[1]) - r
    top = max(float(c.max()), 1e-9)
    near = np.where((c >= 0.5 * top) & (lv < 0.5), lum, np.nan).astype(np.float32)
    clear = np.where((c >= 0.9 * top) & (lv > 0.01) & (lv < 0.5) & (lum > 0), lum, np.nan).astype(np.float32)
    return k, near, clear, d.astype(np.float32)


def _edge_percent(u: np.ndarray, edges: np.ndarray) -> list:
    """Percent high or low in each range of distance past the Moon's edge, from a run's levelled
    profiles against the others (None where too few profiles cover a range)."""
    mids = (np.arange(u.shape[1]) + 0.5) * MOON_EDGE_BIN
    pct = []
    for lo, hi in zip(edges[:-1], edges[1:], strict=True):
        v = u[:, (mids >= lo) & (mids < hi)]
        v = v[np.isfinite(v).mean(axis=1) >= 0.5]
        pct.append(round(float(np.median(np.nanmean(v, axis=1)) - 1) * 100, 2) if len(v) >= 3 else None)
    return pct


def moon_edge_check(runs: list, work: Path, factors: dict, centres: dict, r: float) -> dict | None:
    """How well each stacked run agrees with the others next to its own Moon, after the correction for the
    Moon's blurred edge: percent high (+) or low (-) in each range of distance past the run's Moon edge,
    against the runs that see the same corona clear of theirs (#892). Each comparison is levelled beyond
    the blur's reach (edge_profiles), so exposure and haze differences don't count. `centres` holds each
    run's Moon centres on the output grid, one per frame. None when nothing can be compared."""
    runs = [x for x in runs if centres.get(x["key"])]
    if len(runs) < 2:
        return None
    far = max(MOON_EDGE_FAR * r, 12.0)
    mid = {x["key"]: np.mean(centres[x["key"]], axis=0) for x in runs}
    shape = np.load(work / f"run_{runs[0]['key']}_count.npy", mmap_mode="r").shape
    ring = moon_ring(list(mid.values()), r, far, shape)
    if ring is None:
        return None
    data = [_edge_run_data(x, work, factors, mid[x["key"]], r, ring) for x in runs]
    edges = far * np.array(EDGE_CHECK_RANGES)
    by_run = {}
    for ka, la, _, da in data:
        units = [u for kb, _, lb, db in data if kb != ka for u in edge_profiles(la, da, lb, db, ring["ang"], far)]
        if len(units) < 3:
            continue
        pct = _edge_percent(np.array(units), edges)
        if any(q is not None for q in pct):
            by_run[ka] = {"percent": pct, "comparisons": len(units)}
    if not by_run:
        return None
    k, i = max(((k, i) for k, v in by_run.items() for i, q in enumerate(v["percent"]) if q is not None),
               key=lambda t: abs(by_run[t[0]]["percent"][t[1]]))
    return {"distance_px": [[round(float(a), 1), round(float(b), 1)] for a, b in zip(edges[:-1], edges[1:], strict=True)],
            "by_run": by_run, "worst": {"run": k, "distance_px": [round(float(edges[i]), 1), round(float(edges[i + 1]), 1)],
                                        "percent": by_run[k]["percent"][i]}}


def edge_check_message(chk: dict) -> str:
    """The log line for moon_edge_check."""
    w = chk["worst"]
    side = "high" if w["percent"] > 0 else "low"
    return (f"next to the Moon, after the correction, the runs agree with each other within {abs(w['percent']):.1f}% "
            f"(worst: run {w['run']}, {side}, {w['distance_px'][0]:.0f} to {w['distance_px'][1]:.0f} px past its Moon's "
            f"edge; {len(chk['by_run'])} runs could be compared)")


STACK_ROWS = 64               # rows of the frame the stacking arithmetic takes at a time
# A stacking worker's memory, bytes per sensor pixel on top of Python's own (astrocore.resources.OVERHEAD):
# its measured peak (up to 134 and 52), rounded up.
STACK_BYTES_PER_PX = {"full": 145, "half": 60}
HALF_ADVICE = "set hdr.resolution to half"


def stack_workers(requested: int, sensor_px: int, full: bool, rep=None, avail: float | None = None,
                  runs: int = R.MAX_WORKERS) -> int:
    """Worker processes for stacking the runs, one run each: `requested` if given, else as many as the processor
    and the free memory allow, leaving some of both (#900, #948). Says so in the log when memory decides, or when
    it looks too short."""
    per = STACK_BYTES_PER_PX["full" if full else "half"]
    model = {"worker_fixed": per, "worker_band": 0, "parent_loop_fixed": 0, "parent_loop_band": 0, "parent_pictures": 0}
    avail = R.available_ram() if avail is None else avail
    n = R.band_workers(requested, sensor_px, 1, model, runs, avail)
    each, _ = R.band_memory(sensor_px, 1, model)
    if rep is not None and avail:
        if n * each > 0.85 * avail:
            ways = ["close other programs", *(["use fewer workers"] if n > 1 else []), *([HALF_ADVICE] if full else [])]
            rep.warning(f"stacking the runs needs about {R.gb(n * each)} of memory and {R.gb(avail)} is free; if it is "
                        f"slow or fails, {', or '.join(ways)}")
        elif not requested and n < R.band_workers(0, sensor_px, 1, model, runs):
            rep.info(f"stacking {'one run' if n == 1 else f'{n} runs'} at a time: each takes about {R.gb(each)} of "
                     f"memory, and {R.gb(avail)} is free")
    return n


def _load_warped(it: dict, *, cal, full: bool, shape: tuple, moon_margin: float, moon_rim: float, edge,
                 taper: tuple) -> tuple:
    """One frame of a run calibrated, corrected for the Moon's blurred edge and warped onto the
    reference grid: (RGB, usable, raw level, weight, covered), the weight tapering as the raw level
    nears clipping and lowered on the Moon's rim."""
    h, w = shape
    lo, hi = taper
    img, (sat, outside), meta, lv = load_calibrated(it["path"], it["iso"], it["exp"], cal, split=True, level=True)
    rgb = (im.demosaic_bilinear(img, meta["cfa"]) if full else im.superpixel_rgb(img, meta["cfa"]))[:h, :w]
    del img
    satg = im.mask_to_rgb_grid(sat, full)[:h, :w]
    cover = ~im.mask_to_rgb_grid(outside, full)[:h, :w]
    lvg = im.level_to_rgb_grid(lv, full)[:h, :w]
    del sat, outside, lv
    mc = it.get("moon")
    rim_w = None
    if mc is not None:
        cover &= ~im.disk_mask((h, w), mc[0], mc[1], mc[2] + moon_margin)
        rim_w = moon_rim_weight((h, w), mc, moon_margin, moon_rim)
        if edge is not None:
            ef = moon_edge_factor((h, w), mc, edge)
            if ef is not None:
                rgb /= ef[..., None]
            del ef
    valid = cover & ~satg
    m = np.asarray(it["m"], np.float32)[:2]
    flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    rgbw = cv2.warpAffine(rgb, m, (w, h), flags=flags, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    del rgb
    vw = cv2.warpAffine(valid.astype(np.float32), m, (w, h), flags=flags,
                        borderMode=cv2.BORDER_CONSTANT, borderValue=0) > 0.999
    cw = cv2.warpAffine(cover.astype(np.float32), m, (w, h), flags=flags,
                        borderMode=cv2.BORDER_CONSTANT, borderValue=0) > 0.999
    lw = cv2.warpAffine(lvg, m, (w, h), flags=flags, borderMode=cv2.BORDER_CONSTANT, borderValue=1)
    wt = (_smoothstep((hi - lw) / max(hi - lo, 1e-6)) * vw).astype(np.float32)
    if rim_w is not None:
        wt *= cv2.warpAffine(rim_w, m, (w, h), flags=flags, borderMode=cv2.BORDER_CONSTANT, borderValue=1)
    return rgbw, vw, lw, wt, cw


def _every_4th(rgbw, vw, lw) -> tuple:
    """Every 4th pixel's luminance, usable flag and raw level, for the frame-to-frame scale."""
    return im.luminance(rgbw[::4, ::4]), vw[::4, ::4].copy(), lw[::4, ::4].copy()


def _frame_scale(frame4: tuple, ref4: tuple) -> float:
    """A frame's brightness relative to its run's middle frame, from every 4th pixel of each."""
    lum, v4, l4 = frame4
    rl, rv, r4 = ref4
    # well-exposed pixels first; faint runs fall back to dimmer ones (the
    # median of many noisy ratios is still accurate)
    both = v4 & rv
    for lo_l, hi_l in ((0.03, 0.6), (0.004, 0.6)):
        sel = both & (l4 > lo_l) & (l4 < hi_l) & (r4 > lo_l) & (r4 < hi_l)
        if sel.sum() >= 2000:
            num, den = lum[sel], rl[sel]
            if lo_l < 0.03:                      # ratio of sums over brightness bins: robust to noise
                return float(np.sum(num) / max(np.sum(den), 1e-9))
            return float(np.median(num / np.maximum(den, 1e-9)))
    return 1.0


def _stack_run(args) -> dict:
    """Warp every frame of one run onto the reference grid and combine them.

    * Each frame is scaled to the run's middle frame (median ratio over pixels
      well exposed in both), correcting haze or thin cloud that changes from
      frame to frame. Without this, pixels where only the dimmest frames stay
      unsaturated come out too dark, drawing lines along brightness contours.
    * Each frame's weight tapers smoothly as its raw level nears clipping.
    * Weighted, sigma-clipped mean (weighted Welford for numerical stability).
      Clipping needs enough frames: where fewer than 3 (effective) frames are
      usable, e.g. where most are saturated, nothing is rejected; and the
      tolerance never drops below the expected photon + read noise. Otherwise
      the clipping itself draws thin noisy lines along brightness contours.
    * Where the weights change pixel by pixel between frames that disagree,
      the stack speckles; that speckle is measured (SpeckleAcc) and saved as
      a small excess map for the merge (#556).
    The run's raw level per pixel (for the merge's run-to-run taper) is the
    mean over every frame covering it, saturated ones included. Averaging only
    the frames still usable made a mostly saturated run look unsaturated, so it
    kept full weight with its one or two dimmest frames, which sit on the
    sensor's compressed top end: speckled lines along brightness contours.
    """
    (key, items, cal, full, shape, clip_sigma, moon_margin, work_dir, small_f, taper, noise_model,
     moon_rim) = args[:12]
    edge = args[12] if len(args) > 12 else None              # the Moon's edge blur, from fit_moon_edge
    gain_e, read_sig = noise_model                           # ADU per electron, read noise (ADU)
    h, w = shape
    lo, hi = taper

    load = functools.partial(_load_warped, cal=cal, full=full, shape=(h, w), moon_margin=moon_margin,
                             moon_rim=moon_rim, edge=edge, taper=(lo, hi))
    ref4 = _every_4th(*load(items[len(items) // 2])[:3])

    def scale_of(rgbw, vw, lw):
        return _frame_scale(_every_4th(rgbw, vw, lw), ref4)

    # The arithmetic below goes in blocks of rows: the same values, without a temporary the size of the frame
    # for each step of it. With the arrays dropped as soon as they are used, that halves the memory (#900).
    rows = [slice(y, min(y + STACK_ROWS, h)) for y in range(0, h, STACK_ROWS)]
    wsum = np.zeros((h, w), np.float32)
    w2sum = np.zeros((h, w), np.float32)
    mean = np.zeros((h, w, 3), np.float32)
    m2 = np.zeros((h, w, 3), np.float32)
    lsum = np.zeros((h, w), np.float32)
    ncov = np.zeros((h, w), np.float32)
    scales = []
    two_pass = len(items) >= 4
    spk = None if two_pass else SpeckleAcc((h, w))           # the speckle from per-pixel weights (#556)
    for it in items:                                         # pass 1: weighted Welford
        x, vw, lw, wt, cw = load(it)
        sc = scale_of(x, vw, lw)
        del vw
        scales.append(sc)
        x /= sc
        for b in rows:
            wb = wt[b]
            w_new = wsum[b] + wb
            r = np.where(w_new > 0, wb / np.maximum(w_new, 1e-12), 0)[..., None]
            d = x[b] - mean[b]
            mean[b] += r * d
            m2[b] += wb[..., None] * d * (x[b] - mean[b])
            wsum[b] = w_new
            w2sum[b] += wb * wb
            lsum[b] += cw[b] * lw[b]
        ncov += cw
        del lw, cw
        if spk is not None:
            lum = im.luminance(x)
            del x
            spk.add(lum, wt)
    level = np.where(ncov > 0, lsum / np.maximum(ncov, 1e-6), 1.0).astype(np.float16)
    del lsum, ncov, wt
    base = Path(work_dir) / f"run_{key}"
    np.save(f"{base}_level.npy", level)
    np.save(f"{base}_smalll.npy", im.block_mean(level.astype(np.float32), small_f).astype(np.float32))
    del level
    if two_pass:                                             # pass 2: clipped weighted mean
        tol, clip_ok = m2, np.empty((h, w), bool)            # the tolerance takes the place of the variance
        for b in rows:
            std = np.sqrt(m2[b] / np.maximum(wsum[b], 1e-6)[..., None])
            expected = 0.7 * np.sqrt(gain_e * np.maximum(mean[b], 0) + read_sig ** 2)   # demosaicing averages a little
            tol[b] = clip_sigma * np.maximum(std, expected) + 1e-3 * np.abs(mean[b]) + 1.0
            clip_ok[b] = wsum[b] * wsum[b] / np.maximum(w2sum[b], 1e-12) >= 3.0     # effective number of frames
        del m2, w2sum, std, expected
        stack = np.zeros((h, w, 3), np.float32)
        spk = SpeckleAcc((h, w))                             # its weight sum is the stack's own
        for it, sc in zip(items, scales, strict=True):
            x, vw, lw, wt, cw = load(it)
            del vw, lw, cw
            x /= sc
            for b in rows:
                keep = (wt[b] > 0) & ((np.abs(x[b] - mean[b]) <= tol[b]).all(axis=-1) | ~clip_ok[b])
                wt[b] = np.where(keep, wt[b], 0)
                stack[b] += wt[b][..., None] * x[b]
            lum = im.luminance(x)
            del x
            spk.add(lum, wt)
            del lum, wt
        del tol, clip_ok
        count = np.empty((h, w), np.float32)
        for b in rows:
            wk = spk.w[b]
            stack[b] = np.where(wk[..., None] > 0, stack[b] / np.maximum(wk, 1e-6)[..., None], mean[b])
            count[b] = np.where(wk > 0, wk, wsum[b])
        del mean, wsum
    else:
        stack, count = mean, wsum
        del mean, wsum, m2, w2sum
    _CAL.clear()                                             # the next run has masters of its own
    np.save(f"{base}_stack.npy", stack)
    np.save(f"{base}_count.npy", count)
    # each block's mean weighted by the run's count: a block half outside the run would read half as bright,
    # and the gain fields use blocks next to the Moon, where coverage ends and the blurred rim has little weight
    lum = im.luminance(stack)
    del stack
    small_c = im.block_mean(count, small_f).astype(np.float32)
    small = (im.block_mean(lum * count, small_f) / np.maximum(im.block_mean(count, small_f), 1e-12)).astype(np.float32)
    np.save(f"{base}_small.npy", small)
    np.save(f"{base}_smallc.npy", small_c)
    frame_var = LUM_VAR * 0.49 * (gain_e * np.maximum(lum, 0) + read_sig ** 2)   # demosaicing averages a little (0.7^2)
    np.save(f"{base}_smallx.npy", spk.excess(frame_var, small_f))
    return {"key": key, "frames": len(items), "coverage": float((count > 0).mean()),
            "frame_scales": [round(x, 4) for x in scales]}


# --------------------------------------------------------------------------- 4. merge

def _pair_ratio(sa, sb, ca, cb, la, lb, ta: float, tb: float, max_level: float) -> tuple:
    """(S_b / t_b) / (S_a / t_a) over pixels well exposed in both runs: (ratio, pixels, how)."""
    # every frame valid in both runs (no saturation, inside image circle)
    # and well above each run's noise
    full_a = ca >= 0.99 * max(float(ca.max()), 1e-9)
    full_b = cb >= 0.99 * max(float(cb.max()), 1e-9)
    na = noise_estimate(sa, full_a)
    nb = noise_estimate(sb, full_b)
    # strictest selection first (clear of clipping, high signal); relax if
    # the overlap is too small, e.g. between the two longest exposures
    good, tier = None, 0
    for tier, (lvl_max, snr) in enumerate(((max_level, 30), (0.75, 15), (0.85, 8))):  # noqa: B007 (read after the loop)
        g = full_a & full_b & (sa > snr * na) & (sb > snr * nb)
        if la is not None:
            g &= (la < lvl_max) & (lb < lvl_max)
        good = g
        if g.sum() >= 50:
            break
    if good.sum() < 50:
        return 1.0, int(good.sum()), "nominal: no usable overlap"
    r = float(np.median((sb[good] / tb) / (sa[good] / ta)))
    return r, int(good.sum()), "measured" if tier == 0 else "measured (relaxed)"


def _solve_factors(keys: list, idx: dict, measured: dict, ref_key) -> dict:
    """The exposure factors (the reference run's is 1) as the weighted least-squares solution in log
    space of the measured pair ratios; a run no pair reaches gets its exposure neighbour's factor."""
    # least squares in log k with k[ref] = 1: rows (a, b) say log k_b - log k_a = log r_ab
    rows, rhs, wts = [], [], []
    for (a, b), (r, n, _) in measured.items():
        row = np.zeros(len(keys))
        row[idx[b]], row[idx[a]] = 1.0, -1.0
        rows.append(row); rhs.append(math.log(r)); wts.append(math.log(max(n, 2)))
    touched = {k for pair in measured for k in pair}
    for i in range(len(keys) - 1):                      # runs no pair reaches: their neighbour's factor
        a, b = keys[i], keys[i + 1]
        if a not in touched or b not in touched:
            row = np.zeros(len(keys))
            row[i + 1], row[i] = 1.0, -1.0
            rows.append(row); rhs.append(0.0); wts.append(1e-3)
    row = np.zeros(len(keys))
    row[idx[ref_key]] = 1.0
    rows.append(row); rhs.append(0.0); wts.append(1e6)
    a_ = np.array(rows) * np.sqrt(np.array(wts))[:, None]
    sol, *_ = np.linalg.lstsq(a_, np.array(rhs) * np.sqrt(np.array(wts)), rcond=None)
    return {key: float(math.exp(sol[idx[key]] - sol[idx[ref_key]])) for key in keys}


def _factor_warnings(keys: list, teff: dict, k: dict, resid: dict) -> list[str]:
    """Pairs whose measured ratio is far off the joint solution, and neighbouring runs at shutter
    speeds that are accurate whose factors still differ by more than 20 %."""
    warnings = []
    for p_, v in resid.items():
        if abs(v) > 10:
            warnings.append(f"runs {p_.replace('->', ' and ')}: their measured brightness ratio is {v:+.0f}% "
                            "off the joint solution (haze changing between them, or a poor overlap)")
    for a, b in zip(keys[:-1], keys[1:], strict=True):
        if min(teff[a], teff[b]) >= 1 / 60 and abs(k[b] / k[a] - 1) > 0.2:
            warnings.append(f"runs {a} and {b} ({teff[a]:g} s and {teff[b]:g} s) differ by {(k[b] / k[a] - 1) * 100:+.0f}% "
                            "beyond their exposures: shutters are accurate at these speeds, so likely haze or cloud")
    return warnings


def exposure_factors(runs: list[dict], small: dict, small_c: dict, ref_key, small_l: dict | None = None,
                     max_level: float = 0.6, reach: int = 3) -> dict:
    """Correct nominal exposures from the overlap of runs taken at different exposures.

    For runs a, b: median of (S_b / t_b) / (S_a / t_a) over pixels that are well exposed (above
    noise, not saturated) in both. Every pair up to `reach` steps apart in exposure is measured, and
    the factors (relative to the reference run's nominal exposure) are the least-squares solution in
    log space, each pair weighted by the log of its overlap: one bad pair can't move every run beyond
    it, as a chain of neighbours would. A run with no measured pair keeps its exposure neighbour's
    factor. Returns {"factor", "pair_ratio" (neighbours, as before), "pair_ratio_more" (the other
    measured pairs), "pair_residual" (measured over fitted ratio, %), "warnings"}.
    """
    order = sorted(runs, key=lambda r: r["t_eff"])
    keys = [r["key"] for r in order]
    teff = {r["key"]: r["t_eff"] for r in order}
    idx = {k: i for i, k in enumerate(keys)}
    ratio = {}
    for i, a in enumerate(keys):
        for b in keys[i + 1:i + 1 + reach]:
            ratio[(a, b)] = _pair_ratio(small[a], small[b], small_c[a], small_c[b],
                                        None if small_l is None else small_l[a],
                                        None if small_l is None else small_l[b], teff[a], teff[b], max_level)
    measured = {p: v for p, v in ratio.items() if not v[2].startswith("nominal")}
    k = _solve_factors(keys, idx, measured, ref_key)
    resid = {f"{a}->{b}": round((r / (k[b] / k[a]) - 1) * 100, 2) for (a, b), (r, _, _) in measured.items()}
    warnings = _factor_warnings(keys, teff, k, resid)
    return {"factor": k,
            "pair_ratio": {f"{a}->{b}": ratio[(a, b)] for a, b in zip(keys[:-1], keys[1:], strict=True)},
            "pair_ratio_more": {f"{a}->{b}": v for (a, b), v in ratio.items() if idx[b] - idx[a] > 1},
            "pair_residual": resid, "warnings": warnings}


# Blocks with at least this fraction of a run's full frame count measure its brightness for the gain
# fields. Next to the Moon a run's count falls over the rim (moon_rim) and its saturation taper, and
# runs start there: a stricter limit left the gain fields extrapolating within 30-60 px of each
# run's Moon edge, where its brightness most needs matching.
GAIN_FULL_COUNT = 0.9
# erode the measured area this far from outer coverage edges (frame border, image circle) only;
# toward the Moon the blocks are kept, since their means are over covered pixels
GAIN_ERODE_MOON_SIDE = False


def _moon_side_hole(g: np.ndarray) -> np.ndarray:
    """The parts of ~g not connected to the map's border: the Moon with its saturated surround."""
    n, lab = cv2.connectedComponents((~g).astype(np.uint8), connectivity=8)
    edge = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    return (lab > 0) & ~np.isin(lab, edge)


def gain_fields(runs: list[dict], small: dict, small_c: dict, small_l: dict, factors: dict, ref_key,
                sigma_px: float, iterations: int = 5, max_level=0.6) -> tuple[dict, dict]:
    """Smooth brightness corrections per run, matching every run to the others.

    One exposure factor per run cannot fix brightness differences that vary
    across the field: a haze gradient that changes between runs, light
    scattered in the air, or a flat field that fits the lights imperfectly
    near the image circle's edge. Where one run's coverage ends (frame
    border, image circle, saturation), such a difference shows as a seam:
    faint in the natural look, strong in the enhanced one.

    On the small maps, each run is compared with the consensus of all other
    runs where both are well exposed; the log ratio is smoothed (scale
    `sigma_px`) and extended across the run's whole coverage, then applied.
    Repeated a few times, the runs converge to one consistent picture. A
    gradient shared by all runs cannot be seen this way and stays.

    The comparison reaches up to where each run starts next to the Moon
    (blocks with GAIN_FULL_COUNT of its full count, not eroded on that side):
    runs start there, and an unmatched difference becomes a thin arc once
    the merge feathers each run's edge.
    """
    keys = [r["key"] for r in runs]
    te = {r["key"]: r["t_eff"] * factors[r["key"]] for r in runs}
    lq, good, wt = {}, {}, {}
    k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    for k in keys:
        sm, c = small[k], small_c[k]
        full_c = c >= GAIN_FULL_COUNT * max(float(c.max()), 1e-9)
        nz = noise_estimate(sm, full_c)
        snr = sm / max(nz, 1e-9)
        lim = max_level.get(k, 0.6) if isinstance(max_level, dict) else max_level
        g = full_c & (small_l[k] < lim) & (snr > 20)
        hole = np.zeros_like(g) if GAIN_ERODE_MOON_SIDE else _moon_side_hole(g)
        g = cv2.erode((g | hole).astype(np.uint8), k3).astype(bool) & g   # away from outer coverage edges
        good[k] = g
        lq[k] = np.where(g, np.log(np.maximum(sm, 1e-9) / te[k]), 0).astype(np.float32)
        wt[k] = np.where(g, np.minimum(snr, 300.0) ** 2, 0).astype(np.float32)
    gain = {k: np.zeros_like(lq[k]) for k in keys}
    if len(keys) < 2 or sigma_px <= 0:
        return gain, {}

    def blur(a, sg):
        return cv2.GaussianBlur(a, (0, 0), sg)

    for _ in range(iterations):
        acc = sum(wt[k] * (lq[k] + gain[k]) for k in keys)
        wsum = sum(wt[k] for k in keys)
        new = {}
        for k in keys:
            wo = wsum - wt[k]
            others = (acc - wt[k] * (lq[k] + gain[k])) / np.maximum(wo, 1e-9)
            ov = good[k] & (wo > 0)
            if ov.sum() < 30:
                new[k] = gain[k]
                continue
            r = np.where(ov, others - lq[k], 0).astype(np.float32)
            ww = np.where(ov, np.minimum(wt[k], wo), 0).astype(np.float32)
            ww /= max(float(ww.max()), 1e-12)
            glob = float(np.sum(r * ww) / max(np.sum(ww), 1e-12))
            n1, d1 = blur(r * ww, sigma_px), blur(ww, sigma_px)
            n2, d2 = blur(r * ww, 4 * sigma_px), blur(ww, 4 * sigma_px)
            g1 = n1 / np.maximum(d1, 1e-12)
            g2 = n2 / np.maximum(d2, 1e-12)
            a1 = np.clip(d1 / (0.2 * max(float(d1.max()), 1e-12)), 0, 1)
            a2 = np.clip(d2 / (0.05 * max(float(d2.max()), 1e-12)), 0, 1)
            g = a1 * g1 + (1 - a1) * (a2 * g2 + (1 - a2) * glob)
            new[k] = np.clip(g, -0.4, 0.4).astype(np.float32)
        gain = new
    # the reference run keeps its level (exposure factors are relative to it)
    off = float(np.sum(gain[ref_key] * wt[ref_key]) / max(np.sum(wt[ref_key]), 1e-12)) if ref_key in gain else 0.0
    stats = {}
    for k in keys:
        gain[k] = gain[k] - off
        cov = small_c[k] > 0
        v = gain[k][cov] if cov.any() else gain[k].ravel()
        stats[k] = {"p5_pct": round(float(np.expm1(np.percentile(v, 5))) * 100, 2),
                    "median_pct": round(float(np.expm1(np.median(v))) * 100, 2),
                    "p95_pct": round(float(np.expm1(np.percentile(v, 95))) * 100, 2)}
    return gain, stats


def linearity(runs: list[dict], small: dict, small_c: dict, small_l: dict, factors: dict, gains: dict,
              tolerance: float = 0.015) -> dict:
    """Where each run's response stops being linear, measured against its shorter neighbour.

    Sensors compress their response some way below clipping, and how far
    below can differ between exposures (it did for one 0.8 s run in the 2024
    data: 8% low at 65% of full scale). For each run, its radiance divided by
    its next-shorter neighbour's (both brightness-matched) is followed as the
    run's raw level rises, using only pixels where the neighbour is well
    within its linear range. The knee is the first level where the ratio falls
    `tolerance` below its value at levels 0.15-0.4.
    """
    order = sorted(runs, key=lambda r: r["t_eff"] * factors[r["key"]])
    out = {}
    for a, b in zip(order[:-1], order[1:], strict=True):
        ka, kb = a["key"], b["key"]
        la = small[ka] / (a["t_eff"] * factors[ka]) * np.exp(gains[ka])
        lb = small[kb] / (b["t_eff"] * factors[kb]) * np.exp(gains[kb])
        ca, cb = small_c[ka], small_c[kb]
        lva, lvb = small_l[ka], small_l[kb]
        ok = (ca >= 0.99 * max(float(ca.max()), 1e-9)) & (cb > 0.2 * max(float(cb.max()), 1e-9)) \
            & (lva < 0.45) & (la > 0) & (lb > 0)
        q = np.where(ok, lb / np.where(la > 0, la, 1.0), np.nan)
        base = ok & (lvb > 0.15) & (lvb < 0.4)
        curve, knee = [], None
        if base.sum() >= 50:
            ref = float(np.nanmedian(q[base]))
            for lo_ in np.arange(0.40, 0.90, 0.05):
                sel = ok & (lvb >= lo_) & (lvb < lo_ + 0.05)
                if sel.sum() < 30:
                    continue
                v = float(np.nanmedian(q[sel]) / ref)
                curve.append([round(float(lo_), 2), round(v, 4)])
                if knee is None and v < 1 - tolerance:
                    knee = round(float(lo_), 2)
        out[kb] = {"knee": knee, "ratio_by_level": curve, "against": ka}
    return out


def _upsample(g: np.ndarray, f: int, shape: tuple) -> np.ndarray:
    """Small-map field (f x f block means) back to the full grid."""
    h, w = shape
    up = cv2.resize(g.astype(np.float32), (g.shape[1] * f, g.shape[0] * f), interpolation=cv2.INTER_LINEAR)
    out = np.empty((h, w), np.float32)
    hh, ww = min(h, up.shape[0]), min(w, up.shape[1])
    out[:hh, :ww] = up[:hh, :ww]
    if ww < w:
        out[:hh, ww:] = up[:hh, ww - 1:ww]
    if hh < h:
        out[hh:, :] = out[hh - 1:hh, :]
    return out


# How far below a run's measured knee its weight in the merge reaches zero (in raw level). The knee is the
# first 0.05-wide level bin whose response is 1.5 % low, so the compression starts within the bin before;
# and a pixel's level is the mean over the run's frames, whose brightness differs by several percent.
KNEE_MARGIN = 0.1


def tapers_from_linearity(lin: dict, taper: tuple, margin: float = KNEE_MARGIN) -> tuple[dict, dict]:
    """Per run with a measured knee below taper[1]: its merge taper (weight 1 below lo, 0 from hi on),
    ending `margin` below the knee, and the highest level its gain field may be fitted on (the knee
    less 0.05, at most 0.6). Runs with no knee keep the default taper."""
    lo_t, hi_t = taper
    tapers, limits = {}, {}
    for k_, v_ in lin.items():
        if v_["knee"] is not None and v_["knee"] < hi_t:
            hi_k = max(v_["knee"] - margin, 0.3)
            tapers[k_] = (max(0.05, min(lo_t, hi_k - 0.25)), hi_k)
            limits[k_] = min(0.6, max(v_["knee"], 0.3) - 0.05)
    return tapers, limits


# A run's stack can be noisier at the pixel scale than its photon and read noise predict (#556). Near the
# top of a run's range its frames stop agreeing after scaling (a brighter frame compresses more), and the
# clipping and saturation masks, and the per-frame taper, then weight a different subset of frames in each
# pixel: each pixel averages a different mix of frames that disagree, and the stack speckles. _stack_run
# measures that speckle directly (SpeckleAcc); where it lifts a run's noise more than NOISE_EXCESS_TOL
# times its model, the merge lowers the run's weight in step with the extra variance.
NOISE_EXCESS_TOL = 1.5
SPECKLE_SIGMA = 4.0           # px: the scale over which a frame's brightness is taken as smooth
SPECKLE_SHIFT = 0.1           # no speckle is measured where a frame's smoothing window's centre is shifted
                              # by more than this many SPECKLE_SIGMA: next to a mask edge (#869)
LUM_VAR = 0.25 ** 2 + 0.5 ** 2 + 0.25 ** 2   # luminance noise variance over one channel's (imaging.luminance)


class SpeckleAcc:
    """The part of a weighted stack that comes from its weights changing pixel by pixel between frames
    that disagree. Each frame's smooth brightness (its luminance blurred over SPECKLE_SIGMA, within its
    own valid pixels) is stacked twice: with the stack's own weights, and with those weights blurred the
    same way. Where frames agree, or the weights are smooth, the two are equal; noise and the corona's own
    structure cancel, as every frame sees the same structure. Their difference is the speckle.

    No speckle is measured where any frame's smoothing window is lopsided: where the centre of its valid
    part is shifted by more than SPECKLE_SHIFT of SPECKLE_SIGMA (from the gradient of the blurred mask).
    Next to a mask edge (its Moon, a saturated area, its coverage) a frame's smooth brightness is then a
    one-sided mean, which the corona's steep fall biases, so frames whose masks differ seemed to disagree
    and the measure flagged every run along its Moon's edge (#869). Pixels left out one by one, scattered
    as clipping leaves them, take weight from the whole window about evenly and hardly shift its centre,
    so their speckle is still measured."""

    def __init__(self, shape: tuple):
        self.a = np.zeros(shape, np.float32)
        self.w = np.zeros(shape, np.float32)
        self.w2 = np.zeros(shape, np.float32)
        self.b = np.zeros(shape, np.float32)
        self.ws = np.zeros(shape, np.float32)
        self.edge = np.zeros(shape, bool)     # where some frame's smoothing window is cut by its masks

    def add(self, lum: np.ndarray, w: np.ndarray) -> None:
        on = w > 0
        v = on.astype(np.float32)
        bv = cv2.GaussianBlur(v, (0, 0), SPECKLE_SIGMA)
        v *= lum
        mu = cv2.GaussianBlur(v, (0, 0), SPECKLE_SIGMA)
        del v
        far = ~(bv > 1e-3)
        np.maximum(bv, 1e-6, out=bv)
        mu /= bv
        mu[far] = 0
        # how far the smoothing window's centre is shifted, in SPECKLE_SIGMA
        gx = cv2.Sobel(bv, cv2.CV_32F, 1, 0, ksize=3) / 8.0
        gy = cv2.Sobel(bv, cv2.CV_32F, 0, 1, ksize=3) / 8.0
        shift = SPECKLE_SIGMA * np.sqrt(gx * gx + gy * gy) / bv
        del gx, gy, bv
        self.edge |= on & (shift > SPECKLE_SHIFT)
        del shift
        self.a += w * mu
        self.w += w
        self.w2 += w * w
        ws = cv2.GaussianBlur(w.astype(np.float32), (0, 0), SPECKLE_SIGMA)
        self.b += ws * mu
        self.ws += ws

    def speckle(self) -> np.ndarray:
        ok = (self.w > 0) & (self.ws > 1e-6) & ~self.edge
        return np.where(ok, self.a / np.maximum(self.w, 1e-12) - self.b / np.maximum(self.ws, 1e-12), 0)

    def excess(self, frame_var: np.ndarray, f: int) -> np.ndarray:
        """Per f x f block: the stack's noise variance with the speckle over its noise model's alone.
        frame_var is one frame's modelled luminance noise variance per pixel; the stack's is that over
        its effective number of frames."""
        sp = self.speckle()
        n_eff = self.w * self.w / np.maximum(self.w2, 1e-12)
        model = np.where(self.w > 0, frame_var / np.maximum(n_eff, 1e-6), 0)
        num = im.block_mean((sp * sp).astype(np.float32), f)
        den = im.block_mean(model.astype(np.float32), f)
        return np.where(den > 0, 1.0 + num / np.maximum(den, 1e-30), 1.0).astype(np.float32)


NOISE_REPORT_COUNT = 0.5      # the noise report covers blocks with at least this share of a run's frames


def noise_weight(ex: np.ndarray) -> np.ndarray:
    """Merge-weight factor from a block noise-excess map: 1 up to NOISE_EXCESS_TOL, then falling as the
    inverse of the excess beyond it (an excess of 4 gives 0.29)."""
    return 1.0 / np.maximum(1.0, ex - (NOISE_EXCESS_TOL - 1.0))


FEATHER_NEAR = 0.02           # below this the edge feather is a plain smoothstep, above it a squared one


def edge_feather(d: np.ndarray) -> np.ndarray:
    """A run's weight from its distance to an edge of its coverage, in feather widths: 0 at the edge, 1 a width in.

    A run is least accurate in its first pixels past an edge: next to its own Moon it can still read a few
    percent off, where thin haze spreads the light wider than the Moon-edge correction follows. A longer
    exposure has 10 to 20 times the weight of the run already there, so with a plain smoothstep it took over
    within those pixels and drew a thin arc (#557). The square of the smoothstep brings it in later. Within a
    few pixels of the edge (a smoothstep under FEATHER_NEAR) it stays plain: there every run is close to its
    own Moon, and squaring would hand the limb to whichever Moon stood a pixel further away, however noisy."""
    f = _smoothstep(d)
    return f * (f + FEATHER_NEAR) / (1 + FEATHER_NEAR)


def merge(runs: list[dict], work_dir: Path, factors: dict, read_noise: dict, alpha100: float,
          shape: tuple, taper: tuple = (0.5, 0.85), feather_px: float = 48.0,
          gains: dict | None = None, small_f: int = 8, tapers: dict | None = None,
          noise: dict | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Noise-weighted HDR merge into linear radiance (ADU/s at ISO 100).

    Each run is first scaled by its exposure factor and smooth gain field
    (see gain_fields). Its weight is 1/variance, multiplied by
      * a saturation taper: 1 below taper[0] of the clipping level, falling
        smoothly to 0 at taper[1], so runs hand over gradually, not at a seam
      * an edge feather: ramping up over feather_px from any edge of the run's
        coverage (frame border, image circle, Moon, saturated area): see
        edge_feather
      * a noise factor: lower where the run's stack speckles beyond its
        noise model (SpeckleAcc, measured while stacking). When `noise` is a dict, each run's block excess map
        and the share of its area weighted down are put in it.
    """
    h, w = shape
    num = np.zeros((h, w, 3), np.float32)
    den = np.zeros((h, w), np.float32)
    lo, hi = taper
    for r in runs:
        base = work_dir / f"run_{r['key']}"
        s = np.load(f"{base}_stack.npy")
        c = np.load(f"{base}_count.npy").astype(np.float32)
        lv = np.load(f"{base}_level.npy").astype(np.float32)
        te = r["t_eff"] * factors[r["key"]]
        lo, hi = (tapers or {}).get(r["key"], taper)
        lum = np.maximum(im.luminance(s), 0)
        alpha = alpha100 * r["iso"] / 100.0                  # ADU per electron at this ISO
        sig_r = read_noise.get(r["iso"], 8.0)
        wgt = c * te * te / (alpha * lum + sig_r ** 2)       # 1 / variance of radiance
        x = np.clip((hi - lv) / max(hi - lo, 1e-6), 0, 1)
        wgt *= x * x * (3 - 2 * x)                            # smoothstep saturation taper
        xpath = Path(f"{base}_smallx.npy")
        if xpath.exists() and np.isfinite(NOISE_EXCESS_TOL):
            ex = np.load(xpath)
            nw = noise_weight(ex)
            if (nw < 1).any():
                wgt *= _upsample(nw, small_f, (h, w))
            if noise is not None:
                used = im.block_mean(lv, small_f)[: ex.shape[0], : ex.shape[1]] < hi   # where it has weight
                cb = im.block_mean(c.astype(np.float32), small_f)[: ex.shape[0], : ex.shape[1]]
                used &= cb >= NOISE_REPORT_COUNT * max(float(cb.max()), 1e-9)   # not its sparse edges (#869)
                if used.any():
                    noise[r["key"]] = {"excess": ex, "down_frac": float((nw[used] < 0.99).mean()),
                                       "max_excess": float(ex[used].max()),
                                       "p99_excess": float(np.percentile(ex[used], 99))}
        if feather_px > 0:
            dist = cv2.distanceTransform((c > 0).astype(np.uint8), cv2.DIST_L2, 5)
            wgt *= edge_feather(dist / feather_px)
        if gains and r["key"] in gains:
            s *= np.exp(_upsample(gains[r["key"]], small_f, (h, w)))[..., None]
        num += (wgt / te)[..., None] * s
        den += wgt
        del s, c, lum, wgt, lv
    rad = np.where(den[..., None] > 0, num / np.maximum(den, 1e-30)[..., None], 0.0).astype(np.float32)
    return rad, den > 0


# --------------------------------------------------------------------------- driver

def read_rows(manifest: Path) -> list[dict]:
    with open(manifest, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def group_runs(rows: list[dict], cls: str) -> dict:
    """Frames of one class grouped by exposure run (consecutive ISO + exposure)."""
    sel = sorted((r for r in rows if r.get("cls") == cls), key=lambda r: _f(r.get("t_rel_s"), 0.0))
    runs: dict = {}
    last, n = None, 0
    for r in sel:
        key = r.get("run") or ""
        sig = (key, r["iso"], r["exposure_s"]) if key else (r["iso"], r["exposure_s"])
        if sig != last:
            n += 1
            last = sig
        runs.setdefault(f"{n:02d}", []).append(r)
    return runs


def _reject_odd_radii(prepared: dict, frames_in: list[dict], cal, b: int, rep):
    """Reject the Moon fits whose radius is well off the others' (to be refitted from a neighbour),
    keeping their work arrays for the refit. Returns the set's radius (None without enough fits)."""
    r_known, odd = odd_radius_fits({i: p["moon"]["r"] for i, p in prepared.items() if p["moon"]["ok"]})
    if not odd:
        return r_known
    byid = {f["id"]: f for f in frames_in}
    for fid in odd:
        p, f = prepared[fid], byid[fid]
        p["moon"]["ok"] = False
        p["moon"]["radius_rejected"] = True
        p["moon"]["reason"] = f"radius {p['moon']['r']:.1f} px off the set's {r_known:.1f}"
        p["moon"].setdefault("attempts", []).append(p["moon"]["reason"])
        w = _work_arrays(f["path"], f["iso"], f["exp"], cal, b)
        p["work"] = (w["wl"], w["wv"], w["wl_m"], w["wv_m"])
    off = f"{MOON_RADIUS_TOL:.0%}" if MOON_RADIUS_TOL * r_known >= MOON_RADIUS_TOL_PX else f"{MOON_RADIUS_TOL_PX:g} px"
    rep.warning(f"{len(odd)} Moon fit(s) with a radius more than {off} off the others' "
                f"{r_known:.1f} px rejected and refitted: {', '.join(sorted(odd))}")
    return r_known


def _refine_centres(prepared: dict, frames_in: list[dict], cal, b: int, workers: int, rep) -> None:
    """The Moon's centre refined from its dark edge, and the refinement shared within each run."""
    with worker_pool(max_workers=workers) as pool:
        refine_rescued(prepared, frames_in, cal, b, pool.map)
    stats = share_refinement(prepared, {f["id"]: f["run"] for f in frames_in})
    if stats["refined"]:
        to_full = 2 * b                                      # work grid -> full resolution
        worst = max(stats["by_run"].items(), key=lambda kv: kv[1])
        rep.info(f"the Moon's centre refined from its dark edge in {stats['refined']} frame(s), "
                 f"{stats['shared']} more moved with their run: median move {stats['median'] * to_full:.1f} px, "
                 f"largest run median {worst[1] * to_full:.1f} px (run {worst[0]})")


def _prepare_frames(cal, full, rep, runs_rows, summary_inv, refine=True, requested=0):
    """Step 1: each frame calibrated onto the work grid, its Sun and Moon fitted (failed Moon fits retried from
    the nearest good frames). requested: hdr.workers."""
    # ---- 1. prepare
    frames_in = []
    for key, rs in runs_rows.items():
        for r in rs:
            frames_in.append({"id": Path(r["path"]).name, "path": r["path"], "iso": int(_f(r["iso"], 100)),
                              "exp": _f(r["exposure_s"]), "t": _f(r["t_rel_s"], 0.0), "run": key})
    scale = summary_inv.get("plate_scale") or {}
    r_full = scale.get("moon_radius_px") or scale.get("sun_radius_px") or 1000.0     # the Sun: within 7 % of the Moon
    # work grid: superpixel (half res) block-averaged by b
    probe_img, _, _ = load_calibrated(frames_in[0]["path"], frames_in[0]["iso"], frames_in[0]["exp"], cal)
    width_sp = probe_img.shape[1] // 2
    b = max(1, int(round(width_sp / WORK_WIDTH)))
    r_guess = r_full / (2 * b)
    rep.info(f"{len(frames_in)} totality frames in {len(runs_rows)} exposure runs; "
             f"output at {'full' if full else 'half'} resolution")
    prepared = {}
    workers = worker_count("moon", int(probe_img.size), requested, len(frames_in), rep)
    with worker_pool(max_workers=workers) as pool:
        args = [(f["id"], f["path"], f["iso"], f["exp"], cal, b, r_guess, refine) for f in frames_in]
        for i, res in enumerate(pool.map(_prepare, args, chunksize=2)):
            prepared[res["id"]] = res
            rep.progress(i + 1, len(args), "prepared")
    shape_raw = prepared[frames_in[0]["id"]]["shape_raw"]

    # retry failed Moon fits from the nearest frames (in time) whose fit worked:
    # the pointing hardly changes over a few seconds
    tmap = {f["id"]: f["t"] for f in frames_in}
    r_known = _reject_odd_radii(prepared, frames_in, cal, b, rep)
    ok_ids = [i for i, p in prepared.items() if p["moon"]["ok"]]
    first_ok = len(ok_ids)
    if not ok_ids:
        # No neighbour can rescue a failed fit, so its work arrays are no longer needed.
        for p in prepared.values():
            p.pop("work", None)
    rescued = _retry_failed_fits(prepared, ok_ids, tmap, r_guess, r_known)
    for p in prepared.values():
        p.pop("work", None)
    n_ok = sum(p["moon"]["ok"] for p in prepared.values())
    rep.info(f"Moon limb fitted in {n_ok}/{len(prepared)} frames ({first_ok} directly, {rescued} from a neighbour's position)")
    if refine:
        _refine_centres(prepared, frames_in, cal, b, workers, rep)
    return b, frames_in, prepared, r_guess, r_known, shape_raw, tmap



def _retry_failed_fits(prepared: dict, ok_ids: list, tmap: dict, r_guess: float, r_known: float | None) -> int:
    """Refit each failed (or rejected) Moon fit from the nearest frames in time whose fit worked: the
    pointing hardly changes over a few seconds. A fit rejected for its radius keeps that mark when its
    refit succeeds, so the report can list it. Returns how many were rescued."""
    rescued = 0
    for fid, p in prepared.items():
        if p["moon"]["ok"] or not ok_ids:
            continue
        near = sorted(ok_ids, key=lambda i: abs(tmap[i] - tmap[fid]))[:3]
        guesses = [(prepared[i]["moon"]["cx"], prepared[i]["moon"]["cy"], prepared[i]["moon"]["r"]) for i in near]
        wl, wv, wl_m, wv_m = p["work"]
        m2 = fit_moon_checked(wl_m.astype(np.float32), wv_m, r_guess, guesses, r_known=r_known)
        m2["attempts"] = p["moon"].get("attempts", []) + m2["attempts"]
        if m2["ok"]:
            if p["moon"].get("radius_rejected"):
                m2["radius_rejected"] = True
            p["moon"] = m2
            reg = reg_image(wl.astype(np.float32), wv, (m2["cx"], m2["cy"], m2["r"]), p["noise"])
            p["reg"] = (reg[0].astype(np.float16), reg[1])
            rescued += 1
        else:
            p["moon"]["attempts"] = m2["attempts"]
        p.pop("work", None)  # free this frame's work arrays now, not only at the end
    return rescued

MOON_SPEED_WARN = 0.15       # a fitted Moon speed this far off the ephemeris casts doubt on its direction too


def _limb_view_one(args) -> dict | None:
    """One frame's view of the detail next to its limb (align.limb_view), on the half-resolution grid."""
    path, iso, exp, cal, b, moon, t = args
    w = _work_arrays(path, iso, exp, cal, b)
    return limb_view(w["lum_sp"], w["bad_sp"], ((moon[0] + 0.5) * b - 0.5, (moon[1] + 0.5) * b - 0.5, moon[2] * b), t)


def moon_direction(frames_in: list, prepared: dict, cal, b: int, moon_speed: float | None, run_map=map,
                   at_once: int = 1) -> dict | None:
    """The Moon's direction over the Sun from the detail next to the limb, one frame per exposure run: the one
    nearest the run's middle whose Moon is fitted. moon_speed: px/s on the work grid. run_map, at_once: a worker
    pool's map and its workers."""
    if not moon_speed:
        return None
    runs: dict = {}
    for f in frames_in:
        if prepared[f["id"]]["moon"]["ok"]:
            runs.setdefault(f["run"], []).append(f)
    args = []
    for fs in runs.values():
        fs = sorted(fs, key=lambda f: f["t"])
        f = fs[len(fs) // 2]
        m = prepared[f["id"]]["moon"]
        args.append((f["path"], f["iso"], f["exp"], cal, b, (m["cx"], m["cy"], m["r"]), f["t"]))
    return limb_direction(list(run_map(_limb_view_one, args)), moon_speed * b, run_map=run_map, at_once=at_once)


DIRECTION_RUNS = 16          # exposure runs the corona is compared between at most
DIRECTION_AGREE = 0.002      # lunar radii: two tracks that are no further apart than this, first exposure to last, agree
DIRECTION_SURE = 0.25        # the drift's error must be below this part of what separates the two, or the corona doesn't tell
DIRECTION_WARN = 0.004       # lunar radii: with this much drift left under the better of the two, the log warns


def _corona_run_one(args) -> list[dict]:
    """A few frames of one exposure run on the Sun's grid, averaged, once for each track (drift.place_run)."""
    frames, cal, b, r, tracks, speed, t0 = args
    views = []
    for path, iso, exp, (cx, cy), t in frames:
        w = _work_arrays(path, iso, exp, cal, b)
        views.append(drift.frame_view(w["lum_sp"], w["bad_sp"], ((cx + 0.5) * b - 0.5, (cy + 0.5) * b - 0.5, r), t))
        del w                                                # a whole frame, before the next one is read
    return [drift.place_run(views, tr, speed, t0, r) for tr in tracks]


def _corona_frames(frames_in: list, prepared: dict) -> list[list[dict]]:
    """The frames the corona is compared in: up to three of each exposure run whose Moon is fitted, spread over the run. Of
    many runs, DIRECTION_RUNS spread over totality, each time the one that shows the most."""
    runs: dict = {}
    for f in sorted(frames_in, key=lambda f: f["t"]):
        if prepared[f["id"]]["moon"]["ok"]:
            runs.setdefault(f["run"], []).append(f)
    got = [[fs[i] for i in sorted({len(fs) // 6, len(fs) // 2, len(fs) - 1 - len(fs) // 6})] for fs in runs.values()]
    if len(got) <= DIRECTION_RUNS:
        return got
    shows = [float(np.median([np.asarray(prepared[f["id"]]["reg"][1]).sum() for f in fs])) for fs in got]
    return [got[max(part, key=lambda i: shows[i])] for part in np.array_split(np.arange(len(got)), DIRECTION_RUNS)]


def choose_direction(limb: dict, phases: dict, frames_in: list, prepared: dict, cal, b: int, moon_speed: float, workers: int,
                     rep) -> dict:
    """The Moon's direction when both the partial phases and the detail next to the limb give one (#1750): the phases',
    unless the corona itself says otherwise. The limb's detail can agree best a few degrees off. The phases are wrong when
    the camera was turned between them and totality. So where the two put the corona apart, the drift it is left with under
    each is measured (drift.left), and the one that leaves less is used. Returns that one, with what was compared under
    "check" for the report, in px of the full-resolution picture."""
    to_full, use = 2.0, _corona_frames(frames_in, prepared)
    r = b * float(np.median([p["moon"]["r"] for p in prepared.values() if p["moon"]["ok"]]))        # half resolution
    ts = [f["t"] for fs in use for f in fs]
    t0, span, tracks, speed = float(np.mean(ts)), max(ts) - min(ts), [phases, limb], moon_speed * b
    far = drift.apart(phases, limb, speed, t0, span, r)
    check = {"used": "phases", "apart_px": far * to_full, "phases": phases, "limb": limb, "left_px": None, "error_px": None,
             "patches": 0}
    said = (f"the detail next to the limb says {limb['angle_deg']:.1f} deg, the partial phases {phases['angle_deg']:.1f} deg: "
            f"{far * to_full:.1f} px apart at the limb from the first exposure to the last")
    if far <= DIRECTION_AGREE * r:
        rep.info(f"{said}. They agree")
        return {**phases, "check": check}
    got = None
    if r >= drift.R_MIN:
        jobs = [([(f["path"], f["iso"], f["exp"], (prepared[f["id"]]["moon"]["cx"], prepared[f["id"]]["moon"]["cy"]), f["t"])
                  for f in fs], cal, b, r, tracks, speed, t0) for fs in use]
        with worker_pool(max_workers=min(workers, len(jobs))) as pool:
            placed = list(pool.map(_corona_run_one, jobs))
        got = drift.left([[p[k] for p in placed] for k in range(len(tracks))], tracks, speed, t0, r)
    if got is None or max(got["err"]) > DIRECTION_SURE * far:
        rep.warning(f"{said}. The corona shows too little detail to tell which is right, so the partial phases' is used. If "
                    "the camera was turned between them and totality, set hdr.moon_direction to fit")
        return {**phases, "check": check}
    left_px, err = [v * to_full for v in got["px"]], [v * to_full for v in got["err"]]
    best = int(left_px[1] < left_px[0])
    check.update(used=("phases", "limb")[best], left_px={"phases": left_px[0], "limb": left_px[1]},
                 error_px={"phases": err[0], "limb": err[1]}, patches=got["patches"])
    whose = ("the partial phases'", "the limb's")[best]
    rep.info(f"{said}. The corona itself still drifts by {left_px[0]:.1f} px with the partial phases' direction and by "
             f"{left_px[1]:.1f} px with the limb's (+- {max(err):.1f}), so {whose} is used")
    if left_px[best] > DIRECTION_WARN * r * to_full and left_px[best] > 2 * err[best]:
        rep.warning(f"with either direction the corona drifts by {left_px[best]:.1f} px or more through totality: runs placed "
                    "by the Moon may drift off the Sun")
    return {**(phases, limb)[best], "check": check}


def find_direction(frames_in: list, prepared: dict, cal, b: int, moon_speed: float, from_phases, workers: int, rep) -> dict | None:
    """The Moon's direction for _align_frames: from the detail next to the limb, and, where that shows one, from the partial
    phases too (from_phases), compared with it (choose_direction). Without it, _align_frames asks the phases if it needs to."""
    with worker_pool(max_workers=workers) as pool:
        limb = moon_direction(frames_in, prepared, cal, b, moon_speed, pool.map, workers)
    if limb and limb["clear"] and (phases := from_phases()):
        return choose_direction(limb, phases, frames_in, prepared, cal, b, moon_speed, workers, rep)
    return limb


def _speed_off(report: dict, moon_speed: float | None) -> float:
    """How far off the ephemeris the speed of the Moon's fitted track is (0.15: 15 % too fast), when nothing else gave its
    direction. A speed that is far off says that the direction is wrong too."""
    known = report.get("moon_direction_from_limb") or report.get("moon_direction_from_phases")
    fitted = report.get("moon_speed_fitted_px_s")
    return fitted / moon_speed - 1 if moon_speed and fitted and not known else 0.0


def _align_frames(b, frames_in, full, hs, prepared, rep, shape_raw, moon_speed=None, limb=None, from_phases=None):
    """Step 2: every frame aligned on the Moon, from the work grid to the output grid. from_phases: gives the Moon's direction
    from the partial phases (composite.moon_direction), asked here only when the limb shows none (find_direction) and the
    frames' own can't be trusted."""
    # ---- 2. align
    solve_in = []
    for f in frames_in:
        p = prepared[f["id"]]
        solve_in.append({"id": f["id"], "run": f["run"], "t": f["t"],
                         "t_eff": f["exp"] * f["iso"] / 100.0,
                         "reg": (p["reg"][0].astype(np.float32), p["reg"][1]), "moon": p["moon"]})
    sol = solve(solve_in, min_cc=hs["min_cc"], moon_tol=hs["moon_tol_px"], log=rep.info, moon_speed=moon_speed,
                limb=limb)
    off = _speed_off(sol["report"], moon_speed)
    if abs(off) > MOON_SPEED_WARN and from_phases is not None and (limb := from_phases()):
        sol = solve(solve_in, min_cc=hs["min_cc"], moon_tol=hs["moon_tol_px"], log=rep.info, moon_speed=moon_speed, limb=limb)
        off = _speed_off(sol["report"], moon_speed)
    if abs(off) > MOON_SPEED_WARN:
        rep.warning(f"the Moon's fitted speed is {off * 100:+.0f}% off the ephemeris, and neither the detail next to the limb "
                    "nor the partial phases show its direction: runs placed by the Moon may drift off the Sun")
    rep.info(f"alignment: {sol['report'].get('methods')}; reference {sol['ref']}")
    for k_, d_ in (sol["report"].get("moon_run_max_offset_px") or {}).items():
        if d_ > 2 * hs["moon_tol_px"]:
            rep.warning(f"run {k_}: a frame placed by its Moon fit lies {d_ * b:.0f} px off the run's track; "
                        "its fit may have found something other than the limb")
    if sol["report"].get("within_run_rejected"):
        rej = sol["report"]["within_run_rejected"]
        rep.warning(f"{len(rej)} frame(s) whose alignment to their run disagreed with the mount's drift "
                    f"placed by the drift instead: {', '.join(rej)}")
    for f in solve_in:
        f["reg"] = None
    # work grid -> output grid
    if full:
        s_, o_ = 2.0 * b, b - 0.5
        shape = (shape_raw[0], shape_raw[1])
    else:
        s_, o_ = float(b), (b - 1) / 2.0
        shape = (shape_raw[0] // 2, shape_raw[1] // 2)
    to_out = lambda m: convert(m, s_, o_)                       # noqa: E731
    pt_out = lambda x, y: (s_ * x + o_, s_ * y + o_)            # noqa: E731
    return o_, pt_out, s_, shape, sol, to_out


def _stack_item(r: dict, prepared: dict, pt_out, r_known, s_: float, sol: dict, tmap: dict, to_out) -> dict:
    """One aligned frame as its run's stacking job takes it: its warp onto the output and its
    Moon there (from its own fit, else from the Moon's fitted track, else none)."""
    fid = Path(r["path"]).name
    mo = prepared[fid]["moon"]
    if mo["ok"]:
        mc = (*pt_out(mo["cx"], mo["cy"]), mo["r"] * s_)
    elif sol["moon_track"] and r_known:          # no fit: the Moon's track says where it is
        cxk, cyk, tm = sol["moon_track"]
        dtf = tmap[fid] - tm
        pg = np.array([cxk[0] + cxk[1] * dtf, cyk[0] + cyk[1] * dtf, 1.0])
        pf = sol["maps"][fid] @ pg
        mc = (*pt_out(pf[0], pf[1]), r_known * s_)
    else:
        mc = None
    return {"path": r["path"], "iso": int(_f(r["iso"], 100)), "exp": _f(r["exposure_s"]),
            "m": to_out(sol["maps"][fid]).tolist(), "moon": mc}


def _moon_edge_blur(jobs: list, hs: dict, rep) -> dict | None:
    """The blur of the Moon's edge fitted from the runs (fit_moon_edge), said in the log; None when
    it can't be measured. A poor fit comes back marked rejected."""
    edge = fit_moon_edge(jobs, float(hs["moon_margin_px"]))
    if edge is None:
        rep.info("the blur of the Moon's edge couldn't be measured (no run sees the corona clear where "
                 "another run's Moon edge is); the corona next to the Moon is left as it is")
    elif edge.get("rejected"):
        rep.info(f"the blur of the Moon's edge didn't fit well ({edge['rms'] * 100:.1f}% rms); the corona "
                 "next to the Moon is left as it is")
    else:
        rep.info(moon_edge_message(edge))
    return edge


def _stack_runs(cal, cal_dir, full, hs, out, prepared, pt_out, r_known, rep, runs_rows, s_, shape, sol, tmap,
                to_out, work, sensor_px):
    """Step 3: each exposure run stacked; each frame's alignment recorded for later stages."""
    # ---- 3. stack runs
    read_noise, run_meta, jobs = _run_jobs(cal, cal_dir, full, hs, prepared, pt_out, r_known, rep, runs_rows, s_, shape,
                                           sol, tmap, to_out, work)
    edge = _moon_edge_blur(jobs, hs, rep) if hs.get("moon_edge_correction", True) and jobs else None
    if edge is not None and not edge.get("rejected"):
        jobs = [(*j, edge["runs"].get(j[0], edge)) for j in jobs]
    _write_frame_maps(out, full, shape, sol, edge, jobs)
    done = 0
    transparency = {}
    _CAL.clear()                          # the masters the blur's fit read: the workers load their own (#900)
    workers = stack_workers(int(hs["workers"]), sensor_px, full, rep, runs=max(1, len(jobs)))
    with worker_pool(max_workers=workers, advice=HALF_ADVICE if full else "") as pool:
        # the runs with the most frames first, so none of them is left to one worker at the end
        futs = [pool.submit(_stack_run, j) for j in sorted(jobs, key=lambda j: -len(j[1]))]
        for fut in as_completed(futs):
            res = fut.result()
            done += 1
            transparency[res["key"]] = res["frame_scales"]
            spread = (max(res["frame_scales"]) / max(min(res["frame_scales"]), 1e-9) - 1) * 100
            rep.progress(done, len(jobs), f"stacked run {res['key']} ({res['frames']} frames, "
                                          f"frame-to-frame brightness spread {spread:.0f}%)", every_s=0)
    return read_noise, run_meta, {j[0]: transparency[j[0]] for j in jobs}          # in the runs' order


def _run_jobs(cal, cal_dir, full, hs, prepared, pt_out, r_known, rep, runs_rows, s_, shape, sol, tmap, to_out,
              work) -> tuple[dict, list[dict], list[tuple]]:
    """What _stack_run needs for each exposure run with aligned frames: (the read noise by ISO, each run's
    exposure and time, the jobs)."""
    cal_idx = json.loads((Path(cal_dir) / "calibration.json").read_text())["masters"] if (Path(cal_dir) / "calibration.json").exists() else []
    read_noise = {m["iso"]: m["stats"]["pixel_noise"] for m in cal_idx if m["kind"] == "bias"}
    jobs = []
    run_meta = []
    for key, rs in runs_rows.items():
        items = [_stack_item(r, prepared, pt_out, r_known, s_, sol, tmap, to_out) for r in rs
                 if sol["method"].get(Path(r["path"]).name) not in (None, "unaligned", "pending")]
        if not items:
            rep.warning(f"run {key}: no aligned frames; skipped")
            continue
        iso, exp = int(_f(rs[0]["iso"], 100)), _f(rs[0]["exposure_s"])
        run_meta.append({"key": key, "iso": iso, "exp": exp, "t_eff": exp * iso / 100.0, "frames": len(items),
                         "t": _f(rs[len(rs) // 2]["t_rel_s"], 0.0)})
        jobs.append((key, items, cal, full, shape, hs["clip_sigma"], hs["moon_margin_px"], str(work), SMALL_F,
                     tuple(hs["saturation_taper"]),
                     (hs["alpha_adu_per_e_iso100"] * iso / 100.0, read_noise.get(iso, 8.0)),
                     float(hs["moon_rim"])))
    return read_noise, run_meta, jobs


def _write_frame_maps(out: Path, full, shape, sol, edge, jobs: list[tuple]) -> None:
    """frames.json: each frame's alignment, for later stages (the timelapse)."""
    frame_maps = {"grid": "full" if full else "half", "shape": list(shape), "ref": sol["ref"], "frames": [],
                  "moon_edge_blur": edge}
    for j in jobs:
        for it in j[1]:
            frame_maps["frames"].append({"file": Path(it["path"]).name, "path": it["path"], "run": j[0],
                                         "iso": it["iso"], "exp": it["exp"], "m": it["m"],
                                         "moon": None if it["moon"] is None else [float(v) for v in it["moon"]]})
    _layout.beside(out, "frames.json", True).write_text(json.dumps(frame_maps, indent=1), encoding="utf-8")


def _merge_runs(frames_in, full, hs, out, prepared, pt_out, r_guess, read_noise, rep, run_meta, runs_rows, s_,
                shape, sol, work):
    """Step 4: the runs merged into one linear HDR image, and the geometry for rendering."""
    # ---- 4. merge
    small = {r["key"]: np.load(work / f"run_{r['key']}_small.npy") for r in run_meta}
    small_c = {r["key"]: np.load(work / f"run_{r['key']}_smallc.npy") for r in run_meta}
    ref_run = next((r["key"] for r in run_meta if any(Path(x["path"]).name == sol["ref"] for x in runs_rows[r["key"]])),
                   run_meta[len(run_meta) // 2]["key"])
    small_l = {r["key"]: np.load(work / f"run_{r['key']}_smalll.npy") for r in run_meta}
    ef = exposure_factors(run_meta, small, small_c, ref_run, small_l)
    for w_ in ef.get("warnings", []):
        rep.warning(f"exposure factors: {w_}")
    r_out = float(np.median([p["moon"]["r"] for p in prepared.values() if p["moon"]["ok"]] or [r_guess])) * s_
    sig_g = hs["gain_match_scale"] * r_out / SMALL_F
    tapers, limits, lin = _linearity_tapers(run_meta, small, small_c, small_l, ef, ref_run, sig_g, hs, rep)
    gains, gain_stats = gain_fields(run_meta, small, small_c, small_l, ef["factor"], ref_run, sig_g,
                                    max_level=limits or 0.6)
    if gain_stats:
        worst = max(max(abs(v["p5_pct"]), abs(v["p95_pct"])) for v in gain_stats.values())
        from .render import matching_picture
        pic = matching_picture(run_meta, gains, small_c, _layout.beside(out, "brightness_matching.jpg", True), hs["jpeg_quality"])
        rep.info(f"matched brightness between runs across the field (largest local correction {worst:.1f}%"
                 f"{'; each run is drawn in ' + Path(pic).name if pic else ''})")
    noise: dict = {}
    rad, valid = merge(run_meta, work, ef["factor"], read_noise, hs["alpha_adu_per_e_iso100"], shape,
                       taper=tuple(hs["saturation_taper"]),
                       feather_px=float(hs["edge_feather_px"]) * (1.0 if full else 0.5),
                       gains=gains, small_f=SMALL_F, tapers=tapers, noise=noise)
    _noise_notes(noise, run_meta, rep)
    edge_check = _moon_edges(out, run_meta, work, ef, r_out, rep)
    if hs.get("save_run_maps"):
        _save_run_maps(out, run_meta, small, small_c, small_l, ef, gains, noise, rep)
    lum_rad = im.luminance(rad)
    from . import render
    dyn = render.dynamic_range(lum_rad, valid)          # corona above the noise only

    geo = _render_geometry(frames_in, prepared, pt_out, r_guess, s_, sol)
    return dyn, edge_check, ef, gain_stats, geo, lin, rad, tapers, valid


def _linearity_tapers(run_meta, small, small_c, small_l, ef, ref_run, sig_g, hs, rep):
    """Where each run stops responding linearly, and the tapers that hand over to shorter exposures
    before then: (tapers, level limits, linearity per run), all empty when the check is off."""
    if not (hs.get("linearity_check", True) and sig_g > 0):
        return {}, {}, {}
    g0, _ = gain_fields(run_meta, small, small_c, small_l, ef["factor"], ref_run, sig_g, max_level=0.45)
    lin = linearity(run_meta, small, small_c, small_l, ef["factor"], g0)
    tapers, limits = tapers_from_linearity(lin, tuple(hs["saturation_taper"]))
    for k_, (_, hi_k) in tapers.items():
        rm_ = next(r_ for r_ in run_meta if r_["key"] == k_)
        rep.info(f"run {k_} ({rm_['exp']:g} s, ISO {rm_['iso']}) responds non-linearly from about "
                 f"{lin[k_]['knee'] * 100:.0f}% of full scale; it hands over to shorter exposures by "
                 f"{hi_k * 100:.0f}%")
    return tapers, limits, lin


def _noise_notes(noise: dict, run_meta: list[dict], rep) -> None:
    """Say which runs were noisier than their exposure predicts, and so weigh less in the merge."""
    for k_, v_ in noise.items():
        if v_["down_frac"] >= 0.005:
            rm_ = next(r_ for r_ in run_meta if r_["key"] == k_)
            rep.info(f"run {k_} ({rm_['exp']:g} s) is noisier than its exposure predicts over "
                     f"{v_['down_frac'] * 100:.1f}% of its area (up to {v_['p99_excess']:.1f}x the variance, "
                     f"99th percentile); "
                     f"its weight in the merge is lowered there")


def _moon_edges(out: Path, run_meta, work, ef, r_out: float, rep):
    """The Moon's edge in each run against the others (moon_edge_check), from the frames' Moon
    centres on the output."""
    fr = json.loads(_layout.beside(out, "frames.json").read_text(encoding="utf-8"))["frames"]
    centres: dict = {}
    for f_ in fr:
        if f_["moon"]:
            centres.setdefault(f_["run"], []).append(moon_on_output(f_))
    edge_check = moon_edge_check(run_meta, work, ef["factor"], centres, r_out)
    if edge_check:
        rep.info(edge_check_message(edge_check))
    return edge_check


def _save_run_maps(out: Path, run_meta, small, small_c, small_l, ef, gains, noise, rep) -> None:
    """Each run's small maps (brightness, frame count, level, gain, extra noise) in run_maps.npz."""
    maps = {}
    for r_ in run_meta:
        k_ = r_["key"]
        maps[f"lum_{k_}"] = (small[k_] / (r_["t_eff"] * ef["factor"][k_])).astype(np.float32)
        maps[f"count_{k_}"] = small_c[k_].astype(np.float16)
        maps[f"level_{k_}"] = small_l[k_].astype(np.float16)
        maps[f"gain_{k_}"] = gains.get(k_, np.zeros_like(small[k_])).astype(np.float16)
        if k_ in noise:
            maps[f"noise_{k_}"] = noise[k_]["excess"].astype(np.float16)
    np.savez_compressed(_layout.beside(out, "run_maps.npz", True), **maps)
    rep.info(f"saved per-run maps for diagnosis: {out / 'run_maps.npz'}")


def _render_geometry(frames_in, prepared, pt_out, r_guess, s_, sol) -> dict:
    """The geometry for rendering, in output coordinates: the Moon's radius, its centre at
    mid-eclipse (from its fitted track, else the reference frame's) and its motion."""
    geo = {"r_moon": float(np.median([p["moon"]["r"] for p in prepared.values() if p["moon"]["ok"]] or [r_guess])) * s_}
    if sol["moon_track"]:
        cxk, cyk, t_mid_fit = sol["moon_track"]
        t_first = min(f["t"] for f in frames_in)
        t_last = max(f["t"] for f in frames_in)
        t_mid = 0.5 * (t_first + t_last)
        dt = t_mid - t_mid_fit
        geo["moon_mid"] = pt_out(cxk[0] + cxk[1] * dt, cyk[0] + cyk[1] * dt)
        geo["moon_velocity_px_s"] = (cxk[1] * s_, cyk[1] * s_)
    else:
        ref_moon = prepared[sol["ref"]]["moon"]
        geo["moon_mid"] = pt_out(ref_moon["cx"], ref_moon["cy"])
    geo["sun_center"] = geo["moon_mid"]          # at mid-totality the Sun and Moon centres nearly coincide
    return geo


def _moon_at(sol: dict, s_: float, o_: float):
    """Where the Moon stands on the output grid at a time (s), and how far a frame taken then is turned against
    the grid (degrees), from the fitted tracks; None without them."""
    if not sol["moon_track"] or not sol["rot_track"]:
        return None
    (x0, vx), (y0, vy), t0 = sol["moon_track"]
    a0, va = sol["rot_track"]
    return lambda t: ((s_ * (x0 + vx * (t - t0)) + o_, s_ * (y0 + vy * (t - t0)) + o_), a0 + va * (t - t0))


def _render_outputs(b, cal, clock, dyn, edge_check, ef, frames_in, full, gain_stats, geo, hs, lin, o_, out, prepared, r_guess, rad,
                    rep, rows, run_meta, runs_rows, s_, shape, sol, tapers, transparency, valid, work):
    """Step 5: the renderings and the report."""
    from . import render
    # ---- 5. render
    outputs = render.render_all(rad, valid, geo, hs, out, rep,
                                earthshine_src={"runs": runs_rows, "prepared": prepared, "run_meta": run_meta,
                                                "factors": ef["factor"],
                                                "cal_dir": cal, "full": full, "shape": shape,
                                                "pt_out": (s_, o_)},
                                contacts_src={"runs": group_runs(rows, "contact"), "cal_dir": cal,
                                              "full": full, "b": b, "r_guess": r_guess, "s_o": (s_, o_),
                                              "clock": clock, "place": _moon_at(sol, s_, o_),
                                              "factors": [{"t": m["t"], "factor": ef["factor"][m["key"]]}
                                                          for m in run_meta]})

    diag = []
    for f in frames_in:
        mo = prepared[f["id"]]["moon"]
        diag.append({"frame": f["id"], "run": f["run"], "t_s": f["t"], "exposure_s": f["exp"], "iso": f["iso"],
                     "sat_frac": prepared[f["id"]].get("sat_frac"),
                     "moon_ok": mo["ok"], "moon": [mo.get("cx"), mo.get("cy"), mo.get("r")],
                     "moon_inliers": mo.get("inliers"), "moon_rms": mo.get("rms"), "moon_attempts": mo.get("attempts"),
                     "moon_coarse": mo.get("coarse"), "moon_refined": mo.get("refined"),
                     "method": sol["method"].get(f["id"]), "ecc_cc": sol.get("cc", {}).get(f["id"]),
                     "moon_track_residual_px": sol.get("moon_resid", {}).get(f["id"])})
    _layout.beside(out, "diagnostics.json", True).write_text(json.dumps(_finite(diag), indent=1), encoding="utf-8")
    per_run = {}
    for d in diag:
        pr = per_run.setdefault(d["run"], {"exposure_s": d["exposure_s"], "iso": d["iso"], "frames": 0, "methods": {}})
        pr["frames"] += 1
        pr["methods"][d["method"]] = pr["methods"].get(d["method"], 0) + 1
    report = {"status": "ok", "frames": len(frames_in), "runs": run_meta, "per_run_alignment": per_run,
              "alignment": sol["report"],
              "moon_radius_rejected": sorted(i for i, p in prepared.items() if p["moon"].get("radius_rejected")),
              "moon_refined": _refine_report(prepared, frames_in, s_),
              "frame_methods": sol["method"],
              "exposure_factors": ef, "gain_fields": gain_stats, "moon_edge_check": edge_check,
              "linearity": {k_: {**v_, "taper": tapers.get(k_)} for k_, v_ in lin.items()}, "frame_brightness_within_runs": transparency, "dynamic_range": dyn, "dynamic_range_stops": math.log2(dyn) if dyn > 0 else 0,
              "geometry": {k: (list(v) if isinstance(v, tuple) else v) for k, v in geo.items()},
              "resolution": hs["resolution"], "outputs": outputs}
    _layout.beside(out, "report.json", True).write_text(json.dumps(_finite(report), indent=2), encoding="utf-8")
    if not hs["keep_work"]:
        shutil.rmtree(work, ignore_errors=True)
    return report


def moon_speed_px(how, r_moon_px: float, summary: dict, settings: dict, rep=None) -> float | None:
    """The Moon's speed against the Sun during totality, in pixels per second of the grid where the
    Moon's radius is r_moon_px; None to fit it from the aligned frames.

    how: "fit"; a number, the speed in lunar radii per second; or "auto": from the ephemeris when the
    site is known (the speed seen from the site differs from the geocentric one by up to about a
    fifth, as the Earth turns), as the change in the Sun-Moon separation vector over two minutes
    around the eclipse's maximum, in units of the Moon's apparent radius."""
    if how == "fit" or not r_moon_px:
        return None
    if not isinstance(how, str):
        return float(how) * float(r_moon_px) if float(how) > 0 else None
    import datetime as dt

    from astrocore import sunmoon as ephem

    from .gearcheck import _site
    site = _site(settings)
    first = (summary.get("time_span") or {}).get("first")
    if not site or not first:
        return None
    try:
        t0 = dt.datetime.fromisoformat(first).replace(tzinfo=dt.timezone.utc)
        lc = ephem.local_circumstances(t0 - dt.timedelta(hours=18), site["lat"], site["lon"], site["h"], hours=36)
        tm = lc.get("max")
        if tm is None:
            return None

        def sep_vec(t):
            c = ephem.circumstances(t, site["lat"], site["lon"], site["h"])
            pa = math.radians(c["pa_deg"])
            return np.array([math.sin(pa), math.cos(pa)]) * c["sep_deg"], c["sd_moon_deg"]
        a, _ = sep_vec(tm - dt.timedelta(seconds=60))
        b, sd_moon = sep_vec(tm + dt.timedelta(seconds=60))
    except (ValueError, KeyError, TypeError):
        return None
    radii_per_s = float(np.hypot(*(b - a))) / 120.0 / sd_moon
    if rep is not None:
        rep.info(f"the Moon moves {radii_per_s * sd_moon * 3600:.3f} arcsec/s against the Sun "
                 "(ephemeris, from the site)")
    return radii_per_s * float(r_moon_px)


def sun_radius_px(r_moon_px: float, summary: dict, settings: dict) -> float | None:
    """The Sun's radius on the HDR grid: the Moon's measured radius times the ratio of the two apparent
    radii from the ephemeris (the Moon's from the inventory's plate scale, at the eclipse; the Sun's
    changes by under 0.001 % a day, so the date is enough). None when either is unknown."""
    import datetime as dt

    from astrocore import sunmoon as ephem

    from .gearcheck import _older_plate_scale, _site
    ps = summary.get("plate_scale") or {}
    if ps and not ps.get("apparent_radius_arcsec"):
        ps = _older_plate_scale(ps, summary, settings)
    first = (summary.get("time_span") or {}).get("first")
    if not r_moon_px or not ps.get("apparent_radius_arcsec") or not first:
        return None
    try:
        t = dt.datetime.fromisoformat(first).replace(tzinfo=dt.timezone.utc)
        sd_sun, _ = ephem.apparent_radius_deg("sun", t, _site(settings))
    except (ValueError, KeyError, TypeError):
        return None
    return float(r_moon_px) * sd_sun * 3600.0 / float(ps["apparent_radius_arcsec"])


def moon_libration(summary: dict, settings: dict) -> tuple[float, float] | None:
    """The selenographic longitude and latitude (degrees) of the middle of the Moon's disc at the eclipse, for
    comparing the earthshine stack with the Moon's map. They change by under 0.6 degrees an hour, so the
    session's date and the camera's clock are enough. None without a date."""
    import datetime as dt

    from astrocore import sunmoon as ephem

    from .gearcheck import _site
    first = (summary.get("time_span") or {}).get("first")
    if not first:
        return None
    try:
        d = ephem.moon_disc(dt.datetime.fromisoformat(first).replace(tzinfo=dt.timezone.utc), _site(settings))
    except (ValueError, KeyError, TypeError):
        return None
    return float(d["libration_lon_deg"]), float(d["libration_lat_deg"])


def corona_runs(session_out: Path, report: dict) -> list[dict]:
    """Totality's exposure runs for the session health report: each with its first and last frame's time, its
    frames, and how bright the corona was in it for its exposure against the others (level: the run's exposure
    factor, which its frames are divided by)."""
    factor = (report.get("exposure_factors") or {}).get("factor") or {}
    times: dict = {}
    for key, rows in group_runs(read_rows(_layout.at(session_out, "manifest.csv")), "totality").items():
        times[str(key)] = sorted(r["timestamp"] for r in rows if r.get("timestamp"))
    return [{"run": k, "start": times[k][0], "end": times[k][-1], "frames": len(times[k]), "level": float(f)}
            for k, f in factor.items() if times.get(k) and f and float(f) > 0]


def run_hdr(session_out: Path, settings: dict, reporter=None) -> dict:
    from astrocore.events import Reporter

    from .composite import contact_clock
    from .composite import moon_direction as moon_from_phases
    rep = reporter or Reporter("eclipseproc")
    hs = settings["hdr"]
    out = _layout.at(session_out, HDR_DIR)
    work = out / "_work"
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    from .sessions import resolve_calibration
    cal_path = resolve_calibration(session_out)
    cal_dir = str(cal_path if cal_path is not None else _layout.at(session_out, CAL_DIR))
    cs = settings["calibrate"]
    cal = (cal_dir, cs["flat_iso_match"], float(hs["min_flat"]), cs["dark_exposure_tolerance"])
    rows = read_rows(_layout.at(session_out, "manifest.csv"))
    summary_inv = json.loads(_layout.at(session_out, "summary.json").read_text()) if _layout.at(session_out, "summary.json").exists() else {}
    runs_rows = group_runs(rows, "totality")
    if not runs_rows:
        rep.warning("no totality frames in the manifest")
        return {"status": "nothing", "outputs": {}}
    full = hs["resolution"] == "full"

    (b, frames_in, prepared, r_guess, r_known, shape_raw, tmap) = _prepare_frames(
            cal, full, rep, runs_rows, summary_inv, refine=bool(hs.get("moon_refine", True)),
            requested=int(hs["workers"]))

    speed = moon_speed_px(hs.get("moon_speed", "auto"), r_guess, summary_inv, settings, rep)
    limb, from_phases = None, None
    if speed and hs.get("moon_direction", "auto") == "auto":
        from_phases = lambda: moon_from_phases(session_out, rows, settings, cal, float(np.median([f["t"] for f in frames_in])))    # noqa: E731
        workers = worker_count("moon", int(shape_raw[0]) * int(shape_raw[1]), hs["workers"], rep=rep)
        limb = find_direction(frames_in, prepared, cal, b, speed, from_phases, workers, rep)
    o_, pt_out, s_, shape, sol, to_out = _align_frames(b, frames_in, full, hs, prepared, rep, shape_raw, speed, limb, from_phases)
    for p in prepared.values():
        p["reg"] = None                   # the registration images: stacking needs the memory (#900)

    read_noise, run_meta, transparency = _stack_runs(cal, cal_dir, full, hs, out, prepared, pt_out, r_known, rep,
                                                     runs_rows, s_, shape, sol, tmap, to_out, work,
                                                     int(shape_raw[0]) * int(shape_raw[1]))

    dyn, edge_check, ef, gain_stats, geo, lin, rad, tapers, valid = _merge_runs(
            frames_in, full, hs, out, prepared, pt_out, r_guess, read_noise, rep, run_meta, runs_rows, s_, shape,
            sol, work)

    geo["r_sun"] = sun_radius_px(geo["r_moon"], summary_inv, settings)
    geo["libration"] = moon_libration(summary_inv, settings)
    if hs.get("moon_disk", "moon") != "moon" and not geo["r_sun"]:
        rep.warning("the Sun's size isn't known (no plate scale or date), so the black Moon keeps its own size")
    report = _render_outputs(b, cal, contact_clock(rows, settings), dyn, edge_check, ef, frames_in, full, gain_stats,
                             geo, hs, lin, o_, out, prepared, r_guess, rad, rep, rows, run_meta, runs_rows, s_, shape, sol, tapers, transparency,
                             valid, work)
    return report
