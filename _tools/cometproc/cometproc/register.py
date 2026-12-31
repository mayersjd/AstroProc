"""Star alignment between frames: matching star lists (triangle patterns via astrocore.stars,
phase correlation of rendered star positions, a comet-guided windowed cross-correlation with
an optional rotation scan), sensor-artifact removal and the comet's path fit in time."""
from __future__ import annotations

import math
from collections.abc import Iterable, Iterator

import numpy as np

from astrocore import stars as _stars
from astrocore.phaseshift import phase_correlate

# --------------------------------------------------------------------------- star alignment helpers

def _st(d: dict) -> dict:
    out = {k: (np.asarray(v) if isinstance(v, list) else v) for k, v in d.items()}
    if "sat" in out:
        out["sat"] = np.asarray(out["sat"], bool)
    return out


def _pairs(src_xy: np.ndarray, dst_xy: np.ndarray, m: np.ndarray, tol: float) -> np.ndarray:
    from scipy.spatial import cKDTree
    if len(src_xy) == 0 or len(dst_xy) == 0:
        return np.zeros((0, 2), int)
    proj = _stars.apply(m, src_xy)
    dist, j = cKDTree(dst_xy).query(proj, distance_upper_bound=tol)
    ok = np.isfinite(dist)
    order = np.argsort(dist[ok])
    si, dj = np.nonzero(ok)[0][order], j[ok][order]
    _, first = np.unique(dj, return_index=True)
    return np.column_stack([si[first], dj[first]])


def refine(src_xy: np.ndarray, dst_xy: np.ndarray, m: np.ndarray, tol: float, min_pairs: int,
           allow_rotation: bool = True) -> tuple[np.ndarray | None, int, float]:
    """Improve a rough src->dst transform with the nearest stars; (m, pairs, rms) or (None, pairs, nan)."""
    pairs = np.zeros((0, 2), int)
    for _ in range(4):
        pairs = _pairs(src_xy, dst_xy, m, tol)
        if len(pairs) < max(2, min_pairs):
            return None, int(len(pairs)), float("nan")
        s, d = src_xy[pairs[:, 0]], dst_xy[pairs[:, 1]]
        if allow_rotation and len(pairs) >= 3:
            m = _stars.similarity_lsq(s, d)
        else:
            a = m[:, :2]
            m = np.hstack([a, (d - s @ a.T).mean(axis=0)[:, None]])
        tol = max(tol * 0.6, 1.5)
    res = np.hypot(*(_stars.apply(m, src_xy[pairs[:, 0]]) - dst_xy[pairs[:, 1]]).T)
    sc = _stars.scale_of(m)
    if not 0.97 <= sc <= 1.03:
        return None, int(len(pairs)), float("nan")
    return m, int(len(pairs)), float(np.sqrt(np.mean(res ** 2)))


def chance_limit(src_xy: np.ndarray, dst_xy: np.ndarray, m: np.ndarray, shape: tuple[int, int], r: float,
                 trials: float, alpha: float = 0.01) -> tuple[int, int]:
    """(stars matched within r, the fewest that two unrelated star fields would reach by chance only
    with probability alpha over the whole search).

    Two unrelated fields placed at a random offset share about lam = n_src * n_dst / area * pi r^2
    stars by chance (n_src counting the source stars that land inside the frame). A search over
    `trials` independent offsets and rotations keeps the best of them, so the limit is the smallest
    k with trials * P(Poisson(lam) >= k) <= alpha. Sparse fields need only a few stars (lam is
    tiny); dense fields searched far need many, and a real match of the same field has far more."""
    from scipy.stats import poisson
    h, w = shape
    n = int(len(_pairs(src_xy, dst_xy, m, r)))
    if len(src_xy) == 0 or len(dst_xy) == 0:
        return n, 1
    proj = _stars.apply(m, src_xy)
    inside = int(((proj[:, 0] >= 0) & (proj[:, 0] < w) & (proj[:, 1] >= 0) & (proj[:, 1] < h)).sum())
    lam = inside * len(dst_xy) / float(h * w) * math.pi * r * r
    if lam <= 0:
        return n, 1
    q = min(1.0, alpha / max(trials, 1.0))
    return n, int(poisson.isf(q, lam)) + 1


