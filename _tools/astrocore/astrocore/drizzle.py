"""Bayer drizzle for deep-sky stacks (stack.drizzle), for undersampled DSLR and lens fields.

The usual stack fills in each frame's missing colours (demosaic) and then resamples the frame onto
the reference. Both steps blur: the colours of one pixel come from its neighbours, and the
resampling smooths again. Bayer drizzle skips both. Every raw sample keeps its own colour and is
placed where it falls on a finer output grid (1.5x or 2x the sensor's pixels), spread over the
output pixels next to it with bilinear weights. A frame covers only part of each colour's grid,
but frames that were dithered (moved by a few pixels between exposures, by a fraction of a pixel
each time) land on different parts, so together they fill it at the finer spacing. Where no frame
put a sample of some colour, the gap is filled from its neighbours (normalised convolution), and
the report says how much was filled: a night that was not dithered enough has large gaps.

accumulate() is stack.accumulate's counterpart: the same two passes (sums for the mean and spread,
then a leave-one-out clip), with the weights kept per colour, since each colour has its own
samples. Everything else (registration, normalisation, the fixed pattern, trails) is the stack's.
"""
from __future__ import annotations

import math

import numpy as np

from . import frames as _frames

SCALES = (1.0, 3.0)        # the smallest and largest drizzle scale taken
COUNT_FROM = 0.1           # a frame counts at an output pixel (for the clip's frame count) from this weight
HOLES_WARN = 0.10          # share of the colour samples (pixels x colours) filled from neighbours, before a warning
SPREAD_WARN = 0.5          # share of the dither cells (positions within the colour pattern) that frames hit


def scale_of(setting) -> float | None:
    """The drizzle scale from stack.drizzle: None when off ("off", False, None, 0), else a number
    from 1 to 3 (1 = Bayer drizzle at the sensor's own pixels: colours kept apart, no resampling)."""
    if setting is None or setting is False:
        return None
    if isinstance(setting, str):
        s = setting.strip().lower().rstrip("x")
        if s in ("", "off", "no", "none", "false"):
            return None
        try:
            v = float(s)
        except ValueError as e:
            raise ValueError(f"stack.drizzle '{setting}': use off, 1, 1.5 or 2") from e
    else:
        v = float(setting)
    if v == 0:
        return None
    if not (SCALES[0] <= v <= SCALES[1]):
        raise ValueError(f"stack.drizzle {setting}: use off or a scale from {SCALES[0]:g} to {SCALES[1]:g}")
    return v


def out_shape(shape: tuple[int, int], s: float) -> tuple[int, int]:
    return int(round(shape[0] * s)), int(round(shape[1] * s))


def scaled_m(m, s: float) -> np.ndarray:
    """A frame's registration (frame pixels to reference pixels, pixel centres at whole numbers) for
    the output grid at scale s: an output pixel's centre u is at reference position (u + 0.5) / s - 0.5."""
    m = np.asarray(m, np.float64)
    out = m * s
    out[:, 2] += 0.5 * (s - 1)
    return out


def channel_index(shape: tuple[int, int], cfa) -> np.ndarray:
    """Each sensor pixel's colour: 0 red, 1 green, 2 blue. A mono camera's all count as green, whose sums then stand
    for every colour (_frame_sums)."""
    from .stack import channel_masks
    idx = np.zeros(shape, np.int8)
    if _frames.is_mono(cfa):
        return idx + np.int8(1)
    for c, msk in enumerate(channel_masks(shape, cfa)):
        idx[msk] = c
    return idx


def splat(vals: np.ndarray, ys: np.ndarray, xs: np.ndarray, ch: np.ndarray, ms: np.ndarray,
          y0: int, y1: int, width: int, at=None) -> tuple[np.ndarray, np.ndarray]:
    """Samples at sensor pixels (xs, ys) of colour ch, placed with registration ms (scaled_m) and
    spread bilinearly over output rows y0..y1. at: their output positions (u, v), for a frame whose mapping
    bends with the lens. Returns (num, den), each (y1 - y0, width, 3): sum of weight * value and sum of weight."""
    if at is not None:
        u, v = at
    else:
        u = ms[0, 0] * xs + ms[0, 1] * ys + ms[0, 2]
        v = ms[1, 0] * xs + ms[1, 1] * ys + ms[1, 2]
    near = (v > y0 - 1) & (v < y1) & (u > -1) & (u < width)
    u, v, vals, ch = u[near], v[near], vals[near], ch[near]
    xi0 = np.floor(u).astype(np.int64)
    yi0 = np.floor(v).astype(np.int64)
    fx = (u - xi0).astype(np.float64)
    fy = (v - yi0).astype(np.float64)
    hb = y1 - y0
    num = np.zeros(hb * width * 3, np.float64)
    den = np.zeros(hb * width * 3, np.float64)
    for dy, dx, wt in ((0, 0, (1 - fx) * (1 - fy)), (0, 1, fx * (1 - fy)),
                       (1, 0, (1 - fx) * fy), (1, 1, fx * fy)):
        xi = xi0 + dx
        yi = yi0 + dy - y0
        ok = (xi >= 0) & (xi < width) & (yi >= 0) & (yi < hb) & (wt > 0)
        flat = (yi[ok] * width + xi[ok]) * 3 + ch[ok]
        w = wt[ok]
        num += np.bincount(flat, weights=w * vals[ok], minlength=num.size)
        den += np.bincount(flat, weights=w, minlength=den.size)
    return num.reshape(hb, width, 3), den.reshape(hb, width, 3)


