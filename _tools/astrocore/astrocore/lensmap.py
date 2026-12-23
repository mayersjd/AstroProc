"""Lens distortion in star alignment: the part of a frame's mapping onto the reference that a shift, a rotation
and a scale can't follow.

A lens draws a star a little further out (or in) than the ideal picture would, by an amount that grows quickly
toward the corners. Two frames with the same framing are distorted alike, so stars line up everywhere. Move the
framing by a few hundred pixels, or turn the camera, and one star sits at two different distances from the
optical axis: its two images differ by several pixels toward the edges, however well the middle fits.

fit() starts from the similarity that stars.match found, pairs more stars outward as the fit improves, and fits a
polynomial of degree 2 or 3. It is used only when stars left out of the fit land clearly closer with it than with
the similarity, and when it is well enough determined over the whole overlap; else the similarity stays, and the
frame is stacked exactly as without this module.

The model is a plain dict (it goes to the worker processes and into report.json): the offset, in the frame's own
pixels, added to the similarity's inverse at each reference position,

    frame position = inverse(m) (p) + [X(u, v), Y(u, v)],    (u, v) = (p - centre) / scale.
"""
from __future__ import annotations

import numpy as np

from . import stars as _stars

DEGREES = (3, 2)             # tried in this order
MIN_STARS = {2: 24, 3: 40}   # stars paired, for a polynomial of that degree (6 and 10 terms per axis)
FOLDS = 5                    # cross-validation: each star is judged by a fit that didn't use it
BETTER = 0.7                 # used only when the left-out stars' error falls to this share of the similarity's ...
GAIN_PX = 0.1                # ... and by at least this many pixels
MAX_STD_PX = 0.75            # the fit's own uncertainty anywhere in the overlap (its corners are extrapolated)
ZONE_WARN_PX = 1.5           # a ninth of the overlap whose stars are off by more than this (median) is worth a warning


def _powers(degree: int) -> list[tuple[int, int]]:
    return [(i, j) for i in range(degree + 1) for j in range(degree + 1 - i)]


def _terms(uv: np.ndarray, degree: int) -> np.ndarray:
    return np.column_stack([uv[:, 0] ** i * uv[:, 1] ** j for i, j in _powers(degree)])


