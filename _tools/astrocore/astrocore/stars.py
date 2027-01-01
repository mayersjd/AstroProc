"""Stars: detection, shape measurement and pattern matching between frames.

Detection works on a background-subtracted luminance image. Each star gets a
centroid, flux, FWHM and elongation from intensity-weighted second moments in
a small box. Matching uses triangles of neighbouring stars, whose side-length
ratios do not change with shift, rotation or scale (the approach of
astroalign), so it also aligns frames taken with different focal lengths.
"""
from __future__ import annotations

import itertools
import math
from collections import Counter

import numpy as np
from scipy import ndimage

from .median import median_filter

FWHM_PER_SIGMA = 2.0 * math.sqrt(2.0 * math.log(2.0))


# --------------------------------------------------------------------------- background

def background_map(img: np.ndarray, block: int = 32, valid: np.ndarray | None = None) -> np.ndarray:
    """Smooth sky background: median of each block, median-filtered, interpolated back."""
    h, w = img.shape
    gh, gw = max(1, h // block), max(1, w // block)
    x = img[:gh * block, :gw * block].reshape(gh, block, gw, block)
    if valid is not None:
        v = valid[:gh * block, :gw * block].reshape(gh, block, gw, block)
        x = np.where(v, x, np.nan)
    import warnings
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)      # fully masked blocks give NaN, filled below
        grid = np.nanmedian(x.transpose(0, 2, 1, 3).reshape(gh, gw, -1), axis=2)
    if np.isnan(grid).any():
        fill = np.nanmedian(grid) if np.isfinite(grid).any() else 0.0
        grid = np.where(np.isnan(grid), fill, grid)
    if min(gh, gw) >= 3:
        grid = ndimage.median_filter(grid, size=3, mode="nearest")
    zy, zx = h / gh, w / gw
    yy = (np.arange(h) + 0.5) / zy - 0.5
    xx = (np.arange(w) + 0.5) / zx - 0.5
    return ndimage.map_coordinates(grid, np.meshgrid(yy, xx, indexing="ij"), order=1, mode="nearest").astype(np.float32)


def robust_noise(x: np.ndarray) -> float:
    """Pixel noise from neighbour differences (insensitive to smooth gradients and nebulae)."""
    d = (x[:, 1:] - x[:, :-1])[::2, ::2].ravel()
    d = d[np.isfinite(d)]
    if d.size == 0:
        return 0.0
    # both medians may reorder their own arrays, which are copies made here: the values are the same (#1263)
    dev = np.abs(d - np.median(d, overwrite_input=True))
    return 1.4826 * float(np.median(dev, overwrite_input=True)) / math.sqrt(2)


# --------------------------------------------------------------------------- detection

def _windowed_moments(cut: np.ndarray, r: int, iters: int = 4):
    """Centroid and second-moment eigenvalues (sigma^2 along the major and minor axes)
    with an adaptive Gaussian window, corrected for the window.

    A Gaussian window keeps sky noise far from the star out of the moments
    (plain moments of faint stars grow with the noise). For a Gaussian star of
    covariance C and a window of width s, the windowed covariance is
    (C^-1 + I/s^2)^-1, so C = (M^-1 - I/s^2)^-1."""
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1].astype(np.float64)
    cx = cy = 0.0
    s2 = 2.0 ** 2
    cov = None
    for _ in range(iters):
        win = np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * s2))
        wgt = cut * win
        tot = float(wgt.sum())
        if tot <= 0:
            return None
        cx, cy = float((wgt * xx).sum() / tot), float((wgt * yy).sum() / tot)
        if abs(cx) > r or abs(cy) > r:
            return None
        dx, dy = xx - cx, yy - cy
        m = np.array([[(wgt * dx * dx).sum(), (wgt * dx * dy).sum()],
                      [(wgt * dx * dy).sum(), (wgt * dy * dy).sum()]]) / tot
        try:
            inv = np.linalg.inv(m) - np.eye(2) / s2
            cov = np.linalg.inv(inv)
        except np.linalg.LinAlgError:
            return None
        ev = np.linalg.eigvalsh(cov)
        if ev.min() <= 0:                  # window too narrow for this star: widen and retry
            s2 *= 2.0
            continue
        # next window: matched to the star's size (best signal-to-noise), within the box
        s2 = float(np.clip(ev.mean(), 0.5, (r / 2.0) ** 2))
    if cov is None:
        return None
    ev = np.linalg.eigvalsh(cov)
    if ev.min() <= 0:
        return None
    # pixels are squares: their own width adds 1/12 px^2 to each axis
    l2, l1 = max(ev[0] - 1 / 12, 1e-3), max(ev[1] - 1 / 12, 1e-3)
    return cx, cy, l1, l2