def guided_trials(win: float, r: float, rotations: int = 1, shape: tuple[int, int] | None = None) -> float:
    """Independent offsets in a +-win search window at match radius r (times the rotations tried);
    with the frame's shape, only offsets at which the two frames overlap at all are counted."""
    wx = wy = 2.0 * win
    if shape is not None:
        wx, wy = min(wx, 2.0 * shape[1]), min(wy, 2.0 * shape[0])
    return max(1, rotations) * max(1.0, wx * wy / (math.pi * r * r))


def unguided_trials(shape: tuple[int, int], r: float, scale_span: float = 0.06) -> float:
    """Independent offsets, rotations and scales of a search over the whole frame at match radius r."""
    h, w = shape
    step = r / (0.5 * max(h, w))                              # the angle (and scale) one star spacing makes
    return (h * w / (math.pi * r * r)) * (2 * math.pi / step) * max(1.0, scale_span / step)


def _render(xs, ys, peaks, shape, sigma=1.5) -> np.ndarray:
    img = np.zeros(shape, np.float32)
    h, w = shape
    for x, y, p in zip(xs, ys, peaks, strict=True):
        xi, yi = int(round(x)), int(round(y))
        if 0 <= xi < w and 0 <= yi < h:
            img[yi, xi] += float(min(max(p, 1.0), 400.0)) ** 0.5
    from scipy import ndimage
    return ndimage.gaussian_filter(img, sigma)


def phase_shift(src: dict, dst: dict, shape: tuple[int, int], tol: float, min_pairs: int):
    """Translation src->dst from the cross-correlation of the two star patterns, then refined."""
    if src["count"] < 2 or dst["count"] < 2:
        return None, 0, float("nan")
    a = _render(src["x"], src["y"], src["peak"], shape)
    b = _render(dst["x"], dst["y"], dst["peak"], shape)
    (dx, dy), _ = phase_correlate(a.astype(np.float64), b.astype(np.float64))      # even sizes: #1077
    s_xy = np.column_stack([src["x"], src["y"]])
    d_xy = np.column_stack([dst["x"], dst["y"]])
    best = (None, 0, float("nan"))
    for sgn in (1.0, -1.0):
        m0 = np.array([[1, 0, sgn * dx], [0, 1, sgn * dy]], np.float64)
        r = refine(s_xy, d_xy, m0, 2 * tol, min_pairs)
        if r[0] is not None and r[1] > best[1]:
            best = r
    return best


def _sensor_tracks(own: np.ndarray, neighbours: np.ndarray) -> Iterator[list[int]]:
    """Follow nearby detections in time, allowing one missed frame.

    Two stars can pass through the same pixel many frames apart. Only link
    neighbours close in time, and leave ambiguous tracks to the local check.
    """
    seen = np.zeros(len(own), bool)
    for j in range(len(own)):
        if seen[j]:
            continue
        track, pending = [], [j]
        seen[j] = True
        while pending:
            k = pending.pop()
            track.append(k)
            for other in neighbours[k]:
                if not seen[other] and abs(own[other] - own[k]) <= 2:
                    pending.append(other)
                    seen[other] = True
        yield sorted(track)  # detections are stored in frame order


