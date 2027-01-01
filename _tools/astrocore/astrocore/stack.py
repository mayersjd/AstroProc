"""Stage 3: register and stack each light group of a night.

For every light group with at least stack.min_frames usable frames:

1. Measure: each light is calibrated in memory (dark fitted to the frame, flat,
   hot pixels) and its stars, sky level and noise are measured on a
   half-resolution image.
2. Reference: the sharpest frame with plenty of stars whose field the others
   cover about as well as any (its field is the stack's picture).
3. Register: each frame's stars are matched to the reference's (triangle
   patterns, then all stars), giving shift + rotation (+ a tiny scale for
   refraction/focus). Frames that can't be matched are left out and listed.
   When the framing moved, a lens draws the same star differently in the two
   frames; the stars then give the bend too (astrocore.lensmap).
4. Normalise: brightness is matched to the reference with the median flux
   ratio of the matched stars (thin cloud, haze, altitude) and the sky level
   per colour is matched by an offset.
4b. Fixed pattern: when the frames moved across the sensor (drift or
   dithering), whatever stays put on the sensor (warm and cold pixels, dark
   residues, dust shadows the flat didn't match) is measured from the lights
   themselves: up to stack.pattern_frames frames are registered into a sky
   model, the sky is mapped back onto each frame and taken away, and a robust
   mean of what is left at each sensor pixel is the pattern (scales up to
   ~1/12 of the frame). It is subtracted from every frame. Without this,
   frames that drift the same way all night smear that pattern into streaks
   ('walking noise').
5. Stack (two streaming passes, so memory doesn't grow with the frame count):
   pass 1 the weighted mean and spread of every pixel; pass 2 the weighted
   mean of the values within stack.clip_sigma of it (satellite and plane
   trails, cosmic rays, leftover hot pixels go). Weights are 1 / noise^2.
   stack.rejection (#204) picks how outliers are found: "sigma" (the default: each frame against the
   others' mean and spread), "winsorized" (3 more passes for a centre and spread the outliers can't
   pull), "esd" (each pixel's values tested one by one, every frame's values for a band of rows at
   once) or "auto" (ESD up to 20 frames, Winsorized above).
   Saturated pixels (raw level >= stack.saturation_level) and the area outside
   the flat's usable field are left out of each frame, so the result stays
   linear; maps.npz records, per pixel, how much of the stack covered it and
   how much of that was saturated (the integrate stage uses this for HDR).
   Satellite and plane trails (astrocore.trails, stack.trails): found in each frame while it is
   measured, streaks repeated in several frames dropped as features of the sky or sensor; with
   "mask" (the default) each trail's pixels are left out of its frame before both passes, so even a
   stack too small for the clip (stack.min_clip_frames) has none; "report" only says so.
   With stack.drizzle (astrocore.drizzle) the stack is Bayer drizzled on a finer grid instead: each
   raw sample keeps its colour and lands where it falls, with the weights kept per colour.

Outputs per group, in stacks/<group>/ (the stacks in its linear folder, the rest in its details folder: layout.py):
  stack_float32.tif, stack.fits   linear RGB (ADU of the reference frame) for further processing
  preview.jpg/.tif, preview_hdr.jpg  automatic stretches for a first look
  maps.npz                        coverage, saturated fraction, rejected fraction, optical throughput
                                  (the flat's level, mapped like the frames), and the share of values
                                  masked as trails when there were some (float16)
  pattern.npy                     the fixed sensor pattern removed from each frame (float16), if any
  calibration_check.jpg           that pattern as a share of the sky, with the dust the flat missed ringed
                                  (only when there is some; astrocore.calcheck, also in report.json)
  trails.jpg                      the frames that carried trails, each trail drawn in red (only when there are some)
  flatness.png, flatness_corners.jpg  star size by zone across the field, with tilt and field curvature named
                                  (astrocore.flatness, also in report.json), and the corners, edges and centre
                                  at full size
  report.json                     frames used/left out, alignment, photometry, weights, noise, trails
stacks/details/stacks.csv lists the groups; set `use` to "no" to leave a stack out of the integrate stage.
"""
from __future__ import annotations

import contextlib
import csv
import math
import os
import re
import shutil
import time
from collections import Counter
from collections import deque
from concurrent.futures import as_completed
from pathlib import Path

import numpy as np

from . import frames as _frames
from . import layout
from . import stars as _stars
from .calibrate import Calibrator
from .events import clean, write_json
from . import program as _program
from .values import to_float as _f
from . import workers as _workers
from . import handback as _handback

STACK_FIELDS = ["group", "use", "frames", "left_out", "iso", "exposure_s", "total_exposure_s", "optics",
                "fwhm_px", "noise", "reference", "stack", "preview", "notes"]


# --------------------------------------------------------------------------- image helpers

def channel_masks(shape, cfa) -> list[np.ndarray]:
    """Which pixels record red, green and blue; every pixel each of them for a mono camera."""
    h, w = shape
    idx = np.zeros((h, w), np.int8)
    for dy in (0, 1):
        for dx in (0, 1):
            idx[dy::2, dx::2] = cfa[dy][dx]
    if _frames.is_mono(cfa):
        return [np.ones((h, w), bool)] * 3
    return [idx == 0, (idx == 1) | (idx == 3), idx == 2]


def demosaic(mosaic: np.ndarray, cfa) -> np.ndarray:
    """Full-resolution RGB by normalised bilinear interpolation (works on calibrated float data)."""
    import cv2
    if _frames.is_mono(cfa):
        one = np.asarray(mosaic, np.float32)
        return cv2.merge([one, one, one])
    k_rb = np.array([[1, 2, 1], [2, 4, 2], [1, 2, 1]], np.float32) / 4
    k_g = np.array([[0, 1, 0], [1, 4, 1], [0, 1, 0]], np.float32) / 4
    even = _is_bayer(cfa) and min(mosaic.shape) >= 2
    planes = []
    for c, m in enumerate(channel_masks(mosaic.shape, cfa)):
        k = k_g if c == 1 else k_rb
        plane = cv2.filter2D(np.where(m, mosaic, 0).astype(np.float32), -1, k, borderType=cv2.BORDER_REFLECT_101)
        if not even:             # the weights of a Bayer mosaic add up to exactly 1 at every pixel, the edges too
            plane = plane / cv2.filter2D(m.astype(np.float32), -1, k, borderType=cv2.BORDER_REFLECT_101)
        planes.append(plane)
    return cv2.merge(planes)


def _is_bayer(cfa) -> bool:
    """Whether the 2 x 2 colours are a Bayer sensor's: red, blue and two greens on a diagonal."""
    (a, b), (c, d) = ((1 if v == 3 else int(v) for v in row) for row in cfa)
    return {a, d} == {0, 2} and b == c == 1 or {b, c} == {0, 2} and a == d == 1


def raw_level(mosaic: np.ndarray, meta: dict) -> np.ndarray:
    black = float(np.mean(meta["black"]))
    return (mosaic - black) / max(meta["clip"] - black, 1.0)


def to_full_res(m_half: np.ndarray) -> np.ndarray:
    """A transform measured on 2x2 superpixels, for full-resolution pixel coordinates."""
    a = m_half[:, :2]
    t = 2.0 * m_half[:, 2] + 0.5 - a @ np.array([0.5, 0.5])
    return np.hstack([a, t[:, None]])


INTERP = {"lanczos": 4, "cubic": 2, "linear": 1}     # cv2.INTER_LANCZOS4, INTER_CUBIC, INTER_LINEAR


