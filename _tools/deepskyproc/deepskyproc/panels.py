"""A mosaic: the panels of one optics (and filter) side by side on the sky, made into one picture (integrate.mosaic).

Each panel is an integration of its own. A panel is a camera that points somewhere: its pixels are directions, by its
plate solve (with the lens's distortion, when that is known), or else by the image scale alone. So two panels differ by a
turn of the sphere, and nothing has to be stretched to make them fit, however far apart they are:

  places     where each panel points: its plate solve, or its stars found in a panel already placed (_pair, _attitudes)
  turned     all panels turned at once until the stars that they share lie on each other (_settle)
  drawn      each onto one flat map of the sky about the mosaic's middle (_draw)
  matched    in brightness by the stars they share, and in background with a slope each, on the overlaps
             (astrocore.mosaic.match_brightness)
  blended    at every scale (astrocore.mosaic.blend)

astrocore.mosaic's own search for the panels' places isn't used: on fields with stars only it can be wrong without a sign.
"""
from __future__ import annotations

import csv
import itertools
import json
import math
from pathlib import Path

import numpy as np

from astrocore import layout
from astrocore import mosaic as _mosaic
from astrocore import render as _render
from astrocore import stars as _stars
from astrocore.events import write_json
from astrocore.platesolve import WCS

TOL_PX = 2.0                 # two panels' stars are the same star within this many pixels, once settled ...
FIRST_PX = 8.0               # ... and within this many when the panels' places are only about right
CHANCE = 0.1                 # a star of one panel lies this near one of the other's by chance at most, or the smaller distance counts
BEND_STARS = 30              # shared stars from which on what the optics do is fitted, where no plate solve gives it, ...
LENS_COST = 0.01             # ... and what one pixel of it at a corner costs, in pixels between the stars
SHARED = 0.5                 # of the brighter stars in an overlap, the share that both panels must show there
MIN_SHARED = 8               # stars
SHARES = (1.0, 0.5, 0.25)    # star patterns are looked for in these shares of the brightest stars
FLAT_WARN = 0.10             # the panels' stars differ in brightness by this much from one end of an overlap to the other
STEP = 16                    # px: the mapping is worked out on a grid this fine and filled in between


class NoPlace(RuntimeError):
    """A panel that can't be placed on the others."""


# --------------------------------------------------------------------------------------------- directions

def _unit(v: np.ndarray) -> np.ndarray:
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def _of_sky(radec: np.ndarray) -> np.ndarray:
    a, d = np.radians(radec[:, 0]), np.radians(radec[:, 1])
    return np.column_stack([np.cos(d) * np.cos(a), np.cos(d) * np.sin(a), np.sin(d)])


def _to_sky(v: np.ndarray) -> np.ndarray:
    return np.column_stack([np.degrees(np.arctan2(v[:, 1], v[:, 0])) % 360, np.degrees(np.arcsin(np.clip(v[:, 2], -1, 1)))])


def turn_between(a: np.ndarray, b: np.ndarray, w=None) -> np.ndarray:
    """The rotation that turns directions a onto b best (Kabsch)."""
    w = np.ones(len(a)) if w is None else w
    u, _, vt = np.linalg.svd((b * w[:, None]).T @ a)
    return u @ np.diag([1.0, 1.0, np.sign(np.linalg.det(u @ vt))]) @ vt


def _small_turn(r: np.ndarray) -> np.ndarray:
    from scipy.spatial.transform import Rotation
    return Rotation.from_rotvec(r).as_matrix()


