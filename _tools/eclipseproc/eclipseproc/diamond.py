"""The finished diamond-ring pictures (#1103): a contact photograph's ring, with its beads and glare, on the HDR
corona.

One for each contact that was photographed with the ring showing. A single exposure that keeps the ring small shows
little of the corona, and the HDR corona has no ring. Here the photograph that shows the ring best is placed on the
corona, with the corona and the Moon as they stood at its moment (contacts.contact_look). The result joins photographs
taken at different times, which the report, the log and a note beside the pictures say.
"""
from __future__ import annotations

import math
from pathlib import Path

import cv2
import numpy as np

from . import imaging as im
from . import render as rd
from .contacts import contact_look

RING_SIZE = 0.12               # the blown-out part's best size: its radius over the Moon's
GLARE_KEEP = (0.4, 9.0, 1.3)   # how far from the bead its glare shows, Moon radii: the first, plus the second times the
                               # ring's size, at most the third; in full up to a fifth of that
RING_RANGE = (0.02, 0.45)      # smaller: no ring to show; larger: it hides the Moon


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


def draw(photo, level, cov, hdr, hv, alpha, natural, params, centre, r_moon: float, moon, size: float) -> np.ndarray:
    """The picture (RGB 0..1): the photograph, already in the HDR's brightness units, on the HDR corona. natural: the
    finished natural look on the same grid, whose local contrast the picture takes over where the corona shows. size:
    the ring's (ring_size): a large one's glare reaches further."""
    from .realtime import fill_inward, filled_ring
    rr = rd.radius_map(hv.shape, centre).astype(np.float32)
    hole = ~hv & (rr < 1.25 * r_moon)
    if hole.any() and hv.any():
        hdr = fill_inward(hdr, hv, centre, r_moon)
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
        base = out / f"diamond_ring_{name}"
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
        (out / "diamond_ring.md").write_text("\n".join(note) + "\n", encoding="utf-8")
    return done
