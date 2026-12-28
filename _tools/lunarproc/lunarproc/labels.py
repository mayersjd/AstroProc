"""The named features near the terminator (#325): the ones the Sun has just risen or is about to set on at the
capture's time (astrocore.moonfeatures, from the colongitude and the subsolar latitude the report gives); and,
optionally, the finished picture with them named (final_labels.jpg), placed by the libration and the axis.
"""
from __future__ import annotations

import math

import numpy as np
from astrocore.moonfeatures import MOON_RADIUS_KM, near_terminator, plain  # noqa: F401 (near_terminator: pipeline.py)

YELLOW = (0, 210, 255)      # the labels' colour (BGR)


def picture_xy(feature: dict, centre: tuple[float, float], r_px: float, orientation: str, p_deg: float):
    """Where a listed feature sits on the finished picture (px): `orientation` 'lunar' (the Moon's north up)
    or 'celestial' (north up, east left: the Moon's axis at position angle P, turned that far
    counter-clockwise)."""
    x, y = feature["x"], feature["y"]
    if orientation == "celestial":
        p = math.radians(p_deg)
        x, y = x * math.cos(p) - y * math.sin(p), x * math.sin(p) + y * math.cos(p)
    return centre[0] + r_px * x, centre[1] - r_px * y


def placement(result: dict, frep: dict) -> tuple | None:
    """The finished picture's disc (centre, radius in px) and orientation, when the features can be placed
    on it: a whole disc turned to the Moon's or the sky's north. None otherwise."""
    o = result.get("orientation") or {}
    crop, limb = frep.get("crop"), frep.get("limb") or {}
    if o.get("asked") not in ("lunar", "celestial") or o.get("rotation_deg") is None or not crop \
            or not limb.get("ok") or not limb.get("r"):
        return None
    half = crop["size"] / 2
    cx, cy = crop["disc_centre"]
    return (cx - (round(cx) - half), cy - (round(cy) - half)), float(limb["r"]), o["asked"]


def _free_spot(taken: list, px: float, py: float, rr: float, tw: int, th: int):
    """Where a name of tw x th px can go beside a mark at (px, py) of radius rr: right of it, else left of it,
    without covering a name already placed (the larger features are named first). The text's origin, or None."""
    for x0 in (px + rr + 4, px - rr - 4 - tw):
        box = (x0, py - th / 2 - 2, x0 + tw, py + th / 2 + 2)
        if all(box[2] < b[0] or box[0] > b[2] or box[3] < b[1] or box[1] > b[3] for b in taken):
            taken.append(box)
            return round(x0), round(py + th / 2)
    return None


def draw(final, features: list[dict], where: tuple, p_deg: float):
    """The finished picture (8-bit) with each feature marked and named."""
    import cv2
    img = np.asarray(final)
    img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR) if img.ndim == 2 else img.copy()
    centre, r_px, how = where
    size = max(0.35, min(1.2, img.shape[0] / 1400))
    thick = max(1, round(size * 2))
    taken: list[tuple] = []
    for f in features:
        px, py = picture_xy(f, centre, r_px, how, p_deg)
        if f["type"] == "Crater":                          # a crater ringed at its size, anything larger dotted
            rr = max(3, round(0.5 * f["km"] / MOON_RADIUS_KM * r_px))
            cv2.circle(img, (round(px), round(py)), rr, YELLOW, thick, cv2.LINE_AA)
        else:
            rr = 2 + thick
            cv2.circle(img, (round(px), round(py)), rr, YELLOW, -1, cv2.LINE_AA)
        name = plain(f["name"])          # OpenCV's text draws ASCII only
        (tw, th), _base = cv2.getTextSize(name, cv2.FONT_HERSHEY_SIMPLEX, size, thick + 2)
        at = _free_spot(taken, px, py, rr, tw, th)
        if at is None:                                   # no room beside it: marked, not named
            continue
        cv2.putText(img, name, at, cv2.FONT_HERSHEY_SIMPLEX, size, (0, 0, 0), thick + 2, cv2.LINE_AA)
        cv2.putText(img, name, at, cv2.FONT_HERSHEY_SIMPLEX, size, YELLOW, thick, cv2.LINE_AA)
    return img