class Panel:
    """One panel's picture and where it points. turn: from its own directions to the mosaic's. Without a plate solve, what
    the optics do to a flat map, as shares at a corner: lens (the same in all panels: how much further out it is drawn,
    growing with the cube, and how much larger the picture is towards the right and the bottom, as a tilted camera makes it)
    and zoom (this panel's own scale, which the focus and the air change a little)."""

    def __init__(self, name: str, img: np.ndarray, cover: np.ndarray, weight: np.ndarray, scale: float | None,
                 wcs: WCS | None, depth: float, res: dict):
        self.name, self.img, self.cover, self.weight, self.scale, self.wcs = name, img, cover, weight, scale, wcs
        self.depth, self.res = depth, res
        self.shape = img.shape[:2]
        self.by_sky = False                    # its directions are the sky's own, by its plate solve
        self.turn: np.ndarray | None = None
        self.lens, self.zoom = np.zeros(3), 0.0
        self.stars = _stars.detect(np.nan_to_num(img.mean(axis=2) if img.ndim == 3 else img).astype(np.float32),
                                   sigma=6, max_stars=3000, valid=cover)
        self.xy = np.column_stack([self.stars["x"], self.stars["y"]]).astype(np.float64)
        self.order = np.argsort(-np.asarray(self.stars["flux"]))

    @property
    def middle(self) -> np.ndarray:
        return np.array([(self.shape[1] - 1) / 2, (self.shape[0] - 1) / 2])

    @property
    def focal(self) -> float:
        return math.degrees(1) * 3600 / self.scale

    def own(self, xy: np.ndarray) -> np.ndarray:
        """Pixels to directions, before the turn."""
        if self.by_sky:
            return _of_sky(self.wcs.pix2world(xy))
        p = np.atleast_2d(xy) - self.middle
        p = p / self._larger(p)[:, None] / self.focal
        return _unit(np.column_stack([p, np.ones(len(p))]))

    def _larger(self, p: np.ndarray) -> np.ndarray:
        """How many times as far from the middle as on a flat map offsets are."""
        q = p / np.hypot(*self.middle)                                             # (a corner is at 1)
        out = np.minimum((q ** 2).sum(axis=1), 4)
        return 1 + self.zoom + self.lens[0] * out + np.clip(q, -2, 2) @ self.lens[1:]

    def directions(self, xy: np.ndarray) -> np.ndarray:
        return self.own(xy) @ self.turn.T

    def pixels(self, v: np.ndarray) -> np.ndarray:
        """Directions to pixels; nan behind the camera."""
        o = v @ self.turn
        if self.by_sky:
            xy = self.wcs.world2pix(_to_sky(o))
            ahead = o @ _of_sky(self.wcs.pix2world(self.middle[None]))[0]
        else:
            ahead = o[:, 2]
            with np.errstate(divide="ignore", invalid="ignore"):
                flat = o[:, :2] / o[:, 2:3] * self.focal
                p = flat
                for _ in range(4 if self.zoom or self.lens.any() else 0):
                    p = flat * self._larger(p)[:, None]
                xy = p + self.middle
        return np.where((ahead > 0.2)[:, None], xy, np.nan)

    def inside(self, xy: np.ndarray, edge: float = 6) -> np.ndarray:
        """Which pixels lie on the picture, where it has data."""
        with np.errstate(invalid="ignore"):
            ok = (xy[:, 0] > edge) & (xy[:, 1] > edge) & (xy[:, 0] < self.shape[1] - 1 - edge) & (xy[:, 1] < self.shape[0] - 1 - edge)
        out = np.zeros(len(xy), bool)
        i = np.round(xy[ok]).astype(int)
        out[ok] = self.cover[i[:, 1], i[:, 0]]
        return out


# --------------------------------------------------------------------------------------------- the panels' places

def _nearest(a: Panel, b: Panel, tol: float) -> tuple[np.ndarray, np.ndarray]:
    """The stars that both show, one to one, with a and b turned as they are: (pairs, how far apart in b's pixels)."""
    from scipy.spatial import cKDTree
    on_b = b.pixels(a.directions(a.xy))
    here = np.flatnonzero(b.inside(on_b))
    if not len(here) or not len(b.xy):
        return np.zeros((0, 2), int), np.zeros(0)
    d, j = cKDTree(b.xy).query(on_b[here], distance_upper_bound=tol)
    ok = np.isfinite(d)
    i, j, d = here[ok], j[ok], d[ok]
    o = np.argsort(d)
    _, first = np.unique(j[o], return_index=True)
    first = o[first]
    return np.column_stack([i[first], j[first]]), d[first]


def _loose(b: Panel) -> float:
    """How near two panels' stars must lie before the lens's bend is known: FIRST_PX, or less where b's stars are dense."""
    dense = len(b.xy) / max(1, int(b.cover.sum()))
    return min(FIRST_PX, max(TOL_PX, math.sqrt(CHANCE / math.pi / max(dense, 1e-12))))


def _agree(a: Panel, b: Panel, tol: float) -> tuple[float, int]:
    """Of the brighter stars that a and b should both show, the share that both do, and how many: the lower share of the
    two ways round. A wrong place gives next to nothing here, however many stars happen to lie near others."""
    pairs, _ = _nearest(a, b, tol)
    shares, n = [], 0
    for p, q, got in ((a, b, set(pairs[:, 0])), (b, a, set(pairs[:, 1]))):
        there = q.inside(q.pixels(p.directions(p.xy)), edge=10)
        bright = [k for k in p.order if there[k]][:60]
        if len(bright) < 3:
            return 0.0, 0
        shares.append(sum(k in got for k in bright) / len(bright))
        n = len(pairs)
    return min(shares), n