def _drifting_detections(xy: np.ndarray, own: np.ndarray, neighbours: Iterable[list[int]], need: int) -> np.ndarray:
    """Look for a common shift between two independent sightings of each repeated position."""
    moving = np.zeros(len(xy), bool)
    seen = np.zeros(len(xy), bool)
    shifts = []
    # Start with the fullest neighbourhood, not an end of the track that misses the other end.
    for nb in sorted(neighbours, key=len, reverse=True):
        if len(nb) < 2 * need or seen[nb].any():
            continue
        if len(set(own[nb].tolist())) != len(nb):
            continue                                           # ambiguous: two detections from one frame
        seen[nb] = True
        # Take enough frames at either end to establish a repeat in its own right.
        early, late = xy[nb[:need]] - xy[nb[0]], xy[nb[-need:]] - xy[nb[0]]
        a, b = early.mean(axis=0), late.mean(axis=0)
        spread = np.linalg.norm(early - a, axis=1).max() + np.linalg.norm(late - b, axis=1).max()
        if np.linalg.norm(b - a) > spread:                    # the two enclosing circles are disjoint
            shifts.append((nb, b - a, spread))
    if shifts:
        drift = np.median([d for _, d, _ in shifts], axis=0)
        for nb, d, spread in shifts:
            if np.linalg.norm(drift) > spread and np.linalg.norm(d - drift) <= spread:
                moving[nb] = True                             # the common shift brings them together
    return moving


def drop_sensor_artifacts(st: dict, paths: list[str], tol: float = 1.0, frac: float = 0.2,
                          min_matches: int = 3) -> int:
    """Remove detections that sit at the same place on the sensor in many frames.

    Warm pixels, dark residue and pattern noise stay put on the sensor; stars move across it
    (drift, re-centring, and against a comet that is being followed). With few real stars in
    the field, such artifacts would otherwise win the star matching and tie every frame to the
    sensor, i.e. to the comet. On a guided night real stars stay put for long stretches too. When most
    of the bright detections move together, that motion is the field's, and a repeated position is dropped
    only when it holds on the sensor in more frames than on the sky (#1381), or, when the field moves by less than
    can be told by counting, when its detections are steadier on the sensor than on the sky (#1592). When that
    motion isn't clear, use the paths in time order to look for slow drift before giving up the repeated positions.
    Returns how many detections were dropped."""
    from scipy.spatial import cKDTree
    pts, owner = [], []
    for p in paths:
        if st[p]["count"]:
            pts.append(np.column_stack([st[p]["x"], st[p]["y"]]))
            # Empty frames supply no positions to link or disambiguate.
            owner.append(np.full(st[p]["count"], len(owner)))
    if len(pts) < 5:
        return 0
    xy, own = np.vstack(pts), np.concatenate(owner)
    tree = cKDTree(xy)
    need = max(4, int(math.ceil(frac * len(paths))))
    neighbours = tree.query_ball_point(xy, r=tol, return_sorted=True)
    bad = np.zeros(len(xy), bool)
    for j, nb in enumerate(neighbours):
        if len(nb) >= need and len(set(own[nb].tolist())) >= need:
            bad[j] = True
    peaks = [np.asarray(st[p]["peak"]) for p in paths if st[p]["count"]]
    shifts, sure = _field_shifts(xy, own, peaks, tol)
    if shifts is not None and _range(shifts[sure]) > 2 * tol:
        return _remove_detections(st, paths, _on_the_sensor(bad, xy, own, neighbours, shifts, sure, tol))
    if shifts is not None and not _others_move(~bad, xy, own, peaks, tol, min_matches, 2 * tol):
        # Most of the bright detections hold still, or nearly. They are the sensor's when a smaller group creeps past them.
        still = _range(shifts[sure]) <= 0.5 * tol
        creeping = _creeping(xy, own, neighbours, need, len(pts), min_matches) if still else np.zeros(len(xy), bool)
        if not _others_move(creeping, xy, own, peaks, tol, min_matches, 0.75 * tol):
            return _remove_detections(st, paths, _steadier_on_the_sensor(bad, xy, own, neighbours, shifts, sure))
    if not _spare_drifting(bad, xy, own, neighbours, need, len(pts), min_matches):
        return 0
    return _remove_detections(st, paths, bad)


