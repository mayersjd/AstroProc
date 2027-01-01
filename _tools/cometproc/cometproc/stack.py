"""Stage 4: two stacks of the same frames, one aligned on the stars and one on the comet.

* stars/: every frame mapped by its star alignment. Each frame's comet (a circle
  of stack.comet_mask_scale x its coma radius) is left out, so the comet does not
  smear along its path; what is left is a deep, sharp star field.
* comet/: every frame mapped by its comet alignment. The stars found in the star
  stack are left out of each frame (mapped back onto it and grown by
  stack.star_mask_px), and the leave-one-out clipping takes care of the rest, so
  the stars, which move against the comet, vanish and the comet is sharp.

Both use deepskyproc's calibration and its two-pass streaming stack (weighted
mean, then a leave-one-out Student-t clip): saturated pixels of each frame are
left out, so a comet whose centre saturates in long exposures is filled in by the
shorter ones (HDR). Before stacking, the fixed sensor pattern (warm pixels, dark
residue, dust the flat missed) is measured from the lights with each frame's
comet left out, and removed; the dust in it that the flat missed is the
calibration check (astrocore.calcheck: stacks.json's calibration_check and
calibration_check_<group>.jpg).

Both stacks share the reference frame's coordinates: at the reference time the
comet and the stars sit where they are in the stars stack, so the finish stage
can put the two together directly.

With stack.animation, the star-aligned frames (comet included) are also summed in
short runs of consecutive frames at reduced size, for the motion animation.

Outputs in stacks/ (the stacks in linear, the rest in details: astrocore.layout): stars/ and comet/ (stack_float32.tif, stack.fits, preview.jpg,
maps.npz, report.json), star_mask.npz, animation/ (frames.npz, frames.json),
stacks.json.
"""
from __future__ import annotations

import contextlib

import json
import math
import shutil
import time
from pathlib import Path

import numpy as np

from astrocore import frames as _frames
from astrocore import layout
from astrocore import stack as _dstack
from astrocore import stars as _stars
from astrocore.events import clean, write_json
from astrocore.render import load_npz, previews, write_fits, write_float

# --------------------------------------------------------------------------- per frame (workers)

exclusion = _dstack.exclusion            # a frame's comet and/or stars, left out (astrocore.stack.exclusion)


def load_frame(path: str, group: str, cal_dir: str, pattern: str | None, fr: dict):
    """Calibrated mosaic with the usable-pixel mask; the frame's exclusions removed from the mask."""
    mosaic, meta, img, mask = _dstack._load_calibrated(path, group, cal_dir, pattern)
    ex = exclusion(fr, img.shape)
    field = mask if mask is not None else np.ones(img.shape, bool)
    use = field & ~ex if ex is not None else field
    return mosaic, meta, img, field, use


def accumulate(job: dict) -> dict:
    """The per-frame loop shared with deepskyproc (astrocore.stack.accumulate), with each frame's exclusions
    left out (not counted as saturated; their weight in swex), a frame's own noise as the least deviation pass 2
    clips and, in pass 1 with job["anim_scale"], the animation sums. job["transform"]: "m_star" or "m_comet"."""
    return _dstack.accumulate({**job, "exclusions": True, "noise_floor": "frame"})


# --------------------------------------------------------------------------- fixed sensor pattern

def pattern_frame(path: str, group: str, cal_dir: str, fr: dict):
    try:
        _, meta, img, field, use = load_frame(path, group, cal_dir, None, fr)
    except Exception:  # noqa: BLE001
        return None
    return path, np.clip(img, -65000, 65000).astype(np.float16), use


def measure_pattern(frames: list[dict], group: str, cal_dir: Path, shape, ref_bg, cfa, ss: dict, workers: int, rep):
    """deepskyproc's fixed-pattern measurement (astrocore.stack.measure_pattern) on star-aligned
    frames, with each frame's comet left out (it stays near the same place on the sensor when the
    comet was kept centred, and would otherwise be taken for a pattern)."""
    return _dstack.measure_pattern(frames, group, cal_dir, shape, ref_bg, cfa, ss, workers, rep,
                                   load=lambda f: (pattern_frame, (f["path"], group, str(cal_dir), f)),
                                   matrix="m_star", overflow_nan=False)


# --------------------------------------------------------------------------- star mask

MAX_STAR_AREA = 300          # half-res px: a larger object in the star stack isn't one star's image but a bright
                             # coma with the stars in it, or a star with its glow and spikes
MAX_STAR_HALF = 15           # ... and a star's light falls to half within this many half-res px, saturated or not
WIDE_BLOCKS = 11             # blocks of 4 half-res px: light as wide as this many isn't a star's (#1580)