def _parts(p: Panel) -> list[np.ndarray]:
    """The whole panel and its four halves, as masks of its stars: an overlap is mostly in one half of each."""
    h, w = p.shape
    x, y = p.xy.T
    return [np.ones(len(x), bool), x > w / 2, x < w / 2, y > h / 2, y < h / 2]


def _pair(a: Panel, b: Panel) -> np.ndarray | None:
    """b's turn, from the stars that it shares with a, which is placed; None when none fits. A place counts only when
    the brighter stars of the overlap it gives are there in both panels."""
    best = None
    pa, pb = _parts(a), _parts(b)
    for ia, ib in ((0, 0), (1, 2), (2, 1), (3, 4), (4, 3), (1, 1), (2, 2), (3, 3), (4, 4)):
        for share in SHARES:
            la, lb = (_some(p, m, share) for p, m in ((a, pa[ia]), (b, pb[ib])))
            if min(la["count"], lb["count"]) < MIN_SHARED:
                continue
            r = _stars.match(lb, la, n_bright=max(la["count"], lb["count"]), tol_px=FIRST_PX / 2, min_matches=6,
                             scale_range=(0.9, 1.1))
            if not r["ok"]:
                continue
            b.turn = turn_between(b.own(b.xy[lb["at"][r["pairs"][:, 0]]]), a.directions(a.xy[la["at"][r["pairs"][:, 1]]]))
            got = _refine(a, b)
            if got is not None and (best is None or got[0] > best[0]):
                best = (got[0], b.turn)
        if best is not None:
            break
    b.turn = None if best is None else best[1]
    return b.turn


def _some(p: Panel, mask: np.ndarray, share: float) -> dict:
    at = np.array([k for k in p.order if mask[k]], int)
    at = at[:max(MIN_SHARED, round(share * len(at)))][:1200]
    return {"x": p.xy[at, 0], "y": p.xy[at, 1], "count": len(at), "at": at}


def _refine(a: Panel, b: Panel) -> tuple[int, float] | None:
    """b turned onto a by the stars they share, closer each round: (stars, their spread), or None when they don't
    agree (see _agree)."""
    loose = _loose(b)
    for tol in (FIRST_PX, max(FIRST_PX / 2, loose), loose, loose):
        pairs, d = _nearest(a, b, tol)
        if len(pairs) < 6:
            return None
        b.turn = turn_between(b.own(b.xy[pairs[:, 1]]), a.directions(a.xy[pairs[:, 0]]))
    share, n = _agree(a, b, loose)
    return (n, float(np.sqrt(np.mean(d ** 2)))) if share >= SHARED and n >= MIN_SHARED else None


def _attitudes(ps: list[Panel], rep, label: str) -> None:
    """Every panel's turn: by the plate solves when all have one, else by the stars, from the deepest panel on."""
    if all(p.wcs is not None for p in ps):
        for p in ps:
            p.by_sky, p.turn = True, np.eye(3)
        return
    if not all(p.scale for p in ps):
        raise NoPlace(f"{label}: no mosaic: the image scale isn't known (no plate solve, gear or lens data). Install ASTAP, or "
                      "add the setup in the Gear tab")
    scale = float(np.median([p.scale for p in ps]))
    for p in ps:
        p.scale = scale                                     # one optics: one scale
    groups: list[list[Panel]] = []                         # of panels that hang together by their stars
    left = sorted(ps, key=lambda p: (-p.depth, -p.stars["count"]))
    while left:
        groups.append(_grow(left[0], left[1:]))
        left = [p for p in left if p.turn is None]
    best = max(groups, key=lambda g: (len(g), sum(p.depth for p in g)))
    if len(best) < len(ps):
        names = ", ".join(p.name for p in ps if p not in best)
        why = (f"{names} couldn't be placed: too few stars in common with the other panels. With ASTAP installed, panels are "
               "placed by their plate solves")
        if len(best) < 2:
            raise NoPlace(f"{label}: no mosaic: {why}")
        rep.warning(f"{label}: left out of the mosaic: {why}")
        ps[:] = [p for p in ps if p in best]
    rep.info(f"{label}: panels placed by their stars")


def _grow(first: Panel, others: list[Panel]) -> list[Panel]:
    """The panels that can be placed from the first one on, each beside one that is placed already."""
    first.turn = np.eye(3)
    placed, waiting = [first], list(others)
    while found := next((b for b in waiting if any(_pair(a, b) is not None for a in placed)), None):
        waiting.remove(found)
        placed.append(found)
    return placed


