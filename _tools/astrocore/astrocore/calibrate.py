"""Stage 2: master calibration frames, and the Calibrator later stages use.

Reads calibration_plan.csv and calibration_sets.json (stage 1) and builds the
masters each light group needs:

  bias       raw ADU (includes the black level)
  dark       raw ADU (includes the bias; subtracted as bias + k x dark current, where k is fitted to
             each light from the hot/warm-pixel pattern (dark optimisation), else the exposure ratio)
  flat       calibrated by its dark flat (else bias, else the black level), each Bayer
             channel normalised to 1.0 at its 95th percentile, plus a mask of the usable field
  flat dust  (calibrate.flat_dust, a flat from another session) dust shadows that the lights don't have
             are filled in, in the group's own copy of the flat (astrocore.flatdust)
  synthetic flat  (calibrate.synthetic_flat, a group with no flat) the vignetting fitted to the lights'
             own sky (astrocore.synthflat), approximate: marked so in calibration.json and the log
  hot        the bad-pixel map: hot pixels, cold pixels and dead rows and columns, from the dark
             (and the flat); a night with no dark uses the camera's stored map (else the hot
             pixels from the lights themselves)

Each master is a sigma-clipped mean, computed in two streaming passes so
memory stays bounded however many frames there are. Masters from the
calibration library are built once and shared by every night that uses them
(<library>\\_processed\\_calibration\\<SHARED_CALIBRATION_DIR>\\masters\\, named by a hash of
their inputs, never overwritten); masters from a night's own frames stay in
that night's calibration folder. Calibrated lights are never written to disk:
the stack stage calibrates each frame in memory as it loads it.

Files (in <out>/calibration/):
  calibration.json      for each light group: the masters it uses; plus every master's statistics
  previews/*.png        stretched views of each master, for checking by eye
  *.npy                 masters built from this night's own frames, bad-pixel maps

Bad-pixel maps are also kept per camera (and sensor size) beside the shared masters
(..\\<SHARED_CALIBRATION_DIR>\\bad_pixel_maps\\), the one from the newest darks, so a night
with no darks still has its cold pixels and dead lines repaired.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import warnings
from concurrent.futures import as_completed
from pathlib import Path

import numpy as np
from scipy import ndimage

from . import frames as _frames
from . import layout
from . import workers as _workers
from . import zips
from .events import write_json
from .median import median_filter
from . import program as _program, SHARED_CALIBRATION_DIR

CAL_DIR = "calibration"
MASTER_VERSION = 1          # bump when the way masters are made changes (invalidates the shared cache)
FLAT_VERSION = 2            # the same for flats alone (2: each colour scaled without its noise, #1037)


# --------------------------------------------------------------------------- combining

def channel_slices(cfa) -> dict[int, list[tuple[slice, slice]]]:
    out: dict[int, list] = {}
    for dy in (0, 1):
        for dx in (0, 1):
            out.setdefault(int(cfa[dy][dx]), []).append((slice(dy, None, 2), slice(dx, None, 2)))
    return out


def _cells(plane: np.ndarray, cell: int = 32) -> np.ndarray:
    """The means of a colour plane's cells (smaller cells for a small plane)."""
    return _frames.block_mean(plane, max(1, min(cell, min(plane.shape) // 16)))


def flat_normaliser(meta: dict):
    """Divide each Bayer colour by its 95th percentile (the flat keeps no colour cast). Of local means, not of
    single pixels: noise widens the pixels' spread, most in the faintest colour, so in a faint flat the 95th
    percentile of the pixels lies above the flat itself, and that colour comes out too low (#1037)."""
    def norm(img: np.ndarray) -> np.ndarray:
        out = np.empty_like(img)
        groups = channel_slices(meta["cfa"])
        # both greens share one scale
        for c in (0, 1, 2):
            sl = groups.get(c, []) + (groups.get(3, []) if c == 1 else [])
            if not sl:
                continue
            vals = np.concatenate([_cells(img[s]).ravel() for s in sl])
            scale = float(np.percentile(vals, 95)) or 1.0
            for s in sl:
                out[s] = img[s] / scale
        return out
    return norm


def combine(paths: list[str], clip_sigma: float, subtract: np.ndarray | float | None = None,
            normalise: bool = False, progress=None, read=None, full_meta: bool = False) -> tuple[np.ndarray, dict]:
    """Sigma-clipped mean of frames, two streaming passes (deepskyproc's and eclipseproc's masters).

    Pass 1: per-pixel mean and variance (Welford). Pass 2: mean of values within
    clip_sigma standard deviations. Pixels where every value was clipped fall
    back to the pass-1 mean.

    read(path) -> (mosaic, meta): the tool's own frame reader (default astrocore's). full_meta: the
    first frame's whole layout info in the result's "meta", not only black, white, cfa and clip.
    """
    read = read or _frames.read_mosaic
    n = 0
    mean = m2 = None
    meta0 = None
    total = 2 * len(paths)

    def load(p):
        img, meta = read(Path(p))
        if subtract is not None:
            img = img - subtract
        if normalise:
            img = flat_normaliser(meta)(img)
        return img, meta

    for i, p in enumerate(paths):
        img, meta = load(p)
        if mean is None:
            mean = np.zeros(img.shape, np.float64)
            m2 = np.zeros(img.shape, np.float64)
            meta0 = meta
        elif img.shape != mean.shape:
            raise ValueError(f"{p}: size {img.shape} differs from {mean.shape}")
        n += 1
        d = img - mean
        mean += d / n
        m2 += d * (img - mean)
        if progress:
            progress(i + 1, total)

    std = np.sqrt(m2 / max(n - 1, 1)).astype(np.float32)
    del m2
    lo = (mean - clip_sigma * std).astype(np.float32)
    hi = (mean + clip_sigma * std).astype(np.float32)
    acc = np.zeros(mean.shape, np.float64)
    cnt = np.zeros(mean.shape, np.uint16)
    for i, p in enumerate(paths):
        img, _ = load(p)
        keep = (img >= lo) & (img <= hi)
        acc += np.where(keep, img, 0.0)
        cnt += keep
        if progress:
            progress(len(paths) + i + 1, total)
    out = np.where(cnt > 0, acc / np.maximum(cnt, 1), mean).astype(np.float32)
    if normalise:
        out = flat_normaliser(meta0)(out)        # once more, on far less noise than a single frame's
    stats = {"frames": n, "median": float(np.median(out[::7, ::7])),
             "pixel_noise": float(np.median(std[::7, ::7])),
             "clipped_fraction": float(1 - cnt.mean() / max(n, 1))}
    return out, {"stats": stats, "meta": meta0 if full_meta else {k: meta0[k] for k in ("black", "white", "cfa", "clip")}}


# --------------------------------------------------------------------------- jobs

def _evenly(paths: list[str], k: int) -> list[str]:
    paths = sorted(paths)
    if k and len(paths) > k:
        idx = np.linspace(0, len(paths) - 1, k).round().astype(int)
        return [paths[i] for i in sorted(set(idx))]
    return paths


def under_key(under: str | None) -> str:
    """What a flat's key takes from the master under it (its flat dark or flat bias): that master's own key, the
    end of its file name, which says what it is made of. Not its path: a night's own bias or dark lies in the run's
    folder, whose name has the run's time, so the flat got a new name in every run (#1327)."""
    if not under:
        return ""
    tail = Path(under).stem.rsplit("_", 1)[-1]
    return tail if re.fullmatch(r"[0-9a-f]{12}", tail) else str(under)


def master_key(kind: str, paths: list[str], cs: dict, under: str = "") -> str:
    """The master's key, the end of its file name: its kind, the settings it depends on, its frames (path, size
    and time) and, for a flat, what the master under it is made of (under_key)."""
    h = hashlib.sha1()
    h.update(f"{FLAT_VERSION if kind == 'flat' else MASTER_VERSION}|{kind}|{cs['clip_sigma']}|{under}".encode())
    for p in sorted(paths):
        try:
            st = zips.stat(p)
            h.update(f"{p}|{st.st_size}|{int(st.st_mtime)}".encode())
        except OSError:
            h.update(p.encode())
    return h.hexdigest()[:12]


def _file_scale(path: str) -> str:
    """A part of the master's key for FITS files of floats, whose values from 0 to 1 weren't scaled before #1391:
    a master kept from then isn't used again."""
    from .readers import FITS_EXTS, read_fits_header
    if Path(path).suffix.lower() not in FITS_EXTS:
        return ""
    try:
        return "|float2" if int(read_fits_header(Path(path))[0].get("BITPIX", 16)) < 0 else ""
    except (OSError, ValueError, TypeError):
        return ""


def _slug(text: str) -> str:
    keep = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in text).strip("_")
    return keep if len(keep) <= 80 else keep[-80:].split("_", 1)[-1]


def _build(kind: str, paths: list[str], dest: str, clip_sigma: float, under_file: str | None,
           flat_min_level: float) -> dict:
    """Runs in a worker process. Writes the master (.npy + .json) and returns its entry."""
    dest_p = Path(dest)
    notes = []
    subtract = None
    if kind == "flat":
        if under_file:
            subtract = np.load(under_file)
        else:
            _, meta = _frames.read_mosaic(Path(paths[0]))
            subtract = float(np.mean(meta["black"]))
            notes.append("no dark flat or bias: subtracted the camera black level")
    master, info = combine(paths, clip_sigma, subtract=subtract, normalise=(kind == "flat"))
    entry = {"kind": kind, "file": str(dest_p), "frames_used": info["stats"]["frames"], "stats": info["stats"],
             "cfa": info["meta"]["cfa"], "black": info["meta"]["black"], "clip": info["meta"]["clip"],
             "under": under_file, "notes": notes, "sources": paths}
    dest_p.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest_p.with_name(dest_p.stem + ".partial.npy")
    np.save(tmp, master)
    if kind == "flat":
        smooth = ndimage.uniform_filter(master, size=31)
        mask = smooth >= flat_min_level
        np.save(dest_p.with_name(dest_p.stem + "_mask.npy"), mask.astype(np.uint8))
        entry["mask_file"] = str(dest_p.with_name(dest_p.stem + "_mask.npy"))
        entry["stats"]["usable_fraction"] = float(mask.mean())
        entry["stats"]["corner_level"] = float(np.median(smooth[:64, :64]))
    os.replace(tmp, dest_p)
    write_json(dest_p.with_suffix(".json"), entry)
    return entry


def save_preview(img: np.ndarray, path: Path, kind: str) -> None:
    from PIL import Image

    path.parent.mkdir(parents=True, exist_ok=True)
    small = _frames.block_mean(img.astype(np.float32), max(1, img.shape[1] // 800))
    if kind == "flat":
        y = np.clip(small, 0, 1.2) / 1.2
    else:
        lo, hi = np.percentile(small, [1, 99.5])
        y = np.clip((small - lo) / max(hi - lo, 1e-6), 0, 1)
    Image.fromarray((y * 255).astype(np.uint8)).save(path)


# --------------------------------------------------------------------------- hot pixels

def hot_from_dark(dark: np.ndarray, cfa, sigma: float) -> np.ndarray:
    """Pixels whose dark signal stands far above the rest of their colour."""
    hot = np.zeros(dark.shape, bool)
    for _, sl in channel_slices(cfa).items():
        for s in sl:
            d = dark[s]
            med = float(np.median(d[::3, ::3]))
            mad = 1.4826 * float(np.median(np.abs(d[::3, ::3] - med))) or 1.0
            hot[s] |= d > med + sigma * mad
    return hot


SPILL_SHARE = 0.25          # a frame buffer larger than this share of the free memory goes to a temporary file


def _frames_buffer(shape, dtype, avail: float | None = None):
    """(an array for several frames, the temporary folder holding it or None). In memory when it is
    small next to the free memory; otherwise in a temporary file, which the system pages in as the
    median reads it in bands, so large sensors don't hold every frame in memory at once. The values
    are the same either way."""
    import tempfile
    from .resources import available_ram
    need = float(np.prod(shape)) * np.dtype(dtype).itemsize
    avail = available_ram() if avail is None else avail
    if avail is None or need <= SPILL_SHARE * avail:
        return np.empty(shape, dtype), None
    spill = tempfile.TemporaryDirectory(prefix="astrocore_hot_")
    return np.lib.format.open_memmap(Path(spill.name) / "frames.npy", mode="w+", dtype=dtype, shape=shape), spill


def _drop_buffer(buf, spill) -> None:
    """Remove the temporary file behind a spilled frame buffer (nothing for one in memory)."""
    if spill is None:
        return
    mm = getattr(buf, "_mmap", None)
    if mm is not None:
        mm.close()                                  # Windows can't delete a file that is still mapped
    spill.cleanup()


def median_light(paths: list[str], calib_fn, n: int = 15, low: bool = False):
    """The median of up to n lights, evenly spread, each calibrated by calib_fn; None with fewer than five. With `low`, also
    each pixel's lowest value but one: (median, low)."""
    picks = _evenly(paths, n)
    buf, spill = None, None                         # one block for all frames: no second copy to stack them
    k = 0
    for p in picks:
        try:
            m, meta = _frames.read_mosaic(Path(p))
        except Exception:  # noqa: BLE001
            continue
        img = calib_fn(m, meta)
        del m
        if buf is None:
            buf, spill = _frames_buffer((len(picks), *img.shape), img.dtype)
        buf[k] = img
        k += 1
    if k < 5:
        _drop_buffer(buf, spill)
        return None
    med = np.empty(buf.shape[1:], buf.dtype)
    lowest = np.empty_like(med) if low else None
    band = max(8, med.shape[0] // 32)               # in bands: the median's own copy stays small
    for y0 in range(0, med.shape[0], band):
        med[y0:y0 + band] = np.median(buf[:k, y0:y0 + band], axis=0)
        if low:
            lowest[y0:y0 + band] = np.partition(buf[:k, y0:y0 + band], 1, axis=0)[1]
    _drop_buffer(buf, spill)
    return (med, lowest) if low else med


LONE_SHARE = 0.1            # of a pixel's light, at most this much in any of the eight around it: no star of a night is that narrow ...
STAR_SHARE, STARS = 0.25, 8     # ... whose stars, at least this many of them, give one of those eight this much ...
WIDE_SHARE = 0.07           # ... and, the bright ones, this much to a pixel of the same colour two away (about 1.7 px across)
NARROW_SHARE = 0.04         # with stars narrower than that: a star of 1.2 px gives a green pixel's red neighbour 0.06


_BESIDE = [(dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dy, dx) != (0, 0)]


def _around(img: np.ndarray, ys: np.ndarray, xs: np.ndarray, step: int) -> np.ndarray:
    """The eight pixels `step` away from each (ys, xs), in rising order; nothing (0) outside the picture."""
    out = np.zeros((len(ys), 8), img.dtype)
    for k, (dy, dx) in enumerate(_BESIDE):
        y, x = ys + step * dy, xs + step * dx
        inside = (y >= 0) & (y < img.shape[0]) & (x >= 0) & (x < img.shape[1])
        out[inside, k] = img[y[inside], x[inside]]
    return np.sort(out, axis=1)


def lone_pixels(med: np.ndarray, low: np.ndarray, cfa, known: np.ndarray | None, sigma: float) -> np.ndarray:
    """Hot pixels that the dark doesn't have (#1594), in the median of a night's lights: far above their surroundings, with
    next to nothing in the pixels around them, of whatever colour. A star lights those too, and when nothing was dithered it
    is as steady as a hot pixel. How much it lights them depends on the night's sharpness and on the filter, so a colour is
    only searched when its own stars show that they do. low: the lowest value of each pixel but one. A hot pixel is bright
    there as well; a star that moved from light to light isn't. known: the pixels that are dealt with already, by the dark.
    None says that there is no dark, so that all of the camera's hot pixels are to be found here (#1617): fainter ones
    count too, one of the pixels around may be hot as well, and a colour without stars that show their width is searched
    also, for what lights no pixel of its own colour either. (The stars of a dithered night fade in the median.)"""
    over = same_colour_highpass(med)
    if known is not None:
        over[known] = 0
    found = []                                      # the few pixels far above the rest: row, column, colour, in noise, in `low`
    for colour, sl in enumerate(channel_slices(cfa).values()):
        noise = 1.4826 * float(np.median(np.abs(np.concatenate([over[s][::3, ::3].ravel() for s in sl])))) or 1.0
        for s in sl:
            ys, xs = np.nonzero(over[s] > (3 if known is not None else 2) * sigma * noise)
            plane = low[s]
            lowest = (plane - median_filter(plane, 5))[ys, xs]
            found.append(np.column_stack([2 * ys + s[0].start, 2 * xs + s[1].start, np.full(len(ys), colour), np.full(len(ys), noise), lowest]))
    ys, xs, colour, noise, lowest = np.concatenate(found).T
    ys, xs = ys.astype(int), xs.astype(int)
    light, beside, two_away = over[ys, xs], _around(over, ys, xs, 1), _around(over, ys, xs, 2)
    peak = light > two_away[:, -1]
    star = peak & (beside[:, -1] > STAR_SHARE * light)
    centre = star & (light > beside[:, -1]) & (light > 12 * sigma * noise)  # one colour's peaks can be a star's flanks: not these
    enough = np.count_nonzero(centre) >= STARS
    if enough and np.median(two_away[centre, -1] / light[centre]) < WIDE_SHARE:
        # stars nearly as narrow as a pixel: only what is bright enough to show that it lights less beside it than they do
        hot = peak & (NARROW_SHARE * light > np.maximum(beside[:, -1], 3 * noise))
    elif known is None:
        limit = np.maximum(LONE_SHARE * light, 3 * noise)
        hot = (beside[:, -2] < limit) & (two_away[:, -2] < limit)
    else:
        shown = np.bincount(colour[star].astype(int), minlength=4) >= STARS
        hot = peak & (beside[:, -1] < LONE_SHARE * light) & shown[colour.astype(int)] & enough
    hot &= lowest > 0.5 * light
    lone = np.zeros(med.shape, bool)
    lone[ys[hot], xs[hot]] = True
    return lone


def hot_from_lights(paths: list[str], calib_fn, cfa, sigma: float, n: int = 15) -> np.ndarray | None:
    """Hot pixels without a dark, from the median of several lights (lone_pixels); None with fewer than five."""
    got = median_light(paths, calib_fn, n, low=True)
    return None if got is None else lone_pixels(*got, cfa, None, sigma)


_OFFS = [(dy, dx) for dy in (-4, -2, 0, 2, 4) for dx in (-4, -2, 0, 2, 4) if (dy, dx) != (0, 0)]


def same_colour_highpass(x: np.ndarray) -> np.ndarray:
    """Each pixel minus the median of its same-colour 5x5 neighbourhood (Bayer-safe)."""
    out = np.empty_like(x, dtype=np.float32)
    for dy in (0, 1):
        for dx in (0, 1):
            p = x[dy::2, dx::2]
            out[dy::2, dx::2] = p - median_filter(p, 5)
    return out


def _highpass_at(x: np.ndarray, idx: np.ndarray) -> np.ndarray:
    """same_colour_highpass at the given flat indices only (pixels at least 4 from the edge)."""
    w = x.shape[1]
    flat = x.ravel()
    neigh = np.stack([flat[idx + dy * w + dx] for dy, dx in _OFFS], axis=1)
    return flat[idx] - np.median(neigh, axis=1)


def _good_neighbour_median(plane: np.ndarray, bad: np.ndarray, ys: np.ndarray, xs: np.ndarray,
                           reach: int) -> np.ndarray:
    """Median of the good pixels within `reach` of each (ys, xs) in one colour plane (NaN if none)."""
    vals, ok = [], []
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            if dy == 0 and dx == 0:
                continue
            y, x = ys + dy, xs + dx
            inside = (y >= 0) & (y < plane.shape[0]) & (x >= 0) & (x < plane.shape[1])
            yc, xc = np.clip(y, 0, plane.shape[0] - 1), np.clip(x, 0, plane.shape[1] - 1)
            vals.append(plane[yc, xc])
            ok.append(inside & ~bad[yc, xc])
    v = np.where(np.stack(ok, 1), np.stack(vals, 1), np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)       # no good neighbour: NaN
        return np.nanmedian(v, axis=1)


def fix_hot(img: np.ndarray, hot: np.ndarray, cfa) -> np.ndarray:
    """Replace bad pixels (hot, cold, dead lines) by the median of their good same-colour
    neighbours (in place): the eight around it, or the 5x5 block of that colour where none of
    those is good. Bad neighbours are left out, so a dead column is filled from the columns beside it."""
    if hot is None or not hot.any():
        return img
    for _, sl in channel_slices(cfa).items():
        for s in sl:
            h = hot[s]
            if not h.any():
                continue
            plane = img[s]
            ys, xs = np.nonzero(h)
            rep = _good_neighbour_median(plane, h, ys, xs, 1)
            far = ~np.isfinite(rep)
            if far.any():
                rep[far] = _good_neighbour_median(plane, h, ys[far], xs[far], 2)
            good = np.isfinite(rep)
            plane[ys[good], xs[good]] = rep[good]
    return img


# --------------------------------------------------------------------------- bad pixels (#205)

BAD_MAP_DIR = "bad_pixel_maps"


def cold_from_dark(dark: np.ndarray, cfa, sigma: float) -> np.ndarray:
    """Pixels whose dark signal stands far below the rest of their colour (dead or stuck low)."""
    cold = np.zeros(dark.shape, bool)
    for _, sl in channel_slices(cfa).items():
        for s in sl:
            d = dark[s]
            med = float(np.median(d[::3, ::3]))
            mad = 1.4826 * float(np.median(np.abs(d[::3, ::3] - med))) or 1.0
            cold[s] |= d < med - sigma * mad
    return cold


def cold_from_flat(flat: np.ndarray, cfa, level: float, mask: np.ndarray | None = None) -> np.ndarray:
    """Pixels that answer light far less than their same-colour neighbours: below `level` times
    the median of the 5x5 block of their colour. Dust shadows are wide and shallow, so they stay;
    the edge of the image circle (outside the flat's usable field, eroded) is left alone."""
    cold = np.zeros(flat.shape, bool)
    inside = np.ones(flat.shape, bool) if mask is None else ndimage.binary_erosion(mask, iterations=8)
    for _, sl in channel_slices(cfa).items():
        for s in sl:
            p = flat[s]
            local = median_filter(p, 5)
            cold[s] |= inside[s] & (local > 0) & (p < level * local)
    return cold


def dead_lines(bad: np.ndarray, fraction: float) -> tuple[list[int], list[int]]:
    """Rows and columns where more than `fraction` of the pixels are bad: dead lines."""
    if not 0 < fraction < 1:
        return [], []
    rows = np.flatnonzero(bad.mean(axis=1) > fraction)
    cols = np.flatnonzero(bad.mean(axis=0) > fraction)
    return [int(r) for r in rows], [int(c) for c in cols]


def bad_pixel_map(cfa, cs: dict, thermal: np.ndarray | None = None, flat: np.ndarray | None = None,
                  flat_mask: np.ndarray | None = None) -> dict:
    """Hot and cold pixels and dead rows and columns from a master dark (its dark signal, the bias
    taken off where there is one) and/or a master flat: {"map", "hot", "cold", "rows", "cols"}."""
    shape = (thermal if thermal is not None else flat).shape
    hot = np.zeros(shape, bool)
    cold = np.zeros(shape, bool)
    if thermal is not None:
        hot |= hot_from_dark(thermal, cfa, cs["hot_sigma"])
        cold |= cold_from_dark(thermal, cfa, cs.get("cold_sigma", 10.0))
    if flat is not None and cs.get("cold_flat_level", 0.5) > 0:
        cold |= cold_from_flat(flat, cfa, cs.get("cold_flat_level", 0.5), flat_mask) & ~hot
    bad = hot | cold
    rows, cols = dead_lines(bad, cs.get("bad_line_fraction", 0.5))
    bad[rows, :] = True
    bad[:, cols] = True
    return {"map": bad, "hot": int(hot.sum()), "cold": int(cold.sum()), "rows": rows, "cols": cols}


def bad_map_path(maps_dir: Path, camera: str, shape) -> Path:
    return Path(maps_dir) / f"{_slug(camera or 'camera')}_{int(shape[0])}x{int(shape[1])}.npy"


def store_bad_map(maps_dir: Path, camera: str, bad: dict, date: str, source: str) -> Path | None:
    """Keep a camera's bad-pixel map (from darks) for nights with none. The map from the newest
    darks wins: an older night run later doesn't replace it. Returns the stored map, or None."""
    path = bad_map_path(maps_dir, camera, bad["map"].shape)
    meta = path.with_suffix(".json")
    if meta.exists() and path.exists():
        try:
            old = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = {}
        if str(old.get("date") or "") > str(date or ""):
            return None
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.stem + ".partial.npy")
    np.save(tmp, bad["map"].astype(np.uint8))
    os.replace(tmp, path)
    write_json(meta, {"camera": camera, "shape": list(bad["map"].shape), "date": date or "", "from": source,
                      "hot": bad["hot"], "cold": bad["cold"], "rows": bad["rows"], "cols": bad["cols"]})
    return path


def load_bad_map(maps_dir: Path, camera: str, shape) -> tuple[np.ndarray, dict] | None:
    """The camera's stored bad-pixel map for this sensor size, with its description; None if none."""
    path = bad_map_path(maps_dir, camera, shape)
    meta = path.with_suffix(".json")
    if not (path.exists() and meta.exists()):
        return None
    try:
        m = np.load(path).astype(bool)
        info = json.loads(meta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if m.shape != tuple(shape):
        return None
    return m, info


def describe_bad(b: dict) -> str:
    parts = [f"{b.get('hot', 0)} hot", f"{b.get('cold', 0)} cold"]
    rows, cols = b.get("rows") or [], b.get("cols") or []
    if rows:
        parts.append(("dead row " if len(rows) == 1 else "dead rows ") + ", ".join(map(str, rows[:8]))
                     + (" ..." if len(rows) > 8 else ""))
    if cols:
        parts.append(("dead column " if len(cols) == 1 else "dead columns ") + ", ".join(map(str, cols[:8]))
                     + (" ..." if len(cols) > 8 else ""))
    return ", ".join(parts)


# --------------------------------------------------------------------------- stage

def run_calibrate(out: Path, library: Path, settings: dict, reporter=None) -> dict:
    from .events import Reporter
    from .inventory import read_plan

    rep = reporter or Reporter(_program())
    cs = settings["calibrate"]
    cal = layout.at(out, CAL_DIR)
    cal.mkdir(parents=True, exist_ok=True)
    plan = read_plan(layout.at(out, "calibration_plan.csv"))
    sets = {s["id"]: s for s in json.loads(layout.at(out, "calibration_sets.json").read_text(encoding="utf-8"))["sets"]}
    shared = library / settings["general"]["output_dirname"] / "_calibration" / SHARED_CALIBRATION_DIR / "masters"
    maps_dir = shared.parent / BAD_MAP_DIR
    workers = _master_workers(out, cs, rep)

    # which masters: bias/dark first (flats need them), then flats
    entries: dict[str, dict] = {}
    where = (sets, cs, shared, cal)
    _build_masters({sid: (kind, None) for sid, kind in _dark_jobs(plan, sets).items()}, "bias/dark", where,
                   workers, entries, rep)
    glows = _find_glows(plan, where, workers, entries, rep)
    _build_masters(_flat_jobs(plan, sets, entries), "flat", where, workers, entries, rep)

    # previews of every master used
    for sid, e in entries.items():
        pv = cal / "previews" / f"{e['kind']}_{_slug(sid.split('/', 2)[-1])}.png"
        if not pv.exists():
            save_preview(np.load(e["file"]), pv, e["kind"])

    # per light group: what it uses, plus a hot-pixel map
    groups = {}
    shadows: dict[str, tuple] = {}            # each flat's dust shadows, found once for all its groups
    for row in plan:
        g = row["group"]
        groups[g] = info = _group_calibration(row, entries, sets, cs, cal, maps_dir, out, shadows)
        _group_glow(row, info, glows, rep)
        rep.info(_group_line(g, info))

    index = {"version": 1, "groups": groups,
             "masters": {sid: {k: v for k, v in e.items() if k != "sources"} for sid, e in entries.items()}}
    write_json(cal / "calibration.json", index)
    return _calibrate_summary(entries, groups, cal, shared, maps_dir)


def _find_glows(plan: list[dict], where, workers, entries: dict, rep) -> dict[str, dict]:
    """The amp glow of each dark in the plan that has one ({dark set id: {"file", "peak", "known"}}): its map, and its
    strength at every exposure that the darks at hand measure ({seconds: strength}, 1 in the dark itself). Darks of
    other exposures are built for that."""
    from . import ampglow
    sets, cs, _shared, cal = where
    out: dict[str, dict] = {}
    for row in plan:
        d, b = row.get("dark", "none"), row.get("bias", "none")
        if d in out or d not in entries or b not in entries or not (cs.get("dark_optimise", True) or row.get("dark_scale")):
            continue
        dark, bias = np.load(entries[d]["file"], mmap_mode="r"), np.load(entries[b]["file"], mmap_mode="r")
        glow = ampglow.find(dark - bias) if dark.shape == bias.shape else None
        if glow is None:
            continue
        known = {float(sets[d]["exposure_s"]): 1.0}
        others = {sid: ("dark", None) for sid in ampglow.other_darks(sets, d) if sid not in entries}
        extra = dict(entries)
        _build_masters(others, "dark (how the amp glow grows)", where, workers, extra, rep)
        for sid in ampglow.other_darks(sets, d):
            if sid in extra and (m := np.load(extra[sid]["file"], mmap_mode="r")).shape == bias.shape:
                share = ampglow.strength(glow, m - bias)
                if math.isfinite(share):
                    known[float(sets[sid]["exposure_s"])] = max(0.0, share)
        f = cal / f"glow_{_slug(d)}.npy"
        np.save(f, ampglow.picture(glow, dark.shape))
        save_preview(np.load(f), cal / "previews" / f"glow_{_slug(d)}.png", "glow")
        out[d] = {"file": str(f), "peak": round(glow["peak"], 2), "share_of_frame": round(glow["share"], 3),
                  "known": known}
    return out


def _group_glow(row: dict, info: dict, glows: dict, rep) -> None:
    """How a light group's dark gets its amp glow: apart, at the strength that its exposure asks for, when darks of
    two or more exposures show how it grows; with the rest of the dark as before when not, with a warning when that dark
    is scaled to another exposure."""
    from . import ampglow
    glow = glows.get(row.get("dark"))
    if not glow or not info["dark"]:
        return
    known = glow["known"]
    own = next(iter(known))
    info["glow"] = {k: v for k, v in glow.items() if k != "known"} | {"strength_at": {f"{t:g}": round(v, 4) for t, v in sorted(known.items())}}
    if len(known) < 2:
        info["glow"]["apart"] = False
        if info["dark_scale"]:
            text = (f"the dark has amp glow (up to {glow['peak']:.3g} above the rest), which needn't grow as the dark "
                    "current does, and darks of only one exposure can't show how: a corner may end too bright or too "
                    "dark. Darks of the lights' own exposure would settle it")
            info["notes"].append(text)
            rep.warning(f"{row['group']}: {text}")
        return
    at = own * float(info["dark_scale"] or 1.0)
    info["glow"].update(apart=True, scale=round(ampglow.growth(known, at), 4))
    rep.info(f"{row['group']}: the dark's amp glow is taken off apart, x{info['glow']['scale']:.3g} at {at:g} s "
             f"(from darks of {', '.join(f'{t:g}' for t in sorted(known))} s)")


def _group_calibration(row: dict, entries: dict, sets: dict, cs: dict, cal: Path, maps_dir: Path, out: Path,
                       shadows: dict) -> dict:
    """One light group's masters and its bad-pixel map: hot, cold and dead lines from the dark (and
    flat), else the camera's stored map."""
    info = _group_masters(row, entries, cs)
    flat_img = np.load(info["flat"]) if info["flat"] else None
    flat_mask = np.load(info["flat_mask"]).astype(bool) if info["flat_mask"] else None
    if info["dark"]:
        hot = _bad_from_dark(row, info, entries, sets, cs, maps_dir, flat_img, flat_mask)
        if cs["hot_from_lights"]:
            hot = _newer_than_the_dark(row["group"], info, cs, cal, out, hot)
    else:
        hot = _bad_without_dark(row, info, entries, cs, cal, maps_dir, out, flat_img, flat_mask)
    if hot is not None:
        hp = cal / f"hot_{_slug(row['group'])}.npy"
        np.save(hp, hot.astype(np.uint8))
        info["hot"] = str(hp)
    if info["flat"] and cs.get("flat_dust", True) and (sets.get(row.get("flat")) or {}).get("source") != "session":
        _flat_dust(row["group"], info, flat_img, cal, out, shadows)
    if not info["flat"] and cs.get("synthetic_flat"):
        _synthetic_flat(row["group"], info, cs, cal, out)
    elif not info["flat"]:
        info["notes"].append("no flat")
    return info


def _flat_dust(g: str, info: dict, flat: np.ndarray, cal: Path, out: Path, shadows: dict) -> None:
    """A flat from another session (calibrate.flat_dust): the dust shadows that this group's lights don't have
    are filled in (astrocore.flatdust), in a copy of the master that only this group uses. What was found is in
    info["flat_dust"] and, when something was filled in, its notes. shadows: the shadows of the flats looked at
    before, by file; this one's are added."""
    from . import flatdust
    calib = Calibrator(cal, info_override={g: {**info, "flat": None}})

    def unflatted(mosaic, meta):
        if not (info["bias"] or info["dark"] or float(np.mean(meta["black"])) > 0):
            raise ValueError("the lights' black level isn't known: there is no bias or dark")
        return calib.apply(mosaic, g, meta)[0]
    try:
        if info["flat"] not in shadows:
            shadows[info["flat"]] = flatdust.flat_shadows(flat)
        clean, found = flatdust.repair(flat, _group_lights(out, g), unflatted, _frames.read_mosaic,
                                       shadows[info["flat"]])
    except Exception as e:  # noqa: BLE001 - the flat as it is still works
        info["flat_dust"] = {"spots": None, "filled": 0, "why": f"not checked ({e})"}
        info["notes"].append(f"the flat's dust was not checked ({e})")
        return
    info["flat_dust"] = found
    if clean is None:
        return
    fp = cal / f"flat_dust_{_slug(g)}.npy"
    np.save(fp, clean)
    save_preview(clean, cal / "previews" / f"flat_dust_{_slug(g)}.png", "flat")
    info["flat_master"], info["flat"] = info["flat"], str(fp)
    info["notes"].append(f"{found['filled']} of the flat's {found['spots']} dust shadows are not in the lights: "
                         "filled in")


def _synthetic_flat(g: str, info: dict, cs: dict, cal: Path, out: Path) -> None:
    """No flat, and calibrate.synthetic_flat on: the vignetting fitted to the lights' sky (astrocore.synthflat)
    becomes the group's flat, marked approximate in info["synthetic_flat"] and its notes; or the note says
    why there is none."""
    from . import synthflat
    lights = _group_lights(out, g)
    calib = Calibrator(cal, info_override={g: info})
    flat, found = synthflat.build(lights, lambda m, meta: calib.apply(m, g, meta)[0], _frames.read_mosaic)
    info["synthetic_flat"] = found
    if flat is None:
        info["notes"].append(f"no flat; no synthetic flat either: {found['why']}")
        return
    fp, mp = cal / f"flat_synthetic_{_slug(g)}.npy", cal / f"flat_synthetic_{_slug(g)}_mask.npy"
    np.save(fp, flat)
    np.save(mp, (flat >= cs["flat_min_level"]).astype(np.uint8))
    save_preview(flat, cal / "previews" / f"flat_synthetic_{_slug(g)}.png", "flat")
    info["flat"], info["flat_mask"] = str(fp), str(mp)
    info["notes"].append(f"{synthflat.NOTE}: fitted to {found['frames']} lights' sky, corners "
                         f"{found['corner_fall']:.0%} darker")


def _master_dest(where, sid: str, kind: str, key: str) -> Path:
    """Where a master is kept: a library set's, and one's in the target's folder that serves several nights, in the
    shared folder (calibrate.share_library_masters), else in this run's calibration folder."""
    sets, cs, shared, cal = where
    s = sets[sid]
    if s["source"] in ("library", "target") and cs["share_library_masters"]:
        cam = _slug(s.get("camera") or "camera")
        return shared / cam / f"{kind}_{_slug(sid.split('/', 2)[-1])}_{key}.npy"
    return cal / f"{kind}_{_slug(sid)}_{key}.npy"


def _dark_jobs(plan, sets) -> dict[str, str]:
    """The bias and dark masters the plan needs (the lights' and the flats'): {set id: kind}."""
    jobs = {}
    for row in plan:
        for role in ("bias", "dark", "flat_dark", "flat_bias"):
            sid = row.get(role, "none")
            if sid and sid != "none" and sid in sets:
                kind = "bias" if role in ("bias", "flat_bias") else "dark"
                jobs[sid] = kind
    return jobs


def _flat_jobs(plan, sets, entries) -> dict[str, tuple]:
    """The flat masters the plan needs, each with the flat dark or flat bias master under it:
    {set id: ("flat", that master's file or None)}."""
    jobs = {}
    for row in plan:
        sid = row.get("flat", "none")
        if sid and sid != "none" and sid in sets:
            under = None
            for role in ("flat_dark", "flat_bias"):
                u = row.get(role, "none")
                if u in entries:
                    under = entries[u]["file"]
                    break
            jobs[sid] = ("flat", under)
    return jobs


def _master_workers(out: Path, cs: dict, rep) -> int:
    """How many masters to build at once: the setting, else as many as the processor and
    free memory allow, sized
    from the run's largest frame (measured memory per pixel: resources.BYTES_PER_PX["master"];
    a master streams its frames, so their number doesn't count)."""
    from .inventory import manifest_pixels
    from .resources import plan
    try:
        with open(layout.at(out, "manifest.csv"), newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
    except OSError:
        rows = []
    return plan("master", manifest_pixels(rows), cs["workers"], reporter=rep, what="calibration masters")


def _build_masters(jobs: dict[str, tuple], label: str, where, workers, entries: dict, rep) -> None:
    """Builds the masters in jobs ({set id: (kind, master under it)}) in worker processes, or reuses
    one built before with the same frames and settings; each goes into entries."""
    sets, cs = where[0], where[1]
    todo = []
    for sid, (kind, under) in jobs.items():
        paths = _evenly(sets[sid]["files"], cs["max_frames"])
        key = master_key(kind, paths, cs, under_key(under) + _file_scale(paths[0]))
        dest = _master_dest(where, sid, kind, key)
        if dest.exists() and dest.with_suffix(".json").exists():
            entries[sid] = {**json.loads(dest.with_suffix(".json").read_text(encoding="utf-8")), "reused": True}
            rep.info(f"{kind} master for {sid}: reusing {dest.name}")
            continue
        todo.append((sid, kind, paths, str(dest), under))
    if not todo:
        return
    zips.check_room(p for t in todo for p in t[2])
    rep.info(f"building {len(todo)} {label} master(s) from {sum(len(t[2]) for t in todo)} frames")
    with _workers.pool(max_workers=min(workers, len(todo)), threads=_workers.THREADS) as pool:
        futs = {pool.submit(_build, kind, paths, dest, cs["clip_sigma"], under, cs["flat_min_level"]): sid
                for sid, kind, paths, dest, under in todo}
        for done, fut in enumerate(as_completed(futs), 1):
            sid = futs[fut]
            try:
                entries[sid] = fut.result()
            except Exception as e:  # noqa: BLE001
                rep.warning(f"{sid}: master failed ({e})")
            rep.progress(done, len(todo), f"{label}: {sid}", every_s=0)


def _group_masters(row, entries, cs) -> dict:
    """A light group's calibration entry: the bias, dark (scaled when the plan says so and there is a
    bias) and flat masters it uses."""
    info = {"bias": None, "dark": None, "dark_scale": None, "flat": None, "flat_mask": None,
            "hot": None, "bad_pixels": None, "dark_optimise": bool(cs.get("dark_optimise", True)), "notes": [],
            "sets": {r: row.get(r, "none") for r in ("bias", "dark", "flat")}}
    b, d, f = row.get("bias", "none"), row.get("dark", "none"), row.get("flat", "none")
    if b in entries:
        info["bias"] = entries[b]["file"]
    if d in entries:
        info["dark"] = entries[d]["file"]
        if row.get("dark_scale"):
            info["dark_scale"] = float(row["dark_scale"])
            if not info["bias"]:
                info["notes"].append("scaled dark needs a bias; using the dark unscaled")
                info["dark_scale"] = None
    if f in entries:
        info["flat"] = entries[f]["file"]
        info["flat_mask"] = entries[f].get("mask_file")
    return info


def _bad_from_dark(row, info, entries, sets, cs, maps_dir, flat_img, flat_mask):
    """Hot, cold and dead lines from this night's dark (and flat), stored as the camera's map for
    nights without a dark."""
    d = row.get("dark", "none")
    camera = row.get("camera") or ""
    dk = np.load(info["dark"])
    cfa = entries[d]["cfa"]
    thermal = dk - (np.load(info["bias"]) if info["bias"] else 0.0)
    bp = bad_pixel_map(cfa, cs, thermal=thermal,
                       flat=flat_img if flat_img is not None and flat_img.shape == dk.shape else None,
                       flat_mask=flat_mask)
    stored = None
    if cs.get("keep_bad_pixel_maps", True) and camera:
        stored = store_bad_map(maps_dir, camera, bp, sets[d].get("date") or row.get("night") or "",
                               f"darks {d}")
    info["bad_pixels"] = {"from": "this night's dark", "map": str(stored) if stored else None,
                          **{k: bp[k] for k in ("hot", "cold", "rows", "cols")}}
    info["notes"].append(f"bad pixels from the dark: {describe_bad(bp)}")
    return bp["map"]


def _light_shape(lights: list) -> tuple | None:
    """The shape of the first light's mosaic, or None when it can't be read."""
    try:
        return _frames.read_mosaic(Path(lights[0]))[0].shape
    except Exception:  # noqa: BLE001 - an unreadable light: no stored map, the lights decide
        return None


def _shape_and_lights(g, cs, out, flat_img) -> tuple:
    """The frame shape (the flat's, or else the first light's) and the group's lights, when they're
    needed for the shape or for hot pixels from the lights."""
    shape = flat_img.shape if flat_img is not None else None
    lights = _group_lights(out, g) if (shape is None or cs["hot_from_lights"]) else []
    if shape is None and lights:
        shape = _light_shape(lights)
    return shape, lights


def _stored_bad(info, camera: str, shape, maps_dir):
    """The camera's stored bad pixel map for this shape, noted in info, or None when there is none."""
    got = load_bad_map(maps_dir, camera, shape)
    if got is None:
        return None
    hot, mi = got
    info["bad_pixels"] = {"from": f"stored map for {camera}"
                          + (f" (darks of {mi['date']})" if mi.get("date") else ""),
                          "map": str(bad_map_path(maps_dir, camera, shape)),
                          **{k: mi.get(k) for k in ("hot", "cold", "rows", "cols")}}
    info["notes"].append(f"bad pixels from {info['bad_pixels']['from']}: {describe_bad(mi)}")
    return hot


def _lights_hot(g, info, cs, cal, lights: list, hot):
    """Hot pixels found in the lights themselves (calibrate.hot_from_lights), added to hot."""
    calib = Calibrator(cal, info_override={g: info})
    m0, meta0 = _frames.read_mosaic(Path(lights[0]))
    hl = hot_from_lights(lights, lambda m, meta: calib.apply(m, g, meta, cosmetic=False)[0],
                         meta0["cfa"], cs["hot_sigma"])
    if hl is not None:
        info["notes"].append(f"hot pixels from the lights (no dark): {int(hl.sum())}")
        hot = hl if hot is None or hot.shape != hl.shape else (hot | hl)
    return hot


def _newer_than_the_dark(g, info, cs, cal, out, hot):
    """The bad pixels with the hot ones that came after the dark was made (lone_pixels), or that it doesn't show."""
    lights = _group_lights(out, g)
    if len(lights) < 5:
        return hot
    calib = Calibrator(cal, info_override={g: info})
    got = median_light(lights, lambda m, meta: calib.apply(m, g, meta, cosmetic=False)[0], n=9, low=True)
    if got is None or got[0].shape != hot.shape:
        return hot
    lone = lone_pixels(*got, _frames.read_mosaic(Path(lights[0]))[1]["cfa"], hot, cs["hot_sigma"])
    if lone.any():
        info["notes"].append(f"hot pixels that the dark doesn't have, from the lights: {int(lone.sum())}")
        info["bad_pixels"]["from_lights"] = int(lone.sum())
    return hot | lone


def _bad_without_dark(row, info, entries, cs, cal, maps_dir, out, flat_img, flat_mask):
    """No dark: the camera's stored map, cold pixels from the flat, and hot pixels from the lights
    (calibrate.hot_from_lights), together."""
    g = row["group"]
    camera = row.get("camera") or ""
    hot = None
    shape, lights = _shape_and_lights(g, cs, out, flat_img)
    if shape and camera and cs.get("keep_bad_pixel_maps", True):
        hot = _stored_bad(info, camera, shape, maps_dir)
    if flat_img is not None and cs.get("cold_flat_level", 0.5) > 0:
        hot = _cold_from_flat(row, info, entries, cs, flat_img, flat_mask, hot)
    if cs["hot_from_lights"] and lights:
        hot = _lights_hot(g, info, cs, cal, lights, hot)
    return hot


def _cold_from_flat(row, info, entries, cs, flat_img, flat_mask, hot):
    """Cold pixels from the flat, added to hot."""
    cfa_f = entries[row.get("flat", "none")]["cfa"]
    fb = bad_pixel_map(cfa_f, cs, flat=flat_img, flat_mask=flat_mask)
    if fb["map"].any():
        hot = fb["map"] if hot is None else (hot | fb["map"])
        info["notes"].append(f"cold pixels from the flat: {describe_bad(fb)}")
        if not info["bad_pixels"]:
            info["bad_pixels"] = {"from": "the flat", "map": None,
                                  **{k: fb[k] for k in ("hot", "cold", "rows", "cols")}}
    return hot


def _group_line(g, info) -> str:
    """The log line for a light group: which masters it uses and its bad pixels."""
    return (f"{g}: bias {'yes' if info['bias'] else 'no'}, dark "
            f"{('scaled x%.3g' % info['dark_scale']) if info['dark_scale'] else ('yes' if info['dark'] else 'no')}, "
            f"flat {('synthetic (approximate)' if info.get('synthetic_flat', {}).get('used') else 'yes') if info['flat'] else 'no'}"
            + (f" ({n} of its {info['flat_dust']['spots']} dust shadows are not in the lights: filled in)"
               if (n := (info.get("flat_dust") or {}).get("filled")) else "")
            + (f", {int(np.load(info['hot']).sum())} bad pixels"
               + (f" ({info['bad_pixels']['from']})" if info.get("bad_pixels") else "") if info["hot"] else ""))


def _calibrate_summary(entries, groups, cal, shared, maps_dir) -> dict:
    """run_calibrate's result: the masters by kind, how many were reused, what each group uses."""
    return {"status": "ok", "masters": len(entries),
            "by_kind": {k: sum(e["kind"] == k for e in entries.values()) for k in ("bias", "dark", "flat")},
            "reused": sum(bool(e.get("reused")) for e in entries.values()),
            "groups": {g: {"bias": bool(i["bias"]), "dark": bool(i["dark"]), "flat": bool(i["flat"]),
                           "synthetic_flat": bool((i.get("synthetic_flat") or {}).get("used")),
                           "flat_dust_filled": (i.get("flat_dust") or {}).get("filled", 0),
                           "bad_pixels": (i.get("bad_pixels") or {}).get("from")}
                       for g, i in groups.items()},
            "outputs": {"calibration": str(cal / "calibration.json"), "previews": str(cal / "previews"),
                        "shared_masters": str(shared), "bad_pixel_maps": str(maps_dir)}}


def _group_lights(out: Path, group: str) -> list[str]:
    import csv
    with open(layout.at(out, "manifest.csv"), newline="", encoding="utf-8") as fh:
        return [r["path"] for r in csv.DictReader(fh) if r.get("group") == group and r.get("cls") == "light"]


# --------------------------------------------------------------------------- applying

MAX_DARK_K = 3.0             # the fitted dark current: at most this many times the dark's own, or this many times
                             # what the exposures give when that is more (about 10 °C warmer than the darks)


class Calibrator:
    """Loads masters on demand and calibrates raw mosaics for the stack stage."""

    def __init__(self, cal_dir: Path, info_override: dict | None = None):
        self.dir = Path(cal_dir)
        idx = self.dir / "calibration.json"
        self.groups = json.loads(idx.read_text(encoding="utf-8"))["groups"] if idx.exists() else {}
        if info_override:
            self.groups = {**self.groups, **info_override}
        self._cache: dict[str, np.ndarray] = {}

    def _load(self, path: str) -> np.ndarray:
        if path not in self._cache:
            if len(self._cache) > 8:
                self._cache.pop(next(iter(self._cache)))
            self._cache[path] = np.load(path)
        return self._cache[path]

    def describe(self, group: str) -> dict:
        return self.groups.get(group, {})

    last_dark_k: float | None = None

    def _probe(self, g: dict, cfa) -> dict:
        """Pixels where the dark current has a strong pixel-to-pixel pattern (hot and warm
        pixels), with that pattern: what a light is compared with to fit its dark current."""
        key = f"probe|{g['dark']}|{g['bias']}"
        if key not in self._cache:
            thermal = self._load(g["dark"]) - self._load(g["bias"])
            hp = same_colour_highpass(thermal)
            h, w = thermal.shape
            edge = np.zeros(thermal.shape, bool)
            edge[4:h - 4, 4:w - 4] = True
            a = np.abs(hp)
            cut = float(np.percentile(a[edge], 99.5))
            idx = np.flatnonzero(edge & (a >= cut))
            self._cache[key] = {"idx": idx, "t": hp.ravel()[idx].astype(np.float64), "shape": thermal.shape}
        return self._cache[key]

    def fit_dark(self, raw_minus_bias: np.ndarray, g: dict, cfa) -> float | None:
        """Dark optimisation: the scale of the master's dark current that best matches this
        light's own hot/warm-pixel pattern (robust least squares). Corrects for a sensor
        warmer or cooler than when the darks were taken, and for scaled darks. At most MAX_DARK_K, or
        MAX_DARK_K times the scale that the exposures give when the dark is scaled up."""
        pr = self._probe(g, cfa)
        idx, t = pr["idx"], pr["t"]
        if idx.size < 200:
            return None
        lv = _highpass_at(raw_minus_bias, idx).astype(np.float64)
        k = float(np.dot(lv, t) / np.dot(t, t))
        for _ in range(3):
            e = lv - k * t
            s = 1.4826 * float(np.median(np.abs(e))) or 1e-9
            ok = np.abs(e) < 4 * s                  # stars, cosmic rays
            if ok.sum() < 100:
                return None
            k = float(np.dot(lv[ok], t[ok]) / np.dot(t[ok], t[ok]))
        return float(np.clip(k, 0.0, MAX_DARK_K * max(1.0, float(g.get("dark_scale") or 1.0))))

    def apply(self, mosaic: np.ndarray, group: str, meta: dict, cosmetic: bool = True):
        """Return (calibrated ADU above black as float32, usable-pixel mask or None)."""
        g = self.groups.get(group, {})
        img = mosaic.astype(np.float32, copy=True)
        self.last_dark_k = None
        self._subtract_dark(img, g, meta)
        if cosmetic and g.get("hot"):
            fix_hot(img, self._load(g["hot"]).astype(bool), meta["cfa"])
        mask = None
        if g.get("flat"):
            mask = self._divide_flat(img, g)
        return img, mask

    def _subtract_dark(self, img: np.ndarray, g: dict, meta: dict) -> None:
        """Take the dark (scaled, when optimised or scaled, over the bias), else the bias, else the
        camera's black level off `img`, in place."""
        if g.get("dark") and g.get("bias") and (g.get("dark_optimise") or g.get("dark_scale")):
            bias = self._load(g["bias"])
            img -= bias
            k = self.fit_dark(img, g, meta["cfa"]) if g.get("dark_optimise") else None
            if k is None:
                k = float(g.get("dark_scale") or 1.0)
            self.last_dark_k = k
            thermal = self._load(g["dark"]) - bias
            glow = g.get("glow") or {}
            if glow.get("apart"):                       # the amp glow grows its own way (ampglow)
                own = self._load(glow["file"])
                thermal -= own
                img -= own * np.float32(glow["scale"])
            img -= thermal * np.float32(k)
        elif g.get("dark"):
            img -= self._load(g["dark"])
        elif g.get("bias"):
            img -= self._load(g["bias"])
        else:
            img -= float(np.mean(meta["black"]))

    def _divide_flat(self, img: np.ndarray, g: dict) -> np.ndarray:
        """Divide `img` by the group's flat in place, zeroing where the flat is unusable; the usable mask."""
        flat = self._load(g["flat"])
        mask = self._load(g["flat_mask"]).astype(bool) if g.get("flat_mask") else flat > 0.05
        np.divide(img, flat, out=img, where=mask)
        img[~mask] = 0.0
        return mask