def _star_reach(ring: np.ndarray, flat: np.ndarray, limit: float, star_half: float = MAX_STAR_HALF) -> float:
    """How far a star's light reaches above `limit` (half-res px); 0 when the peak isn't a star. ring: its
    radial profile; flat: the same with the surroundings' light taken off, which also takes a wide glow off.
    star_half: how wide this picture's stars are. A peak much wider than that is the comet's own light, unless it
    is bright enough to be a star that is full in the middle (#1580)."""
    ring = ring - np.nanmedian(ring[60:])
    half = np.flatnonzero(~(flat > 0.5 * flat[0]))
    if not half.size or half[0] > (MAX_STAR_HALF if flat[0] > 100 * limit else 2 * star_half + 1):
        return 0.0                                           # a step in the coma, not a star
    r = int(np.append(np.flatnonzero(~(flat > limit)), 60)[0])
    a, b = max(r, 2), min(2 * max(r, 2), 60)
    if ring[b] < 0.35 * ring[a]:                             # a star's glow goes on (about as r^-2.5: 0.18), and
        r = int(np.append(np.flatnonzero(~(ring > limit)), 60)[0])       # not a sloping coma
    return float(max(1, min(r, 60)))


def _star_half(sm: np.ndarray, lab: np.ndarray, objs: list, limit: np.ndarray) -> float:
    """How far from its centre a star of this picture falls to half its light (half-res px): the middle one of the small
    objects' own. 2 without enough of them."""
    halves = []
    for i, box in objs:
        a = np.where(lab[box] == i, sm[box], 0.0)
        top = float(a.max())
        if top > 5 * float(limit[box].mean()):
            halves.append(np.sqrt(np.count_nonzero(a > 0.5 * top) / np.pi))
    return float(np.median(halves)) if len(halves) >= 5 else 2.0


def _stars_within(res: np.ndarray, inside: np.ndarray, limit: np.ndarray, empty: np.ndarray,
                  star_half: float = MAX_STAR_HALF) -> np.ndarray:
    """The stars in a large object (`inside`, half-res) of the background-free star stack `res`: the coma is
    taken off as the median of its surroundings, wide against a star and narrow against a coma, and each star
    is covered out to where its own light falls to `limit` (#1386). empty: where the comet was left out of
    every frame, so that nothing was stacked."""
    from scipy import ndimage

    from .comet import comet_mask, radial_profile
    if empty.any() and not empty.all():
        # the cut-out would pull the level down all round it: it takes its nearest neighbours' light
        near = ndimage.distance_transform_edt(ndimage.binary_dilation(empty, iterations=2), return_distances=False,
                                              return_indices=True)
        res = res[tuple(near)]
    level = ndimage.median_filter(res[::2, ::2], size=13, mode="nearest")
    level = np.repeat(np.repeat(level, 2, axis=0), 2, axis=1)[:res.shape[0], :res.shape[1]]
    flat = res - level
    sm = ndimage.gaussian_filter(ndimage.median_filter(flat, size=3), 1.0)
    # in a coma, a star also has to stand out from its light: the median leaves some of the coma's own curve,
    # and more light brings more noise
    limit = np.maximum(limit, 0.1 * level)
    det = inside & ~empty & (sm > limit)
    lab, n = ndimage.label(det, structure=np.ones((3, 3)))
    out = np.zeros(res.shape, bool)
    h, w = res.shape
    for i, box in enumerate(ndimage.find_objects(lab), 1):
        left = lab[box] == i
        for _ in range(40):                                  # its stars, the brightest first; then their spikes
            if left.sum() < 4:
                break
            yy, xx = np.nonzero(left)
            k = int(np.argmax(sm[box][left]))
            by, bx = int(yy[k]), int(xx[k])
            y, x = by + box[0].start, bx + box[1].start
            r = _star_reach(radial_profile(res, x, y, 80)[0], radial_profile(flat, x, y, 80)[0], float(limit[y, x]), star_half)
            if r <= 0:
                left &= ~comet_mask(left.shape, bx, by, 5.0)
                continue
            y0, y1, x0, x1 = max(0, y - 61), min(h, y + 62), max(0, x - 61), min(w, x + 62)
            out[y0:y1, x0:x1] |= comet_mask((y1 - y0, x1 - x0), x - x0, y - y0, r)
            out[box] |= left & comet_mask(left.shape, bx, by, 2.0 * r)
            left &= ~comet_mask(left.shape, bx, by, 2.0 * r)
    return out