def _detect_noise(res: np.ndarray, valid: np.ndarray | None, noise_in_valid: bool) -> float:
    """detect's noise of the background-subtracted image (see noise_in_valid there)."""
    if valid is not None and noise_in_valid:
        # the noise of the usable part only: with less than half of the image usable (a stack
        # whose frames were spread over the sky), the zeros outside make it look noiseless
        return robust_noise(np.where(valid, res, np.nan)) if valid.any() else 0.0
    return robust_noise(res)


SPLIT_APART = 0.7           # peaks of one patch are different stars when this many star widths apart ...
SPLIT_DEEP = 0.75           # ... and the ring one star width out is below this share of the peak


def _split_patches(sm: np.ndarray, mask: np.ndarray, lab: np.ndarray, n: int, fwhm: float,
                   least: float) -> tuple[np.ndarray, int]:
    """The patches lab (1..n) of `mask`, those with several stars divided: each pixel goes to the nearest peak of its
    own patch. A peak is the highest within SPLIT_APART x fwhm (so an out-of-focus star, a ring of peaks, stays
    one), and stands clear of the ring around it (SPLIT_DEEP, and by `least`, the detection threshold). A patch
    without such a peak stays as it was. Returns the new labels and their number."""
    r, far = max(1, int(round(SPLIT_APART * fwhm))), max(2, int(round(fwhm)))
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    top = (sm == ndimage.maximum_filter(sm, footprint=np.hypot(yy, xx) <= r + 0.3)) & mask
    yy, xx = np.mgrid[-far:far + 1, -far:far + 1]
    ring = np.abs(np.hypot(yy, xx) - far) < 0.6
    # (the ring's median, not its mean: a much brighter star on one side of it doesn't count)
    around = np.zeros(sm.shape, np.float32)
    ys, xs = np.nonzero(top)
    oy, ox = np.nonzero(ring)
    if len(ys):
        around[ys, xs] = np.median(sm[np.clip(ys[:, None] + oy - far, 0, sm.shape[0] - 1),
                                      np.clip(xs[:, None] + ox - far, 0, sm.shape[1] - 1)], axis=1)
    top &= (around < SPLIT_DEEP * sm) & (sm - around > least)
    peaks, m = ndimage.label(top, structure=np.ones((3, 3)))
    if m == 0:
        return lab, n
    divided = np.zeros(n + 1, bool)
    divided[lab[top]] = True
    where = tuple(ndimage.distance_transform_edt(peaks == 0, return_distances=False, return_indices=True))
    out = np.where(divided[lab] & (lab[where] == lab), peaks[where], 0)
    whole = np.flatnonzero(~divided[1:]) + 1
    number = np.zeros(n + 1, out.dtype)
    number[whole] = m + 1 + np.arange(len(whole))
    out += number[lab]
    return out, m + len(whole)


def _measure_star(k: int, sl, lab: np.ndarray, sm: np.ndarray, res: np.ndarray, area: float,
                  shape: tuple[int, int], border: int, noise: float, raw_level: np.ndarray | None,
                  saturation: float | None, alone: bool = False) -> tuple | None:
    """detect's measurement of candidate k (its slice sl in the labels lab): (x, y, flux, peak in
    noise units, fwhm, elongation, saturated), or None when it is too near the border, too faint,
    has no shape or is narrower than a pixel. alone: leave out the light of the other candidates near it."""
    if sl is None:
        return None
    h, w = shape
    sub = np.where(lab[sl] == k, sm[sl], -np.inf)
    py, px = np.unravel_index(int(np.argmax(sub)), sub.shape)
    py += sl[0].start
    px += sl[1].start
    r = int(min(REACH, max(3, round(1.5 * math.sqrt(area / math.pi)) + 2)))
    if px < border + r or py < border + r or px >= w - border - r or py >= h - border - r:
        return None
    cut = res[py - r:py + r + 1, px - r:px + r + 1]
    if alone:
        near = lab[py - r:py + r + 1, px - r:px + r + 1]
        cut = np.where((near != 0) & (near != k), 0.0, cut)
    pk = float(ndimage.median_filter(cut, size=3)[r, r])
    if pk <= 3 * noise:
        return None
    mom = _windowed_moments(cut, r)
    if mom is None:
        return None
    cx, cy, l1, l2 = mom
    lev = raw_level[py - 1:py + 2, px - 1:px + 2] if raw_level is not None else cut[r - 1:r + 2, r - 1:r + 2]
    sat = saturation is not None and float(np.max(lev)) >= saturation
    fwhm = FWHM_PER_SIGMA * math.sqrt((l1 + l2) / 2)
    if fwhm < 0.7:                     # narrower than a pixel: hot pixel or cosmic ray
        return None
    return (px + cx, py + cy, float(cut.sum()), pk / noise, fwhm, math.sqrt(l1 / l2), sat)