def _settle(ps: list[Panel], label: str, rep) -> list[dict]:
    """All panels turned a little, together, until the stars that neighbours share lie on each other. Without plate solves
    what the optics do to the picture (Panel.lens and zoom) is found as well. Returns one entry per overlap: the panels, the stars
    and their spread in pixels."""
    from scipy.optimize import least_squares
    pairs: dict[tuple, np.ndarray] = {}
    for tol in (FIRST_PX, TOL_PX, TOL_PX, TOL_PX):
        pairs = {}
        for i, a in enumerate(ps):
            for j, b in enumerate(ps[i + 1:], i + 1):
                got, _ = _nearest(a, b, tol)
                if len(got) >= MIN_SHARED and _agree(a, b, _loose(b))[0] >= SHARED:
                    pairs[i, j] = got[np.argsort(np.minimum(-np.asarray(a.stars["flux"])[got[:, 0]], 0))][:400]
        if not pairs:
            break
        bends = not ps[0].by_sky and sum(len(g) for g in pairs.values()) >= BEND_STARS
        px = {k: ps[k[1]].focal for k in pairs}
        free = [k for k in range(len(ps)) if k]                          # the first stays
        joined = {k for pair in pairs for k in pair}

        def off(x, pairs=pairs, px=px, free=free, joined=joined, bends=bends):
            if bends:
                for p, z in zip(ps, x[-len(ps):], strict=True):
                    p.lens, p.zoom = x[3 * len(free):][:3], z
            ends = {k: (ps[k[0]].directions(ps[k[0]].xy[g[:, 0]]), ps[k[1]].directions(ps[k[1]].xy[g[:, 1]])) for k, g in pairs.items()}
            t = {0: np.eye(3), **{k: _small_turn(x[3 * n:3 * n + 3]) for n, k in enumerate(free)}}
            out = [((va @ t[i].T - vb @ t[j].T) * px[i, j] / math.sqrt(len(va))).ravel() for (i, j), (va, vb) in ends.items()]
            # (what the overlaps don't settle stays small)
            out += [x[3 * len(free):] * math.hypot(*ps[0].middle) * LENS_COST]
            # one that shares no stars keeps the place that its plate solve gave
            out += [x[3 * n:3 * n + 3] * 1e6 for n, k in enumerate(free) if k not in joined]
            return np.concatenate(out)
        x0 = np.concatenate([np.zeros(3 * len(free)), [*ps[0].lens, *(p.zoom for p in ps)] if bends else []])
        x = least_squares(off, x0, x_scale=np.where(np.arange(len(x0)) < 3 * len(free), 1e-5, 1e-4), loss="soft_l1", f_scale=0.3).x
        off(x)
        for n, k in enumerate(free):
            ps[k].turn = _small_turn(x[3 * n:3 * n + 3]) @ ps[k].turn
    rows = []
    for i, j in itertools.combinations(range(len(ps)), 2):
        got, d = _nearest(ps[i], ps[j], TOL_PX)
        if (i, j) not in pairs and len(got) < 3:              # (a few stars don't place a panel, but show its brightness)
            continue
        rows.append({"panels": [ps[i].name, ps[j].name], "stars": len(got), "rms_px": round(float(np.sqrt(np.mean(d ** 2))), 2),
                     "at": got})
        rep.info(f"{label}: {ps[i].name} and {ps[j].name}: {len(got)} stars in common, {rows[-1]['rms_px']:.2f} px")
    return rows


def _alone(ps: list[Panel], rows: list[dict], label: str, rep) -> None:
    """Said of a panel that shares no stars with the others."""
    joined = {n for r in rows for n in r["panels"]}
    for p in ps:
        if p.name not in joined:
            rep.warning(f"{label}: {p.name} shares hardly any star with the other panels: its place is its plate solve's alone, and "
                        "its brightness is matched by the background only")


# --------------------------------------------------------------------------------------------- one map of the sky

def _map(ps: list[Panel]) -> dict:
    """The mosaic's flat map: its middle, the directions of its x and y, its scale and size, and where each panel lies."""
    mid = _unit(np.sum([p.directions(p.middle[None])[0] for p in ps], axis=0))
    first = ps[0]
    right = first.directions(first.middle[None] + [1.0, 0])[0] - first.directions(first.middle[None])[0]
    down = first.directions(first.middle[None] + [0, 1.0])[0] - first.directions(first.middle[None])[0]
    ex = _unit(right - (right @ mid) * mid)
    ey = down - (down @ mid) * mid
    ey = _unit(ey - (ey @ ex) * ex)
    f = float(np.median([p.focal for p in ps]))
    g = {"mid": mid, "ex": ex, "ey": ey, "f": f}
    ends = []
    for p in ps:
        h, w = p.shape
        rim = np.array([[x, y] for x in np.linspace(0, w - 1, 9) for y in np.linspace(0, h - 1, 9)
                        if x in (0, w - 1) or y in (0, h - 1)])
        v = p.directions(rim)
        if (v @ mid).min() < math.cos(math.radians(60)):
            raise NoPlace(f"{p.name}: the panels reach more than 60 degrees from the mosaic's middle, which one flat picture can't show")
        ends.append(np.column_stack([v @ ex, v @ ey]) / (v @ mid)[:, None] * f)
    lo, hi = np.floor(np.min([e.min(axis=0) for e in ends], axis=0)), np.ceil(np.max([e.max(axis=0) for e in ends], axis=0))
    g["at"] = -lo                                                       # the middle's pixel
    g["shape"] = (int(hi[1] - lo[1]) + 1, int(hi[0] - lo[0]) + 1)
    g["boxes"] = [(e.min(axis=0) - lo, e.max(axis=0) - lo) for e in ends]
    return g


