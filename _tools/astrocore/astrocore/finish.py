"""Stage 5: finish each integrated image: gradient removal, colour calibration, noise
reduction and stretching into finished pictures.

For every <object>\\combined\\<optics>\\combined_float32.tif (stage 4):

1. Crop to the largest rectangle that every part of the integration covers
   (ragged edges from differently framed nights go).
2. Background: the sky's gradients and leftover vignetting are modelled and
   subtracted. Built in: medians in a grid of cells (stars ignored), fitted with
   a smooth polynomial while cells brighter than the model (nebula, galaxy,
   cluster glow) are rejected round by round, so the fit follows the darkest,
   true-sky parts of the frame. A low order (finish.background_degree, 2) keeps
   it from eating faint nebulosity that fills the field, and when the target's
   nebula covers the whole picture a plane under its darkest parts is taken away
   instead (finish.background_filled). With GraXpert
   installed (finish.engine "auto" or "graxpert") its AI background extraction
   is used instead.
3. Colour: the camera's own colour matrix (read from one of the raw frames:
   daylight white balance, then camera RGB -> linear sRGB), then red and blue gains, and the
   sky is made neutral. The gains (finish.colour "auto"): with ASTAP installed and Gaia
   reachable (or cached), the picture is plate-solved and its stars' colours matched to Gaia's
   (photocolour.py: a blue cluster stays blue, reddened stars stay red); otherwise the average
   unsaturated star is made white (this also takes out a filter's tint, e.g. an L-Pro).
   "photometric" warns when it can't be done; "matrix" always uses the star balance.
4. Noise: a wavelet (a trous) shrinkage of luminance and, more strongly, of
   colour noise, scaled to the measured sky noise. With GraXpert, its AI
   denoising instead.
5. Stretch into three looks:
   natural   colour-preserving asinh stretch: sky dark grey, core may burn out
   hdr       large-scale brightness compressed first (multi-scale, in log
             space), so a bright core (the Trapezium) and the faint outskirts both show
   enhanced  hdr plus local contrast and stronger colour

Outputs in <combined>\\<optics>\\ (the looks in finished, the linear pictures in linear, the rest in details/finish: layout.py):
  natural.jpg/.tif, hdr.jpg/.tif, enhanced.jpg/.tif   16-bit TIFF and JPEG
  linear_calibrated_float32.tif, .fits                  background-removed, colour-calibrated,
                                                        denoised linear data (for your own processing)
  background_model.jpg, background_samples.jpg          what was subtracted, and the sky cells used
  compare.jpg                                           before / natural / hdr / enhanced
  chart.jpg                                             with a plate solve: RA/Dec grid, the NGC/IC/Messier
                                                        objects in the field, north, east, scale
  colour_calibration.jpg                                photometric colour: Gaia vs measured star colours
  report.json                                           crop, background fit, colour matrix and
                                                        gains, noise, stretch parameters, engine used
  diagnosis.md/.json                                    why the picture looks like this: a clipped black point,
                                                        a gradient, banding, a colour cast or bloated stars, and
                                                        the finish setting to change (astrocore.diagnose)
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np

from . import dither as _dither
from . import frames as _frames
from . import layout
from . import presets
from . import render as _render
from . import starlight
from . import stars as _stars
from .events import clean, write_json
from . import program as _program, SHARED_CALIBRATION_DIR
from . import xmp as _xmp
from . import zips
from .fieldobjects import middle_of


# --------------------------------------------------------------------------- crop

def largest_rectangle(mask: np.ndarray) -> tuple[int, int, int, int]:
    """Largest axis-aligned rectangle of True cells (row0, row1, col0, col1), histogram method."""
    h, w = mask.shape
    heights = np.zeros(w, np.int32)
    best = (0, 0, 0, 0, 0)
    for r in range(h):
        heights = np.where(mask[r], heights + 1, 0)
        stack: list[int] = []
        for c in range(w + 1):
            cur = heights[c] if c < w else 0
            while stack and heights[stack[-1]] >= cur:
                top = stack.pop()
                left = stack[-1] + 1 if stack else 0
                area = heights[top] * (c - left)
                if area > best[0]:
                    best = (area, r - heights[top] + 1, r + 1, left, c)
            stack.append(c)
    return best[1], best[2], best[3], best[4]


def auto_crop(valid: np.ndarray, weight: np.ndarray | None, min_depth: float, margin: float):
    """Rows/cols to keep: the largest rectangle with data (and at least min_depth of the full
    integration's weight, when a weight map exists), less a small margin."""
    good = valid.copy()
    if weight is not None and weight.shape == valid.shape and np.nanmax(weight) > 0:
        good &= weight >= min_depth * np.nanpercentile(weight[valid], 99)
    f = max(1, valid.shape[1] // 400)
    small = _frames.block_mean(good.astype(np.float32), f) > 0.999
    r0, r1, c0, c1 = largest_rectangle(small)
    if r1 <= r0 or c1 <= c0:
        return slice(None), slice(None)
    r0, r1, c0, c1 = r0 * f, r1 * f, c0 * f, c1 * f
    mh, mw = int((r1 - r0) * margin), int((c1 - c0) * margin)
    return slice(r0 + mh, r1 - mh), slice(c0 + mw, c1 - mw)


# --------------------------------------------------------------------------- banding

def deband(rgb: np.ndarray, valid: np.ndarray, scale: float = 48.0, threshold: float = 2.0,
           local: bool = True) -> tuple[np.ndarray, dict]:
    """Remove row (and column) banding: each row's offset from its surroundings, measured as
    the mean of the fine detail along the row (stars and bright structure left out), is
    subtracted -- but only where rows really differ more than lines of pixels in general do.
    The yardstick is the same measurement along diagonals, which share the image's noise,
    its faint stars and its resampling but not a row or column pattern. Works when the
    image's rows are the sensor's rows (frames not rotated against each other)."""
    import cv2
    out = rgb.copy()
    h, w = valid.shape
    yy, xx = np.mgrid[0:h, 0:w]
    groups = {"rows": yy.ravel(), "columns": xx.ravel(), "diag": (xx + yy).ravel(), "anti": (xx - yy + h).ravel()}
    info = {"rows": False, "columns": False, "strength": 0.0}
    hps, oks = [], []
    for k in range(3):
        ch = out[..., k]
        hp = ch - cv2.GaussianBlur(ch, (0, 0), scale)
        sig = _stars.robust_noise(np.where(valid, ch, np.nan)) or 1e-9
        ok = valid & (np.abs(hp) < 3 * sig)
        hps.append(np.where(ok, hp, 0.0).ravel())
        oks.append(ok.ravel())
    for name in ("rows", "columns"):
        worst, offs = _line_banding(groups, hps, oks, name, w if name == "rows" else h)
        info[f"{name}_ratio"] = None if worst is None else round(worst, 2)     # None: not measured
        if worst is not None and worst > threshold:
            for k in range(3):
                o = offs[k][:, None] if name == "rows" else offs[k][None, :]
                out[..., k] = np.where(valid, out[..., k] - o, out[..., k])
            info[name] = True
            info["strength"] = max(info["strength"], round(worst, 2))
            # banding that changes along the line (a DSLR's rows drift in level from one side to
            # the other; undithered frames that drifted along the rows keep it in the stack, since
            # it moves with the sky): what is left is measured in windows of ~1/16 of the line,
            # blended smoothly, and removed while it still stands out from the diagonals
            if local:
                out, loc = _deband_local(out, valid, name, scale, threshold)
                info[f"{name}_local"] = loc
    return out, info


def _line_means(group: np.ndarray, hp: np.ndarray, ok: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Each line's mean fine detail (0 where it has no usable pixel) and its usable pixels."""
    n = np.bincount(group, weights=ok.astype(np.float64))
    sm = np.bincount(group, weights=hp)
    return np.where(n > 0, sm / np.maximum(n, 1), 0.0), n


def _line_spread(group: np.ndarray, hp: np.ndarray, ok: np.ndarray) -> float:
    """How much the lines' means differ, in units of the per-pixel scatter (0 with 20 lines or fewer
    of 200 usable pixels)."""
    m, n = _line_means(group, hp, ok)
    good = n >= 200
    z = m[good] * np.sqrt(n[good])
    return float(np.std(z)) if good.sum() > 20 else 0.0


def _line_banding(groups: dict, hps: list, oks: list, name: str, length: int) -> tuple[float | None, list]:
    """deband's measurement along rows or columns: the worst channel's spread against the diagonals'
    (None when no channel's diagonals can be measured), and each channel's line offsets (lines with
    a quarter of their length usable)."""
    worst = None
    offs = []
    for k in range(3):
        # a channel whose diagonals can't be measured (too few usable pixels along them, as in the red
        # and blue of a small colour-camera stack) has no yardstick, so it is left out of the decision
        # rather than compared with nothing (#459)
        d, a = _line_spread(groups["diag"], hps[k], oks[k]), _line_spread(groups["anti"], hps[k], oks[k])
        if d > 0 and a > 0:
            ratio = _line_spread(groups[name], hps[k], oks[k]) / (0.5 * (d + a))
            worst = ratio if worst is None else max(worst, ratio)
        m, n = _line_means(groups[name], hps[k], oks[k])
        offs.append(np.where(n >= 0.25 * length, m, 0.0))
    return worst, offs


def _deband_local(rgb: np.ndarray, valid: np.ndarray, name: str, scale: float, threshold: float,
                  passes: int = 2) -> tuple[np.ndarray, dict]:
    """Row (or column) offsets that change along the line: measured in windows of ~1/16 of
    the line (Gaussian), only their line-to-line part, removed while that windowed
    measurement still stands out from the same measurement along the diagonals."""
    import cv2
    h, w = valid.shape
    sig_along = max(24.0, (w if name == "rows" else h) / 16.0)
    # measured on a copy shrunk d x along the lines (the window is ~200 px long): 4x faster
    d = 4 if sig_along >= 64 else 1
    small = (max(1, w // d), h) if name == "rows" else (w, max(1, h // d))
    shrink = (lambda a: cv2.resize(a, small, interpolation=cv2.INTER_AREA)) if d > 1 else (lambda a: a)
    grow = (lambda a: cv2.resize(a, (w, h), interpolation=cv2.INTER_LINEAR)) if d > 1 else (lambda a: a)
    sx, sy = (sig_along / d, 0.3) if name == "rows" else (0.3, sig_along / d)
    ax, ay = (0.3, scale / 4) if name == "rows" else (scale / 4, 0.3)
    hs, ws = small[1], small[0]
    geo = {"shrink": shrink, "grow": grow, "window": (sx, sy), "across": (ax, ay),
           "rot": cv2.getRotationMatrix2D((ws / 2, hs / 2), 45, 1.0), "size": (ws, hs)}
    loc = {"applied": False, "window_px": round(sig_along, 1), "ratio": []}
    out = rgb.copy()
    for _ in range(passes):
        worst, fields = 0.0, []
        for k in range(3):
            field, ratio = _local_band_field(out[..., k], valid, scale, geo)
            fields.append(field)
            if ratio is not None:
                worst = max(worst, ratio)
        loc["ratio"].append(round(worst, 2))
        if worst <= threshold:
            break
        for k in range(3):
            out[..., k] = np.where(valid, out[..., k] - fields[k], out[..., k])
        loc["applied"] = True
    return out, loc


def _windowed(a: np.ndarray, ok: np.ndarray, window) -> tuple[np.ndarray, np.ndarray]:
    """The mean of a over the usable pixels ok in a Gaussian window (sigmaX, sigmaY), and their weight."""
    import cv2
    sx, sy = window
    num = cv2.GaussianBlur(a, (0, 0), sigmaX=sx, sigmaY=sy)
    den = cv2.GaussianBlur(ok, (0, 0), sigmaX=sx, sigmaY=sy)
    return num / np.maximum(den, 1e-3), den


def _local_band_field(ch: np.ndarray, valid: np.ndarray, scale: float, geo: dict):
    """One channel's windowed line offsets (full size) and how much they stand out from the same
    measurement along the diagonals (None when either can't be measured on 1000 pixels)."""
    import cv2
    ax, ay = geo["across"]
    hp = ch - cv2.GaussianBlur(ch, (0, 0), scale)
    sig = _stars.robust_noise(np.where(valid, ch, np.nan)) or 1e-9
    ok = (valid & (np.abs(hp) < 3 * sig)).astype(np.float32)
    a = geo["shrink"]((hp * ok).astype(np.float32))
    ok = geo["shrink"](ok)
    f, den = _windowed(a, ok, geo["window"])
    f[den < 0.1] = 0
    # only line-to-line changes: what varies slowly across the lines is sky, not banding
    f = f - cv2.GaussianBlur(f, (0, 0), sigmaX=ax, sigmaY=ay)
    # the yardstick: the same windowed measurement along the diagonals
    fr, denr = _windowed(cv2.warpAffine(a, geo["rot"], geo["size"]), cv2.warpAffine(ok, geo["rot"], geo["size"]),
                         geo["window"])
    good, goodr = den > 0.5, denr > 0.5
    ratio = None
    if good.sum() > 1000 and goodr.sum() > 1000:
        ratio = float(np.std(f[good])) / (float(np.std((fr - cv2.GaussianBlur(fr, (0, 0), sigmaX=ax, sigmaY=ay))[goodr]))
                                          or 1e-9)
    return geo["grow"](f), ratio


# --------------------------------------------------------------------------- background (built in)

def _poly(y, x, h, w, degree):
    u, v = (x - w / 2) / w, (y - h / 2) / h
    terms = []
    for d in range(degree + 1):
        for i in range(d + 1):
            terms.append(u ** (d - i) * v ** i)
    return np.stack(terms, axis=-1)


def background_builtin(rgb: np.ndarray, valid: np.ndarray, degree: int, cells: int = 32,
                       sky_percentile: float = 60.0, k_hi: float = 1.5, k_lo: float = 3.0,
                       colour_detail: bool = False, filled: bool = False) -> dict:
    """Smooth per-colour sky model through the darkest, true-sky parts of the image.

    The frame is cut into about `cells` x `cells*h/w` cells; each cell's value is the median
    of its pixels (stars ignored). Fitting starts from the darker cells
    (<= sky_percentile) and repeats, rejecting cells more than k_hi sigma above the model
    (nebula, galaxy, cluster glow) or k_lo below (dust lanes, dark nebula), so the polynomial
    settles on the sky. All colours use the same cells; each gets its own fit.

    filled: a nebula covers the whole frame, so no cell is plain sky and the rounds would settle on its faint
    parts. A plane is laid under the darkest cells instead (_under_the_glow), with no colour detail: a tint
    along an edge is the nebula's."""
    h, w = rgb.shape[:2]
    c = max(8, int(round(w / cells)))
    gh, gw = h // c, w // c
    ys, xs, vals = _sky_cells(rgb, valid, c, gh, gw)
    if len(vals) < 12:
        flat = np.median(rgb[valid], axis=0)
        return {"model": np.broadcast_to(flat, rgb.shape).astype(np.float32), "cells": (ys, xs, None),
                "degree": 0, "kept": 0, "total": int(len(vals))}
    lv = vals[:, 3]

    def settle(a, keep, rounds=12):
        for _ in range(rounds):
            if keep.sum() < a.shape[1] * 3:
                break
            coef, *_ = np.linalg.lstsq(a[keep], lv[keep], rcond=None)
            res = lv - a @ coef
            s = 1.4826 * float(np.median(np.abs(res[keep] - np.median(res[keep])))) or 1e-9
            new = (res < k_hi * s) & (res > -k_lo * s)
            if new.sum() < a.shape[1] * 3 or (new == keep).all():
                break
            keep = new
        return keep

    # Darkness is judged against a model, not the whole frame: a strong gradient makes one side
    # brighter than any nebula-free cell elsewhere, and a global cut would throw that side out.
    # Start from the darker cells of each band across the frame (left to right and top to bottom),
    # settle a plane, then the full degree from where the plane left off.
    if filled:
        degree, colour_detail = 1, False
        a = _poly(ys, xs, h, w, 1)
        keep = _under_the_glow(a, lv)
    else:
        keep = _dark_start(ys, xs, lv, h, w, sky_percentile)
        keep = settle(_poly(ys, xs, h, w, 1), keep)
        a = _poly(ys, xs, h, w, degree)
        keep = settle(a, keep)
    model = np.empty_like(rgb)
    at_cells = np.empty((len(vals), 3))
    cks = []
    for k in range(3):
        ck, *_ = np.linalg.lstsq(a[keep], vals[keep, k], rcond=None)
        cks.append(ck)
        at_cells[:, k] = a @ ck
    _fill_model(model, cks, degree)
    out = {"model": model, "cells": (ys, xs, keep), "cell_px": c, "degree": degree,
           "kept": int(keep.sum()), "total": int(len(vals))}
    if colour_detail:
        # near the frame's edges, cells a little brighter than the fit also count as sky for the colour:
        # an edge or corner tint brings its own light (one colour of it) and the fit rejects it
        al = a @ np.linalg.lstsq(a[keep], lv[keep], rcond=None)[0]
        rl = lv - al
        sl = 1.4826 * float(np.median(np.abs(rl[keep] - np.median(rl[keep])))) or 1e-9
        edge = (np.minimum(np.minimum(xs, w - xs) / w, np.minimum(ys, h - ys) / h) < 0.12)
        use = keep | (edge & (rl < 6.0 * sl) & (rl > -k_lo * sl))
        model, cd = _colour_detail(model, vals[:, :3], at_cells, ys, xs, use, c, gh, gw, valid)
        cd["edge_cells_added"] = int((use & ~keep).sum())
        out["model"] = model
        out["colour_detail"] = cd
    return out


MODEL_ROWS = 256        # rows of the sky model made at a time: the polynomial's terms for a band only


def _fill_model(model: np.ndarray, cks: list, degree: int) -> None:
    """The sky model of each colour, from its polynomial coefficients, a band of rows at a time
    (the terms of the whole frame would take several frames' worth of memory on a large sensor)."""
    h, w = model.shape[:2]
    xx = np.arange(w, dtype=np.float32)[None, :]
    for r in range(0, h, MODEL_ROWS):
        yy = np.arange(r, min(r + MODEL_ROWS, h), dtype=np.float32)[:, None]
        band = _poly(yy, xx, h, w, degree)
        for k, ck in enumerate(cks):
            model[r:r + band.shape[0], :, k] = (band @ ck).astype(np.float32)


def _sky_cells(rgb: np.ndarray, valid: np.ndarray, c: int, gh: int, gw: int):
    """The gh x gw cells of c pixels that are at least 90 % valid: their centres (ys, xs) and the
    median of each colour and of the luminance (vals, one row of four per cell)."""
    lum = rgb.mean(axis=2)
    ys, xs, vals = [], [], []
    for i in range(gh):
        for j in range(gw):
            sl = (slice(i * c, (i + 1) * c), slice(j * c, (j + 1) * c))
            v = valid[sl]
            if v.mean() < 0.9:
                continue
            ys.append((i + 0.5) * c)
            xs.append((j + 0.5) * c)
            vals.append([float(np.median(rgb[sl][..., k][v[...]])) for k in range(3)] +
                        [float(np.median(lum[sl][v]))])
    return np.array(ys), np.array(xs), np.array(vals)


FILLED_SHARE = 0.9      # an object that covers this much of the picture, however the camera was turned, fills it
UNDER = 0.05            # of the cells lie below the plane under a nebula that fills the frame


def _under_the_glow(a: np.ndarray, lv: np.ndarray, rounds: int = 60) -> np.ndarray:
    """The cells nearest the sky when a nebula covers them all: the tenth of them lowest against the plane that
    has one cell in twenty below it (a quantile regression, by reweighted least squares). a: the plane's terms."""
    scale = float(np.ptp(lv)) or 1.0
    weight = np.ones(len(lv))
    for _ in range(rounds):
        root = np.sqrt(weight)
        coef, *_ = np.linalg.lstsq(a * root[:, None], lv * root, rcond=None)
        res = lv - a @ coef
        weight = np.where(res > 0, UNDER, 1 - UNDER) / np.maximum(np.abs(res) / scale, 1e-4)
    n = min(len(lv), max(12, int(round(2 * UNDER * len(lv)))))
    keep = np.zeros(len(lv), bool)
    keep[np.argsort(res, kind="stable")[:n]] = True
    return keep


def _filling(object_name: str, shape: tuple[int, int], scale: float | None) -> dict | None:
    """The object the target folder is named after, when its catalogued size covers the picture: {"object",
    "share"}. scale: arcseconds a pixel, from the gear."""
    from . import skycat
    o = skycat.find(object_name) if scale else None
    share = skycat.covers(o, shape[1] * scale / 60, shape[0] * scale / 60) if o else 0.0
    return {"object": o.label, "share": round(share, 3)} if share >= FILLED_SHARE else None


def _dark_start(ys: np.ndarray, xs: np.ndarray, lv: np.ndarray, h: int, w: int,
                sky_percentile: float) -> np.ndarray:
    """The cells to start the sky fit from: the darker ones of each quarter of the frame, left to
    right and top to bottom."""
    keep = np.zeros(len(lv), bool)
    for coord, size in ((xs, w), (ys, h)):
        band = np.minimum((coord / size * 4).astype(int), 3)
        for b in range(4):
            m = band == b
            if m.sum():
                keep |= m & (lv <= np.percentile(lv[m], sky_percentile))
    return keep


def _colour_detail(model: np.ndarray, vals: np.ndarray, at_cells: np.ndarray, ys, xs, keep, c: int,
                   gh: int, gw: int, valid: np.ndarray, sigma_cells: float = 1.5) -> tuple[np.ndarray, dict]:
    """The sky's colour where a polynomial can't follow it: a tint that rises over the last few
    hundred pixels of one edge or a corner (amplifier glow, a flat that doesn't quite match the
    lights at the edge of the field -- red, after the colour matrix multiplies it). The sky
    cells' colour left over after the polynomial (brightness itself left alone) is averaged over
    ~1.5 cells and added to the model as colour only. Cells the fit rejected (nebula, galaxy)
    take no part, so a nebula's own colour stays."""
    import cv2
    res = vals - at_cells
    chroma = res - res.mean(axis=1, keepdims=True)
    grid = np.zeros((gh, gw, 3), np.float32)
    wt = np.zeros((gh, gw), np.float32)
    gi = np.clip((ys / c - 0.5).round().astype(int), 0, gh - 1)
    gj = np.clip((xs / c - 0.5).round().astype(int), 0, gw - 1)
    grid[gi[keep], gj[keep]] = chroma[keep]
    wt[gi[keep], gj[keep]] = 1.0
    den = cv2.GaussianBlur(wt, (0, 0), sigma_cells, borderType=cv2.BORDER_REPLICATE)
    sm = np.stack([cv2.GaussianBlur(grid[..., k] * wt, (0, 0), sigma_cells, borderType=cv2.BORDER_REPLICATE)
                   for k in range(3)], -1) / np.maximum(den, 1e-3)[..., None]
    sm[den < 0.05] = 0
    # how far the cells' leftover colour stands above its scatter: only a coherent tint is taken
    scatter = 1.4826 * float(np.median(np.abs(chroma[keep] - np.median(chroma[keep], axis=0)))) or 1e-9
    peak = float(np.abs(sm).max())
    # the scatter of an average over ~2 sqrt(pi) sigma_cells cells' worth
    scatter_avg = scatter / (2.0 * math.sqrt(math.pi) * sigma_cells)
    info = {"applied": False, "peak": peak, "scatter": scatter_avg}
    if peak < 4.0 * scatter_avg:
        return model, info
    h, w = model.shape[:2]
    full = np.empty_like(model)
    for k in range(3):
        # cell centres sit at (i + 0.5) c: map the grid onto the frame, edges held
        big = cv2.resize(sm[..., k], (gw * c, gh * c), interpolation=cv2.INTER_LINEAR)
        full[..., k] = cv2.copyMakeBorder(big, 0, max(0, h - gh * c), 0, max(0, w - gw * c),
                                          cv2.BORDER_REPLICATE)[:h, :w]
    info["applied"] = True
    return (model + full).astype(np.float32), info


# --------------------------------------------------------------------------- GraXpert (optional)

def find_graxpert(fs: dict, library: Path | None) -> str | None:
    """GraXpert's executable: finish.graxpert_path, else the usual places, else PATH."""
    p = fs.get("graxpert_path")
    if p:
        return p if Path(p).exists() else None
    names = ["GraXpert-win64.exe", "GraXpert.exe", "GraXpert", "graxpert"]
    places = []
    if library is not None:
        places += [library / "_tools" / "GraXpert", library / "_tools"]
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if os.environ.get(env):
            places += [Path(os.environ[env]) / "GraXpert", Path(os.environ[env]) / "Programs" / "GraXpert"]
    for d in places:
        for n in names:
            if (d / n).is_file():
                return str(d / n)
    for n in names:
        found = shutil.which(n)
        if found:
            return found
    return None


def _graxpert_command(cmdline: list[str], td: Path, cmd: str, timeout_s: int) -> tuple[Path | None, str | None]:
    """Run GraXpert; (the file it wrote, None) or (None, what went wrong)."""
    try:
        r = subprocess.run(cmdline, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout_s)
    except (OSError, subprocess.SubprocessError) as e:
        return None, f"GraXpert {cmd} could not run ({e})"
    made = sorted(td.glob("out*"))
    if r.returncode != 0 or not made:
        tail = (r.stderr or r.stdout or "").strip().splitlines()[-3:]
        return None, f"GraXpert {cmd} failed (exit {r.returncode}: {' | '.join(tail)})"
    return made[0], None


def run_graxpert(exe: str, rgb: np.ndarray, cmd: str, args: list[str], timeout_s: int = 3600,
                 log=None) -> np.ndarray | None:
    """Run one GraXpert operation on an image; None if anything goes wrong (the caller falls back).

    The image goes in as 32-bit FITS scaled to 0..1 and comes back scaled up again."""
    scale = float(np.nanmax(rgb)) or 1.0
    with tempfile.TemporaryDirectory(prefix="astrocore_gx_") as td:
        src = Path(td) / "in.fits"
        _render.write_fits(src, np.clip(rgb / scale, 0, 1), {"PROGRAM": _program()})
        out = Path(td) / "out"
        cmdline = [exe, str(src), "-cli", "-cmd", cmd, "-output", str(out), *args]
        made, failed = _graxpert_command(cmdline, Path(td), cmd, timeout_s)
        if failed is None:
            try:
                img = _render.read_fits(made)
            except Exception as e:  # noqa: BLE001
                failed = f"GraXpert {cmd}: could not read its output ({e})"
        if failed is not None:
            if log:
                log(f"{failed}; using the built-in method")
            return None
    if img.shape != rgb.shape or not np.isfinite(img).all():
        if log:
            log(f"GraXpert {cmd}: unexpected output {img.shape}; using the built-in method")
        return None
    return img.astype(np.float32) * np.float32(scale)


# --------------------------------------------------------------------------- colour

def camera_colour(raw_path: str | None) -> dict:
    """Daylight white balance and camera-RGB -> linear sRGB matrix of the camera that took raw_path."""
    out = {"source": None, "daylight_wb": [1.0, 1.0, 1.0], "matrix": np.eye(3).tolist()}
    if not raw_path or not zips.is_file(raw_path):
        out["note"] = "no raw frame found: camera colour matrix not applied"
        return out
    if _frames.registered_reader(raw_path):
        # FITS from an astronomy camera, or a JPEG/TIFF/PNG: no camera matrix to apply (the
        # JPEG is already in sRGB); the star or photometric balance sets the colour
        out["info"] = f"{Path(raw_path).suffix.lower()} frames: no camera colour matrix (colour from the stars)"
        return out
    try:
        import rawpy
        with rawpy.imread(zips.for_rawpy(raw_path)) as raw:
            wb = [float(v) for v in raw.daylight_whitebalance[:3]]
            cam_xyz = np.asarray(raw.rgb_xyz_matrix, dtype=np.float64)[:3, :3]
            cmat = np.asarray(raw.color_matrix, dtype=np.float64)[:3, :3]
    except Exception as e:  # noqa: BLE001
        out["note"] = f"could not read the camera colour data ({e}): matrix not applied"
        return out
    m, wb = _matrix_and_balance(cam_xyz, cmat, wb)
    if m is None:
        out["note"] = "the raw file has no colour matrix for this camera: matrix not applied"
        return out
    out.update(source=str(raw_path), daylight_wb=[w / wb[1] for w in wb], matrix=m.tolist())
    return out


def _matrix_and_balance(cam_xyz: np.ndarray, cmat: np.ndarray, wb: list[float]):
    """(camera RGB -> sRGB matrix or None, daylight balance): built from the XYZ matrix, else the raw
    file's own colour matrix; the file's balance unless it is unusable, then the matrix's."""
    m, w2 = rgb_cam_from_xyz(cam_xyz)
    if m is None and np.isfinite(cmat).all() and abs(np.linalg.det(cmat)) > 1e-3:
        m = cmat                                  # some cameras only have it this way
    if m is not None and not (len(wb) == 3 and min(wb) > 0 and np.isfinite(wb).all()):
        wb = w2                                   # daylight balance implied by the matrix
    return m, wb


XYZ_FROM_SRGB = np.array([[0.412453, 0.357580, 0.180423],
                          [0.212671, 0.715160, 0.072169],
                          [0.019334, 0.119193, 0.950227]])


def rgb_cam_from_xyz(cam_xyz: np.ndarray):
    """Camera RGB -> linear sRGB matrix from the camera's XYZ -> camera matrix (the Adobe
    coefficients LibRaw keeps for each model), as dcraw/LibRaw build it: camera-from-sRGB,
    rows normalised so white stays white after the daylight balance, inverted.
    Returns (matrix, daylight balance implied by it) or (None, None)."""
    if cam_xyz.shape != (3, 3) or not np.isfinite(cam_xyz).all() or not np.abs(cam_xyz).sum():
        return None, None
    cam_rgb = cam_xyz @ XYZ_FROM_SRGB
    rows = cam_rgb.sum(axis=1)
    if (np.abs(rows) < 1e-6).any():
        return None, None
    try:
        m = np.linalg.inv(cam_rgb / rows[:, None])
    except np.linalg.LinAlgError:
        return None, None
    wb = (1.0 / rows).tolist()
    return m, wb


def sky_levels(rgb: np.ndarray, valid: np.ndarray, pct: float = 30.0, sigma: float = 8.0) -> np.ndarray:
    """Each colour's level on the darkest sky, chosen and measured on a smoothed copy (stars
    left out), so noise neither picks the pixels nor biases the levels."""
    import cv2
    f = 2
    v = _frames.block_mean(valid.astype(np.float32), f) > 0.99
    sm = np.stack([cv2.GaussianBlur(_frames.block_mean(rgb[..., k], f), (0, 0), sigma / f) for k in range(3)], axis=2)
    L = sm.mean(axis=2)
    lv = L[v]
    if lv.size < 100:
        return np.zeros(3, np.float32)
    dark = v & (L <= np.percentile(lv, pct))
    return np.array([np.median(sm[..., k][dark]) for k in range(3)], np.float32)


def apply_matrix(rgb: np.ndarray, wb, m) -> np.ndarray:
    x = rgb * np.asarray(wb, np.float32)
    return np.einsum("hwc,kc->hwk", x, np.asarray(m, np.float32), optimize=True).astype(np.float32)


def _centroids(ch: np.ndarray, xs: np.ndarray, ys: np.ndarray, r: int) -> np.ndarray:
    """Intensity-weighted centres of the stars near (xs, ys) in one channel (local background
    removed, two passes re-centred), NaN where it can't be measured."""
    h, w = ch.shape
    out = np.full((len(xs), 2), np.nan)
    for i, (x, y) in enumerate(zip(xs, ys, strict=True)):
        if not (math.isfinite(x) and math.isfinite(y)):
            continue                              # no starting position (not measured in green)
        cx, cy = x, y
        for _ in range(2):
            x0, y0 = int(round(cx)) - r, int(round(cy)) - r
            if x0 < 1 or y0 < 1 or x0 + 2 * r + 1 >= w - 1 or y0 + 2 * r + 1 >= h - 1:
                break
            box = ch[y0:y0 + 2 * r + 1, x0:x0 + 2 * r + 1].astype(np.float64)
            edge = np.concatenate([box[0], box[-1], box[1:-1, 0], box[1:-1, -1]])
            v = np.clip(box - np.median(edge), 0, None)
            tot = v.sum()
            if tot <= 0:
                break
            yy, xx = np.mgrid[0:2 * r + 1, 0:2 * r + 1]
            cx, cy = x0 + (v * xx).sum() / tot, y0 + (v * yy).sum() / tot
        else:
            out[i] = (cx, cy)
    return out


def align_colours(rgb: np.ndarray, valid: np.ndarray, sat: np.ndarray | None = None) -> tuple[np.ndarray, dict]:
    """Lateral chromatic aberration: a lens images red and blue at a slightly different scale
    (and position) than green, so stars get coloured fringes. The red and blue images are
    matched to green with a similarity transform fitted to star centres across the field."""
    import cv2
    lum = _frames.block_mean(rgb[..., 1], 2)
    v2 = _frames.block_mean(valid.astype(np.float32), 2) > 0.99
    st = _stars.detect(lum, sigma=15, max_stars=400, valid=v2)
    info = {"applied": False, "stars": 0}
    if st["count"] < 30:
        info["reason"] = "too few stars"
        return rgb, info
    fw = _stars.shape_stats(st)["fwhm"] * 2
    r = int(np.clip(round(1.5 * (fw if math.isfinite(fw) else 4.0)), 3, 12))
    xs, ys = 2 * st["x"] + 0.5, 2 * st["y"] + 0.5
    keep = ~st["sat"]
    if sat is not None:
        keep &= np.array([not sat[max(0, int(y) - 2):int(y) + 3, max(0, int(x) - 2):int(x) + 3].any()
                          for x, y in zip(xs, ys, strict=True)])
    xs, ys = xs[keep], ys[keep]
    g = _centroids(rgb[..., 1], xs, ys, r)
    out = rgb.copy()
    for k, name in ((0, "red"), (2, "blue")):
        c = _centroids(rgb[..., k], g[:, 0], g[:, 1], r)
        ok = np.isfinite(g).all(axis=1) & np.isfinite(c).all(axis=1)
        if ok.sum() < 30:
            continue
        src, dst = g[ok], c[ok]                  # green position -> where the same star is in this colour
        use = np.ones(len(src), bool)
        for _ in range(4):
            m = _stars.similarity_lsq(src[use], dst[use])
            res = np.hypot(*(_stars.apply(m, src) - dst).T)
            sd = 1.4826 * float(np.median(res[use])) or 1e-6
            use = res < max(3 * sd, 0.3)
        before = float(np.median(np.hypot(*(dst - src)[use].T)))
        after = float(np.median(res[use]))
        info[name] = {"scale": round(float(math.hypot(m[0, 0], m[1, 0])), 6), "shift_px": [round(float(m[0, 2]), 3), round(float(m[1, 2]), 3)],
                      "misalignment_px": round(before, 3), "after_px": round(after, 3), "stars": int(use.sum())}
        if before > 0.25 and after < 0.7 * before:
            # the colour's value at each green position x is found at m(x) in the colour image
            out[..., k] = cv2.warpAffine(rgb[..., k], m.astype(np.float64), (rgb.shape[1], rgb.shape[0]),
                                         flags=cv2.INTER_LANCZOS4 | cv2.WARP_INVERSE_MAP,
                                         borderMode=cv2.BORDER_REFLECT)
            info["applied"] = True
    info["stars"] = int(len(xs))
    return out, info


class ColourBook:
    """The star colour balance measured on each target, per camera and optics, kept in the
    library (_processed/_calibration/<SHARED_CALIBRATION_DIR>/colour_balance.json). A field whose stars are
    not a typical mix -- a young cluster of hot blue stars like the Pleiades, or very few stars
    -- can't be balanced on itself; the balance the same camera and optics gave on other
    targets is the reference then."""

    def __init__(self, library: Path, settings: dict):
        gen = settings["general"]
        self.path = Path(library) / gen["output_dirname"] / "_calibration" / SHARED_CALIBRATION_DIR / "colour_balance.json"

    def _load(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    # a balance is a reference for other targets only when it rests on enough stars on dark sky
    # (older rows don't say how many were on dark sky: they need more stars)
    TRUSTED_DARK, TRUSTED_OLD = 40, 150

    @classmethod
    def _trusted(cls, r: dict) -> bool:
        if "dark_stars" in r:
            return int(r["dark_stars"]) >= cls.TRUSTED_DARK
        return int(r.get("stars", 0)) >= cls.TRUSTED_OLD

    def reference(self, key: str, exclude: str = "") -> dict | None:
        rows = [r for r in self._load().get(key, []) if r.get("object") != exclude and self._trusted(r)]
        return self._combine(rows)

    def camera_reference(self, key: str, exclude: str = "") -> dict | None:
        """The balance this camera gave with its other optics ("<camera>|<optics>" keys): for optics
        that have no trusted balance of their own yet. A telescope or a lens changes the colour of
        the light far less than a field of unusual stars or a bright nebula changes a balance."""
        cam = key.split("|", 1)[0]
        data = self._load()
        rows = []
        for k, rs in data.items():
            if k != key and k.split("|", 1)[0] == cam and cam:
                rows += [dict(r, optics=k.split("|", 1)[-1]) for r in rs
                         if r.get("object") != exclude and self._trusted(r)]
        ref = self._combine(rows)
        if ref:
            ref["optics"] = sorted({r["optics"] for r in rows})
        return ref

    @staticmethod
    def _combine(rows: list) -> dict | None:
        if not rows:
            return None
        g = np.array([r["gains"] for r in rows], np.float64)
        w = np.array([max(r.get("stars", 1), 1) for r in rows], np.float64)
        lg = np.log(np.clip(g, 1e-3, None))
        # weighted median of each colour's gain (in log)
        med = []
        for k in range(3):
            o = np.argsort(lg[:, k])
            c = np.cumsum(w[o])
            med.append(float(np.exp(lg[o[np.searchsorted(c, c[-1] / 2)], k])))
        return {"gains": med, "targets": [r["object"] for r in rows], "stars": int(w.sum())}

    def remove(self, key: str, obj: str) -> None:
        data = self._load()
        if key in data and any(r.get("object") == obj for r in data[key]):
            data[key] = [r for r in data[key] if r.get("object") != obj]
            try:
                write_json(self.path, data)
            except OSError:
                pass

    def record(self, key: str, obj: str, gains, stars: int, dark_stars: int | None = None) -> None:
        data = self._load()
        rows = [r for r in data.get(key, []) if r.get("object") != obj]
        row = {"object": obj, "gains": [round(float(v), 5) for v in gains], "stars": int(stars),
               "updated": time.strftime("%Y-%m-%dT%H:%M:%S")}
        if dark_stars is not None:
            row["dark_stars"] = int(dark_stars)
        rows.append(row)
        data[key] = rows
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            write_json(self.path, data)
        except OSError:
            pass


def choose_balance(own: np.ndarray, n_stars: int, ref: dict | None, mode: str, fs: dict,
                   dark_stars: int | None = None) -> tuple[np.ndarray, dict]:
    """The star colour balance to use: the image's own, or the camera+optics reference.

    auto: the image's own unless it rests on few stars or differs from the reference by more
    than finish.balance_tolerance (then the reference, when there is one). image / equipment:
    always that one (equipment falls back to the image's own without a reference)."""
    own = np.asarray(own, np.float32)
    info = {"source": "image", "image_gains": [float(v) for v in own], "image_stars": int(n_stars)}
    if ref:
        info["equipment_gains"] = [float(v) for v in ref["gains"]]
        info["equipment_targets"] = ref["targets"]
    if mode == "image" or ref is None:
        return own, info
    rg = np.asarray(ref["gains"], np.float32)
    if mode == "equipment":
        info["source"] = "equipment"
        return rg, info
    dev = float(np.max(np.abs(np.log(np.clip(own, 1e-3, None) / np.clip(rg, 1e-3, None)))))
    info["deviation"] = round(dev, 3)
    trust = n_stars if dark_stars is None else dark_stars
    if dark_stars is not None:
        info["image_dark_sky_stars"] = int(dark_stars)
    few = trust < fs["balance_min_stars"]
    # the reference wins only when it rests on more stars than the image itself
    if (few or dev > math.log(fs["balance_tolerance"])) and ref["stars"] > trust:
        why = _balance_why(own, rg, ref, n_stars, dark_stars, few)
        info["source"] = "equipment"
        if ref.get("optics"):
            info["equipment_optics"] = ref["optics"]
        info["note"] = f"star colour balance: {why}; using that balance instead"
        return rg, info
    return own, info


def _balance_why(own: np.ndarray, rg: np.ndarray, ref: dict, n_stars: int, dark_stars: int | None,
                 few: bool) -> str:
    """Why choose_balance took the camera+optics reference over the image's own balance."""
    trust = n_stars if dark_stars is None else dark_stars
    gear = (f"this camera with its {', '.join(ref['optics'])} optics" if ref.get("optics")
            else "this camera and optics")
    if few:
        stars = (f"only {trust} stars on dark sky to balance on (stars inside a bright nebula take on its colour)"
                 if dark_stars is not None and dark_stars < n_stars else f"only {n_stars} stars to balance on")
        return stars + f"; {gear} gave x{rg[0]:.2f} / x{rg[2]:.2f} on {', '.join(ref['targets'])}"
    return (f"its stars ask for red x{own[0]:.2f} blue x{own[2]:.2f}, unlike the x{rg[0]:.2f} / x{rg[2]:.2f} "
            f"{gear} gave on {', '.join(ref['targets'])} (a field of unusual stars, e.g. a "
            "young cluster of hot blue stars, or stars inside a bright nebula)")


def star_photometry(rgb: np.ndarray, valid: np.ndarray, sat: np.ndarray | None = None,
                    max_stars: int = 400) -> dict | None:
    """Unsaturated stars' fluxes in each colour (aperture radius ~1.5 FWHM, local annulus
    background), at full-resolution positions; None with fewer than 10 stars detected.
    "use": stars to trust - those on dark sky when there are 10 of them (inside a bright
    nebula the annulus can't follow the glow, which tints the measurement), else all;
    "dark": how many are on dark sky."""
    lum = _frames.block_mean(rgb.mean(axis=2), 2)
    v2 = _frames.block_mean(valid.astype(np.float32), 2) > 0.99
    st = _stars.detect(lum, sigma=10, max_stars=max_stars, valid=v2)
    if st["count"] < 10:
        return None
    fw = _stars.shape_stats(st)["fwhm"] * 2
    r = float(np.clip(1.5 * (fw if math.isfinite(fw) else 4.0), 4.0, 15.0))
    L = rgb.mean(axis=2)
    sky = float(np.percentile(L[valid], 30))
    mad = 1.4826 * float(np.median(np.abs(L[valid] - np.median(L[valid]))))
    xs, ys = 2 * st["x"] + 0.5, 2 * st["y"] + 0.5
    flux = np.stack([_stars.aperture_flux(rgb[..., k], xs, ys, r) for k in range(3)], axis=1)
    ok = np.isfinite(flux).all(axis=1) & (flux > 0).all(axis=1) & ~st["sat"]
    dark = np.zeros(len(xs), bool)
    h, w = L.shape
    for i, (x, y) in enumerate(zip(xs, ys, strict=True)):
        xi, yi = int(x), int(y)
        if not ok[i]:
            continue
        if sat is not None and sat[max(0, yi - 2):yi + 3, max(0, xi - 2):xi + 3].any():
            ok[i] = False
            continue
        box = L[max(0, yi - 15):yi + 16, max(0, xi - 15):xi + 16]
        dark[i] = np.median(box) < sky + 3 * mad
    use = ok & dark if (ok & dark).sum() >= 10 else ok
    return {"x": xs, "y": ys, "flux": flux, "use": use, "r": r, "dark": int((ok & dark).sum())}


def star_balance(rgb: np.ndarray, valid: np.ndarray, sat: np.ndarray | None = None) -> tuple[np.ndarray, int]:
    """Gains that make the median unsaturated star white; (gains, stars used)."""
    g, n, _dark = star_balance_ex(rgb, valid, sat)
    return g, n


def star_balance_ex(rgb: np.ndarray, valid: np.ndarray, sat: np.ndarray | None = None) -> tuple[np.ndarray, int, int]:
    """As star_balance, plus how many of the stars were on dark sky."""
    ph = star_photometry(rgb, valid, sat)
    if ph is None:
        return np.ones(3, np.float32), 0, 0
    flux, use = ph["flux"], ph["use"]
    if use.sum() < 10:
        return np.ones(3, np.float32), int(use.sum()), ph["dark"]
    ratios = flux[use] / flux[use][:, 1:2]
    med = np.median(ratios, axis=0)
    g = 1.0 / np.clip(med, 0.2, 5.0)
    return (g / g[1]).astype(np.float32), int(use.sum()), ph["dark"]


# --------------------------------------------------------------------------- noise (built in)

_B3 = np.array([1, 4, 6, 4, 1], np.float32) / 16
# noise of each a trous scale relative to the image's pixel noise (B3 spline, white noise)
_SCALE_NOISE = [0.889, 0.200, 0.086, 0.041, 0.020, 0.010]
_NEIGHBOUR_PLANES = 3        # the finest brightness planes are shrunk by neighbourhood (_keep_by_neighbours)
# how blotchy a picture's noise is: decoding the colours and aligning the frames blurs it, so that it is stronger at
# the coarser scales than white noise of the same pixel noise. For a Gaussian blur of 0, 0.4, 0.5 ... 1.0 px: how much
# stronger at the planes 1 to 5 (relative to plane 0). test_finish_clean.py works the table out again
_BLOTCHY = np.array([[1.00, 1.00, 1.02, 1.04, 1.05], [1.16, 1.20, 1.23, 1.26, 1.27], [1.53, 1.68, 1.76, 1.80, 1.82],
                     [2.06, 2.41, 2.56, 2.63, 2.66], [2.65, 3.28, 3.53, 3.65, 3.69], [3.23, 4.24, 4.64, 4.81, 4.86],
                     [3.80, 5.30, 5.89, 6.13, 6.21], [4.37, 6.48, 7.34, 7.68, 7.78]])
STAR_SURE = 4.0              # a small bump in the sky is a star over this many times the noise (_real_small_things)


def _atrous_iter(x: np.ndarray, scales: int):
    """The a trous planes of x, finest first, then the smooth remainder: one at a time, so only the
    plane in use is held (each is a full frame)."""
    import cv2
    cur = x.astype(np.float32)
    for j in range(scales):
        step = 2 ** j
        k = np.zeros(4 * step + 1, np.float32)
        k[::step] = _B3
        nxt = cv2.sepFilter2D(cur, -1, k, k, borderType=cv2.BORDER_REFLECT)
        yield cur - nxt
        cur = nxt
    yield cur


def _atrous(x: np.ndarray, scales: int) -> list[np.ndarray]:
    return list(_atrous_iter(x, scales))


def _mix(a: np.ndarray, b: np.ndarray, keep: np.ndarray) -> np.ndarray:
    """keep * a + (1 - keep) * b. Done in a's and b's own memory (both are used up) when that gives
    the same numbers: on a large sensor each of the four products and sums is a frame in itself."""
    w = 1 - keep
    if (a.shape == b.shape == np.broadcast_shapes(a.shape, keep.shape)
            and np.result_type(a, b, keep, w) == a.dtype == b.dtype):
        b *= w
        a *= keep
        a += b
        return a
    return keep * a + w * b


def _pixel_noise(lum: np.ndarray, valid: np.ndarray) -> float:
    """The pixel noise of a brightness image, from its finest a trous plane."""
    w1 = _atrous(lum, 1)[0]
    return 1.4826 * float(np.median(np.abs(w1[valid]))) / _SCALE_NOISE[0]


def _noise_map(lum: np.ndarray, valid: np.ndarray, block: int = 64) -> np.ndarray | None:
    """How the sky's noise varies over the picture, 1 on average: more toward the edges, where vignetting took light
    away and, after dithering, fewer frames overlap (#1043). Measured in blocks of the finest a trous plane on
    the sky; blocks on a nebula, whose own light is noisier, take the noise of the sky around them. None when it
    is even within 5 %, or there is too little sky to tell."""
    import cv2
    h, w = lum.shape
    ny, nx = h // block, w // block
    if ny < 4 or nx < 4:
        return None
    p = np.abs(next(_atrous_iter(lum, 1)))
    cut = lambda a: a[:ny * block, :nx * block].reshape(ny, block, nx, block)[:, ::2, :, ::2]     # noqa: E731
    cells = lambda a: cut(a).transpose(0, 2, 1, 3).reshape(ny, nx, -1)                               # noqa: E731
    noise = np.median(cells(p), axis=2).astype(np.float32)
    level = np.median(cells(lum), axis=2)
    full = cells(valid).mean(axis=2) > 0.95
    del p
    if full.sum() < 16:
        return None
    base = np.percentile(level[full], 30)
    sky = full & (noise > 0) & (level < base + 3 * 1.4826 * np.median(noise[full]))
    if sky.sum() < 16:
        return None
    wt = sky.astype(np.float32)
    num, den = np.zeros_like(noise), np.zeros_like(noise)
    logn = np.log(np.where(sky, noise, 1.0)).astype(np.float32)
    for sigma, share in ((1.0, 1.0), (4.0, 1e-3), (16.0, 1e-6)):         # (the wider ones only where there is no sky near)
        num += share * cv2.GaussianBlur(logn * wt, (0, 0), sigma, borderType=cv2.BORDER_REFLECT)
        den += share * cv2.GaussianBlur(wt, (0, 0), sigma, borderType=cv2.BORDER_REFLECT)
    out = num / np.maximum(den, 1e-20)
    out -= np.median(out[sky])
    if np.percentile(np.abs(out[full]), 98) < 0.05:
        return None
    big = cv2.resize(np.exp(np.clip(out, -1.4, 1.4)), (nx * block, ny * block), interpolation=cv2.INTER_LINEAR)
    return cv2.copyMakeBorder(big, 0, h - ny * block, 0, w - nx * block, cv2.BORDER_REPLICATE)


def _unrest(off: np.ndarray, sigma: float, ys: np.ndarray, xs: np.ndarray) -> np.ndarray:
    """How many times the sky's noise (sigma) the picture round the pixels (ys, xs) goes up and down, 1 at least. off: how
    far each pixel is from the median round it. In bright nebulosity the light's own noise is stronger, and fine structure
    and the flanks of stars go up and down as well: ordinary pixels there lay 4 sky noises below the others, and were taken for
    specks (#1377). Measured in 8 fields round the pixel, not at it, and most of them have to agree: a leftover hot pixel with its
    dark ring would otherwise make its own surroundings busy, and stay. A little more than the sky's is chance, and counts as 1."""
    import cv2
    mean = cv2.blur(np.abs(off), (UNREST_PX, UNREST_PX))
    h, w = off.shape
    d, s = UNREST_PX, round(UNREST_PX * 0.7071)
    round_it = [mean[np.clip(ys + dy, 0, h - 1), np.clip(xs + dx, 0, w - 1)]
                for dy, dx in ((0, d), (0, -d), (d, 0), (-d, 0), (s, s), (s, -s), (-s, s), (-s, -s))]
    times = 1.25 * np.percentile(round_it, 65, axis=0) / max(sigma, 1e-12)
    lo, hi = 1.15, 1.3
    return np.maximum(np.where(times < hi, 1 + (times - lo) * (hi - 1) / (hi - lo), times), 1)


UNREST_PX = 7                            # each field's width, and how far its middle is from the pixel


def _fill_pits(rgb: np.ndarray, valid: np.ndarray, lum0: np.ndarray, sigma: float) -> np.ndarray:
    """Small dark specks (a pixel or two far below everything around them) are too strong for
    shrinkage and would stay as black dots in the stretched picture: filled from their
    surroundings (median of a 7 x 7 neighbourhood). Only what is also darker than the sky or nebula without its
    stars counts: the middle of an out-of-focus star is dark beside its ring, but no speck (#1035).
    A copy when there are any, rgb itself if not."""
    import cv2
    below = cv2.medianBlur(lum0, 5) - lum0
    pit = (below > 4.0 * sigma) & valid
    ys, xs = np.nonzero(pit)
    pit[ys, xs] = below[ys, xs] > 4.0 * sigma * _unrest(below, sigma, ys, xs)
    del below
    if pit.any():
        pit &= lum0 < _starless_large(lum0, valid)
    pit = cv2.dilate(pit.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) & valid
    if not pit.any():
        return rgb
    rgb = rgb.copy()
    for k in range(3):
        ch = np.ascontiguousarray(rgb[..., k], dtype=np.float32)
        fill = cv2.medianBlur(ch, 5)
        fill = cv2.medianBlur(fill, 5)
        ch[pit] = fill[pit]
        rgb[..., k] = ch
    return rgb


def _keep_by_neighbours(p: np.ndarray, t: float | np.ndarray, j: int) -> np.ndarray:
    """The part of plane j (0 = the finest) to keep: each coefficient shrunk by the strength of the 3 x 3
    around it (at the plane's own spacing) against the threshold t, not by its own. One noisy pixel beyond the
    threshold stays alone and goes; a star or an edge carries its neighbours and stays."""
    import cv2
    step = 2 ** j
    k = np.zeros(2 * step + 1, np.float32)
    k[::step] = 1 / 3
    power = cv2.sepFilter2D(p * p, -1, k, k, borderType=cv2.BORDER_REFLECT)
    return p * np.maximum(1 - t * t / np.maximum(power, 1e-30), 0)


def _blotchiness(lum: np.ndarray, valid: np.ndarray, block: int = 128) -> list[float] | None:
    """How much stronger than white noise the noise is at each a trous plane (0 to 5). Measured at the second plane,
    in the emptiest fifth of the picture's blocks, where hardly any light is that fine; the coarser planes hold
    real structure everywhere, so for them it is worked out from the second (_BLOTCHY). None: too few blocks."""
    planes = _atrous_iter(lum, 2)
    p0, p1 = np.abs(next(planes)), np.abs(next(planes))
    h, w = lum.shape
    spread = [(float(np.median(p0[at])), float(np.median(p1[at])))
              for y in range(0, h - block + 1, block) for x in range(0, w - block + 1, block)
              if valid[y:y + block, x:x + block].all()
              for at in [(slice(y, y + block, 2), slice(x, x + block, 2))]]
    spread = sorted((b, a) for a, b in spread if a > 0)
    if len(spread) < 8:
        return None
    second = float(np.median([b / a for b, a in spread[:max(4, len(spread) // 5)]])) * _SCALE_NOISE[0] / _SCALE_NOISE[1]
    return [1.0] + [max(1.0, float(np.interp(second, _BLOTCHY[:, 0], _BLOTCHY[:, j]))) for j in range(5)]


def _star_ease(lum: np.ndarray, sky: np.ndarray) -> np.ndarray:
    """What the shrinking's thresholds are multiplied by: 1, down to a half where something bright stands out clearly
    at a star's own size, 4 to 6 times the noise there. It is real, so less of its light is taken."""
    import cv2
    s = cv2.GaussianBlur(lum, (0, 0), 1.3) - cv2.GaussianBlur(lum, (0, 0), 3.9)
    at = s[::2, ::2][sky[::2, ::2]]
    noise = 1.4826 * float(np.median(np.abs(at - np.median(at)))) or 1e-12
    star = cv2.dilate(_smoothstep(s / noise, 4.0, 6.0), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    return 1 - 0.5 * cv2.GaussianBlur(star, (0, 0), 1.5)


class _ClearStars:
    """The stars that clearly stand out, for noise reduction: `light` is their light, `inside` (0..1) their insides.

    A bright star leaves deep dark rings round itself in the coarser a trous planes. They cancel out when the planes
    are added up, but until then the noise there passes for part of the star, and is kept as dark and bright dots
    (#1033). So round a star, the picture is shrunk without the star's light, which is put back afterwards. That
    light is the star's smooth profile (starlight), so none of the noise in its faint edge is put back with it, which
    would leave the edge ragged (#1061). A profile isn't exact where a star is steep, so its inside, from 12 to 24
    times the noise at a star's own size, is taken out as it is, and its brightness shrunk as it is."""

    def __init__(self, lum: np.ndarray, valid: np.ndarray):
        import cv2
        around = _starless_large(lum, valid)
        s = cv2.GaussianBlur(lum, (0, 0), 1.3) - around
        sky = valid & (around <= np.percentile(around[valid], 60))
        at = s[::2, ::2][sky[::2, ::2]]
        del sky
        s /= 1.4826 * float(np.median(np.abs(at - np.median(at)))) or 1e-12
        np.subtract(lum, around, out=around)
        self.valid, self.stars = valid, starlight.find(s)
        light, self._ends = starlight.round_light(around, valid, self.stars)
        self.inside = _smoothstep(s, starlight.LEAST, 2 * starlight.LEAST) * (light > 0)
        del s
        self.light = _mix(around, light, self.inside)

    def colour(self, chroma: np.ndarray) -> np.ndarray:
        """Their part of one colour (chrominance) channel, found in the same way."""
        chroma = chroma - _starless_large(chroma, self.valid)
        round_part, _ = starlight.round_light(chroma, self.valid, self.stars, self._ends)
        return _mix(chroma, round_part, self.inside)


def _shrink_brightness(lum: np.ndarray, valid: np.ndarray, sigma: float, strength: float,
                       scales: int, clear: _ClearStars) -> np.ndarray:
    """The a trous planes of the brightness, shrunk by a threshold of k x each scale's noise: the finest ones by
    the strength of each pixel's neighbourhood (#968: on their own, the noise's own extremes stay as black and
    white dots), the rest soft-thresholded.

    The noise at each scale is measured on the faint sky: in a stacked, demosaiced and resampled
    image it is blotchy -- stronger at coarse scales than white noise would be -- and a threshold
    scaled for white noise leaves that grain in, as specks. At most what this picture's own noise can be there
    (_blotchiness), so faint real structure, which also sits on the sky, isn't counted as noise. Where a star
    clearly stands out, half the threshold is enough (_star_ease). The light of brighter stars takes no part
    (_ClearStars)."""
    without = _shrink_planes(lum - clear.light, valid, sigma, strength, scales)
    without += clear.light
    return _mix(_shrink_planes(lum, valid, sigma, strength, scales), without, clear.inside)


def _shrink_planes(lum: np.ndarray, valid: np.ndarray, sigma: float, strength: float, scales: int) -> np.ndarray:
    """The shrinking itself: see _shrink_brightness."""
    out_l = np.zeros_like(lum)
    kth = [2.0, 1.6, 1.2, 0.8, 0.6, 0.5]
    sky_l = valid & (lum <= np.percentile(lum[valid], 60))
    sub = (slice(None, None, 2), slice(None, None, 2))
    most = [1.1 * b for b in _blotchiness(lum, valid) or [2.0] * 6]
    ease = _star_ease(lum, sky_l)
    planes = _atrous_iter(lum, scales)
    for j in range(scales):
        p = next(planes)
        white = sigma * _SCALE_NOISE[min(j, len(_SCALE_NOISE) - 1)]
        meas = 1.4826 * float(np.median(np.abs(p[sub][sky_l[sub]])))
        t = strength * kth[j] * min(max(white, meas), most[min(j, 5)] * white) * ease
        out_l += _keep_by_neighbours(p, t, j) if j < _NEIGHBOUR_PLANES else np.sign(p) * np.maximum(np.abs(p) - t, 0)
        del p
    out_l += next(planes)
    return out_l


def _shrink_colour(chroma: np.ndarray, valid: np.ndarray, lum: np.ndarray, colour_strength: float,
                   scales: int, clear: _ClearStars) -> np.ndarray:
    """Soft-thresholded a trous planes of each colour (chrominance) channel.

    Colour blotches reach larger scales than brightness noise. Colour noise is measured at every
    scale on the faint sky: the colour matrix amplifies it, and demosaicing and resampling make it
    blotchy (more of it at coarse scales than white noise has).

    The colour of the stars that clearly stand out takes no part (_ClearStars). It leaves rings in the coarser planes, as
    their brightness does, and what the thresholds left of the rings was a coloured disc round the star (#1060)."""
    out_c = np.empty_like(chroma)
    cscales = scales + 1
    sky = valid & (lum <= np.percentile(lum[valid], 60))
    sub = (slice(None, None, 2), slice(None, None, 2))
    for k in range(3):
        c = np.ascontiguousarray(chroma[..., k])
        stars = clear.colour(c)
        planes = _atrous(c - stars, cscales)
        acc = planes.pop()
        while planes:
            p = planes.pop(0)
            sj = 1.4826 * float(np.median(np.abs(p[sub][sky[sub]])))
            t = colour_strength * 2.0 * sj      # the same multiple of the noise at every scale
            acc += np.sign(p) * np.maximum(np.abs(p) - t, 0)
        acc += stars
        out_c[..., k] = acc
    return out_c


def _local_colour(out_c: np.ndarray, wt: np.ndarray, s_px: float) -> np.ndarray:
    """Each colour averaged over s_px, weighted by wt (a plain, linear average)."""
    import cv2
    den = np.maximum(cv2.GaussianBlur(wt, (0, 0), s_px), 1e-12)
    sm = np.empty_like(out_c)
    for k in range(3):
        sm[..., k] = cv2.GaussianBlur(out_c[..., k] * wt, (0, 0), s_px) / den
    return sm


def _star_weights(out_l: np.ndarray, sigma: float) -> tuple[np.ndarray, np.ndarray]:
    """Stars (small, clearly above their surroundings): a soft star map, and the halo around them."""
    import cv2
    compact = (out_l - cv2.GaussianBlur(out_l, (0, 0), 6.0)) > 6.0 * sigma
    grown = cv2.dilate(compact.astype(np.uint8), np.ones((5, 5), np.uint8))
    del compact
    star = cv2.GaussianBlur(grown.astype(np.float32), (0, 0), 1.5)[..., None]
    halo = cv2.dilate(grown, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))).astype(np.float32)
    return star, halo


def _sky_snr8(out_l: np.ndarray, lum: np.ndarray, valid: np.ndarray, sigma: float) -> np.ndarray:
    """The brightness's signal to noise averaged over ~16 px, against the sky's own level."""
    import cv2
    ls = cv2.GaussianBlur(out_l, (0, 0), 8.0)
    sky_ls = valid & (lum <= np.percentile(lum[valid], 60))
    n8 = 1.4826 * float(np.median(np.abs(ls[sky_ls] - np.median(ls[sky_ls])))) or sigma
    snr8 = (ls - float(np.median(ls[sky_ls]))) / n8
    return snr8


def _smooth_faint_colour(out_c: np.ndarray, out_l: np.ndarray, chroma: np.ndarray, lum: np.ndarray,
                         valid: np.ndarray, sigma: float, colour_strength: float) -> np.ndarray:
    """Where the signal is weak, colour averaged over a wider area, so no coloured speckle remains
    in the faint parts; bright regions keep their sharp colour. Uses up out_c and chroma."""
    import cv2
    s_px = 4.0 + 6.0 * colour_strength
    # stars keep their own colour and take no part in the averaging, so they don't paint a
    # coloured glow onto the sky around them
    star, halo = _star_weights(out_l, sigma)
    # where the signal is faint, colour is the local average of the colour itself -- a plain
    # (linear) average, so the noise can't bias it: averaging colour *ratios* against a
    # brightness that is clipped at zero would tint the faint sky with the noisiest colour
    wt = (1.0 - halo) * valid + 1e-6
    del halo
    sm = _local_colour(out_c, wt, s_px)
    snr = cv2.GaussianBlur(out_l, (0, 0), 2.0) / sigma
    keep = np.clip((snr - 5.0) / 60.0, 0, 1)[..., None]       # 0 at SNR 5, 1 at SNR 65
    del snr
    out_c = _mix(out_c, sm, keep)
    del sm, keep
    # where there is nothing but sky (no detectable signal even averaged over ~16 px), its
    # colour is the sky's -- neutral after the background is removed -- so it is averaged over
    # a much larger area (~2% of the width): no large colour blotches in thin data
    big = max(20.0, 0.02 * out_l.shape[1])
    snr8 = _sky_snr8(out_l, lum, valid, sigma)
    sm2 = _local_colour(out_c, wt, big)
    del wt
    keep2 = np.clip((snr8 - 1.0) / 4.0, 0, 1)[..., None]       # pure sky (< 1 sigma): fully averaged
    del snr8
    out_c = _mix(out_c, sm2, keep2)
    del sm2, keep2
    return _mix(chroma, out_c, star)


def denoise_builtin(rgb: np.ndarray, valid: np.ndarray, strength: float, colour_strength: float,
                    scales: int = 5) -> dict:
    """Wavelet shrinkage: luminance gently, colour (chrominance) more, both scaled to the noise.

    Thresholds are k x the noise of each scale, k falling with scale; soft thresholding keeps
    real structure that stands above the noise (it is measured on the sky, so bright regions,
    whose signal dwarfs it, are hardly touched). Each step's working frames are let go as soon as
    it is done (#328): on a large sensor they add up to many frames. The picture is made evenly noisy for it
    (_noise_map), so the same thresholds are right in the middle and at the edges."""
    lum0 = rgb.mean(axis=2)
    uneven = _noise_map(np.ascontiguousarray(lum0, np.float32), valid) if strength > 0 or colour_strength > 0 else None
    if uneven is not None:
        rgb = rgb / uneven[..., None]
        lum0 = lum0 / uneven
    sigma = _pixel_noise(lum0, valid)
    rgb = _fill_pits(rgb, valid, np.ascontiguousarray(lum0, dtype=np.float32), sigma)
    del lum0
    lum = rgb.mean(axis=2)
    chroma = rgb - lum[..., None]
    del rgb
    clear = _ClearStars(np.ascontiguousarray(lum, np.float32), valid)
    out_l = _shrink_brightness(np.ascontiguousarray(lum, np.float32), valid, sigma, strength, scales, clear)
    clear.light = None                     # (each map let go once used: #328)
    out_c = _shrink_colour(chroma, valid, lum, colour_strength, scales, clear)
    del clear
    if colour_strength > 0:
        out_c = _smooth_faint_colour(out_c, out_l, chroma, lum, valid, sigma, colour_strength)
    del chroma, lum
    if uneven is not None:
        out_c *= uneven[..., None]
        out_l *= uneven
    if np.result_type(out_l, out_c) == out_c.dtype:
        out_c += out_l[..., None]
        return {"rgb": out_c.astype(np.float32, copy=False), "noise": sigma}
    return {"rgb": (out_l[..., None] + out_c).astype(np.float32), "noise": sigma}


def _smoothstep(t: np.ndarray, a: float, b: float) -> np.ndarray:
    u = np.clip((t - a) / (b - a), 0, 1)
    return (u * u * (3 - 2 * u)).astype(np.float32)


def _starless_large(ch: np.ndarray, valid: np.ndarray, f: int = 4, size: int = 11) -> np.ndarray:
    """Large-scale brightness without stars: a median over ~f x size px (on a 1/f copy), smoothed."""
    import cv2
    from scipy import ndimage as ndi
    h, w = ch.shape
    small = cv2.resize(np.ascontiguousarray(np.where(valid, ch, 0), np.float32), (max(1, w // f), max(1, h // f)),
                       interpolation=cv2.INTER_AREA)
    small = ndi.median_filter(small, size=size, mode="reflect")
    small = cv2.GaussianBlur(small, (0, 0), 2.0)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)


def _real_small_things(R: np.ndarray, B: np.ndarray, valid: np.ndarray, before: np.ndarray, n1: float) -> np.ndarray:
    """R without the bumps that are only noise (#968). Noise reduction leaves the noise's own extremes, which stand
    far above the noise that is left; so each bump over 3 of its levels is looked up in the picture before noise
    reduction (`before`), averaged over a star's core: it is real when it holds a pixel over STAR_SURE times the
    noise there."""
    import cv2
    s = cv2.GaussianBlur(before, (0, 0), 1.3) - B
    sky = s[valid & (B <= np.percentile(B[valid], 60))]
    lo, mid = np.percentile(sky, [15.87, 50])
    sure = (s > mid + STAR_SURE * max(float(mid - lo), 1e-12)) & valid
    del s, sky
    bump = (R > 3.0 * n1) & valid
    n, lab = cv2.connectedComponents(bump.astype(np.uint8), connectivity=8)
    real = np.zeros(n, bool)
    real[lab[sure & bump]] = True
    real[0] = False
    return np.where(bump & ~real[lab], 0, R)


def clean_background(rgb: np.ndarray, valid: np.ndarray, noise: float, fs: dict,
                     before: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, dict]:
    """A clean, dark sky without touching what is really there (finish.background_smoothing).

    Where the picture holds only sky -- no nebula or galaxy above the sky's noise, even averaged
    over ~8 px, and no star -- brightness and colour are replaced by their local average over
    ~sky_smoothing_px (averaged over sky only, so no light spreads in from the nebula or the stars),
    plus finish.sky_grain of the original texture so the sky doesn't look painted. The blotches
    left after noise reduction (4-60 px across) and the dark specks (noise lows that a stretch
    would turn into black dots) go with it. Nebula, galaxy and stars are left as they are; faint
    signal fades from one to the other between 2 and 6 noise levels. before: the brightness before noise
    reduction, which tells a faint star from a bright extreme of the noise (without it, both count as stars).

    Returns (picture, signal map 0..1: 1 = left as it was, info)."""
    strength = float(fs.get("background_smoothing", 1.0) or 0.0)
    if strength <= 0 or valid.sum() < 1000:
        return rgb, np.ones(valid.shape, np.float32), {"applied": False}
    # as in denoise_builtin: all of it on an evenly noisy picture
    uneven = None if before is None else _noise_map(before, valid)
    if uneven is None:
        return _clean_even(rgb, valid, noise, fs, before, strength)
    even = rgb / uneven[..., None]
    level = _stars.robust_noise(np.where(valid, even.mean(axis=2), np.nan))
    out, g, info = _clean_even(even, valid, level, fs, before / uneven, strength)
    del even
    out *= uneven[..., None]
    return out, g, info


def _clean_even(rgb: np.ndarray, valid: np.ndarray, noise: float, fs: dict, before: np.ndarray | None,
                strength: float) -> tuple[np.ndarray, np.ndarray, dict]:
    """clean_background's work, on a picture whose noise is even."""
    import cv2
    L = np.ascontiguousarray(rgb.mean(axis=2), np.float32)
    B = _starless_large(L, valid)
    R = L - B
    n1 = max(noise, 1e-12)
    if before is not None:
        R = _real_small_things(R, B, valid, before, n1)
    # stars and other small things clearly above their surroundings (with their glow)
    k = _smoothstep(R / n1, 3.0, 7.0)
    del R                                   # (each map let go once used: #328)
    k = np.clip(np.maximum(k, 1.5 * cv2.GaussianBlur(k, (0, 0), 2.0)), 0, 1)
    k = np.maximum(k, cv2.dilate(k, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))) * 0.8)
    # faint extended signal: brightness without stars, averaged over ~8 px, against the sky's noise there
    starless = np.where(k > 0.15, B, L).astype(np.float32)
    Ls = cv2.GaussianBlur(starless, (0, 0), 8.0)
    del starless
    skyreg = valid & (B <= np.percentile(B[valid], 40))
    s0 = float(np.median(Ls[skyreg]))
    d = (Ls - B)[skyreg]
    n8 = max(1.4826 * float(np.median(np.abs(d - np.median(d)))), 1e-3 * n1)
    if before is not None:
        # noise reduction leaves less of it at this scale than at larger ones, which it hardly touches: what an
        # 8 px average can be by chance is measured on the picture as it was
        d = (cv2.GaussianBlur(np.where(k > 0.15, B, before).astype(np.float32), (0, 0), 8.0) - B)[skyreg]
        n8 = max(n8, 1.4826 * float(np.median(np.abs(d - np.median(d)))))
    w = _smoothstep((np.maximum(Ls, B) - s0) / n8, 2.0, 6.0)
    del Ls, B
    g = np.maximum(w, k)
    del w
    g[~valid] = 1.0
    out = rgb.copy()
    # dark specks in the sky: filled from their surroundings
    around = cv2.medianBlur(L, 5)
    pit = (L < around - 3.5 * n1) & (g < 0.5) & valid
    n_pits = int(cv2.connectedComponents(pit.astype(np.uint8))[0]) - 1 if pit.any() else 0
    pit = cv2.dilate(pit.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) & valid & (g < 0.5)
    del around, L
    if pit.any():
        for c in range(3):
            ch = np.ascontiguousarray(out[..., c], np.float32)
            fill = cv2.medianBlur(cv2.medianBlur(ch, 5), 5)
            ch[pit] = fill[pit]
            out[..., c] = ch
    # the sky's local average, over sky only
    sig = float(fs.get("sky_smoothing_px", 12.0)) * min(strength, 2.0)
    wt = ((1.0 - g) * valid).astype(np.float32) + 1e-6
    den = cv2.GaussianBlur(wt, (0, 0), sig)
    grain = float(np.clip(fs.get("sky_grain", 0.25), 0.0, 1.0))
    keep = g[..., None] + (1 - g[..., None]) * grain
    for c in range(3):
        ch = np.ascontiguousarray(out[..., c], np.float32)
        avg = cv2.GaussianBlur(ch * wt, (0, 0), sig) / den
        out[..., c] = avg + (ch - avg) * keep[..., 0]
    del keep, wt, den, ch, avg
    # small stars keep red and blue edges from demosaicing and registration (too faint to be
    # repainted one colour): their colour is averaged over ~2 px, so each is one colour
    if fs.get("star_fringes", True):
        Lo = out.mean(axis=2)
        ks = k[..., None]
        for c in range(3):
            ch = np.ascontiguousarray(out[..., c] - Lo, np.float32)
            out[..., c] = Lo + ks[..., 0] * cv2.GaussianBlur(ch, (0, 0), 1.5) + (1 - ks[..., 0]) * ch
    out[~valid] = 0
    after = _stars.robust_noise(np.where(skyreg, out.mean(axis=2), np.nan))
    info = {"applied": True, "smoothing_px": round(sig, 1), "grain": grain, "specks_filled": n_pits,
            "sky_fraction": round(float((g[valid] < 0.5).mean()), 3), "sky_noise_before": float(n1),
            "sky_noise_after": float(after)}
    return out.astype(np.float32, copy=False), g, info


# --------------------------------------------------------------------------- stretches

def _solve_asinh(x0: float, target: float) -> float:
    """Softening a such that asinh(a x0) / asinh(a) = target (sky lands at target)."""
    if x0 <= 0:
        return 1000.0
    lo, hi = -5.0, 25.0
    for _ in range(80):
        mid = (lo + hi) / 2
        a = math.exp(mid)
        y = math.asinh(a * x0) / math.asinh(a)
        lo, hi = (lo, mid) if y > target else (mid, hi)      # y grows with a
    return math.exp((lo + hi) / 2)


def colour_stretch(rgb: np.ndarray, lum_new: np.ndarray, lum_old: np.ndarray, saturation,
                   keep_colour: np.ndarray | None = None) -> np.ndarray:
    """New brightness, same colour ratios; channels that would exceed 1 are scaled down together.

    saturation: a number, or a per-pixel map. keep_colour (0..1 per pixel): where stars were
    given their true colour, they keep it in the highlights instead of fading to white."""
    ratio = rgb / np.maximum(lum_old, 1e-12)[..., None]
    # highlights fade to white (as on film or a sensor): otherwise a strongly coloured star halo
    # whose top channel would pass 1 is scaled down and looks darker than the white core
    t = np.clip((lum_new - 0.6) / 0.4, 0, 1)[..., None] ** 2
    if keep_colour is not None:
        t = t * (1 - keep_colour[..., None])
    if isinstance(saturation, np.ndarray) and saturation.ndim == 2:
        saturation = saturation[..., None]
    # each step in the one frame's memory where that gives the same numbers (#328): on a large
    # sensor each product would be another frame
    out = _scale(_affine(ratio, 1 - t, t), lum_new[..., None])
    del ratio, t
    mean = out.mean(axis=2, keepdims=True)
    out = _affine(_affine(out, 1, -mean), saturation, mean)
    mx = out.max(axis=2, keepdims=True)
    if out.dtype.kind == "f" and np.result_type(out, mx) == out.dtype:
        np.divide(out, np.maximum(mx, 1e-12), out=out, where=mx > 1)
        return np.clip(out, 0, 1, out=out).astype(np.float32, copy=False)
    out = np.where(mx > 1, out / np.maximum(mx, 1e-12), out)
    return np.clip(out, 0, 1).astype(np.float32)


def _same_in_place(a: np.ndarray, *others) -> bool:
    """Whether a op b can be written into a and give the very numbers a op b would."""
    return (isinstance(a, np.ndarray) and a.dtype.kind == "f"
            and np.broadcast_shapes(a.shape, *[np.shape(o) for o in others]) == a.shape
            and np.result_type(a, *others) == a.dtype)


def _scale(a: np.ndarray, m) -> np.ndarray:
    """a * m (a is used up)."""
    if _same_in_place(a, m):
        a *= m
        return a
    return a * m


def _affine(a: np.ndarray, m, c) -> np.ndarray:
    """a * m + c (a is used up)."""
    if _same_in_place(a, m, c):
        if not (isinstance(m, (int, float)) and m == 1):
            a *= m
        a += c
        return a
    return a * m + c


def darken_sky(y: np.ndarray, s_from: float, s_to: float) -> np.ndarray:
    """A smooth, monotonic curve on a stretched brightness (0..1) that moves the sky from s_from
    to s_to: below the sky everything scales down with it; just above the sky the curve keeps
    about the stretch's own slope, so faint nebulosity keeps its brightness difference from the
    sky (and gains contrast against the now darker sky), then rejoins the stretch (90 % at 2.5x
    the sky, unchanged at 1). For a sky above 0.2 that point rises more slowly: at 2.5x the sky it took more and more of
    the faint parts down with the sky, so that a stronger stretch showed them darker (#1578)."""
    if s_to >= s_from or s_from <= 0:
        return y
    from scipy.interpolate import PchipInterpolator
    k = 2.5 * s_from if s_from <= 0.2 else 0.5 + 0.5 * (s_from - 0.2)
    xs = [0.0, 0.5 * s_from, s_from, k, 1.0]
    ys = [0.0, 0.5 * s_to * 0.8, s_to, k - 0.1 * k * (1 - s_to / s_from), 1.0]
    grid = np.linspace(0, 1, 4097)
    lut = PchipInterpolator(xs, ys)(grid)
    return np.interp(np.clip(y, 0, 1), grid, lut).astype(np.float32)


def stretch_natural(rgb: np.ndarray, valid: np.ndarray, noise: float, fs: dict, white_pct: float = 99.995,
                    lum: np.ndarray | None = None, star_share: np.ndarray | None = None,
                    levels: np.ndarray | None = None, tone=None) -> tuple[np.ndarray, dict]:
    """Colour-preserving asinh stretch with auto-stretch statistics: the black point
    shadows_mad MADs below the median brightness, the median at sky_level (as Siril's and
    PixInsight's auto-stretch do, but with an asinh curve, which keeps colours)."""
    L, med, mad, black, white, x, x0 = _stretch_stats(rgb, valid, noise, fs, white_pct, lum, levels)
    # a soft toe instead of a hard clip at the black point: the darkest noise fades to near
    # black instead of becoming pure black specks
    toe = 0.35 * x0
    x = np.where(x > toe, x, toe * np.exp(np.clip(x / toe - 1.0, -30, 0)))
    # the stretch itself puts the sky at stretch_level (bright enough to lift faint nebulosity); a
    # curve then takes the sky down to sky_level while what stands above it keeps (and gains)
    # its contrast -- a dark sky without dimming the faint parts. The clean sky (clean_background)
    # is what lets the curve be this steep just above the sky.
    s_str = float(fs.get("stretch_level") or fs["sky_level"])
    a = _solve_asinh(x0, s_str)
    y = np.arcsinh(a * x) / math.asinh(a)
    del x
    y = darken_sky(y, s_str, float(fs["sky_level"]))
    y = y if tone is None else tone(y)
    out = _colour_after(rgb, L, black, mad, noise, y, fs, star_share)
    return out, {"black": black, "white": white, "median": med, "mad": mad, "asinh": a,
                 "stretch_level": s_str, "sky_level": float(fs["sky_level"])}


def some_levels(lum: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """The brightness of up to 4 million valid pixels, evenly spread: what a stretch's statistics are taken from."""
    return lum[valid][::max(1, int(valid.sum()) // 2_000_000)]


DARKEST_PCT = 5.0       # a nebula fills the frame: the sky is nearest in this much of the picture


def level_stats(v: np.ndarray, white_pct: float, filled: bool = False) -> tuple[float, float, float]:
    """A stretch's statistics of some_levels(): (the sky's brightness, its spread as a standard deviation, the white_pct
    percentile). The sky's are the median and the MAD.

    filled: a nebula covers the whole frame, so the median is nebula too, and with that at the sky's place half the
    picture was drawn as dark as sky (#1733). The sky is then taken halfway between the median and the darkest parts
    (DARKEST_PCT), and half the spread. Halfway, because from the darkest parts alone the stretch is several times as
    strong: the faint nebula comes out grey, and its noise shows."""
    med = float(np.median(v))
    mad, white = 1.4826 * float(np.median(np.abs(v - med))), float(np.percentile(v, white_pct))
    return ((med + float(np.percentile(v, DARKEST_PCT))) / 2, mad / 2, white) if filled else (med, mad, white)


def _stretch_stats(rgb, valid, noise, fs, white_pct, lum, levels=None):
    """The statistics every stretch starts from: (brightness, its median and MAD over the valid pixels (or what
    level_stats takes for them under a nebula that fills the frame: fs["_filled"]), the black
    point shadows_mad MADs below the median, the white point at white_pct, the brightness scaled to 0..1 between
    them, and the sky's place on that scale). levels: the some_levels() of the full-size picture, for a smaller copy
    of it, whose own noise and star peaks are lower, or an object that keeps their statistics (again.Levels)."""
    L = rgb.mean(axis=2) if lum is None else lum
    if hasattr(levels, "stats"):
        med, mad, white = levels.stats(white_pct, bool(fs.get("_filled")))
    else:
        med, mad, white = level_stats(some_levels(L, valid) if levels is None else levels, white_pct, bool(fs.get("_filled")))
    black = med - fs["shadows_mad"] * max(mad, noise)
    x = (L - black) / max(white - black, 1e-12)
    x0 = (med - black) / max(white - black, 1e-12)
    return L, med, mad, black, white, x, x0


def _colour_after(rgb, L, black, mad, noise, y, fs, star_share):
    """The stretched brightness y given the stack's colours, with finish.saturation (the natural and GHS
    stretches)."""
    # colour as each channel's departure from the brightness, relative to the brightness above
    # the black point -- but never relative to less than a few noise levels: near the black
    # point that ratio would swing wildly with the noise, and clipping its negative half would
    # tint the sky with the noisiest colour (red, after the camera matrix)
    lp = np.clip(L - black, 0, None)
    d = np.maximum(lp, 3.0 * max(mad, noise))
    base = _affine(rgb - L[..., None], (lp / d)[..., None], lp[..., None])
    del d
    sat = fs["saturation"]
    keep = None
    if star_share is not None:
        # recoloured stars get no saturation boost (finish.star_saturation, 1 = their colour as painted), and
        # their cores still fade towards white in the highlights, half as fast as the rest: a star whose
        # colour were kept all the way up would end as a flat disc of one clipped channel
        ss = float(fs.get("star_saturation", 1.0))
        sat = (sat * (1 - star_share) + ss * star_share).astype(np.float32)
        keep = 0.5 * star_share
    return colour_stretch(base, np.clip(y, 0, 1), np.maximum(lp, 1e-12), sat, keep_colour=keep)


def stretch_arcsinh(rgb: np.ndarray, valid: np.ndarray, noise: float, fs: dict, white_pct: float = 99.995,
                    lum: np.ndarray | None = None, star_share: np.ndarray | None = None,
                    levels: np.ndarray | None = None, tone=None) -> tuple[np.ndarray, dict]:
    """finish.stretch_method "arcsinh" (#206): the colour-preserving arcsinh stretch, as Siril's asinh: each pixel
    above the black point scaled by asinh(beta x) / (x asinh(beta)) of its brightness x, so the colours keep their
    ratios all the way up (no saturation change, no fading to white; a pixel whose top colour would pass 1 is
    scaled down whole). The black and white points as natural's; beta puts the sky at sky_level."""
    L, med, mad, black, white, x, x0 = _stretch_stats(rgb, valid, noise, fs, white_pct, lum, levels)
    x = np.clip(x, 0, None)
    beta = _solve_asinh(x0, float(fs["sky_level"]))
    y = np.arcsinh(beta * x) / math.asinh(beta)
    y = y if tone is None else tone(y)
    with np.errstate(invalid="ignore", divide="ignore"):
        gain = np.where(x > 0, y / np.maximum(x, 1e-12), 0.0) / max(white - black, 1e-12)
    out = np.clip(rgb - black, 0, None) * gain[..., None]
    del gain, x, y
    mx = out.max(axis=2, keepdims=True)
    out = np.where(mx > 1, out / np.maximum(mx, 1e-12), out)
    return np.clip(out, 0, 1).astype(np.float32), {"method": "arcsinh", "black": black, "white": white,
                                                    "median": med, "mad": mad, "beta": beta,
                                                    "sky_level": float(fs["sky_level"])}


def ghs_base(u, d: float, b: float):
    """The generalised hyperbolic stretch's curve from its symmetry point (Payne and Cranfield's GHS), u >= 0 away
    from it: rising with slope d at u = 0, exponential for b = 0, harmonic for b = 1, more hyperbolic (the contrast
    more at the symmetry point) above, logarithmic for b = -1, and between log and a square root below. Returns
    (the curve, its slope)."""
    u = np.asarray(u, np.float64)
    if b == 0:
        e = np.exp(-d * u)
        return 1 - e, d * e
    if b > 0:
        q = 1 + b * d * u
        return 1 - q ** (-1 / b), d * q ** (-(1 + b) / b)
    q = 1 - b * d * u
    if b == -1:
        return np.log(q), d / q
    return (1 - q ** ((b + 1) / b)) / (b + 1), d * q ** (1 / b)


def ghs_curve(x, d: float, b: float, sp: float, lp: float = 0.0, hp: float = 1.0):
    """GHS on x (0..1): the base curve rising from the symmetry point sp, mirrored below it, straight lines with the
    curve's own slope below lp (shadows kept) and above hp (highlights kept), scaled so 0 stays 0 and 1 stays 1."""
    x = np.asarray(x, np.float64)
    if d <= 1e-9:
        return x.copy()

    def raw(t):
        f, g = ghs_base(np.abs(t - sp), d, b)
        return np.where(t >= sp, f, -f), g

    r_lp, g_lp = raw(np.float64(lp))
    r_hp, g_hp = raw(np.float64(hp))

    def piece(t):
        r, _ = raw(np.clip(t, lp, hp))
        return np.where(t < lp, r_lp + g_lp * (t - lp), np.where(t > hp, r_hp + g_hp * (t - hp), r))
    r0, r1 = piece(np.float64(0.0)), piece(np.float64(1.0))
    return (piece(x) - r0) / max(float(r1 - r0), 1e-300)


def _solve_ghs(sp: float, target: float, b: float, lp: float, hp: float) -> float:
    """GHS's stretch factor D that puts the symmetry point (the sky) at target; 0 when it is there already."""
    if sp >= target or sp <= 0:
        return 0.0
    lo, hi = 0.0, 16.0                                   # ln(D + 1), as Siril's slider
    for _ in range(80):
        mid = (lo + hi) / 2
        y = float(ghs_curve(sp, math.expm1(mid), b, sp, lp, hp))
        lo, hi = (mid, hi) if y < target else (lo, mid)
    return math.expm1((lo + hi) / 2)


def stretch_ghs(rgb: np.ndarray, valid: np.ndarray, noise: float, fs: dict, white_pct: float = 99.995,
                lum: np.ndarray | None = None, star_share: np.ndarray | None = None,
                levels: np.ndarray | None = None, tone=None) -> tuple[np.ndarray, dict]:
    """finish.stretch_method "ghs" (#206): the generalised hyperbolic stretch on the brightness, its symmetry point
    at the sky, its stretch factor D putting the sky at sky_level, b, lp and hp from finish.ghs_b, ghs_lp and
    ghs_hp; the colours as natural's (finish.saturation). The black and white points as natural's."""
    L, med, mad, black, white, x, x0 = _stretch_stats(rgb, valid, noise, fs, white_pct, lum, levels)
    b = float(fs.get("ghs_b", 2.0))
    lp = min(max(float(fs.get("ghs_lp", 0.0)), 0.0), x0)
    hp = max(min(float(fs.get("ghs_hp", 1.0)), 1.0), x0)
    d = _solve_ghs(x0, float(fs["sky_level"]), b, lp, hp)
    y = ghs_curve(np.clip(x, 0, 1), d, b, x0, lp, hp).astype(np.float32)
    y = y if tone is None else tone(y)
    del x
    out = _colour_after(rgb, L, black, mad, noise, y, fs, star_share)
    return out, {"method": "ghs", "black": black, "white": white, "median": med, "mad": mad, "D": d, "b": b,
                 "SP": x0, "LP": lp, "HP": hp, "sky_level": float(fs["sky_level"])}


STRETCH_METHODS = {"natural": stretch_natural, "ghs": stretch_ghs, "arcsinh": stretch_arcsinh}


def stretch(rgb: np.ndarray, valid: np.ndarray, noise: float, fs: dict, white_pct: float = 99.995,
            lum: np.ndarray | None = None, star_share: np.ndarray | None = None,
            levels: np.ndarray | None = None, tone=None) -> tuple[np.ndarray, dict]:
    """The stretch finish.stretch_method names (natural, the default; ghs; arcsinh), with finish.stretch's
    strength. tone: a function that changes the stretched brightness (0..1) before the colours go onto it, so that what
    it darkens has its colour back."""
    fn = STRETCH_METHODS[fs.get("stretch_method") or "natural"]
    return fn(rgb, valid, noise, fs, white_pct=white_pct, lum=lum, star_share=star_share, levels=levels, tone=tone)


def hdr_compress(rgb: np.ndarray, valid: np.ndarray, noise: float, fs: dict, px: float = 1.0) -> tuple[np.ndarray, dict]:
    """Compress large-scale brightness in log space (multi-scale HDR), keeping local detail.

    log L is split into a smooth base (Gaussian, hdr_scale of the image width) and detail;
    where the base is above its 90th percentile, it is reduced by hdr_strength (0..1), so the
    bright core comes down toward the rest while every filament inside it stays. px: the picture's size against the
    full one (0.5 for half)."""
    import cv2
    L = np.clip(rgb.mean(axis=2), 0, None)
    eps = max(noise, 1e-9) * 3
    ll = np.log(L + eps)
    sigma = max(4.0 * px, fs["hdr_scale"] * rgb.shape[1])
    base = cv2.GaussianBlur(ll.astype(np.float32), (0, 0), sigma)
    knee = float(np.percentile(base[valid], 90))
    over = np.maximum(base - knee, 0)
    ll2 = ll - fs["hdr_strength"] * over
    L2 = np.exp(ll2) - eps
    gain = np.where(L > 0, np.clip(L2, 0, None) / np.maximum(L, 1e-12), 1.0)
    del L, ll, ll2, L2, base
    return (rgb * gain[..., None]).astype(np.float32, copy=False), {"knee_log": knee, "sigma_px": sigma,
                                                         "compression_stops_max": float(over.max() * fs["hdr_strength"] / math.log(2))}


HDR_FROM = 0.25          # hdr_midtones: where the finished picture's smooth brightness is below this, nothing changes


def midtones(m, x):
    """The midtones transfer function: 0 stays 0, 1 stays 1, and x = m becomes 0.5; m above 0.5 darkens."""
    return (m - 1) * x / ((2 * m - 1) * x - m)


def hdr_midtones(y: np.ndarray, valid: np.ndarray, fs: dict, stars: dict | None = None,
                 px: float = 1.0) -> tuple[np.ndarray, dict]:
    """Bring bright cores down in a stretched brightness (0..1), keeping the detail inside them: the method of the Night
    Photons HDR guide, in code of AstroProc's own.

    A map of the picture's smooth brightness (its stars out, then the median over about twice hdr_scale of the width)
    says how bright the surroundings of each pixel are. Where that is above HDR_FROM, the pixel goes through a
    midtones curve that darkens the more the brighter the map is there, up to a midtones value of 0.5 + hdr_strength / 2.
    The curve is steep near white, so what differs little in a bright core then differs more. It is for stretch's tone,
    so the colours go on afterwards. stars: measure_stars()'s, in y's pixels. px: y's size against the full picture's
    (0.5 for half)."""
    import cv2

    from .starcolour import star_mask
    L = np.clip(y, 0, 1).astype(np.float32)
    h, w = L.shape
    size = max(4.0 * px, fs["hdr_scale"] * w)
    f = max(1, int(size / 12))                              # the map holds nothing small: made at a smaller size
    keep = valid.astype(np.float32)
    if stars and stars.get("n"):
        keep *= star_mask(L.shape, stars) < 0.02
    part = cv2.resize(L * keep, (max(1, w // f), max(1, h // f)), interpolation=cv2.INTER_AREA)
    share = cv2.resize(keep, (part.shape[1], part.shape[0]), interpolation=cv2.INTER_AREA)
    # a star's place, and what lies outside the picture, take the brightness around them
    near = max(1.0, size / f / 4)
    around = cv2.GaussianBlur(part, (0, 0), near) / np.maximum(cv2.GaussianBlur(share, (0, 0), near), 1e-3)
    small = np.where(share > 0.5, part / np.maximum(share, 1e-3), around)
    m = cv2.medianBlur((np.clip(small, 0, 1) * 255 + 0.5).astype(np.uint8), 2 * max(1, round(size / f)) + 1)
    m = cv2.GaussianBlur(m.astype(np.float32) / 255, (0, 0), size / f / 3)
    m = cv2.resize(np.clip((m - HDR_FROM) / (1 - HDR_FROM), 0, 1), (w, h), interpolation=cv2.INTER_LINEAR)
    out = midtones(0.5 + 0.5 * min(float(fs["hdr_strength"]), 0.98) * m, L).astype(np.float32)
    return out, {"hdr_method": "midtones", "map_px": size, "map_max": float(m[valid].max()) if valid.any() else 0.0}


HDR_METHODS = ("log", "midtones")


def local_contrast(img01: np.ndarray, valid: np.ndarray, amount: float, sigma: float, colour=colour_stretch) -> np.ndarray:
    """Unsharp mask on brightness at a medium scale, faded out in the dark sky (no noise boost). colour: what gives the
    new brightness its colours, colour_stretch or the same in strips (again.Again)."""
    import cv2
    L = img01.mean(axis=2)
    blur = cv2.GaussianBlur(L, (0, 0), sigma)
    sky = float(np.median(L[valid]))
    fade = np.clip((blur - sky * 1.3) / max(sky * 2, 1e-3), 0, 1)
    L2 = np.clip(L + amount * fade * (L - blur), 0, 1)
    return colour(img01, L2, np.maximum(L, 1e-6), 1.0)


# --------------------------------------------------------------------------- driver

def _preview_small(img01: np.ndarray, width: int = 900) -> np.ndarray:
    f = max(1, img01.shape[1] // width)
    return _frames.block_mean(img01, f)


def _samples_image(lum01: np.ndarray, bg: dict, path: Path) -> str:
    """Stretched luminance with the sky cells drawn: green = used, red = rejected (object)."""
    from PIL import Image, ImageDraw
    f = max(1, lum01.shape[1] // 1200)
    small = _frames.block_mean(lum01, f)
    im = Image.fromarray(_dither.to_uint8(small)).convert("RGB")
    d = ImageDraw.Draw(im)
    ys, xs, keep = bg["cells"]
    c = bg.get("cell_px", 32) / f
    if keep is not None:
        for y, x, k in zip(ys / f, xs / f, keep, strict=True):
            col = (60, 220, 90) if k else (230, 70, 60)
            d.rectangle([x - c * 0.35, y - c * 0.35, x + c * 0.35, y + c * 0.35], outline=col, width=1)
    im.save(path, quality=90)
    return str(path)


# the easy choices: each sets the detailed settings below it unless those are given themselves
# the sky lands at sky_level: 0.07 is about 18 of 255 (a dark sky that still shows it isn't clipped)
# stretch_level: where the stretch would put the sky (how bright the faint parts come out);
# sky_level: where the sky ends up after darken_sky
STRETCH_PRESETS = {"gentle": {"sky_level": 0.05, "stretch_level": 0.11, "shadows_mad": 3.6},  # darker, quieter
                   "normal": {"sky_level": 0.07, "stretch_level": 0.15, "shadows_mad": 2.8},
                   "strong": {"sky_level": 0.09, "stretch_level": 0.20, "shadows_mad": 2.2}}  # brighter faint parts
NOISE_PRESETS = {"off": {"denoise": 0.0, "colour_denoise": 0.0},
                 "light": {"denoise": 0.6, "colour_denoise": 1.0},
                 "normal": {"denoise": 1.0, "colour_denoise": 1.5},
                 "strong": {"denoise": 1.7, "colour_denoise": 2.2}}


def resolve_options(fs: dict, warn=None) -> dict:
    """finish settings with the presets (finish.stretch, finish.noise_reduction) filled into
    the detailed settings they stand for; a detailed setting given explicitly wins."""
    out = dict(fs)
    for key, table, default in (("stretch", STRETCH_PRESETS, "normal"), ("noise_reduction", NOISE_PRESETS, "normal")):
        name = _pick(out, key, default, table, warn, f"using {default}")
        out[key] = name
        for k, v in table[name].items():
            if out.get(k) is None:
                out[k] = v
    from .starcolour import STAR_COLOURS, star_colour_mode
    sc = _pick(out, "star_colour", "true", STAR_COLOURS + ("eye",), warn, "using true", shown=STAR_COLOURS)
    out["star_colour"] = star_colour_mode(sc)
    try:
        out["star_colour_amount"] = max(0.0, float(out.get("star_colour_amount", 1.0)))
    except (TypeError, ValueError):
        out["star_colour_amount"] = 1.0
    from .deconv import STRENGTHS
    out["deconvolution"] = _pick(out, "deconvolution", "off", STRENGTHS, warn, "off")
    out["hdr_method"] = _pick(out, "hdr_method", "log", HDR_METHODS, warn, "using log")
    out["star_reduction"] = _star_reduction(out.get("star_reduction", "off"), warn)
    out["stretch_method"] = _pick(out, "stretch_method", "natural", tuple(STRETCH_METHODS), warn, "using natural")
    from .starlayers import mode_of as _layers_mode
    out["star_layers"] = _layers_mode(out.get("star_layers", "off"), warn)
    if "palette" in out:
        from .palettes import CHOICES as PALETTES
        names = {c.lower(): c for c in PALETTES}
        out["palette"] = names[_pick(out, "palette", "own", names, warn, "using own", shown=PALETTES)]
    if "apart" in out and out.get("apart_stretch") is None:
        out["apart_stretch"] = out["stretch_level"]
    from .skycolour import MODES
    out["sky_colour"] = _pick(out, "sky_colour", "compare", MODES, warn, "using compare")
    return out


def _star_reduction(value, warn=None) -> str | float:
    """finish.star_reduction: one of its names, or a number above 0 and at most 1; "off", with a warning, for anything else."""
    from .starcolour import STAR_REDUCTION, reduction_amount
    if str(value).lower() in STAR_REDUCTION:
        return str(value).lower()
    try:
        return reduction_amount(value) or "off"
    except (TypeError, ValueError):
        if warn:
            warn(f"finish.star_reduction '{value}' is not one of {', '.join(STAR_REDUCTION)} or a number from 0 to 1; off")
        return "off"


def _pick(out: dict, key: str, default: str, allowed, warn, fallback: str, shown=None) -> str:
    """finish.<key> lower-cased when it is one of `allowed`; otherwise `default`, with a warning
    that lists `shown` (or `allowed`) and ends with `fallback`."""
    value = str(out.get(key, default)).lower()
    if value in allowed:
        return value
    if warn:
        warn(f"unknown finish.{key} '{out.get(key)}' ({', '.join(shown or allowed)}): {fallback}")
    return default


def _crop_and_clean(fs, img, rep, src, valid0, weight):
    """Steps 1-1c: the crop, lateral chromatic aberration and banding."""
    # 1. crop
    rs, cs = _crop_slices(fs, rep, valid0, weight)
    img = np.ascontiguousarray(img[rs, cs])
    valid = valid0[rs, cs]
    crop = [rs.start or 0, rs.stop or valid0.shape[0], cs.start or 0, cs.stop or valid0.shape[1]]
    rep.info(f"{layout.result_of(src).name}: crop to {img.shape[1]} x {img.shape[0]} px "
             f"({100 * img.shape[0] * img.shape[1] / valid0.size:.0f}% of the frame)")
    sat_level = float(np.percentile(img[valid].max(axis=1), 99.999))
    sat = (img.max(axis=2) >= 0.995 * sat_level)

    # 1b. lateral chromatic aberration (colour fringes on stars)
    img, ca = _align_colours_step(fs, img, rep, sat, valid)
    # 1c. banding (rows or columns offset from each other; the Canon read-out pattern)
    img, band = _deband_step(fs, img, rep, valid)
    return band, ca, crop, cs, img, rs, sat, valid


def _crop_slices(fs, rep, valid0, weight):
    """The crop: to where enough frames overlap (auto), else the whole frame."""
    if fs["crop"] != "auto":
        return slice(None), slice(None)
    rs, cs = auto_crop(valid0, weight, fs["crop_min_depth"], fs["crop_margin"])
    if weight is None:
        rep.info("no weight map (integrated before v0.2): cropping to where data exists; "
                 "re-run from the integrate stage for a crop that also drops thinly covered edges")
    return rs, cs


def _align_colours_step(fs, img, rep, sat, valid):
    """Step 1b: colour fringes on stars corrected, when finish.align_colours is on."""
    ca = {"applied": False}
    if fs["align_colours"]:
        img, ca = align_colours(img, valid, sat)
        if ca["applied"]:
            parts = [f"{n} x{ca[n]['scale']:.5f}, {ca[n]['misalignment_px']:.2f} -> {ca[n]['after_px']:.2f} px"
                     for n in ("red", "blue") if n in ca]
            rep.info(f"colour fringes corrected (lateral chromatic aberration): {'; '.join(parts)}")
    return img, ca


def _deband_step(fs, img, rep, valid):
    """Step 1c: banding removed, when finish.deband is on."""
    band = {"rows": False, "columns": False}
    if fs["deband"]:
        img, band = deband(img, valid)
        if band["rows"] or band["columns"]:
            what = " and ".join(k for k in ("rows", "columns") if band[k])
            rep.info(f"banding removed ({what}: lines differ {band['strength']:.1f}x more than in other directions)")
    return img, band


def _background(fs, img, library, rep, valid, filling: dict | None = None):
    """Step 2: the background (gradient) model, subtracted. filling: the object that covers the whole picture
    (_filling)."""
    # 2. background
    engine = fs["engine"]
    gx = find_graxpert(fs, library) if engine in ("auto", "graxpert") else None
    if engine == "graxpert" and gx is None:
        rep.warning("finish.engine is 'graxpert' but GraXpert was not found (set finish.graxpert_path); "
                    "using the built-in methods")
    used = {"background": "built-in", "denoise": "built-in"}
    bg = background_builtin(img, valid, fs["background_degree"], fs["background_cells"],
                            colour_detail=bool(fs.get("background_colour_detail", True)), filled=filling is not None)
    model = bg["model"]
    if gx:
        rep.info(f"background extraction with GraXpert ({gx})")
        res = run_graxpert(gx, img, "background-extraction",
                           ["-correction", "Subtraction", "-smoothing", str(fs["graxpert_smoothing"])],
                           log=rep.warning)
        if res is not None:
            model = img - res
            used["background"] = "graxpert"
    x = img - model
    x[~valid] = 0
    if bg.get("colour_detail", {}).get("applied") and used["background"] == "built-in":
        rep.info("background: a tint along an edge or in a corner removed with the sky's colour "
                 f"(up to {bg['colour_detail']['peak']:.3g}, {bg['colour_detail']['peak'] / bg['colour_detail']['scatter']:.1f}x "
                 "the sky's colour scatter)")
    rep.info(f"background: {used['background']}"
             + (f", polynomial degree {bg['degree']} through {bg['kept']} of {bg['total']} sky cells"
                if used["background"] == "built-in" else ""))
    if filling and used["background"] == "built-in":
        bg["filled_by"] = filling
        rep.info(f"background: {filling['object']} covers the whole picture by its catalogued size, so no part is "
                 "plain sky: only a plane under the darkest parts was taken away (finish.background_filled)")
    return bg, gx, model, used, x


def _deconvolve(fs, rep, sat, valid, x):
    """Step 2a: deconvolution with the PSF of the stack's own stars (finish.deconvolution, off by default; #201),
    on the linear picture before colour and noise reduction."""
    from . import deconv
    n = deconv.iterations(fs)
    if n <= 0:
        return x, {"applied": False}
    noise = _stars.robust_noise(np.where(valid, x.mean(axis=2), np.nan))
    x, info = deconv.deconvolve(x, valid, noise, n, clipped=sat)
    if info.get("applied"):
        parts = " (a PSF for each part of the field: star sizes differ across it)" if info["field_varying"] else ""
        after = f"; stars {info['fwhm_after_px']:.2f} px after" if info.get("fwhm_after_px") else ""
        rep.info(f"deconvolution: PSF {info['psf_fwhm_px']:.2f} px FWHM from {info['stars']} stars{parts}, "
                 f"{n} iterations{after}")
    else:
        rep.warning(f"deconvolution skipped: {info.get('why', 'no PSF')}")
    return x, info


def _colour(balance_key, focal_hint, fs, library, object_name, out_dir, raw_for_colour, rep, sat, scale_hint,
            settings, valid, x, unsharpened=None, light=None):
    """Step 3: colour: the plate solve, photometric colour from Gaia (or the camera's), and a neutral sky.
    light: the gear setup's camera and filters (_light_path), for the colour matrix behind a filter (#1290).
    unsharpened: the picture from before deconvolution, when there was one. Its stars are the ones measured,
    so the colour balance is the same with deconvolution and without (#1199)."""
    # 3. colour
    cmode = _colour_mode(fs, rep)
    cam = _camera_matrix(cmode, raw_for_colour, rep, grey=bool(fs.get("_grey")))
    raw, raw_stars = x, x if unsharpened is None else unsharpened           # the camera's own colours
    del unsharpened
    x = apply_matrix(raw, cam["daylight_wb"], cam["matrix"])
    stars_in = x if raw_stars is raw else apply_matrix(raw_stars, cam["daylight_wb"], cam["matrix"])
    gains, n_st = (np.ones(3, np.float32), 0)
    balance = {"source": "none"}
    # 3a. plate solve (for photometric colour and the chart)
    wcs, solve_info = None, {"status": "not tried"}
    if cmode in ("auto", "photometric") or fs.get("chart", True):
        wcs, solve_info = _solve(stars_in, valid, settings, library, out_dir, object_name, scale_hint, rep, focal_hint)
    # 3b. photometric colour: star colours from Gaia
    photo = {"ok": False, "error": "not tried"}
    if cmode in ("auto", "photometric"):
        photo = _photometric(wcs, solve_info, raw_stars, cam, light, valid, sat, settings, library, out_dir)
        if photo["ok"]:
            gains, n_st, balance = _photometric_balance(photo, rep)
            # found before the colour matrix, so used before it (#1290)
            del x, stars_in, raw_stars
            x = apply_matrix(raw, np.asarray(cam["daylight_wb"], np.float32) * gains, photo.get("matrix", cam["matrix"]))
        else:
            (rep.warning if cmode == "photometric" else rep.info)(
                f"photometric colour not possible ({photo['error']}); star white balance instead")
    mode = fs["star_white_balance"]
    mode = "auto" if mode is True else ("none" if mode is False else str(mode))
    if photo["ok"]:
        mode = "none"                                   # the catalogue balance replaces the star balance
    del raw
    if not photo["ok"]:
        del raw_stars
        if mode != "none":
            gains, balance, n_st = _star_white_balance(mode, fs, stars_in, valid, sat, library, settings, balance_key,
                                                       object_name, rep)
        del stars_in
        x = x * gains
    # neutral sky: each colour's level on the darkest sky -> 0. Measured on a smoothed copy:
    # choosing the darkest pixels one by one would choose them partly by their noise, and the
    # colour matrix mixes channels (red = 4 x red - 1 x green ...), so each colour's level there
    # would be off by a different amount -- tinting the whole picture (red, for faint red light)
    sky = sky_levels(x, valid)
    x = x - sky.astype(np.float32)
    x[~valid] = 0
    rep.info(f"colour: matrix from {Path(cam['source']).name if cam.get('source') else 'none'}, "
             f"{'photometric' if photo['ok'] else 'star'} balance R x{gains[0]:.3f} B x{gains[2]:.3f} ({n_st} stars)")
    return balance, cam, gains, n_st, photo, sky, solve_info, wcs, x


def _palette_colour(palette, focal_hint, library, object_name, out_dir, rep, sat, scale_hint, settings, valid, x):
    """Step 3 for a narrowband palette, whose channels are single lines and no colours of a camera: each strengthened
    until its nebulosity shows (dualband.balanced), and a neutral sky. Returns what _colour does."""
    from . import dualband
    fs = settings["finish"]
    wcs, solve_info = None, {"status": "not tried"}
    if fs.get("chart", True) or str(fs.get("colour")).lower() in ("auto", "photometric"):
        wcs, solve_info = _solve(x, valid, settings, library, out_dir, object_name, scale_hint, rep, focal_hint)
    gains, info = dualband.balanced(x, valid, sat, palette)
    x = x * gains
    sky = sky_levels(x, valid)
    x = x - sky.astype(np.float32)
    x[~valid] = 0
    rep.info(f"colour: {palette} palette, its channels x{gains[0]:.3g}, x{gains[1]:.3g} and x{gains[2]:.3g}")
    cam = {"source": None, "daylight_wb": [1, 1, 1], "matrix": np.eye(3).tolist(), "note": f"{palette} palette"}
    return ({"source": "palette", **info}, cam, gains, info["stars"], {"ok": False, "error": "a narrowband palette"}, sky,
            solve_info, wcs, x)


def _palette_mix(palette: str | None, fs: dict, x: np.ndarray, valid: np.ndarray, rep) -> tuple[dict, object]:
    """finish.palette and the lines' strengths for a narrowband palette's picture: what a later change of them needs to
    know, and the function that mixes the lines (None: they stay as they are)."""
    if not palette:
        return {}, None
    from . import palettes as _palettes
    span = _palettes.ranges(x, valid, palette)
    kept = {"palette": palette, "ranges": span}
    if not _palettes.changed(fs):
        return kept, None
    if fs["palette"] not in _palettes.choices_for(palette) and fs["palette"] != palette:
        rep.warning(f"finish.palette '{fs['palette']}' needs a line that this {palette} picture doesn't have: left as it is")
    return kept, _palettes.Mix(palette, fs, span)


def _palette_stars(strengthened, wcs, fs: dict, cache: Path, rep):
    """What gives a palette's stars their natural colours (dualband.catalogue_stars): Gaia's, or white without them."""
    from . import dualband

    def recolour(x, valid, m):
        x, m, n, why = dualband.catalogue_stars(x, valid, m, strengthened, wcs, fs, cache)
        rep.info(f"palette's stars: {n} of {m['n']} in their colour from Gaia, the others white" if n else
                 f"palette's stars: white ({why})")
        return x, m
    return recolour


def _colour_mode(fs, rep) -> str:
    """finish.colour, with a warning and auto for an unknown one."""
    cmode = str(fs["colour"]).lower()
    if cmode not in ("auto", "photometric", "matrix", "none"):
        rep.warning(f"unknown finish.colour '{fs['colour']}' (auto, photometric, matrix, none): using auto")
        cmode = "auto"
    return cmode


def _camera_matrix(cmode: str, raw_for_colour, rep, grey: bool = False) -> dict:
    """The camera's daylight white balance and colour matrix (none: neutral), with its note or info logged. grey: a
    picture through one filter, which has no colour to find."""
    cam = camera_colour(raw_for_colour) if cmode != "none" else \
        {"source": None, "daylight_wb": [1, 1, 1], "matrix": np.eye(3).tolist(), "note": "colour: none"}
    if grey:
        cam["note"] = "one filter: grey"
    elif cam.get("note"):
        rep.warning(cam["note"])
    elif cam.get("info"):
        rep.info(cam["info"])
    return cam


def _photometric(wcs, solve_info, raw, cam, light, valid, sat, settings, library, out_dir) -> dict:
    """Photometric colour: the star colours matched to Gaia ({"ok": False, "error": ...} when that can't
    be done; never raises). raw: the picture in the camera's own colours."""
    if wcs is None:
        return {"ok": False, "error": f"no plate solve ({solve_info['message']})"}
    from . import photocolour as _pc
    try:
        return _pc.calibrate(raw * np.asarray(cam["daylight_wb"], np.float32), valid, sat, wcs, settings,
                             catalog_cache(library, settings, out_dir), star_photometry,
                             matrix=cam["matrix"] if cam.get("source") else None, light=light)
    except Exception as e:  # noqa: BLE001 - never lose the picture over the calibration
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def _photometric_balance(photo: dict, rep):
    """The gains, star count and balance record from a photometric calibration that worked, logged."""
    gains = np.asarray(photo["gains"], np.float32)
    n_st = photo["n"]
    balance = {"source": "photometric", "stars": photo["n"], "matched": photo["matched"],
               "catalog": photo.get("catalog"), "scatter": photo["scatter"],
               "colour_slope": photo["colour_slope"], "white_k": photo["white_k"]}
    rep.info(f"photometric colour: {photo['n']} stars matched to Gaia give R x{gains[0]:.3f} "
             f"B x{gains[2]:.3f} (a {photo['white_k']:.0f} K star is white)")
    f = photo.get("filter") or {}
    if f.get("used"):
        rep.info(f"filter: the colour matrix is adjusted for {' and '.join(f['filters'])}; the stars agree "
                 f"(their colours drift by {f['drift']:.2f}, by {f['drift_without']:.2f} without it)")
    elif f.get("filters"):
        rep.info(f"filter: the colour matrix isn't adjusted for {' and '.join(f['filters'])}: {f['why']}")
    return gains, n_st, balance


def _star_white_balance(mode, fs, x, valid, sat, library, settings, balance_key, object_name, rep):
    """The white balance from the image's stars, or the equipment's (from the colour book) when they are
    too few or unusual; the book learns from a usual field. Returns (gains, balance, stars used)."""
    own, n_st, n_dark = star_balance_ex(x, valid, sat)
    book, ref = _balance_reference(library, settings, balance_key, object_name)
    gains, balance = choose_balance(own, n_st, ref, mode, fs, dark_stars=n_dark)
    if book and balance_key:
        _teach_book(book, balance_key, object_name, balance, own, n_st, n_dark, fs)
    if balance.get("note"):
        rep.warning(balance["note"])
    elif n_st < 10 and balance["source"] != "equipment":
        rep.warning(f"only {n_st} usable stars for the white balance; daylight balance kept")
    return gains, balance, n_st


def _balance_reference(library, settings, balance_key, object_name):
    """The colour book (None without a library) and its reference balance for this equipment: the
    setup's, else the camera's (None when it has neither)."""
    book = ColourBook(library, settings) if library is not None else None
    ref = book.reference(balance_key, exclude=object_name) if (book and balance_key) else None
    if ref is None and book and balance_key:
        ref = book.camera_reference(balance_key, exclude=object_name)
    return book, ref


def _teach_book(book, balance_key, object_name, balance, own, n_st, n_dark, fs) -> None:
    """Record a usual field's own balance in the colour book; an unusual one (the equipment's balance was
    used) is taken out, so it never becomes the reference."""
    if balance["source"] == "image" and n_dark >= fs["balance_min_stars"]:
        book.record(balance_key, object_name, own, n_st, n_dark)
    elif balance["source"] == "equipment":
        book.remove(balance_key, object_name)        # an unusual field never becomes the reference


def _write_linear_fits(path: Path, x: np.ndarray, wcs, note: str) -> str:
    """A linear picture as a FITS file, placed on the sky when there is a plate solve."""
    hdr = {"PROGRAM": _program(), "NOTE": note}
    if wcs is not None:
        from .chart import wcs_header
        hdr.update(wcs_header(wcs))
    _render.write_fits(path, x, hdr)
    return str(path)


def _write_prepared(fs, out_dir: Path, x: np.ndarray, wcs) -> list[str]:
    """finish.linear_prepared: the picture as it goes into noise reduction, for finishing by hand (linearfiles)."""
    if not fs.get("linear_prepared", True):
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    return [_write_linear_fits(layout.to(out_dir, "finish/linear_prepared.fits"), x, wcs, "cropped, background removed, colour calibrated")]


def _reduce_noise(fs, gx, rep, sky, used, valid, x):
    """Step 4: noise reduction. Also returns the brightness as it was before, which tells stars from noise when the
    sky is cleaned, and the picture before at half size, for the stars' colours."""
    # 4. noise
    before = np.ascontiguousarray(x.mean(axis=2), np.float32)
    half = np.stack([_frames.block_mean(x[..., k], 2) for k in range(3)], axis=-1).astype(np.float32)
    nz = denoise_builtin(x, valid, 0.0, 0.0, 1)["noise"]      # measure only
    if fs["denoise"] > 0:
        d = None
        if gx:
            rep.info("noise reduction with GraXpert")
            shift = float(np.percentile(x[valid], 0.01))
            d = run_graxpert(gx, x - shift, "denoising", ["-strength", str(fs["graxpert_denoise_strength"])],
                             log=rep.warning)
            if d is not None:
                d = d + shift
                used["denoise"] = "graxpert"
        if d is None:
            d = denoise_builtin(x, valid, fs["denoise"], fs["colour_denoise"])["rgb"]
        x = d
        x[~valid] = 0
        # noise reduction can shift the faint sky's colour a little (it pulls each region's
        # colour toward that of its surroundings): set the darkest sky neutral again
        sky2 = sky_levels(x, valid)
        x = x - sky2
        x[~valid] = 0
        sky = sky + sky2
    return nz, sky, x, before, half


def _sky_clean(cs, fs, out_dir, rep, rs, sat, sky_agreement, valid, valid0, wcs, x, before):
    """Steps 4a-4a': large colour blotches in the faint sky, neutral clipped star cores, a clean sky for the
    pictures."""
    # 4a. large colour blotches in the faint sky (finish.sky_colour), on the calibrated colours
    # (after the white balance: a brightness blotch that is grey to the camera isn't grey after it)
    from . import skycolour as _sky
    agreement = None
    if sky_agreement is not None:
        import cv2
        k, _f = sky_agreement
        H, W = valid0.shape
        agreement = np.stack([cv2.resize(np.asarray(k[i], np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
                              for i in range(2)])[:, rs, cs]
    x, skyc = _sky.apply(x, valid, fs["sky_colour"], agreement)
    if skyc["mode"] != "keep":
        rep.info(f"sky colour: {skyc['mode']}; large-scale colour in the sky "
                 f"{skyc['large_colour_before']:.3g} -> {skyc['large_colour_after']:.3g} "
                 f"(over ~{skyc['scale_px']:.0f} px)")

    nz_after = _stars.robust_noise(np.where(valid, x.mean(axis=2), np.nan))

    # star cores that clipped in the camera have no real colour: make them neutral (soft edge)
    if sat.any():
        import cv2
        soft = cv2.GaussianBlur(cv2.dilate(sat.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(np.float32),
                                (0, 0), 1.5)[..., None]
        Lx = x.mean(axis=2, keepdims=True)
        x = (1 - soft) * x + soft * Lx

    out_dir.mkdir(parents=True, exist_ok=True)
    images = []
    _render.write_float(layout.to(out_dir, "finish/linear_calibrated_float32.tif"), x)
    images += [str(layout.at(out_dir, "finish/linear_calibrated_float32.tif")),
               _write_linear_fits(layout.to(out_dir, "finish/linear_calibrated.fits"), x, wcs, "background removed, colour calibrated")]

    # 4a'. a clean sky for the pictures (the linear files above keep it as it was)
    x, _, bgclean = clean_background(x, valid, nz_after, fs, before)
    if bgclean.get("applied"):
        rep.info(f"sky cleaned: {100 * bgclean['sky_fraction']:.0f}% of the picture is sky only; its noise "
                 f"{bgclean['sky_noise_before']:.3g} -> {bgclean['sky_noise_after']:.3g}, "
                 f"{bgclean['specks_filled']} dark specks filled")
    return bgclean, images, nz_after, skyc, x


def _star_noise(before: np.ndarray, valid: np.ndarray) -> float:
    """The noise to find the stars by when they get their colours: a quarter of what the brightness had before
    noise reduction (at half resolution), so it doesn't depend on how smooth the sky was made since."""
    half = _frames.block_mean(before, 2)
    v2 = _frames.block_mean(valid.astype(np.float32), 2) > 0.99
    return _stars.robust_noise(np.where(v2, half, np.nan)) / 4


def _star_colour(fs, out_dir, rep, sat, valid, x, star_noise, half, recolour=None, mix=None):
    """Step 4b: the stars measured once for their colour, and the variants to repaint. recolour: takes the measured
    stars and gives them their colours from elsewhere (_palette_stars). mix: gives a narrowband palette's lines other
    colours (palettes.mixed). Returns the picture before that too."""
    # 4b. star colour. Every look but "eye" uses finish.star_colour: "measured" (the camera's colours,
    # boosted with the rest by the saturation), "true" (each star's black-body colour, pale, as the
    # eye sees stars) or "white"; finish.star_colour_amount scales it (0 = white). The "eye" look
    # is always "true" at full amount. Stars are measured once and repainted once per variant.
    mode, amount = fs["star_colour"], fs["star_colour_amount"]
    variants = {}                                   # (mode, amount) -> (image, share, info)
    wanted = {("true", 1.0) if look == "eye" else (mode, amount) for look in fs["looks"]}
    # "measured" at amount 1 still repaints: each star one colour (its average), which also evens out
    # the red/blue fringes that demosaicing and registration leave on small stars
    need_stars = bool(wanted) or fs["star_reduction"] != "off" or fs["star_layers"] != "off"
    stars_m = None
    if need_stars:
        from .starcolour import measure_stars, recolour_stars
        stars_m = measure_stars(x, valid, sat, noise=star_noise or None, before=half)
        if recolour:
            x, stars_m = recolour(x, valid, stars_m)
    own, own_stars = x, stars_m
    if mix is not None:
        x, stars_m = mix(x), mix.stars(stars_m)
    eye_info = None
    for key in sorted(wanted):
        table = layout.to(out_dir, "finish/star_colours.csv") if key == ("true", 1.0) else None
        vx, vshare, vinfo, _ = recolour_stars(x, valid, sat, fs, key[0], key[1], table, measured=stars_m)
        vx[~valid] = 0
        variants[key] = (vx, vshare, vinfo)
        _report_star_colours(rep, fs, key, vinfo)
        if key == ("true", 1.0) or eye_info is None:
            eye_info = vinfo
    return amount, eye_info, mode, own_stars, variants, x, own


def _report_star_colours(rep, fs, key, vinfo) -> None:
    """Say how one star colour variant (mode, amount) came out."""
    if not vinfo.get("stars_recoloured"):
        rep.warning(f"star colours: {vinfo.get('note', 'no stars measured')}; stars keep their measured colour")
        return
    if vinfo.get("stars_past_the_limit"):
        rep.warning(f"star colours: only the brightest {vinfo['stars_detected']} stars were given their colour; about "
                    f"{vinfo['stars_past_the_limit']} fainter ones keep the camera's, with any colour fringes")
    what = {"true": "in their true colour (as the eye sees them)", "white": "white",
            "measured": "in their measured colour"}[key[0]]
    amt = f" x{key[1]:g}" if key[0] != "white" and key[1] != 1.0 else ""
    tk = vinfo.get("temperature_k")
    if tk and tk["p10"] == tk["p90"]:                        # one filter: the three colours are one picture
        rep.info(f"stars stay white: {vinfo['stars_recoloured']} stars, and no colour in this picture to measure")
        return
    rep.info(f"stars {what}{amt}: {vinfo['stars_recoloured']} stars"
             + (f", {tk['p10']}-{tk['p90']} K (a star made white taken as {fs['eye_reference_k']} K)"
                if key[0] == "true" and tk else ""))


def _looks(amount, fs, images, mode, nz_after, out_dir, rep, stars_m, valid, variants, x, starless=None):
    """Step 5: the looks (pictures) of each variant."""
    # 5. looks
    from .looks import LOOKS, draw, star_key
    looks = {}
    params = {}
    reduction = {"level": "off"}
    for look in fs["looks"]:
        if look not in LOOKS:
            rep.warning(f"unknown look '{look}' (natural, hdr, enhanced, eye)")
            continue
        key = star_key(look, fs)
        src_x, share, _ = variants.get(key, (x, None, None))
        y, p, reduction = draw(look, src_x, share, valid, nz_after, fs, stars_m, starless=starless)
        p["star_colour"] = key[0] if key in variants else "measured"
        p["star_colour_amount"] = key[1]
        looks[look] = y
        params[look] = p
        hist = _xmp.with_look(look)
        images.append(_render.write_jpeg(layout.to(out_dir, f"finish/{look}.jpg"), y, fs["jpeg_quality"], history=hist))
        if fs["tiff16"]:
            images.append(_render.write_tiff16(layout.to(out_dir, f"finish/{look}.tif"), y, history=hist))
    if reduction.get("level") != "off":
        rep.info(f"stars reduced ({reduction['level']}): {reduction['stars']} stars, erosion over "
                 f"{reduction['radius_px']} px")
    eye_share = variants.get(("true", 1.0), (None, None, None))[1]
    return eye_share, looks, params, reduction


def finish_one(src: Path, out_dir: Path, settings: dict, rep, raw_for_colour: str | None,
               weight: np.ndarray | None = None, library: Path | None = None,
               balance_key: str | None = None, object_name: str = "", scale_hint: float | None = None,
               sky_agreement: tuple[np.ndarray, int] | None = None, focal_hint: float | None = None,
               capture: tuple = (None, "", None), light: dict | None = None, palette: str | None = None) -> dict:
    """out_dir: the result folder, which gets finished, linear and details (astrocore.layout).

    sky_agreement: (keep maps for R-G and B-G at 1/f resolution, f) from the integration's
    maps.npz, for finish.sky_colour "compare". capture: when the frames were taken (fieldobjects.middle_of),
    for the asteroids and comets on the chart. light: the camera and filters it was taken with (_light_path).
    palette: the name of a narrowband palette (HOO, SHO) whose channels the picture holds (dualband.balanced)."""
    fs = resolve_options(settings["finish"], rep.warning)
    t0 = time.time()
    img = _render.read_float(src)
    valid0 = np.isfinite(img).all(axis=2) & (np.abs(img).sum(axis=2) > 0)
    img = np.nan_to_num(img)
    band, ca, crop, cs, img, rs, sat, valid = _crop_and_clean(fs, img, rep, src, valid0, weight)

    filling = _filling(object_name, valid.shape, scale_hint) if fs.get("background_filled", True) else None
    bg, gx, model, used, x = _background(fs, img, library, rep, valid, filling)
    fs["_filled"] = "filled_by" in bg                       # the stretches then look for the sky elsewhere (level_stats)
    unsharpened = x
    x, deconv_info = _deconvolve(fs, rep, sat, valid, x)
    if not deconv_info["applied"]:
        unsharpened = None
    raw = x if _dual_band(fs, light) else None              # the camera's own colours, for its two lines (#1306)

    (balance, cam, gains, n_st, photo, sky, solve_info, wcs, x) = _palette_colour(
            palette, focal_hint, library, object_name, out_dir, rep, sat, scale_hint, settings, valid, x) if palette else \
        _colour(balance_key, focal_hint, fs, library, object_name, out_dir, raw_for_colour, rep, sat, scale_hint,
                settings, valid, x, unsharpened, light)
    del unsharpened

    prepared = _write_prepared(fs, out_dir, x, wcs)
    nz, sky, x, before, half = _reduce_noise(fs, gx, rep, sky, used, valid, x)
    bgclean, images, nz_after, skyc, x = _sky_clean(cs, fs, out_dir, rep, rs, sat, sky_agreement, valid, valid0,
                                                    wcs, x, before)
    images += prepared
    star_noise = _star_noise(before, valid)
    del before

    in_palette = palette and _palette_stars(balance["strengthened"], wcs, fs, catalog_cache(library, settings, out_dir), rep)
    kept_meta, mix = _palette_mix(palette, fs, x, valid, rep)
    amount, eye_info, mode, stars_m, variants, x, own = _star_colour(fs, out_dir, rep, sat, valid, x, star_noise, half,
                                                                     in_palette, mix)
    del half
    if fs["adjustable"]:
        from . import keep as _keep
        _keep.write(out_dir, {"clean": own}, valid, nz_after, stars_m,
                    {"finish": settings["finish"], "object": object_name, "filled": fs["_filled"], **kept_meta})

    starless, apart = _without_stars(fs, own, valid, stars_m, library, rep)
    if starless is not None and mix is not None:
        starless = mix(starless)
    del own
    eye_share, looks, params, reduction = _looks(amount, fs, images, mode, nz_after, out_dir, rep, stars_m, valid,
                                                 variants, x, starless)
    del starless
    layers = _star_layers(fs, looks, valid, stars_m, library, out_dir, rep, images)
    dual = _dual_channels(raw, valid, sat, light, stars_m, wcs, fs, out_dir, rep, images, library)
    del raw

    chart = _diagnostics(img, valid, model, bg, looks, wcs, photo, eye_share, fs, settings, object_name, out_dir,
                         rep, images, catalog_cache(library, settings, out_dir).parent / "sky_lists", capture)
    from . import diagnose as _diagnose
    dg = _diagnose.run(out_dir, x, looks, valid, fs, _program(), f"{object_name} {layout.result_of(src).name}".strip(), rep,
                       (bg.get("filled_by") or {}).get("object", ""))
    report = {
        "source": str(src), "crop": {"rows": crop[:2], "cols": crop[2:], "size": [img.shape[1], img.shape[0]]},
        "engine": used, "graxpert": gx,
        "background": _background_report(bg, model, valid),
        "colour": _colour_report(cam, gains, n_st, sky, balance, photo),
        "plate_solve": {**solve_info, **({"wcs": wcs.as_dict()} if wcs is not None else {})},
        "chart": {k: v for k, v in chart.items() if k != "path"} if chart else None,
        "deconvolution": deconv_info,
        "chromatic_aberration": ca,
        "banding": band,
        "star_colour": eye_info,
        "options": {k: fs[k] for k in presets.LOOK_KEYS},
        "star_reduction": reduction,
        "star_layers": layers,
        "apart": apart,
        "dual_band": dual,
        "sky_colour": skyc,
        "sky_cleanup": bgclean,
        "noise": {"before": nz, "after": nz_after, "reduction": nz / max(nz_after, 1e-12)},
        "looks": params, "diagnosis": _diagnose.summary(dg), "seconds": round(time.time() - t0, 1),
    }
    write_json(layout.to(out_dir, "finish/report.json"), report)
    rep.info(f"{layout.result_of(src).name}: {', '.join(looks)} in {out_dir / layout.FINISHED} ({report['seconds']:.0f} s)")
    return {"status": "ok", "out": str(out_dir / layout.FINISHED), "images": images, "engine": used,
            "noise_reduction": report["noise"]["reduction"], **(dg.get("outputs") or {})}


def _without_stars(fs: dict, x: np.ndarray, valid: np.ndarray, stars_m, library: Path | None, rep):
    """finish.apart: the linear picture without its stars, and the engine that took them out; (None, None) without it."""
    if not fs.get("apart"):
        return None, None
    from . import starlayers as _layers
    out, engine = _layers.without_stars(x, valid, stars_m, fs, library, rep.warning)
    rep.info(f"the nebula and the stars are stretched apart ({'StarNet' if engine == 'starnet' else 'classic method'})")
    return out, engine


def _dual_band(fs: dict, light: dict | None) -> bool:
    """Whether the stack was taken through a dual-band filter, as its gear setup says, and finish.dualband is on."""
    from . import dualband
    on = str(fs.get("dualband", "auto")).lower() not in ("off", "false", "none")
    return bool(on and light and "filters" in light and light["camera"].get("colour", True) is not False
                and dualband.lines_of(light["filters"]))


def _dual_channels(raw: np.ndarray | None, valid: np.ndarray, sat, light: dict | None, stars_m, wcs, fs: dict,
                   out_dir: Path, rep, images: list, library: Path | None = None) -> dict | None:
    """The two lines of a dual-band filter as files and a picture (dualband.make), when there is one."""
    if raw is None:
        return None
    from . import dualband
    try:
        made = dualband.make(raw, valid, sat, light, stars_m, wcs, fs, out_dir, rep, library)
    except Exception as e:  # noqa: BLE001 - the normal pictures are made: never lose them over this one
        rep.warning(f"the dual-band filter's lines weren't taken apart ({type(e).__name__}: {e})")
        return {"error": f"{type(e).__name__}: {e}"}
    images += made.pop("files")
    return made


def _star_layers(fs: dict, looks: dict, valid: np.ndarray, stars_m, library: Path | None, out_dir: Path, rep,
                 images: list) -> dict | None:
    """The stars and starless layers of one look (natural when made), when finish.star_layers asks for them."""
    if fs["star_layers"] == "off" or not looks:
        return None
    from . import starlayers as _layers
    look = "natural" if "natural" in looks else next(iter(looks))
    layers, made = _layers.make(looks[look], valid, look, stars_m, fs, library, out_dir, rep, fs["jpeg_quality"])
    images += made
    return layers


def _diagnostics(img: np.ndarray, valid: np.ndarray, model: np.ndarray, bg: dict, looks: dict, wcs, photo: dict,
                 eye_share, fs: dict, settings: dict, object_name: str, out_dir: Path, rep,
                 images: list, sky_cache: Path, capture: tuple) -> dict | None:
    """The background model and samples, the before-and-after comparison, the chart, the colour calibration
    plot and the star close-up, added to images; returns the chart's record (None when not drawn)."""
    mv = model - np.median(model[valid], axis=0)
    span = float(np.percentile(np.abs(mv[valid]), 99.5)) or 1.0
    images.append(_render.write_jpeg(layout.to(out_dir, "finish/background_model.jpg"),
                                     _preview_small(np.clip(0.5 + 0.5 * mv / span, 0, 1)), 90))
    ref_look = looks.get("natural", next(iter(looks.values()), None))
    if ref_look is not None:
        images.append(_samples_image(ref_look.mean(axis=2), bg, layout.to(out_dir, "finish/background_samples.jpg")))
    images.append(_compare(img, valid, looks, layout.to(out_dir, "finish/compare.jpg"), settings))
    chart = _chart(ref_look, wcs, fs, object_name, out_dir, rep, images, sky_cache, capture)
    if photo.get("ok"):
        from .photocolour import plot
        pp = plot(photo, layout.to(out_dir, "finish/colour_calibration.jpg"))
        if pp:
            images.append(pp)
    if eye_share is not None and "eye" in looks:
        other = looks.get("natural", next((v for k, v in looks.items() if k != "eye"), None))
        if other is not None:
            images.append(_star_closeup(other, looks["eye"], eye_share, layout.to(out_dir, "finish/stars_compare.jpg")))
    return chart


def _chart(ref_look: np.ndarray | None, wcs, fs: dict, object_name: str, out_dir: Path, rep,
           images: list, cache: Path, capture: tuple) -> dict | None:
    """chart.jpg, the catalogued objects in the plate-solved field, when there is a solution and a look."""
    if wcs is None or not fs.get("chart", True) or ref_look is None:
        return None
    from .chart import draw_chart
    chart = None
    try:
        extra, note = _chart_extras(wcs, ref_look.shape[:2], fs, cache, capture, rep)
        chart = draw_chart(ref_look, wcs, layout.to(out_dir, "finish/chart.jpg"), title=object_name,
                           max_labels=int(fs.get("chart_max_labels", 40)), quality=fs["jpeg_quality"], extra=extra,
                           note=note)
        images.append(chart["path"])
        named = [o["name"] for o in chart["objects"][:6]]
        rep.info(f"chart: {len(chart['objects'])} catalogued objects in the field"
                 + (f" ({', '.join(named)}{' ...' if len(chart['objects']) > 6 else ''})" if named else ""))
    except Exception as e:  # noqa: BLE001
        rep.warning(f"chart.jpg not drawn ({type(e).__name__}: {e})")
    return chart


def _chart_extras(wcs, shape: tuple[int, int], fs: dict, cache: Path, capture: tuple, rep) -> tuple[list, str]:
    """What chart.jpg labels besides skycat's objects (finish.chart_labels), and the chart's line on when the
    asteroids and comets were there. capture: fieldobjects.middle_of's answer."""
    from . import fieldobjects as FO
    kinds = [str(k).lower() for k in fs.get("chart_labels") or []]
    for k in sorted(set(kinds) - set(FO.KINDS)):
        rep.warning(f"finish.chart_labels: '{k}' isn't one of {', '.join(FO.KINDS)}")
    if not kinds:
        return [], ""
    when, why, site = capture
    if when is not None and {FO.ASTEROIDS, FO.COMETS} & set(kinds):
        rep.info("chart: looking up the asteroids and comets in the field (JPL; up to a minute the first time)")
    extra, notes = FO.gather(wcs, shape, kinds, cache, when, why, site, float(fs.get("chart_moving_mag", 16.0)),
                             say=lambda text: rep.info(f"chart: {text}"))
    for n in notes:
        rep.info(f"chart: {n}")
    moving = any(o.source in (FO.ASTEROIDS, FO.COMETS) for o in extra)
    return extra, f"asteroids and comets as at {when:%Y-%m-%d %H:%M} UTC (approximate)" if moving else ""


def _background_report(bg: dict, model: np.ndarray, valid: np.ndarray) -> dict:
    """report.json's background: the fit, the sky cells it used and the model's range per channel."""
    return {"degree": bg["degree"], "sky_cells_used": bg["kept"], "cells": bg["total"],
            "colour_detail": bg.get("colour_detail"), "filled_by": bg.get("filled_by"),
            "range_rgb": [float(np.percentile(model[..., k][valid], 99.5) -
                                np.percentile(model[..., k][valid], 0.5)) for k in range(3)]}


def _colour_report(cam: dict, gains, n_st: int, sky: np.ndarray, balance, photo: dict) -> dict:
    """report.json's colour: the camera's colour, the star gains, the sky offsets and the photometric fit."""
    return {**cam, "star_gains": [float(g) for g in gains], "stars_used": n_st, "sky_offsets": sky.tolist(),
            "balance": balance,
            "photometric": {k: v for k, v in photo.items() if k != "stars"}}


def _compare(before: np.ndarray, valid: np.ndarray, looks: dict, path: Path, settings: dict) -> str:
    """Side-by-side sheet: the integrate stage's automatic preview, then each finished look."""
    from PIL import Image, ImageDraw
    tiles = []
    try:
        pv = _render.stretch_stf(before, valid, settings["render"]["stf_target"], settings["render"]["stf_shadows_mad"])
        tiles.append(("before (integrated, auto-stretch)", pv))
    except Exception:  # noqa: BLE001
        pass
    tiles += [(k, v) for k, v in looks.items()]
    w = 700
    ims = []
    for label, t in tiles:
        small = _preview_small(t, w)
        im = Image.fromarray(_dither.to_uint8(small))
        im = im.resize((w, max(1, round(im.height * w / im.width))))
        canvas = Image.new("RGB", (w, im.height + 26), (20, 20, 20))
        canvas.paste(im, (0, 26))
        ImageDraw.Draw(canvas).text((6, 6), label, fill=(230, 230, 230))
        ims.append(canvas)
    cols = 2
    rows = math.ceil(len(ims) / cols)
    hh = max(i.height for i in ims)
    sheet = Image.new("RGB", (cols * w + (cols + 1) * 6, rows * hh + (rows + 1) * 6), (12, 12, 12))
    for i, im in enumerate(ims):
        sheet.paste(im, (6 + (i % cols) * (w + 6), 6 + (i // cols) * (hh + 6)))
    sheet.save(path, quality=88)
    return str(path)


def _star_closeup(a: np.ndarray, b: np.ndarray, share: np.ndarray, path: Path, size=(600, 400)) -> str:
    """Full-resolution close-up of the starriest region: a look with measured star colours
    beside the 'eye' look, for judging star colour."""
    from PIL import Image, ImageDraw
    w, h = size
    H, W = share.shape
    w, h = min(w, W), min(h, H)
    f = 50
    cs = np.cumsum(np.cumsum(np.pad(_frames.block_mean(share, f), ((1, 0), (1, 0))), 0), 1)
    bw, bh = max(1, w // f), max(1, h // f)
    best, by, bx = -1.0, 0, 0
    for i in range(cs.shape[0] - bh):
        for j in range(cs.shape[1] - bw):
            v = cs[i + bh, j + bw] - cs[i, j + bw] - cs[i + bh, j] + cs[i, j]
            if v > best:
                best, by, bx = v, i, j
    y0, x0 = min(by * f, H - h), min(bx * f, W - w)
    tiles = []
    for label, img in (("measured star colours", a), ("eye: true star colours", b)):
        im = Image.fromarray(_dither.to_uint8(img[y0:y0 + h, x0:x0 + w]))
        canvas = Image.new("RGB", (w, h + 26), (20, 20, 20))
        canvas.paste(im, (0, 26))
        ImageDraw.Draw(canvas).text((6, 6), label, fill=(230, 230, 230))
        tiles.append(canvas)
    sheet = Image.new("RGB", (2 * w + 18, h + 26 + 12), (12, 12, 12))
    for i, t in enumerate(tiles):
        sheet.paste(t, (6 + i * (w + 6), 6))
    sheet.save(path, quality=92)
    return str(path)


def _solve(x: np.ndarray, valid: np.ndarray, settings: dict, library: Path | None, out_dir: Path,
           object_name: str, scale_hint: float | None, rep, focal_hint: float | None = None) -> tuple:
    """Plate-solve the (cropped, background-removed) picture. Hints: the image scale from the
    stacks, and the position of the object the target folder is named after (skycat)."""
    from . import platesolve as _ps
    from . import skycat as _sc
    obj = _sc.find(object_name)
    ra, dec = (obj.ra, obj.dec) if obj else (None, None)
    lum = np.where(valid, x.mean(axis=2), 0.0).astype(np.float32)
    # scale_hint: the reference stack's image scale, from the gear setup (or EXIF + the built-in camera list)
    w, msg = _ps.solve_picture(lum, settings, library, layout.at(out_dir, "platesolve"), scale_hint, ra, dec, rep,
                               name="integration")
    info = {"status": "solved" if w is not None else "not solved", "message": msg,
            "hint": {"object": obj.label if obj else None, "scale_arcsec_px": scale_hint}}
    if w is not None:
        from .chart import describe
        from .skyfit import follow_lens
        w, info["distortion"] = follow_lens(w, lum, settings, catalog_cache(library, settings, out_dir), rep, valid)
        info.update(describe(w, valid.shape))
        if scale_hint:
            info["hint_off"] = round(info["scale_arcsec_px"] / scale_hint - 1, 4)
            if abs(info["hint_off"]) > 0.10:      # the tool's gear check, measured at the finish
                implied = f", an effective focal length of about {focal_hint * scale_hint / info['scale_arcsec_px']:.0f} mm" \
                    if focal_hint else ""
                info["gear_warning"] = (f"the plate solve measures {info['scale_arcsec_px']:.3f}\"/px, "
                                        f"{abs(info['hint_off']) * 100:.0f}% off the gear's {scale_hint:.3f}\"/px"
                                        f"{implied}: a reducer or Barlow missing from the gear setup, or the wrong "
                                        "setup? (AstroProc's Gear tab)")
                rep.warning(f"gear check: {info['gear_warning']}")
        rep.info(f"plate solve: centre RA {info['ra']} Dec {info['dec']}, {info['scale_arcsec_px']:.2f}\"/px, "
                 f"field {info['field_arcmin'][0]:.0f}' x {info['field_arcmin'][1]:.0f}'"
                 + (", mirrored" if info["mirrored"] else ""))
    elif msg not in ("ASTAP not installed", "plate solving off (platesolve.enabled)"):
        rep.warning(f"plate solve: {msg}" + ("" if obj else
                    f" (no catalogue object found in the name '{object_name}' to start the search from)"))
    return w, info


def catalog_cache(library: Path | None, settings: dict, out_dir: Path) -> Path:
    if library is not None:
        return Path(library) / settings["general"]["output_dirname"] / "_calibration" / SHARED_CALIBRATION_DIR / \
            "gaia_cache"
    return layout.at(out_dir, "gaia_cache")


def _reference_stack_report(combined_dir: Path) -> dict | None:
    """The report of this optics' reference stack (camera, scale, a raw frame)."""
    try:
        rep = json.loads(layout.at(combined_dir, "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for s in rep.get("stacks", []):
        if s.get("is_reference"):
            return _night_stack_report(combined_dir, s)
    return None


def _night_of(combined_dir: Path, s: dict) -> Path | None:
    """The run folder that holds one stack of an integration, found by name next to the night folders."""
    return next((d for d in sorted(combined_dir.parent.parent.glob(f"{s['night']}*"), reverse=True)
                 if layout.at(d / "stacks" / s["group"], "report.json").exists()), None)


def _night_stack_report(combined_dir: Path, s: dict) -> dict | None:
    """The report.json of one night's stack in an integration."""
    night = _night_of(combined_dir, s)
    try:
        return json.loads(layout.at(night / "stacks" / s["group"], "report.json").read_text(encoding="utf-8")) if night else None
    except (OSError, ValueError):
        return None


def _setup_of(combined_dir: Path, s: dict) -> str | None:
    """The gear setup of one stack of an integration: from its night's gear.json, which also has the setups that
    the plate solve chose after stacking, else from the stack's own report."""
    from . import gearframes as _gf
    night = _night_of(combined_dir, s)
    group = ((_gf.read(night) if night else {}).get("groups") or {}).get(s["group"]) or {}
    return group.get("setup") or (_night_stack_report(combined_dir, s) or {}).get("gear_setup")


def _light_path(combined_dir: Path) -> dict | None:
    """run_finish: what this optics' light went through, for the colour behind a filter (#1290): {"camera",
    "filters"}, the entries of the gear setup that every stack of it used, or {"why": ...} when that isn't one
    answer; None when no stack names a setup. The gear file is read now, not as it was when the photos were
    stacked: a filter added to the setup counts from the next finish on."""
    from . import gearframes as _gf
    try:
        stacks = json.loads(layout.at(combined_dir, "report.json").read_text(encoding="utf-8")).get("stacks", [])
    except (OSError, ValueError):
        return None
    names = {_setup_of(combined_dir, s) for s in stacks}
    if not names or names == {None}:
        return None
    if None in names:
        return {"why": "the gear setup of some of the stacks isn't known"}
    g, _error = _gf.load_gear()
    found = [_gf.gear_module().resolve(g, n) for n in sorted(names)]
    if None in found:
        return {"why": "a setup that the stacks name isn't in the gear file any more"}
    if any(s.wheel for s in found):
        return {"why": "the setup has a filter wheel, and which of its filters was used isn't recorded"}
    paths = {(s.camera_name, tuple(f.get("name") for f in s.filters)) for s in found}
    if len(paths) > 1:
        return {"why": "the stacks were taken with different cameras or filters"}
    return {"camera": found[0].camera, "filters": found[0].filters}


def _stacks_of(combined_dir: Path) -> list[str]:
    """The night stacks an integration was made from, as "night group (N frames)", for the pictures'
    processing history (astrocore.xmp)."""
    try:
        rep = json.loads(layout.at(combined_dir, "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [f"{s.get('night', '')} {s.get('group', '')} ({s.get('frames', '?')} frames)".strip()
            for s in rep.get("stacks", []) if isinstance(s, dict)]


def _stack_maps(d: Path) -> tuple[np.ndarray | None, tuple | None]:
    """run_finish: an optics' stack weight map and its sky colour agreement (keep map, block size) from
    maps.npz; the weight is None when the file is missing or doesn't read (the agreement may still be
    there), the agreement None when the stack has none."""
    weight = agreement = None
    mp = layout.at(d, "maps.npz")
    if mp.exists():
        try:
            maps = _render.load_npz(mp)
            weight = maps["weight"].astype(np.float32)
            if "sky_colour_keep" in maps.files:
                agreement = (maps["sky_colour_keep"].astype(np.float32), int(maps["sky_colour_block"]))
        except (OSError, KeyError, ValueError):
            weight = None
    return weight, agreement


def _balance_key(raw, optics: str) -> str | None:
    """run_finish: the key the colour balance library files this optics under, camera|optics, from the
    reference frame's EXIF (no camera when it doesn't read); None without a reference frame."""
    if not raw:
        return None
    try:
        return f"{_frames.read_exif(Path(raw)).get('camera', '')}|{optics}"
    except Exception:  # noqa: BLE001
        return f"|{optics}"


def _mono_filter(d: Path, settings: dict) -> tuple[dict, str | None]:
    """run_finish: the settings for a mono camera's integration, and its narrowband palette if it holds one. One
    filter's picture is grey: no colour is looked for in it, and only the natural look is made."""
    _base, band = _frames.split_optics(d.name)
    if not band or band in ("RGB", "LRGB"):
        return settings, None
    try:
        palette = json.loads(layout.at(d, "report.json").read_text(encoding="utf-8")).get("palette")
    except (OSError, ValueError):
        palette = None
    if palette:
        return settings, palette
    grey = {"colour": "none", "star_white_balance": "none", "looks": ["natural"], "star_layers": "off", "_grey": True}
    return {**settings, "finish": {**settings["finish"], **grey}}, None


def _mono_order(d: Path) -> tuple[int, str]:
    """run_finish: colour pictures first, a mono camera's palettes next and its single filters last, as the first
    natural picture becomes the run's cover."""
    band = _frames.split_optics(d.name)[1]
    order = ("", "LRGB", "RGB", "SHO", "HOO")
    return (order.index(band) if band in order else len(order), d.name)


def _finish_optics(comb, d: Path, out: Path, settings: dict, rep, library: Path | None) -> dict:
    """run_finish: one optics' integration finished, with its stack maps, reference frame, colour
    balance key and plate-scale and focal-length hints, under its processing history."""
    weight, agreement = _stack_maps(d)
    sr = _reference_stack_report(d) or {}
    raw = sr.get("reference")
    key = _balance_key(raw, d.name)
    settings, palette = _mono_filter(d, settings)
    hist = _xmp.history(_program(), None, "finish", resolve_options(settings["finish"]),
                        ["combined_float32.tif", *_stacks_of(d)], comb.object, optics=d.name)
    with _xmp.processing(hist):
        r = finish_one(layout.at(d, "combined_float32.tif"), out / d.name, settings, rep, raw, weight,
                       library, balance_key=key, object_name=comb.object,
                       scale_hint=sr.get("stack_scale_arcsec_px") or sr.get("image_scale_arcsec_px"),
                       sky_agreement=agreement, focal_hint=sr.get("focal_mm"), capture=middle_of(d),
                       light=_light_path(d), palette=palette)
    r["optics"] = d.name
    return r


def _finish_summary(object_name, integrated: Path, results: list[dict]) -> dict:
    """run_finish's finish.json: each optics' result without its image list, and all the images."""
    return {"status": "ok" if results else "nothing", "object": object_name, "integrated": str(integrated),
            "results": [{k: v for k, v in r.items() if k != "images"} for r in results],
            "images": [i for r in results for i in r["images"]],
            "diagnosis": [r["diagnosis"] for r in results if r.get("diagnosis")]}


def run_finish(comb, integrated: Path, out: Path, settings: dict, library: Path | None = None, reporter=None,
               only: str | None = None) -> dict:
    """Finish every optics of one target's integration (integrated = the folder holding them), or one of them."""
    from .events import Reporter
    rep = reporter or Reporter(_program())
    results = [_finish_optics(comb, d, out, settings, rep, library)
               for d in sorted((p for p in integrated.iterdir() if p.is_dir() and layout.at(p, "combined_float32.tif").exists()
                                and only in (None, p.name)), key=_mono_order)]
    summary = _finish_summary(comb.object, integrated, results)
    write_json(layout.to(out, "finish.json"), summary)
    return clean(summary)