REACH = 15                  # the furthest from a star's middle that _measure_star looks, px


def detect(img: np.ndarray, sigma: float = 5.0, max_stars: int = 300, saturation: float | None = None,
           raw_level: np.ndarray | None = None, border: int = 6, max_area: int = 1500,
           bg: np.ndarray | None = None, valid: np.ndarray | None = None,
           noise_in_valid: bool = False, noise: float | None = None, split: float = 0.0,
           to_edge: bool = False) -> dict:
    """Find stars in a single-channel image.

    split: the stars' width (FWHM, px): stars that touch are told apart and each measured without its neighbours
    (_split_patches). 0 = a patch of touching stars counts as one, at its brightest.

    to_edge: also the stars close to the edge of the image, for which `border` leaves room, measured as if the sky went
    on past it (#1692).

    noise: the noise to judge the stars by; None = measured in img (a picture smoothed since has too little).

    noise_in_valid: measure the noise inside `valid` only (else over the whole image, with
    zeros outside `valid`, which underestimates it when much of the image is outside).

    img: linear image (any units). saturation: level (in raw_level units, or img
    units if raw_level is None) at or above which a star counts as saturated.
    Returns arrays x, y (pixel centres at integer coordinates), flux, peak (in noise units),
    fwhm, elong (major/minor axis), sat (bool), plus 'noise' and 'background', 'count' (the stars in the
    arrays, at most max_stars) and 'found' (all the stars in the image: past max_stars they are counted, not
    measured, less the share that measuring would have turned down).
    """
    if bg is None:
        bg = background_map(img, valid=valid)
    res = img - bg
    if valid is not None:
        res = np.where(valid, res, 0.0)
    if noise is None:
        noise = _detect_noise(res, valid, noise_in_valid)
    # Detect on a 3x3 median (hot pixels and cosmic rays vanish), smoothed by a
    # Gaussian. Smoothing correlates the noise, so its level is computed, not measured:
    # white noise through a Gaussian of sigma s keeps 1 / (2 sqrt(pi) s) of its std.
    det = median_filter(res, 3)
    sm = ndimage.gaussian_filter(det, 1.0)
    noise_s = noise * 0.282 * 1.2          # x1.2: the median filter's own noise (approx.)
    empty = {k: np.zeros(0) for k in ("x", "y", "flux", "peak", "fwhm", "elong")}
    empty.update(sat=np.zeros(0, bool), noise=noise, background=float(np.median(bg)), count=0, found=0)
    if noise <= 0:
        return empty
    mask = sm > sigma * noise_s
    lab, n = ndimage.label(mask, structure=np.ones((3, 3)))
    if n == 0:
        return empty
    if split:
        lab, n = _split_patches(sm, mask, lab, n, split, sigma * noise_s)
    idx = np.arange(1, n + 1)
    area = ndimage.sum(mask, lab, idx)
    peaks = ndimage.maximum(sm, lab, idx)
    keep = (area >= 3) & (area <= max_area)
    cand = idx[keep][np.argsort(-peaks[keep])][: max_stars * 3]
    m = REACH if to_edge else 0
    if m:
        res, sm, lab, border = np.pad(res, m), np.pad(sm, m), np.pad(lab, m), 0
        raw_level = None if raw_level is None else np.pad(raw_level, m)
    objs = ndimage.find_objects(lab)
    h, w = res.shape
    rows, tried = [], 0
    for k in cand:
        tried += 1
        row = _measure_star(k, objs[k - 1], lab, sm, res, area[k - 1], (h, w), border, noise,
                            raw_level, saturation, bool(split))
        if row is None:
            continue
        rows.append(row)
        if len(rows) >= max_stars:
            break
    if not rows:
        return empty
    a = np.array(rows, dtype=np.float64)
    order = np.argsort(-a[:, 2])
    a = a[order]
    return {"x": a[:, 0] - m, "y": a[:, 1] - m, "flux": a[:, 2], "peak": a[:, 3], "fwhm": a[:, 4],
            "elong": a[:, 5], "sat": a[:, 6].astype(bool), "noise": noise,
            "background": float(np.median(bg)), "count": int(len(a)),
            "found": int(round(len(a) * int(keep.sum()) / tried))}