def warp(img: np.ndarray, m: np.ndarray, shape: tuple[int, int], interp: str = "lanczos", maps=None) -> np.ndarray:
    """The image drawn on the reference's grid. maps (astrocore.lensmap): where each output pixel lies in the
    image, for a frame whose mapping bends with the lens; else the 2x3 matrix m."""
    import cv2
    if maps is not None:
        return cv2.remap(img, maps[0], maps[1], INTER_FLAG(interp), borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return cv2.warpAffine(img, m.astype(np.float64), (shape[1], shape[0]), flags=INTER_FLAG(interp),
                          borderMode=cv2.BORDER_CONSTANT, borderValue=0)


def INTER_FLAG(name: str) -> int:  # noqa: N802
    return INTERP.get(name, 4)


def warp_mask(mask: np.ndarray, m: np.ndarray, shape, maps=None) -> np.ndarray:
    import cv2
    if maps is not None:
        return cv2.remap(mask.astype(np.float32), maps[0], maps[1], cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    w = cv2.warpAffine(mask.astype(np.float32), m.astype(np.float64), (shape[1], shape[0]),
                       flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return w


# --------------------------------------------------------------------------- stacking in bands of rows
# A large sensor's stack is made one band of output rows at a time when the whole frame's sums
# wouldn't fit in memory (resources.plan_bands). The result is exactly the whole-frame stack.

def band_rows(h: int, bands: int) -> list[tuple[int, int]]:
    """Output rows split into `bands` bands of (nearly) equal height, none thinner than 64 rows."""
    bands = max(1, min(int(bands), max(1, h // 64)))
    edges = np.linspace(0, h, bands + 1).round().astype(int)
    return [(int(a), int(b)) for a, b in zip(edges[:-1], edges[1:], strict=True)]


def warp_rows(img: np.ndarray, m: np.ndarray, full: tuple[int, int], y0: int, y1: int,
              interp: str = "lanczos", maps=None) -> np.ndarray:
    """Output rows y0..y1 of the image warped onto the reference, exactly as those rows of the whole
    warped image. OpenCV's Lanczos warp gives the same pixels when only those rows are asked for
    (checked); its linear and cubic warps round relative to the first row asked for, so for those
    the whole image is warped and the rows taken. maps: astrocore.lensmap's, for these rows (a pixel's
    value depends on its own map entry alone, so rows are exact with every interpolation)."""
    if maps is not None:
        return warp(img, m, full, interp, maps)
    if (y0, y1) == (0, full[0]):
        return warp(img, m, full, interp)
    if INTER_FLAG(interp) == INTER_FLAG("lanczos"):
        mb = np.array(m, np.float64)
        mb[1, 2] -= y0
        return warp(img, mb, (y1 - y0, full[1]), interp)
    return warp(img, m, full, interp)[y0:y1].copy()


def mask_rows(mask: np.ndarray, m: np.ndarray, full: tuple[int, int], y0: int, y1: int, above: float,
              maps=None) -> np.ndarray:
    """Rows y0..y1 of a warped mask, thresholded. The whole mask is warped: OpenCV's linear warp
    rounds relative to the first row asked for, and a threshold would show it. (Not with maps, see warp_rows.)"""
    if maps is not None:
        return warp_mask(mask, m, full, maps) > above
    return warp_mask(mask, m, full)[y0:y1] > above


def add_sums(tot: dict | None, r: dict) -> dict:
    """A worker's sums added to the total in place (the same numbers as tot + r without a third copy
    in memory); a dict value (e.g. animation sums by bin) is added key by key, tuples item by item."""
    if tot is None:
        return r
    for k, v in r.items():
        if k not in tot or tot[k] is None:
            tot[k] = v
        elif isinstance(v, dict):
            for b, x in v.items():
                if b in tot[k]:
                    for acc, add in zip(tot[k][b], x, strict=True):
                        acc += add
                else:
                    tot[k][b] = x
        elif v is not None:
            tot[k] += v
    return tot


def split_frames(frames: list[dict]) -> list[list[dict]]:
    """The frames in the parts a stack is summed in, a worker taking one part at a time. The parts depend only on
    how many frames there are, not on the workers: floating-point sums depend on the order they are added in, and
    this way the stack is the same on every computer.

    More parts keep more workers busy, but each part's sums have to be sent back and added up, which takes about
    as long as stacking a frame. The time is least when the parts grow with the square root of the frames."""
    n = min(MAX_PARTS, len(frames), max(1, math.ceil(1.25 * math.sqrt(len(frames)))))
    return [frames[i::n] for i in range(n)]


MAX_PARTS = 16


def in_order(pool, fn, jobs: list, window: int, on_result, shared: bool = False) -> None:
    """Run fn on each job in the pool and hand the results to on_result in the jobs' order, so sums are added in
    the same order every run. At most `window` jobs are under way or waiting for an earlier one, so no more
    results than that are held in memory.

    shared: the workers hand their large arrays back through shared memory (astrocore.handback, #1201), and
    on_result gets them as ordinary arrays. If the run stops, the results not taken yet are freed."""
    under_way: deque = deque()

    def take(fut):
        r = fut.result()
        on_result(_handback.receive(r) if shared else r)
    try:
        for job in jobs:
            if len(under_way) >= window:
                take(under_way.popleft())
            under_way.append(pool.submit(_handback.call, fn, job) if shared else pool.submit(fn, job))
        while under_way:
            take(under_way.popleft())
    except BaseException:
        if shared:                      # a part under way finishes anyway (the pool waits for it): free its sums
            for fut in under_way:
                if not fut.cancel():
                    try:
                        _handback.free(fut.result())
                    except BaseException:   # that part failed: nothing to free
                        pass
        raise


def _per_colour(sw: np.ndarray) -> np.ndarray:
    """Weights for dividing the colour sums: one per pixel (shared by the colours) or, with Bayer
    drizzle (astrocore.drizzle), one per colour."""
    return sw if sw.ndim == 3 else sw[..., None]


_HELD: dict | None = None          # the pool that one_pool() keeps for every group, by its number of workers


@contextlib.contextmanager
def one_pool():
    """Inside, every two_pass reuses one pool of workers for its bands and the next group's (#1201), as long as the
    number of workers stays the same: a new pool's workers load NumPy, SciPy and OpenCV again, seconds a group.
    The pool is closed when the block ends, or as soon as a stack fails or is stopped."""
    global _HELD
    if _HELD is not None:               # already inside one
        yield
        return
    _HELD = {}
    try:
        yield
    finally:
        held, _HELD = _HELD, None
        for p in held.values():
            p.shutdown(wait=True, cancel_futures=True)


@contextlib.contextmanager
def _band_pool(workers: int):
    """A band's pool: one_pool()'s when there is one, else a new one that closes with the band."""
    if _HELD is None:
        with _workers.pool(max_workers=workers, threads=_workers.THREADS) as p:
            yield p
        return
    p = _HELD.get(workers)
    if p is None:
        for old in _HELD.values():      # another number of workers: the old pool goes
            old.shutdown(wait=True)
        _HELD.clear()
        p = _HELD[workers] = _workers.pool(max_workers=workers, threads=_workers.THREADS)
    try:
        yield p
    except BaseException:
        _HELD.pop(workers, None)
        p.shutdown(wait=False, cancel_futures=True)
        raise


def two_pass(accumulate_fn, chunks: list[list[dict]], base_job: dict, shape: tuple[int, int], bands: int,
             work: Path, rep, label: str, keep: tuple[str, ...], first_band: dict | None = None,
             first_keys: tuple[str, ...] = (), workers: int | None = None) -> dict:
    """Both passes of a two-pass stack, band by band (bands = 1: the whole frame at once), by `workers` processes
    (default: one per chunk). The result depends on the chunks, not on the workers.

    accumulate_fn(job) sums one chunk of frames over job["rows"]; pass 1 returns at least sw, swx,
    swx2, ncount (and the `keep` sums), pass 2 sw, swx, nrej. first_band: extra job settings for
    the first band's pass 1 only (sums of the whole frame, e.g. an animation's), whose results
    (first_keys) are returned as they are. Returns the stack (the pass-2 mean, else the pass-1 mean),
    nrej and the full-size `keep` sums."""
    h, w = shape
    rows_list = band_rows(h, bands)
    workers = max(1, min(workers or len(chunks), len(chunks)))
    method = base_job.get("rejection", "sigma")
    n_frames = sum(len(c) for c in chunks)
    esd_rows = max(1, int(ESD_BAND_BYTES // max(1, n_frames * w * 12)))   # rows of every frame's values at once
    later = {"winsorized": 1 + WINSOR_PASSES,
             "esd": max(1, math.ceil(max(y1 - y0 for y0, y1 in rows_list) / esd_rows))}.get(method, 1)
    steps = len(rows_list) * len(chunks) * (1 + later)
    out = {"stack": np.zeros((h, w, 3), np.float32), "nrej": np.zeros(shape, np.uint16)}
    done = 0
    for bi, (y0, y1) in enumerate(rows_list):
        band = f", rows {y0}-{y1} ({bi + 1} of {len(rows_list)})" if len(rows_list) > 1 else ""
        with _band_pool(workers) as pool:
            tot = None

            def add1(r):
                nonlocal tot, done
                tot = add_sums(tot, r)
                done += 1
                rep.progress(done, steps, f"{label}: stacking (pass 1{band})", every_s=0)  # noqa: B023 (used in this iteration)
            in_order(pool, accumulate_fn, [{**base_job, "pass": 1, "frames": c, "rows": [y0, y1],
                                            **((first_band or {}) if bi == 0 else {})} for c in chunks], workers, add1,
                     shared=True)
            for k in first_keys:
                v = tot.pop(k, None)
                if bi == 0:
                    out[k] = v
            with np.errstate(invalid="ignore", divide="ignore"):
                mean1 = np.nan_to_num((tot["swx"] / _per_colour(tot["sw"])).astype(np.float32))
            files = {}
            for key in ("sw", "swx", "swx2"):
                files[f"{key}_file"] = str(work / f"{key}.npy")
                np.save(work / f"{key}.npy", tot[key])
            files["n_file"] = str(work / "n.npy")
            np.save(work / "n.npy", tot["ncount"])
            for k in keep:
                if k not in out:
                    out[k] = np.zeros((h,) + tot[k].shape[1:], tot[k].dtype)
                out[k][y0:y1] = tot[k]
            spread = (tot["sw"], tot["swx"], tot["swx2"], tot["ncount"]) if method == "winsorized" else None
            del tot

            def tick(what):
                nonlocal done
                done += 1
                rep.progress(done, steps, f"{label}: stacking ({what}{band})", every_s=0)  # noqa: B023 (used in this iteration)
            if method == "esd":
                st2, have, nrej = _esd_band(pool, accumulate_fn, chunks, base_job, (y0, y1), esd_rows, workers,
                                            tick)
            else:
                if method == "winsorized":
                    files.update(_winsorize(pool, accumulate_fn, chunks, base_job, (y0, y1), workers, work, spread,
                                            tick))
                del spread
                tot2 = None

                def add2(r):
                    nonlocal tot2
                    tot2 = add_sums(tot2, r)
                    tick("pass 2")
                in_order(pool, accumulate_fn, [{**base_job, "pass": 2, "frames": c, "rows": [y0, y1], **files}
                                               for c in chunks], workers, add2, shared=True)
                with np.errstate(invalid="ignore", divide="ignore"):
                    st2 = (tot2["swx"] / _per_colour(tot2["sw"])).astype(np.float32)
                have, nrej = _per_colour(tot2["sw"]) > 0, tot2["nrej"]
                del tot2
        out["stack"][y0:y1] = np.where(have, st2, mean1)
        out["nrej"][y0:y1] = nrej
        del st2, mean1, have, nrej
    return out


# --------------------------------------------------------------------------- rejection methods (#204)

REJECTION_METHODS = ("sigma", "winsorized", "esd")
REJECTION_NAMES = {"sigma": "sigma clipping", "winsorized": "Winsorized sigma clipping", "esd": "ESD"}
WINSOR_CLAMP = 1.5           # each value is pulled in to the centre +- this many times the spread...
WINSOR_SCALE = 1.134         # ...and the clamped values' spread x this is the spread again (a normal distribution's)
WINSOR_PASSES = 3            # passes of that before the values are judged
# rows of a frame that pass 2's outlier test, and the Winsorized passes, work on at a time (#1200): few enough
# that the arrays stay in a core's own cache, so workers running side by side don't wait for the computer's memory.
# The arithmetic, and so the result, is the same for any number. dev/pass2_rows.py times the choices.
PASS2_ROWS = 8
ESD_MAX_SHARE = 0.3          # ESD rejects at most this share of a pixel's values
ESD_BAND_BYTES = 128e6       # every frame's values for this many bytes of rows at once
AUTO_ESD_MAX_FRAMES = 20     # stack.rejection "auto": ESD up to this many frames, Winsorized above


def rejection_plan(n_frames: int, ss: dict, drizzle) -> dict:
    """stack.rejection: the method a group's stack uses. "sigma" (the default) compares each frame with the mean
    and spread of the others; "winsorized" with a centre and spread that the outliers can't pull (more passes over
    the frames, memory as before); "esd" tests each pixel's values one by one (generalized extreme studentized
    deviate: every frame's values for a band of rows at once, so the frames are read once per band); "auto" ESD up
    to AUTO_ESD_MAX_FRAMES frames, where reading them again costs little, Winsorized above. With Bayer drizzle the
    stack keeps "sigma"."""
    asked = str(ss.get("rejection", "sigma")).lower()
    if asked == "auto":
        method = "esd" if n_frames <= AUTO_ESD_MAX_FRAMES else "winsorized"
    elif asked in REJECTION_METHODS:
        method = asked
    else:
        raise ValueError(f"stack.rejection: unknown {asked!r} (choose from {', '.join(REJECTION_METHODS)}, auto)")
    plan = {"asked": asked, "method": method}
    if drizzle and method != "sigma":
        plan.update(method="sigma", note=f"Bayer drizzle stacks with sigma clipping; stack.rejection {asked} "
                                         "applies without stack.drizzle")
    return plan


def _winsorize(pool, accumulate_fn, chunks, base_job: dict, rows: tuple, workers: int, work: Path, spread: tuple,
               tick) -> dict:
    """Winsorized sigma clipping's centre and spread for the band, from pass 1's sums (sw, swx, swx2): WINSOR_PASSES
    passes over the frames, each summing every value pulled in to the last centre +- WINSOR_CLAMP spreads, so an
    outlier counts as a value just at that edge. Saved for pass 2; returns its files."""
    sw, swx, swx2, n = spread
    y0, y1 = rows
    centre, scale = _centre_spread(sw, swx, swx2, 1.0, n)
    files = {"centre_file": str(work / "centre.npy"), "scale_file": str(work / "scale.npy")}
    for k in range(WINSOR_PASSES):
        np.save(files["centre_file"], centre)
        np.save(files["scale_file"], scale)
        tot = None

        def add(r):
            nonlocal tot
            tot = add_sums(tot, r)
            tick(f"Winsorized pass {k + 1} of {WINSOR_PASSES}")    # noqa: B023 (used in this iteration)
        in_order(pool, accumulate_fn, [{**base_job, "pass": 3, "frames": c, "rows": [y0, y1], **files}
                                       for c in chunks], workers, add, shared=True)
        centre, scale = _centre_spread(tot["sw"], tot["swx"], tot["swx2"], WINSOR_SCALE, n)
        del tot
    np.save(files["centre_file"], centre)
    np.save(files["scale_file"], scale)
    return files


def _centre_spread(sw, swx, swx2, factor: float, n) -> tuple[np.ndarray, np.ndarray]:
    """The weighted mean and spread (x factor) of each pixel's colours from its sums and its n values (the spread
    of a sample, n - 1 in the denominator); 0 where nothing was summed."""
    with np.errstate(invalid="ignore", divide="ignore"):
        w = _per_colour(np.asarray(sw, np.float64))
        m = swx / w
        nn = np.asarray(n, np.float64)
        v = (swx2 / w - m * m) * (nn / np.maximum(nn - 1, 1))[..., None]
    return (np.nan_to_num(m).astype(np.float32),
            (factor * np.sqrt(np.clip(np.nan_to_num(v), 0, None))).astype(np.float32))


def _band(a, b: slice, h: int):
    """Rows b of an array that has a row for each of the frame's h rows; anything else (a number, a colour) as
    it is."""
    a = np.asarray(a)
    return a[b] if a.ndim >= 2 and a.shape[0] == h else a


def _winsor_add(s: dict, f: dict, wgt, c, sc, rows: int = PASS2_ROWS) -> None:
    """A frame's values pulled in to c +- WINSOR_CLAMP sc, added to the sums (a Winsorized pass). A few rows at
    a time, as _pass2_add, with the same operations and so the same result (#1200)."""
    rgb, good = f["rgb"], f["good"]
    h = good.shape[0]
    for r0 in range(0, h, rows):
        b = slice(r0, min(h, r0 + rows))
        cb, sb = _band(c, b, h), _band(sc, b, h)
        x = np.clip(rgb[b], cb - WINSOR_CLAMP * sb, cb + WINSOR_CLAMP * sb)
        g = good[b].astype(np.float32) * wgt
        s["sw"][b] += g
        gx = x * g[..., None]
        s["swx"][b] += gx
        s["swx2"][b] += gx * x


def _floor(fr: dict, job: dict) -> float:
    """The least spread a frame's values are judged against (see _pass2_add)."""
    floor = 0.5 * fr["noise_norm"]
    if job.get("noise_floor") == "frame":
        floor = max(floor, float(np.mean(fr.get("noise", [0.0]))) * fr["k"])
    return floor


def _pass2_winsor(s: dict, f: dict, fr: dict, wgt, job: dict, c, sc, n, t_table, rows: int = PASS2_ROWS) -> None:
    """Pass 2 with Winsorized sigma clipping: a value further from the Winsorized centre (in any colour) than its
    spread x the Student-t limit that stack.clip_sigma stands for (as in _pass2_add) is left out, where at least
    stack.min_clip_frames frames cover the pixel. A few rows at a time, with the same result (#1200)."""
    rgb, good = f["rgb"], f["good"]
    h = good.shape[0]
    floor = _floor(fr, job)
    least = job["min_clip_frames"]
    for r0 in range(0, h, rows):
        b = slice(r0, min(h, r0 + rows))
        nb = _band(n, b, h)
        df = np.clip(nb.astype(np.int32) - 1, 1, len(t_table) - 1)
        lim = (t_table[df] * np.sqrt(1 + 1 / np.maximum(nb, 1)))[..., None] * np.maximum(_band(sc, b, h), floor)
        out = (np.abs(rgb[b] - _band(c, b, h)) > lim).any(axis=2) & (nb >= least)
        keep = good[b] & ~out
        g = keep.astype(np.float32) * wgt
        s["sw"][b] += g
        s["swx"][b] += rgb[b] * g[..., None]
        s["nrej"][b] += good[b] & out


def _values(job: dict) -> dict:
    """Every frame's values on the rows (NaN where the frame has none there), for ESD: {"vals": (frames, rows,
    width, 3)}."""
    full = tuple(job["shape"])
    y0, y1 = job["rows"]
    vals = np.full((len(job["frames"]), y1 - y0, full[1], 3), np.nan, np.float32)
    for k, fr in enumerate(job["frames"]):
        f = _frame_on_rows(fr, job, y0, y1, False)
        vals[k][f["good"]] = f["rgb"][f["good"]]
        f = None
    return {"vals": vals}


def _esd_band(pool, accumulate_fn, chunks, base_job: dict, rows: tuple, esd_rows: int, workers: int, tick):
    """The band stacked with ESD: every frame's values for esd_rows rows at a time. Returns (stack, where it has
    values, rejected counts)."""
    y0, y1 = rows
    frames = [fr for c in chunks for fr in c]
    wts = np.array([fr["w"] for fr in frames], np.float64)
    floors = np.array([_floor(fr, base_job) for fr in frames], np.float32)
    parts = []
    for a in range(y0, y1, esd_rows):
        b = min(y1, a + esd_rows)
        vals = _gather_values(pool, accumulate_fn, chunks, base_job, (a, b), workers, tick)
        parts.append(esd_combine(vals, wts, floors, base_job["clip_sigma"], base_job["min_clip_frames"]))
        del vals
    st = np.concatenate([p[0] for p in parts])
    return st, np.isfinite(st[..., :1]), np.concatenate([p[1] for p in parts])


def _gather_values(pool, accumulate_fn, chunks, base_job: dict, rows: tuple, workers: int, tick) -> np.ndarray:
    """Every frame's values on the rows, in the chunks' order."""
    got = []

    def add(r):
        got.append(r["vals"])
        tick(f"ESD, rows {rows[0]}-{rows[1]}")
    in_order(pool, accumulate_fn, [{**base_job, "pass": "values", "frames": c, "rows": list(rows)} for c in chunks],
             workers, add, shared=True)
    return np.concatenate(got)


def _esd_limits(n: int, kappa: float) -> np.ndarray:
    """ESD's critical values lambda by how many values remain (Rosner 1983), at the same false-rejection rate per
    test as stack.clip_sigma (kappa) on normal noise, shared over the three colours."""
    from scipy import stats
    alpha = 2 * stats.norm.sf(kappa) / 3
    lam = np.full(max(n, 3) + 1, np.inf)
    for m in range(3, n + 1):
        t = stats.t.isf(alpha / (2 * m), m - 2)
        lam[m] = (m - 1) * t / np.sqrt((m - 2 + t * t) * m)
    return lam


def esd_combine(vals: np.ndarray, wts: np.ndarray, floors: np.ndarray, kappa: float, min_clip: int):
    """Generalized ESD over each pixel's values (vals: frames x rows x width x 3, NaN where a frame has none):
    up to ESD_MAX_SHARE of them, the value furthest from the mean of the rest (in units of their spread, or the
    frame's floor if that is more; the colour furthest out) is taken out, and the outliers are as many as the
    last step whose distance beat its critical value. Only where at least min_clip frames cover the pixel. Returns
    the weighted mean of the rest (NaN where none) and how many were rejected."""
    nf, h, w, _ = vals.shape
    v = vals.reshape(nf, h * w, 3).astype(np.float64)
    valid = np.isfinite(v[..., 0])
    n = valid.sum(axis=0)
    lam = _esd_limits(nf, kappa)
    steps = int(ESD_MAX_SHARE * nf)
    active = valid.copy()
    cand = np.zeros((max(steps, 1), h * w), np.int64)
    last = np.full(h * w, -1)
    idx = np.arange(h * w)
    vz = np.where(valid[..., None], v, 0.0)
    fl = floors.astype(np.float64)[:, None, None]
    for i in range(steps):
        m = active.sum(axis=0)
        can = (m >= max(3, min_clip)) & (i < np.floor(ESD_MAX_SHARE * n)) & (n >= min_clip)
        if not can.any():
            break
        a3 = active[..., None]
        with np.errstate(invalid="ignore", divide="ignore"):
            mean = (vz * a3).sum(axis=0) / m[:, None]
            sd = np.sqrt(((vz - mean) ** 2 * a3).sum(axis=0) / np.maximum(m - 1, 1)[:, None])
            z = (np.abs(vz - mean) / np.maximum(sd, fl)).max(axis=2)
        z[~active] = -np.inf
        j = z.argmax(axis=0)
        cand[i] = j
        beat = can & (z[j, idx] > lam[np.clip(m, 0, nf)])
        last[beat] = i
        active[j[can], idx[can]] = False
    rej = np.zeros_like(valid)
    for i in range(steps):
        on = last >= i
        rej[cand[i][on], idx[on]] = True
    keep = valid & ~rej
    wk = keep * wts[:, None]
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = (vz * wk[..., None]).sum(axis=0) / wk.sum(axis=0)[:, None]
    return mean.reshape(h, w, 3).astype(np.float32), rej.sum(axis=0).reshape(h, w).astype(np.uint16)


# --------------------------------------------------------------------------- per-frame work (worker processes)

def _starlight(z: np.ndarray) -> np.ndarray:
    """Where a frame holds starlight, outskirts included. z: its fine detail in units of the pixel noise. Smoothed
    over a star's core and over its outskirts, light too faint to see in one pixel stands out; each patch is
    widened by its smoothing."""
    import cv2
    out = np.zeros(z.shape, np.uint8)
    for sigma, wider in ((1.5, 3), (5.0, 7)):
        y = cv2.GaussianBlur(z, (0, 0), sigma)
        lo, mid = np.percentile(y[::3, ::3], [15.87, 50])
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * wider + 1, 2 * wider + 1))
        out |= cv2.dilate((y > mid + 4.0 * (mid - lo)).astype(np.uint8), k)
    return out.astype(bool)


def deband_rows(img: np.ndarray, mask: np.ndarray | None, segments: int = 8, scale: float = 32.0,
                min_ratio: float = 1.5, cache_dir: Path | None = None) -> tuple[np.ndarray, float]:
    """A DSLR's row banding, removed from one calibrated frame (a Bayer mosaic).

    Every sensor row is read out with its own small offset, which also drifts along the row.
    Averaged over frames it would mostly go -- unless the frames drifted along the rows without
    dithering: then each sky row sits on the same sensor row in every frame, and the banding
    stacks up as streaks that nothing after stacking can tell from the sky. So each frame's
    rows are measured on their own: per colour plane, the frame minus its smooth sky (stars with
    their faint outskirts left out: counted in, they darkened the sky along each bright star's rows), averaged over each eighth of the row, the eighths blended
    smoothly along the row; only the row-to-row part (what changes faster than ~scale px down the
    frame) is removed. Done only when the rows clearly differ more than their noise allows
    (min_ratio). Returns (frame, how far the rows stood out: their spread / what noise gives).

    cache_dir: when it is there (keep_deband() makes it for a run's stacks), the offsets measured are kept in it, by
    a digest of the frame, its mask and the settings, so the next
    load of the same calibrated frame (the stack measures it, then reads it in each pass and band) takes them
    instead of measuring again (#1263). They are kept only for exactly that frame, so the result is the same."""
    key = _deband_key(img, mask, segments, scale, min_ratio) if cache_dir is not None and Path(cache_dir).is_dir() \
        else None
    got = _deband_cached(cache_dir, key) if key else None
    if got is None:
        got = _deband_offsets(img, mask, segments, scale, min_ratio)
        if key:
            _deband_keep(cache_dir, key, got)
    offs, ratio = got
    if offs is None:
        return img, ratio
    import cv2
    h2, w2 = (img.shape[0] // 2) * 2, (img.shape[1] // 2) * 2
    field = cv2.resize(offs, (w2, h2), interpolation=cv2.INTER_LINEAR)
    out = img.astype(np.float32, copy=True)
    out[:h2, :w2] -= field
    if mask is not None:
        out[~mask] = 0.0
    return out, ratio


DEBAND_DIR = "_deband"          # in the calibration folder: the offsets kept during a stack (#1263)


def _deband_key(img, mask, segments, scale, min_ratio) -> str:
    """A digest of exactly what the offsets are measured from."""
    import hashlib
    h = hashlib.blake2b(digest_size=16)
    h.update(f"{img.shape}|{img.dtype}|{segments}|{scale}|{min_ratio}|{mask is None}".encode())
    h.update(np.ascontiguousarray(img).data)
    if mask is not None:
        h.update(np.packbits(mask).data)
    return h.hexdigest()


def _deband_cached(cache_dir: Path, key: str):
    """(offsets or None, ratio) kept for this frame, or None."""
    try:
        with np.load(Path(cache_dir) / f"{key}.npz") as z:
            offs = z["offs"] if z["offs"].size else None
            return offs, float(z["ratio"])
    except (OSError, KeyError, ValueError):
        return None


def _deband_keep(cache_dir: Path, key: str, got) -> None:
    """Keep the offsets. Another worker may write the same file: each writes its own and renames it."""
    offs, ratio = got
    try:
        tmp = Path(cache_dir) / f"{key}.{os.getpid()}.tmp.npz"
        np.savez(tmp, offs=offs if offs is not None else np.zeros(0, np.float32), ratio=np.float64(ratio))
        os.replace(tmp, Path(cache_dir) / f"{key}.npz")
    except OSError:
        pass


@contextlib.contextmanager
def keep_deband(cal_dir):
    """Inside, the row-banding offsets measured for a frame are kept for its next loads (deband_rows, #1263), in a
    folder of the calibration folder that is emptied first and removed at the end, also when the run stops."""
    folder = Path(cal_dir) / DEBAND_DIR
    shutil.rmtree(folder, ignore_errors=True)
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass                            # can't write there: measured each time, as before
    try:
        yield
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _deband_offsets(img: np.ndarray, mask: np.ndarray | None, segments: int, scale: float, min_ratio: float):
    """The row offsets to take out (rows x segments, before they are spread along the rows), or None when the rows
    don't stand out enough; and how far they stood out."""

    import cv2
    h, w = img.shape
    h2, w2 = (h // 2) * 2, (w // 2) * 2
    if h2 < 64 or w2 < 64:
        return None, 0.0
    hp = np.zeros((h2, w2), np.float32)
    ok = np.zeros((h2, w2), np.float32)
    detail = np.zeros((h2 // 2, w2 // 2), np.float32)
    sig = []
    for dy in (0, 1):
        for dx in (0, 1):
            p = img[dy:h2:2, dx:w2:2].astype(np.float32)
            v = mask[dy:h2:2, dx:w2:2] if mask is not None else np.ones(p.shape, bool)
            if v.sum() < 1000:
                return None, 0.0
            # nothing masked: nothing to fill (#1263); else the masked pixels at the plane's median
            fill = p if v.all() else np.where(v, p, np.float32(np.median(p[v], overwrite_input=True)))
            ph, pw = p.shape
            small = cv2.resize(fill, (max(1, pw // 8), max(1, ph // 8)), interpolation=cv2.INTER_AREA)
            bg = cv2.resize(cv2.GaussianBlur(cv2.medianBlur(small, 5), (0, 0), scale / 16),
                            (pw, ph), interpolation=cv2.INTER_LINEAR)
            r = p - bg
            s = _stars.robust_noise(np.where(v, r, np.nan)) or 1e-9
            sig.append(s)
            hp[dy::2, dx::2] = r
            ok[dy::2, dx::2] = (v & (np.abs(r) < 3 * s)).astype(np.float32)
            detail += np.where(v, np.clip(r / s, -4, 50), 0)
    ok *= np.repeat(np.repeat(~_starlight(detail / 4), 2, axis=0), 2, axis=1)
    edges = np.linspace(0, w2, segments + 1).astype(int)
    a = hp * ok
    offs = np.zeros((h2, segments), np.float32)
    cnt = np.zeros((h2, segments), np.float32)
    for k in range(segments):
        num = a[:, edges[k]:edges[k + 1]].sum(axis=1)
        n = ok[:, edges[k]:edges[k + 1]].sum(axis=1)
        offs[:, k] = num / np.maximum(n, 1)
        cnt[:, k] = n
    offs = _row_to_row(offs, cnt, scale / 2)
    expected = float(np.median(sig)) / math.sqrt(max(float(np.median(cnt)), 1.0))
    ratio = float(np.std(offs[cnt >= 20])) / max(expected, 1e-12) if (cnt >= 20).any() else 0.0
    return (None if ratio < min_ratio else offs), ratio


def _row_to_row(offs: np.ndarray, cnt: np.ndarray, slow: float) -> np.ndarray:
    """Only the row-to-row part of the rows' brightness (rows x segments; cnt: the pixels each comes from): what
    drifts slowly down the frame is sky (or the flat), not banding.

    A nebula's edges raise rows too (#1493). Two things tell them from banding. A row that lost most of its pixels in
    a segment, as too bright, is measured on what is left of the nebula: it takes the whole row's brightness instead.
    And a nebula goes on from row to row where banding jumps: a segment whose slow part (4 to `slow` rows) stands out
    more than its jumps explain loses that part as well."""
    import cv2
    full = np.maximum(np.median(cnt, axis=0), 20)
    own = np.clip((cnt / full - 0.25) / 0.25, 0, 1) * (cnt >= 20)
    if own.min() < 1:
        whole = (offs * cnt).sum(axis=1, keepdims=True) / np.maximum(cnt.sum(axis=1, keepdims=True), 1)
        offs = (own * offs + (1 - own) * whole).astype(np.float32)
    fast = 4.0
    smooth, smoother = (cv2.GaussianBlur(offs, (0, 0), sigmaX=0.01, sigmaY=s, borderType=cv2.BORDER_REFLECT)
                        for s in (fast, slow))
    jumps = np.diff(offs, axis=0).std(axis=0) / math.sqrt(2)
    # how much of rows that only jump is left between the two (Gaussians of the two widths, subtracted)
    left = math.sqrt((1 / fast + 1 / slow) / (2 * math.sqrt(math.pi)) - 2 / math.sqrt(2 * math.pi * (fast ** 2 + slow ** 2)))
    goes_on = (smooth - smoother).std(axis=0) > 1.5 * left * jumps
    return offs - np.where(goes_on, smooth, smoother)


def _load_calibrated(path: str, group: str, cal_dir: str, pattern: str | None = None, deband: bool = False):
    calib = _CALIBS.get(cal_dir)
    if calib is None:
        calib = _CALIBS[cal_dir] = Calibrator(Path(cal_dir))
    mosaic, meta = _frames.read_mosaic(Path(path))
    img, mask = calib.apply(mosaic, group, meta)
    meta["deband_ratio"] = None
    if deband:
        img, meta["deband_ratio"] = deband_rows(img, mask, cache_dir=Path(cal_dir) / DEBAND_DIR)
    if pattern:
        pat = _PATTERNS.get(pattern)
        if pat is None:
            _PATTERNS.clear()
            pat = _PATTERNS[pattern] = np.load(pattern).astype(np.float32)
        if pat.shape == img.shape:
            img -= pat
            if mask is not None:
                img[~mask] = 0.0
    return mosaic, meta, img, mask


_CALIBS: dict[str, Calibrator] = {}
_PATTERNS: dict[str, np.ndarray] = {}


_TP: dict[str, np.ndarray | None] = {}


def _throughput_small(cal_dir: str, group: str, f: int) -> np.ndarray | None:
    """The group's flat (mean of the colours, 1.0 = brightest), at 1/f resolution; None without a flat."""
    key = f"{cal_dir}|{group}|{f}"
    if key not in _TP:
        calib = _CALIBS.get(cal_dir) or Calibrator(Path(cal_dir))
        g = calib.describe(group)
        tp = None
        if g.get("flat"):
            flat = np.load(g["flat"]).astype(np.float32)
            h, w = (flat.shape[0] // f) * f, (flat.shape[1] // f) * f
            tp = flat[:h, :w].reshape(h // f, f, w // f, f).mean(axis=(1, 3))
            tp /= max(float(np.percentile(tp, 99)), 1e-6)
            tp = np.clip(tp, 0, 1.5).astype(np.float32)
        _TP[key] = tp
    return _TP[key]


# float16 holds up to 65504; the pattern step stores frames and residuals in it to save memory.
# Calibrated values go past that (a bright star divided by a vignetted flat), and a plain cast turns
# them into inf, then NaN. Values beyond this limit are marked unusable instead.
F16_LIMIT = 60000.0


def to_f16(a: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """`a` as float16 and a mask of the values that don't fit it (non-finite or beyond ±F16_LIMIT);
    those come back as 0 in the float16 array, never inf."""
    with np.errstate(invalid="ignore"):
        bad = ~(np.abs(a) <= F16_LIMIT)
    if bad.any():
        a = np.where(bad, np.float32(0), a)
    return a.astype(np.float16), bad


def pattern_frame(path: str, group: str, cal_dir: str, deband: bool = False):
    """One calibrated frame (float16 mosaic) and its usable-pixel mask, for the fixed-pattern estimate.
    Pixels too bright for float16 are left out of the mask (a star, not the sensor's pattern)."""
    try:
        _, meta, img, mask = _load_calibrated(path, group, cal_dir, deband=deband)
    except Exception:  # noqa: BLE001
        return None
    img16, bad = to_f16(img)
    if bad.any():
        mask = ~bad if mask is None else (mask & ~bad)
    return path, img16, mask


def nanmedian0(x: np.ndarray) -> np.ndarray:
    """np.nanmedian(x, axis=0) for float32, the same values several times as fast: sorted (NaN goes last), the
    middle of each pixel's values that count. NaN where a pixel has none, without a warning."""
    v = np.array(np.moveaxis(x, 0, -1), np.float32, order="C")
    v.sort(axis=-1)
    n = v.shape[-1] - np.isnan(v).sum(axis=-1)
    lo = np.take_along_axis(v, np.maximum(n - 1, 0)[..., None] // 2, -1)[..., 0]
    hi = np.take_along_axis(v, np.minimum(n // 2, v.shape[-1] - 1)[..., None], -1)[..., 0]
    with np.errstate(over="ignore", invalid="ignore"):
        return np.where(n % 2 == 1, lo, (lo + hi) / np.float32(2))


def fixed_pattern(res: list[np.ndarray], band: int = 128, run=map) -> np.ndarray:
    """Robust per-pixel mean over frames of their residuals (frame minus the sky), in sensor
    coordinates: per pixel, values far from the median of all frames (a star that wasn't
    fully modelled, a cosmic ray) are left out and the rest averaged. run: how to work through the bands of
    rows, such as a thread pool's map."""
    n = len(res)
    h, w = res[0].shape
    out = np.zeros((h, w), np.float32)

    def rows(r0: int) -> None:
        b = slice(r0, min(h, r0 + band))
        x = np.stack([a[b].astype(np.float32) for a in res])
        with np.errstate(invalid="ignore"):                 # pixels unusable in every frame: left at 0
            med = nanmedian0(x)
            dev = np.abs(x - med)
            sc = 1.4826 * nanmedian0(dev)
            keep = dev <= 3.0 * np.maximum(sc, 1e-6)
        cnt = keep.sum(axis=0)
        m = np.where(keep, x, 0.0).sum(axis=0) / np.maximum(cnt, 1)
        out[b] = np.where(cnt >= max(3, n // 3), m, 0.0)
    for _ in run(rows, range(0, h, band)):
        pass
    return np.nan_to_num(out)


def _pattern_pick(frames: list[dict], ss: dict) -> list[dict]:
    """Up to stack.pattern_frames frames spread evenly through the group (by path), each once."""
    order = sorted(frames, key=lambda f: f["path"])
    pick = [order[int(i)] for i in np.linspace(0, len(order) - 1, min(ss["pattern_frames"], len(order)))]
    return list({f["path"]: f for f in pick}.values())


def _read_pattern(pick: list[dict], load, group: str, workers: int, rep) -> dict:
    """The picked frames read in worker processes: {path: (image, mask)} in the pick's order (so
    they are summed in a fixed order), leaving out those that couldn't be read."""
    data = {}
    with _workers.pool(max_workers=workers, threads=_workers.THREADS) as pool:
        futs = [pool.submit(fn, *args) for fn, args in map(load, pick)]
        for done, fut in enumerate(as_completed(futs), 1):
            r = fut.result()
            if r is not None:
                data[r[0]] = (r[1], r[2])
            rep.progress(done, len(pick), f"{group}: measuring the sensor pattern", every_s=0)
    return {f["path"]: data[f["path"]] for f in pick if f["path"] in data}     # summed in a fixed order


PATTERN_BAND = 128         # rows that a thread adds up at a time


def _pattern_sky(data: dict, to_ref, shape: tuple, frames, rows) -> tuple[np.ndarray, np.ndarray]:
    """The sky: a clipped mean of these frames, registered (two passes over the frames in memory).
    Returns it and where at least half of them (and 3) cover it. frames, rows: the thread pools that warp the
    frames and add them up. The frames are added in their order, whichever is warped first."""
    h, w = shape
    s1 = np.zeros((h, w, 3), np.float32)
    s2 = np.zeros((h, w, 3), np.float32)
    nn = np.zeros((h, w), np.float32)
    bands = [slice(y, min(h, y + PATTERN_BAND)) for y in range(0, h, PATTERN_BAND)]

    def each_band(fn) -> None:
        for _ in rows.map(fn, bands):
            pass

    def add(warped) -> None:
        x, ok = warped

        def one(b):
            v = x[b]
            v[~ok[b]] = 0
            s1[b] += v
            s2[b] += v * v
            nn[b] += ok[b]
        each_band(one)
    in_order(frames, to_ref, list(data), frames.at_once, add)
    mean, sd = np.empty_like(s1), np.empty_like(s1)

    def spread(b):
        with np.errstate(invalid="ignore", divide="ignore"):
            mean[b] = s1[b] / nn[b][..., None]
            sd[b] = np.sqrt(np.maximum(s2[b] / nn[b][..., None] - mean[b] ** 2, 0))
        s1[b] = 0
    each_band(spread)
    s2 = None
    nn2 = np.zeros((h, w, 3), np.float32)

    def add_kept(warped) -> None:
        x, ok = warped

        def one(b):
            with np.errstate(invalid="ignore"):
                keep = ok[b][..., None] & (np.abs(x[b] - mean[b]) <= 2.5 * sd[b] + 1e-6)
            s1[b] += np.where(keep, x[b], 0)
            nn2[b] += keep
        each_band(one)
    in_order(frames, to_ref, list(data), frames.at_once, add_kept)

    def average(b):
        with np.errstate(invalid="ignore", divide="ignore"):
            mean[b] = np.nan_to_num(np.where(nn2[b] > 0, s1[b] / np.maximum(nn2[b], 1), mean[b]))
    each_band(average)
    return mean, nn >= max(3, len(data) // 2)


def _pattern_residual(f: dict, img, mask, sky, have, rbg, fshape: tuple, matrix: str, cm, overflow_nan: bool):
    """One frame minus the sky mapped back onto it (in its own brightness units), as a float16
    mosaic, NaN where unusable."""
    import cv2

    from . import lensmap
    inv = cv2.invertAffineTransform(np.asarray(f[matrix], np.float64))
    maps = lensmap.back_maps(f["m"], f["lens"], fshape) if matrix == "m" and f.get("lens") else None
    back = warp(sky, inv, fshape, "linear", maps)
    back -= rbg
    back /= np.float32(f["k"])
    back += np.asarray(f["bg"], np.float32)
    okb = warp_mask(have.astype(np.float32), inv, fshape, maps) > 0.999
    del maps
    r = img.astype(np.float32)
    for c in range(3):
        np.subtract(r, back[..., c], out=r, where=cm[c])
    del back
    bad = ~okb if mask is None else (~okb | ~mask)
    r[bad] = np.nan
    if overflow_nan:
        r16, too_big = to_f16(r)
        r16[too_big] = np.nan              # NaN (unusable), not 0, where it didn't fit (or was NaN)
        return r16
    return r.astype(np.float16)


def _pattern_threads(px: int, frames: int, requested: int, group: str, rep) -> int:
    """How many threads warp the pattern's frames: the workers setting, else as many as the processor and the
    free memory allow. A thread is part of this process, so it needs the memory of its frame and no more."""
    from . import resources
    return resources.plan("pattern_thread", px, min(requested, frames), cap=frames, reporter=rep,
                          what=f"{group}: sensor pattern", worker_bytes=resources.BYTES_PER_PX["pattern_thread"] * px,
                          parent_bytes=resources.PARENT_PER_PX["pattern_sky"] * px)


def measure_pattern(frames: list[dict], group: str, cal_dir: Path, shape: tuple, ref_bg, cfa, ss: dict,
                    workers: int, rep, load=None, matrix: str = "m",
                    overflow_nan: bool = True) -> tuple[np.ndarray | None, dict]:
    """The sensor's fixed pattern at every scale up to ~1/12 of the frame: what each frame
    has in common at the same *sensor* position once the sky (registered stack of these
    frames, mapped back onto each frame) is taken away. Stars and the nebula move with the
    sky, so they cancel; warm/cold pixels, dark residues and dust shadows a flat didn't
    match stay put on the sensor and are found. Needs frames that moved on the sensor.

    A tool's own frames (cometproc: each frame's comet left out, star-aligned): `load(f)` gives the
    worker's (function, arguments) for frame record f, the function returning (path, image, mask)
    or None; `matrix` names the record's alignment; overflow_nan=False keeps float16's own
    overflow (inf) where a residual doesn't fit (cometproc's), and pixels left out of every frame
    then raise no warning."""
    load = load or (lambda f: (pattern_frame, (f["path"], group, str(cal_dir), bool(ss.get("deband_frames", True)))))
    pick = _pattern_pick(frames, ss)
    by_path = {f["path"]: f for f in pick}
    data = _read_pattern(pick, load, group, workers, rep)
    if len(data) < ss["pattern_min_frames"]:
        return None, {"used": False, "reason": "too few frames could be read"}
    rbg = np.asarray(ref_bg, np.float32)
    h, w = shape
    fshape = next(iter(data.values()))[0].shape

    def to_ref(path):
        f = by_path[path]
        img, mask = data[path]
        rgb = demosaic(img.astype(np.float32), cfa)
        rgb -= np.asarray(f["bg"], np.float32)
        rgb *= np.float32(f["k"])
        rgb += rbg
        m = np.asarray(f[matrix], np.float64)
        maps = lens_maps(f, {"transform": matrix}, shape, 0, h)
        ok = warp_mask(mask if mask is not None else np.ones(fshape, bool), m, shape, maps) > 0.999
        return warp(rgb, m, shape, "linear", maps), ok

    from scipy import ndimage
    threads = _pattern_threads(max(h * w, fshape[0] * fshape[1]), len(data), int(ss.get("workers") or 0), group, rep)
    # one OpenCV thread for each warp: its last digits depend on how many share a picture
    with _workers.threads(threads) as frames, _workers.threads(threads) as rows, _workers.one_cv_thread():
        sky, have = _pattern_sky(data, to_ref, shape, frames, rows)
        # each frame minus the sky mapped back onto it (in its own brightness units), as a mosaic
        cm = channel_masks(fshape, cfa)

        def residual(path):
            img, mask = data[path]
            r = _pattern_residual(by_path[path], img, mask, sky, have, rbg, fshape, matrix, cm, overflow_nan)
            data[path] = None
            return r
        res = list(frames.map(residual, list(data)))
        pat = fixed_pattern(res, run=rows.map)
        del res
        # keep scales up to ~1/12 of the frame; larger, smooth differences are left to the
        # gradient matching (integrate) and background removal (finish)
        sig = fshape[1] / 24.0

        def fine(at):
            dy, dx = at
            plane = pat[dy::2, dx::2]
            plane -= ndimage.gaussian_filter(plane, sig / 2, mode="nearest")
        list(rows.map(fine, ((0, 0), (0, 1), (1, 0), (1, 1))))
    rms = float(1.4826 * np.median(np.abs(pat[::3, ::3])))
    return pat, {"used": True, "frames": len(data), "rms": rms}


def measure(path: str, group: str, cal_dir: str, max_stars: int, sat_level: float, star_sigma: float,
            aperture: float = 4.0, deband: bool = False, trail_opts: dict | None = None, sky: bool = False) -> dict:
    """Stars, sky and noise of one calibrated frame at half resolution; with trail_opts ({"sigma",
    "min_length"}), its satellite and plane trails too (astrocore.trails, full-resolution pixels); with sky,
    its sky in cells (astrocore.localnorm.sky_map), for local normalization and the sky cells file (_write_sky_cells)."""
    try:
        mosaic, meta, img, mask = _load_calibrated(path, group, cal_dir, deband=deband)
        dark_k = _CALIBS[cal_dir].last_dark_k
        rgb = _frames.superpixel(img, meta["cfa"])
        lum = rgb.mean(axis=2)
        lev = _frames.cell_max(raw_level(mosaic, meta))
        valid = None
        if mask is not None:
            h, w = (mask.shape[0] // 2) * 2, (mask.shape[1] // 2) * 2
            mm = mask[:h, :w]
            valid = mm[0::2, 0::2] & mm[0::2, 1::2] & mm[1::2, 0::2] & mm[1::2, 1::2]
        st = _stars.detect(lum, sigma=star_sigma, max_stars=max_stars, saturation=sat_level, raw_level=lev,
                           valid=valid)
        sample = (slice(None, None, 3), slice(None, None, 3))
        vs = valid[sample] if valid is not None else None
        bg, noise, noise8 = [], [], []
        v8 = (_frames.block_mean(valid.astype(np.float32), 4) > 0.99) if valid is not None else None
        for c in range(3):
            ch = rgb[..., c]
            v = ch[sample][vs] if vs is not None else ch[sample].ravel()
            bg.append(float(np.median(v)))
            noise.append(_stars.robust_noise(np.where(valid, ch, np.nan) if valid is not None else ch))
            b8 = _frames.block_mean(ch, 4)        # 8x8 full-resolution pixels: comparable with the stack
            noise8.append(_stars.robust_noise(np.where(v8, b8, np.nan) if v8 is not None else b8))
        shape = _stars.shape_stats(st)
        # one fixed aperture for every frame of the group, so brightness ratios don't depend on
        # how large each star looked when detected
        st["aflux"] = _stars.aperture_flux(lum, st["x"], st["y"], aperture)
        found = _find_trails(lum, valid, rgb, trail_opts)
        if sky:
            from . import localnorm
            found["sky_map"] = localnorm.sky_map(rgb, valid)
        return {**found, "path": path, "ok": True, "stars": {k: (v.tolist() if isinstance(v, np.ndarray) else v)
                                                    for k, v in st.items()},
                "bg": bg, "noise": noise, "noise8": noise8, "noise_lum": float(st["noise"]), "fwhm": 2 * shape["fwhm"],
                "elong": shape["elong"], "shape": list(img.shape), "cfa": meta["cfa"], "dark_k": dark_k,
                "binned": int(meta.get("binned", 1)), "deband": meta.get("deband_ratio")}
    except Exception as e:  # noqa: BLE001
        return {"path": path, "ok": False, "error": f"{type(e).__name__}: {e}"}


def _find_trails(lum: np.ndarray, valid, rgb: np.ndarray, opts: dict | None) -> dict:
    """A frame's trails (full resolution) and, when it has some, a thumbnail for trails.jpg. A failed
    search costs the frame nothing: it is noted and the frame stacked as before."""
    if opts is None:
        return {}
    from . import trails as _trails
    try:
        found = _trails.detect(lum, valid, sigma=float(opts.get("sigma", _trails.SIGMA)),
                               min_length=float(opts.get("min_length", _trails.MIN_LENGTH)),
                               protect=opts.get("protect", ()))
    except Exception as e:  # noqa: BLE001
        return {"trails": [], "trail_error": f"{type(e).__name__}: {e}"}
    out = {"trails": _trails.to_full(found)}
    if found:
        out["trail_thumb"], out["trail_f"] = _trails.thumb(rgb)
    return out


def trail_options(ss: dict) -> dict | None:
    """stack.trails / trail_sigma / trail_min_length as detect's options; None when the search is off."""
    from . import trails as _trails
    mode = str(ss.get("trails", "mask")).lower()
    if mode not in _trails.MODES or mode == "off":
        return None
    return {"mode": mode, "sigma": float(ss.get("trail_sigma", _trails.SIGMA)),
            "min_length": float(ss.get("trail_min_length", _trails.MIN_LENGTH))}


def trail_mode(ss: dict) -> str:
    from . import trails as _trails
    mode = str(ss.get("trails", "mask")).lower()
    return mode if mode in _trails.MODES else "mask"


def _t_thresholds(kappa: float, max_df: int = 512) -> np.ndarray:
    """Student-t quantiles by degrees of freedom, for the same false-rejection rate as a
    kappa-sigma clip on Gaussian noise, shared over the three colours (a pixel is rejected
    if any colour is out)."""
    from scipy import stats
    tail = 2 * stats.norm.sf(kappa) / 3            # two-sided, per colour
    df = np.arange(max_df, dtype=np.float64)
    df[0] = 1
    return stats.t.isf(tail / 2, df)


def lens_maps(fr: dict, job: dict, full, y0: int, y1: int):
    """astrocore.lensmap's maps for output rows y0..y1, for a frame with a lens model (fr["lens"], an offset to
    its star alignment fr["m"]); None for the others."""
    if fr.get("lens") is None or job.get("transform", "m") != "m":
        return None
    from . import lensmap
    return lensmap.maps(fr["m"], fr["lens"], full[1], y0, y1)


def trail_rows(fr: dict, job: dict, field: np.ndarray, m, full, y0: int, y1: int, maps=None) -> np.ndarray | None:
    """Output rows y0..y1 that the frame's trails cover (job["trail_mask"] on and the frame has some),
    else None. The mask is made in the frame's sensor pixels and mapped like the frame."""
    if not (job.get("trail_mask") and fr.get("trails")):
        return None
    from . import trails as _trails
    t = _trails.mask(fr["trails"], field.shape) & field
    return mask_rows(t, m, full, y0, y1, 0.001, maps)


def normalise_frame(rgb: np.ndarray, fr: dict, ref_bg) -> np.ndarray:
    """A frame's brightness matched to the reference's: x k (stack.normalise), then the reference's sky level per
    colour, or with local normalization (fr["ln"], astrocore.localnorm) the reference's sky place by place."""
    k = np.float32(fr["k"])
    if fr.get("ln") is not None:
        from . import localnorm
        return localnorm.apply(rgb, fr["ln"], k)
    return (rgb - np.asarray(fr["bg"], np.float32)) * k + np.asarray(ref_bg, np.float32)


_MASKS: dict[str, np.ndarray] = {}


def _circle(mask: np.ndarray, x: float, y: float, r: float) -> None:
    h, w = mask.shape
    x0, x1 = max(0, int(x - r)), min(w, int(x + r) + 2)
    y0, y1 = max(0, int(y - r)), min(h, int(y + r) + 2)
    if x0 >= x1 or y0 >= y1:
        return
    yy, xx = np.ogrid[y0:y1, x0:x1]
    mask[y0:y1, x0:x1] |= (xx - x) ** 2 + (yy - y) ** 2 <= r * r


def exclusion(fr: dict, shape: tuple[int, int]) -> np.ndarray | None:
    """Pixels of this frame (sensor coordinates) to leave out of the stack: circles (fr["excl_circles"],
    [x, y, r] each: cometproc's comet) and/or a mask in the reference's coordinates (fr["excl_starmask"], an
    npz with "mask", mapped back through fr["m_star"]: cometproc's stars). None when there are none."""
    ex = None
    for x, y, r in fr.get("excl_circles", []):
        if ex is None:
            ex = np.zeros(shape, bool)
        _circle(ex, x, y, r)
    sm = fr.get("excl_starmask")
    if sm and fr.get("m_star") is not None:
        import cv2
        m = _MASKS.get(sm)
        if m is None:
            from .render import load_npz
            _MASKS.clear()
            m = _MASKS[sm] = load_npz(sm)["mask"].astype(np.float32)
        inv = cv2.invertAffineTransform(np.asarray(fr["m_star"], np.float64))
        back = warp_mask(m, inv, shape) > 0.25
        ex = back if ex is None else (ex | back)
    return ex


def _sums(shape, pass2: bool, job: dict, full) -> dict:
    """The sums a pass adds frames into (see accumulate)."""
    h, w = full
    sdt = np.float64 if job.get("precision", "double") == "double" else np.float32
    s = {"sw": np.zeros(shape, np.float32), "swx": np.zeros(shape + (3,), sdt)}
    if job.get("pass") == 3:                       # a Winsorized pass (#204)
        s["swx2"] = np.zeros(shape + (3,), sdt)
        return s
    if pass2:
        s["nrej"] = np.zeros(shape, np.uint16)
        return s
    s.update(swx2=np.zeros(shape + (3,), sdt), swsat=np.zeros(shape, np.float32),
             swcov=np.zeros(shape, np.float32), ncount=np.zeros(shape, np.uint16))
    if job.get("exclusions"):
        s["swex"] = np.zeros(shape, np.float32)
    # how much light the optics delivered at each stack pixel (the flat, mapped like the frame,
    # at 1/8 resolution): vignetted corners are noisier after flat-fielding
    if not job.get("exclusions"):
        s["swtp"] = np.zeros((h // 8 + 1, w // 8 + 1), np.float32) if job.get("small_maps", True) else None
    if job.get("trail_mask"):
        s["ntrail"] = np.zeros(shape, np.uint16)
    if job.get("anim_scale"):
        s["anim"] = {}
    return s


def _load_frame(fr: dict, job: dict):
    """A frame calibrated for the stack: (meta, img, field, use, sat). field: its usable pixels;
    use: field without its exclusions (job["exclusions"]); sat: its saturated pixels, grown by one."""
    import cv2
    group = fr.get("group", job.get("group"))
    pattern = job["patterns"].get(group) if "patterns" in job else job.get("pattern")
    mosaic, meta, img, mask = _load_calibrated(fr["path"], group, job["cal_dir"], pattern,
                                               deband=bool(job.get("deband")))
    field = mask if mask is not None else np.ones(img.shape, bool)
    ex = exclusion(fr, img.shape) if job.get("exclusions") else None
    use = field & ~ex if ex is not None else field
    sat = raw_level(mosaic, meta) >= job["sat_level"]
    sat = cv2.dilate(sat.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    return meta, img, field, use, sat


def _add_throughput(swtp, job: dict, m, wgt, lens: dict | None = None) -> None:
    """The group's flat (astrocore.calibrate), mapped like the frame at 1/8 resolution, added to swtp."""
    import cv2
    f8 = 8
    tp = _throughput_small(job["cal_dir"], job["group"], f8)
    if tp is None:
        return
    ms = np.asarray(m, np.float64).copy()
    # the same mapping for pixel centres at 1/f8 resolution
    ms[:, 2] = (ms[:, 2] + 0.5 + 0.5 * (f8 - 1) * (ms[:, 0] + ms[:, 1])) / f8 - 0.5
    if lens is not None:
        from . import lensmap
        maps = lensmap.maps(ms, lensmap.resized(lens, 1 / f8, 1 / f8), swtp.shape[1], 0, swtp.shape[0])
        swtp += warp_mask(tp, ms, swtp.shape, maps) * wgt
        return
    swtp += cv2.warpAffine(tp, ms, (swtp.shape[1], swtp.shape[0]), flags=cv2.INTER_LINEAR,
                           borderMode=cv2.BORDER_CONSTANT, borderValue=0) * wgt


def _add_animation(anim: dict, job: dict, fr: dict, f: dict, wgt) -> None:
    """A frame added to its animation bin's sums (cometproc's stack.animation): its pixels at job["anim_scale"],
    star-aligned with everything but saturation, comet-aligned with its exclusions left out too. In a band
    the whole frame is warped again for it (f["src"]: the frame before warping)."""
    import cv2
    full = tuple(job["shape"])
    h, w = full
    s = job["anim_scale"]
    size = (max(1, int(w * s)), max(1, int(h * s)))
    if f["whole"]:
        a_rgb, a_good, a_unsat = f["rgb"], f["good"], f["unsat"]
    else:                                  # a band: the animation needs the whole frame
        field, use, sat, m_full = f["field"], f["use"], f["sat"], f["m"]
        a_rgb = warp(f["src"], m_full, full, job["interp"])
        a_unsat = mask_rows(field & ~sat, m_full, full, 0, h, 0.999)
        a_good = a_unsat
        if use is not field:
            a_cov = mask_rows(field, m_full, full, 0, h, 0.999)
            a_good = a_unsat & ~(a_cov & mask_rows(field & ~use, m_full, full, 0, h, 0.001))
    ga = (a_good if job["transform"] == "m_comet" else a_unsat).astype(np.float32)
    a_x = cv2.resize(a_rgb * ga[..., None], size, interpolation=cv2.INTER_AREA)
    a_w = cv2.resize(ga, size, interpolation=cv2.INTER_AREA)
    b = int(fr["bin"])
    if b in anim:
        anim[b][0] += a_x * wgt
        anim[b][1] += a_w * wgt
    else:
        anim[b] = [a_x * wgt, a_w * wgt]


def _pass1_add(s: dict, f: dict, wgt) -> None:
    """A frame added to pass 1's sums: weights, values and squares where it is good, its footprint, its
    saturated pixels (not where it was left out anyway: a saturated comet centre masked out of the star stack
    is not a saturated star), what was left out, and its trail pixels."""
    rgb, good, cov, unsat, exw, tw = f["rgb"], f["good"], f["cov"], f["unsat"], f["exw"], f["tw"]
    g = good.astype(np.float32) * wgt
    s["sw"] += g
    gx = rgb * g[..., None]
    s["swx"] += gx
    s["swx2"] += gx * rgb
    s["swcov"] += cov.astype(np.float32) * wgt
    if exw is not None:
        s["swsat"] += (cov & ~unsat & ~exw).astype(np.float32) * wgt
        s["swex"] += exw.astype(np.float32) * wgt
    else:
        s["swsat"] += (cov & ~unsat).astype(np.float32) * wgt
    s["ncount"] += good
    if "ntrail" in s and tw is not None:
        s["ntrail"] += (unsat & tw) if exw is None else (unsat & tw & ~exw)


def _pass2_add(s: dict, f: dict, fr: dict, wgt, job: dict, p: tuple, t_table, rows: int = PASS2_ROWS) -> None:
    """A frame added to pass 2's sums where it isn't an outlier against the other frames.

    Leave-one-out test: with the frame's own value inside the mean and spread, a single outlier can never lie
    more than (N-1)/sqrt(N) sigma out (2.3 sigma for 7 frames), so a 3-sigma clip would never fire in small
    stacks. Half the frame's normalised noise is the least deviation that counts (a guard against a spread
    that came out ~0 by chance); with job["noise_floor"] = "frame" (cometproc) its own noise (fr["noise"]) x k
    when that is more, so noisy frames (short exposures scaled up) are not thrown out piecemeal just for
    being noisy.

    Done `rows` rows at a time, in arrays made once and reused (#1200): the same operations in the same order as
    the whole-band arithmetic it replaced (m_o = (swx - gw x) / w_o, v_o = (swx2 - gw x x) / w_o - m_o^2, ...), so
    the same bytes, NaN pixels included."""
    rgb, good = f["rgb"], f["good"]
    p_sw, p_swx, p_swx2, p_n = p
    floor = _floor(fr, job)
    h, w = good.shape
    out = np.zeros((h, w), bool)
    least = job["min_clip_frames"] - 1
    top = len(t_table) - 1
    x_buf, a_buf, m_buf, v_buf = (np.empty((rows, w, 3), np.float64) for _ in range(4))
    with np.errstate(invalid="ignore", divide="ignore"):
        for r0 in range(0, h, rows):
            b = slice(r0, min(h, r0 + rows))
            k = b.stop - r0
            x, a, m_o, v_o = x_buf[:k], a_buf[:k], m_buf[:k], v_buf[:k]
            x[...] = rgb[b]
            gb = good[b]
            gw = np.where(gb, wgt, 0.0)[..., None]
            w_o = np.asarray(p_sw[b], np.float64)[..., None] - gw
            n_o = np.asarray(p_n[b], np.float64) - gb
            np.multiply(gw, x, out=a)                       # gw x
            np.subtract(p_swx[b], a, out=m_o)
            m_o /= w_o                                      # the others' mean
            a *= x                                          # gw x x
            np.subtract(p_swx2[b], a, out=v_o)
            v_o /= w_o
            np.multiply(m_o, m_o, out=a)
            v_o -= a                                        # the others' variance
            v_o *= (n_o / np.maximum(n_o - 1, 1))[..., None]
            # a new value around the others' mean follows Student's t with n-1 degrees of
            # freedom, scaled by sqrt(1 + 1/n): thresholds that reject as rarely as kappa sigma would
            df = np.clip(n_o - 1, 1, top).astype(np.int32)
            fac = t_table[df] * np.sqrt(1 + 1 / np.maximum(n_o, 1))
            np.nan_to_num(v_o, copy=False)
            np.maximum(v_o, 0, out=v_o)
            np.sqrt(v_o, out=v_o)
            np.maximum(v_o, floor, out=v_o)
            v_o *= fac[..., None]                           # the limit
            x -= m_o
            np.abs(x, out=x)
            out[b] = (x > v_o).any(axis=2) & (n_o >= least)
    keep = good & ~out
    for r0 in range(0, h, rows):
        b = slice(r0, min(h, r0 + rows))
        g = keep[b].astype(np.float32) * wgt
        s["sw"][b] += g
        s["swx"][b] += rgb[b] * g[..., None]
    s["nrej"] += good & out


def _frame_on_rows(fr: dict, job: dict, y0: int, y1: int, anim: bool) -> dict:
    """One frame, calibrated, brightness-matched and warped onto the output rows y0..y1, with its masks there:
    cov (its footprint), unsat (not saturated), exw (left out: job["exclusions"]), good, tw (its trails)."""
    full = tuple(job["shape"])
    meta, img, field, use, sat = _load_frame(fr, job)
    rgb = demosaic(img, meta["cfa"])
    img = None
    rgb = normalise_frame(rgb, fr, job["ref_bg"])
    m = np.asarray(fr[job.get("transform", "m")], np.float64)
    whole = y0 == 0 and y1 == full[0]
    src = rgb if (anim and not whole and fr.get("bin") is not None) else None   # the whole frame, for the animation
    maps = lens_maps(fr, job, full, y0, y1)
    rgb = warp_rows(rgb, m, full, y0, y1, job["interp"], maps)
    cov = mask_rows(field, m, full, y0, y1, 0.999, maps)
    unsat = mask_rows(field & ~sat, m, full, y0, y1, 0.999, maps)
    exw = cov & mask_rows(field & ~use, m, full, y0, y1, 0.001, maps) if use is not field else None   # left out
    good = unsat & ~exw if exw is not None else unsat
    # satellite and plane trails (astrocore.trails): left out of this frame, not counted as saturated
    tw = trail_rows(fr, job, field, m, full, y0, y1, maps)
    if tw is not None:
        good = good & ~tw
    return {"rgb": rgb, "cov": cov, "unsat": unsat, "exw": exw, "good": good, "tw": tw, "m": m, "whole": whole,
            "src": src, "field": field, "use": use, "sat": sat}


def accumulate(job: dict) -> dict:
    """Pass 1 (sums for mean and spread) or pass 2 (clipped sums) over a chunk of frames: the per-frame loop of
    deepskyproc's and cometproc's stacks.

    job["rows"] = [y0, y1]: only those output rows are warped and summed (a band, see two_pass). Options, all
    left out for deepskyproc's stack:
      transform    the frame's matrix to use (default "m"; cometproc: "m_star" or "m_comet")
      patterns     {group: fixed-pattern file} for frames of several groups (fr["group"]), else job["pattern"]
      exclusions   leave out each frame's exclusion (astrocore.stack.exclusion: cometproc's comet or stars), not
                   counted as saturated; pass 1 adds swex, the weight left out
      small_maps   the 1/8-resolution throughput map swtp (default on; None when off; never with exclusions)
      noise_floor  "frame": a frame's own noise sets the least deviation pass 2 clips (cometproc)
      precision    "double" (default) or "single" sums
      trail_mask   leave trails out; pass 1 adds ntrail
      anim_scale   pass 1 also sums each frame (fr["bin"]) into its animation bin at this scale (cometproc)."""
    full = tuple(job["shape"])
    if job["pass"] == "values":          # ESD (#204): every frame's values, not sums
        return _values(job)
    y0, y1 = job.get("rows") or (0, full[0])
    pass2 = job["pass"] == 2
    winsor = job.get("rejection") == "winsorized" and job["pass"] in (2, 3)
    s = _sums((y1 - y0, full[1]), pass2, job, full)
    p = cs = None
    if pass2:
        # pass-1 sums, so each frame can be compared with the mean and spread of the *other* frames
        p = tuple(np.load(job[k], mmap_mode="r") for k in ("sw_file", "swx_file", "swx2_file", "n_file"))
    if winsor:                           # the Winsorized centre and spread so far
        cs = (np.load(job["centre_file"]), np.load(job["scale_file"]))
    t_table = _t_thresholds(job["clip_sigma"]) if pass2 else None
    for fr in job["frames"]:
        f = None                         # the previous frame's arrays go before the next one is read
        f = _frame_on_rows(fr, job, y0, y1, "anim" in s)
        wgt = np.float32(fr["w"])
        if job["pass"] == 3:
            _winsor_add(s, f, wgt, *cs)
            continue
        if pass2:
            if winsor:
                _pass2_winsor(s, f, fr, wgt, job, *cs, p[3], t_table)
            else:
                _pass2_add(s, f, fr, wgt, job, p, t_table)
            continue
        if s.get("swtp") is not None:
            _add_throughput(s["swtp"], job, f["m"], wgt, fr.get("lens"))
        _pass1_add(s, f, wgt)
        if "anim" in s and fr.get("bin") is not None:
            _add_animation(s["anim"], job, fr, f, wgt)
    if "anim" in s:
        s["anim"] = {b: (v[0].astype(np.float32), v[1].astype(np.float32)) for b, v in s["anim"].items()}
    return s


# --------------------------------------------------------------------------- one group

def _read_manifest(out: Path) -> list[dict]:
    with open(layout.at(out, "manifest.csv"), newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


# astrocore's own stack (accumulate / stack_group, used by deepskyproc), bytes per sensor pixel, measured with made-up
# 12-megapixel frames through the real code; see resources.band_memory
STACK_MEMORY = {"worker_fixed": 62.0, "worker_band": 82.0, "parent_loop_fixed": 28.0, "parent_loop_band": 120.0,
                "parent_pictures": 108.0, "result": 64.0}


def _measure_group(cal_dir, gen, group, paths, rep, rows, ss, star_sigma):
    """Step 1: every frame measured (stars, background, noise), in the frames' order."""
    from .inventory import manifest_pixels
    from .resources import plan
    # 1. measure (aperture: twice the group's typical star FWHM, in half-resolution pixels)
    fw = [_f(r.get("fwhm_px")) for r in rows]
    fw = [x for x in fw if math.isfinite(x)]
    aperture = float(np.clip(np.median(fw) if fw else 6.0, 6.0, 50.0))     # 2 x FWHM/2
    meas: dict[str, dict] = {}
    t_opts = trail_options(ss)
    workers = plan("measure", manifest_pixels(rows), gen["workers"], cap=len(paths) or None,
                   reporter=rep, what=f"{group}: measuring")
    with _workers.pool(max_workers=workers, threads=_workers.THREADS) as pool:
        futs = [pool.submit(measure, p, group, str(cal_dir), ss["max_stars"], ss["saturation_level"], star_sigma,
                            aperture, bool(ss.get("deband_frames", True)), t_opts, True) for p in paths]
        for done, fut in enumerate(as_completed(futs), 1):
            r = fut.result()
            meas[r["path"]] = r
            rep.progress(done, len(paths), f"{group}: measuring")
    meas = {p: meas[p] for p in paths if p in meas}     # in the frames' order, not the workers'
    left_out = {p: m["error"] for p, m in meas.items() if not m["ok"]}
    ok = [meas[p] for p in paths if meas[p]["ok"]]
    for m in ok:
        m["stars"] = {k: (np.asarray(v) if isinstance(v, list) else v) for k, v in m["stars"].items()}
    return left_out, meas, ok, t_opts


def _register_group(left_out, ok, ref, shape, ss, t_opts):
    """Steps 3-4: each frame registered on the reference, and its brightness matched (photometry)."""
    # 3. register, 4. photometry
    frames = []
    for m in ok:
        if m is ref:
            res = {"ok": True, "m": np.array([[1.0, 0, 0], [0, 1.0, 0]]), "matches": m["stars"]["count"], "rms": 0.0,
                   "scale": 1.0, "rotation": 0.0, "pairs": np.column_stack([np.arange(m["stars"]["count"])] * 2)}
        else:
            res = _match_frame(m, ref, ss)
        if not res["ok"]:
            left_out[m["path"]] = f"not aligned: {res.get('reason', '')}"
            continue
        if tuple(m["shape"]) != shape:
            left_out[m["path"]] = f"image size {m['shape']} differs from the reference {list(shape)}"
            continue
        m_full, lens = to_full_res(res["m"]), {}
        if m is not ref and ss.get("distortion", "auto") != "off":
            res, m_full, lens = _bend(res, m_full, m, ref, shape, ss)
        pairs = res["pairs"]
        sa, sb = m["stars"], ref["stars"]
        fa, fb = sa["aflux"][pairs[:, 0]], sb["aflux"][pairs[:, 1]]
        use = (~sa["sat"][pairs[:, 0]]) & (~sb["sat"][pairs[:, 1]]) & np.isfinite(fa) & np.isfinite(fb) & \
              (fa > 0) & (fb > 0)
        pr = pairs[use]
        pr = pr[np.argsort(-sb["aflux"][pr[:, 1]])][:60]
        if ss["normalise"] == "stars" and len(pr) >= 5:
            k = float(np.median(sb["aflux"][pr[:, 1]] / sa["aflux"][pr[:, 0]]))
        else:
            k = float(np.median(ref["noise"]) / max(np.median(m["noise"]), 1e-9)) if ss["normalise"] == "background" else 1.0
        if not (0.05 < k < 20):
            left_out[m["path"]] = f"brightness ratio to the reference {k:.3g} (cloud?)"
            continue
        frames.append({"path": m["path"], "m": m_full.tolist(), **lens, "k": k, "bg": m["bg"],
                       **_local_norm(m, ref, m_full, k, ss),
                       "noise_norm": float(np.median(m["noise"])) * k, "matches": res["matches"],
                       "rms_px": 2 * res["rms"], "rotation": res["rotation"], "scale": res["scale"],
                       "fwhm": m["fwhm"], "elong": m.get("elong"), "stars": _found(m),
                       "dark_k": m.get("dark_k"),
                       "banding": m.get("deband"), **({"trails": m.get("trails", [])} if t_opts else {})})
    return frames


def full_xy(stars: dict) -> np.ndarray:
    """Star positions measured on 2x2 superpixels, in full-resolution pixels (N x 2)."""
    return 2.0 * np.column_stack([stars["x"], stars["y"]]) + 0.5


def _bend(res: dict, m_full: np.ndarray, m: dict, ref: dict, shape, ss: dict) -> tuple[dict, np.ndarray, dict]:
    """The lens distortion between a frame's framing and the reference's (astrocore.lensmap), when its stars show
    one: the match with its pairs and error over them, the matrix, and {"lens": model}; else all as they were."""
    from . import lensmap
    got = lensmap.fit(full_xy(m["stars"]), full_xy(ref["stars"]), m_full, m["shape"], shape, ss["match_tol_px"])
    if got["lens"] is None:
        return res, m_full, {}
    mm = got["m"]
    return ({**res, "pairs": got["pairs"], "matches": len(got["pairs"]), "rms": got["rms"] / 2,
             "scale": _stars.scale_of(mm), "rotation": _stars.rotation_of(mm)}, mm, {"lens": got["lens"]})


def _distortion_report(group: str, frames: list[dict], ss: dict, rep) -> dict:
    """The report's distortion: how many frames needed a lens model, and how far it moves stars at most."""
    if ss.get("distortion", "auto") == "off":
        return {"mode": "off"}
    bent = [f["lens"]["max_px"] for f in frames if f.get("lens")]
    if bent:
        rep.info(f"{group}: the lens draws {len(bent)} of {len(frames)} frames differently from the reference (up to "
                 f"{max(bent):.1f} px at the edges, from the framing having moved): corrected")
    return {"mode": "auto", "frames": len(bent), "largest_px": max(bent) if bent else 0.0}


def _local_norm(m: dict, ref: dict, mm, k: float, ss: dict) -> dict:
    """With stack.local_normalization, the frame's sky surface against the reference's (astrocore.localnorm):
    {"ln": surface, "ln_spread": how much it varies, as a share of the sky}; {} when off or not possible."""
    from . import localnorm
    if "sky_map" not in m or "sky_map" not in ref:
        return {}
    surf = localnorm.correction(m["sky_map"], ref["sky_map"], mm, k, ss.get("local_normalization", "off"))
    if surf is None:
        return {}
    return {"ln": surf, "ln_spread": localnorm.spread(surf, float(np.median(ref["bg"])))}


WEIGHT_FORMULAS = {
    "noise": "w = (noise_best / noise)^2",
    "quality": "w = (noise_best / noise)^2 x (fwhm_best / fwhm)^2 x (elong_best / elong) x min(1, stars / stars_median)",
    "equal": "w = 1",
}


UNEVEN = 1.7                 # stack.weights "auto": quality weights when the median star covers this many times the sky
                             # that the best quarter's does
UNEVEN_MIN = 12              # ... in a group of at least this many frames: among a few, scatter alone makes a best one


def unevenness(fwhm, elong) -> dict | None:
    """How far a group's usual frame is from its best ones: the sky that a star covers (FWHM^2 x elongation),
    the median frame's against the median of the best quarter. {"ratio", "fwhm", "elong", "best_fwhm",
    "best_elong"}, or None with fewer than UNEVEN_MIN measured frames."""
    fw, el = np.asarray(fwhm, float), np.asarray(elong, float)
    good = np.isfinite(fw) & (fw > 0) & np.isfinite(el) & (el > 0)
    if good.sum() < UNEVEN_MIN:
        return None
    fw, el = fw[good], np.maximum(el[good], 1.0)
    area = fw ** 2 * el
    best = np.argsort(area, kind="stable")[:max(3, len(area) // 4)]
    return {"ratio": round(float(np.median(area) / np.median(area[best])), 3),
            "fwhm": round(float(np.median(fw)), 2), "elong": round(float(np.median(el)), 2),
            "best_fwhm": round(float(np.median(fw[best])), 2), "best_elong": round(float(np.median(el[best])), 2)}


def _auto_method(frames: list[dict]) -> tuple[str, dict]:
    """stack.weights "auto": "quality" for a group whose usual frame is much softer or longer than its best
    ones, else "noise"; with the numbers and the reason for report.json."""
    un = unevenness([_f(f.get("fwhm")) for f in frames], [_f(f.get("elong")) for f in frames])
    if un is None:
        return "noise", {"asked": "auto", "why": f"fewer than {UNEVEN_MIN} measured frames"}
    if un["ratio"] < UNEVEN:
        return "noise", {"asked": "auto", "unevenness": un, "why": "the frames' stars are about alike"}
    return "quality", {"asked": "auto", "unevenness": un,
                       "why": f"the usual star covers {un['ratio']:.1f} times the sky that the best quarter's does"}


def _weights_line(group: str, info: dict, rep) -> None:
    """A log line when "auto" chose the quality weights."""
    un = info.get("unevenness")
    if info.get("asked") == "auto" and info["method"] == "quality":
        rep.info(f"{group}: an uneven group: half the frames' stars are {un['fwhm']:.1f} px or more across (elongation "
                 f"{un['elong']:.2f}), the best quarter's {un['best_fwhm']:.1f} px ({un['best_elong']:.2f}); sharper and "
                 "rounder frames count for more (stack.weights: auto chose quality)")


def frame_weights(frames: list[dict], method: str = "noise") -> tuple[np.ndarray, dict]:
    """Each frame's weight in the stack, the best frame at 1, and what went into it for report.json.

    frames are dicts with noise_norm (the noise after brightness normalisation) and, for "quality",
    fwhm (px), elong (major / minor axis) and stars (how many were found).
    - "noise": 1/noise^2, the weighting that gives the lowest noise for equally sharp frames.
    - "quality": a faint star's signal-to-noise squared, which is what the stack's depth goes by. The
      starlight of a star spreads over an area that grows with fwhm^2 x elongation, so its signal-to-
      noise falls as 1/(noise x fwhm x sqrt(elong)); squared, that is the formula. Frames that lost
      stars (thin cloud, dew, a passing branch) are weighted down by the share they lost against the
      group's median.
    - "equal": every frame alike.
    - "auto": "quality" when the group's usual frame is much poorer than its best ones (unevenness, at least
      UNEVEN), else "noise". info["method"] is the one used, info["asked"] is "auto" and info["why"] the reason.
    A measure a frame lacks (not finite, or 0) counts as the group's median."""
    n = len(frames)
    chosen: dict = {}
    if method == "auto":
        method, chosen = _auto_method(frames)
    if method not in WEIGHT_FORMULAS:
        raise ValueError(f"stack.weights: unknown {method!r} (choose from auto, {', '.join(WEIGHT_FORMULAS)})")
    info: dict = {"method": method, "formula": WEIGHT_FORMULAS[method], **chosen}
    if n == 0:
        return np.zeros(0), info
    if method == "equal":
        return np.ones(n), info

    def col(key, default=float("nan")):
        a = np.array([float(f.get(key, default) if f.get(key) is not None else default) for f in frames])
        good = np.isfinite(a) & (a > 0)
        if not good.any():
            return np.ones(n)
        a[~good] = float(np.median(a[good]))
        return a

    noise = col("noise_norm")
    w = (noise.min() / noise) ** 2
    if method == "quality":
        fwhm, elong, stars = col("fwhm"), np.maximum(col("elong"), 1.0), col("stars")
        parts = {"noise": w, "sharpness": (fwhm.min() / fwhm) ** 2, "roundness": elong.min() / elong,
                 "stars": np.minimum(1.0, stars / float(np.median(stars)))}
        w = parts["noise"] * parts["sharpness"] * parts["roundness"] * parts["stars"]
        info["parts"] = {k: [round(float(x), 4) for x in v] for k, v in parts.items()}
    w = w / w.max()
    info["spread"] = round(float(w.min()), 4)
    return w, info


def _group_pattern(cal_dir, frames, group, out_dir, ref, rep, shape, ss, workers):
    """Step 4b: the fixed sensor pattern, measured from the lights (when the frames moved)."""
    # 4b. fixed sensor pattern, measured from the lights (needs the frames to have moved)
    out_dir.mkdir(parents=True, exist_ok=True)
    pattern_file, pattern_info = None, {"used": False}
    pat = None
    if ss["pattern_removal"] and len(frames) >= ss["pattern_min_frames"]:
        offs = np.array([[f["m"][0][2], f["m"][1][2]] for f in frames])
        fwhm = float(np.nanmedian([f["fwhm"] for f in frames])) if frames else 4.0
        span = float(np.median(np.hypot(*(offs - np.median(offs, axis=0)).T)) * 2)
        need = max(20.0, 4.0 * (fwhm if math.isfinite(fwhm) else 4.0))
        if span >= need:
            pat, pattern_info = measure_pattern(frames, group, cal_dir, shape, ref["bg"], ref["cfa"], ss,
                                                workers, rep)
            if pat is not None:
                pattern_file = layout.to(out_dir, "pattern.npy")
                np.save(pattern_file, np.clip(pat, -F16_LIMIT, F16_LIMIT).astype(np.float16))
                pattern_info.update(drift_px=round(span, 1))
                rep.info(f"{group}: fixed sensor pattern (warm/cold pixels, dust shadows) measured from "
                         f"{pattern_info['frames']} frames, rms {pattern_info['rms']:.2f} ADU; removed from every frame")
        else:
            pattern_info = {"used": False, "reason": f"frames moved only ~{span:.0f} px on the sensor (need {need:.0f})"}
            rep.info(f"{group}: frames barely moved on the sensor (~{span:.0f} px): fixed pattern not measured")
    elif not ss["pattern_removal"]:
        pattern_info = {"used": False, "reason": "stack.pattern_removal is off"}
    del pat
    return pattern_file, pattern_info


def fill_clipped(stack: np.ndarray, have: np.ndarray, clipped: np.ndarray) -> None:
    """Fill the pixels saturated in every frame (`clipped`) with the brightest valid value, in place, so star cores
    show white. `have`: the pixels with a value. The brightest is looked for beside the clipped pixels too: in a
    field of few bright stars the 99.99th percentile of the picture lies far below their rims, and left a hole
    in each of them (#1041)."""
    from scipy import ndimage
    if not clipped.any() or not have.any():
        return
    fill = np.percentile(stack[have], 99.99, axis=0)
    beside = ndimage.binary_dilation(clipped, np.ones((3, 3), bool), iterations=3) & have
    if beside.any():
        fill = np.maximum(fill, stack[beside].max(axis=0))
    stack[clipped] = np.maximum(stack[clipped], fill)          # in place: no second copy of the stack


def _engine(ss: dict, group: str, method: str, dz, cfa, shape: tuple, rep) -> tuple:
    """stack.graphics_card: (the card to stack on or None, what the report says of it: None when it's "off")."""
    asked = str(ss.get("graphics_card", "off")).lower()
    if asked == "off":
        return None, None
    if asked != "auto":
        raise ValueError(f"stack.graphics_card: unknown {asked!r} (choose from off, auto)")
    from . import gpu, gpucheck, gpustack
    card, why = None, gpustack.can_do(method, dz, ss["interpolation"], cfa, shape)
    if why is None:
        not_added = gpucheck.provide(rep)               # its package, when setup hasn't added it (#1719)
        try:
            card = gpu.card()
        except gpu.Unavailable as e:
            why = f"{e}, and it couldn't be added ({not_added})" if not_added else str(e)
            gpucheck.warn_unused(rep, why, missing=bool(not_added))
    if card is None:
        rep.info(f"{group}: stacked on the processor: {why}")
        return None, {"asked": asked, "used": "processor", "why": why}
    rep.info(f"{group}: stacking on the graphics card, {card.name}")
    return card, {"asked": asked, "used": "graphics card", "card": card.info["name"], "driver": card.info["driver"]}


def _on_card(card, engine: dict | None, frames, job: dict, shape: tuple, rep, group: str, workers: int) -> dict | None:
    """The stack made on the graphics card, or None (and engine saying why) when the card couldn't finish it."""
    from . import gpu, gpustack
    try:
        return gpustack.two_pass(card, frames, job, shape, rep, group, workers)
    except Exception as e:  # noqa: BLE001 - whatever the driver raises, the processor can still make the stack
        why = str(e) if isinstance(e, gpu.TooBig) else f"{type(e).__name__}: {gpu._short(e)}"
        if not isinstance(e, gpu.TooBig):
            gpu.forget()                        # a card that failed once is opened again for the next group
        rep.warning(f"{group}: the graphics card couldn't finish the stack ({why}); the processor makes it")
        if engine is not None:
            engine.update(used="processor", why=f"the graphics card couldn't finish it ({why})")
        return None


def _stack_passes(bands, cal_dir, frames, group, out_dir, pattern_file, ref, rep, shape, ss, t_mask, workers,
                  dz: float | None = None, rejection: str = "sigma", card=None, engine: dict | None = None):
    """Step 5: the stack, two streaming passes in parallel chunks. shape: the stack's (with Bayer drizzle
    at scale dz, the drizzled shape). card: the graphics card to make it on (astrocore.gpustack); if that fails,
    the processor makes it, and engine (_engine's) says why. Returns, besides the stack and its maps, per colour
    where drizzle filled a gap from neighbours (None without drizzle)."""
    # 5. stack: two streaming passes in parallel chunks
    work = out_dir / "_work"
    work.mkdir(exist_ok=True)
    chunks = split_frames(frames)
    base_job = {"group": group, "cal_dir": str(cal_dir), "shape": list(shape), "ref_bg": ref["bg"],
                "sat_level": ss["saturation_level"], "interp": ss["interpolation"], "clip_sigma": ss["clip_sigma"],
                "min_clip_frames": ss["min_clip_frames"], "pattern": str(pattern_file) if pattern_file else None,
                "deband": bool(ss.get("deband_frames", True)), "trail_mask": t_mask, "rejection": rejection}
    fn = accumulate
    if dz:
        from . import drizzle as _drizzle
        base_job["drizzle"] = dz
        fn = _drizzle.accumulate
    res = _on_card(card, engine, frames, base_job, shape, rep, group, workers) if card is not None else None
    if res is None:
        res = two_pass(fn, chunks, {**base_job, "small_maps": False}, shape, bands, work, rep, group,
                       keep=("sw", "swcov", "swsat", "ncount") + (("ntrail",) if t_mask else ()),
                       first_band={"small_maps": True}, first_keys=("swtp",), workers=workers)
    stack, sw, cover_w, sat_w, tp_small = res["stack"], res["sw"], res["swcov"], res["swsat"], res.get("swtp")
    n = res["ncount"]
    n = (n.max(axis=2) if n.ndim == 3 else n).astype(np.float32)
    nrej = res["nrej"]
    ntrail = res.get("ntrail")
    del res
    trail_frac = None
    if ntrail is not None:
        tot = n + ntrail
        trail_frac = np.where(tot > 0, ntrail / np.maximum(tot, 1), 0).astype(np.float32)
        del tot, ntrail
    filled = None
    if sw.ndim == 3:                     # Bayer drizzle: weights per colour; gaps filled from neighbours
        stack, filled = _drizzle.fill_holes(stack, sw, dz)
        sw = sw.sum(axis=2)
    have = sw > 0
    wsum = float(sum(f["w"] for f in frames))
    covered = cover_w > 0
    sat_frac = np.where(covered, sat_w / np.maximum(cover_w, 1e-9), 0.0).astype(np.float32)
    sat_all = covered & ~have
    fill_clipped(stack, have, sat_all)
    stack[~covered] = 0.0
    rej_frac = np.where(n > 0, nrej / np.maximum(n, 1), 0).astype(np.float32)
    del n, nrej, sat_all
    shutil.rmtree(work, ignore_errors=True)
    return cover_w, covered, rej_frac, sat_frac, stack, tp_small, trail_frac, wsum, filled


def _calibration_check(frames, group, night_out, out_dir, pattern_file, pattern_info, rep, stack, valid):
    """The calibration check: dust the flat did not correct (from the pattern, away from bright objects in the
    stack) and how the flat fits."""
    # calibration check: dust the flat did not correct (from the pattern, away from bright
    # objects in the stack) and how the flat fits
    from . import calcheck
    pat = np.load(pattern_file).astype(np.float32) if pattern_file else None
    cal_check = calcheck.stack_check(night_out if night_out is not None else out_dir.parent.parent, group, pat,
                                     frames, layout.to(out_dir, "calibration_check.jpg"), pattern_info, rep, stack, valid)
    del pat
    return cal_check


def _trails_report(frames, group, images, masked_fraction, meas, out_dir, rep, report, ss, t_fixed, t_mode,
                   t_opts):
    """The trails: their contact sheet and summary in the report, and a warning when there are too few frames to clip them."""
    from . import trails as _trails
    if t_opts:
        sheet = _trails.contact_sheet(
            [{"name": Path(f["path"]).name, "thumb": meas[f["path"]].get("trail_thumb"),
              "f": meas[f["path"]].get("trail_f", 1), "trails": f.get("trails")} for f in frames],
            layout.to(out_dir, "trails.jpg"))
        if sheet:
            images.append(sheet)
        report["trails"] = _trails.summary(frames, t_mode, masked_fraction if t_mode == "mask" else None,
                                           t_fixed, sheet)
        rep.info(_trails.message(group, report["trails"]))
        if (t_mode == "report" and report["trails"]["frames_with_trails"]
                and len(frames) < ss["min_clip_frames"]):
            rep.warning(f"{group}: {len(frames)} frames is fewer than stack.min_clip_frames "
                        f"({ss['min_clip_frames']}), so nothing is clipped: the trails stay in the stack "
                        f"(stack.trails = mask leaves them out)")
    else:
        report["trails"] = _trails.summary(frames, "off")


def _flatness_report(stack, valid, out_dir, group, images, report, rep) -> None:
    """How evenly sharp the stars are across the field (astrocore.flatness): its pictures, report["flatness"]
    and a log line. Only reports."""
    from . import flatness as _flatness
    m = _flatness.report(out_dir, stack, valid, group)
    images += m.pop("images")
    report["flatness"] = m
    rep.info(_flatness.message(group, m))


SCALE_RANGE = (0.95, 1.05)   # how much a frame's image scale may differ from the reference's: refraction, and focusing,
                             # which changes some lenses' focal length by a few percent
COVER_SLACK = 0.03           # the reference: the sharpest frame that covers at most this much less than the best-placed one


def _found(m: dict) -> int:
    """How many stars a measured frame shows (its list, used for matching, stops at stack.max_stars)."""
    return int(m["stars"].get("found", m["stars"]["count"]))


def _sharpest(ok: list[dict]) -> dict:
    """The sharpest among the frames with at least 70% of the median star count."""
    enough = 0.7 * float(np.median([_found(m) for m in ok]))
    cand = [m for m in ok if _found(m) >= enough and math.isfinite(m["fwhm"])] or ok
    return min(cand, key=lambda m: m["fwhm"] if math.isfinite(m["fwhm"]) else 1e9)


def _match_frame(m: dict, ref: dict, ss: dict, scale_range=SCALE_RANGE) -> dict:
    return _stars.match(m["stars"], ref["stars"], tol_px=ss["match_tol_px"] / 2, min_matches=ss["min_matches"],
                        scale_range=scale_range)


def _placed(ok: list[dict], ss: dict) -> list[tuple[dict, np.ndarray]]:
    """The largest set of frames that line up with one of them, each with its transform onto it (half-resolution
    pixels). The one is the sharpest; when under half the frames line up with it (it was framed elsewhere), the
    sharpest of the others is tried too, three in all."""
    best: list[tuple[dict, np.ndarray]] = []
    rest = list(ok)
    for _ in range(3):
        if len(best) >= 0.5 * len(ok) or len(rest) <= len(best):
            break
        seed = _sharpest(rest)
        got = [(seed, np.array([[1.0, 0, 0], [0, 1.0, 0]]))]
        for m in ok:
            if m is seed or tuple(m["shape"]) != tuple(seed["shape"]):
                continue
            res = _match_frame(m, seed, ss, (0.9, 1.1))
            if res["ok"]:
                got.append((m, res["m"]))
        if len(got) > len(best):
            best = got
        here = {id(m) for m, _ in got}
        rest = [m for m in rest if id(m) not in here]
    return best


def _coverage(placed: list[tuple[dict, np.ndarray]]) -> np.ndarray:
    """For each placed frame: how much of its field the group's frames cover, on average (0..1)."""
    h, w = (int(v) // 2 for v in placed[0][0]["shape"])
    gx, gy = np.meshgrid((np.arange(12) + 0.5) * w / 12, (np.arange(8) + 0.5) * h / 8)
    g = np.column_stack([gx.ravel(), gy.ravel()])
    lin = [np.linalg.inv(m[:, :2]) for _, m in placed]
    out = np.zeros(len(placed))
    for i, (_, m) in enumerate(placed):
        p = _stars.apply(m, g)
        out[i] = np.mean([np.mean(((q := (p - mj[:, 2]) @ a.T) >= 0).all(axis=1) & (q <= [w, h]).all(axis=1))
                          for a, (_, mj) in zip(lin, placed, strict=True)])
    return out


def _reference_frame(ok: list[dict], ss: dict) -> tuple[dict, dict]:
    """The frame the others are aligned to, and why (for the report): the sharpest of those whose field the group
    covers about as well as any (within COVER_SLACK). The stack's picture is the reference's field, so a sharp
    frame taken before the target was re-framed would leave a strip of it nearly empty and cut the others off."""
    sharp = _sharpest(ok)
    placed = _placed(ok, ss) if len(ok) >= 3 else []
    if len(placed) < 3:
        return sharp, {"sharpest": sharp["path"], "coverage": None}
    cover = _coverage(placed)
    good = [m for (m, _), c in zip(placed, cover, strict=True) if c >= cover.max() - COVER_SLACK]
    ref = sharp if any(m is sharp for m in good) else _sharpest(good)
    of = {id(m): float(c) for (m, _), c in zip(placed, cover, strict=True)}
    return ref, {"sharpest": sharp["path"], "coverage": round(of[id(ref)], 3),
                 "sharpest_coverage": round(of.get(id(sharp), 1 / len(ok)), 3)}


def _report_reference(group: str, ref: dict, why: dict, rep) -> None:
    """A log line when the reference isn't the sharpest frame."""
    if ref["path"] != why["sharpest"]:
        rep.info(f"{group}: aligned to {Path(ref['path']).name}, not the sharpest frame "
                 f"({Path(why['sharpest']).name}): the frames cover {100 * why['coverage']:.0f} % of its field, against "
                 f"{100 * why['sharpest_coverage']:.0f} %")


def _warn_left_out(group: str, left_out: dict, n: int, rep) -> None:
    """A warning when a tenth of the frames or more were left out, with the commonest reason."""
    if n and len(left_out) >= max(2, 0.1 * n):
        def kind(why: str) -> str:
            return re.sub(r"\d+(\.\d+)?", "#", why)               # the same reason with other numbers
        common, count = Counter(kind(w) for w in left_out.values()).most_common(1)[0]
        example = next(w for w in left_out.values() if kind(w) == common)
        rep.warning(f"{group}: {len(left_out)} of {n} frames left out of the stack, {count} of them for: {example}",
                    items=[f"{Path(p).name}: {w}" for p, w in left_out.items()])


def _too_few(group: str, got: int, n: int, did: str, ss: dict, left_out: dict, rep) -> dict:
    """stack_group's answer when too few frames are left, with the commonest reason in the log."""
    _warn_left_out(group, left_out, n, rep)
    return {"status": "nothing", "group": group, "left_out": left_out,
            "reason": f"only {got} of {n} frames {did}, and a stack needs {ss['min_frames']} (stack.min_frames)"}


DARK_K_LOW = 0.2             # a fitted dark current below this part of what the exposures give is worth a line


def _dark_report(group: str, cal_dir: Path, ok: list[dict], rep) -> dict | None:
    """The report's dark_current: the scale that the exposures give and the one fitted to the lights (their
    median), with a log line when nearly none was found. None when no dark current was fitted."""
    ks = [m["dark_k"] for m in ok if m.get("dark_k") is not None]
    info = Calibrator(cal_dir).describe(group)
    if not ks or not info.get("dark_optimise"):
        return None
    planned, k = float(info.get("dark_scale") or 1.0), float(np.median(ks))
    name = (info.get("sets") or {}).get("dark", "the dark")
    if k < DARK_K_LOW * planned:
        rep.info(f"{group}: the lights show only {100 * k / planned:.0f} % of the dark current that {name} gives for "
                 "their exposure, so little was taken off: the sensor was much colder than for the darks, or the "
                 "darks are too short or too few to show it")
    return {"dark": name, "from_exposure": round(planned, 4), "fitted_median": round(k, 4)}


def _drizzle_info(dz, frames, shape, filled, valid, group, rep) -> dict:
    """The drizzle's report entry: its scale, the dither, the share of output pixels each colour
    filled; says (a warning when too little) whether the frames were dithered enough."""
    from . import drizzle as _drizzle
    info = {"scale": dz, "dither": _drizzle.dither(frames, shape, dz),
            "filled_share": round(float(filled[valid].mean()) if valid.any() else 0.0, 4),
            "filled_share_rgb": [round(float(filled[..., c][valid].mean()) if valid.any() else 0.0, 4)
                                 for c in range(3)]}
    text, warn = _drizzle.message(group, dz, info)
    info["enough_dither"] = not warn
    (rep.warning if warn else rep.info)(text)
    return info


def _at_sensor(stack, valid, shape, dz):
    """(stack, valid) at the sensor's pixels, as the calibration check compares them with the
    pattern: a drizzled stack resized back."""
    if not dz:
        return stack, valid
    import cv2
    small = (shape[1], shape[0])
    return (cv2.resize(stack, small, interpolation=cv2.INTER_AREA),
            cv2.resize(valid.astype(np.uint8), small, interpolation=cv2.INTER_NEAREST) > 0)


def _write_maps(out_dir, valid, cover_w, wsum, sat_frac, rej_frac, trail_frac, tp_small, st_shape):
    """maps.npz (coverage, saturated, rejected, trails, throughput); returns the trail-masked,
    rejected and saturated shares of the valid area."""
    maps = {"coverage": (cover_w / wsum).astype(np.float16), "saturated": sat_frac.astype(np.float16),
            "rejected": rej_frac.astype(np.float16)}
    masked_fraction = None
    if trail_frac is not None:
        maps["trails"] = trail_frac.astype(np.float16)
        masked_fraction = float(trail_frac[valid].mean()) if valid.any() else 0.0
    if tp_small is not None and tp_small.any():
        import cv2
        cw_small = cv2.resize(cover_w, (tp_small.shape[1], tp_small.shape[0]), interpolation=cv2.INTER_AREA)
        with np.errstate(invalid="ignore", divide="ignore"):
            tps = np.where(cw_small > 0, tp_small / np.maximum(cw_small, 1e-9), 0).astype(np.float32)
        maps["throughput"] = np.clip(cv2.resize(tps, (st_shape[1], st_shape[0]), interpolation=cv2.INTER_LINEAR),
                                     0, 1.5).astype(np.float16)
    np.savez_compressed(layout.to(out_dir, "maps.npz"), **maps)
    rejected_fraction = float(rej_frac[valid].mean()) if valid.any() else 0.0
    saturated_area_fraction = float((sat_frac[valid] > 0.5).mean()) if valid.any() else 0.0
    return masked_fraction, rejected_fraction, saturated_area_fraction


def _write_stack(out_dir, stack, outs, keys) -> list:
    """The stack as stack.outputs asks: 32-bit float TIFF, FITS, XISF. The files written."""
    images = []
    if outs.get("float32", True):
        from .render import write_float
        images.append(write_float(layout.to(out_dir, "stack_float32.tif"), stack))
    if outs.get("fits", True):
        from .render import write_fits
        images.append(write_fits(layout.to(out_dir, "stack.fits"), stack, keys))
    if outs.get("xisf", False):
        from .render import write_xisf
        images.append(write_xisf(layout.to(out_dir, "stack.xisf"), stack, keys))
    return images


def _noise(stack, valid, dz, frames, meas, ref):
    """The stack's background noise per colour and one frame's, in 8x8-pixel blocks (beyond the
    interpolation's reach), the same way for both (a drizzled stack: blocks of the same size on the sky)."""
    blk = int(round(8 * dz)) if dz else 8
    sv = _frames.block_mean(valid.astype(np.float32), blk) > 0.99
    bg_noise = [_stars.robust_noise(np.where(sv, _frames.block_mean(stack[..., c], blk), np.nan)) for c in range(3)]
    ref_k = next(f["k"] for f in frames if f["path"] == ref["path"])
    one = float(np.median([np.median(meas[f["path"]]["noise8"]) * f["k"] for f in frames])) / ref_k
    return bg_noise, one


def _banding(frames, ss) -> dict:
    """The report's frame_banding: how many frames had row banding removed (stack.deband_frames)."""
    if not ss.get("deband_frames", True):
        return {"enabled": False}
    bands = [f["banding"] for f in frames if f.get("banding") is not None]
    return {"enabled": True, "frames_measured": len(bands), "frames_debanded": int(sum(b >= 1.5 for b in bands)),
            "ratio_median": round(float(np.median(bands)), 2) if bands else None}


def _stack_plan(shape: tuple, parts: int, ss: dict, group: str, rep) -> tuple:
    """Bayer drizzle (stack.drizzle: the stack on a finer grid than the sensor's) and the stacking
    workers and bands of rows from the measured memory (bands only when one worker wouldn't fit with
    the frame whole; a drizzle worker holds about twice as much per output pixel). parts: how many
    parts the frames are stacked in, the most workers there is work for. Returns (drizzle scale or
    None, the stack's shape, bands, workers)."""
    from . import drizzle as _drizzle
    from . import resources
    dz = _drizzle.scale_of(ss.get("drizzle", "off"))
    st_shape = _drizzle.out_shape(shape, dz) if dz else shape
    px = int(st_shape[0] * st_shape[1]) * (2 if dz else 1)
    bands, workers = resources.stack_plan(ss.get("bands", "auto"), ss["workers"], px, STACK_MEMORY,
                                          "stack_double", cap=parts, reporter=rep, what=f"{group}: stacking")
    return dz, st_shape, bands, workers


def _weigh(frames: list[dict], ss: dict, group: str, ref: dict, left_out: list, rep) -> dict:
    """Each aligned frame's weight (stack.weights) set on it, and the log lines on the weighting
    and alignment. Returns how the frames were weighted."""
    wts, weighting = frame_weights(frames, ss["weights"])
    for f, w in zip(frames, wts, strict=True):
        f["w"] = float(w)
    _weights_line(group, weighting, rep)
    rep.info(f"{group}: {len(frames)} frames aligned to {Path(ref['path']).name}"
             + (f", {len(left_out)} left out" if left_out else "")
             + f"; brightness x{min(f['k'] for f in frames):.2f}..x{max(f['k'] for f in frames):.2f}")
    return weighting


def _trail_plan(frames: list[dict], ss: dict, t_opts) -> tuple:
    """How trails are handled: (mode, the streaks dropped for being at the same place in several
    frames, which are features such as spikes and nebula edges, whether trails are masked)."""
    from . import trails as _trails
    t_mode = trail_mode(ss) if t_opts else "off"
    t_fixed = _trails.drop_fixed(frames, "m") if t_opts else []
    t_mask = t_mode == "mask" and any(f.get("trails") for f in frames)
    return t_mode, t_fixed, t_mask


def _more_report(report: dict, frames, ss, scale, cal_dir, group, images, masked_fraction, meas, out_dir, rep,
                 t_fixed, t_mode, t_opts, stack, valid) -> None:
    """The report's banding, FWHM in arcseconds, trails, flatness, flat and its dust, and local
    normalization."""
    report["frame_banding"] = _banding(frames, ss)
    if scale:
        report["fwhm_arcsec_median"] = round(report["fwhm_px_median"] * scale, 2)
    _trails_report(frames, group, images, masked_fraction, meas, out_dir, rep, report, ss, t_fixed, t_mode, t_opts)
    _flatness_report(stack, valid, out_dir, group, images, report, rep)
    report["flat"] = flat_kind(cal_dir, group)
    dust = (_CALIBS.get(str(cal_dir)) or Calibrator(Path(cal_dir))).describe(group).get("flat_dust")
    if dust:
        report["flat_dust"] = {k: v for k, v in dust.items() if k != "list"}
    report["local_normalization"] = _ln_report(frames, ss, group, rep)


def _image_scale(gear_info: dict | None, ref_row: dict, binned: int) -> tuple[float | None, float | None, float | None]:
    """(pixel size in um, focal length in mm, arcseconds per pixel) of a group: the last is None when one of them isn't known."""
    cam_px, focal = _gear_pixel(gear_info, ref_row), _gear_focal(gear_info, ref_row)
    return cam_px, focal, 206.265 * cam_px * binned / focal if cam_px and focal else None


def stack_group(group: str, rows: list[dict], cal_dir: Path, out_dir: Path, settings: dict, rep,
                object_name: str = "", gear_info: dict | None = None, night_out: Path | None = None) -> dict:
    """gear_info: this group's gear from the shared gear file ({"setup", "pixel_um", "focal_mm"}),
    for the image scale in the report and FITS header; None = the camera's entry in the built-in
    gear list and the EXIF focal length."""
    ss, gen = settings["stack"], settings["general"]
    paths = sorted(r["path"] for r in rows)
    star_sigma = settings["inventory"]["star_sigma"]
    t0 = time.time()

    left_out, meas, ok, t_opts = _measure_group(cal_dir, gen, group, paths, rep, rows, ss, star_sigma)
    if len(ok) < ss["min_frames"]:
        return _too_few(group, len(ok), len(paths), "could be read and measured", ss, left_out, rep)

    dark_current = _dark_report(group, cal_dir, ok, rep)
    ref, why_ref = _reference_frame(ok, ss)
    _report_reference(group, ref, why_ref, rep)
    shape = tuple(ref["shape"])
    dz, st_shape, bands, workers = _stack_plan(shape, len(split_frames(ok)), ss, group, rep)

    frames = _register_group(left_out, ok, ref, shape, ss, t_opts)
    if len(frames) < ss["min_frames"]:
        return _too_few(group, len(frames), len(paths), "lined up on the same stars", ss, left_out, rep)
    weighting = _weigh(frames, ss, group, ref, left_out, rep)
    _warn_left_out(group, left_out, len(paths), rep)
    distortion = _distortion_report(group, frames, ss, rep)
    t_mode, t_fixed, t_mask = _trail_plan(frames, ss, t_opts)
    rejection = rejection_plan(len(frames), ss, dz)
    if rejection.get("note"):
        rep.warning(f"{group}: {rejection['note']}")

    pattern_file, pattern_info = _group_pattern(cal_dir, frames, group, out_dir, ref, rep, shape, ss, workers)
    card, engine = _engine(ss, group, rejection["method"], dz, ref["cfa"], shape, rep)

    (cover_w, covered, rej_frac, sat_frac, stack, tp_small, trail_frac, wsum, filled) = _stack_passes(
            bands, cal_dir, frames, group, out_dir, pattern_file, ref, rep, st_shape, ss, t_mask, workers, dz,
            rejection["method"], card, engine)

    _write_sky_cells(layout.to(out_dir, "sky_cells.npz"), frames, meas, shape, pattern_file, ref["cfa"], ss)

    # outputs: the maps first, then (with only the stack and its valid pixels left) the pictures
    valid = covered & (cover_w >= 0.5 * wsum)
    drizzle_info = _drizzle_info(dz, frames, shape, filled, valid, group, rep) if dz else None
    del filled
    cal_check = _calibration_check(frames, group, night_out, out_dir, pattern_file, pattern_info, rep,
                                   *_at_sensor(stack, valid, shape, dz))
    masked_fraction, rejected_fraction, saturated_area_fraction = _write_maps(
        out_dir, valid, cover_w, wsum, sat_frac, rej_frac, trail_frac, tp_small, st_shape)
    del cover_w, sat_frac, rej_frac, covered, trail_frac   # (_stack_passes' other maps were freed on its return)
    ref_row = next(r for r in rows if r["path"] == ref["path"])
    exp, iso = _f(ref_row["exposure_s"]), int(_f(ref_row["iso"], 0))
    used_rows = [r for r in rows if r["path"] in {f["path"] for f in frames}]
    total_exp = sum(_f(r["exposure_s"], 0) for r in used_rows)
    outs = settings["stack"]["outputs"]
    keys = _header_keys(object_name, ref_row, used_rows, total_exp, exp, iso, len(frames), gear_info, dz)
    images = _write_stack(out_dir, stack, outs, keys)
    from .render import previews
    pv = previews(stack, valid, settings["render"], out_dir, "preview", ss["jpeg_quality"], outs.get("tiff16", True))
    images += pv["images"]
    bg_noise, one = _noise(stack, valid, dz, frames, meas, ref)
    binned = int(meas[ref["path"]].get("binned", 1) or 1)
    cam_px, focal, scale = _image_scale(gear_info, ref_row, binned)
    report = {
        "group": group, "reference": ref["path"], "reference_choice": why_ref, "dark_current": dark_current,
        "camera": ref_row.get("camera", ""), "pixel_um": cam_px, "binned": binned,
        "focal_mm": focal, "gear_setup": (gear_info or {}).get("setup"),
        "gear_source": "gear file" if gear_info else "EXIF + built-in camera list",
        **_scales(scale, dz),
        "drizzle": drizzle_info or {"scale": None},
        "fwhm_arcsec_median": None, "frames_used": len(frames), "left_out": left_out, "fixed_pattern": pattern_info,
        "calibration_check": cal_check,
        "exposure_s": exp, "iso": iso, "total_exposure_s": total_exp,
        "fwhm_px_median": float(np.median([f["fwhm"] for f in frames])),
        **_noise_report(bg_noise, one, frames),
        "weighting": weighting,
        "distortion": distortion,
        "rejected_fraction": rejected_fraction,
        "rejection": rejection,
        "saturated_area_fraction": saturated_area_fraction,
        "white_balance_preview": pv["white_balance"],
        "frames": _frame_rows(frames),
        "seconds": round(time.time() - t0, 1),
    }
    if engine is not None:
        report["engine"] = engine
    _more_report(report, frames, ss, scale, cal_dir, group, images, masked_fraction, meas, out_dir, rep,
                 t_fixed, t_mode, t_opts, stack, valid)
    write_json(layout.to(out_dir, "report.json"), report)
    rep.info(_summary_line(group, frames, total_exp, report, scale))
    return {"status": "ok", "group": group, "frames": len(frames), "left_out": len(left_out), "iso": iso,
            "exposure_s": exp, "total_exposure_s": total_exp, "optics": ref_row.get("optics", ""),
            "image_scale_arcsec_px": report["image_scale_arcsec_px"],
            "stack_scale_arcsec_px": report["stack_scale_arcsec_px"], "gear_setup": report["gear_setup"],
            "fwhm_px": report["fwhm_px_median"], "noise": float(np.median(bg_noise)),
            "reference": Path(ref["path"]).name, "images": images, "out": str(out_dir), "calibration_check": cal_check,
            "trails": {k: report["trails"][k] for k in ("mode", "frames_with_trails", "trails", "masked_fraction")},
            "stack": str(layout.at(out_dir, "stack_float32.tif")), "preview": str(layout.at(out_dir, "preview.jpg")),
            "notes": _stack_notes(report)}


SKY_CELL_FRAMES = 48         # frames whose sky cells are kept, spread evenly over the group


def _write_sky_cells(path: Path, frames: list[dict], meas: dict, shape: tuple, pattern_file, cfa, ss: dict) -> None:
    """The frames' skies in cells of 64 pixels (astrocore.localnorm.sky_map), as they went into the stack but not
    matched to each other, and how each frame was placed. For what has to be told apart by how the sky moved over
    the sensor (deepskyproc's flatedges). maps: some frames' cells, which: their numbers; m, k, w, bg:
    every frame's transform to the reference, brightness factor, weight and sky level. Not written with "smooth"
    local normalization, which gives every frame the reference's sky."""
    from . import localnorm
    path.unlink(missing_ok=True)
    if ss.get("local_normalization", "off") == "smooth" or any("sky_map" not in meas[f["path"]] for f in frames):
        return
    which = np.unique(np.linspace(0, len(frames) - 1, min(len(frames), SKY_CELL_FRAMES)).astype(int))
    maps = np.stack([meas[frames[i]["path"]]["sky_map"] for i in which])
    if pattern_file:
        pattern = np.load(pattern_file).astype(np.float32)
        if pattern.shape == tuple(shape):
            maps = maps - localnorm.sky_map(_frames.superpixel(pattern, cfa))
    np.savez_compressed(path, maps=maps.astype(np.float32), which=which, shape=np.array(shape),
                        m=np.array([f["m"] for f in frames], np.float64),
                        **{key: np.array([f[key] for f in frames], np.float64) for key in ("k", "w", "bg")})


def _stack_notes(report: dict) -> str:
    """stacks.csv's notes for a stack: what a reader should know before using it."""
    return "synthetic flat (approximate)" if report.get("flat") == "synthetic" else ""


def _ln_report(frames: list[dict], ss: dict, group: str, rep) -> dict:
    """stack.local_normalization in the report: the mode, how many frames got a surface, and how much the frames'
    gradients differed from the reference's (each surface's spread, a share of the sky); a log line when on."""
    mode = ss.get("local_normalization", "off")
    if mode == "off":
        return {"mode": "off"}
    sp = [f["ln_spread"] for f in frames if f.get("ln") is not None and math.isfinite(f.get("ln_spread", math.nan))]
    out = {"mode": mode, "frames": len(sp), "of": len(frames),
           "spread_median": round(float(np.median(sp)), 4) if sp else None,
           "spread_max": round(float(np.max(sp)), 4) if sp else None}
    rep.info(f"{group}: local normalization ({mode}) on {len(sp)} of {len(frames)} frames"
             + (f"; their gradients differed from the reference's by {100 * out['spread_median']:.1f} % of the sky "
                f"(at most {100 * out['spread_max']:.1f} %)" if sp else ""))
    return out


def flat_kind(cal_dir, group: str) -> str:
    """The flat a group's frames were divided by: "flat", "synthetic" (calibrate.synthetic_flat, approximate)
    or "none"."""
    g = (_CALIBS.get(str(cal_dir)) or Calibrator(Path(cal_dir))).describe(group)
    if not g.get("flat"):
        return "none"
    return "synthetic" if (g.get("synthetic_flat") or {}).get("used") else "flat"


def _header_keys(object_name, ref_row, used_rows, total_exp, exp, iso, n_frames, gear_info, dz) -> dict:
    """The FITS/XISF header keys of the stack."""
    times = sorted(r["timestamp"] for r in used_rows if r.get("timestamp"))
    return {"OBJECT": object_name or None, "INSTRUME": ref_row.get("camera"),
            "EXPTIME": total_exp, "EXPOSURE": exp, "ISOSPEED": iso, "STACKCNT": n_frames,
            "FOCALLEN": _gear_focal(gear_info, ref_row), "XPIXSZ": _stack_pixel(gear_info, ref_row, dz),
            "TELESCOP": (gear_info or {}).get("setup"), "DATE-OBS": times[0] if times else None,
            "PROGRAM": _program(), "BAYERPAT": "none (demosaiced RGB)"}


def _scales(scale, dz) -> dict:
    """The report's image scale of one frame and of the stack (a drizzled stack's pixels are smaller)."""
    return {"image_scale_arcsec_px": round(scale, 3) if scale else None,
            "stack_scale_arcsec_px": round(scale / (dz or 1), 3) if scale else None}


def _noise_report(bg_noise, one, frames) -> dict:
    """The report's noise entries: the stack's, one frame's, and how far the stack brought it down
    against the ideal for these weights."""
    return {"stack_noise_rgb_8px": [float(x) for x in bg_noise],
            "single_frame_noise_8px": one,
            "noise_reduction": float(one / max(np.median(bg_noise), 1e-12)),
            "noise_reduction_ideal": float(np.sqrt(sum(f["w"] for f in frames) ** 2
                                                   / sum(f["w"] ** 2 for f in frames)))}


def _frame_rows(frames) -> list[dict]:
    """The report's frames, rounded, without their background models and local normalization surfaces."""
    return [{k: (round(v, 5) if isinstance(v, float) else v) for k, v in f.items() if k not in ("bg", "ln")}
            for f in frames]


def _summary_line(group, frames, total_exp, report, scale) -> str:
    """The log line that sums up a stacked group."""
    return (f"{group}: {len(frames)} frames, {total_exp / 60:.1f} min; noise down x{report['noise_reduction']:.1f} "
            f"vs one frame (ideal x{report['noise_reduction_ideal']:.1f}); "
            f"{report['rejected_fraction'] * 100:.2f}% of pixel values rejected"
            + (f" ({REJECTION_NAMES[report['rejection']['method']]})" if report["rejection"]["method"] != "sigma"
               else "")
            + f" ({report['seconds']:.0f} s)"
            + (f"; row banding removed from {report['frame_banding']['frames_debanded']} of {len(frames)} frames"
               if report["frame_banding"].get("frames_debanded") else "")
            + (f"; {scale:.2f}\"/px, stars {report['fwhm_arcsec_median']:.1f}\" across" if scale else ""))


def _gear_pixel(gear_info: dict | None, row: dict) -> float | None:
    """Pixel size: the gear setup's, else the camera's entry in the built-in gear list."""
    if gear_info and gear_info.get("pixel_um"):
        return float(gear_info["pixel_um"])
    from . import gear as _g
    e = _g.database_camera(row.get("camera", "") or "")
    return float(e["pixel_um"]) if e and e.get("pixel_um") else None


def _stack_pixel(gear_info: dict | None, row: dict, dz: float | None) -> float | None:
    """The stack's pixel size for its header: the camera's, divided by the drizzle scale."""
    p = _gear_pixel(gear_info, row)
    return p / dz if (p and dz) else p


def _gear_focal(gear_info: dict | None, row: dict) -> float | None:
    """Focal length: the gear setup's (with its reducer or Barlow), else the EXIF lens focal length."""
    if gear_info and gear_info.get("focal_mm"):
        return float(gear_info["focal_mm"])
    return _f(row.get("focal_mm"), 0) or None


# --------------------------------------------------------------------------- stage

def load_use_flags(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    with open(path, newline="", encoding="utf-8") as fh:
        return {r["group"]: (r.get("use") or "yes").strip().lower() for r in csv.DictReader(fh)}


def _light_groups(rows: list[dict]) -> dict[str, list[dict]]:
    """The manifest's lights by their group."""
    groups: dict[str, list[dict]] = {}
    for r in rows:
        if r.get("cls") == "light" and r.get("group"):
            groups.setdefault(r["group"], []).append(r)
    return groups


def _write_stacks_csv(path: Path, results: list[dict]) -> None:
    """stacks.csv: a row for each stack, with its use flag (which you can edit)."""
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=STACK_FIELDS)
        w.writeheader()
        for r in results:
            w.writerow({"group": r["group"], "use": r["use"], "frames": r["frames"], "left_out": r["left_out"],
                        "iso": r["iso"], "exposure_s": f"{r['exposure_s']:g}",
                        "total_exposure_s": f"{r['total_exposure_s']:g}", "optics": r["optics"],
                        "fwhm_px": f"{r['fwhm_px']:.2f}", "noise": f"{r['noise']:.4g}", "reference": r["reference"],
                        "stack": r["stack"], "preview": r["preview"], "notes": r.get("notes", "")})


def _stack_summary(results: list[dict], skipped: list[dict], stacks_dir: Path) -> dict:
    """The stage's summary: the stacks (without their pictures and calibration findings, which are listed
    on their own), what was skipped and the outputs."""
    return {"status": "ok" if results else "nothing", "stacks": [{k: v for k, v in r.items()
                                                                  if k not in ("images", "calibration_check")}
                                                                 for r in results],
            "calibration_check": [f for r in results for f in r.get("calibration_check", [])],
            "skipped": skipped, "images": [i for r in results for i in r["images"]],
            "outputs": {"stacks": str(layout.at(stacks_dir, "stacks.csv"))}}


def run_stack(out: Path, cal_dir: Path, settings: dict, reporter=None, object_name: str = "",
              gear: dict | None = None) -> dict:
    """gear: {light group: its gear info} from the shared gear file (see stack_group)."""
    from .events import Reporter
    rep = reporter or Reporter(_program())
    groups = _light_groups(_read_manifest(out))
    stacks_dir = out / "stacks"
    stacks_dir.mkdir(parents=True, exist_ok=True)
    flags = load_use_flags(layout.at(stacks_dir, "stacks.csv"))
    results, skipped = [], []
    with one_pool(), keep_deband(cal_dir):   # one pool for every group (#1201); offsets kept (#1263)
        for g, rs in sorted(groups.items()):
            if len(rs) < settings["stack"]["min_frames"]:
                skipped.append({"group": g, "reason": f"only {len(rs)} frames"})
                rep.info(f"{g}: only {len(rs)} frames, not stacked")
                continue
            r = stack_group(g, rs, cal_dir, stacks_dir / g, settings, rep, object_name, (gear or {}).get(g), out)
            if r["status"] != "ok":
                skipped.append({"group": g, "reason": r.get("reason", "")})
                rep.warning(f"{g}: not stacked ({r.get('reason', '')})")
                continue
            r["use"] = flags.get(g, "yes")
            results.append(r)
    _write_stacks_csv(layout.to(stacks_dir, "stacks.csv"), results)
    summary = _stack_summary(results, skipped, stacks_dir)
    write_json(layout.to(stacks_dir, "summary.json"), summary)
    return clean(summary)
