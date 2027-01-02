"""How far the corona itself drifts from run to run when the Moon places the exposure runs along a given track (#1750).

The track's speed comes from the ephemeris; its direction comes from the partial phases or from the detail next to the
limb. Either can be wrong: the camera may have been turned after the partial phases, and the limb's detail can agree best
in a direction a few degrees off. The corona's fine structure stands still on the Sun, so with the right direction it stays
where it is through totality. Patches of it round the Sun are looked up from one run in another under each of the
directions, and the drift left over is fitted as a steady shift and turn.

Used by the HDR stage when the two sources disagree (hdr.choose_direction).
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from .align import LIMB_REACH

R_MAX = 500.0                # px: the frames are shrunk to this Moon radius at most, for speed
R_MIN = 100.0                # px: with a smaller Moon the corona shows too little detail to try
REACH = 1.5                  # lunar radii: how far out the corona is kept
RADII = (1.20, 1.27, 1.34, 1.41)     # where the patches' middles are, in lunar radii
STEP_DEG = 10                # and one every so many degrees round the Sun
PATCH = 0.069                # half a patch's side, in lunar radii
SEARCH = 0.016               # how far a patch is looked for from where the track puts it, in lunar radii
FINE, COARSE = 0.003, 0.0176  # the detail compared is between these two scales (sigma, in lunar radii)
MIN_CC = 0.4                 # a patch found with less correlation than this doesn't count
MIN_MATCHES = 40             # so many patches must be found,
MIN_SECTORS = 8              # in so many of the 18 sectors of 20 degrees round the Sun
MIN_APART = 0.25             # runs compared are at least this part of the whole span apart in time


def _cut(r: float) -> tuple[int, int, float]:
    """(half the side of a frame's cut-out, its side once shrunk, the scale) for a Moon of radius r."""
    half = int(math.ceil(r * (REACH + 0.1)))
    n = 2 * half + 1
    k = n if r <= R_MAX else int(round(n * R_MAX / r))
    return half, k, k / n


def frame_view(lum: np.ndarray, bad: np.ndarray, moon: tuple, t: float) -> dict:
    """One frame cut out round its Moon and shrunk: its brightness and where that can be trusted. Nothing nearer the Moon than
    the limb's search looked (align.LIMB_REACH) counts: what misled it there can't mislead this too. lum, bad and moon
    (cx, cy, r) share one grid."""
    cx, cy, r = moon
    half, k, scale = _cut(r)
    n = 2 * half + 1
    m = np.array([[1, 0, cx - half], [0, 1, cy - half]], np.float32)
    flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    a = cv2.warpAffine(lum.astype(np.float32), m, (n, n), flags=flags, borderValue=0)
    b = cv2.warpAffine(bad.astype(np.float32), m, (n, n), flags=flags, borderValue=1)
    if k < n:
        a, b = (cv2.resize(x, (k, k), interpolation=cv2.INTER_AREA) for x in (a, b))
    c = (a.shape[0] - 1) / 2
    yy, xx = np.ogrid[: a.shape[0], : a.shape[1]]
    ok = (b < 0.01) & (np.hypot(xx - c, yy - c) > r * scale * LIMB_REACH + 2)
    return {"img": np.where(ok, a, 0), "ok": ok.astype(np.float32), "t": float(t)}


def grid_map(track: dict, speed: float, t: float, t0: float, size: int, half: int) -> np.ndarray:
    """The Sun's grid (the Moon's place at t0 in its middle) -> a frame's cut-out at time t, if the Moon moves by `track`
    (angle_deg at its own t0, rot_deg_s) at `speed`, px/s at the cut-outs' scale."""
    dt, rot = t - t0, track["rot_deg_s"]
    ph = math.radians(track["angle_deg"] + rot * (t0 - track.get("t0", t0)))
    th = math.radians(rot * dt)
    vx, vy = speed * math.cos(ph) * dt + half, speed * math.sin(ph) * dt + half
    c, s, o = math.cos(th), math.sin(th), (size - 1) / 2
    return np.array([[c, -s, o - c * vx + s * vy], [s, c, o - s * vx - c * vy]])


def place_run(views: list[dict], track: dict, speed: float, t0: float, r: float) -> dict:
    """One run's frames (frame_view) on the Sun's grid by `track`, averaged where all of them show the corona. speed (px/s)
    and r, the Moon's radius, are on the frames' own grid, as in frame_view."""
    scale = _cut(r)[2]
    half = int(r * scale * REACH) + 2
    n = 2 * half + 1
    total, every = np.zeros((n, n), np.float32), np.ones((n, n), bool)
    for v in views:
        m = grid_map(track, speed * scale, v["t"], t0, v["img"].shape[0], half)
        flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
        total += cv2.warpAffine(v["img"], m, (n, n), flags=flags)
        every &= cv2.warpAffine(v["ok"], m, (n, n), flags=flags) > 0.99
    return {"img": np.where(every, total / len(views), 0).astype(np.float32), "ok": every,
            "t": float(np.mean([v["t"] for v in views]))}


def _inside(both: np.ndarray, r: float) -> np.ndarray:
    """Where the detail (_detail) is the corona's: away from the mask's edge. Along it the corona's fall leaves a trace in
    both runs, at the same place because their mask is the same, and that reads as a corona that didn't drift."""
    k = 2 * int(math.ceil(2 * COARSE * r)) + 1
    return cv2.erode(both.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)), borderValue=0) > 0


