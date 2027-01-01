"""The H-alpha and Ca-K finish (#36): a narrowband stack (linear, float) to the finished pictures.

The Sun in H-alpha or Ca-K is two subjects at once: the disc (the chromosphere's filaments, plage and
spicules) and, beyond the limb, the prominences, a few percent as bright. One stretch can't show both, so:

1. measure   the limb and its darkening, and sharpen the disc, as white light (finish.py)
2. disc      the limb darkening divided out by narrowband.flatten_limb, the detail at the chromosphere's scale
             raised by narrowband.contrast, black at the sky and white at the disc's brightest, then
             narrowband.gamma
3. limb      the prominences: beyond the limb, what every direction shares at each distance (the sky, and the
             limb's own glow spread by the seeing) taken off, so what stands out at some angles is left; scaled
             so the brightest within narrowband.prominence_extent of the radius reach narrowband.prominence_level
             of the disc's white
             (`auto`: as far as its signal stands above the sky's noise), with what is within 3 noise of the
             sky left black, so the sky doesn't turn to grain
4. join      the two blended across a soft band at the limb, two blur widths wide
5. colour    `colour`: the light's own colour (H-alpha's red-orange, Ca-K's violet), from a brightness ramp
             per channel, as narrowband pictures are usually shown; `grey`; or `as-shot`
6. inverted  final_inverted: the disc turned negative (dark filaments become bright, and the disc's texture
             reads in relief), the prominences left as they are

The orientation and crop are white light's, with room around the disc for the prominences (at least
narrowband.prominence_extent of the radius). Needs numpy and OpenCV, and astrocore.
"""
from __future__ import annotations

import cv2
import numpy as np

from astrocore.lucky.imgutil import to_lum

from . import finish as F

# a brightness v (0..1) to (B, G, R): v ** exponent per channel. H-alpha: red first, then orange and yellow
# highlights; Ca-K: violet-blue, with the brightest plage going towards white
RAMPS = {"h-alpha": (3.0, 1.6, 0.55), "ca-k": (0.45, 2.2, 1.6)}
NOISE_FLOOR = 3.0              # the prominences' layer: within this many noise of the sky stays black
DISC_SCALE = 40.0              # the chromosphere's detail: the disc's radius over this, in px


def disc_layer(lum, fit, ld, nb: dict) -> tuple[np.ndarray, dict]:
    """The disc stretched: limb darkening out, chromosphere detail raised, black at the sky, white at the
    disc's brightest, gamma. 0..1 (meant for inside the limb)."""
    sky = float(fit.get("sky", np.percentile(lum, 0.5)))
    x = lum - sky
    disc = F._disc_mask(lum.shape, fit)
    rep: dict = {}
    a = float(nb["flatten_limb"])
    if a > 0 and ld is not None:
        x, _ = F._flatten_limb(x, x, fit, ld, a)
        rep["limb_flattened"] = a
    c = float(nb["contrast"])
    if c > 0:
        s = max(2.0, fit["r"] / DISC_SCALE)
        detail = x - cv2.GaussianBlur(x, (0, 0), s)
        x = x + F.CONTRAST_GAIN * c * detail * disc
        rep["contrast"] = {"strength": c, "scale_px": round(s, 1)}
    white = float(np.percentile(x[disc], 99.95)) if disc.any() else float(x.max())
    y = np.clip(x / max(white, 1e-9), 0, 1)
    g = float(nb["gamma"])
    if abs(g - 1) > 1e-6:
        y = y ** (1.0 / g)
    rep.update(black=round(sky, 6), white=round(white + sky, 6), gamma=g)
    return y.astype(np.float32), rep


def limb_layer(lum, fit, nb: dict, disc_white: float) -> tuple[np.ndarray, dict]:
    """The prominences beyond the limb, stretched on their own: 0..1, black at the sky (and within
    NOISE_FLOOR of its noise), their brightest at narrowband.prominence_level. What every direction shares
    at a given distance from the limb (the sky, the glow of the limb blurred by the seeing) is taken off
    first, so only what stands out at some angles, the prominences, is left."""
    ext = float(nb["prominence_extent"])
    h, w = lum.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.hypot(xx - fit["cx"], yy - fit["cy"]) - fit["r"]             # px beyond the limb
    reach = 3 * ext * fit["r"]
    near = (d >= 0) & (d < reach)
    rep: dict = {"extent": ext}
    if near.sum() < 500:
        rep["found"] = False
        return np.zeros_like(lum, np.float32), rep
    x = cv2.GaussianBlur(lum, (0, 0), 0.7)
    bins = np.minimum((d[near] * 2).astype(int), int(reach * 2))      # half-pixel rings
    common = np.zeros(int(reach * 2) + 1, np.float32)
    order = np.argsort(bins, kind="stable")
    sb, sv = bins[order], x[near][order]
    edges = np.searchsorted(sb, np.arange(common.size + 1))
    for k in range(common.size):
        if edges[k + 1] > edges[k]:
            common[k] = np.median(sv[edges[k]:edges[k + 1]])
    base = np.zeros_like(x)
    base[near] = common[bins]
    resid = np.where(near, x - base, 0.0)
    outer = near & (d >= ext * fit["r"])
    sigma = 1.4826 * float(np.median(np.abs(resid[outer]))) or 1e-6 if outer.any() else 1e-6
    resid = np.where(resid > NOISE_FLOOR * sigma, resid - NOISE_FLOOR * sigma, 0.0)
    ring = near & (d < ext * fit["r"])
    top = float(np.percentile(resid[ring], 99.8)) if ring.any() else 0.0
    rep["sky_noise"] = round(sigma, 7)
    if top <= 0:
        rep["found"] = False
        return np.zeros_like(lum, np.float32), rep
    level = nb["prominence_level"]
    level = 0.6 if level == "auto" else float(level)
    y = np.clip(resid / top * level, 0, 1)
    g = float(nb["gamma"])
    if abs(g - 1) > 1e-6:
        y = y ** (1.0 / g)
    rep.update(found=True, boost=round(level * disc_white / max(top, 1e-12), 2), level=level,
               brightest_over_disc=round(top / max(disc_white, 1e-12), 4))
    return y.astype(np.float32), rep