def _rays(g: dict, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    u, v = (x - g["at"][0]) / g["f"], (y - g["at"][1]) / g["f"]
    return _unit(g["mid"] + u[..., None] * g["ex"] + v[..., None] * g["ey"])


def _half(g: dict, k: float) -> dict:
    """The map with k times the pixels a side."""
    h, w = g["shape"]
    return {**g, "f": g["f"] * k, "at": g["at"] * k, "shape": (int(h * k) + 1, int(w * k) + 1),
            "boxes": [(a * k, b * k) for a, b in g["boxes"]]}


def _draw(p: Panel, g: dict, box: tuple, align: int) -> dict:
    """The panel on the map, in its own box, as astrocore.mosaic takes a placed panel."""
    import cv2
    H, W = g["shape"]
    x0, y0 = (max(0, int(v) - 1) // align * align for v in box[0])
    x1, y1 = min(W, int(box[1][0]) + 2), min(H, int(box[1][1]) + 2)
    w, h = x1 - x0 + (-(x1 - x0)) % align, y1 - y0 + (-(y1 - y0)) % align
    gx, gy = np.arange(0, w + STEP, STEP), np.arange(0, h + STEP, STEP)
    v = _rays(g, *np.meshgrid(gx + x0, gy + y0))
    at = p.pixels(v.reshape(-1, 3)).reshape(*v.shape[:2], 2)
    at = np.nan_to_num(at, nan=-1e6).astype(np.float32)
    # from the coarse grid to every pixel: grid point k stands at pixel k * STEP
    m = np.array([[STEP, 0, 0], [0, STEP, 0]], np.float64)
    mx, my = (cv2.warpAffine(at[..., c], m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) for c in (0, 1))
    k = g["f"] / p.focal
    src = p.img if k >= 0.95 else cv2.GaussianBlur(p.img, (0, 0), 0.5 * math.sqrt(1 / k ** 2 - 1))
    interp = cv2.INTER_CUBIC if k >= 0.95 else cv2.INTER_LINEAR
    planes = [cv2.remap(np.ascontiguousarray(src[..., c]), mx, my, interp, borderMode=cv2.BORDER_CONSTANT)
              for c in range(src.shape[2])]
    img = cv2.merge(planes)
    good = cv2.erode(p.cover.astype(np.uint8), np.ones((5, 5), np.uint8), borderType=cv2.BORDER_CONSTANT, borderValue=0)
    mask = cv2.remap(good.astype(np.float32), mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT) > 0.999
    dist = cv2.distanceTransform(np.pad(good, 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
    feather = cv2.remap(dist, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    weight = cv2.remap(p.weight.astype(np.float32), mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    img[~mask] = 0
    return {"y0": y0, "x0": x0, "img": img, "mask": mask, "feather": np.where(mask, feather, 0), "weight": weight}


def _sky_of(ps: list[Panel], g: dict) -> WCS | None:
    """The mosaic's own plate solve, from a panel that has one; None when none has."""
    p = next((p for p in ps if p.wcs is not None), None)
    if p is None:
        return None
    h, w = p.shape
    xy = np.array([[x, y] for x in np.linspace(0, w - 1, 7) for y in np.linspace(0, h - 1, 7)])
    here, sky = p.directions(xy), _of_sky(p.wcs.pix2world(xy))
    # a mirrored picture's directions are the sky's in a mirror
    best = min((np.array([1.0, 1.0, s]) for s in (1, -1)),
               key=lambda s: np.abs(here * s @ turn_between(here * s, sky).T - sky).max())
    turn = turn_between(here * best, sky)

    def sky_at(x, y):
        return _rays(g, np.asarray(x, float), np.asarray(y, float)) * best @ turn.T
    c = _to_sky(sky_at([g["at"][0]], [g["at"][1]]))[0]
    flat = WCS(c[0], c[1], g["at"][0] + 1, g["at"][1] + 1, np.eye(2))
    e = flat.world2pix(_to_sky(sky_at(g["at"][0] + np.array([100.0, 0]), g["at"][1] + np.array([0, 100.0])))) - g["at"]
    return WCS(c[0], c[1], g["at"][0] + 1, g["at"][1] + 1, e.T / 100)


# --------------------------------------------------------------------------------------------- brightness

def _by_stars(ps: list[Panel], rows: list[dict], label: str, rep) -> np.ndarray:
    """What to multiply each panel by so that the stars they share are as bright in all. Also looks whether the ratio
    changes along an overlap, which a flat that doesn't fit its panel does."""
    n = len(ps)
    eq, rhs = [np.eye(n)[0]], [0.0]
    for r in rows:
        i, j = (next(k for k, p in enumerate(ps) if p.name == name) for name in r["panels"])
        a, b = ps[i], ps[j]
        at = r["at"][~a.stars["sat"][r["at"][:, 0]] & ~b.stars["sat"][r["at"][:, 1]]]
        at = at[np.argsort(-b.stars["flux"][at[:, 1]], kind="stable")][:200]           # as matched_flux orders them
        fa, fb = _stars.matched_flux(a.img.mean(axis=2), a.stars, b.img.mean(axis=2), b.stars, at, b.focal / a.focal, n=200)
        if len(fa) != len(at):
            continue
        ok = np.isfinite(fa) & np.isfinite(fb) & (fa > 0) & (fb > 0)
        if ok.sum() < 3:
            continue
        ratio = np.log(fb[ok] / fa[ok])
        mid = np.median(ratio)
        r["brightness_ratio"] = round(float(np.exp(mid)), 4)
        eq.append(np.eye(n)[i] - np.eye(n)[j])
        rhs.append(mid)
        change = _along(a.xy[at[ok, 0]], ratio)
        if change is not None:
            r["change_along_overlap"] = round(change, 3)
            if change > FLAT_WARN:
                rep.warning(f"{label}: {a.name} and {b.name}: their stars' brightness ratio changes by {100 * change:.0f} % along the "
                            "overlap: a flat may not fit its panel (another focus or filter, or no flat), and the seam may show")
    return np.exp(np.linalg.lstsq(np.array(eq), np.array(rhs), rcond=None)[0])


def _along(xy: np.ndarray, ratio: np.ndarray) -> float | None:
    """How much the ratio of two panels' stars changes from one end of their overlap to the other, by a straight slope;
    None with too few stars to tell, 0 when it isn't clear of their scatter."""
    if len(xy) < 20:
        return None
    a = np.column_stack([np.ones(len(xy)), (xy - xy.mean(axis=0)) / np.maximum(np.ptp(xy, axis=0), 1)])
    use = np.ones(len(xy), bool)
    for _ in range(4):
        fit = np.linalg.lstsq(a[use], ratio[use], rcond=None)[0]
        off = ratio - a @ fit
        spread = max(1.4826 * float(np.median(np.abs(off[use]))), 1e-3)
        use = np.abs(off) < 4 * spread
    change = float(np.abs(fit[1:]).max())
    return change if change > 3 * spread * math.sqrt(12 / use.sum()) else 0.0


# --------------------------------------------------------------------------------------------- the whole

def assemble(ps: list[Panel], label: str, rep) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict]:
    """The mosaic of the panels: (picture, where it has data, its weight, the report)."""
    from . import across
    ps.sort(key=lambda p: -p.depth)
    _attitudes(ps, rep, label)
    rows = _settle(ps, label, rep)
    _alone(ps, rows, label, rep)
    g = _map(ps)
    smaller = 1.0
    while not (room := across._fits_in_memory(g["shape"]))[0] and smaller > 0.25:
        smaller /= 2
        g = _half(g, 0.5)
    if smaller < 1:
        rep.warning(f"{label}: the mosaic is made at {smaller:g} of the panels' image scale: the whole one wouldn't fit in memory "
                    f"({room[1] or 'at full size'})")
    gains = _by_stars(ps, rows, label, rep)
    levels = int(max(1, min(6, math.floor(math.log2(max(8, min(g["shape"])) / 16)))))
    placed = {}
    for k, p in enumerate(ps):
        placed[k] = _draw(p, g, g["boxes"][k], 1 << levels)
        placed[k]["img"] *= np.float32(gains[k])
        placed[k]["weight"] = placed[k]["weight"] * np.float32(p.depth / gains[k] ** 2)
        p.img = None                                         # (drawn: no longer needed)
    before = _mosaic.seam_report(placed, g["shape"])
    bright = _mosaic.match_brightness(placed, g["shape"], 0, model="gradient")
    _mosaic._apply_brightness(placed, g["shape"], bright)
    after = _mosaic.seam_report(placed, g["shape"], scale=_mosaic._seam_scale(placed, g["shape"], before))
    depth = np.zeros(g["shape"], np.float32)
    for q in placed.values():
        h, w = q["mask"].shape
        sl = np.s_[q["y0"]:q["y0"] + h, q["x0"]:q["x0"] + w]
        part = depth[sl]
        np.maximum(part, np.where(q["mask"], q["weight"], 0)[:part.shape[0], :part.shape[1]], out=part)
    img, cover = _mosaic.blend(placed, g["shape"], levels=levels)
    img[~cover] = 0
    seams = [{"panels": [ps[s["i"]].name, ps[s["j"]].name], "step": s["step"]} for s in after]
    for s in after:
        if s["flag"]:
            rep.warning(f"{label}: a step of {100 * s['step']:.1f} % of the picture's range is left where {ps[s['i']].name} meets "
                        f"{ps[s['j']].name}")
    wcs = _sky_of(ps, g)
    info = {"panels": [{"name": p.name, "placed_by": "plate solve" if p.by_sky else "stars", "brightness": round(float(gains[k]), 4)}
                       for k, p in enumerate(ps)],
            "overlaps": [{k: v for k, v in r.items() if k != "at"} for r in rows], "seams": seams,
            "shape": list(g["shape"]), "size": smaller, "scale_arcsec_px": round(math.degrees(1) * 3600 / g["f"], 4)}
    return img, cover, depth, {**info, "wcs": wcs}


# --------------------------------------------------------------------------------------------- from stacks to the mosaic

def _place_of(e: dict) -> tuple[tuple | None, float | None]:
    """Where a stack points (RA, Dec) and its field's short side (degrees): by its plate solve, or else by what its frames'
    headers say (manifest.csv)."""
    d = Path(e["dir"])
    try:
        rep = json.loads(layout.at(d, "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        rep = {}
    sky = rep.get("sky") or {}
    if sky.get("wcs"):
        with np.load(layout.at(d, "maps.npz")) as m:
            side = min(m["coverage"].shape)
        return (sky["centre_ra_deg"], sky["centre_dec_deg"]), side * sky["scale_arcsec_px"] / 3600
    try:
        with open(layout.at(d.parent.parent, "manifest.csv"), newline="", encoding="utf-8") as fh:
            rows = [r for r in csv.DictReader(fh) if r.get("group") == e["group"] and r.get("cls") == "light"]
    except OSError:
        rows = []

    def mid(k, around=0.0):
        v = np.array([float(r[k]) for r in rows if r.get(k) not in (None, "", "nan")])
        if around and len(v):
            v = (v - v[0] + around / 2) % around + v[0] - around / 2                   # (RA goes round past 0 h)
        return float(np.median(v)) if len(v) else None
    ra, dec, side = mid("ra_deg", 360.0), mid("dec_deg"), mid("field_deg")
    return ((ra, dec) if ra is not None and dec is not None else None), side


def grouped(entries: list[dict]) -> list[list[dict]]:
    """The stacks of each panel: those that point at the same place, or whose group names the same panel."""
    from astrocore import pointings
    at = [_place_of(e) for e in entries]
    if all(p is not None for p, _ in at) and any(side for _, side in at):
        near = pointings.SAME_PLACE * float(np.median([side for _, side in at if side]))
        return [[entries[i] for i in c] for c in pointings.clusters([p for p, _ in at], near)]
    by_name: dict = {}
    for e in entries:
        by_name.setdefault(pointings.named(e["group"]), []).append(e)
    return [by_name[k] for k in sorted(by_name, key=lambda k: -1 if k is None else k)]


def _panel_of(name: str, r: dict, stacks: list[dict]) -> Panel:
    """A panel from its integration's folder. Without a plate solve or gear, its image scale is the one that its frames'
    headers give (the pixel size and the focal length)."""
    from . import across
    d = across.field_of(r)
    m = _render.load_npz(layout.at(d["out"], "maps.npz"))
    cover, weight = m["covered"].astype(bool), m["weight"].astype(np.float32)
    img = np.where(cover[..., None], np.nan_to_num(d["img"]), 0).astype(np.float32)
    noise = across._own_noise(img.mean(axis=2), cover)
    sides = [side for _, side in map(_place_of, stacks) if side]
    scale = d["scale"] or (float(np.median(sides)) * 3600 / min(cover.shape) if sides else None)
    return Panel(name, img, cover, weight, scale, d["wcs"], 1 / max(noise, 1e-12) ** 2, r)


def integrate(optics: str, entries: list[dict], out: Path, settings: dict, rep) -> dict:
    """integrate_optics for a target taken in panels: each panel's stacks combined by themselves (in out/panels), and the
    panels joined into one picture, written as an integration is. With one panel it is integrate_optics."""
    from .integrate import integrate_optics
    groups = grouped(entries)
    if len(groups) < 2:
        rep.info(f"{optics}: all stacks point at one place: no mosaic to make")
        return integrate_optics(optics, entries, out, settings, rep)
    names = [f"panel {n}" for n in range(1, len(groups) + 1)]
    plain = {**settings, "integrate": {**settings["integrate"], "outputs": {"tiff16": False, "float32": True, "fits": True}}}
    made = [integrate_optics(f"{optics} {n}", g, out / "panels" / n.replace(" ", ""), plain, rep) for n, g in zip(names, groups, strict=True)]
    good = [(n, r) for n, r in zip(names, made, strict=True) if r["status"] == "ok"]
    try:
        if len(good) < 2:
            raise NoPlace(f"{optics}: no mosaic: only {len(good)} of its {len(names)} panels could be combined")
        img, cover, depth, info = assemble([_panel_of(n, r, groups[names.index(n)]) for n, r in good], optics, rep)
    except NoPlace as e:
        best = max(range(len(names)), key=lambda k: made[k].get("total_exposure_s", 0))
        rep.warning(f"{e}. The picture shows {names[best]} alone, the one with the longest exposure")
        return integrate_optics(optics, groups[best], out, settings, rep)
    used = {p["name"] for p in info["panels"]}
    info["left_out"] = [n for n in names if n not in used]
    return _write(optics, {n: r for n, r in good if n in used}, img, cover, depth, info, out, settings, rep)


def _write(optics: str, made: dict[str, dict], img, cover, depth, info: dict, out: Path, settings: dict, rep) -> dict:
    """The mosaic as integrate writes one optics' integration, so that finish takes it like any other."""
    from astrocore.chart import sky_record, wcs_header
    ins = settings["integrate"]
    outs = ins["outputs"]
    wcs = info.pop("wcs")
    reports = {n: json.loads(layout.at(r["out"], "report.json").read_text(encoding="utf-8")) for n, r in made.items()}
    stacks = [{**s, "panel": n} for n, q in reports.items() for s in q["stacks"]]
    total = sum(q["total_exposure_s"] for q in reports.values())
    first = next(p["name"] for p in info["panels"])                               # the deepest: its camera and scale
    images = [_render.write_float(layout.to(out, "combined_float32.tif"), img)] if outs.get("float32", True) else []
    if outs.get("fits", True) or outs.get("xisf", False):
        keys = {"OBJECT": settings.get("_object_name"), "EXPTIME": total, "STACKCNT": sum(s["frames"] for s in stacks),
                "PROGRAM": "deepskyproc", "NOTE": f"mosaic of {len(made)} panels", **(wcs_header(wcs) if wcs else {})}
        if outs.get("fits", True):
            images.append(_render.write_fits(layout.to(out, "combined.fits"), img, keys))
        if outs.get("xisf", False):
            images.append(_render.write_xisf(layout.to(out, "combined.xisf"), img, keys))
    top = float(np.percentile(depth[cover], 99)) if cover.any() else 1.0
    np.savez_compressed(layout.to(out, "maps.npz"), weight=np.clip(depth / max(top, 1e-30), 0, 4).astype(np.float16), covered=cover)
    pv = _render.previews(img, cover, settings["render"], out, "preview", ins["jpeg_quality"], outs.get("tiff16", True))
    images += pv["images"]
    report = {"optics": optics, "reference": reports[first]["reference"], "stacks": stacks,
              "left_out": [{**s, "panel": n} for n, q in reports.items() for s in q["left_out"]], "total_exposure_s": total,
              "frames": sum(q["frames"] for q in reports.values()), "white_balance_preview": pv["white_balance"], "mosaic": info,
              "stack_scale_arcsec_px": info["scale_arcsec_px"]}
    if wcs is not None:
        report["sky"] = sky_record(wcs, img.shape[:2], "mosaic")
    write_json(layout.to(out, "report.json"), report)
    h, w = img.shape[:2]
    rep.info(f"{optics}: mosaic of {len(made)} panels, {w} x {h} px, {total / 60:.1f} min in all")
    return {"status": "ok", "optics": optics, "stacks": len(stacks), "left_out": len(report["left_out"]),
            "total_exposure_s": total, "images": images, "out": str(out), "reference_dir": str(out)}
