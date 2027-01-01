"""Stage 4: integrate all stacks of one target, per optics, into one image.

Takes every night's stacks (stacks/details/stacks.csv rows with use = yes, from each
night's newest run folder) and, separately for each optics ("200mm",
"telescope", ...):

1. Reference: the stack with the most total exposure.
2. Align each stack to it by its stars (rotation, shift and scale, so a
   telescope with and without a focal reducer still line up; the reference's
   pixel grid is kept).
3. Photometry: brightness scaled to the reference with the median flux ratio
   of stars unsaturated in both (exposure, ISO, sky transparency all at once),
   and in each colour apart when the stars are clearly redder or bluer, as
   through more air or haze (nightcolour).
4. Sky: each stack's difference to the reference is fitted with a smooth
   surface (integrate.gradient_match: "smooth", or "plane", "quadratic",
   "offset") and removed, so nights under different light pollution, and with
   slightly different flat-field residuals, blend without seams. In the
   difference of two brightness-matched stacks the nebula cancels, so this
   doesn't eat it. The reference's own gradient stays; the finish stage
   removes it.
5. Combine: per pixel, weighted by 1/noise^2, each stack's coverage and the
   square of the light its optics delivered there (from the flat: vignetted
   corners are noisier once flat-fielded). Where a
   stack was saturated (from its maps.npz) its weight drops to zero with a soft
   edge (integrate.saturation_feather_px), so shorter exposures take over in
   bright cores: different exposure lengths make an HDR result automatically.

Outputs in <library>\\_processed\\<object>\\combined\\<optics>\\ (the integration in linear, the rest in details: astrocore.layout):
  combined_float32.tif, combined.fits   linear RGB, in the reference stack's units
  preview.jpg/.tif, preview_hdr.jpg     automatic stretches
  contribution.jpg                      which stacks dominate where (HDR hand-over check)
  report.json                           stacks used, alignment, brightness ratios, weights
  maps.npz                              integration depth per pixel (finish crops thin edges)
"""
from __future__ import annotations

import csv
import json
import math
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from astrocore import frames as _frames
from astrocore import layout
from astrocore import lensmap
from astrocore import render as _render
from astrocore import stars as _stars
from astrocore.events import clean, write_json
from astrocore.frames import split_optics
from astrocore.sessions import newest_stacks
from astrocore.stack import full_xy, to_full_res, warp, warp_mask
from astrocore.values import to_float as _to_float

from . import nightcolour


_f = _to_float          # a number, or the default (nan) if it can't be read: astrocore.values


