"""Sun-fixed registration of totality frames.

Matrices are 3x3 homogeneous maps from REFERENCE coordinates to FRAME
coordinates (what cv2.findTransformECC estimates, and what cv2.warpAffine
needs with WARP_INVERSE_MAP to resample a frame onto the reference grid).

Registration images are exposure-independent: log brightness with the
large-scale glow removed (high-pass), so a 1/4000 s and a 1 s frame show the
same structure wherever both are properly exposed. Masks exclude the Moon (it
moves against the Sun), saturated pixels, noise and areas outside the image
circle.
"""
from __future__ import annotations

import functools
import math
import tempfile
from pathlib import Path

import cv2
import numpy as np
from scipy import ndimage
from scipy.optimize import minimize

from astrocore.phaseshift import phase_correlate
from .imaging import disk_mask


def to3(m) -> np.ndarray:
    m = np.asarray(m, np.float64)
    return m if m.shape == (3, 3) else np.vstack([m, [0.0, 0.0, 1.0]])


def scale_matrix(s: float, o: float) -> np.ndarray:
    """Map from a coarse grid u to a fine grid x: x = s*u + o (both axes)."""
    return np.array([[s, 0, o], [0, s, o], [0, 0, 1]], np.float64)


def convert(m_coarse: np.ndarray, s: float, o: float) -> np.ndarray:
    t = scale_matrix(s, o)
    return t @ to3(m_coarse) @ np.linalg.inv(t)


def rotation_deg(m: np.ndarray) -> float:
    return math.degrees(math.atan2(m[1, 0], m[0, 0]))


def reg_image(lum: np.ndarray, valid: np.ndarray, moon: tuple | None, noise: float,
              s1: float = 1.5, s2: float = 10.0, moon_margin: float = 0.12,
              kind: str = "bandpass") -> tuple[np.ndarray, np.ndarray]:
    """Band-passed log brightness weighted by signal-to-noise, plus a validity mask.

    The Moon is NOT blanked here: blanking would create a sharp circular edge
    that moves with the Moon. Instead it is left out of the mask, and each pair
    of images is compared only where both masks are valid (shared, feathered).
    """
    floor = max(3 * noise, 1e-6)
    use = valid & (lum > 2 * noise)
    b = int(2 * s2)                      # frame borders: content shifts in and out there
    use[:b, :] = use[-b:, :] = False
    use[:, :b] = use[:, -b:] = False
    if moon is not None:
        use &= ~disk_mask(lum.shape, moon[0], moon[1], moon[2] * (1 + 0.5 * moon_margin))
    w = use.astype(np.float32)

    def nconv(x, sigma):
        # normalised convolution: excluded pixels (Moon, saturated, invalid)
        # do not leak into their neighbours, so their edges create no features
        num = ndimage.gaussian_filter(x * w, sigma)
        den = ndimage.gaussian_filter(w, sigma)
        return num / np.maximum(den, 1e-3), den

    lg = np.log(np.maximum(lum, floor))
    sm1, d1 = nconv(lg, s1)
    sm2, d2 = nconv(lg, s2)
    if kind == "log":
        # log brightness itself: exposure only adds a constant, which ECC's
        # zero-mean normalised correlation ignores, and the corona's radial
        # gradient constrains position in every direction
        bp = sm1
        snr_w = np.ones_like(lum)
    else:
        bp = sm1 - sm2
        snr_w = np.clip(lum / (30 * noise + 1e-12), 0, 1)
    # keep away from excluded regions by about the filter width, where
    # one-sided smoothing distorts the band-pass
    mask = ndimage.binary_erosion(use, iterations=int(round(0.6 * s2))) & (lum > (10 if kind == "log" else 5) * noise)
    if moon is not None:
        mask &= ~disk_mask(lum.shape, moon[0], moon[1], moon[2] * (1 + moon_margin))
    img = (bp * snr_w).astype(np.float32)
    if mask.any():
        img = np.where(mask, img - float(np.mean(img[mask])), 0.0).astype(np.float32)
    s = float(np.std(img[mask])) if mask.any() else 1.0
    return img / (s or 1.0), mask.astype(np.uint8)


def _warp_mask(mask: np.ndarray, m: np.ndarray, shape) -> np.ndarray:
    return cv2.warpAffine(mask.astype(np.uint8), to3(m)[:2].astype(np.float32), (shape[1], shape[0]),
                          flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP, borderValue=0)


def _feather(mask: np.ndarray, sigma: float = 4.0) -> np.ndarray:
    return ndimage.gaussian_filter(mask.astype(np.float32), sigma)


def phase_shift(ref: np.ndarray, img: np.ndarray, weight: np.ndarray) -> tuple[np.ndarray, float]:
    win = cv2.createHanningWindow((ref.shape[1], ref.shape[0]), cv2.CV_32F) * weight.astype(np.float32)
    (dx, dy), resp = phase_correlate(ref.astype(np.float32), img.astype(np.float32), win)
    return np.array([[1, 0, dx], [0, 1, dy], [0, 0, 1]], np.float64), float(resp)


