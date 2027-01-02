"""The finished diamond-ring pictures (#1103): a contact photograph's ring, with its beads and glare, on the HDR
corona.

One for each contact that was photographed with the ring showing. A single exposure that keeps the ring small shows
little of the corona, and the HDR corona has no ring. Here the photograph that shows the ring best is placed on the
corona, with the corona and the Moon as they stood at its moment (contacts.contact_look). The result joins photographs
taken at different times, which the report, the log and a note in the details folder say.
"""
from __future__ import annotations

import math
from pathlib import Path

import cv2
import numpy as np

from astrocore import layout as _layout

from . import imaging as im
from . import render as rd
from .contacts import contact_look

RING_SIZE = 0.12               # the blown-out part's best size: its radius over the Moon's
GLARE_KEEP = (0.4, 9.0, 1.3)   # how far from the bead its glare shows, Moon radii: the first, plus the second times the
                               # ring's size, at most the third; in full up to a fifth of that
RING_RANGE = (0.02, 0.45)      # smaller: no ring to show; larger: it hides the Moon
UNCOVERED = 0.12               # how far inside the HDR's Moon a contact's Moon may leave the corona open, Moon radii
STANDS_OUT = (1.6, 2.2)        # in the noisy strip there, what is this many times brighter than the corona is a prominence


def ring_size(row: dict, r_moon: float) -> float:
    """The radius of a disc as large as a contact frame's saturated part, over the Moon's radius (raw pixels)."""
    from .hdr import _f
    area = _f(row.get("sat_frac"), 0.0) * _f(row.get("width"), 0.0) * _f(row.get("height"), 0.0)
    return math.sqrt(max(area, 0.0) / math.pi) / r_moon


def choose(rows: list[dict], t_mid: float, r_moon: float) -> dict[str, dict]:
    """The photograph for each contact ("C2", "C3"): the one whose blown-out part is nearest RING_SIZE, none when
    all are out of RING_RANGE. r_moon in raw pixels."""
    from .hdr import _f
    best: dict = {}
    for row in rows:
        size = ring_size(row, r_moon)
        if RING_RANGE[0] <= size <= RING_RANGE[1]:
            name = "C2" if _f(row.get("t_rel_s"), 0.0) < t_mid else "C3"
            miss = abs(math.log(size / RING_SIZE))
            if name not in best or miss < best[name][0]:
                best[name] = (miss, row)
    return {k: v[1] for k, v in sorted(best.items())}


def _photo_on_grid(row: dict, cal, wb, at, moon, turn_deg: float, shape) -> tuple[np.ndarray, ...]:
    """A photograph per second of exposure at ISO 100, white-balanced, its raw level (0..1) and where it has data, on
    the picture's grid of half-size pixels: its Moon (at) laid on `moon`, turned back by turn_deg."""
    from .hdr import _f, load_calibrated
    iso, exp = int(_f(row["iso"], 100)), _f(row["exposure_s"])
    img, (_sat, outside), meta, lv = load_calibrated(row["path"], iso, exp, cal, split=True, level=True)
    rgb = im.superpixel_rgb(img, meta["cfa"]).astype(np.float32) / (exp * iso / 100.0) * np.asarray(wb, np.float32)
    h, w = rgb.shape[:2]
    level = im.level_to_rgb_grid(lv, False)[:h, :w].astype(np.float32)
    good = (~im.mask_to_rgb_grid(outside, False)[:h, :w]).astype(np.float32)
    a = math.radians(turn_deg)
    rot = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    m = np.hstack([rot, (np.array(at) - rot @ np.array(moon))[:, None]]).astype(np.float32)      # picture -> photograph
    size, flags = (shape[1], shape[0]), cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    return (cv2.warpAffine(rgb, m, size, flags=flags), cv2.warpAffine(level, m, size, flags=flags, borderValue=1),
            cv2.warpAffine(good, m, size, flags=flags) > 0.999)