def collect(comb, settings: dict) -> tuple[dict[str, list[dict]], list[str]]:
    """Stacks marked use=yes from each night's newest run folder, grouped by optics."""
    by_optics: dict[str, list[dict]] = defaultdict(list)
    notes = []
    for s in comb.sessions:
        st = newest_stacks(s.base)
        if st is None:
            notes.append(f"{s.night}: no stacks yet")
            continue
        with open(layout.at(st, "stacks.csv"), newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if (r.get("use") or "yes").strip().lower() not in ("yes", "y", "true", "1"):
                    notes.append(f"{s.night} {r['group']}: use = {r.get('use')}, left out")
                    continue
                d = st / r["group"]
                if not layout.at(d, "stack_float32.tif").exists():
                    notes.append(f"{s.night} {r['group']}: stack file missing")
                    continue
                by_optics[r.get("optics") or "unknown"].append({
                    "night": s.night, "group": r["group"], "dir": str(d), "iso": int(_f(r["iso"], 0)),
                    "exposure_s": _f(r["exposure_s"]), "total_exposure_s": _f(r["total_exposure_s"], 0),
                    "frames": int(_f(r["frames"], 0)), "fwhm_px": _f(r["fwhm_px"])})
    return dict(by_optics), notes


def _half_lum(img: np.ndarray) -> np.ndarray:
    return _frames.block_mean(img.mean(axis=2), 2)


def _detect(img: np.ndarray, sat: np.ndarray, cover: np.ndarray) -> tuple[dict, np.ndarray]:
    lum = _half_lum(img)
    sat_h = _frames.block_mean(sat.astype(np.float32), 2)
    valid = _frames.block_mean(cover.astype(np.float32), 2) > 0.99
    st = _stars.detect(lum, sigma=8, max_stars=250, saturation=0.01, raw_level=sat_h, valid=valid)
    if st["count"] < 20 and valid.mean() < 0.9:
        # a stack whose frames were spread over the sky (re-pointed, or a group gathered from
        # several pointings) is usable over only part of its field: measure its noise there
        st2 = _stars.detect(lum, sigma=8, max_stars=250, saturation=0.01, raw_level=sat_h, valid=valid,
                            noise_in_valid=True)
        if st2["count"] > st["count"]:
            st = st2
    return st, lum


def colour_vignetting(img: np.ndarray, cover: np.ndarray, max_change: float = 0.05) -> tuple[np.ndarray, dict]:
    """A stack's colour that changes from the middle of the field to its edge: a flat taken on
    another night (or with the camera turned) doesn't quite match the lights' vignetting in each
    colour, which leaves the sky a percent or two redder (or bluer) towards the corners --
    nothing in one stack, but the colour matrix and a strong stretch make it a pink corner, and
    where rotated nights' corners overlap it stays. Measured on the sky (stars and nebula left
    out) as red/green and blue/green against the distance from the centre, fitted with a smooth
    even curve, and divided out (the middle's colour kept; green, and so the brightness, untouched).
    Nothing is applied when the sky can't show it: a change past twice max_change in either colour isn't a
    flat's mismatch but a sky so faint that what is left of the dark's level decides its colour (short
    exposures through a telescope), and a change under 3 times its own error isn't there. info["skipped"]
    then says why. The image is corrected in place and returned (#328: no second copy of the stack)."""
    import cv2
    h, w = img.shape[:2]
    v = cover > 0.5
    info = {"applied": False}
    if v.mean() < 0.2:
        return img, info
    L = img.mean(axis=2).astype(np.float32)
    f = 8
    small = cv2.resize(np.where(v, L, np.median(L[v])).astype(np.float32), (max(1, w // f), max(1, h // f)),
                       interpolation=cv2.INTER_AREA)
    bg = cv2.resize(cv2.medianBlur(small, 5), (w, h), interpolation=cv2.INTER_LINEAR)
    n = _stars.robust_noise(np.where(v, L, np.nan)) or 1e-9
    sky = v & (L - bg < 3 * n)
    lvl = float(np.percentile(bg[v], 30))
    spread = float(np.percentile(bg[v], 60)) - lvl
    sky &= bg < lvl + 3 * max(spread, n)
    sky = cv2.erode(sky.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    if sky.mean() < 0.15:
        return img, info
    del L, bg
    yy = np.arange(h, dtype=np.float32)[:, None]               # the same values as a full grid, broadcast
    xx = np.arange(w, dtype=np.float32)[None, :]
    r2 = ((xx - w / 2) ** 2 + (yy - h / 2) ** 2) / ((w / 2) ** 2 + (h / 2) ** 2)
    g = np.maximum(img[..., 1], 1e-6)
    edges = np.linspace(0, 1, 21)
    rb = np.clip(np.digitize(r2[sky], edges) - 1, 0, 19)
    fits = {}
    for c, name in ((0, "red"), (2, "blue")):           # both against the green, which stays as it is
        fit = _corner_change((img[..., c] / g)[sky], rb, edges)
        if fit is not None:
            fits[c] = fit
            info[name] = {"centre": round(float(fit[0][0]), 5), **{
                k: round(v, 4) if math.isfinite(v) else None for k, v in (("corner_change", fit[1]), ("error", fit[2]))}}
    if any(coef[0] <= 0 or abs(change) > 2 * max_change for coef, change, _ in fits.values()):
        info["skipped"] = "the sky is too faint to show its colour"
        return img, info
    for c, (coef, change, err) in fits.items():
        if abs(change) < max(0.003, 3 * err):
            continue
        gain = coef[0] / np.maximum(coef[0] + coef[1] * r2 + coef[2] * r2 ** 2, 1e-6)
        img[..., c] *= np.clip(gain, 1 - max_change, 1 + max_change).astype(np.float32)
        info["applied"] = True
    return img, info


def _even_colour(img: np.ndarray, cover: np.ndarray, e: dict, rep) -> tuple[np.ndarray, dict]:
    """colour_vignetting for one stack, with a log line when its sky was too faint for it."""
    img, info = colour_vignetting(img, cover)
    if info.get("skipped"):
        rep.info(f"{e['night']} {e['group']}: colour toward the corners left as it is: {info['skipped']}")
    return img, info


def _corner_change(ratio: np.ndarray, ring: np.ndarray, edges: np.ndarray) -> tuple[np.ndarray, float, float] | None:
    """A smooth even curve (1, r^2, r^4) through a colour ratio's medians in rings: (its coefficients, the
    change from the centre to the corner as a share, that change's error from how the rings scatter about the
    curve); None when there are too few rings or no colour."""
    if not np.isfinite(ratio).any() or np.median(ratio) <= 0:
        return None
    xs, ys, ws = [], [], []
    for b in range(len(edges) - 1):
        sel = ring == b
        if sel.sum() >= 500:
            xs.append(0.5 * (edges[b] + edges[b + 1]))
            ys.append(float(np.median(ratio[sel])))
            ws.append(math.sqrt(sel.sum()))
    if len(xs) < 6:
        return None
    xs, ys, ws = np.array(xs), np.array(ys), np.array(ws)
    a = np.stack([np.ones_like(xs), xs, xs ** 2], axis=1) * ws[:, None]
    coef, *_ = np.linalg.lstsq(a, ys * ws, rcond=None)
    left = ys * ws - a @ coef
    cov = np.linalg.pinv(a.T @ a) * float(left @ left) / (len(xs) - 3)
    corner = np.array([0.0, 1.0, 1.0])                     # the corner (r = 1) less the centre
    q0 = float(coef[0])
    if q0 <= 0:
        return coef, float("inf"), float("inf")
    return coef, float(corner @ coef) / q0, float(math.sqrt(max(corner @ cov @ corner, 0.0))) / q0


def _surface_smooth(diff: np.ndarray, valid: np.ndarray, cells: int = 24) -> np.ndarray:
    """Smooth surface through a difference image: medians in a grid of cells (cells with too
    little valid area are filled from their neighbours), smoothed over about one cell.
    Flexible enough for uneven leftover gradients and flat residuals; safe over a nebula
    because in the difference of two brightness-matched stacks the nebula cancels."""
    import cv2
    h, w = diff.shape
    c = max(8, int(round(max(h, w) / cells)))
    gh, gw = int(np.ceil(h / c)), int(np.ceil(w / c))
    grid = np.zeros((gh, gw), np.float64)
    have = np.zeros((gh, gw), np.float64)
    for i in range(gh):
        for j in range(gw):
            sl = (slice(i * c, (i + 1) * c), slice(j * c, (j + 1) * c))
            v = valid[sl]
            if v.mean() >= 0.5:
                grid[i, j] = float(np.median(diff[sl][v]))
                have[i, j] = 1.0
    if have.sum() < 4:
        v = diff[valid]
        return np.full(diff.shape, float(np.median(v)) if v.size else 0.0, np.float32)
    # robust: drop cells far from their neighbours (a star cluster or satellite left in a cell)
    from scipy import ndimage
    med = ndimage.median_filter(np.where(have > 0, grid, np.nan), size=3, mode="nearest")
    dev = np.abs(grid - np.nan_to_num(med))
    s = 1.4826 * float(np.median(dev[have > 0])) or 1e-9
    have[(have > 0) & (dev > 4 * s)] = 0
    # fill and smooth by normalised convolution
    num = ndimage.gaussian_filter(grid * have, 1.0, mode="nearest")
    den = ndimage.gaussian_filter(have, 1.0, mode="nearest")
    big_n = ndimage.gaussian_filter(grid * have, 4.0, mode="nearest")
    big_d = ndimage.gaussian_filter(have, 4.0, mode="nearest")
    with np.errstate(invalid="ignore", divide="ignore"):
        sm = np.where(den > 0.2, num / den, big_n / np.maximum(big_d, 1e-9))
    full = cv2.resize(sm.astype(np.float32), (gw * c, gh * c), interpolation=cv2.INTER_CUBIC)
    return full[:h, :w]


def _surface(diff: np.ndarray, valid: np.ndarray, degree) -> np.ndarray:
    if degree == "smooth":
        return _surface_smooth(diff, valid)
    # polynomial (degree 0/1/2) through grid medians, with symmetric outlier rejection
    # (unlike a sky-background fit, a difference has no preferred sign)
    degree = {"offset": 0, "plane": 1, "quadratic": 2}.get(degree, degree)
    h, w = diff.shape
    ys, xs, vs = _render._grid_samples(diff, valid)
    if len(vs) < 6:
        v = diff[valid]
        return np.full(diff.shape, float(np.median(v)) if v.size else 0.0, np.float32)
    a = _render._poly_terms(ys, xs, h, w, max(degree, 0))
    keep = np.ones(len(vs), bool)
    coef = np.zeros(a.shape[1])
    for _ in range(6):
        coef, *_ = np.linalg.lstsq(a[keep], vs[keep], rcond=None)
        res = vs - a @ coef
        sd = 1.4826 * float(np.median(np.abs(res[keep] - np.median(res[keep])))) or 1e-9
        new = np.abs(res) < 2.5 * sd
        if new.sum() < a.shape[1] * 3 or (new == keep).all():
            break
        keep = new
    # evaluated in bands of rows: the terms of the whole frame took about 90 bytes a pixel (#328)
    out = np.empty((h, w), np.float32)
    for y0 in range(0, h, 256):
        yy, xb = np.mgrid[y0:min(h, y0 + 256), 0:w]
        out[y0:y0 + yy.shape[0]] = (_render._poly_terms(yy.astype(np.float32), xb.astype(np.float32), h, w,
                                                        max(degree, 0)) @ coef).astype(np.float32)
    return out


class _Sums:
    """What the stacks add up to while integrating: the weighted sums (float64), the integration depth, the
    brightest value seen and which stack weighs most where."""

    def __init__(self, shape):
        from astrocore.skycolour import AgreementMap
        self.num = np.zeros(shape + (3,), np.float64)
        self.den = np.zeros(shape, np.float64)
        self.depth = np.zeros(shape, np.float64)  # integration depth (weights ignoring saturation), for the crop
        self.brightest = np.zeros(shape + (3,), np.float32)
        self.covered = np.zeros(shape, bool)
        self.dominant = np.full(shape, -1, np.int16)
        self.best_w = np.zeros(shape, np.float32)
        self.agree = AgreementMap(shape)


def _add_stacks(entries, ins, optics, ref, ref_cov, ref_e, ref_lum, ref_sat, ref_st, ref_tp, rep, settings, shape,
                vign):
    """Each stack aligned onto the reference, colour-matched and added (weighted by its noise); those that can't
    be are left out. One stack at a time (_add_one), so that nothing of one stack is held while the next is
    read (#328)."""
    acc = _Sums(shape)
    used, skipped = [], []
    queue = sorted(entries, key=lambda e: e is not ref_e)
    ref_parts = {"img": ref, "cov": ref_cov, "sat": ref_sat, "tp": ref_tp, "st": ref_st, "lum": ref_lum}
    for i, e in enumerate(queue):
        rep.progress(min(i, len(entries) - 1), len(entries), f"{optics}: {e['night']} {e['group']}", every_s=0)
        out = _add_one(e, ref_e, ref_parts, ins, settings, shape, vign, used, acc, rep)
        if isinstance(out, dict) and "again" in out:
            # try again once the other stacks are in: a short stack with few stars can still be placed when
            # a stack of the same night agrees on its rotation and scale
            queue.append({**e, "_second_try": True, "_first_reason": out["again"]})
        elif isinstance(out, dict) and "reason" in out:
            skipped.append(out)
        elif out is not None:
            used.append(out)
    return (acc.agree, acc.brightest, acc.covered, acc.den, acc.depth, acc.dominant, acc.num, skipped, used)


def _flat_edges(img: np.ndarray, e: dict, ins: dict, settings: dict, found: dict, rep) -> None:
    """The flat's own error along the edges taken off one stack, in place (flatedges.correct), with a log line."""
    if not ins.get("flat_edges", True):
        return
    from . import flatedges
    info = found[id(e)] = flatedges.correct(img, Path(e["dir"]), settings.get("_flat_edges"))
    off = {side: v for side, v in info.get("edges", {}).items() if v["corrected"]}
    if off:
        done = [f"{side} {v['percent']:+.1f} %" for side, v in off.items()]
        rep.info(f"{e['night']} {e['group']}: light that the flat leaves along an edge taken away ({', '.join(done)} "
                 f"of the sky; the same in {max(v['groups'] for v in off.values())} group(s) of frames with this flat)")


def _align_one(e: dict, ref_parts: dict, ins: dict, settings: dict, shape, vign: dict, used: list, rep):
    """A stack read, its colour vignetting taken out, aligned on the reference by its stars and warped onto its
    grid: (img, cov, sat, tp, st, lum_e, res), {"again": reason} for a second try later, or a left-out row."""
    img = _render.read_float(layout.at(e["dir"], "stack_float32.tif"))
    mp = _render.load_npz(layout.at(e["dir"], "maps.npz"))
    cov0, sat0 = mp["coverage"].astype(np.float32), mp["saturated"].astype(np.float32)
    _flat_edges(img, e, ins, settings, settings["_edges_found"], rep)
    if ins.get("colour_vignetting", True):
        img, vign[id(e)] = _even_colour(img, cov0, e, rep)
    tp0 = mp["throughput"].astype(np.float32) if "throughput" in mp.files else None
    del mp
    st, lum_e = _detect(img, sat0 > 0.01, cov0 > 0.5)
    ref_st = ref_parts["st"]
    res = _stars.match(st, ref_st, tol_px=1.5, min_matches=ins["min_star_matches"], scale_range=(0.2, 5.0))
    if not res["ok"] and not e.get("_second_try"):
        return {"again": res.get("reason", "")}
    if not res["ok"]:
        res = _same_night_match(st, ref_st, e, used)
    if not res["ok"]:
        why = e.get("_first_reason") or res.get("reason", "")
        rep.warning(f"{e['night']} {e['group']}: could not be aligned to the reference ({why})")
        return {k: v for k, v in e.items() if not k.startswith("_")} | {"reason": f"not aligned: {why}"}
    if res.get("note"):
        rep.info(f"{e['night']} {e['group']}: {res['note']}")
    m_full, maps = to_full_res(res["m"]), None
    if settings["stack"].get("distortion", "auto") != "off":
        res, m_full, maps = _bend(e, res, m_full, st, ref_st, img.shape, shape, rep)
    if ins.get("brightness_by_colour", True):
        res = {**res, "colour": nightcolour.measure(img, st, ref_parts["img"], ref_st, res["pairs"], float(res["scale"]))}
    img = warp(img, m_full, shape, settings["stack"]["interpolation"], maps)
    cov = warp_mask(cov0, m_full, shape, maps)
    del cov0
    sat = warp_mask(sat0, m_full, shape, maps)
    del sat0
    tp = warp_mask(tp0, m_full, shape, maps) if tp0 is not None else None
    del maps
    return img, cov, sat, tp, st, lum_e, res


def _bend(e: dict, res: dict, m_full, st: dict, ref_st: dict, src_shape, shape, rep):
    """The lens distortion between two nights' framings (astrocore.lensmap), when the stars show one: the match with
    its pairs and error over them, the matrix and the maps to warp with; else the match as it was and no maps. Warns
    when a part of the overlap still doesn't line up."""
    got = lensmap.fit(full_xy(st), full_xy(ref_st), m_full, src_shape, shape, 3.0)
    name = f"{e['night']} {e['group']}"
    if got["zone_px"] > lensmap.ZONE_WARN_PX:
        rep.warning(f"{name}: part of the field doesn't line up with the reference: stars are {got['zone_px']:.1f} px "
                    "off there, so they will look doubled or smeared")
    if got["lens"] is None:
        return {**res, "zone_px": got["zone_px"]}, m_full, None
    mm, lens = got["m"], got["lens"]
    rep.info(f"{name}: the lens draws this framing differently from the reference's (up to {lens['max_px']:.1f} px at "
             f"the edges): corrected, stars line up to {got['rms']:.2f} px")
    res = {**res, "m": mm, "pairs": got["pairs"], "matches": len(got["pairs"]), "rms": got["rms"] / 2, "lens": lens,
           "scale": _stars.scale_of(mm), "rotation": _stars.rotation_of(mm), "zone_px": got["zone_px"]}
    return res, mm, lensmap.maps(mm, lens, shape[1], 0, shape[0])


def _brightness(e: dict, ref_e: dict, lum_e, st, ref_parts: dict, res: dict) -> tuple[float, float]:
    """A stack's brightness relative to the reference's, from the same aperture on the sky in both
    (their own, unwarped pixels), else from their exposures: (the factor for its pixels, the star
    flux ratio)."""
    flux_ratio, _ = _stars.flux_ratio(lum_e, st, ref_parts["lum"], ref_parts["st"], res["pairs"],
                                      float(res["scale"]))
    if not math.isfinite(flux_ratio):
        flux_ratio = (ref_e["exposure_s"] * ref_e["iso"]) / max(e["exposure_s"] * e["iso"], 1e-9)
    # A star's total flux doesn't depend on the image scale, but pixel values do: a stack
    # whose pixels cover scale^2 more sky (e.g. with a focal reducer) has scale^2 brighter
    # pixels for the same sky, and warping resamples without changing them.
    return flux_ratio / float(res["scale"]) ** 2, flux_ratio


def _colour_factors(e: dict, res: dict, rep) -> dict:
    """What each colour needs on top of the stack's brightness factor (None: nothing), with a line in the log for a
    night far off in colour, and the record for the report."""
    m = res.get("colour")
    if m is None:
        return {"factors": None, "record": None}
    j = nightcolour.judge(m)
    said = nightcolour.in_words(m, j, f"{e['night']} {e['group']}")
    if said:
        (rep.warning if said[0] == "warning" else rep.info)(said[1])
    record = {"verdict": j["verdict"], "stars": m["stars"]}
    if "rgb" in m:
        record.update({k: [round(v, 5) for v in m[k]] for k in ("rgb", "error")})
    return {"factors": j["factors"], "record": record}


def _match_sky(x, ref, both, shape: tuple, ins: dict) -> list[float] | None:
    """The sky difference to the reference taken off the stack in place, per colour. Brightness is
    matched with integrate.gradient_match (a smooth surface by default, so no seams), colour
    differences only with integrate.colour_match (quadratic): a smooth colour match would copy the
    reference night's large-scale colour blotches onto every stack, so averaging the nights
    couldn't even them out. Returns each colour's median offset, or None when the stack overlaps
    the reference too little."""
    import cv2
    if both.mean() < 0.05:
        return None
    f = max(1, shape[1] // 1200)
    v_small = _frames.block_mean(both.astype(np.float32), f) > 0.99
    del both
    d_small = [_frames.block_mean(x[..., c] - ref[..., c], f) for c in range(3)]
    d_lum = (d_small[0] + d_small[1] + d_small[2]) / 3
    s_lum = _surface(d_lum, v_small, ins["gradient_match"])
    offsets = []
    for c in range(3):
        surf = s_lum + _surface(d_small[c] - d_lum, v_small, ins.get("colour_match", "quadratic"))
        if f > 1:
            surf = cv2.resize(surf, (shape[1], shape[0]), interpolation=cv2.INTER_LINEAR)
        x[..., c] -= surf
        offsets.append(float(np.median(surf)))
    return offsets


def _weight_map(w: float, sat, cov, tp, ins: dict, shape: tuple) -> tuple:
    """A stack's weight map: its 1/noise^2, less where part of its frames were saturated (zero from
    half of them on: a bright core hands over to shorter exposures, while a hot pixel that read as
    saturated in a frame or two of a drifting night costs nothing), faded in from the edge of its
    coverage (so a small mismatch leaves no step), and by the square of the light the optics
    delivered (flat-fielding lifts the noise in vignetted corners). Returns (the map, the edge
    fade, the light factor)."""
    import cv2
    unsat = np.clip(1.0 - sat / 0.5, 0, 1).astype(np.float32)
    fe = ins["saturation_feather_px"]
    if fe > 0:
        unsat = np.minimum(unsat, cv2.GaussianBlur(unsat, (0, 0), fe))
    inside = (cov > 0.5).astype(np.float32)
    ef = ins["edge_feather_px"]
    if ef is None:
        ef = 0.08 * shape[1]          # ~8% of the width: residual vignetting at a field's edge fades out
    if ef > 0:
        dist = cv2.distanceTransform((inside > 0).astype(np.uint8), cv2.DIST_L2, 5)
        inside = np.clip(dist / ef, 0, 1) ** 2
        del dist
    if tp is not None:
        mid = float(np.percentile(tp[cov > 0.5], 90)) if (cov > 0.5).any() else 1.0
        light = np.clip(tp / max(mid, 1e-6), 0, 1) ** 2
    else:
        light = 1.0
    return (w * inside * unsat ** 2 * light).astype(np.float32), inside, light


def _add_one(e, ref_e, ref_parts, ins, settings, shape, vign, used, acc: _Sums, rep):
    """One stack into the sums: its row for the report, {"again": reason}, or a left-out row (with "reason")."""
    ref, ref_cov, ref_sat = ref_parts["img"], ref_parts["cov"], ref_parts["sat"]
    if e is ref_e:
        img, cov, sat, tp = ref, ref_cov, ref_sat, ref_parts["tp"]
        res = {"ok": True, "m": np.array([[1.0, 0, 0], [0, 1.0, 0]]), "matches": ref_parts["st"]["count"],
               "rms": 0.0, "scale": 1.0, "rotation": 0.0}
    else:
        got = _align_one(e, ref_parts, ins, settings, shape, vign, used, rep)
        if not isinstance(got, tuple):
            return got
        img, cov, sat, tp, st, lum_e, res = got
    # photometry from stars unsaturated in both
    if e is ref_e:
        k = flux_ratio = 1.0
    else:
        k, flux_ratio = _brightness(e, ref_e, lum_e, st, ref_parts, res)
        del lum_e
    colour = _colour_factors(e, res, rep)
    expected = (ref_e["exposure_s"] * ref_e["iso"]) / max(e["exposure_s"] * e["iso"], 1e-9)
    # brightness to the reference's: the stack's own copy is scaled in place; the reference (k = 1) is
    # used as it is, since the other stacks are compared with it
    if e is ref_e:
        x = img
    else:
        x = img
        x *= np.float32(k) if colour["factors"] is None else np.array([k * f for f in colour["factors"]], np.float32)
    del img
    valid_e = (cov > 0.5) & (sat < 0.01)
    # sky difference to the reference: offset/plane/quadratic per colour
    offsets = []
    if e is not ref_e:
        offsets = _match_sky(x, ref, valid_e & (ref_cov > 0.5) & (ref_sat < 0.01), shape, ins)
        if offsets is None:
            rep.warning(f"{e['night']} {e['group']}: too little overlap with the reference, left out")
            return {k_: v for k_, v in e.items() if not k_.startswith("_")} | {"reason": "too little overlap with the reference"}
    lum = x.mean(axis=2)
    noise = _stars.robust_noise(np.where(valid_e, lum, np.nan)) or 1e-9
    del lum, valid_e
    w = 1.0 / noise ** 2
    # weight map: coverage, and less weight where part of the stack's frames were saturated
    # (zero from half of them on): a bright core hands over to shorter exposures, while a
    # hot pixel that read as saturated in a frame or two of a drifting night costs nothing
    # -- before, any saturation dropped the stack there, leaving streaks of the other nights
    wmap, inside, light = _weight_map(w, sat, cov, tp, ins, shape)
    del tp
    if e is ref_e:
        wmap = np.maximum(wmap, 1e-6 * w * (cov > 0.5))      # the reference always fills its own field
    cv_ = cov > 0.5
    del cov, sat
    acc.agree.add(x, wmap, cv_)
    acc.depth += w * inside * light
    del inside, light
    # the brightest value seen, where the stack covers (in place: the same values np.where gave)
    np.maximum(acc.brightest, x, out=acc.brightest, where=cv_[..., None])
    acc.covered |= cv_
    for c in range(3):                     # the weighted sum a colour at a time: one colour's product at once
        acc.num[..., c] += x[..., c] * wmap
    acc.den += wmap
    better = wmap > acc.best_w
    acc.dominant[better] = len(used)
    np.maximum(acc.best_w, wmap, out=acc.best_w)
    return {"night": e["night"], "group": e["group"], "frames": e["frames"],
            "total_exposure_s": e["total_exposure_s"], "exposure_s": e["exposure_s"], "iso": e["iso"],
            "matches": int(res["matches"]), "rms_px": round(2 * float(res["rms"]), 3),
            "worst_zone_px": round(float(res.get("zone_px", 0.0)), 3), "distortion_px": (res.get("lens") or {}).get("max_px", 0.0),
            "scale": round(float(res["scale"]), 5), "rotation_deg": round(float(res["rotation"]), 3),
            "brightness_factor": round(k, 5), "star_flux_ratio": round(flux_ratio, 5),
            **({"brightness_factor_rgb": [round(k * f, 5) for f in colour["factors"]]} if colour["factors"] else {}),
            **({"star_colour": colour["record"]} if colour["record"] else {}),
            "expected_from_exposure_iso": round(expected, 5),
            "sky_offsets_rgb": [round(o, 4) for o in offsets], "noise": noise,
            "relative_weight": None, "is_reference": e is ref_e,
            **({"aligned_by": "same night"} if res.get("note") else {}),
            "colour_vignetting": vign.get(id(e)), "flat_edges": settings["_edges_found"].get(id(e))}


def _combine(brightest, covered, den, num, used):
    """The weighted mean of the stacks; where none has weight, the brightest value seen. A colour at a time, and
    the gaps filled in place, so the mean is the only new frame (#328)."""
    wsum = sum(1.0 / u["noise"] ** 2 for u in used)
    for u in used:
        u["relative_weight"] = round((1.0 / u["noise"] ** 2) / wsum, 4)
    comb = np.empty(num.shape, np.float32)
    with np.errstate(invalid="ignore", divide="ignore"):
        for c in range(3):
            comb[..., c] = num[..., c] / den
    gap = den <= 0
    comb[gap] = 0.0
    gap &= covered
    comb[gap] = brightest[gap]
    valid = covered

    return comb, valid


def _reference_sky(ref_dir) -> dict:
    """The reference stack's sky coordinates as FITS keywords (#1226): the integration keeps its pixel grid, so
    its solution holds as it is. Nothing when it wasn't plate-solved."""
    if not ref_dir:
        return {}
    try:
        sky = json.loads(layout.at(ref_dir, "report.json").read_text(encoding="utf-8")).get("sky") or {}
    except (OSError, ValueError):
        return {}
    w = sky.get("wcs")
    if not w:
        return {}
    from astrocore.chart import wcs_header
    from astrocore.platesolve import WCS
    return wcs_header(WCS.from_dict(w))


def _write_integration(agree, comb, depth, dominant, ins, optics, out_dir, settings, used, valid, ref_dir=None):
    """The integration's files: float32, FITS, the maps (weight, thin areas, colour agreement), previews and the
    contribution map."""
    out_dir.mkdir(parents=True, exist_ok=True)
    outs = ins["outputs"]
    images = []
    total_exp = sum(u["total_exposure_s"] for u in used)
    if outs.get("float32", True):
        images.append(_render.write_float(layout.to(out_dir, "combined_float32.tif"), comb))
    keys = {"OBJECT": settings.get("_object_name"), "EXPTIME": total_exp, "STACKCNT": sum(u["frames"] for u in used),
            "PROGRAM": "deepskyproc", "NOTE": f"{len(used)} stacks, optics {optics}"}
    keys.update(_reference_sky(ref_dir))
    if outs.get("fits", True):
        images.append(_render.write_fits(layout.to(out_dir, "combined.fits"), comb, keys))
    if outs.get("xisf", False):
        images.append(_render.write_xisf(layout.to(out_dir, "combined.xisf"), comb, keys))
    # where the integration is thin (only some stacks cover it): finish crops these away
    with np.errstate(invalid="ignore", divide="ignore"):
        rel = depth / max(float(np.percentile(depth[valid], 99)) if valid.any() else 1.0, 1e-30)
    # how much of the large-scale colour the stacks agree on (finish.sky_colour = "compare")
    keep, neff = agree.keep()
    np.savez_compressed(layout.to(out_dir, "maps.npz"), weight=np.clip(rel, 0, 4).astype(np.float16), covered=valid,
                        sky_colour_keep=keep.astype(np.float16), sky_colour_neff=neff.astype(np.float16),
                        sky_colour_block=np.int32(agree.f))
    pv = _render.previews(comb, valid, settings["render"], out_dir, "preview", ins["jpeg_quality"],
                          outs.get("tiff16", True))
    images += pv["images"]
    images.append(_contribution(dominant, valid, layout.to(out_dir, "contribution.jpg"), len(used)))
    return images, keep, pv, total_exp


def integrate_optics(optics: str, entries: list[dict], out_dir: Path, settings: dict, rep) -> dict:
    ins = settings["integrate"]
    t0 = time.time()
    ref_e = max(entries, key=lambda e: (e["total_exposure_s"], -e["fwhm_px"] if math.isfinite(e["fwhm_px"]) else 0))
    ref = _render.read_float(layout.at(ref_e["dir"], "stack_float32.tif"))
    rmaps = _render.load_npz(layout.at(ref_e["dir"], "maps.npz"))
    shape = ref.shape[:2]
    ref_cov = rmaps["coverage"].astype(np.float32)
    settings = {**settings, "_edges_found": (edges := {})}
    _flat_edges(ref, ref_e, ins, settings, edges, rep)
    vign = {}
    if ins.get("colour_vignetting", True):
        ref, vign[id(ref_e)] = _even_colour(ref, ref_cov, ref_e, rep)
    ref_sat = rmaps["saturated"].astype(np.float32)
    ref_tp = rmaps["throughput"].astype(np.float32) if "throughput" in rmaps.files else None
    ref_st, ref_lum = _detect(ref, ref_sat > 0.01, ref_cov > 0.5)
    rep.info(f"{optics}: {len(entries)} stack(s); reference {ref_e['night']} {ref_e['group']} "
             f"({ref_e['total_exposure_s'] / 60:.1f} min)")

    (agree, brightest, covered, den, depth, dominant, num, skipped, used) = _add_stacks(
            entries, ins, optics, ref, ref_cov, ref_e, ref_lum, ref_sat, ref_st, ref_tp, rep, settings, shape,
            vign)
    if not used:
        return {"status": "nothing", "optics": optics, "skipped": skipped}
    hdr_filled = float((covered & (ref_sat > 0.01)).mean())
    del ref, ref_cov, ref_sat, ref_tp, ref_lum
    comb, valid = _combine(brightest, covered, den, num, used)
    del brightest, den, num              # the sums: not needed for the files and previews (#328)
    images, keep, pv, total_exp = _write_integration(agree, comb, depth, dominant, ins, optics, out_dir, settings,
                                                     used, valid, ref_e["dir"])
    report = {"optics": optics, "reference": {"night": ref_e["night"], "group": ref_e["group"]},
              "stacks": used, "left_out": skipped, "total_exposure_s": total_exp,
              "frames": sum(u["frames"] for u in used), "white_balance_preview": pv["white_balance"],
              "hdr_filled_fraction": hdr_filled,
              "colour_agreement": {"stacks": agree.n, "kept_median": (float(np.nanmedian(keep))
                                                                      if np.isfinite(keep).any() else None)},
              "seconds": round(time.time() - t0, 1)}
    write_json(layout.to(out_dir, "report.json"), report)
    rep.info(f"{optics}: {len(used)} stack(s), {report['frames']} frames, {total_exp / 60:.1f} min total")
    return {"status": "ok", "optics": optics, "stacks": len(used), "left_out": len(skipped),
            "total_exposure_s": total_exp, "images": images, "out": str(out_dir), "reference_dir": ref_e["dir"]}


def _same_night_match(st: dict, ref_st: dict, e: dict, used: list[dict], min_matches: int = 4) -> dict:
    """A stack with too few stars for the usual 8 matches: accepted with 4 when its rotation
    and scale agree with a stack of the same night already aligned (same camera orientation and
    optics, so a chance pattern is very unlikely to agree)."""
    res = _stars.match(st, ref_st, tol_px=1.5, min_matches=min_matches, scale_range=(0.2, 5.0))
    if not res["ok"]:
        return res
    for u in used:
        if u["night"] != e["night"]:
            continue
        drot = abs((float(res["rotation"]) - u["rotation_deg"] + 180) % 360 - 180)
        if drot < 1.0 and abs(float(res["scale"]) / u["scale"] - 1) < 0.005 and float(res["rms"]) < 1.0:
            res["note"] = (f"aligned on {res['matches']} stars, confirmed by {u['group']} of the same night "
                           f"(rotation {float(res['rotation']):.2f} vs {u['rotation_deg']:.2f} deg)")
            return res
    return {**res, "ok": False, "reason": f"only {res['matches']} stars matched, and no stack of the same night agrees"}


def _contribution(dominant: np.ndarray, valid: np.ndarray, path: Path, n: int) -> str:
    """Colour map of the stack with the highest weight at each pixel."""
    pal = np.array([[230, 159, 0], [86, 180, 233], [0, 158, 115], [240, 228, 66], [0, 114, 178],
                    [213, 94, 0], [204, 121, 167], [160, 160, 160]], np.float32) / 255
    f = max(1, dominant.shape[1] // 1200)
    d = dominant[::f, ::f]
    rgb = np.zeros(d.shape + (3,), np.float32)
    for i in range(n):
        rgb[d == i] = pal[i % len(pal)]
    rgb[~valid[::f, ::f]] = 0
    return _render.write_jpeg(path, rgb, 90)


def _one_each(results: list[dict]) -> list[dict]:
    """One integration of each optics, for lining up different optics: of a mono camera's, the first colour picture
    made of its filters, or else its first filter's."""
    out: dict[str, dict] = {}
    for r in sorted(results, key=lambda r: "palette" not in r):
        out.setdefault(split_optics(r["optics"])[0], r)
    return [r for r in results if r in out.values()]


def run_integrate(comb, out: Path, settings: dict, reporter=None, library: Path | None = None) -> dict:
    """library: the photo library, whose nights' measurements of a flat's edges are used together (flatedges)."""
    from . import flatedges
    from astrocore.events import Reporter
    rep = reporter or Reporter("deepskyproc")
    by_optics, notes = collect(comb, settings)
    for n in notes:
        rep.info(n)
    if not by_optics:
        return {"status": "nothing", "reason": "no stacks to integrate", "notes": notes}
    settings = {**settings, "_object_name": comb.object,
                "_flat_edges": flatedges.shared_folder(library, settings) if library else None}
    results = []
    for optics, entries in sorted(by_optics.items()):
        if settings["integrate"].get("mosaic", "off") == "on":
            from . import panels as _panels
            r = _panels.integrate(optics, entries, out / optics, settings, rep)
        else:
            r = integrate_optics(optics, entries, out / optics, settings, rep)
        results.append(r)
    from . import channels as _channels
    results += _channels.run(results, out, settings, rep)
    across = None
    if settings["integrate"].get("across_optics", "off") != "off":
        from . import across as _across
        across = _across.run(_one_each(results), out, settings, rep)
    summary = {"status": "ok" if any(r["status"] == "ok" for r in results) else "nothing",
               "object": comb.object, "nights": [s.night for s in comb.sessions],
               "results": [{k: v for k, v in r.items() if k != "images"} for r in results],
               "images": [i for r in results for i in r.get("images", [])], "notes": notes}
    if across is not None:
        summary["images"] += across.pop("images", [])
        summary["across_optics"] = across
    write_json(layout.to(out, "integrate.json"), summary)
    return clean(summary)