def _lsq(t: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Least squares with the stars far off the fit left out (four rounds, 4 robust sigma)."""
    keep = np.ones(len(t), bool)
    c = np.linalg.lstsq(t, y, rcond=None)[0]
    for _ in range(4):
        r = np.hypot(*(t @ c - y).T)
        lim = 4 * max(float(np.median(r[keep])) / 1.1774, 0.02)        # the median of a 2-D Gaussian's radius
        new = r <= lim
        if new.sum() < 2 * t.shape[1] or (new == keep).all():
            break
        keep = new
        c = np.linalg.lstsq(t[keep], y[keep], rcond=None)[0]
    return c


def _invert(m: np.ndarray) -> np.ndarray:
    a = np.linalg.inv(m[:, :2])
    return np.hstack([a, -(a @ m[:, 2])[:, None]])


def _one_to_one(dist: np.ndarray, j: np.ndarray) -> np.ndarray:
    """Which stars keep their nearest partner, each partner used once (by its closest star)."""
    ok = np.flatnonzero(np.isfinite(dist))
    order = ok[np.argsort(dist[ok], kind="stable")]
    _, first = np.unique(j[order], return_index=True)
    return np.sort(order[first])


def _overlap_grid(m: np.ndarray, src_shape, dst_shape, n: int = 9) -> np.ndarray:
    """Positions over the part of the reference that the frame covers, edges included."""
    h, w = dst_shape[:2]
    gx, gy = np.meshgrid(np.linspace(0, w - 1, 4 * n), np.linspace(0, h - 1, 4 * n))
    p = np.column_stack([gx.ravel(), gy.ravel()])
    q = _stars.apply(_invert(m), p)
    inside = (q[:, 0] >= 0) & (q[:, 1] >= 0) & (q[:, 0] <= src_shape[1] - 1) & (q[:, 1] <= src_shape[0] - 1)
    return p[inside]


def _pair(s_xy, tree, pred, tol):
    """Pairs (frame star, reference star) from the frame positions predicted for the reference's stars."""
    dist, i = tree.query(pred, distance_upper_bound=tol)
    d = _one_to_one(dist, np.where(np.isfinite(dist), i, -1))
    return i[d], d


def zones(err: np.ndarray, xy: np.ndarray, grid: np.ndarray, least: int = 4) -> float:
    """The largest median error among the ninths of the overlap that hold at least `least` stars."""
    if not len(err) or not len(grid):
        return 0.0
    lo, hi = grid.min(axis=0), grid.max(axis=0)
    c = np.clip(((xy - lo) / np.maximum(hi - lo, 1e-9) * 3).astype(int), 0, 2)
    z = c[:, 1] * 3 + c[:, 0]
    med = [float(np.median(err[z == k])) for k in range(9) if (z == k).sum() >= least]
    return max(med) if med else 0.0


def fit(s_xy: np.ndarray, d_xy: np.ndarray, m: np.ndarray, src_shape, dst_shape, tol_px: float = 2.0) -> dict:
    """The mapping of a frame's stars s_xy onto the reference's d_xy, from the similarity m (frame to reference).
    All in full-resolution pixels.

    Returns {"lens": None, ...} when the similarity is as good (the caller keeps its own m and pairs), else "lens"
    (the model), "m" (the similarity it is an offset to) and "pairs" (frame star, reference star). Always: "rms" and
    "rms_similarity" (px, over the stars paired here; with a model, "rms" is of left-out stars) and "zone_px" (the
    worst ninth's median error with the mapping that is used)."""
    from scipy.spatial import cKDTree
    m = np.asarray(m, np.float64)
    h, w = dst_shape[:2]
    centre, scale = np.array([(w - 1) / 2, (h - 1) / 2]), 0.5 * float(max(h, w))
    uv = (d_xy - centre) / scale
    tree = cKDTree(s_xy)
    size = _stars.scale_of(_invert(m))                      # frame pixels per reference pixel
    pred = _stars.apply(_invert(m), d_xy)
    si, di = _pair(s_xy, tree, pred, 1.5 * tol_px * max(size, 1.0))
    # outward: each round predicts where the reference's stars fall in the frame and pairs again
    for degree, tol in ((1, 2.0), (2, 3.0), (2, 4.0), (3, 4.0), (3, 2.0), (3, 1.5)):
        degree = min(degree, max((d for d in DEGREES if len(di) >= MIN_STARS[d]), default=1))
        if len(di) < 6:
            break
        c = _lsq(_terms(uv[di], degree), s_xy[si])
        pred = _terms(uv, degree) @ c
        si, di = _pair(s_xy, tree, pred, tol * tol_px * max(size, 1.0))
    a, b = s_xy[si], d_xy[di]
    if len(a) < 3:
        return {"lens": None, "rms": float("nan"), "rms_similarity": float("nan"), "zone_px": 0.0}
    grid = _overlap_grid(m, src_shape, dst_shape)
    sim = _stars.similarity_lsq(a, b)
    e_sim = np.hypot(*(_stars.apply(_invert(sim), b) - a).T)
    rms_sim = float(np.sqrt(np.mean(e_sim ** 2)))
    best = None
    for degree in DEGREES:
        got = _judged(degree, uv[di], a, (grid - centre) / scale, rms_sim)
        if got is not None and (best is None or got[0] < 0.9 * best[0]):
            best = got
    if best is None:
        used = np.hypot(*(_stars.apply(_invert(m), b) - a).T)
        return {"lens": None, "rms": float(np.sqrt(np.mean(used ** 2))), "rms_similarity": rms_sim,
                "zone_px": zones(used, b, grid)}
    rms, degree, c, err = best
    inv = _invert(sim)
    pw = _powers(degree)
    c = c.copy()                                            # less the similarity's inverse: only the offset is kept
    c[pw.index((0, 0))] -= _stars.apply(inv, centre[None])[0]
    c[pw.index((1, 0))] -= inv[:, 0] * scale
    c[pw.index((0, 1))] -= inv[:, 1] * scale
    lens = {"degree": degree, "centre": centre.tolist(), "scale": scale, "x": c[:, 0].tolist(), "y": c[:, 1].tolist()}
    lens["max_px"] = round(float(np.hypot(*offset(lens, grid).T).max()), 2) if len(grid) else 0.0
    return {"m": sim, "lens": lens, "pairs": np.column_stack([si, di]), "rms": rms, "rms_similarity": rms_sim,
            "zone_px": zones(err, b, grid)}


def _judged(degree: int, uv: np.ndarray, a: np.ndarray, grid_uv: np.ndarray, rms_sim: float):
    """(rms of left-out stars, degree, coefficients, each star's error) for one degree, or None when it isn't
    clearly better than the similarity or isn't determined well enough over the overlap."""
    n = len(a)
    if n < MIN_STARS[degree]:
        return None
    t = _terms(uv, degree)
    fold = np.argsort(np.random.default_rng(1).permutation(n)) % FOLDS
    pred = np.empty_like(a)
    for k in range(FOLDS):
        pred[fold == k] = t[fold == k] @ _lsq(t[fold != k], a[fold != k])
    err = np.hypot(*(pred - a).T)
    lim = max(4 * float(np.median(err)) / 1.1774, 0.05)     # a wrong pair is not the fit's error
    rms = float(np.sqrt(np.mean(err[err <= lim] ** 2)))
    if rms > BETTER * rms_sim or rms_sim - rms < GAIN_PX:
        return None
    # how well the coefficients pin the mapping down where there are few stars (the corners)
    g = _terms(grid_uv, degree)
    cov = np.linalg.pinv(t.T @ t)
    std = rms * np.sqrt(np.einsum("ij,jk,ik->i", g, cov, g))
    if not len(g) or float(std.max()) > MAX_STD_PX:
        return None
    return rms, degree, _lsq(t, a), err


def offset(lens: dict, p: np.ndarray) -> np.ndarray:
    """The model's offset (frame pixels) at reference positions p (N x 2)."""
    uv = (np.asarray(p, np.float64) - np.asarray(lens["centre"])) / lens["scale"]
    return _terms(uv, int(lens["degree"])) @ np.column_stack([lens["x"], lens["y"]])


def resized(lens: dict | None, ref: float = 1.0, frame: float = 1.0) -> dict | None:
    """The model for a reference grid `ref` times as fine and a frame `frame` times as fine (pixel centres at
    whole numbers on every grid)."""
    if lens is None:
        return None
    c = np.asarray(lens["centre"], np.float64)
    return {**lens, "centre": (ref * (c + 0.5) - 0.5).tolist(), "scale": lens["scale"] * ref,
            "x": [frame * v for v in lens["x"]], "y": [frame * v for v in lens["y"]]}


def maps(m, lens: dict, width: int, y0: int, y1: int) -> tuple[np.ndarray, np.ndarray]:
    """For cv2.remap: where each reference pixel of rows y0..y1 lies in the frame. A row's values don't depend on
    which rows are asked for, so a stack in bands is exactly the whole-frame stack."""
    inv = _invert(np.asarray(m, np.float64))
    pw, degree = _powers(int(lens["degree"])), int(lens["degree"])
    x = np.arange(width, dtype=np.float64)
    u = (x - lens["centre"][0]) / lens["scale"]
    out = []
    for axis, key in ((0, "x"), (1, "y")):
        o = np.empty((y1 - y0, width), np.float32)
        for r0 in range(y0, y1, 64):
            y = np.arange(r0, min(y1, r0 + 64), dtype=np.float64)[:, None]
            v = (y - lens["centre"][1]) / lens["scale"]
            # a polynomial in u whose coefficients are polynomials in v
            row = [sum(c * v ** j for (i, j), c in zip(pw, lens[key], strict=True) if i == k)
                   for k in range(degree + 1)]
            acc = row[degree] * np.ones_like(u)
            for k in range(degree - 1, -1, -1):
                acc = acc * u + row[k]
            o[r0 - y0:r0 - y0 + len(y)] = acc + inv[axis, 0] * x + inv[axis, 1] * y + inv[axis, 2]
        out.append(o)
    return out[0], out[1]


def forward(m, lens: dict | None, q: np.ndarray, rounds: int = 6) -> np.ndarray:
    """Where frame positions q (N x 2) lie on the reference: the mapping the other way round. The offset changes
    slowly over the field, so a few rounds of p = m (q - offset(p)) settle to well under 0.01 px."""
    m = np.asarray(m, np.float64)
    p = _stars.apply(m, q)
    if lens is None:
        return p
    for _ in range(rounds):
        p = _stars.apply(m, q - offset(lens, p))
    return p


def back_maps(m, lens: dict, shape: tuple[int, int], step: int = 16) -> tuple[np.ndarray, np.ndarray]:
    """For cv2.remap: where each frame pixel lies on the reference (to draw the reference's sky on a frame).
    Worked out every `step` pixels and filled in linearly; the mapping bends so little that this is exact to
    about 0.001 px."""
    h, w = shape
    gy, gx = np.arange(0, h - 1 + step, step, dtype=np.float64), np.arange(0, w - 1 + step, step, dtype=np.float64)
    g = np.column_stack([np.tile(gx, len(gy)), np.repeat(gy, len(gx))])
    p = forward(m, lens, g).reshape(len(gy), len(gx), 2)
    ix, fx = np.arange(w) // step, ((np.arange(w) % step) / step)[None, :]
    ix1 = np.minimum(ix + 1, len(gx) - 1)
    out = np.empty((h, w), np.float32), np.empty((h, w), np.float32)
    for y0 in range(0, h, 128):                              # in bands: the float64 steps between stay small
        y = np.arange(y0, min(h, y0 + 128))
        iy, fy = y // step, ((y % step) / step)[:, None]
        iy1 = np.minimum(iy + 1, len(gy) - 1)
        for axis in (0, 1):
            v = p[..., axis]
            cols0 = v[iy][:, ix] * (1 - fx) + v[iy][:, ix1] * fx
            cols1 = v[iy1][:, ix] * (1 - fx) + v[iy1][:, ix1] * fx
            out[axis][y] = cols0 * (1 - fy) + cols1 * fy
    return out
