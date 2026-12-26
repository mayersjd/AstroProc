"""The sky's gradient told from the comet's own light, by where a comet's tail can be (#1392).

astrocore's sky model settles on the darkest cells, so it takes a bright corner for nebula and leaves it in;
fitted to every cell, it takes most of a tail and the outer coma away. Two things that are known of a comet
tell them apart:

- A tail lies between two directions, which JPL Horizons gives: away from the Sun (gas and fresh dust) and
  against the comet's motion (old, large grains). Cells outside that fan hold sky and coma only, so all
  of them count, however bright. Cells inside it count only while they are as dark as the sky model there.
- A coma fades as one over the distance from the nucleus. It is fitted together with the sky polynomial,
  and only the polynomial is taken off.
"""
from __future__ import annotations

import math

import numpy as np

from astrocore import finish as _dfin

FAN_MARGIN = 10.0        # degrees added on each side of the fan
K_LOW, K_HIGH = 3.0, 6.0         # cells this many sigma below the fit, or above it outside the fan, aren't sky (a star)
K_FAN = 1.5              # ... and above it inside the fan (a tail): as astrocore's sky model


def tail_fan(sky: dict) -> tuple[float, float] | None:
    """The directions on the picture a tail can lie in, as (start, width) in degrees counter-clockwise from right,
    with FAN_MARGIN on both sides. None when north or Horizons' directions aren't known."""
    vals = [sky.get(k) for k in ("north_deg", "east_deg", "antisolar_pa_deg", "neg_velocity_pa_deg")]
    if any(v is None or not math.isfinite(v) for v in vals):
        return None
    north, east, anti, trail = vals
    turn = 1.0 if (east - north) % 360 < 180 else -1.0          # position angles run from north through east
    a, b = north + turn * anti, north + turn * trail
    d = (b - a + 180) % 360 - 180                                # the short way round
    return (min(a, a + d) - FAN_MARGIN) % 360, abs(d) + 2 * FAN_MARGIN


def in_fan(xs: np.ndarray, ys: np.ndarray, xy: tuple[float, float], fan: tuple[float, float]) -> np.ndarray:
    """Which points lie in the fan of tail_fan() from the nucleus at xy (pixels, y down)."""
    ang = np.degrees(np.arctan2(-(np.asarray(ys) - xy[1]), np.asarray(xs) - xy[0]))
    return (ang - fan[0]) % 360 <= fan[1]


def _settle(terms, lv: np.ndarray, keep: np.ndarray, fan: np.ndarray, rounds: int = 15) -> np.ndarray | None:
    """The cells that hold sky (and coma): fit, drop the outliers, and again until nothing changes. terms: the
    fit's columns, one set after the other, from coarse to fine. None when too few cells are left."""
    for a in terms:
        for _ in range(rounds):
            if keep.sum() < 3 * a.shape[1]:
                return None
            res = lv - a @ np.linalg.lstsq(a[keep], lv[keep], rcond=None)[0]
            s = 1.4826 * float(np.median(np.abs(res[keep] - np.median(res[keep])))) or 1e-9
            new = (res > -K_LOW * s) & (res < np.where(fan, K_FAN, K_HIGH) * s)
            if (new == keep).all():
                break
            keep = new
    return keep if keep.sum() >= 3 * terms[-1].shape[1] else None


def fit(rgb: np.ndarray, valid: np.ndarray, xy: tuple[float, float], fan: tuple[float, float] | None, degree: int,
        cells: int = 32) -> dict | None:
    """The sky under a comet picture: {"model", "degree", "kept", "total", "coma": the coma's light at 1000 px in
    each colour}. valid: usable pixels, without the bright coma. fan: tail_fan(). None when there is no fan or too
    few cells: astrocore's own sky model is used then."""
    if fan is None:
        return None
    h, w = rgb.shape[:2]
    c = max(8, int(round(w / cells)))
    ys, xs, vals = _dfin._sky_cells(rgb, valid, c, h // c, w // c)
    if len(vals) < 12:
        return None
    lv = vals[:, 3]
    inside = in_fan(xs, ys, xy, fan)
    start = _dfin._dark_start(ys, xs, lv, h, w, 60.0) | ~inside
    coma = (1000.0 / np.maximum(np.hypot(xs - xy[0], ys - xy[1]), 1.0))[:, None]
    for extra in (coma, coma[:, :0]):                          # without the coma where the fit finds none
        terms = [np.hstack([_dfin._poly(ys, xs, h, w, d), extra]) for d in range(1, degree + 1)]
        keep = _settle(terms, lv, start, inside)
        if keep is None:
            return None
        a = terms[-1]
        coefs = [np.linalg.lstsq(a[keep], vals[keep, k], rcond=None)[0] for k in range(3)]
        if not extra.shape[1] or np.mean([ck[-1] for ck in coefs]) > 0:
            break
    n = a.shape[1] - extra.shape[1]
    model = np.empty_like(rgb)
    _dfin._fill_model(model, [ck[:n] for ck in coefs], degree)
    return {"model": model, "degree": degree, "kept": int(keep.sum()), "total": len(vals),
            "coma": [float(ck[-1]) if extra.shape[1] else 0.0 for ck in coefs]}
