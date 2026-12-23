"""The sunspot report (#322): spots and groups counted, a relative sunspot number, where each group lies
on the Sun, and a labelled picture.

1. photosphere  the disc's own brightness at each distance from its centre (the median of each ring,
                which spots don't move), times a smooth correction for uneven light across the disc
                (the median over large blocks); the stack, lightly smoothed to the size of a granule so
                the granulation's dark lanes don't pass for spots, is divided by it
2. spots        what is darker than SPOT_LEVEL of the photosphere around it (lower on a mottled disc:
                NOISE_K times its own spread below it) is a spot's penumbra (or a pore), what is darker
                than UMBRA_LEVEL its umbra; each umbra counts as a spot, and so
                does a penumbra with none. The outer ring (beyond EDGE of the radius) is left out: the
                limb is too dark and foreshortened there to tell a spot from the limb
3. groups       spots within GROUP_DEG of each other on the Sun (one after another) form one group;
                R = 10 x groups + spots (Wolf's relative sunspot number, with no observer's factor)
4. positions    each group's heliographic latitude and Carrington longitude and its distance from the
                central meridian, from where it sits on the disc and the Sun's P, B0 and L0 (the picture
                turned to the Sun's north first); without them, only where it sits on the disc
5. picture      the finished picture with each group circled and numbered (spots.png / .jpg)

Areas are in millionths of the Sun's visible hemisphere (MSH), corrected for the foreshortening.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

SPOT_LEVEL = 0.86       # darker than this share of the photosphere around it: a spot (its penumbra) or a pore
UMBRA_LEVEL = 0.55      # ... and darker than this: its umbra
EDGE = 0.95             # spots further out than this share of the radius aren't counted
GROUP_DEG = 10.0        # spots this close on the Sun (degrees of arc, one after another) are one group
MIN_SPOT_SHARE = 1 / 600  # a spot is at least this wide (a share of the radius; about 3 arcseconds)
NOISE_K = 5.0           # ... and darker than the photosphere by this many times its own mottling (granulation
                        # the smoothing leaves, noise), so a rough disc doesn't fill with made-up spots


def _granule_sigma(r: float) -> float:
    """The smoothing that takes out the granulation (a granule is about 1/700 of the radius)."""
    return max(0.8, r / 600.0)


def photosphere_ratio(lum: np.ndarray, fit: dict, exclude: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """The stack's brightness as a share of the photosphere around it, and the part of the disc where
    spots are looked for (inside EDGE of the radius, not `exclude`)."""
    lum = np.asarray(lum, np.float32)
    h, w = lum.shape
    r = float(fit["r"])
    v = cv2.GaussianBlur(lum - float(fit.get("sky", 0.0)), (0, 0), _granule_sigma(r))
    rho = np.hypot(np.arange(w, dtype=np.float32)[None, :] - fit["cx"],
                   np.arange(h, dtype=np.float32)[:, None] - fit["cy"]) / r
    disc = rho < EDGE
    if exclude is not None:
        disc &= ~np.asarray(exclude, bool)
    # the median of each ring (rings about r/60 wide), interpolated to every pixel
    nb = max(8, int(EDGE * min(60.0, r / 3.0)))
    ring = np.minimum((rho / EDGE * nb).astype(np.int32), nb)
    prof = np.full(nb + 1, np.nan, np.float32)
    for k in range(nb):
        sel = disc & (ring == k)
        if sel.sum() >= 20:
            prof[k] = float(np.median(v[sel]))
    ok = np.isfinite(prof[:nb])
    if not ok.any():
        return np.ones_like(v), np.zeros_like(disc)
    centres = (np.arange(nb) + 0.5) / nb * EDGE
    model = np.interp(np.minimum(rho, EDGE), centres[ok], prof[:nb][ok]).astype(np.float32)
    ratio = v / np.maximum(model, 1e-9)
    # light uneven across the disc (thin cloud, a gradient): the median ratio over large blocks, smoothed
    ratio *= 1.0 / _uneven_light(ratio, disc, r)
    return ratio, disc


def _uneven_light(ratio: np.ndarray, disc: np.ndarray, r: float) -> np.ndarray:
    """The large-scale brightness left over across the disc (1 where it is even)."""
    h, w = ratio.shape
    b = max(8, int(r / 4))
    gh, gw = -(-h // b), -(-w // b)
    grid = np.ones((gh, gw), np.float32)
    for i in range(gh):
        for j in range(gw):
            sl = (slice(i * b, (i + 1) * b), slice(j * b, (j + 1) * b))
            sel = disc[sl]
            if sel.sum() >= 0.25 * sel.size:
                grid[i, j] = float(np.median(ratio[sl][sel]))
    grid = cv2.GaussianBlur(grid, (0, 0), 1.0) if min(gh, gw) > 2 else grid
    big = cv2.resize(grid, (gw * b, gh * b), interpolation=cv2.INTER_LINEAR)[:h, :w]
    return np.where(disc, np.clip(big, 0.5, 2.0), 1.0).astype(np.float32)


def spot_level(ratio: np.ndarray, disc: np.ndarray) -> tuple[float, float]:
    """The level below which a spot starts: SPOT_LEVEL, or lower on a mottled disc (NOISE_K times the
    photosphere's own spread below it); and that spread (robust, from the median absolute deviation)."""
    v = ratio[disc][::max(1, int(disc.sum()) // 400_000)]
    if v.size < 100:
        return SPOT_LEVEL, 0.0
    med = float(np.median(v))
    spread = 1.4826 * float(np.median(np.abs(v - med)))
    return min(SPOT_LEVEL, 1.0 - NOISE_K * spread), spread


def find_spots(lum: np.ndarray, fit: dict, exclude: np.ndarray | None = None) -> tuple[list[dict], dict]:
    """The spots on a stack (its luminance, linear) with its limb fit: each penumbra (or pore) with its
    centre {"x", "y"} (darkness-weighted, stack pixels), area in pixels, umbrae and darkest level; and
    the levels used ({"spot", "mottling"})."""
    ratio, disc = photosphere_ratio(lum, fit, exclude)
    r = float(fit["r"])
    min_px = max(3, int(math.pi * (MIN_SPOT_SHARE * r / 2) ** 2 * 4))
    level, spread = spot_level(ratio, disc)
    pen = ((ratio < level) & disc).astype(np.uint8)
    n, lab, stats, _c = cv2.connectedComponentsWithStats(pen, connectivity=8)
    umb = ((ratio < UMBRA_LEVEL) & disc).astype(np.uint8)
    _nu, ulab, ustats, _uc = cv2.connectedComponentsWithStats(umb, connectivity=8)
    spots = []
    for k in range(1, n):
        if stats[k, cv2.CC_STAT_AREA] < min_px:
            continue
        x0, y0 = stats[k, cv2.CC_STAT_LEFT], stats[k, cv2.CC_STAT_TOP]
        sl = (slice(y0, y0 + stats[k, cv2.CC_STAT_HEIGHT]), slice(x0, x0 + stats[k, cv2.CC_STAT_WIDTH]))
        mine = lab[sl] == k
        dark = np.where(mine, 1.0 - ratio[sl], 0.0)
        ys, xs = np.nonzero(mine)
        wsum = float(dark[mine].sum()) or 1.0
        cx = x0 + float((xs * dark[ys, xs]).sum()) / wsum
        cy = y0 + float((ys * dark[ys, xs]).sum()) / wsum
        inner = np.unique(ulab[sl][mine])
        umbrae = int(sum(1 for u in inner if u and ustats[u, cv2.CC_STAT_AREA] >= 2))
        spots.append({"x": cx, "y": cy, "area_px": int(mine.sum()), "umbrae": umbrae,
                      "darkest": round(float(ratio[sl][mine].min()), 3)})
    return spots, {"spot": round(level, 3), "mottling": round(spread, 4)}


def heliographic(dx: float, dy: float, r: float, rotation_deg: float, B0_deg: float, L0_deg: float) -> dict:
    """Where a point dx, dy (pixels from the disc's centre, x right, y down, on the stack) lies on the Sun:
    latitude, Carrington longitude, distance from the central meridian (east negative) and mu (the
    cosine of its angle from the disc's centre). rotation_deg: the counter-clockwise turn that puts the
    Sun's north up (the picture is the right way round, east left)."""
    a = math.radians(rotation_deg or 0.0)
    x = (dx * math.cos(a) + dy * math.sin(a)) / r          # west, in radii
    y = -(-dx * math.sin(a) + dy * math.cos(a)) / r        # north, in radii
    rho2 = min(x * x + y * y, 1.0)
    z = math.sqrt(1.0 - rho2)                              # towards us
    b0 = math.radians(B0_deg)
    lat = math.degrees(math.asin(max(-1.0, min(1.0, y * math.cos(b0) + z * math.sin(b0)))))
    cmd = math.degrees(math.atan2(x, z * math.cos(b0) - y * math.sin(b0)))
    return {"lat_deg": lat, "lon_deg": (L0_deg + cmd) % 360.0, "cmd_deg": cmd, "mu": z}


def _sky_distance(p: dict, q: dict) -> float:
    """The angle between two points on the Sun, degrees."""
    la1, la2 = math.radians(p["lat_deg"]), math.radians(q["lat_deg"])
    dl = math.radians(p["cmd_deg"] - q["cmd_deg"])
    c = math.sin(la1) * math.sin(la2) + math.cos(la1) * math.cos(la2) * math.cos(dl)
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def _groups(spots: list[dict], close) -> list[list[int]]:
    """Spots joined into groups: any two `close` ones, one after another (single linkage)."""
    parent = list(range(len(spots)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(len(spots)):
        for j in range(i + 1, len(spots)):
            if close(spots[i], spots[j]):
                parent[root(i)] = root(j)
    out: dict[int, list[int]] = {}
    for i in range(len(spots)):
        out.setdefault(root(i), []).append(i)
    return list(out.values())


def _meridian(cmd: float) -> str:
    """A distance from the central meridian as the reports write it: E23, W05, CM."""
    d = int(round(abs(cmd)))
    return "CM" if d == 0 else f"{'E' if cmd < 0 else 'W'}{d:02d}"


def _group_entry(members: list[dict], fit: dict, r: float, pos_of) -> dict:
    """One sunspot group's entry: its spot count, area, area-weighted centre and darkest level,
    with its heliographic position (pos_of, when the Sun's orientation is known) or its place on
    the disc."""
    area = sum(s["area_msh"] for s in members)
    wts = [s["area_msh"] for s in members]
    entry = {"spots": sum(max(1, s["umbrae"]) for s in members), "area_msh": round(area, 1),
             "x": sum(s["x"] * wt for s, wt in zip(members, wts, strict=True)) / area,
             "y": sum(s["y"] * wt for s, wt in zip(members, wts, strict=True)) / area,
             "largest_msh": round(max(wts), 1), "darkest": min(s["darkest"] for s in members)}
    if pos_of is not None:
        pos = pos_of(entry)
        entry.update(lat_deg=round(pos["lat_deg"], 1), lon_deg=round(pos["lon_deg"], 1),
                     cmd_deg=round(pos["cmd_deg"], 1),
                     where=f"{'N' if pos['lat_deg'] >= 0 else 'S'}{int(round(abs(pos['lat_deg']))):02d}"
                           f"{_meridian(pos['cmd_deg'])}")
    else:
        entry["disc"] = {"x": round((entry["x"] - fit["cx"]) / r, 3), "y": round((entry["y"] - fit["cy"]) / r, 3)}
    return entry


def report(lum: np.ndarray, fit: dict, rotation_deg: float | None = None, sun: dict | None = None,
           exclude: np.ndarray | None = None) -> dict:
    """The sunspot report of a stack: {"groups", "spots", "R", "list" (one entry per group, largest first),
    "positions" (how they are given), "levels"}; {"ok": False, "reason"} when there is no limb to go by.
    sun: the Sun's {"P_deg", "B0_deg", "L0_deg"} at the capture (the picture turned by rotation_deg to its
    north); without it, or with no turn to the Sun's north, positions are on the disc only."""
    if not fit.get("ok"):
        return {"ok": False, "reason": "no limb found: spots aren't counted without the disc's size"}
    r = float(fit["r"])
    spots, used = find_spots(lum, fit, exclude)
    solar = sun is not None and rotation_deg is not None and "B0_deg" in sun and "L0_deg" in sun
    for s in spots:
        dx, dy = s["x"] - fit["cx"], s["y"] - fit["cy"]
        s["disc"] = {"x": dx / r, "y": dy / r}
        mu = math.sqrt(max(1e-3, 1.0 - min(1.0, (dx * dx + dy * dy) / (r * r))))
        s["area_msh"] = s["area_px"] / (2 * math.pi * r * r) / mu * 1e6
        if solar:
            s.update(heliographic(dx, dy, r, rotation_deg, sun["B0_deg"], sun["L0_deg"]))
    if solar:
        groups = _groups(spots, lambda p, q: _sky_distance(p, q) <= GROUP_DEG)
    else:
        lim = math.sin(math.radians(GROUP_DEG))
        groups = _groups(spots, lambda p, q: math.hypot(p["disc"]["x"] - q["disc"]["x"],
                                                        p["disc"]["y"] - q["disc"]["y"]) <= lim)
    pos_of = (lambda e: heliographic(e["x"] - fit["cx"], e["y"] - fit["cy"], r, rotation_deg,
                                     sun["B0_deg"], sun["L0_deg"])) if solar else None
    out = [_group_entry([spots[i] for i in g], fit, r, pos_of) for g in groups]
    out.sort(key=lambda e: -e["area_msh"])
    for i, e in enumerate(out, 1):
        e["number"] = i
        e["x"], e["y"] = round(e["x"], 1), round(e["y"], 1)
    g, f = len(out), sum(e["spots"] for e in out)
    return {"ok": True, "groups": g, "spots": f, "R": 10 * g + f, "list": out,
            "positions": ("heliographic (latitude, Carrington longitude, from the central meridian: E east, "
                          "W west)") if solar else
                         ("on the disc only (x right, y down, in radii of the stack): the Sun's north or the "
                          "capture time isn't known"),
            "levels": {**used, "umbra": UMBRA_LEVEL, "edge": EDGE, "group_deg": GROUP_DEG}}


def to_final(x: float, y: float, fit: dict, rotation_deg: float | None,
             crop: dict | None) -> tuple[float, float] | None:
    """Where a stack pixel lands on the finished picture (turned about the disc's centre and cropped
    square around a whole disc, as orient.rotate_crop does), or None when that can't be told (a part
    of the disc, turned)."""
    a = math.radians(rotation_deg or 0.0)
    dx, dy = x - fit["cx"], y - fit["cy"]
    rx, ry = dx * math.cos(a) + dy * math.sin(a), -dx * math.sin(a) + dy * math.cos(a)
    if crop:
        half = crop["size"] // 2
        ccx, ccy = crop["disc_centre"]
        # the crop starts at the rounded centre less half (pad or not, the same place on the disc)
        return half + (ccx - round(ccx)) + rx, half + (ccy - round(ccy)) + ry
    if not rotation_deg:
        return x, y
    return None


def labelled(final: np.ndarray, rep: dict, fit: dict, rotation_deg: float | None,
             crop: dict | None) -> np.ndarray | None:
    """The finished picture (0..1) with each group circled and numbered, in 8 bits; None when the
    groups' places on it can't be told."""
    img = np.clip(np.asarray(final, np.float32), 0, 1)
    img = (img * 255 + 0.5).astype(np.uint8)
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    h, w = img.shape[:2]
    scale = max(0.4, min(h, w) / 1500.0)
    thick = max(1, int(round(2 * scale)))
    for e in rep.get("list", []):
        at = to_final(e["x"], e["y"], fit, rotation_deg, crop)
        if at is None:
            return None
        cx, cy = int(round(at[0])), int(round(at[1]))
        rad = int(round(max(12 * scale, fit["r"] * math.sqrt(e["area_msh"] * 2e-6) * 2.5)))
        cv2.circle(img, (cx, cy), rad, (40, 200, 255), thick, cv2.LINE_AA)
        label = str(e["number"])
        (tw, th), _b = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.9 * scale, thick)
        tx, ty = min(w - tw - 2, cx + rad + 4), max(th + 2, cy - rad)
        cv2.putText(img, label, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.9 * scale, (0, 0, 0), thick + 2, cv2.LINE_AA)
        cv2.putText(img, label, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.9 * scale, (40, 200, 255), thick, cv2.LINE_AA)
    line = f"{rep['groups']} groups, {rep['spots']} spots, R = {rep['R']}"
    cv2.putText(img, line, (int(10 * scale) + 2, h - int(12 * scale)), cv2.FONT_HERSHEY_SIMPLEX, 0.8 * scale,
                (0, 0, 0), thick + 2, cv2.LINE_AA)
    cv2.putText(img, line, (int(10 * scale) + 2, h - int(12 * scale)), cv2.FONT_HERSHEY_SIMPLEX, 0.8 * scale,
                (230, 230, 230), thick, cv2.LINE_AA)
    return img