def _down(img: np.ndarray, mask: np.ndarray, f: int) -> tuple[np.ndarray, np.ndarray]:
    if f == 1:
        return img, mask
    h, w = (img.shape[0] // f) * f, (img.shape[1] // f) * f
    im = img[:h, :w].reshape(h // f, f, w // f, f).mean(axis=(1, 3)).astype(np.float32)
    mk = (mask[:h, :w].reshape(h // f, f, w // f, f).mean(axis=(1, 3)) > 0.5).astype(np.uint8)
    return im, mk


def _ecc(r_img, r_mask, i_img, i_mask, init, iterations, gauss, motion=cv2.MOTION_EUCLIDEAN):
    mask = (r_mask > 0) & (_warp_mask(i_mask, init, r_img.shape) > 0)
    if mask.sum() < 200:
        return None, float("nan"), int(mask.sum())
    crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, iterations, 1e-6)
    try:
        cc, w = cv2.findTransformECC(r_img, i_img, to3(init)[:2].astype(np.float32), motion,
                                     crit, mask.astype(np.uint8), gauss)
        return to3(w), float(cc), int(mask.sum())
    except cv2.error:
        return None, float("nan"), int(mask.sum())


def align_pair(ref: tuple[np.ndarray, np.ndarray], img: tuple[np.ndarray, np.ndarray],
               init: np.ndarray | None = None, levels: tuple = (4, 2, 1), iterations: int = 200,
               motion: int = cv2.MOTION_EUCLIDEAN, keep_turn: bool = False) -> dict:
    """Euclidean transform (shift + rotation) mapping ref coords -> img coords.

    Coarse-to-fine ECC inside the shared mask. At the coarsest level ECC starts both from no shift
    (or `init`) and from the shift phase correlation finds, and the better match is kept: on a
    tracking mount the drift between frames is a few pixels, but on a fixed tripod (#317) the Sun
    crosses the frame by tens of pixels between runs, beyond where ECC from no shift finds it.
    keep_turn: keep init's rotation and fit only the shift, starting from init's.
    """
    if keep_turn:
        motion = cv2.MOTION_TRANSLATION            # ECC then changes the matrix's shift and nothing else
    m = to3(init) if init is not None else np.eye(3)
    method, cc, npx = "ecc", float("nan"), 0
    prev_f = None
    for f in levels:
        if prev_f is not None:
            m = convert(m, prev_f / f, (prev_f / f - 1) / 2)       # previous level -> this level
        else:
            m = convert(m, 1.0 / f, (1.0 / f - 1) / 2)             # full -> coarse
        r_img, r_mask = _down(*ref, f)
        i_img, i_mask = _down(*img, f)
        w, cc, npx = _ecc(r_img, r_mask, i_img, i_mask, m, iterations, 5 if f == 1 else 3, motion)
        if prev_f is None and not keep_turn:                       # coarse level: also from phase correlation
            common = (r_mask > 0) & (i_mask > 0)
            if common.sum() > 200:
                p, _ = phase_shift(r_img, i_img, _feather(common, 2.0))
                w2, cc2, npx2 = _ecc(r_img, r_mask, i_img, i_mask, p, iterations, 3, motion)
                if w2 is not None and (w is None or not cc >= cc2):
                    w, cc, npx = w2, cc2, npx2
                    method = "phase+ecc"
        if w is not None:
            m = w
        elif prev_f is not None:
            method = f"ecc (stopped at 1/{prev_f} scale)"
            m = convert(m, 1.0, 0.0)
        prev_f = f
    if prev_f != 1:
        m = convert(m, prev_f, (prev_f - 1) / 2)
    return {"m": m, "cc": cc, "method": method if np.isfinite(cc) else "failed", "pixels": npx}


def chain_runs(order: list, ref_run, link) -> tuple[dict, dict]:
    """Global maps for each run's reference frame by linking exposure neighbours.

    order: run keys sorted by effective exposure. link(a, b) returns align_pair
    result for run-ref a (reference side) -> run-ref b. Returns
    ({run: M(global ref -> run ref)}, {run: link info}).
    """
    g = {ref_run: np.eye(3)}
    info = {ref_run: {"linked_to": None, "cc": 1.0, "method": "reference"}}
    i0 = order.index(ref_run)
    for direction in (1, -1):
        prev = ref_run
        i = i0 + direction
        while 0 <= i < len(order):
            k = order[i]
            res = link(prev, k)
            g[k] = res["m"] @ g[prev]
            info[k] = {"linked_to": prev, "cc": res["cc"], "method": res["method"],
                       "shift_px": [float(res["m"][0, 2]), float(res["m"][1, 2])],
                       "rotation_deg": rotation_deg(res["m"])}
            prev = k
            i += direction
    return g, info


# --------------------------------------------------------------------------- full solution

def _robust_line(t: np.ndarray, y: np.ndarray, iters: int = 5) -> tuple[np.ndarray, np.ndarray]:
    """Huber-weighted straight-line fit y = a + b t; returns (coef, residuals)."""
    w = np.ones_like(t)
    a = np.column_stack([np.ones_like(t), t])
    coef = np.zeros(2)
    for _ in range(iters):
        coef, *_ = np.linalg.lstsq(a * w[:, None], y * w, rcond=None)
        res = y - a @ coef
        s = 1.4826 * np.median(np.abs(res)) + 1e-9
        w = np.sqrt(np.minimum(1.0, 1.5 * s / np.maximum(np.abs(res), 1e-12)))
    return coef, y - a @ coef


def _track(ts: np.ndarray, px: np.ndarray, py: np.ndarray, speed: float | None) -> tuple:
    """The Moon's straight track on the reference grid, (x0, vx) and (y0, vy) at t = 0, and the residuals.

    With speed (px/s, from the ephemeris), the fitted direction is kept but the speed is set to it,
    and the track goes through the frames' median position: when the trusted frames span only part of
    totality, the fitted speed is the least certain part, and its error grows with the distance in time
    to the frames placed by the track."""
    cx, rx = _robust_line(ts, px)
    cy, ry = _robust_line(ts, py)
    if speed and speed > 0:
        v = np.array([cx[1], cy[1]])
        n = float(np.hypot(*v))
        if n > 0:
            v = v * (speed / n)
            cx = np.array([float(np.median(px - v[0] * ts)), v[0]])
            cy = np.array([float(np.median(py - v[1] * ts)), v[1]])
            rx, ry = px - (cx[0] + cx[1] * ts), py - (cy[0] + cy[1] * ts)
    return cx, cy, rx, ry


def _moon_based(theta_deg: float, p_global: np.ndarray, c_frame: np.ndarray) -> np.ndarray:
    """Rotation theta, translated so the predicted Moon lands on the measured one."""
    th = math.radians(theta_deg)
    m = np.array([[math.cos(th), -math.sin(th), 0], [math.sin(th), math.cos(th), 0], [0, 0, 1]])
    p = m @ np.array([p_global[0], p_global[1], 1.0])
    m[0, 2], m[1, 2] = c_frame[0] - p[0], c_frame[1] - p[1]
    return m


def _group_runs(frames: list[dict]):
    runs: dict = {}
    for f in frames:
        runs.setdefault(f["run"], []).append(f)
    for fs in runs.values():
        fs.sort(key=lambda f: f["t"])
    run_ref = {k: fs[len(fs) // 2] for k, fs in runs.items()}
    area = {k: float(np.median([f["reg"][1].sum() for f in fs])) for k, fs in runs.items()}
    order = sorted(runs, key=lambda k: runs[k][0]["t_eff"])
    ref_run = max(order, key=lambda k: area[k])
    return runs, run_ref, order, ref_run


def _within_runs(runs: dict, run_ref: dict) -> dict:
    within = {}
    for k, fs in runs.items():
        r = run_ref[k]
        for f in fs:
            if f is r:
                within[f["id"]] = (np.eye(3), 1.0)
                continue
            res = align_pair(r["reg"], f["reg"])
            within[f["id"]] = (res["m"], res["cc"])
    return within


LINK_ROT_MAX_DEG = 0.3   # the sky turns at most a few hundredths of a degree a second, even on a tripod
LINK_MOON_SLACK_PX = 3.0  # a link may miss the Moon's own place by its motion over the time between, plus this


def _link_fit(a: dict, b: dict, init: np.ndarray | None = None) -> dict:
    """run-ref a -> run-ref b. Where the Euclidean fit turns by more than the sky can between them, a shift
    alone: between a short and a long exposure that share only the smooth outer corona, a large shift (a
    tripod's drift, #317) can be fitted as a shift and a turn of a degree or two about the picture's corner.
    The turn is found later from the Moon's track."""
    res = align_pair(a["reg"], b["reg"], init=init)
    if np.isfinite(res["cc"]) and abs(rotation_deg(res["m"])) > LINK_ROT_MAX_DEG:
        alt = align_pair(a["reg"], b["reg"], init=init, motion=cv2.MOTION_TRANSLATION)
        if np.isfinite(alt["cc"]):
            alt["method"] += " (shift only)"
            return alt
    return res


def _moon_miss(res: dict, a: dict, b: dict) -> float | None:
    """How far a link puts run a's Moon from where run b's frame shows it (px), or None without both."""
    if not (a["moon"]["ok"] and b["moon"]["ok"]) or not np.isfinite(res["cc"]):
        return None
    p = res["m"] @ np.array([a["moon"]["cx"], a["moon"]["cy"], 1.0])
    return float(np.hypot(p[0] - b["moon"]["cx"], p[1] - b["moon"]["cy"]))


def _linked_maps(runs: dict, run_ref: dict, order: list, ref_run, within: dict, min_cc: float,
                 moon_speed: float | None = None):
    def link(ka, kb):
        """A link between two runs' reference frames, checked against the Moon: it moves against the Sun
        only at the Moon's speed, so the link must carry run a's Moon to within that motion of run b's.
        On a tracking mount the frames barely move and ECC finds the link from no shift. On a fixed
        tripod (#317) the Sun crosses the frame by tens of pixels between runs, and between runs that
        share only the smooth outer corona ECC can settle on the wrong shift; it then starts again from
        the shift the Moon's two places give."""
        a, b = run_ref[ka], run_ref[kb]
        res = _link_fit(a, b)
        miss = _moon_miss(res, a, b)
        tol = (moon_speed or 0.5) * abs(b["t"] - a["t"]) + LINK_MOON_SLACK_PX
        if miss is None or miss <= tol:
            return res
        init = np.array([[1, 0, b["moon"]["cx"] - a["moon"]["cx"]], [0, 1, b["moon"]["cy"] - a["moon"]["cy"]],
                         [0, 0, 1]], np.float64)
        alt = _link_fit(a, b, init)
        miss2 = _moon_miss(alt, a, b)
        if miss2 is not None and miss2 <= tol:
            alt["method"] += " (started from the Moon's place)"
            return alt
        return {**res, "cc": float("nan"), "method": f"failed: misses the Moon by {miss:.0f} px"}

    maps, method, cc_of = {}, {}, {}
    g, link_info = chain_runs(order, ref_run, link)
    for k, fs in runs.items():
        for f in fs:
            w, cc = within[f["id"]]
            maps[f["id"]] = w @ g[k]
            ok_link = np.isfinite(link_info[k]["cc"]) and link_info[k]["cc"] >= min_cc
            method[f["id"]] = "ecc" if (np.isfinite(cc) and cc >= min_cc and ok_link) else "pending"
            cc_of[f["id"]] = cc
    return maps, method, cc_of, link_info


def _tracks(ids, byid: dict, maps: dict):
    ts, px, py, th = [], [], [], []
    for i in ids:
        f = byid[i]
        if not f["moon"]["ok"]:
            continue
        gm = np.linalg.inv(maps[i]) @ np.array([f["moon"]["cx"], f["moon"]["cy"], 1.0])
        ts.append(f["t"]); px.append(gm[0]); py.append(gm[1]); th.append(rotation_deg(maps[i]))
    return [np.array(v, float) for v in (ts, px, py, th)]


def _check_against_moon(frames: list[dict], maps: dict, method: dict, track: tuple, moon_tol: float) -> dict:
    cx, cy, ct, t_mid = track
    resid = {}
    for f in frames:
        i = f["id"]
        if not f["moon"]["ok"]:
            if method[i] == "pending":
                method[i] = "unaligned"
            continue
        dt = f["t"] - t_mid
        p = np.array([cx[0] + cx[1] * dt, cy[0] + cy[1] * dt])
        c = np.array([f["moon"]["cx"], f["moon"]["cy"]])
        pred = maps[i] @ np.array([p[0], p[1], 1.0])
        resid[i] = float(np.hypot(*(pred[:2] - c)))
        if method[i] != "ecc" or resid[i] > moon_tol:
            maps[i] = _moon_based(ct[0] + ct[1] * dt, p, c)
            method[i] = "moon"
    return resid


# Outside the aligned frames' span, the drift is carried on along a straight line fitted to the
# aligned frames within this many seconds of that end (at least DRIFT_EDGE_MIN of them).
DRIFT_EDGE_S = 20.0
DRIFT_EDGE_MIN = 3


def _edge_line(ts: np.ndarray, xy: np.ndarray, end: int):
    """A robust straight line through the aligned frames' shifts near one end of their span (end 0:
    first, -1: last). None when too few frames there to fit a drift."""
    t_end = ts[end]
    near = np.abs(ts - t_end) <= DRIFT_EDGE_S
    if near.sum() < DRIFT_EDGE_MIN:
        k = min(DRIFT_EDGE_MIN, len(ts))
        near = np.zeros(len(ts), bool)
        near[:k] = end == 0
        near[len(ts) - k:] |= end == -1
    if near.sum() < 2 or np.ptp(ts[near]) <= 0:
        return None
    coef, t0, _ = _robust_drift(ts[near], xy[near], tol=1.0)
    return coef, t0


def _drift_map(placed: list, byid: dict, maps: dict, turn=None, centre=(0.0, 0.0)):
    """The map of a frame taken at time t, from the aligned frames: interpolated in time between them,
    and outside their span carried on along the mount's drift near that end (#468). Rotation is held
    outside the span; with turn (degrees at a time t: the field's steady rotation) it is that instead.
    What drifts is the place of `centre`, the picture's middle, so that a turn doesn't count as a shift."""
    ts_p = np.array([byid[i]["t"] for i in placed])
    o = np.argsort(ts_p)
    ts_p = ts_p[o]
    mid = np.array([centre[0], centre[1], 1.0])
    tx_p, ty_p = np.array([(maps[placed[j]] @ mid)[:2] for j in o]).T
    th_p = np.array([rotation_deg(maps[placed[j]]) for j in o])
    xy = np.stack([tx_p, ty_p], -1)
    lines = {0: _edge_line(ts_p, xy, 0), -1: _edge_line(ts_p, xy, -1)}

    def shift(t):
        end = 0 if t < ts_p[0] else -1 if t > ts_p[-1] else None
        if end is None or lines[end] is None:
            return float(np.interp(t, ts_p, tx_p)), float(np.interp(t, ts_p, ty_p))
        (cx, cy), t0 = lines[end]
        # Carry on from the end frame's own place, at the fitted rate.
        dt = t - ts_p[end]
        return float(tx_p[end] + cx[0] * dt), float(ty_p[end] + cy[0] * dt)

    def interp_map(t):
        th = math.radians(float(np.interp(t, ts_p, th_p)) if turn is None else turn(t))
        x, y = shift(t)
        x -= math.cos(th) * mid[0] - math.sin(th) * mid[1]
        y -= math.sin(th) * mid[0] + math.cos(th) * mid[1]
        return np.array([[math.cos(th), -math.sin(th), x], [math.sin(th), math.cos(th), y], [0, 0, 1]])

    return interp_map


def _run_by_time(k, r: dict, order: list, run_ref: dict, method: dict, maps: dict, interp_map, steady: bool = False):
    """A run with no aligned reference: placed by the drift in time, then refined against the nearest
    aligned exposure (steady: its shift only, the field's rotation being known). Returns (map, how, info or None)."""
    m_ref, how = interp_map(r["t"]), "time"
    aligned_runs = [j for j in order if j != k and method[run_ref[j]["id"]] in ("ecc", "moon", "moon+run")]
    if not aligned_runs:
        return m_ref, how, None
    j = min(aligned_runs, key=lambda j: abs(math.log(run_ref[j]["t_eff"] / r["t_eff"])))
    mj = maps[run_ref[j]["id"]]
    res = align_pair(run_ref[j]["reg"], r["reg"], init=m_ref @ np.linalg.inv(mj), keep_turn=steady)
    cand = res["m"] @ mj
    moved = _apart(cand, m_ref, _middle_of(r) if steady else (0.0, 0.0))
    if np.isfinite(res["cc"]) and res["cc"] >= 0.3 and moved < 6.0:
        m_ref, how = cand, "time+ecc"
    info = {"refined_against": str(j), "cc": (float(res["cc"]) if np.isfinite(res["cc"]) else None), "moved_px": moved,
            "accepted": how == "time+ecc"}
    return m_ref, how, info


def _middle_of(f: dict) -> tuple[float, float]:
    """The middle of a frame's picture on the work grid; the corner when it has none."""
    if f.get("reg") is None:
        return 0.0, 0.0
    h, w = f["reg"][0].shape[:2]
    return w / 2.0, h / 2.0


def _apart(a: np.ndarray, b: np.ndarray, at) -> float:
    """How far apart two maps put the point `at` (px)."""
    p = np.array([at[0], at[1], 1.0])
    return float(np.hypot(*((a @ p) - (b @ p))[:2]))


def _within_steady(r: dict, f: dict, interp_map, res: tuple) -> tuple:
    """A frame's alignment to its run's reference with the turn the field really made between the two, and only
    the shift fitted. Saturated long exposures share too little sharp detail to fit a turn: theirs jumped by up
    to 0.2 deg from frame to frame, several pixels in the outer corona, while a mount turns by thousandths
    (#1072). Returns (map, correlation), res when the pictures aren't at hand."""
    if r.get("reg") is None or f.get("reg") is None:
        return res
    got = align_pair(r["reg"], f["reg"], init=interp_map(f["t"]) @ np.linalg.inv(interp_map(r["t"])), keep_turn=True)
    return got["m"], got["cc"]


def _place_the_rest(ctx: dict, maps: dict, method: dict, min_cc: float, tol: float = 3.0) -> dict:
    """Frames with no usable Moon (e.g. overexposed even inside the Moon by scattered skylight): place
    them by the mount's drift, interpolated in time from the aligned frames, then try to refine each such
    run against the nearest aligned exposure."""
    runs, run_ref, order, within, byid = ctx["runs"], ctx["run_ref"], ctx["order"], ctx["within"], ctx["byid"]
    placed = [i for i, m_ in method.items() if m_ in ("ecc", "moon", "moon+run")]
    time_info = {}
    if not (placed and {"unaligned", "pending"} & set(method.values())):
        return time_info
    rot = ctx.get("rot_track")                 # the field's steady rotation: degrees at t_mid, degrees a second, t_mid
    turn = None if rot is None else (lambda t: rot[0] + rot[1] * (t - rot[2]))
    mid = _middle_of(next(iter(byid.values()))) if turn else (0.0, 0.0)
    interp_map = _drift_map(placed, byid, maps, turn, mid)
    rejected: list = []
    for k, fs in runs.items():
        todo = [f for f in fs if method[f["id"]] in ("unaligned", "pending")]
        if not todo:
            continue
        r = run_ref[k]
        if method[r["id"]] in ("ecc", "moon", "moon+run"):
            m_ref, how = maps[r["id"]], "within-run"
        else:
            m_ref, how, info = _run_by_time(k, r, order, run_ref, method, maps, interp_map, turn is not None)
            if info is not None:
                time_info[str(k)] = info
        for f in todo:
            res = within[f["id"]]
            if turn is not None and f is not r:
                res = _within_steady(r, f, interp_map, res)
            maps[f["id"]], off = (m_ref, False) if f is r else _place_in_run(r, f, m_ref, res, interp_map, min_cc, tol, mid)
            if off:
                rejected.append(f["id"])
            method[f["id"]] = how if how != "within-run" else "moon+within"
    ctx["within_rejected"] = rejected
    return time_info


def _place_in_run(r: dict, f: dict, m_ref: np.ndarray, res: tuple, interp_map, min_cc: float, tol: float,
                  mid) -> tuple[np.ndarray, bool]:
    """Where a frame is, from its alignment to its run's reference (res: map, correlation): by that alignment;
    by the mount's drift from the reference when the alignment is implausible (the second value is then True);
    by the drift alone when the two pictures don't match."""
    w, cc = res
    if not (np.isfinite(cc) and cc >= min_cc):
        return interp_map(f["t"]), False
    if _within_plausible(w, m_ref, interp_map, r["t"], f["t"], tol, mid):
        return w @ m_ref, False
    return _drift_from(m_ref, interp_map, r["t"], f["t"]), True


# Field rotation over the seconds of one run is a small fraction of a degree.
WITHIN_ROT_MAX_DEG = 0.2


def _within_plausible(w: np.ndarray, m_ref: np.ndarray, interp_map, t_ref: float, t: float, tol: float,
                      mid=(0.0, 0.0)) -> bool:
    """Whether a within-run alignment (reference frame to this frame) agrees with the mount's drift
    between the two frames' times: its rotation under WITHIN_ROT_MAX_DEG, and the place it gives
    within tol px (at the picture's middle, mid) of the reference's place moved by that drift. ECC between saturated frames with
    faint structure can pass its correlation threshold with a wrong rotation and shift."""
    if abs(rotation_deg(w)) > WITHIN_ROT_MAX_DEG:
        return False
    cand = w @ m_ref
    exp = _drift_from(m_ref, interp_map, t_ref, t)
    return _apart(cand, exp, mid) <= tol


def _drift_from(m_ref: np.ndarray, interp_map, t_ref: float, t: float) -> np.ndarray:
    """The reference frame's place moved, and turned, by the mount's drift from t_ref to t."""
    return interp_map(t) @ np.linalg.inv(interp_map(t_ref)) @ m_ref


def _robust_drift(ts: np.ndarray, vals: np.ndarray, tol: float):
    """Straight lines in time through a run's placements (one column per parameter), refitted
    without the points off them by more than tol. Returns (coefficients, inlier mask)."""
    keep = np.ones(len(ts), bool)
    t0 = ts.mean()
    for _ in range(3):
        coef = [np.polyfit(ts[keep] - t0, vals[keep, d], 1) for d in range(vals.shape[1])]
        pred = np.stack([np.polyval(c, ts - t0) for c in coef], -1)
        off = np.hypot(*(vals[:, :2] - pred[:, :2]).T)
        new = off <= tol
        if new.sum() < 3 or (new == keep).all():
            break
        keep = new
    return coef, t0, keep


def _run_outliers(frames: list[dict], maps: dict, method: dict, byid: dict, tol: float) -> dict:
    """Frames of a run placed by their Moon fit, but far off the steady drift of the run's other frames:
    such a fit has found something other than the limb (a short arc of chromosphere fits a circle of
    the wrong size or place). The pointing changes smoothly over a run, so place them from the drift
    of the others (method "moon+run"). Needs at least three agreeing frames. Returns {run: [ids]}."""
    runs: dict = {}
    for f in frames:
        if method.get(f["id"]) == "moon":
            runs.setdefault(f["run"], []).append(f["id"])
    out = {}
    for k, ids in runs.items():
        if len(ids) < 4:
            continue
        ts = np.array([byid[i]["t"] for i in ids], float)
        vals = np.array([[maps[i][0, 2], maps[i][1, 2], rotation_deg(maps[i])] for i in ids], float)
        coef, t0, keep = _robust_drift(ts, vals, tol)
        if keep.sum() < 3 or keep.all():
            continue
        for i, t, k_ in zip(ids, ts, keep, strict=True):
            if k_:
                continue
            tx, ty, th = (float(np.polyval(c, t - t0)) for c in coef)
            r = math.radians(th)
            maps[i] = np.array([[math.cos(r), -math.sin(r), tx], [math.sin(r), math.cos(r), ty], [0, 0, 1]])
            method[i] = "moon+run"
            out.setdefault(str(k), []).append(i)
    return out


def _run_spread(frames: list[dict], maps: dict, method: dict, byid: dict, stat=np.median) -> dict:
    """For runs placed by the Moon: how far apart their frames put a point at the reference's centre,
    after taking out the steady drift within the run (median px by default; np.max for the worst
    frame). A large spread means the Moon fits of that run disagree with each other."""
    out = {}
    runs: dict = {}
    for f in frames:
        if method.get(f["id"]) == "moon":
            runs.setdefault(f["run"], []).append(f["id"])
    for k, ids in runs.items():
        if len(ids) < 3:
            continue
        ts = np.array([byid[i]["t"] for i in ids], float)
        pos = np.array([[maps[i][0, 2], maps[i][1, 2]] for i in ids], float)
        res = []
        for d in range(2):
            coef = np.polyfit(ts - ts.mean(), pos[:, d], 1)
            res.append(pos[:, d] - np.polyval(coef, ts - ts.mean()))
        out[str(k)] = float(stat(np.hypot(*res)))
    return out


# ---- the Moon's direction from the detail next to the limb (#914). The track's speed comes from the ephemeris,
# but its direction, fitted from the few frames ECC aligns well, can be tens of degrees off when those span
# little of totality; every run placed by the Moon then drifts off the Sun. Prominences and the inner corona's
# fine structure stand still on the Sun, so in the right direction they agree between all runs.
LIMB_R = 400.0               # px: views are shrunk to this Moon radius at most, for speed
LIMB_MIN_R = 100.0           # px: with a smaller Moon the limb shows too little detail to try
LIMB_REACH = 1.12            # detail is compared out to this many lunar radii
LIMB_MIN_SCORE = 0.10        # the mean correlation the best direction must reach
LIMB_MIN_LEAD = 1.4          # and how far above the typical direction it must stand, against the best rival
LIMB_RIVAL_DEG = 25.0        # directions further than this from the best count as rivals


def limb_view(lum: np.ndarray, bad: np.ndarray, moon: tuple, t: float) -> dict | None:
    """One frame's detail just outside its Moon, on a patch centred on it: brightness over its own smooth
    surroundings, less 1, and where that can be trusted. lum, bad and moon (cx, cy, r) share one grid."""
    cx, cy, r = moon
    if r < LIMB_MIN_R:
        return None
    h, w = lum.shape
    half = int(math.ceil(r * (LIMB_REACH + 0.12)))
    m = np.array([[1, 0, cx - half], [0, 1, cy - half]], np.float32)
    n = 2 * half + 1
    flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    a = cv2.warpAffine(lum.astype(np.float32), m, (n, n), flags=flags, borderValue=0)
    b = cv2.warpAffine(bad.astype(np.float32), m, (n, n), flags=flags, borderValue=1)
    scale = min(1.0, LIMB_R / r)
    if scale < 1:
        k = int(round(n * scale))
        a, b = (cv2.resize(x, (k, k), interpolation=cv2.INTER_AREA) for x in (a, b))
        scale = k / n
    c = (a.shape[0] - 1) / 2
    yy, xx = np.ogrid[: a.shape[0], : a.shape[1]]
    ok = ((b < 0.01) & (np.hypot(xx - c, yy - c) > r * scale * 1.012 + 2)).astype(np.float32)

    def smooth(sigma):
        return cv2.GaussianBlur(a * ok, (0, 0), sigma) / np.maximum(cv2.GaussianBlur(ok, (0, 0), sigma), 1e-3)
    s1 = max(0.003 * r * scale, 1.0)
    q = smooth(s1) / np.maximum(smooth(5 * s1), 1e-6) - 1
    good = (ok > 0) & (cv2.GaussianBlur(ok, (0, 0), s1) > 0.98)
    if not good.any():                                  # saturated or masked all round: nothing to see
        return None
    # Next to the mask of the Moon the surroundings are one-sided, and the corona's steep fall leaves a ring
    # there that moves with the Moon, not the Sun: take each distance's median off
    ring = np.minimum(np.hypot(xx - c, yy - c).astype(np.int64), a.shape[0] - 1)
    order = np.flatnonzero(good)
    order = order[np.argsort(ring.ravel()[order], kind="stable")]
    rs, at = np.unique(ring.ravel()[order], return_index=True)
    for i, part in zip(rs, np.split(order, at[1:]), strict=True):
        if i <= r * scale * (LIMB_REACH + 0.1):
            q.ravel()[part] -= np.median(q.ravel()[part])
    return {"img": np.clip(q, -0.5, 2).astype(np.float32), "mask": good.astype(np.float32), "r": r * scale,
            "scale": scale, "t": float(t)}


@functools.lru_cache(maxsize=1)
def _limb_details(file: str) -> dict:
    """What _agreement needs of limb_direction's views, which a worker process reads once."""
    with np.load(file) as z:
        d = {k: z[k] for k in z.files}
    r, half = float(d["r"]), int(d["r"] * LIMB_REACH) + 2
    yy, xx = np.mgrid[-half:half + 1, -half:half + 1]
    rr = np.hypot(xx, yy)
    return {**d, "half": half, "ring": (rr > r) & (rr < r * LIMB_REACH), "speed": float(d["speed"])}


def _limb_detail(d: dict, i: int, deg: float, rot: float) -> tuple[np.ndarray, np.ndarray]:
    """Run i's detail round the reference's Moon if the Moon moves towards `deg` and the field turns by `rot`
    (deg/s): the picture there, and where it can be trusted."""
    img, dt, half, n = d[f"img{i}"], d["t"][i], d["half"], 2 * d["half"] + 1
    th, ph = math.radians(rot * dt), math.radians(deg)
    vx, vy = d["speed"] * math.cos(ph) * dt + half, d["speed"] * math.sin(ph) * dt + half
    c, s = math.cos(th), math.sin(th)
    o = (img.shape[0] - 1) / 2
    m = np.array([[c, -s, o - c * vx + s * vy], [s, c, o - s * vx - c * vy]], np.float32)
    a, b = (cv2.warpAffine(x, m, (n, n), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
            for x in (img, d[f"mask{i}"].astype(np.float32)))
    return a[d["ring"]], b[d["ring"]] > 0.99


def _agreement(args) -> list[tuple[float, float]]:
    """How well the detail next to the limb agrees (its correlation) for some pairs of runs, times how far apart
    in time they are, and that time: far apart, a wrong direction shows most. args: the views' file, the Moon's
    direction and the field's rotation to try, the pairs. Pairs that hardly show the same part are left out."""
    file, deg, rot, pairs = args
    d = _limb_details(file)
    got = {i: _limb_detail(d, i, deg, rot) for i in sorted({i for p in pairs for i in p})}
    out = []
    for i, j in pairs:
        (a, ma), (b, mb) = got[i], got[j]
        both = ma & mb
        if both.sum() < 0.02 * both.size:
            continue
        x, y = a[both], b[both]
        x, y = x - x.mean(), y - y.mean()
        g = abs(d["at"][i] - d["at"][j])
        out.append((g * float(x @ y) / math.sqrt(float(x @ x) * float(y @ y) + 1e-12), g))
    return out


def _mean_agreement(parts) -> float:
    """The pairs' agreement (_agreement), added up in their order."""
    num = den = 0.0
    for part in parts:
        for agreed, apart in part:
            num += agreed
            den += apart
    return num / den if den else 0.0


def limb_direction(views: list, speed: float, rot0: float = 0.0, run_map=map, at_once: int = 1) -> dict | None:
    """The direction of the Moon's motion over the Sun, and the field's rotation, for which the detail next to
    the limb agrees best between all pairs of `views` (limb_view, one per run). speed: px/s on the views'
    original grid. rot0: the rotation rate (deg/s) to start from. run_map: a worker pool's map, and at_once
    how many workers it has. Returns angle_deg (x right, y down), rot_deg_s and the scores; None when no
    direction stands out."""
    views = [v for v in views if v is not None and v["mask"].any()]
    if len(views) < 3 or not speed or speed <= 0:
        return None
    t0 = float(np.mean([v["t"] for v in views]))
    span = max(v["t"] for v in views) - min(v["t"] for v in views)
    sp = speed * float(np.median([v["scale"] for v in views]))
    if sp * span < 6:                                    # the Moon hardly moved: every direction looks alike
        return None
    with tempfile.TemporaryDirectory(prefix="eclipseproc_limb_") as td:
        file = str(Path(td) / "views.npz")               # each worker reads it once, instead of with every direction
        np.savez(file, r=np.median([v["r"] for v in views]), speed=sp, at=[v["t"] for v in views],
                 t=[v["t"] - t0 for v in views], **{f"img{i}": v["img"] for i, v in enumerate(views)},
                 **{f"mask{i}": v["mask"] > 0 for i, v in enumerate(views)})
        coarse, sc, best, rot, top = _search_direction(file, len(views), rot0, run_map, at_once)
    away = np.abs((coarse - best + 180) % 360 - 180) > LIMB_RIVAL_DEG
    rival, typical = float(sc[away].max()), float(np.median(sc))
    out = {"angle_deg": (best + 180) % 360 - 180, "rot_deg_s": rot, "t0": t0, "score": top, "rival": rival, "typical": typical,
           "runs": len(views)}
    out["clear"] = bool(top >= LIMB_MIN_SCORE and top - typical >= LIMB_MIN_LEAD * max(rival - typical, 0.0))
    return out


def _search_direction(file: str, n_views: int, rot0: float, run_map, at_once: int) -> tuple:
    """The search in limb_direction: (the coarse directions, their scores, the best direction, its rotation, its score)."""
    pairs = [(i, j) for i in range(n_views) for j in range(i)]
    k = min(at_once, len(pairs))
    shares = [pairs[len(pairs) * i // k:len(pairs) * (i + 1) // k] for i in range(k)]
    coarse = np.arange(0.0, 360.0, 4.0)
    sc = np.array([_mean_agreement([got]) for got in run_map(_agreement, [(file, d, rot0, pairs) for d in coarse])])

    def score(deg, rot):                                 # one direction at a time: its pairs are shared out
        return _mean_agreement(run_map(_agreement, [(file, deg, rot, some) for some in shares]))
    # The direction and the field's rotation trade off against each other, so both are refined together: steps of
    # 4 degrees and of 1 mdeg/s
    best = float(coarse[int(sc.argmax())])
    fit = minimize(lambda p: -score(best + 4 * p[0], rot0 + 1e-3 * p[1]), [0.0, 0.0], method="Nelder-Mead",
                   options={"initial_simplex": [[-0.7, -0.6], [0.9, 0.0], [0.0, 0.9]], "xatol": 0.02, "fatol": 1e-5,
                            "maxfev": 120})
    return coarse, sc, best + 4 * float(fit.x[0]), rot0 + 1e-3 * float(fit.x[1]), -float(fit.fun)


def _usable_limb(limb, moon_speed, r0: dict):
    """The limb's direction (limb_direction) when it can set the Moon's track: clear, with the
    ephemeris speed known and the reference frame's Moon fitted; else None."""
    return limb if limb and limb.get("clear") and moon_speed and r0["moon"]["ok"] else None


def _trusted(method: dict) -> list:
    """The frames aligned by image correlation (ECC), which the Moon's track is fitted from."""
    return [i for i, m in method.items() if m == "ecc"]


def _method_counts(method: dict) -> dict:
    """How many frames each alignment method placed."""
    return {m: sum(v == m for v in method.values()) for m in set(method.values())}


def _str_keys(d: dict) -> dict:
    """The dict with its keys as strings (JSON)."""
    return {str(k): v for k, v in d.items()}


def _limb_track(limb: dict, r0: dict, moon_speed: float, t_mid: float, fit_x, fit_y, say) -> tuple:
    """The Moon's track from the direction of the detail next to its limb (limb_direction) and the
    ephemeris speed, through the reference frame's own Moon so the reference stays where it is.
    Returns (cx, cy): position at t_mid and velocity, per axis."""
    turned = limb["rot_deg_s"] * (r0["t"] - limb.get("t0", r0["t"]))      # onto the reference frame's grid
    ang = math.radians(limb["angle_deg"] + turned)
    vel = moon_speed * np.array([math.cos(ang), math.sin(ang)])
    at_mid = np.array([r0["moon"]["cx"], r0["moon"]["cy"]]) + vel * (t_mid - r0["t"])
    was = math.degrees(math.atan2(fit_y[1], fit_x[1]))
    how = (f"the detail next to the limb in {limb['runs']} runs: {limb['angle_deg']:.1f} deg on the picture (agreement "
           f"{limb['score']:.2f}, next best {limb['rival']:.2f})" if "runs" in limb else
           f"{limb['phases']} partial phases, which show the camera's angle on the sky, and the ephemeris: "
           f"{limb['angle_deg']:.1f} deg on the picture (the phases agree to {limb['rms_deg']:.2f} deg)")
    say(f"the Moon's direction from {how}; the aligned frames alone gave {was:.1f} deg")
    return np.array([at_mid[0], vel[0]]), np.array([at_mid[1], vel[1]])


def _moon_run_report(frames, maps, method, byid, outliers) -> dict:
    """How far the Moon's position spreads within each run, for the report."""
    return {"moon_run_spread_px": _run_spread(frames, maps, method, byid),
            "moon_run_max_offset_px": _run_spread(frames, maps, method, byid, stat=np.max),
            "moon_run_outliers": outliers}


def _track_report(limb: dict | None, check: dict | None, moon_speed: float | None, speed_fit: float, cx, cy, ct, residuals, resid: dict) -> dict:
    """The Moon's track for solve's report. residuals: the trusted frames' distance from it, x then y; resid: every frame's."""
    return {"moon_velocity_px_s": [float(cx[1]), float(cy[1])],
            "moon_speed_fitted_px_s": speed_fit, "moon_speed_ephemeris_px_s": moon_speed or None,
            "moon_direction_from_limb": limb if limb and "runs" in limb else None,
            "moon_direction_from_phases": limb if limb and "runs" not in limb else None,
            "moon_direction_check": check,
            "moon_track_rms_px": float(np.sqrt(np.mean(residuals ** 2))),
            "rotation_rate_deg_s": float(ct[1]), "rotation_at_mid_deg": float(ct[0]),
            "residual_px_median": float(np.median(list(resid.values()))) if resid else None}


def solve(frames: list[dict], min_cc: float = 0.5, moon_tol: float = 1.5, log=None,
          moon_speed: float | None = None, limb: dict | None = None) -> dict:
    """Align all totality frames to one Sun-fixed reference (work-grid coords).

    frames: dicts with keys id, run, t (s), t_eff, reg (img, mask), moon
            ({ok, cx, cy, r}). Returns {"maps": {id: 3x3 ref->frame},
            "method": {id: str}, "moon_track": (p0, v, t_mid), "rot_track":
            (theta0, rate), "ref": id, "report": {...}}. moon_speed (px/s on the
            work grid), when known, sets the speed of the Moon's track (_track). limb
    (limb_direction, or composite.moon_direction), when clear, sets its direction and the field's rotation:
    every frame whose Moon is fitted is then placed by that track.
    """
    say = log or (lambda *_: None)
    runs, run_ref, order, ref_run = _group_runs(frames)
    ref_id = run_ref[ref_run]["id"]
    # 1) within runs, 2) runs linked to exposure neighbours
    within = _within_runs(runs, run_ref)
    maps, method, cc_of, link_info = _linked_maps(runs, run_ref, order, ref_run, within, min_cc, moon_speed)

    # 3) Moon and rotation tracks from trusted frames
    byid = {f["id"]: f for f in frames}
    ts, px, py, th = _tracks(_trusted(method), byid, maps)
    limb = _usable_limb(limb, moon_speed, run_ref[ref_run])
    check = limb.get("check") if limb else None              # what hdr.choose_direction compared
    limb = {k: v for k, v in limb.items() if k != "check"} if limb else None
    if len(ts) < 4 and limb:
        ts, px, py, th = _tracks([f["id"] for f in frames], byid, maps)      # for the report only
    if len(ts) < 4:
        say("too few well-aligned frames to fit the Moon's track; using direct alignment only")
        return {"maps": maps, "method": method, "ref": ref_id, "moon_track": None, "rot_track": None,
                "report": {"link_info": link_info, "trusted": len(ts)}}
    t_mid = float(np.median(ts))
    fit_x, _ = _robust_line(ts - t_mid, px)
    fit_y, _ = _robust_line(ts - t_mid, py)
    speed_fit = float(np.hypot(fit_x[1], fit_y[1]))
    cx, cy, rx, ry = _track(ts - t_mid, px, py, moon_speed)
    if limb:
        cx, cy = _limb_track(limb, run_ref[ref_run], moon_speed, t_mid, fit_x, fit_y, say)
        rx, ry = px - (cx[0] + cx[1] * (ts - t_mid)), py - (cy[0] + cy[1] * (ts - t_mid))
    elif moon_speed and speed_fit > 0:
        say(f"the Moon's track: fitted speed {speed_fit:.4f} px/s, ephemeris {moon_speed:.4f} px/s "
            f"({(speed_fit / moon_speed - 1) * 100:+.0f}%); using the ephemeris")
    ct, _ = _robust_line(ts - t_mid, th)
    if limb:
        ct = np.array([limb["rot_deg_s"] * (t_mid - run_ref[ref_run]["t"]), limb["rot_deg_s"]])

    # 4) check every frame against the Moon's predicted position
    # with the limb's direction the Moon places a frame better than ECC does
    resid = _check_against_moon(frames, maps, method, (cx, cy, ct, t_mid), 0.0 if limb else moon_tol)
    outliers = _run_outliers(frames, maps, method, byid, 2 * moon_tol)
    # 5) frames with no usable Moon
    ctx = {"runs": runs, "run_ref": run_ref, "order": order, "within": within, "byid": byid,
           "rot_track": (float(ct[0]), float(ct[1]), t_mid)}
    time_info = _place_the_rest(ctx, maps, method, min_cc, tol=2 * moon_tol)
    rep = {"ref_run": str(ref_run), "ref_frame": ref_id,
           "methods": _method_counts(method),
           "time_placed_runs": time_info,
           "within_run_rejected": ctx.get("within_rejected", []),
           **_track_report(limb, check, moon_speed, speed_fit, cx, cy, ct, np.r_[rx, ry], resid),
           "trusted_span_s": [float(ts.min()), float(ts.max())],
           **_moon_run_report(frames, maps, method, byid, outliers),
           "link_info": _str_keys(link_info)}
    return {"maps": maps, "method": method, "ref": ref_id, "moon_track": (cx.tolist(), cy.tolist(), t_mid),
            "rot_track": ct.tolist(), "moon_resid": resid, "cc": cc_of, "report": rep}