def join(disc_y, limb_y, fit, blur_px: float) -> np.ndarray:
    """The disc inside the limb and the prominences outside, blended across a band of 2 blur widths."""
    h, w = disc_y.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.hypot(xx - fit["cx"], yy - fit["cy"]) - fit["r"]
    band = max(1.0, 2.0 * blur_px)
    wgt = np.clip(0.5 - d / band, 0, 1)                       # 1 inside, 0 outside
    return (wgt * disc_y + (1 - wgt) * limb_y).astype(np.float32), wgt


def colourise(y, light: str, how: str, as_shot=None):
    """`colour`: the light's colour ramp; `grey`; `as-shot`: the stack's own colour at this brightness."""
    if how == "grey" or y.ndim == 3:
        return y
    if how == "as-shot" and as_shot is not None and as_shot.ndim == 3:
        c = as_shot / np.maximum(to_lum(as_shot), 1e-9)[..., None]
        return np.clip(c * y[..., None], 0, 1).astype(np.float32)
    ramp = RAMPS.get(light, RAMPS["h-alpha"])
    return np.clip(np.dstack([y ** e for e in ramp]), 0, 1).astype(np.float32)


def margin_of(fc, nb: dict) -> float:
    """The margin round a whole disc (a share of its diameter): finish.margin, or more to hold the prominences."""
    return max(float(fc["margin"]), float(nb["prominence_extent"]))


def finish_stack(stack_img, noise, fc, nb: dict, light: str, r_hint=None, rotation_deg=None, scale=1.0):
    """All the steps. Returns (final 0..1, inverted 0..1 or None, report, geometry)."""
    img = np.asarray(stack_img, np.float32)
    lum = to_lum(img)
    margin = margin_of(fc, nb)
    geo = F.measure(lum, r_hint)
    fit = geo["fit"]
    sharp, rs = F.sharpen(img, noise, fc, geo, None, scale)
    slum = to_lum(np.asarray(sharp, np.float32))
    rep = {"light": light, **rs}
    if not fit.get("ok"):                                     # a close-up with no limb: the disc's stretch only
        rep["narrowband"] = {"limb": "no limb in the picture: the disc's stretch alone"}
        fit0 = {"cx": lum.shape[1] / 2, "cy": lum.shape[0] / 2, "r": 10 * max(lum.shape), "sky": 0.0, "ok": False}
        y, rd = disc_layer(slum, fit0, None, nb)
        out, ro = F.orient_crop(colourise(y, light, nb["colour"], img), geo, rotation_deg, margin)
        inv = F.orient_crop(colourise(1 - y, light, nb["colour"], img), geo, rotation_deg, margin)[0] \
            if nb["inverted"] else None
        rep.update(rd, **ro)
        return out, inv, {"limb": {"ok": False, "reason": fit.get("reason")}, **rep}, geo
    dy, rd = disc_layer(slum, fit, geo["ld"], nb)
    ly, rl = limb_layer(slum, fit, nb, rd["white"] - rd["black"])
    blur = float(rs.get("psf_sigma_px") or 1.0)
    y, wgt = join(dy, ly, fit, blur)
    final, ro = F.orient_crop(colourise(y, light, nb["colour"], sharp), geo, rotation_deg, margin)
    inv = None
    if nb["inverted"]:
        yi = (wgt * (1 - dy) + (1 - wgt) * ly).astype(np.float32)
        inv = F.orient_crop(colourise(yi, light, nb["colour"], sharp), geo, rotation_deg, margin)[0]
    rep.update({"limb": {k: (round(v, 3) if isinstance(v, float) else v) for k, v in fit.items()
                         if k in ("ok", "cx", "cy", "r", "span_deg", "rms", "whole_disc", "reason")},
                "limb_darkening": None if geo["ld"] is None else {k: (round(v, 4) if isinstance(v, float) else v)
                                                                  for k, v in geo["ld"].items()},
                "disc": rd, "prominences": rl, "colour": nb["colour"], "inverted": bool(nb["inverted"]), **ro})
    return final, inv, rep, geo