def _common_shift(a: np.ndarray, b: np.ndarray, tol: float) -> tuple[np.ndarray, int]:
    """The shift a -> b that most of a's detections agree on, and how many do. Of shifts about as good, the
    smallest: an evenly spaced pattern also fits itself moved on by a step."""
    from scipy.spatial import cKDTree
    d = (b[None] - a[:, None]).reshape(-1, 2)
    if not len(d):
        return np.zeros(2), 0
    tree = cKDTree(d)
    votes = tree.query_ball_point(d, tol, return_length=True)
    good = np.flatnonzero(votes >= 0.9 * votes.max())
    best = good[np.argmin(np.hypot(*d[good].T))]
    return np.median(d[tree.query_ball_point(d[best], tol)], axis=0), int(votes[best])


def _field_shifts(xy: np.ndarray, own: np.ndarray, peaks: list[np.ndarray], tol: float, n_bright: int = 60,
                  share: float = 0.5, min_votes: int = 8) -> tuple[np.ndarray | None, np.ndarray]:
    """Each frame's shift onto the frame with the most detections, from its n_bright brightest, and for
    which frames that is certain: at least `share` of them agree. No shifts (None) when a fifth of the
    frames or more aren't certain."""
    lists = [xy[own == i] for i in range(len(peaks))]
    n = len(lists)
    ref = max(range(n), key=lambda i: (len(lists[i]), -abs(i - n // 2)))
    shifts, sure = np.zeros((n, 2)), np.zeros(n, bool)
    for i, (pos, peak) in enumerate(zip(lists, peaks, strict=True)):
        bright = pos[np.argsort(-peak, kind="stable")[:n_bright]]
        shifts[i], votes = _common_shift(bright, lists[ref], tol)
        sure[i] = votes >= max(min_votes, share * len(bright))
    return (shifts if sure.sum() > 0.8 * n else None), sure


def _range(shifts: np.ndarray) -> float:
    return float(np.hypot(*np.ptp(shifts, axis=0)))


def _others_move(rest: np.ndarray, xy: np.ndarray, own: np.ndarray, peaks: list[np.ndarray], tol: float, min_matches: int,
                 least: float) -> bool:
    """Whether the detections marked in `rest` move together across the sensor in most frames, by more than `least`. Then they
    are the stars, and the many that stay put aren't: a few stars among many warm pixels."""
    if not rest.any():
        return False
    peak, frame = np.concatenate(peaks)[rest], np.unique(own[rest], return_inverse=True)[1]
    if frame.max() + 1 <= 0.8 * len(peaks):
        return False
    shifts, sure = _field_shifts(xy[rest], frame, [peak[frame == i] for i in range(frame.max() + 1)], tol, min_votes=min_matches)
    return shifts is not None and _range(shifts[sure]) > least


def _steadier_on_the_sensor(bad: np.ndarray, xy: np.ndarray, own: np.ndarray, neighbours, shifts: np.ndarray, sure: np.ndarray) -> np.ndarray:
    """Of the repeated positions (bad), the ones whose detections scatter less on the sensor than on the sky, for a field that
    moves by a pixel or two. The scatter (variance) that the field's own motion adds is on the sensor for a star and on the
    sky for a warm pixel, so the difference of the two is minus or plus it. One is dropped when the difference is on the
    warm pixel's side and more than four standard errors from a star's: with hardly any motion nothing is, and what
    stays put then says the same about the frames as the stars do."""
    out = np.zeros(len(xy), bool)
    sky, judged = xy + shifts[own], np.flatnonzero(bad & sure[own])
    if not len(judged):
        return out
    scatter = np.zeros((len(judged), 4))                # on the sensor, on the sky, the field's own, and how many frames
    for k, j in enumerate(judged):
        nb = np.asarray(neighbours[j])
        nb = nb[sure[own[nb]]]
        scatter[k] = (*(np.var(v[nb], axis=0).sum() for v in (xy, sky, shifts[own])), len(nb))
    on_sensor, on_sky, motion, n = scatter.T
    steadier = np.minimum(on_sensor, on_sky)
    noise = np.maximum(steadier, np.median(steadier)) / 2          # a position's own, along one axis: few frames may show too little
    out[judged] = on_sky - on_sensor > np.maximum(0.3 * motion, 4 * 2 * np.sqrt(noise * motion / n) - motion)
    return _by_neighbours(out, bad, own, neighbours, sure)


def _by_neighbours(out: np.ndarray, bad: np.ndarray, own: np.ndarray, neighbours, sure: np.ndarray) -> np.ndarray:
    """What the frames without a certain shift hold is judged by the frames that have one (out, in place)."""
    for j in np.flatnonzero(bad & ~sure[own]):
        nb = np.asarray(neighbours[j])
        nb = nb[sure[own[nb]]]
        out[j] = len(nb) > 0 and out[nb].mean() > 0.5
    return out


def _on_the_sensor(bad: np.ndarray, xy: np.ndarray, own: np.ndarray, neighbours, shifts: np.ndarray,
                   sure: np.ndarray, tol: float) -> np.ndarray:
    """Of the repeated positions (bad), the ones seen in more frames at one place on the sensor than at one
    place on the sky. Frames without a certain shift don't vote: what they hold is judged by the frames that do."""
    from scipy.spatial import cKDTree
    voting = np.flatnonzero(sure[own])
    sky = xy[voting] + shifts[own[voting]]
    on_sky = cKDTree(sky).query_ball_point(sky, tol)
    out = np.zeros(len(xy), bool)
    for k, j in enumerate(voting):
        if bad[j]:
            here = {o for o in own[neighbours[j]].tolist() if sure[o]}
            out[j] = len(here) > len(set(own[voting[on_sky[k]]].tolist()))
    return _by_neighbours(out, bad, own, neighbours, sure)


def _supported_frames(own: np.ndarray, mask: np.ndarray, min_matches: int) -> int:
    """How many frames keep at least min_matches detections under the mask."""
    return np.count_nonzero(np.bincount(own[mask]) >= min_matches)


def _creeping(xy: np.ndarray, own: np.ndarray, neighbours, need: int, n_frames: int, min_matches: int) -> np.ndarray:
    """The detections that drift slowly together, as stars do."""
    moving = _drifting_detections(xy, own, _sensor_tracks(own, neighbours), need)
    support = _supported_frames(own, moving, min_matches)
    # Clouds can split a short track. Keep the local fit if it recovers
    # more frames, without pooling detections from different shifts.
    if support < n_frames:
        local = _drifting_detections(xy, own, neighbours, need)
        if _supported_frames(own, local, min_matches) > support:
            moving = local
    return moving


def _spare_drifting(bad: np.ndarray, xy: np.ndarray, own: np.ndarray, neighbours, need: int, n_frames: int,
                    min_matches: int) -> bool:
    """When dropping the repeated positions would leave too few frames, keep (in `bad`, in place) the ones
    that drift slowly as stars do. False when the frames should be left as they are."""
    # Slow drift can leave only the ends of a track outside the filter.
    usable = _supported_frames(own, ~bad, min_matches)
    if usable >= need or _supported_frames(own, bad, min_matches) < need:
        return True
    moving = _creeping(xy, own, neighbours, need, n_frames, min_matches)
    if _supported_frames(own, moving, min_matches) >= need:
        bad[moving] = False
        return True
    return usable >= 2


def _remove_detections(st: dict, paths: list[str], bad: np.ndarray) -> int:
    """Take the detections marked bad out of each frame's star lists; how many were taken out."""
    positions = 0
    start = 0
    for p in paths:
        n = st[p]["count"]
        if not n:
            continue
        keep = ~bad[start:start + n]
        positions += int((~keep).sum())
        for k, v in list(st[p].items()):
            if isinstance(v, np.ndarray) and v.shape[:1] == (n,):
                st[p][k] = v[keep]
        st[p]["count"] = int(keep.sum())
        start += n
    return positions


_FFT_CACHE: dict = {}


def guided_shift(src: dict, dst: dict, shape: tuple[int, int], d0: np.ndarray, win: float, tol: float,
                 min_pairs: int, centre: np.ndarray | None = None, rotations=(0.0,)):
    """Transform src -> dst near a shift d0 (within +-win): cross-correlation of the two star patterns
    restricted to that window, then refined on the nearest stars. With several rotations (degrees,
    about `centre`, the comet) the best one is used: an unguided (alt-az) mount turns the field.
    Returns (m, pairs, rms) or (None, 0, nan)."""
    if src["count"] < 2 or dst["count"] < 2:
        return None, 0, float("nan")
    f = 2                                                    # correlate at quarter resolution
    hs, ws = shape[0] // f + 1, shape[1] // f + 1
    H, W = 2 * hs, 2 * ws
    # cached per star list: the list itself is kept with its FFT, so that its id can't be reused by
    # another list (of a later night) while the entry stands, and is checked on every hit
    key = (id(dst), H, W)
    hit = _FFT_CACHE.get(key)
    if hit is not None and hit[0] is dst:
        fb = hit[1]
    else:
        b = _render(np.asarray(dst["x"]) / f, np.asarray(dst["y"]) / f, dst["peak"], (hs, ws), 1.0)
        fb = np.fft.rfft2(b, (H, W))
        if len(_FFT_CACHE) > 64:
            _FFT_CACHE.clear()
        _FFT_CACHE[key] = (dst, fb)
    s_xy0 = np.column_stack([src["x"], src["y"]])
    c0 = centre if centre is not None else np.array([shape[1] / 2, shape[0] / 2])
    best = None
    for rot in rotations:
        th = math.radians(rot)
        A = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]])
        s_rot = (s_xy0 - c0) @ A.T + c0
        a = _render(s_rot[:, 0] / f, s_rot[:, 1] / f, src["peak"], (hs, ws), 1.0)
        cc = np.fft.irfft2(np.conj(np.fft.rfft2(a, (H, W))) * fb, (H, W))
        cx, cy, r = d0[0] / f, d0[1] / f, win / f
        xs = np.arange(int(np.floor(cx - r)), int(np.ceil(cx + r)) + 1)
        ys = np.arange(int(np.floor(cy - r)), int(np.ceil(cy + r)) + 1)
        sub = cc[np.ix_(ys % H, xs % W)]
        k = int(np.argmax(sub))
        if best is None or sub.flat[k] > best[0]:
            iy, ix = divmod(k, sub.shape[1])
            best = (float(sub.flat[k]), xs[ix] * f, ys[iy] * f, A, c0)
    _, dx, dy, A, c0 = best
    s_xy = np.column_stack([src["x"], src["y"]])
    d_xy = np.column_stack([dst["x"], dst["y"]])
    # src -> rotated about c0 -> shifted
    m0 = np.hstack([A, (c0 - A @ c0 + np.array([dx, dy]))[:, None]])
    return refine(s_xy, d_xy, m0, 1.5 * f + tol, min_pairs)



def fit_track(t: np.ndarray, xy: np.ndarray, degree: int, reject: float):
    """Robust polynomial fit of positions against time; (coef_x, coef_y, inlier mask, degree)."""
    n = len(t)
    use = np.ones(n, bool)
    deg = int(max(0, min(degree, n - 2)))
    span_all = float(np.ptp(t)) if n else 0.0
    cx = cy = None
    for _ in range(8):
        if use.sum() < 2:
            return None
        d = int(min(deg, use.sum() - 2)) if use.sum() > 2 else 0
        # extrapolating far beyond the frames used: keep it straight
        if span_all > 0 and np.ptp(t[use]) < 0.5 * span_all:
            d = min(d, 1)
        cx = np.polyfit(t[use], xy[use, 0], d)
        cy = np.polyfit(t[use], xy[use, 1], d)
        res = np.hypot(np.polyval(cx, t) - xy[:, 0], np.polyval(cy, t) - xy[:, 1])
        sc = 1.4826 * float(np.median(res[use])) if use.sum() > 3 else 0.0
        new = res <= max(reject, 3.0 * sc)
        if (new == use).all():
            break
        use = new
    return cx, cy, use, d