def _detail(img: np.ndarray, both: np.ndarray, ring: np.ndarray, r: float) -> np.ndarray:
    """The corona's detail between FINE and COARSE, where both runs show it: brightness over its fall with the distance
    from the Sun, less 1, band-passed by normalised convolution with the two runs' one mask."""
    at = ring[both]
    n = np.bincount(at, minlength=int(ring.max()) + 1)
    fall = np.bincount(at, img[both], n.size) / np.maximum(n, 1)
    fall = np.where((n > 0) & (fall > 0), fall, np.inf)
    x = np.where(both, np.clip(img / fall[ring] - 1, -0.5, 2), 0).astype(np.float32)
    w = both.astype(np.float32)

    def smooth(sigma):
        return cv2.GaussianBlur(x, (0, 0), sigma) / np.maximum(cv2.GaussianBlur(w, (0, 0), sigma), 1e-3)
    return smooth(FINE * r) - smooth(COARSE * r)


def _agreement(wide: np.ndarray, ok_wide: np.ndarray, one: np.ndarray, ok_one: np.ndarray) -> np.ndarray:
    """The correlation of a patch with every place in a wider one, over the pixels that count in both (1 in ok_wide and
    ok_one, and the pictures 0 elsewhere). Leaving out the masks would favour the place where the two coincide."""
    def slide(a, b):
        return cv2.matchTemplate(a, b, cv2.TM_CCORR)
    shared = slide(ok_wide, ok_one)
    energy = np.maximum(slide(ok_wide, one * one), 0) * np.maximum(slide(wide * wide, ok_one), 0)
    enough = (shared > 0.5 * ok_one.size) & (energy > 1e-20)
    return np.where(enough, slide(wide, one) / np.sqrt(np.where(enough, energy, 1)), -1)


def _peak(s: np.ndarray) -> tuple[float, float, float] | None:
    """Where the correlation is highest, to a fraction of a pixel, and how high; None at the edge of the search."""
    j, i = np.unravel_index(int(s.argmax()), s.shape)
    if not (0 < j < s.shape[0] - 1 and 0 < i < s.shape[1] - 1):
        return None

    def off(lo, mid, hi):
        bend = lo - 2 * mid + hi
        return 0.0 if bend == 0 else 0.5 * (lo - hi) / bend
    return i + off(s[j, i - 1], s[j, i], s[j, i + 1]), j + off(s[j - 1, i], s[j, i], s[j + 1, i]), float(s[j, i])


