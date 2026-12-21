"""Earth's shadow on the Moon, fitted to a lunar eclipse's own photographs (#320).

The lunar timelapse's smooth version needs frames between the moments that were photographed, often
minutes apart. Blending two photographs shows the shadow's edge twice, so between them the shadow is
drawn where the ephemeris puts it at that instant, from a model fitted to the photographs:

  albedo    the sunlit Moon, pixel by pixel: the photographs' pixels that were outside the penumbra,
            each divided by its moment's gain (haze and the Moon's height change how bright it is);
  profile   how much light is left at each distance from the shadow's axis, per colour: every pixel of
            every moment divided by the albedo, binned by x = (d - r_umbra) / (r_penumbra - r_umbra),
            where d is the distance from the shadow's axis (x < 0 inside the umbra, x > 1 outside the
            penumbra), never brighter further in;
  gains     each moment's overall brightness against the albedo, interpolated in time.

A frame at time t is albedo x profile(x(t)) x gain(t). Pixels never outside the penumbra get their
albedo from the moment where they were least shadowed, divided by the profile there.
"""
from __future__ import annotations

import math
import warnings
from dataclasses import dataclass

import numpy as np

from astrocore import sunmoon as ephem
from . import imaging as im

BINS = np.arange(-1.6, 1.6001, 0.02)     # x bin edges
OUTSIDE = 1.05                            # x beyond this: sunlit, as far as the model is concerned
MIN_PIXELS = 200                          # sunlit pixels a moment needs for its own gain


def sky_offsets(n: int, r_out: float, mat_out: np.ndarray, mat_north: np.ndarray) -> np.ndarray:
    """(2, n, n): each pixel of an n x n crop centred on the Moon (radius r_out pixels), as an offset from
    the Moon's centre in Moon radii on the sky, north up and east left, y down. mat_out took the
    photograph's image vectors to the crop's; mat_north takes them to north up."""
    c = n / 2
    yy, xx = np.indices((n, n), dtype=np.float64)
    o = np.stack([xx - c, yy - c]).reshape(2, -1)
    a = mat_north @ np.linalg.inv(mat_out)
    return (a @ o).reshape(2, n, n) / r_out


def shadow_x(offsets: np.ndarray, t) -> np.ndarray:
    """x = (d - r_umbra) / (r_penumbra - r_umbra) for every pixel at time t (offsets from sky_offsets).
    The shadow's centre is `sep` from the Moon's centre at position angle `pa` (north through east): on a
    north-up, east-left picture with y down, that is (-sin pa, -cos pa) times the distance."""
    sh = ephem.shadow(t)
    k = sh["sep"] / sh["sd_moon"]
    a = math.radians(sh["pa"])
    d = np.hypot(offsets[0] + k * math.sin(a), offsets[1] + k * math.cos(a)) * sh["sd_moon"]
    return ((d - sh["r_umbra"]) / (sh["r_penumbra"] - sh["r_umbra"])).astype(np.float32)


@dataclass
class ShadowModel:
    albedo: np.ndarray        # (n, n, 3) linear, the sunlit Moon at gain 1
    profile: np.ndarray       # (len(BINS) - 1, 3) light left at each bin's centre, 0..1
    gains: list[float]        # each moment's gain, in the order fitted

    def light(self, x: np.ndarray) -> np.ndarray:
        """(n, n, 3) light left at each pixel's x."""
        centres = 0.5 * (BINS[1:] + BINS[:-1])
        xc = np.clip(x, centres[0], centres[-1])
        out = np.stack([np.interp(xc, centres, self.profile[:, c]) for c in range(3)], axis=-1)
        out[x >= OUTSIDE] = 1.0
        return out.astype(np.float32)

    def render(self, x: np.ndarray, gain: float) -> np.ndarray:
        return (self.albedo * self.light(x) * gain).astype(np.float32)


def _interp_missing(v: np.ndarray) -> np.ndarray:
    ok = np.isfinite(v)
    if ok.all() or not ok.any():
        return v
    idx = np.arange(len(v))
    return np.interp(idx, idx[ok], v[ok])


def fit(lins: list[np.ndarray], xs: list[np.ndarray], disc: np.ndarray, step: int = 2) -> ShadowModel | None:
    """The model from moments' linear crops (n, n, 3, all at one scale) and their x maps. None when no
    moment shows enough sunlit Moon to tie the brightness down. `step` thins the pixels used for the
    profile (every step-th row and column)."""
    M = len(lins)
    stack = np.stack(lins).astype(np.float32)                         # (M, n, n, 3)
    xs_ = np.stack(xs)
    outside = (xs_ >= OUTSIDE) & disc[None]
    g = np.ones(M, np.float64)
    albedo = None
    for _ in range(3):
        held = np.where(outside[..., None], stack / g[:, None, None, None].astype(np.float32), np.nan)
        with warnings.catch_warnings():                                # all-NaN pixels: never sunlit
            warnings.simplefilter("ignore", RuntimeWarning)
            albedo = np.nanmedian(held, axis=0)
        la = im.luminance(np.nan_to_num(albedo))
        new = np.full(M, np.nan)
        for m in range(M):
            sel = outside[m] & np.isfinite(albedo[..., 0]) & (la > 0)
            if sel.sum() >= MIN_PIXELS:
                new[m] = float(np.median(im.luminance(stack[m])[sel] / la[sel]))
        if not np.isfinite(new).any():
            return None
        new = _interp_missing(new)
        if np.allclose(new, g, rtol=1e-3):
            g = new
            break
        g = new
    known = np.isfinite(albedo[..., 0]) & disc
    # profile: every moment's pixels with a known albedo, divided by it, binned by x
    sl = (slice(None, None, step), slice(None, None, step))
    xv, rv = [], []
    la = np.nan_to_num(albedo)
    for m in range(M):
        sel = known[sl] & (im.luminance(la)[sl] > 0)
        xv.append(xs_[m][sl][sel])
        rv.append((stack[m][sl][sel] / (g[m] * la[sl][sel])))
    xv, rv = np.concatenate(xv), np.concatenate(rv)
    nb = len(BINS) - 1
    idx = np.clip(np.digitize(xv, BINS) - 1, 0, nb - 1)
    prof = np.full((nb, 3), np.nan)
    for b in range(nb):
        s = idx == b
        if s.sum() >= 20:
            prof[b] = np.median(rv[s], axis=0)
    centres = 0.5 * (BINS[1:] + BINS[:-1])
    prof[centres >= OUTSIDE] = 1.0
    for c in range(3):
        col = prof[:, c]
        ok = np.isfinite(col)
        prof[:, c] = np.interp(centres, centres[ok], col[ok]) if ok.any() else 1.0
    prof = np.clip(prof, 0.0, 1.0)
    prof = np.maximum.accumulate(prof, axis=0)                        # never brighter further in
    model = ShadowModel(albedo=np.nan_to_num(albedo).astype(np.float32), profile=prof.astype(np.float32),
                        gains=[float(v) for v in g])
    # pixels never outside the penumbra: from the moment where they were least shadowed
    missing = disc & ~known
    if missing.any():
        best = np.argmax(np.where(missing[None], xs_, -np.inf), axis=0)
        bx = np.take_along_axis(xs_, best[None], axis=0)[0]
        lit = model.light(bx)
        src = np.take_along_axis(stack, best[None, ..., None].repeat(3, axis=-1), axis=0)[0]
        fill = src / (g[best][..., None] * np.maximum(lit, 0.02))
        model.albedo[missing] = fill[missing]
    return model