def shape_stats(st: dict, n: int = 60) -> dict:
    """Typical star size and shape from the brightest unsaturated stars (peak >= 20x the noise)."""
    if st["count"] == 0:
        return {"fwhm": float("nan"), "elong": float("nan")}
    good = ~st["sat"] & (st["fwhm"] > 0.8) & (st["peak"] >= 20)
    if good.sum() < 5:
        good = ~st["sat"] & (st["fwhm"] > 0.8)
    if good.sum() < 5:
        good = np.ones(st["count"], bool)
    f, e = st["fwhm"][good][:n], st["elong"][good][:n]
    return {"fwhm": float(np.median(f)), "elong": float(np.median(e))}


# --------------------------------------------------------------------------- photometry

def aperture_flux(img: np.ndarray, xs, ys, r: float) -> np.ndarray:
    """Flux in circular apertures of radius r, minus the median of an annulus (r+2 .. r+2+max(4, r)).

    Used with the same aperture (in sky terms) in two images, so the flux ratio does not
    depend on how bright, and so how large, each star looked when it was detected."""
    h, w = img.shape
    r_in, r_out = r + 2, r + 2 + max(4.0, r)
    R = int(math.ceil(r_out)) + 1
    yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
    out = np.full(len(xs), np.nan)
    for i, (x, y) in enumerate(zip(xs, ys, strict=True)):
        xi, yi = int(round(x)), int(round(y))
        if xi - R < 0 or yi - R < 0 or xi + R >= w or yi + R >= h:
            continue
        cut = img[yi - R:yi + R + 1, xi - R:xi + R + 1]
        d = np.hypot(xx - (x - xi), yy - (y - yi))
        ann = cut[(d >= r_in) & (d <= r_out)]
        ann = ann[np.isfinite(ann)]
        if ann.size < 10:
            continue
        ap = d <= r
        out[i] = float(np.nansum(cut[ap]) - np.median(ann) * ap.sum())
    return out


def matched_flux(img_a: np.ndarray, st_a: dict, img_b: np.ndarray, st_b: dict, pairs: np.ndarray,
                 scale_ab: float, n: int = 60) -> tuple[np.ndarray, np.ndarray]:
    """The fluxes in a and in b of the n brightest matched stars that are unsaturated in both, with matched
    apertures (nan where one runs off the picture). scale_ab: pixels of b per pixel of a. Every plane of the same
    two pictures gives the same stars, so its colours can be compared star by star."""
    pr = np.asarray(pairs).reshape(-1, 2)
    pr = pr[(~st_a["sat"][pr[:, 0]]) & (~st_b["sat"][pr[:, 1]])]
    pr = pr[np.argsort(-st_b["flux"][pr[:, 1]])][:n]
    if not len(pr):
        return np.zeros(0), np.zeros(0)
    fw = np.nanmedian(st_b["fwhm"][pr[:, 1]])
    r_b = float(np.clip(2.0 * (fw if math.isfinite(fw) else 3.0), 3.0, 25.0))
    fb = aperture_flux(img_b, st_b["x"][pr[:, 1]], st_b["y"][pr[:, 1]], r_b)
    fa = aperture_flux(img_a, st_a["x"][pr[:, 0]], st_a["y"][pr[:, 0]], r_b / scale_ab)
    return fa, fb


def flux_ratio(img_a: np.ndarray, st_a: dict, img_b: np.ndarray, st_b: dict, pairs: np.ndarray,
               scale_ab: float, n: int = 60) -> tuple[float, int]:
    """Median flux ratio b/a of matched stars unsaturated in both, with matched apertures.

    scale_ab: pixels of b per pixel of a. Returns (ratio, stars used); ratio nan if < 5 stars."""
    fa, fb = matched_flux(img_a, st_a, img_b, st_b, pairs, scale_ab, n)
    if len(fa) < 5:
        return float("nan"), int(len(fa))
    good = np.isfinite(fa) & np.isfinite(fb) & (fa > 0) & (fb > 0)
    if good.sum() < 5:
        return float("nan"), int(good.sum())
    return float(np.median(fb[good] / fa[good])), int(good.sum())