def match(a: dict, b: dict, r: float) -> list[tuple]:
    """Patches of run a's corona looked up in run b, both placed by one track (place_run): for each one found, which it is
    (place, sector), its place on the grid in a and in b, and its correlation. r: the Moon's radius there."""
    half = (a["img"].shape[0] - 1) // 2
    both = a["ok"] & b["ok"]
    yy, xx = np.ogrid[-half:half + 1, -half:half + 1]
    ring = (np.hypot(xx, yy) / max(1.0, 0.003 * r)).astype(np.int64)
    if both.sum() < 1000:
        return []
    ok = _inside(both, r).astype(np.float32)
    da, db = (_detail(x["img"], both, ring, r) * ok for x in (a, b))
    p, q = max(8, int(round(PATCH * r))), max(3, int(round(SEARCH * r)))
    out = []
    for k, rad in enumerate(RADII):
        for deg in range(0, 360, STEP_DEG):
            x, y = (half + int(round(rad * r * f(math.radians(deg)))) for f in (math.cos, math.sin))
            one, wide = (slice(y - p, y + p + 1), slice(x - p, x + p + 1)), (slice(y - p - q, y + p + q + 1), slice(x - p - q, x + p + q + 1))
            if min(x, y) < p + q or max(x, y) + p + q >= da.shape[0] or ok[one].mean() < 0.6:
                continue
            got = _peak(_agreement(db[wide], ok[wide], da[one], ok[one]))
            if got and got[2] >= MIN_CC:
                out.append(((k, deg), deg // 20, (float(x), float(y)), (x + got[0] - q, y + got[1] - q), got[2]))
    return out


def _fit(pos: np.ndarray, d: np.ndarray, dt: np.ndarray, soft: float) -> np.ndarray:
    """The steady drift (x and y per second, turn in radians per second) that moves patches at pos by d in dt, fitted so
    that patches which disagree by more than `soft` px count for little."""
    n = len(d)
    a = np.zeros((2 * n, 3))
    a[:n, 0], a[:n, 2], a[n:, 1], a[n:, 2] = dt, -pos[:, 1] * dt, dt, pos[:, 0] * dt
    y, w = np.r_[d[:, 0], d[:, 1]], np.ones(2 * n)
    s = np.zeros(3)
    for _ in range(20):
        s = np.linalg.lstsq(a * w[:, None], y * w, rcond=None)[0]
        q = y - a @ s
        one = np.maximum(1, np.hypot(q[:n], q[n:]) / soft) ** -0.75
        w = np.r_[one, one]
    return s


def _size(s: np.ndarray, r: float, span: float) -> float:
    """The most a place at the limb moves by drift s (_fit) in `span` seconds."""
    return float((math.hypot(s[0], s[1]) + abs(s[2]) * r) * span)


def apart(a: dict, b: dict, speed: float, t0: float, span: float, r: float) -> float:
    """How far apart (px) two tracks put a place at the limb between the first and the last of `span` seconds round t0."""
    def motion(tr):
        ang = math.radians(tr["angle_deg"] + tr["rot_deg_s"] * (t0 - tr.get("t0", t0)))
        return np.array([speed * math.cos(ang), speed * math.sin(ang), math.radians(tr["rot_deg_s"])])
    return _size(motion(a) - motion(b), r, span)


def _best_matches(placed: list[list[dict]], at: list[list[np.ndarray]], ts: list[float], pairs: list[tuple[int, int]], r: float) -> list[tuple]:
    """The patches found in both runs of each pair: (correlation, sector, seconds between the runs, its place in the first
    run's frames and in the second's, the two runs). placed, r: as in left; at: each track's map of the grid at each run's
    time. A track that is far off puts a patch out of the search's reach, where something else may look a little alike: of
    the places found for one patch under the different tracks, the best match counts, for all of them."""
    best: dict = {}
    for runs, maps in zip(placed, at, strict=True):
        for i, j in pairs:
            for which, sector, pa, pb, cc in match(runs[i], runs[j], r):
                if cc > best.get((i, j, which), (0,))[0]:
                    best[i, j, which] = (cc, sector, ts[j] - ts[i], maps[i] @ [*pa, 1], maps[j] @ [*pb, 1], i, j)
    return list(best.values())


def _drift_under(maps: list[np.ndarray], rows: list[tuple], half: int, picks: list[np.ndarray], soft: float) -> list[np.ndarray]:
    """The drift (_fit) that one track leaves the patches (_best_matches) with: from all of them, then from each of picks."""
    back = [np.linalg.inv(m) for m in maps]
    pa = np.array([(back[b[5]] @ b[3])[:2] for b in rows])
    pb = np.array([(back[b[6]] @ b[4])[:2] for b in rows])
    dt = np.array([b[2] for b in rows])
    return [_fit(pa[p] - half, (pb - pa)[p], dt[p], soft) for p in (slice(None), *(p for p in picks if len(p) >= 10))]


def left(placed: list[list[dict]], tracks: list[dict], speed: float, t0: float, r: float) -> dict | None:
    """How far the corona drifts from the first run to the last under each of `tracks`. placed[k]: the runs placed by
    tracks[k] (place_run). speed (px/s) and r, the Moon's radius, are on the frames' own grid, as is what comes back: for
    each track px, the most that a place at the limb moves, and err, its error; and how many patches were found. None when
    the corona shows too little detail to tell."""
    scale = _cut(r)[2]
    r, speed = r * scale, speed * scale
    ts = [x["t"] for x in placed[0]]
    span, half = max(ts) - min(ts), (placed[0][0]["img"].shape[0] - 1) // 2
    pairs = [(i, j) for j in range(len(ts)) for i in range(j) if abs(ts[j] - ts[i]) >= MIN_APART * span]
    if span <= 0 or not pairs:
        return None
    at = [[np.vstack([grid_map(tr, speed, t, t0, 2 * half + 1, half), [0, 0, 1]]) for t in ts] for tr in tracks]
    rows = _best_matches(placed, at, ts, pairs, r)
    sectors = np.array([b[1] for b in rows])
    if len(rows) < MIN_MATCHES or len(set(sectors.tolist())) < MIN_SECTORS:
        return None
    out = {"px": [], "err": [], "patches": len(rows)}
    rng = np.random.default_rng(1750)
    picks = [np.concatenate([np.flatnonzero(sectors == s) for s in rng.integers(0, 18, 18)]) for _ in range(60)]
    for maps in at:
        fits = _drift_under(maps, rows, half, picks, 0.002 * r)
        out["px"].append(_size(fits[0], r, span) / scale)
        out["err"].append(float(np.sqrt(np.mean([_size(f - fits[0], r, span) ** 2 for f in fits[1:]]))) / scale)
    return out