def recorded(hdr: np.ndarray, hv: np.ndarray, centre, r_moon: float) -> np.ndarray:
    """Where the HDR (hv: where it has data) holds more than noise, from just outside its Moon inward.

    At a contact the Moon stands to one side of where the HDR's stood, and the corona it leaves open there was
    photographed by the first or last exposures alone. When those are the shortest, that strip is mostly noise, and
    it was drawn as coloured specks along the limb (#1196). In each direction the HDR ends where the noise begins, as
    it is found next to the HDR's own disk (render.fill_limb_noise)."""
    reach = max(12, int(math.ceil(rd.LIMB_REACH * r_moon)))
    n = max(int(round(2 * math.pi * r_moon)), 720)
    th, d = np.arange(n) * 2 * np.pi / n, np.arange(-UNCOVERED * r_moon, 1.6 * reach + 1)
    mx = (centre[0] + np.cos(th)[:, None] * (r_moon + d)[None]).astype(np.float32)
    my = (centre[1] + np.sin(th)[:, None] * (r_moon + d)[None]).astype(np.float32)
    pol = cv2.remap(np.where(hv[..., None], hdr, 0).astype(np.float32), mx, my, cv2.INTER_NEAREST,
                    borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    ends = rd._limb_noise_depth(pol, d, reach, r_moon)
    yy, xx = np.indices(hv.shape, np.float32)
    dist = np.hypot(xx - centre[0], yy - centre[1]) - r_moon
    a = (np.arctan2(yy - centre[1], xx - centre[0]) % (2 * np.pi)) * n / (2 * np.pi)
    return hv & (dist >= np.interp(a, np.arange(n + 1), np.append(ends, ends[0])))


def uncover(hdr: np.ndarray, hv: np.ndarray, centre, r_moon: float) -> np.ndarray:
    """The HDR corona with the ring filled in that a contact's Moon leaves open inside the HDR's own: where nothing was
    recorded, and where only noise was (recorded). The noisy strip is drawn from the corona outside, leaving the
    prominences out, or each would be carried on over it as a red bar; then they are put back as they were recorded, noise
    or not. Only the last pixels, which no photograph shows, carry on whatever is next to them."""
    from .realtime import fill_inward
    clean = recorded(hdr, hv, centre, r_moon)
    share = cv2.GaussianBlur(hv.astype(np.float32), (0, 0), 1.5)
    soft = cv2.GaussianBlur(np.where(hv[..., None], hdr, 0), (0, 0), 1.5) / np.maximum(share, 1e-3)[..., None]
    red = (soft[..., 0] > 1.25 * soft[..., 1]) & (rd.radius_map(hv.shape, centre) < 1.15 * r_moon)
    red = cv2.dilate(red.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    fill = fill_inward(hdr, clean & ~red, centre, r_moon)
    out = (soft / np.maximum(fill, 1e-6))[..., :2].max(axis=-1)               # red, or the brightness
    keep = hv * (share > 0.7) * rd._smooth01((out - STANDS_OUT[0]) / (STANDS_OUT[1] - STANDS_OUT[0]))
    n, which, stats, _c = cv2.connectedComponentsWithStats(((keep > 0) | clean).astype(np.uint8))
    keep *= (stats[:, cv2.CC_STAT_AREA] >= max(12, (0.012 * r_moon) ** 2))[which]          # a few pixels are noise
    keep = np.where(clean, 1.0, keep)[..., None]
    out = (keep * hdr + (1 - keep) * fill).astype(np.float32)
    return fill_inward(out, hv, centre, r_moon)


def draw(photo, level, cov, hdr, hv, alpha, natural, params, centre, r_moon: float, moon, size: float) -> np.ndarray:
    """The picture (RGB 0..1): the photograph, already in the HDR's brightness units, on the HDR corona. natural: the
    finished natural look on the same grid, whose local contrast the picture takes over where the corona shows. size:
    the ring's (ring_size): a large one's glare reaches further."""
    from .realtime import filled_ring
    rr = rd.radius_map(hv.shape, centre).astype(np.float32)
    hole = ~hv & (rr < 1.25 * r_moon)
    if hole.any() and hv.any():
        hdr = uncover(hdr, hv, centre, r_moon)
        hv = hv | hole
    alpha = np.where(filled_ring(hole), 1.0, alpha).astype(np.float32)
    tone_r = np.maximum(rr, r_moon + 1)
    st = {"hdr_max": float(np.percentile(im.luminance(hdr)[hv], 99.9)), "params": params, "alpha": alpha}
    w = rd._smooth01((level - 0.01) / 0.04)
    reach = min(GLARE_KEEP[0] + GLARE_KEEP[1] * size, GLARE_KEEP[2])
    y = contact_look(photo, hdr, hv, level, cov, w, st, moon, tone_r, (0.2 * reach, reach))
    if natural is not None:
        plain = im.luminance(rd.apply_natural(hdr, params, tone_r)) * alpha
        gain = np.clip((im.luminance(natural) + 0.03) / (plain + 0.03), 0.5, 2.0)
        past = rd._smooth01((rr / r_moon - 1.005) / 0.03)          # not at the edge of the look's own black Moon
        past = past * (1 - rd._smooth01((y.max(axis=-1) - 0.85) / 0.15))      # nor on the bead: it is white
        y = y * (1 + (gain - 1) * past)[..., None]
    return np.clip(y, 0, 1)


def make(rad_wb, valid, qm: dict, natural, center, r_moon: float, crop, norm: float, src: dict, wb, hs: dict,
         t_mid: float, out: Path, rep) -> dict:
    """Make the pictures and return their entry for the report, {} when no contact was photographed with a ring. src:
    what the contact pictures use, with "place" (time -> the Moon on the output grid and the field's turn, degrees)
    and "factors" (each totality run's time and exposure factor)."""
    from .hdr import _f
    from .render import _contact_places, write_jpeg, write_tiff16
    rows = [r for rs in src["runs"].values() for r in rs]
    k = 2 if src["full"] else 1                                   # the pictures are made on half-size pixels
    chosen = choose(rows, t_mid, r_moon * (1 if src["full"] else 2)) if src.get("place") else {}
    if not chosen:
        return {}
    h, w = valid.shape[0] // k, valid.shape[1] // k
    half = lambda a: cv2.resize(a[:h * k, :w * k].astype(np.float32), (w, h), interpolation=cv2.INTER_AREA)  # noqa: E731
    grid = lambda p: ((p[0] + 0.5) / k - 0.5, (p[1] + 0.5) / k - 0.5)       # noqa: E731
    hdr, hv = half(rad_wb), half(valid) > 0.999
    hdr[~hv] = 0
    centre, r = grid(center), r_moon / k
    q = {"alpha": half(qm["alpha"])}
    params = rd.natural_params(hdr, hv, hs, centre, r, q)
    look = None if natural is None else half(natural)
    places = _contact_places(src["runs"], src["cal_dir"], r_moon, src["full"])
    ys, xs = (slice(None if c.start is None else c.start // k, None if c.stop is None else c.stop // k) for c in crop)
    done: dict = {}
    for name, row in chosen.items():
        if row["path"] not in places:
            continue
        t = _f(row.get("t_rel_s"), 0.0)
        at, turn = src["place"](t)
        moon = (*grid(at), r)
        near = min(src["factors"], key=lambda f: abs(f["t"] - t))
        photo, level, cov = _photo_on_grid(row, src["cal_dir"], wb, grid(places[row["path"]]), moon[:2], turn, (h, w))
        size = ring_size(row, r_moon * (1 if src["full"] else 2))
        pic = draw(photo / (near["factor"] * norm), level, cov, hdr, hv, q["alpha"], look, params, centre, r, moon,
                   size)[ys, xs]
        base = _layout.beside(out, f"diamond_ring_{name}.tif", True)
        files = []
        if hs["outputs"]["tiff16"]:
            files.append(write_tiff16(base.with_suffix(".tif"), pic))
        if hs["outputs"]["jpeg"]:
            files.append(write_jpeg(base.with_suffix(".jpg"), pic, hs["jpeg_quality"]))
        done[name] = {"photograph": Path(row["path"]).name, "exposure_s": _f(row["exposure_s"]), "t_s": t,
                      "ring_radius": round(size, 3), "files": files}
        rep.info(f"diamond ring {name}: the ring of {done[name]['photograph']} on the HDR corona")
    if done:
        note = ["# Diamond ring pictures", "",
                "Each joins photographs taken at different moments: the ring, its beads and its glare are from one",
                "photograph, and the corona is the HDR picture made from all of totality's.", ""]
        note += [f"- `diamond_ring_{n}`: the ring of {d['photograph']} ({d['exposure_s']:g} s)" for n, d in done.items()]
        _layout.beside(out, "diamond_ring.md", True).write_text("\n".join(note) + "\n", encoding="utf-8")
    return done