def _without_slopes(lum: np.ndarray, vh: np.ndarray, empty: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The half-res star stack without everything that is wide against a star: the sky's own slopes, up to the picture's
    edge, and the comet's light round its cut-out (#1580). The cut-out, where nothing was stacked, takes its nearest
    neighbours' light first: its edge is no step then. Also that wide light itself, over the sky's median."""
    from scipy import ndimage
    away = ndimage.binary_dilation(empty, iterations=2) | ~vh
    if away.any() and not away.all():
        near = ndimage.distance_transform_edt(away, return_distances=False, return_indices=True)
        lum = lum[tuple(near)]
    small = _frames.block_mean(lum, 4)
    size = WIDE_BLOCKS
    # past an edge, a slope goes on as it is: mirrored about its edge value, so the median there stays on it
    pad = size // 2
    wide = np.pad(small, pad, mode="reflect", reflect_type="odd")
    level = ndimage.gaussian_filter(ndimage.median_filter(wide, size=size)[pad:-pad, pad:-pad], 1.5, mode="nearest")
    yy, xx = ((np.arange(n) + 0.5) / 4 - 0.5 for n in lum.shape)
    level = ndimage.map_coordinates(level, np.meshgrid(yy, xx, indexing="ij"), order=1, mode="nearest")
    return np.where(vh & ~empty, lum - level, 0.0), np.clip(level - np.median(level), 0, None)


def _noise_here(res: np.ndarray, ok: np.ndarray, block: int = 32) -> np.ndarray:
    """The pixel noise round each half-res pixel: more in the comet's light, and where few frames cover it (#1580)."""
    from scipy import ndimage
    h, w = res.shape
    d = np.where(ok[:, 1:] & ok[:, :-1], np.abs(res[:, 1:] - res[:, :-1]), np.nan)
    gh, gw = max(1, h // block), max(1, (w - 1) // block)
    grid = np.full((gh, gw), np.nan)
    for i in range(gh):
        for j in range(gw):
            cut = d[i * h // gh:(i + 1) * h // gh, j * (w - 1) // gw:(j + 1) * (w - 1) // gw]
            if np.isfinite(cut).sum() >= 100:
                grid[i, j] = 1.4826 * np.nanmedian(cut) / np.sqrt(2)
    if not np.isfinite(grid).any():
        return np.full(res.shape, _stars.robust_noise(np.where(ok, res, np.nan)))
    near = ndimage.distance_transform_edt(~np.isfinite(grid), return_distances=False, return_indices=True)
    grid = grid[tuple(near)]
    yy, xx = ((np.arange(n) + 0.5) * g / n - 0.5 for n, g in ((h, gh), (w, gw)))
    return ndimage.map_coordinates(grid, np.meshgrid(yy, xx, indexing="ij"), order=1, mode="nearest")


def star_mask(stack: np.ndarray, valid: np.ndarray, grow_px: int, depth: np.ndarray | None = None,
              sigma: float = 4.0) -> tuple[np.ndarray, int]:
    """Stars in the star stack (full resolution, reference coordinates), grown by grow_px.
    depth: fraction of the frames behind each pixel; where few frames cover it (around where the
    comet was left out) the noise is higher and the threshold follows it."""
    from scipy import ndimage
    lum = _frames.block_mean(np.nan_to_num(stack).mean(axis=2), 2)
    vh = _frames.block_mean(valid.astype(np.float32), 2) > 0.99
    empty = _frames.block_mean((stack == 0).all(axis=2).astype(np.float32), 2) > 0
    res, wide_light = _without_slopes(lum, vh, empty)
    rel = np.ones_like(lum)
    if depth is not None:
        dh = _frames.block_mean(depth.astype(np.float32), 2)
        dmax = float(np.percentile(dh[vh], 95)) if vh.any() else 1.0
        rel = np.sqrt(dmax / np.clip(dh, 0.05 * dmax, None))
    ok = vh & ~empty
    noise = np.maximum(_stars.robust_noise(np.where(ok & (rel < 1.2), res, np.nan)) * rel, _noise_here(res, ok))
    sm = ndimage.gaussian_filter(ndimage.median_filter(res, size=3), 1.0)
    # in the comet's light a star also has to stand out from that light, whose own curve isn't quite gone
    limit = np.maximum(sigma * noise * 0.282 * 1.2, 0.05 * wide_light)
    det = ok & (sm > limit)
    lab, n = ndimage.label(det, structure=np.ones((3, 3)))
    if n == 0:
        return np.zeros(stack.shape[:2], bool), 0
    idx = np.arange(1, n + 1)
    area = ndimage.sum(det, lab, idx)
    # stars only: compact things (the comet was left out of every frame; what's left of a tail
    # beyond that is large and diffuse), not streaks along the rows (a sensor's banding)
    objs = ndimage.find_objects(lab)
    hh = np.array([o[0].stop - o[0].start if o else 1 for o in objs])
    ww = np.array([o[1].stop - o[1].start if o else 1 for o in objs])
    long = np.maximum(hh, ww) > 4 * np.minimum(hh, ww)       # a streak may have a star in it
    keep = (area >= 4) & (area <= MAX_STAR_AREA) & ~long
    mh = np.isin(lab, idx[keep])
    found = int(keep.sum())
    half = _star_half(sm, lab, [(i, objs[i - 1]) for i in idx[keep]], limit)
    for i in idx[(area > MAX_STAR_AREA) | (long & (area >= 4))]:
        box = tuple(slice(max(0, s.start - 60), s.stop + 60) for s in objs[i - 1])       # with some surroundings
        more = _stars_within(res[box], lab[box] == i, limit[box], empty[box], half)
        mh[box] |= more
        found += int(ndimage.label(more, structure=np.ones((3, 3)))[1])
    mh = ndimage.binary_dilation(mh, iterations=max(1, (grow_px + 1) // 2))
    full = np.repeat(np.repeat(mh, 2, axis=0), 2, axis=1)
    out = np.zeros(stack.shape[:2], bool)
    out[:full.shape[0], :full.shape[1]] = full[:out.shape[0], :out.shape[1]]
    return out, found


# --------------------------------------------------------------------------- one stack

# cometproc's stack (accumulate / run_one), bytes per sensor pixel by sum precision, measured with
# made-up 12-megapixel frames through the real code; see astrocore.resources.band_memory
STACK_MEMORY = {
    "double": {"worker_fixed": 64.0, "worker_band": 81.0, "parent_loop_fixed": 32.0, "parent_loop_band": 132.0,
               "parent_pictures": 120.0, "result": 68.0},
    "single": {"worker_fixed": 64.0, "worker_band": 57.0, "parent_loop_fixed": 32.0, "parent_loop_band": 93.0,
               "parent_pictures": 120.0, "result": 44.0},
}


def _work_chunks(order: list[dict], anim_bins: int) -> list[list[dict]]:
    """The parts the stack is summed in (astrocore.stack.split_frames), in time order; whole animation bins when
    animating."""
    parts = _dstack.split_frames(order)
    if anim_bins:
        # consecutive frames per animation bin (unless the caller binned them, e.g. by time); a part
        # is whole bins
        if not all(f.get("bin") is not None for f in order):
            edges = np.linspace(0, len(order), anim_bins + 1).round().astype(int)
            for b in range(anim_bins):
                for f in order[edges[b]:edges[b + 1]]:
                    f["bin"] = b
        split = np.linspace(0, anim_bins, min(len(parts), anim_bins) + 1).round().astype(int)
        chunks = [[f for f in order if a <= f["bin"] < b] for a, b in zip(split[:-1], split[1:], strict=True)]
    else:
        chunks = parts
    return [c for c in chunks if c]


def _accumulate_options(cal_dir: Path, shape, ref: dict, patterns: dict, transform: str, settings: dict,
                        frames: list[dict], anim_bins: int, anim_scale: float | None) -> dict:
    """What every accumulate worker needs to know."""
    ss = settings["stack"]
    return {"cal_dir": str(cal_dir), "shape": list(shape), "ref_bg": ref["bg"], "sat_level": ss["saturation_level"],
            "interp": ss["interpolation"], "clip_sigma": ss["clip_sigma"], "min_clip_frames": ss["min_clip_frames"],
            "patterns": patterns, "transform": transform,
            "anim_scale": (anim_scale or ss["animation_scale"]) if anim_bins else None,
            "precision": settings["stack"].get("_precision", "double"),
            "trail_mask": _dstack.trail_mode(ss) == "mask" and _dstack.trail_options(ss) is not None
            and any(f.get("trails") for f in frames)}


def _trail_fraction(n: np.ndarray, ntrail) -> np.ndarray | None:
    """The share of each pixel's values masked as trails (None when trails weren't masked)."""
    if ntrail is None:
        return None
    tot = n + ntrail
    return np.where(tot > 0, ntrail / np.maximum(tot, 1), 0).astype(np.float32)


def _stack_maps(res: dict, frames: list[dict], work: Path, out_dir: Path) -> tuple[np.ndarray, np.ndarray, dict]:
    """Finish the stack in place, save its maps, and return the stack, its valid pixels and the map figures."""
    stack, sw, cover_w, sat_w, ex_w = res["stack"], res["sw"], res["swcov"], res["swsat"], res["swex"]
    ncount, nrej, ntrail = res["ncount"], res["nrej"], res.get("ntrail")
    res.clear()
    n = ncount.astype(np.float32)
    del ncount
    trail_frac = _trail_fraction(n, ntrail)
    del ntrail
    have = sw > 0
    wsum = float(sum(f["w"] for f in frames))
    covered = cover_w > 0
    sat_frac = np.where(covered, sat_w / np.maximum(cover_w, 1e-9), 0.0).astype(np.float32)
    ex_frac = np.where(covered, ex_w / np.maximum(cover_w, 1e-9), 0.0).astype(np.float32)
    # no unsaturated value anywhere: the brightest valid value (star and comet cores show white);
    # only left out (masked), never saturated: a hole, filled in the finish stage
    hole = covered & ~have & (sat_w <= 0)
    sat_all = covered & ~have & ~hole
    _dstack.fill_clipped(stack, have, sat_all)
    stack[~covered | hole] = 0.0
    rej_frac = np.where(n > 0, nrej / np.maximum(n, 1), 0).astype(np.float32)
    del n, nrej
    shutil.rmtree(work, ignore_errors=True)
    depth = (sw / max(wsum, 1e-9)).astype(np.float32)
    valid = covered & ~hole & (cover_w >= 0.5 * wsum)
    extra = {}
    masked_fraction = None
    if trail_frac is not None:
        extra["trails"] = trail_frac.astype(np.float16)
        masked_fraction = float(trail_frac[valid].mean()) if valid.any() else 0.0
        del trail_frac
    np.savez_compressed(layout.to(out_dir, "maps.npz"), coverage=(cover_w / wsum).astype(np.float16),
                        depth=depth.astype(np.float16), saturated=sat_frac.astype(np.float16),
                        excluded=ex_frac.astype(np.float16), hole=hole, rejected=rej_frac.astype(np.float16), **extra)
    del extra
    figures = {"rejected_fraction": float(rej_frac[valid].mean()) if valid.any() else 0,
               "hole_fraction": float(hole[covered].mean()) if covered.any() else 0.0,
               "saturated_everywhere": int(sat_all.sum()), "masked_fraction": masked_fraction}
    # only the stack and its valid pixels from here on: the maps are saved, and the pictures need
    # memory of their own (a large sensor's main process peaks here)
    del sw, cover_w, sat_w, ex_w, sat_frac, ex_frac, rej_frac, depth, have, covered, hole, sat_all
    return stack, valid, figures


def _sky_wcs(meta: dict, transform: str):
    """The reference frame's plate solution for the stack aligned on the stars (it keeps that frame's pixel
    grid); None for the comet-aligned stack, whose stars are trailed and which is on the sky only at the
    reference time (#1226)."""
    w = (meta or {}).get("sky_wcs")
    if transform == "m_comet" or not w:
        return None
    from astrocore.platesolve import WCS
    return WCS.from_dict(w)


def _sky_keys(meta: dict, transform: str) -> dict:
    from astrocore.chart import wcs_header
    w = _sky_wcs(meta, transform)
    return wcs_header(w) if w is not None else {}


def _stack_images(stack: np.ndarray, valid: np.ndarray, out_dir: Path, frames: list[dict], transform: str,
                  meta: dict | None) -> tuple[list, list[float]]:
    """Write the stack's float TIFF, FITS and previews; return the pictures and the background noise."""
    images = [write_float(layout.to(out_dir, "stack_float32.tif"), stack)]
    meta = meta or {}
    images.append(write_fits(layout.to(out_dir, "stack.fits"), stack, {
        "OBJECT": meta.get("object"), "INSTRUME": meta.get("camera"), "EXPTIME": meta.get("total_exposure_s"),
        "STACKCNT": len(frames), "DATE-OBS": meta.get("date_obs"), "PROGRAM": "cometproc",
        "BAYERPAT": "none (demosaiced RGB)", "COMMENT": f"aligned on the {'comet' if transform == 'm_comet' else 'stars'}",
        **_sky_keys(meta, transform)}))
    from astrocore.defaults import DEFAULTS as _DSK
    pv = previews(stack, valid, _DSK["render"], out_dir, "preview", 92, False)
    images += pv["images"]
    sv = _frames.block_mean(valid.astype(np.float32), 8) > 0.99
    bg_noise = [_stars.robust_noise(np.where(sv, _frames.block_mean(stack[..., c], 8), np.nan)) for c in range(3)]
    return images, bg_noise


def _stack_report(name: str, frames: list[dict], transform: str, ref: dict, patterns: dict, bg_noise: list,
                  figures: dict, t0: float, out_dir: Path, rep) -> dict:
    """Write and log the stack's report."""
    masked_fraction = figures["masked_fraction"]
    report = {"stack": name, "aligned_on": "comet" if transform == "m_comet" else "stars", "frames_used": len(frames),
              "reference": ref["path"], "fixed_pattern": {g: bool(p) for g, p in patterns.items()},
              "stack_noise_rgb_8px": bg_noise, "rejected_fraction": figures["rejected_fraction"],
              "hole_fraction": figures["hole_fraction"], "saturated_everywhere_px": figures["saturated_everywhere"],
              "seconds": round(time.time() - t0, 1)}
    if masked_fraction is not None:
        report["trails_masked_fraction"] = round(masked_fraction, 6)
    write_json(layout.to(out_dir, "report.json"), report)
    rep.info(f"{name}: {len(frames)} frames, {report['rejected_fraction'] * 100:.2f}% of values rejected, "
             f"{report['saturated_everywhere_px']} px saturated in every frame ({report['seconds']:.0f} s)"
             + (f"; {masked_fraction * 100:.2f}% of values masked as trails" if masked_fraction is not None else ""))
    return report


def run_one(name: str, frames: list[dict], transform: str, cal_dir: Path, out_dir: Path, shape, ref: dict,
            patterns: dict, settings: dict, rep, workers: int, anim_bins: int = 0, meta: dict | None = None,
            anim_scale: float | None = None) -> dict:
    ss = settings["stack"]
    t0 = time.time()
    out_dir.mkdir(parents=True, exist_ok=True)
    work = out_dir / "_work"
    work.mkdir(exist_ok=True)
    order = sorted(frames, key=lambda f: f["time_min"])
    chunks = _work_chunks(order, anim_bins)
    base = _accumulate_options(cal_dir, shape, ref, patterns, transform, settings, frames, anim_bins, anim_scale)
    res = _dstack.two_pass(accumulate, chunks, {**base, "anim_scale": None}, shape, int(ss.get("_bands", 1) or 1),
                           work, rep, name, keep=("sw", "swcov", "swsat", "swex", "ncount")
                           + (("ntrail",) if base["trail_mask"] else ()),
                           first_band={"anim_scale": base["anim_scale"]}, first_keys=("anim",), workers=workers)
    anim = res.get("anim")
    stack, valid, figures = _stack_maps(res, frames, work, out_dir)
    del res
    images, bg_noise = _stack_images(stack, valid, out_dir, frames, transform, meta)
    report = _stack_report(name, frames, transform, ref, patterns, bg_noise, figures, t0, out_dir, rep)
    w = _sky_wcs(meta, transform)
    if w is not None:
        from astrocore.chart import sky_record
        report["sky"] = sky_record(w, stack.shape, "the reference frame's plate solve")
        write_json(layout.to(out_dir, "report.json"), report)
    result = {"stack": str(layout.at(out_dir, "stack_float32.tif")), "preview": str(layout.at(out_dir, "preview.jpg")),
              "images": images, "report": report}
    if anim:
        result["anim"] = anim
    return result


# --------------------------------------------------------------------------- stage

def _light_patterns(cal_dir, cfa, frames, ref, rep, sdir, shape, ss, star_ok, workers):
    """The fixed sensor pattern of each light group (needs star alignment and frames that moved)."""
    # ---- fixed sensor pattern per light group (needs star alignment and frames that moved on the sensor)
    patterns: dict[str, str | None] = {}
    pinfo = {}
    if ss["pattern_removal"] and star_ok:
        by_g: dict[str, list[dict]] = {}
        for f in frames:
            if f["m_star"] is not None:
                by_g.setdefault(f["group"], []).append(f)
        for g, fs in by_g.items():
            if len(fs) < ss["pattern_min_frames"]:
                continue
            offs = np.array([[f["m_star"][0][2], f["m_star"][1][2]] for f in fs])
            span = float(np.median(np.hypot(*(offs - np.median(offs, axis=0)).T)) * 2)
            if span < 20:
                pinfo[g] = {"used": False, "reason": f"frames moved only ~{span:.0f} px on the sensor"}
                continue
            pat, info = measure_pattern(fs, g, cal_dir, shape, ref["bg"], cfa, ss, workers, rep)
            pinfo[g] = info
            if pat is not None:
                pf = layout.to(sdir, f"pattern_{g}.npy")
                np.save(pf, pat.astype(np.float16))
                patterns[g] = str(pf)
                rep.info(f"{g}: fixed sensor pattern measured from {info['frames']} frames, rms {info['rms']:.2f} ADU")
    for f in frames:
        patterns.setdefault(f["group"], None)
    return patterns, pinfo


def _n_frames(n: int) -> str:
    return f"{n} frame{'s' if n != 1 else ''}"


def _star_stack(cal_dir, calibration_checks, frames, meta, patterns, ref, rep, scale, sdir, settings, shape, ss,
                star_ok, workers):
    """The star-aligned stack (each frame's comet left out), then the comet's frames with the stars left out.
    A frame without a star alignment is in the comet's frames only, without the star mask: where the stars
    are in it isn't known (#1382)."""
    # ---- the star-aligned stack, then the comet's frames
    results = {}
    anim_n = 0
    if ss["animation"] and star_ok:
        anim_n = int(max(2, min(ss["animation_frames"], len(frames) // 2)))
    aligned = [f for f in frames if f["m_star"] is not None]
    sframes = None                                                    # (star-aligned stack only)
    if star_ok:
        rep.info("star-aligned stack (each frame's comet left out)")
        if len(aligned) < len(frames):
            rep.info(f"{_n_frames(len(frames) - len(aligned))} without a star alignment used for the comet only")
        sframes = [f for f in aligned if f.get("stars_ok", True)]
        if len(sframes) < ss["min_frames"]:
            sframes = aligned
        elif len(sframes) < len(aligned):
            rep.info(f"{_n_frames(len(aligned) - len(sframes))} with trailed stars used for the comet only")
        if anim_n:
            anim_n = int(max(2, min(ss["animation_frames"], len(sframes) // 2)))
        results["stars"] = run_one("stars", [{**f, "excl_circles": f["excl_circles"]} for f in sframes], "m_star",
                                   cal_dir, sdir / "stars", shape, ref, patterns, settings, rep, workers, anim_n, meta)
        # stars to leave out of the comet stack; the comet's own corridor stays
        from astrocore.render import read_float
        st_img = read_float(layout.at(sdir / "stars", "stack_float32.tif"))
        maps = load_npz(layout.at(sdir / "stars", "maps.npz"))
        valid = maps["coverage"].astype(np.float32) > 0.5
        corridor = np.zeros(shape, bool)
        for f in aligned:
            p = _stars.apply(np.asarray(f["m_star"]), np.array([[f["comet"]["x"], f["comet"]["y"]]]))[0]
            _dstack._circle(corridor, p[0], p[1], scale * f["comet"].get("r_bright", f["comet"]["r_coma"]))
        sm, nst = star_mask(st_img, valid, ss["star_mask_px"], maps["depth"], ss["star_mask_sigma"])
        np.savez_compressed(layout.to(sdir, "star_mask.npz"), mask=sm, corridor=corridor)
        rep.info(f"{nst} stars found in the star stack; left out of the comet stack")
        cal_check = calibration_checks(st_img, valid & ~corridor)
        del st_img
        cframes = [{**f, "excl_circles": [],
                    **({"excl_starmask": str(layout.at(sdir, "star_mask.npz"))} if f["m_star"] is not None else {})} for f in frames]
    else:
        rep.warning("no star alignment: only the comet stack is made (stars removed by clipping alone)")
        cframes = [{**f, "excl_circles": []} for f in frames]
        cal_check = calibration_checks()
    rep.info("comet-aligned stack (stars left out)")
    return anim_n, cal_check, cframes, results, sframes


def _stack_records(anim_n, cframes, loc, rep, results, sdir, sframes, ss):
    """The animations' and tail series' records, and the trails."""
    # ---- the animations' and tail series' records, and the trails
    series_info = None
    if results["comet"].get("anim"):
        tdir = layout.at(sdir, "tail_series")
        tdir.mkdir(parents=True, exist_ok=True)
        arrs, info = {}, []
        for b, (x, wsum) in sorted(results["comet"].pop("anim").items()):
            with np.errstate(invalid="ignore", divide="ignore"):
                img = np.where(wsum[..., None] > 0, x / np.maximum(wsum[..., None], 1e-12), 0).astype(np.float32)
            arrs[f"f{b:03d}"] = img
            arrs[f"w{b:03d}"] = (wsum / max(float(np.max(wsum)), 1e-12)).astype(np.float16)
            fs_ = [f for f in cframes if f["bin"] == b]
            info.append({"bin": b, "frames": len(fs_), "time_min": float(np.mean([f["time_min"] for f in fs_])),
                         "exposure_s": float(sum(f["exposure_s"] for f in fs_)),
                         "first": Path(fs_[0]["path"]).name, "last": Path(fs_[-1]["path"]).name})
        np.savez_compressed(tdir / "frames.npz", **arrs)
        write_json(tdir / "frames.json", {"scale": float(ss["tail_series_scale"]), "window_min": float(ss["tail_series_min"]),
                                         "frames": info})
        series_info = {"frames": len(info), "folder": str(tdir)}
        rep.info(f"tail series: {len(info)} comet-aligned stacks of {ss['tail_series_min']:g} min")
    anim_info = None
    if "stars" in results and results["stars"].get("anim"):
        anim = results["stars"].pop("anim")
        ad = layout.to(sdir, "animation")
        ad.mkdir(exist_ok=True)
        order = sorted(sframes, key=lambda f: f["time_min"])
        edges = np.linspace(0, len(order), anim_n + 1).round().astype(int)
        arrs, info = {}, []
        for b in sorted(anim):
            x, wsum = anim[b]
            with np.errstate(invalid="ignore", divide="ignore"):
                img = np.where(wsum[..., None] > 0, x / np.maximum(wsum[..., None], 1e-12), 0).astype(np.float32)
            arrs[f"f{b:03d}"] = img
            arrs[f"w{b:03d}"] = (wsum / max(float(np.max(wsum)), 1e-12)).astype(np.float16)
            fs = order[edges[b]:edges[b + 1]]
            info.append({"bin": b, "frames": len(fs), "time_min": float(np.mean([f["time_min"] for f in fs])),
                         "first": Path(fs[0]["path"]).name, "last": Path(fs[-1]["path"]).name,
                         "comet": [float(np.mean([_stars.apply(np.asarray(f["m_star"]),
                                                               np.array([[f["comet"]["x"], f["comet"]["y"]]]))[0][i]
                                                  for f in fs])) for i in (0, 1)]})
        np.savez_compressed(ad / "frames.npz", **arrs)
        write_json(ad / "frames.json", {"scale": ss["animation_scale"], "frames": info})
        anim_info = {"frames": len(info), "folder": str(ad)}
    trails = loc.get("trails")
    if trails and trails.get("mode") == "mask" and trails.get("frames_with_trails"):
        trails = {**trails, "masked_fraction": {k: v["report"].get("trails_masked_fraction") for k, v in results.items()}}
    return anim_info, series_info, trails


def run_stack(out: Path, cal_dir: Path, settings: dict, reporter, object_name: str = "") -> dict:
    rep = reporter
    ss = settings["stack"]
    loc = json.loads(layout.at(out, "locate.json").read_text(encoding="utf-8"))
    frames = [f for f in loc["frame_list"]]
    if len(frames) < ss["min_frames"]:
        return {"status": "too_few_frames", "frames": len(frames)}
    ref = next(f for f in frames if f["path"] == loc["reference"])
    from astrocore import frames as F
    mosaic, meta0 = F.read_mosaic(Path(ref["path"]))
    shape = mosaic.shape
    cfa = meta0["cfa"]
    del mosaic
    workers = _plan_memory(shape, ss, rep, len(frames))
    sdir = out / "stacks"
    sdir.mkdir(parents=True, exist_ok=True)
    aligned = [f for f in frames if f["m_star"] is not None]          # the others are placed by the comet only
    star_ok = bool(loc.get("star_stack")) and len(aligned) >= ss["min_frames"]
    scale = ss["comet_mask_scale"]
    for f in frames:
        f["excl_circles"] = [[f["comet"]["x"], f["comet"]["y"], scale * f["comet"].get("r_bright", f["comet"]["r_coma"])]]

    patterns, pinfo = _light_patterns(cal_dir, cfa, frames, ref, rep, sdir, shape, ss, star_ok, workers)

    def calibration_checks(star_stack=None, star_valid=None) -> list[dict]:
        return _calibration_checks(out, frames, patterns, pinfo, ss, star_ok, sdir, rep, star_stack, star_valid)

    meta = {"object": object_name, "date_obs": min(f["timestamp"] for f in frames),
            "total_exposure_s": sum(f["exposure_s"] for f in frames),
            "sky_wcs": (loc.get("sky") or {}).get("wcs")}
    # one pool of workers for the star and the comet stacks (#1201); an older astrocore makes a pool for each
    # and the row-banding offsets kept for each frame's next loads (#1263), with an astrocore that can
    with getattr(_dstack, "one_pool", contextlib.nullcontext)(), \
            getattr(_dstack, "keep_deband", lambda _d: contextlib.nullcontext())(cal_dir):
        anim_n, cal_check, cframes, results, sframes = _star_stack(
                cal_dir, calibration_checks, frames, meta, patterns, ref, rep, scale, sdir, settings, shape, ss,
                star_ok, workers)
        series_n = _tail_bins(cframes, ss) if ss["tail_series"] else 0
        results["comet"] = run_one("comet", cframes, "m_comet", cal_dir, sdir / "comet", shape, ref, patterns,
                                   settings, rep, workers, series_n, meta, anim_scale=float(ss["tail_series_scale"]))
    anim_info, series_info, trails = _stack_records(anim_n, cframes, loc, rep, results, sdir, sframes, ss)
    summary = {"status": "ok", "reference": ref["path"], "frames": len(frames), "star_stack": star_ok,
               "star_frames": len(sframes) if sframes else 0,
               "fixed_pattern": pinfo, "calibration_check": cal_check, "animation": anim_info, "tail_series": series_info,
               "trails": trails,
               "stacks": {k: {"stack": v["stack"], "preview": v["preview"], **v["report"]} for k, v in results.items()}}
    write_json(layout.to(sdir, "stacks.json"), summary)
    summary["images"] = [i for v in results.values() for i in v["images"]]
    return clean(summary)


def _plan_memory(shape, ss: dict, rep, n_frames: int) -> int:
    """Pick the sums' precision and the bands for the memory there is (kept in ss as _precision and _bands);
    returns the number of workers."""
    from astrocore import resources
    px = int(shape[0] * shape[1])
    # double precision when up to 3 workers fit with it; more workers don't make the sums less exact
    prec = resources.sum_precision(ss.get("sum_precision", "auto"), px, ss["workers"] or min(3, resources.cores_to_use()))
    ss["_precision"] = prec
    kind = f"stack_{prec}"
    bands, workers = resources.stack_plan(ss.get("bands", "auto"), ss["workers"], px, STACK_MEMORY[prec], kind,
                                          cap=len(_dstack.split_frames([{}] * n_frames)), reporter=rep, what="stacking")
    ss["_bands"] = bands
    if prec == "single":
        rep.info("memory is short: stacking with single-precision sums")
    return workers


def _calibration_checks(out, frames, patterns, pinfo, ss, star_ok, sdir, rep, star_stack=None,
                        star_valid=None) -> list[dict]:
    """The calibration check (astrocore.calcheck): dust the flat missed, from each group's
    pattern, away from bright objects in the star stack."""
    from astrocore import calcheck
    found = []
    by_group: dict[str, list[dict]] = {}
    for f in frames:
        by_group.setdefault(f["group"], []).append(f)
    for g, fs in sorted(by_group.items()):
        pat = np.load(patterns[g]).astype(np.float32) if patterns.get(g) else None
        info = pinfo.get(g) or {"used": False, "reason": "stack.pattern_removal is off" if not ss["pattern_removal"]
                                else ("no star alignment" if not star_ok else "too few frames")}
        found += calcheck.stack_check(out, g, pat, fs, layout.to(sdir, f"calibration_check_{g}.jpg"), info, rep,
                                      star_stack, star_valid)
        del pat
    return found


def _tail_bins(cframes: list[dict], ss: dict) -> int:
    """The tail series: number the comet frames (their "bin") by time window, leaving out empty windows.
    Returns the number of windows, 0 (and no bins) when there would be fewer than two."""
    series_n = 0
    tms = [f["time_min"] for f in cframes]
    span = max(tms) - min(tms)
    win = float(ss["tail_series_min"])
    if span >= 2 * win:
        series_n = int(math.ceil((span + 1e-6) / win))
        for f in cframes:
            f["bin"] = min(series_n - 1, int((f["time_min"] - min(tms)) // win))
        used = sorted({f["bin"] for f in cframes})
        remap = {b: i for i, b in enumerate(used)}
        for f in cframes:
            f["bin"] = remap[f["bin"]]
        series_n = len(used)
    if series_n < 2:
        series_n = 0
        for f in cframes:
            f.pop("bin", None)
    return series_n