def _normalised(img, ys, xs, c, fr: dict, k, bg, ref_bg, sensor) -> np.ndarray:
    """The raw samples at ys, xs (colours c) brightness-matched to the reference: x k, then the reference's sky
    level per colour, or with local normalization (fr["ln"], astrocore.localnorm) its sky place by place."""
    if fr.get("ln") is None:
        return (img[ys, xs] - bg[c]) * k + ref_bg[c]
    from . import localnorm
    vals = img[ys, xs] * k
    for cc in range(3):
        sel = c == cc
        if sel.any():
            vals[sel] += localnorm.upsample(fr["ln"], sensor, cc)[ys[sel], xs[sel]]
    return vals


def accumulate(job: dict) -> dict:
    """stack.accumulate with Bayer drizzle at job["drizzle"]: pass 1 (sums for the mean and spread)
    or pass 2 (clipped sums) over a chunk of frames, for output rows job["rows"]. job["shape"] is the
    output's (drizzled) shape. sw, and ncount in pass 1, have a value per colour (the last axis)."""
    from . import stack as S
    s = float(job["drizzle"])
    full = tuple(job["shape"])
    y0, y1 = job.get("rows") or (0, full[0])
    shape = (y1 - y0, full[1])
    pass2 = job["pass"] == 2
    acc = _sums(job, shape, full, pass2)
    prev = {k: np.load(job[f"{k}_file"], mmap_mode="r") for k in ("sw", "swx", "swx2", "n")} if pass2 else None
    t_table = S._t_thresholds(job["clip_sigma"]) if pass2 else None
    for fr in job["frames"]:
        num, den, cov, unsat, tw, ms, lens = _frame_sums(fr, job, s, full, y0, y1)
        wgt = float(fr["w"])
        here = den > 0
        with np.errstate(invalid="ignore", divide="ignore"):
            x = np.where(here, num / np.where(here, den, 1), 0.0)
        if not pass2:
            _add_pass1(acc, job, num, den, x, wgt, cov, unsat, tw, ms, lens)
        else:
            out = _clipped(x, den, here, prev, wgt, 0.5 * fr["noise_norm"], t_table, shape, job["min_clip_frames"])
            keep = here & ~out
            acc["sw"] += np.where(keep, den * wgt, 0.0)
            acc["swx"] += np.where(keep, num * wgt, 0.0)
            acc["nrej"] += out.any(axis=2)
        del num, den, x, here
    if pass2:
        return {"sw": acc["sw"], "swx": acc["swx"], "nrej": acc["nrej"]}
    return {k: v for k, v in acc.items() if k != "nrej" and (v is not None or k != "ntrail")}