# --------------------------------------------------------------------------- similarity transforms

def similarity_lsq(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    """Least-squares rotation + uniform scale + shift (no reflection), as a 2x3 matrix."""
    ms, md = src.mean(axis=0), dst.mean(axis=0)
    xs, xd = src - ms, dst - md
    cov = xd.T @ xs / len(src)
    u, s, vt = np.linalg.svd(cov)
    d = np.diag([1.0, np.sign(np.linalg.det(u @ vt)) or 1.0])
    rot = u @ d @ vt
    var = (xs ** 2).sum() / len(src)
    scale = float(np.trace(np.diag(s) @ d) / var) if var > 0 else 1.0
    t = md - scale * rot @ ms
    return np.hstack([scale * rot, t[:, None]])


def apply(m: np.ndarray, xy: np.ndarray) -> np.ndarray:
    return xy @ m[:, :2].T + m[:, 2]


def scale_of(m: np.ndarray) -> float:
    return float(math.sqrt(abs(np.linalg.det(m[:, :2]))))


def rotation_of(m: np.ndarray) -> float:
    return float(math.degrees(math.atan2(m[1, 0], m[0, 0])))


# --------------------------------------------------------------------------- triangle matching

def _triangles(xy: np.ndarray, nn: int = 5) -> tuple[np.ndarray, np.ndarray]:
    """Triangles from each star and its nearest neighbours.

    Returns (invariants Nx2, vertices Nx3) with vertices ordered by the
    opposite side's length (shortest first), so corresponding triangles list
    corresponding stars in the same order.
    """
    from scipy.spatial import cKDTree

    n = len(xy)
    if n < 3:
        return np.zeros((0, 2)), np.zeros((0, 3), int)
    tree = cKDTree(xy)
    k = min(nn, n)
    _, nbr = tree.query(xy, k=k)
    tris = set()
    for row in np.atleast_2d(nbr):
        for c in itertools.combinations(sorted(row), 3):
            tris.add(c)
    tris = np.array(sorted(tris), dtype=int)
    p = xy[tris]                                   # (T, 3, 2)
    # side opposite vertex i
    opp = np.stack([np.hypot(*(p[:, 1] - p[:, 2]).T), np.hypot(*(p[:, 0] - p[:, 2]).T),
                    np.hypot(*(p[:, 0] - p[:, 1]).T)], axis=1)
    order = np.argsort(opp, axis=1)
    s = np.take_along_axis(opp, order, axis=1)
    ok = s[:, 0] > 1.0
    inv = np.column_stack([s[:, 2] / np.maximum(s[:, 1], 1e-9), s[:, 1] / np.maximum(s[:, 0], 1e-9)])
    verts = np.take_along_axis(tris, order, axis=1)
    return inv[ok], verts[ok]


def match(src: dict, dst: dict, n_bright: int = 40, tol_px: float = 2.0, min_matches: int = 8,
          scale_range: tuple[float, float] = (0.0, np.inf), inv_tol: float = 0.015) -> dict:
    """Find the similarity transform taking src star positions onto dst.

    src/dst: detect() results. Returns {"ok", "m" (2x3, src -> dst), "matches",
    "rms", "scale", "rotation", "pairs" (src_idx, dst_idx)}.
    """
    fail = {"ok": False, "m": None, "matches": 0, "rms": float("nan"), "scale": float("nan"),
            "rotation": float("nan"), "pairs": np.zeros((0, 2), int)}
    if src["count"] < 3 or dst["count"] < 3:
        return {**fail, "reason": "too few stars"}
    s_xy = np.column_stack([src["x"], src["y"]])
    d_xy = np.column_stack([dst["x"], dst["y"]])
    best = _pattern_match(s_xy, d_xy, n_bright, tol_px, min_matches, scale_range, inv_tol)
    if best is None:
        return {**fail, "reason": "no consistent star pattern"}
    m, pairs = _refine_match(best[0], s_xy, d_xy, tol_px)
    if len(pairs) < min_matches:
        return {**fail, "matches": int(len(pairs)), "reason": f"only {len(pairs)} stars matched"}
    resid = np.hypot(*(apply(m, s_xy[pairs[:, 0]]) - d_xy[pairs[:, 1]]).T)
    sc = scale_of(m)
    if not (scale_range[0] <= sc <= scale_range[1]):
        return {**fail, "reason": f"scale {sc:.3f} outside {scale_range}"}
    return {"ok": True, "m": m, "matches": int(len(pairs)), "rms": float(np.sqrt(np.mean(resid ** 2))),
            "scale": sc, "rotation": rotation_of(m), "pairs": pairs, "reason": ""}


def _pattern_match(s_xy: np.ndarray, d_xy: np.ndarray, n_bright: int, tol_px: float, min_matches: int,
                   scale_range: tuple[float, float], inv_tol: float):
    """The best RANSAC fit (m, inliers, ...) from matching triangles of the brightest stars, trying twice as
    many stars when the first try is weak; None when no pattern agrees."""
    best = None
    for nb in (n_bright, 2 * n_bright):
        cand = _vote_pairs(s_xy[:nb], d_xy[:nb], inv_tol)
        if cand is None:
            continue
        res = _ransac(s_xy, d_xy, cand, tol_px, scale_range)
        if res is not None and (best is None or res[1] > best[1]):
            best = res
        if best is not None and best[1] >= max(min_matches, 12):
            break
    return best


def _vote_pairs(s_xy: np.ndarray, d_xy: np.ndarray, inv_tol: float) -> np.ndarray | None:
    """Candidate (src, dst) star pairs: each source star's strongest vote from triangles alike in shape,
    keeping those with two votes or more when at least three do; None when fewer than three pairs."""
    from scipy.spatial import cKDTree

    si, sv = _triangles(s_xy)
    di, dv = _triangles(d_xy)
    if len(si) == 0 or len(di) == 0:
        return None
    votes: Counter = Counter()
    for a, hits in enumerate(cKDTree(di).query_ball_point(si, r=inv_tol)):
        for b in hits:
            for va, vb in zip(sv[a], dv[b], strict=True):
                votes[(int(va), int(vb))] += 1
    return _strongest_pairs(votes) if votes else None


def _strongest_pairs(votes: Counter) -> np.ndarray | None:
    """The strongest vote per source star (then RANSAC goes over minimal pairs): those with two votes or
    more when at least three do, else all; None when fewer than three."""
    by_src: dict[int, tuple[int, int]] = {}
    for (a, b), v in votes.most_common():
        if a not in by_src:
            by_src[a] = (b, v)
    cand = np.array([(a, b) for a, (b, v) in by_src.items() if v >= 2], dtype=int)
    if len(cand) < 3:
        cand = np.array([(a, b) for a, (b, v) in by_src.items()], dtype=int)
    return cand if len(cand) >= 3 else None


def _refine_match(m: np.ndarray, s_xy: np.ndarray, d_xy: np.ndarray, tol_px: float) -> tuple[np.ndarray, np.ndarray]:
    """Refine the transform with every detected star: three rounds of one-to-one nearest pairs and a least-
    squares fit. Returns (m, pairs)."""
    from scipy.spatial import cKDTree

    tree_d = cKDTree(d_xy)
    pairs = np.zeros((0, 2), int)
    for _ in range(3):
        proj = apply(m, s_xy)
        dist, j = tree_d.query(proj, distance_upper_bound=tol_px * 1.5)
        ok = np.isfinite(dist)
        # one-to-one: keep the closest source for each destination star
        order = np.argsort(dist[ok])
        si_ok, dj_ok = np.nonzero(ok)[0][order], j[ok][order]
        _, first = np.unique(dj_ok, return_index=True)
        pairs = np.column_stack([si_ok[first], dj_ok[first]])
        if len(pairs) < 3:
            break
        m = similarity_lsq(s_xy[pairs[:, 0]], d_xy[pairs[:, 1]])
    return m, pairs


def _ransac(s_xy, d_xy, cand, tol_px, scale_range, iters: int = 400):
    rng = np.random.default_rng(1)
    ps, pd = s_xy[cand[:, 0]], d_xy[cand[:, 1]]
    best = None
    n = len(cand)
    trials = [rng.choice(n, 2, replace=False) for _ in range(iters)] if n > 2 else [np.arange(n)]
    for t in trials:
        if np.hypot(*(ps[t[0]] - ps[t[1]])) < 5:
            continue
        m = similarity_lsq(ps[t], pd[t])
        sc = scale_of(m)
        if not (scale_range[0] <= sc <= scale_range[1]) or sc <= 0:
            continue
        inl = np.hypot(*(apply(m, ps) - pd).T) < tol_px * max(1.0, sc)
        k = int(inl.sum())
        if best is None or k > best[1]:
            best = (similarity_lsq(ps[inl], pd[inl]) if k >= 3 else m, k)
    return best