def _sums(job: dict, shape: tuple, full: tuple, pass2: bool) -> dict:
    """The sums a chunk of frames adds to: sw and swx in both passes; pass 1 also the squares,
    saturated and covered weight, the small throughput map (when asked), counts and trail counts
    (when trails are masked); pass 2 the rejection counts. What a pass doesn't keep is None."""
    h, w = full
    p1 = not pass2
    return {"sw": np.zeros(shape + (3,), np.float64), "swx": np.zeros(shape + (3,), np.float64),
            "swx2": np.zeros(shape + (3,), np.float64) if p1 else None,
            "swsat": np.zeros(shape, np.float32) if p1 else None,
            "swcov": np.zeros(shape, np.float32) if p1 else None,
            "ncount": np.zeros(shape + (3,), np.uint16) if p1 else None,
            "swtp": np.zeros((h // SMALL_F + 1, w // SMALL_F + 1), np.float32)
            if (p1 and job.get("small_maps", True)) else None,
            "ntrail": np.zeros(shape, np.uint16) if (p1 and job.get("trail_mask")) else None,
            "nrej": np.zeros(shape, np.uint16) if pass2 else None}


def _frame_sums(fr: dict, job: dict, s: float, full: tuple, y0: int, y1: int) -> tuple:
    """One frame splatted onto output rows y0..y1: (sums of values, sums of weights, its footprint,
    the unsaturated part of it, its trails on the output (or None), its drizzled registration, its
    lens model at the drizzle scale). Only one frame is in memory at a time."""
    import cv2

    from . import lensmap
    from . import stack as S
    h, w = full
    mosaic, meta, img, mask = S._load_calibrated(fr["path"], job["group"], job["cal_dir"], job.get("pattern"),
                                                 deband=bool(job.get("deband")))
    sensor = img.shape
    sat = S.raw_level(mosaic, meta) >= job["sat_level"]
    sat = cv2.dilate(sat.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    mosaic = None
    field = mask if mask is not None else np.ones(sensor, bool)
    ch = channel_index(sensor, meta["cfa"])
    bg = np.asarray(fr["bg"], np.float32)
    ref_bg = np.asarray(job["ref_bg"], np.float32)
    k = np.float32(fr["k"])
    ms = scaled_m(np.asarray(fr["m"], np.float64), s)
    # the frame's footprint and its saturated part, on the output grid (as stack.accumulate)
    lens = lensmap.resized(fr.get("lens"), s)
    maps = lensmap.maps(ms, lens, w, y0, y1) if lens else None
    cov = S.mask_rows(field, ms, full, y0, y1, 0.999, maps)
    unsat = cov & S.mask_rows(field & ~sat, ms, full, y0, y1, 0.999, maps)
    use = field & ~sat
    tw = None
    if job.get("trail_mask") and fr.get("trails"):
        from . import trails as _trails
        t = _trails.mask(fr["trails"], sensor) & field
        use &= ~t
        tw = S.mask_rows(t, ms, full, y0, y1, 0.001, maps)
    maps = sat = field = mask = None
    ys, xs = np.nonzero(use)
    c = ch[ys, xs].astype(np.int64)
    vals = _normalised(img, ys, xs, c, fr, k, bg, ref_bg, sensor)
    img = None
    at = None
    if lens:
        mu, mv = lensmap.back_maps(ms, lens, sensor)
        at = mu[ys, xs].astype(np.float64), mv[ys, xs].astype(np.float64)
        del mu, mv
    num, den = splat(vals.astype(np.float64), ys.astype(np.float64), xs.astype(np.float64), c, ms, y0, y1, w, at)
    if _frames.is_mono(meta["cfa"]):
        for a in (num, den):                            # what fell on the grid counts for every colour
            a[..., 0] = a[..., 2] = a[..., 1]
    return num, den, cov, unsat, tw, ms, lens


def _add_pass1(acc: dict, job: dict, num, den, x, wgt: float, cov, unsat, tw, ms, lens) -> None:
    """Pass 1: one frame added to the sums for the mean and spread, its counts, coverage, saturated
    weight, throughput and trails."""
    from . import lensmap
    from . import stack as S
    if acc["swtp"] is not None:
        tp = S._throughput_small(job["cal_dir"], job["group"], SMALL_F)
        if tp is not None:
            small = _small_m(ms, SMALL_F)
            swtp = acc["swtp"]
            sm = lensmap.maps(small, lensmap.resized(lens, 1 / SMALL_F, 1 / SMALL_F), swtp.shape[1], 0,
                              swtp.shape[0]) if lens else None
            swtp += S.warp_mask(tp, small, swtp.shape, sm) * wgt
    g = den * wgt
    acc["sw"] += g
    acc["swx"] += num * wgt
    acc["swx2"] += g * x * x
    acc["ncount"] += den >= COUNT_FROM
    acc["swcov"] += cov.astype(np.float32) * wgt
    acc["swsat"] += (cov & ~unsat).astype(np.float32) * wgt
    if acc["ntrail"] is not None and tw is not None:
        acc["ntrail"] += unsat & tw


def _clipped(x, den, here, prev: dict, wgt: float, floor: float, t_table, shape: tuple, min_clip: int):
    """Pass 2: where one frame's value lies outside the others' spread (the pass-1 sums less its
    own), by Student's t for how many frames there are, in blocks of 256 rows."""
    out = np.zeros(shape + (3,), bool)
    counts = den >= COUNT_FROM
    for r0 in range(0, shape[0], 256):
        b = slice(r0, min(shape[0], r0 + 256))
        gw = den[b] * wgt
        xb = x[b]
        w_o = np.asarray(prev["sw"][b], np.float64) - gw
        n_o = np.asarray(prev["n"][b], np.float64) - counts[b]
        with np.errstate(invalid="ignore", divide="ignore"):
            m_o = (prev["swx"][b] - gw * xb) / w_o
            v_o = (prev["swx2"][b] - gw * xb * xb) / w_o - m_o ** 2
            v_o *= n_o / np.maximum(n_o - 1, 1)
        df = np.clip(n_o - 1, 1, len(t_table) - 1).astype(np.int32)
        fac = t_table[df] * np.sqrt(1 + 1 / np.maximum(n_o, 1))
        lim = fac * np.maximum(np.sqrt(np.clip(np.nan_to_num(v_o), 0, None)), floor)
        out[b] = (np.abs(xb - np.nan_to_num(m_o)) > lim) & (n_o >= min_clip - 1) & here[b]
    return out


SMALL_F = 8          # the small throughput map's block size


def _small_m(ms: np.ndarray, f8: int) -> np.ndarray:
    """The output registration for a map at 1/f8 of the sensor onto the output at 1/f8: pixel
    centres (i + 0.5) * f8 - 0.5 on both sides."""
    a = ms[:, :2]
    t = ms[:, 2]
    # output_small = (A ((p + 0.5) f8 - 0.5) + t + 0.5) / f8 - 0.5
    t_small = (a @ np.array([0.5 * f8 - 0.5, 0.5 * f8 - 0.5]) + t + 0.5) / f8 - 0.5
    return np.hstack([a, t_small[:, None]])


def fill_holes(stack: np.ndarray, sw: np.ndarray, s: float) -> tuple[np.ndarray, np.ndarray]:
    """Colours with no sample at a pixel, filled from the samples around it (normalised convolution
    over about one sensor pixel). Returns the stack (changed in place) and, per colour, where it was
    filled."""
    import cv2
    holes = sw <= 0
    have = (sw > 0).any(axis=2)
    sig = max(0.5, float(s))
    for c in range(3):
        hc = holes[..., c] & have
        if not hc.any():
            continue
        num = cv2.GaussianBlur(np.where(holes[..., c], 0.0, stack[..., c] * sw[..., c]).astype(np.float32),
                               (0, 0), sig)
        den = cv2.GaussianBlur(np.where(holes[..., c], 0.0, sw[..., c]).astype(np.float32), (0, 0), sig)
        # wider until every hole has some sample nearby
        r = 1
        while (hc & (den <= 0)).any() and r < 6:
            r += 1
            num = cv2.GaussianBlur(num, (0, 0), sig)
            den = cv2.GaussianBlur(den, (0, 0), sig)
        with np.errstate(invalid="ignore", divide="ignore"):
            f = np.where(den > 0, num / np.where(den > 0, den, 1), 0.0)
        stack[..., c] = np.where(hc, f, stack[..., c])
    return stack, holes & have[..., None]


def dither(frames: list[dict], sensor: tuple[int, int], s: float) -> dict:
    """How well the frames were dithered for drizzle: where the middle of each frame lands within the
    2x2-pixel colour pattern, on a grid of the output's pixels there (2s x 2s cells). Drizzle at
    scale s needs frames spread over most of those cells."""
    cells = max(2, int(round(2 * s)))
    cy, cx = (sensor[0] - 1) / 2, (sensor[1] - 1) / 2
    hit = set()
    pos = []
    for f in frames:
        m = np.asarray(f["m"], np.float64)
        x = m[0, 0] * cx + m[0, 1] * cy + m[0, 2] - cx
        y = m[1, 0] * cx + m[1, 1] * cy + m[1, 2] - cy
        pos.append((x, y))
        hit.add((int(math.floor((y % 2) / 2 * cells)) % cells, int(math.floor((x % 2) / 2 * cells)) % cells))
    p = np.asarray(pos)
    spread = float(np.hypot(*np.ptp(p, axis=0))) if len(p) > 1 else 0.0
    return {"cells": cells * cells, "cells_hit": len(hit), "cell_share": round(len(hit) / (cells * cells), 3),
            "spread_px": round(spread, 2)}


def message(group: str, s: float, info: dict) -> tuple[str, bool]:
    """The log line on the drizzle, and whether it is a warning (not dithered enough)."""
    d = info["dither"]
    filled = info["filled_share"]
    warn = filled > HOLES_WARN or d["cell_share"] < SPREAD_WARN
    text = (f"{group}: Bayer drizzle x{s:g}; frames spread over {d['spread_px']:.1f} px and "
            f"{d['cells_hit']} of {d['cells']} positions within the colour pattern; "
            f"{filled * 100:.1f}% of the colour samples were filled from neighbours")
    if warn:
        text += (". The night was not dithered enough for drizzle: move the mount by a few pixels between "
                 "frames, or set stack.drizzle to off")
    return text, warn
