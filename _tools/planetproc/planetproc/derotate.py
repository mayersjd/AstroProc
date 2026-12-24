"""Derotation: a night's stacks of a planet turned to one time and combined, and a rotation timelapse.

A planet turns while it is photographed (Jupiter 36 degrees an hour, Saturn 34, Mars 15), so stacks
taken more than a few minutes apart show its details in different places. Derotation (as WinJUPOS
does it) moves each stack's details back to where they were at one chosen time: every point of the
disc is taken as a point on the planet's globe (an ellipsoid seen at the tilt of its axis towards us),
turned about the axis by the planet's rotation between the stack's time and the chosen one, and
looked up where it was. The derotated stacks then combine like stacks taken at one moment
(astrocore.scales: detail size by detail size, each weighted by its signal over noise), across image
scales too.

What it needs:
- **The disc on one grid**: each stack resampled to the finest image scale, centred and turned the way the
  camera was for the target, by the planet's own detail, as for the combined results across image
  scales (combine_scales.py). A stack whose detail still doesn't line up once derotated is left out.
- **The axis**: its direction in the picture. A flattened planet (Jupiter, Saturn: the disc's outline
  or Saturn's rings) gives the axis's line, perpendicular to the long axis; which end is north, and on
  a round disc (Mars) the direction itself, is found from the stacks: the direction that lines up the
  derotated stacks' details best. Its tilt towards us is the ephemeris's (astrocore.planets).
- **The rotation period** (planets.<name>.rotation_period_h; Jupiter's System II, Saturn's interior period).

Each derotated stack has a weight per pixel: near its own limb (where it saw the detail at a grazing
angle) and beyond it (the far side, turned into view since) it has nothing, and there the other
stacks' mean fills in. Outside the globe (the sky, Saturn's rings beyond it) nothing moves. What is
left of the turn after derotation (the globe's shape, the period, the axis's direction) counts as a
tenth of the turn (derotate.residual), as a blur against the stack's fine detail.

Results, beside the others:

    <library>\\_processed\\Jupiter\\2026-01-10\\combined_0300-0350_derotated_processed-<stamp>_v<version>\\
        final.png ...         the night's stacks derotated to the best stack's time and combined
        timelapse.gif         the planet turning: frames every few degrees, each the stacks near its
        timelapse\\frame_*.png time derotated to it and combined, finished alike

Written when two or more stacks of a planet's night are further apart than the rotation lets the
other combined results use: more than derotate.min_turn_blur blurs at the disc's centre, or when the
rotation limit made the night's combined result (combine.py) leave a tenth or more of the frames out.
That result is then replaced here by the captures it was made from, so all their frames count.
"""
from __future__ import annotations

import copy
import datetime as dt
import math
import time
import traceback
from pathlib import Path

import cv2
import numpy as np

from . import __version__, combine_scales, ephem, gearcheck, identify
from . import _lucky  # noqa: F401  (astrocore found, or a clear error)
from astrocore import planets
from astrocore import scales as S
from astrocore.lucky import sources
from .config import planet_profile
from .events import TOOL

SUFFIX = "_derotated"
RETROGRADE = {"Venus", "Uranus"}      # turning the other way about their IAU north pole
FLAT_ENOUGH = 0.97                    # a polar ratio below this: the outline gives the axis's line
MAX_PHASE = 15.0                      # deg: at more, part of the edge is the terminator, not the limb
EDGE_FROM = 0.8                       # of the radius: from here out each stack's own fading to the limb is measured
CHECK_TURN = 60.0                     # deg: turned further than this, too little is left in view to check a stack's alignment
BETTER = (0.002, 0.005)               # an axis is found when its score beats the unturned stacks' and its opposite's by these
CUT = 0.9                             # a combined result that could use less than this share of the good frames was cut
VALID = (0.12, 0.30)                  # a derotated pixel counts from 0 (seen at mu = 0.12) to fully (0.30)


# ------------------------------------------------------------------------------------ the globe
def globe(disc: dict, planet: str, when: float) -> dict:
    """The planet's globe on a grid: centre, equatorial radius R (px), the apparent polar ratio q (the
    disc's minor over major axis), the tilt of its axis towards us (deg) and the long axis's angle in
    the picture (deg, image coordinates, from cv2's ellipse). Saturn's outline is its rings': the
    globe is 1/2.27 of it."""
    t = dt.datetime.fromtimestamp(when, dt.timezone.utc)
    try:
        tilt = planets.sub_earth_latitude(planet, t) if planet in planets.POLES else 0.0
    except Exception:  # noqa: BLE001 - an unknown planet: no tilt
        tilt = 0.0
    if planet in RETROGRADE:
        tilt = -tilt                         # its "north" for the turn is the IAU south pole
    R = 0.5 * disc["major"]
    if planet == "Saturn":
        R /= planets.SATURN_RING_RATIO
    b = planets.POLAR_RATIO.get(planet, 1.0)
    D = math.radians(tilt)
    q = math.sqrt((b * math.cos(D)) ** 2 + math.sin(D) ** 2)
    return {"cx": disc["cx"], "cy": disc["cy"], "R": R, "q": q, "tilt_deg": tilt, "long_axis_deg": disc["angle_deg"],
            "polar_ratio": b}


def fit_globe(g: dict, img, planet: str, when: float) -> dict:
    """The globe `g` with its true size, blur (px) and limb darkening: the outline that globe() starts from
    is widened by the blur, so its disc is too large and its edge darkens too steeply. A blurred,
    limb-darkened disc is fitted (gearcheck.fit_disc); where it can't be (Saturn's rings, a planet with a
    phase, no fit) the outline stays, and the limb darkening is measured in rings, without a blur."""
    fit = None
    lum = img.mean(axis=2) if img.ndim == 3 else img
    phase = identify.phase_deg(planet, dt.datetime.fromtimestamp(when, dt.timezone.utc)) or 0.0
    if planet != "Saturn" and phase < MAX_PHASE:
        fit = gearcheck.fit_disc(lum, g["q"])
    if fit is None:
        # with the outline's axis (on a round disc any: mu doesn't depend on it)
        return dict(g, blur=0.0, limb_k=limb_darkening(img, g, (-g["long_axis_deg"] + 90.0) % 360.0))
    return dict(g, R=0.5 * fit["diameter_px"], blur=fit["blur_sigma_px"], limb_k=fit["limb_k"])


def pole_candidates(g: dict, planet: str) -> list[float]:
    """Directions of the north pole to try (deg, counter-clockwise from the picture's right, y up): near
    the outline's short axis on a flattened planet (and Saturn, from its rings), all round otherwise."""
    if g["polar_ratio"] < FLAT_ENOUGH or planet == "Saturn":
        base = (-g["long_axis_deg"] + 90.0) % 360.0
        return [(base + k + d) % 360.0 for k in (0.0, 180.0) for d in np.arange(-8.0, 8.01, 2.0)]
    return [float(a) for a in np.arange(0.0, 360.0, 6.0)]


def turn_deg(planet_prof: dict, dt_s: float, planet: str) -> float:
    """How far the planet turns in dt_s seconds (deg, positive with time; about the pole it turns
    counter-clockwise around, seen from above it: the IAU south pole for Venus and Uranus)."""
    p = planet_prof.get("rotation_period_h") or 0
    return 0.0 if p <= 0 else 360.0 * dt_s / (float(p) * 3600.0)


def derotation_map(shape, g: dict, pole_deg: float, turn: float):
    """(map_x, map_y, weight, limb) on a (h, w) grid: where each pixel's detail was `turn` degrees of
    rotation earlier (a negative turn: later); how much that sample counts (0 beyond the limb it was
    seen from, rising to 1 away from it or where it was no nearer the limb than it is now); and the factor that moves its limb darkening from where it
    was seen to where it is now: the brightness of a plain globe there over here. With a blur
    (g["blur"], fit_globe) the plain globe is blurred like the picture, so its edge fades as the picture's
    does; without, it is (mu_now / mu_then)^k, k = g["limb_k"]. Outside the globe: the pixel itself,
    weight 1, factor 1."""
    h, w = shape[:2]
    y, x = np.mgrid[0:h, 0:w].astype(np.float64)
    th = math.radians(pole_deg)
    n = (math.cos(th), math.sin(th))
    e = (math.sin(th), -math.cos(th))
    dx, dyu = x - g["cx"], -(y - g["cy"])
    R, q = g["R"], g["q"]
    X = (dx * e[0] + dyu * e[1]) / R
    Y = (dx * n[0] + dyu * n[1]) / (R * q)
    rho2 = X * X + Y * Y
    inside = rho2 < 1.0
    Z = np.sqrt(np.clip(1.0 - rho2, 0, 1))
    D = math.radians(g["tilt_deg"])
    cD, sD = math.cos(D), math.sin(D)
    xb, yb, zb = X, Y * cD + Z * sD, -Y * sD + Z * cD
    b = -math.radians(turn)                     # back to where the detail was
    cb, sb = math.cos(b), math.sin(b)
    x2, z2 = xb * cb + zb * sb, -xb * sb + zb * cb
    X2, Y2, Z2 = x2, yb * cD - z2 * sD, yb * sD + z2 * cD
    sx = g["cx"] + R * (X2 * e[0] + q * Y2 * n[0])
    sy = g["cy"] - R * (X2 * e[1] + q * Y2 * n[1])
    # near the limb a sample seen no nearer the limb than the pixel is now counts fully (an unturned one always)
    seen = Z2 * VALID[1] / np.clip(Z, 1e-3, VALID[1])
    wgt = np.clip((seen - VALID[0]) / (VALID[1] - VALID[0]), 0, 1)
    wgt = wgt * wgt * (3 - 2 * wgt)
    mx = np.where(inside, sx, x).astype(np.float32)
    my = np.where(inside, sy, y).astype(np.float32)
    k = float(g.get("limb_k") or 0.0)
    if k and g.get("blur"):
        plain = gearcheck.disc_model((h, w), g["cx"], g["cy"], R, q, 90.0 - pole_deg, k, g["blur"])
        limb = plain / np.maximum(cv2.remap(plain, mx, my, cv2.INTER_LINEAR), 0.05)
    else:
        limb = (np.maximum(Z, 0.02) / np.maximum(Z2, VALID[0])) ** k if k else np.ones_like(Z)
    return (mx, my, np.where(inside, wgt, 1.0).astype(np.float32),
            np.where(inside, limb, 1.0).astype(np.float32))


def limb_darkening(img, g: dict, pole_deg: float) -> float:
    """The exponent k of the disc's limb darkening, brightness = I0 mu^k (Minnaert's law, mu the cosine
    of the angle from the line of sight), fitted to the median brightness in rings of mu from 0.25 to
    0.95 (the median keeps belts and spots out). Between 0 and 1.5."""
    h, w = img.shape[:2]
    y, x = np.mgrid[0:h, 0:w].astype(np.float64)
    th = math.radians(pole_deg)
    dx, dyu = x - g["cx"], -(y - g["cy"])
    X = (dx * math.sin(th) - dyu * math.cos(th)) / g["R"]
    Y = (dx * math.cos(th) + dyu * math.sin(th)) / (g["R"] * g["q"])
    mu = np.sqrt(np.clip(1 - X * X - Y * Y, 0, 1))
    lum = img.mean(axis=2) if img.ndim == 3 else img
    lm, lv = [], []
    for a in np.arange(0.25, 0.95, 0.05):
        m = (mu >= a) & (mu < a + 0.05)
        if m.sum() >= 20:
            v = float(np.median(lum[m]))
            if v > 0:
                lm.append(math.log(a + 0.025))
                lv.append(math.log(v))
    if len(lm) < 4:
        return 0.0
    k = float(np.polyfit(lm, lv, 1)[0])
    return float(np.clip(k, 0.0, 1.5))


def derotated(s, g, pole, turn, shape):
    """Stack `s` derotated by `turn` degrees onto the target grid: (image, noise or None, weight), its
    limb darkening moved with it and its brightness gain applied when it has one."""
    mx, my, wt, limb = derotation_map(shape, g, pole, turn)
    gain = s.get("gain")
    img = remap(s["image"], s["matrix"], mx, my)
    nz = None if s.get("noise") is None else remap(s["noise"], s["matrix"], mx, my)
    f = limb[..., None] if img.ndim == 3 else limb
    if g.get("blur") and turn:
        edge = _edge(s, g, pole, shape)
        f = f * edge / cv2.remap(edge, mx, my, cv2.INTER_LINEAR)
    if gain is not None:
        f = f * (gain if img.ndim == 3 else float(gain[0]))
    return img * f, (None if nz is None else nz * f), wt


def _edge(s, g, pole, shape):
    """Stack `s`'s own fading towards the limb against the plain blurred globe's, as a picture on the target
    grid (1 in the middle): its blur isn't the target's, nor quite a Gaussian, and a step at the limb would
    be sharpened into a ring. Each colour has its own. The median along rings, so belts and spots stay out."""
    h, w = shape[:2]
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    img = remap(s["image"], s["matrix"], x, y)
    plain = gearcheck.disc_model((h, w), g["cx"], g["cy"], g["R"], g["q"], 90.0 - pole, g["limb_k"], g["blur"])
    th = math.radians(pole)
    dx, dyu = x - g["cx"], -(y - g["cy"])
    r = np.hypot((dx * math.sin(th) - dyu * math.cos(th)) / g["R"],
                 (dx * math.cos(th) + dyu * math.sin(th)) / (g["R"] * g["q"]))
    step = max(0.02, 1.0 / g["R"])
    at = np.arange(EDGE_FROM, 1.0 + 2 * step, step)
    rings = [np.abs(r - a) <= step for a in at]
    out = np.ones(img.shape, np.float32)
    for c in range(img.shape[2]) if img.ndim == 3 else [slice(None)]:
        ratio = img[..., c] / np.maximum(plain, 0.02)
        v = np.array([float(np.median(ratio[m])) if m.any() else 0.0 for m in rings])
        if v.min() > 0:
            v = np.clip(v / v[:3].mean(), 0.3, 3.0)
            v[0] = 1.0
            out[..., c] = np.interp(r, at, v)
    return out


def remap(img, M, mx, my):
    """The stack `img` sampled at target-grid points (mx, my), through the forward matrix M (stack ->
    target grid): one interpolation from the stack's own pixels."""
    inv = cv2.invertAffineTransform(np.asarray(M, np.float64))
    sx = (inv[0, 0] * mx + inv[0, 1] * my + inv[0, 2]).astype(np.float32)
    sy = (inv[1, 0] * mx + inv[1, 1] * my + inv[1, 2]).astype(np.float32)
    a = np.asarray(img, np.float32)
    if a.ndim == 3:
        return np.dstack([cv2.remap(np.ascontiguousarray(a[..., c]), sx, sy, cv2.INTER_LANCZOS4,
                                    borderMode=cv2.BORDER_CONSTANT, borderValue=0.0) for c in range(a.shape[2])])
    return cv2.remap(a, sx, sy, cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_CONSTANT, borderValue=0.0)


def _detail(img, R):
    lum = img.mean(axis=2) if img.ndim == 3 else img
    return lum - cv2.GaussianBlur(lum, (0, 0), max(1.0, R / 12.0))


def find_pole(tgt, others, g, planet, prof, log=print):
    """The north pole's direction (deg) that lines the derotated stacks' details up best on the target,
    and how sure: {"pole_deg", "score", "score_unturned", "score_opposite", "found"}. Only stacks that
    turned visibly count; `found` is False unless derotating beats leaving them as they are, and
    beats turning them the other way: that is off by twice the rotation, so it tells after a small
    rotation too, and belts alone look the same turned either way."""
    shape = tgt["image"].shape
    y, x = np.mgrid[0:shape[0], 0:shape[1]].astype(np.float64)
    rr = ((x - g["cx"]) / g["R"]) ** 2 + ((y - g["cy"]) / (g["R"] * g["q"])) ** 2
    core = (rr < 0.6 ** 2)
    ref = _detail(tgt["image"], g["R"])
    use = [s for s in others if abs(s["turn"]) > 0.5]
    if not use:
        return {"pole_deg": None, "score": None, "score_unturned": None, "score_opposite": None, "found": False}

    def score(pole, unturned=False):
        tot = wsum = 0.0
        for s in use:
            img, _n, wt = derotated(s, g, pole, 0.0 if unturned else s["turn"], shape)
            d = _detail(img, g["R"])
            m = core & (wt > 0.5)
            if m.sum() < 50:
                continue
            a, b = d[m] - d[m].mean(), ref[m] - ref[m].mean()
            c = float((a * b).sum() / math.sqrt(float((a * a).sum() * (b * b).sum()) + 1e-20))
            tot += abs(s["turn"]) * c
            wsum += abs(s["turn"])
        return tot / wsum if wsum else -1.0
    cands = pole_candidates(g, planet)
    scores = [score(p) for p in cands]
    best = cands[int(np.argmax(scores))]
    for d in (2.0, 1.0, 0.5):
        trial = [best - d, best, best + d]
        best = trial[int(np.argmax([score(p) for p in trial]))] % 360.0
    s_best, s0 = score(best), score(best, unturned=True)
    s_opp = max(s for p, s in [(best + 180.0, score(best + 180.0)), *zip(cands, scores, strict=True)]
                if math.cos(math.radians(p - best)) < -0.7)                  # (the best of the other end)
    return {"pole_deg": round(best, 1), "score": round(s_best, 4), "score_unturned": round(s0, 4),
            "score_opposite": round(s_opp, 4), "found": s_best > s0 + BETTER[0] and s_best > s_opp + BETTER[1]}


# ------------------------------------------------------------------------ on one grid, combined
def prepare(stacks, cfg, log=print):
    """The night's stacks on the target's grid, aligned by their discs (centre and size). The target is
    the finest image scale's stack nearest the middle of the night (the least turning to undo; then the
    least noisy). Each stack gets "matrix" and "factor"; returns the target."""
    tol = float(cfg["combine"]["max_scale_difference"])
    dmax = max(s["disc"]["diameter"] for s in stacks)
    finest = [s for s in stacks if s["disc"]["diameter"] >= dmax / (1 + tol)]
    tgt = min(finest, key=lambda s: (round(sum(abs(s["mid"] - o["mid"]) for o in stacks) / 60.0),
                                     s["rel_noise"] if s["rel_noise"] is not None else 1e9))
    td = tgt["disc"]
    for s in stacks:
        s["factor"] = td["diameter"] / s["disc"]["diameter"]
        s["matrix"] = np.eye(2, 3) if s is tgt else \
            S.scale_matrix((s["disc"]["cx"], s["disc"]["cy"]), (td["cx"], td["cy"]), s["factor"])
        s["registered"] = s is tgt
    return tgt


def turn_like_target(tgt, stacks, log=print):
    """Each stack turned the way the camera was for the target (it is often turned when a Barlow goes in):
    any turn, and a few per cent of scale, that lines the planet's detail up before derotating. The belts
    show it well while the planet turns. Where nothing fits (a round planet that turned far), the stack
    stays as its outline puts it, and refine() decides."""
    for s in stacks:
        s["camera_turn_deg"] = 0.0
        if s is tgt or s["channels"] != tgt["channels"]:
            continue
        M, fit = S.line_up(tgt["image"], s["image"], tgt["disc"], s["disc"], shift=False)
        if fit["ok"]:
            s["matrix"], s["factor"], s["camera_turn_deg"] = M, _scale_of(M), fit["turn_deg"]
            if abs(fit["turn_deg"]) > 5:
                log(f"    {s['rec']['id']}: turned by {fit['turn_deg']:.0f} degrees to line up (the camera was turned)")


def _scale_of(M) -> float:
    return float(np.sqrt(abs(np.linalg.det(np.asarray(M)[:, :2]))))


def refine(tgt, stacks, g, pole) -> list[tuple[str, str]]:
    """Each stack's alignment refined on the target after derotating it (a small turn, scale and shift: the
    disc's centre and size measured a little off). Sets "registered" and "match" (the correlation of its
    detail with the target's); returns [(id, why)] of the stacks that don't line up."""
    shape = tgt["image"].shape
    left = []
    for s in stacks:
        if s is tgt:
            s["match"] = 1.0
            continue
        d, _n, wt = derotated(dict(s, gain=None), g, pole, s["turn"], shape)
        R, fit = S.line_up(tgt["image"], d, tgt["disc"], matrix=np.eye(2, 3), max_turn=6.0, scale_range=0.04,
                           where=wt > 0.5)
        s["registered"], s["match"] = fit["ok"], fit["score"]
        if fit["ok"]:
            s["matrix"] = S.compose(R, s["matrix"])
            s["factor"] = _scale_of(s["matrix"])
            s["camera_turn_deg"] += fit["turn_deg"]
        else:
            left.append((s["rec"]["id"], f"derotated, {combine_scales.NOT_LINED_UP} (they match "
                                         f"{fit['score']:.2f} at best, {S.LINED_UP:g} needed)"))
    return left


def gains(tgt, stacks, g, pole):
    shape = tgt["image"].shape
    inner = S.disc_mask(shape, tgt["disc"], grow=0.85) > 0.5
    soft = max(s["sigma"] * s["factor"] for s in stacks)
    for s in stacks:
        if s is tgt:
            s["gain"] = np.ones(1, np.float32)
            continue
        d, _n, wt = derotated(dict(s, gain=None), g, pole, s["turn"], shape)
        s["gain"] = S.match_gain(d, tgt["image"], inner & (wt > 0.9), sigma=soft)


def at_time(stacks, g, pole, when, prof, planet, residual, shape):
    """Every stack derotated to `when` and combined (astrocore.scales), with where each saw nothing filled
    by the others' mean. Returns (image, noise or None, per-stack summary)."""
    outs = []
    for s in stacks:
        turn = turn_deg(prof, when - s["mid"], planet)
        img, nz, wt = derotated(s, g, pole, turn, shape)
        outs.append((s, turn, img, nz, wt))
    fill, nfill = _filled_means(outs)
    window = S.disc_mask(shape, {"cx": g["cx"], "cy": g["cy"], "major": 2 * g["R"], "minor": 2 * g["R"] * g["q"],
                                 "angle_deg": (90.0 - pole) % 180.0}, soft=3.0)
    members, imgs, noises = [], [], []
    for s, turn, img, nz, wt in outs:
        member, img, nz = _member(s, turn, img, nz, wt, fill, nfill, window, residual * abs(math.radians(turn)) * g["R"])
        members.append(member)
        imgs.append(img)
        noises.append(nz if nfill is not None else None)
    ws, summary = S.frequency_weights(shape[:2], members)
    image = S.combine(imgs, ws)
    noise = S.combine(noises, ws) if all(n is not None for n in noises) else None
    info = [{"id": o[0]["rec"]["id"], "turn_deg": round(o[1], 2), **sm} for o, sm in zip(outs, summary, strict=True)]
    return image, noise, info


def _expand(a, im):
    """A weight map shaped to multiply `im` (a colour image takes it on every channel)."""
    return a[..., None] if im.ndim == 3 else a


def _filled_means(outs: list) -> tuple:
    """The weighted mean of the derotated stacks, and of their noise when every stack has one (else None):
    what fills where a stack saw nothing."""
    wts = [o[4] + 1e-3 for o in outs]                 # (seen by none: the plain mean, not black)
    wsum = sum(wts)
    fill = sum(_expand(w, o[2]) * o[2] for w, o in zip(wts, outs, strict=True)) / _expand(wsum, outs[0][2])
    nfill = None
    if all(o[3] is not None for o in outs):
        nfill = sum(_expand(w, o[3]) * o[3] for w, o in zip(wts, outs, strict=True)) / _expand(wsum, outs[0][3])
    return fill, nfill


def _member(s, turn, img, nz, wt, fill, nfill, window, off) -> tuple[dict, object, object]:
    """One stack's entry for the frequency weighting, with its gaps filled: (member, image, noise)."""
    w3 = _expand(wt, img)
    img = w3 * img + (1 - w3) * fill
    if nz is not None and nfill is not None:
        nz = w3 * nz + (1 - w3) * nfill
    f, sig = S.radial_power(img, window)
    if nz is not None and nfill is not None:
        _, npw = S.radial_power(nz, window)
    else:
        lum = img.mean(axis=2) if img.ndim == 3 else img
        v = ((s["rel_noise"] or 0.01) * float(np.median(lum[window > 0.5]))) ** 2
        npw = v * float((window ** 2).sum()) * np.ones_like(f) * S.band_limit(f, 0.5 / s["factor"]) ** 2
    return {"f": f, "signal": sig, "noise": npw, "nyquist": 0.5 / s["factor"], "offset_px": off}, img, nz


# ------------------------------------------------------------------------------------- choosing
def was_cut(cres: dict) -> bool:
    """Whether the planet's rotation made a one-scale combined result leave a tenth or more of its captures'
    good frames out (combine.max_rotation_blur; stack._rotation_window)."""
    st = cres.get("stack") or {}
    inside, good = (st.get("rotation") or {}).get("frames_in_window"), st.get("frames_valid")
    return bool(inside and good) and inside < CUT * good


def units(results, combined) -> tuple[list, set]:
    """(the stacks that may be derotated, the ids of the captures whose combined result was cut). A cut
    result (was_cut) gives way to its captures, whose own stacks hold all their frames."""
    cut = {i for crec, cres, _out in combined or [] if was_cut(cres) for i in crec.get("members") or []}
    whole = [c for c in combined or [] if not was_cut(c[1])]
    return combine_scales.units(results, whole), cut


def choose(stacks, cfg, cut=frozenset()) -> tuple[dict | None, list, list]:
    """(target, stacks to derotate, [(id, why left out)]): stacks of the target's channels within
    derotate.max_turn_deg of its time; None when fewer than two remain, or when none of them turned more
    than derotate.min_turn_blur blurs and the other combined results cover them: they don't when two
    or more are in `cut` (units)."""
    dc = cfg["derotate"]
    if len(stacks) < 2:
        return None, [], []
    tgt = prepare(stacks, cfg)
    planet = tgt["rec"]["planet"]
    prof = planet_profile(cfg, planet)
    if not prof.get("rotation_period_h"):
        return None, [], []
    used, left = [tgt], []
    for s in stacks:
        s["turn"] = turn_deg(prof, tgt["mid"] - s["mid"], planet)
        if s is tgt:
            continue
        if s["channels"] != tgt["channels"]:
            left.append((s["rec"]["id"], "colour and mono stacks are not combined"))
        elif abs(s["turn"]) > float(dc["max_turn_deg"]):
            left.append((s["rec"]["id"], f"the planet turned {abs(s['turn']):.0f} degrees from the target's time, "
                                         f"more than derotate.max_turn_deg ({dc['max_turn_deg']:g})"))
        else:
            used.append(s)
    R = 0.5 * tgt["disc"]["diameter"]
    moved = [abs(math.radians(s["turn"])) * R for s in used]
    covered = max(moved) <= float(dc["min_turn_blur"]) * tgt["sigma"] and sum(s["rec"]["id"] in cut for s in used) < 2
    if len(used) < 2 or covered:
        return None, [], left
    used.sort(key=lambda s: s["mid"])
    return tgt, used, left


def record(used) -> dict:
    r = combine_scales.record(used)
    name = Path(r["output"]).name.replace(combine_scales.SUFFIX, SUFFIX)
    r["output"] = str(Path(r["output"]).with_name(name))
    r["id"] = r["id"].rsplit("/", 1)[0] + "/" + name if "/" in r["id"] else name
    return r


def _iso(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# -------------------------------------------------------------------------------------- the run
def run(chosen, all_stacks, cfg, out, prog, write_outputs, finish_frame, prev=None):
    """Derotate and combine `chosen` (target, used) into `out`, and make the timelapse from all of the
    night's stacks (all_stacks). Returns (record, result)."""
    t0 = time.time()
    tgt, used = chosen
    rec = record(used)
    result = _first_result(rec, tgt, rec["planet"], out, prev)
    try:
        n = _derotate(rec, result, tgt, used, all_stacks, cfg, Path(out), prog, write_outputs, finish_frame)
        if n:
            result["status"] = "ok"
            prog.log(f"    derotated {n} stacks in {time.time() - t0:.0f}s -> {out}")
    except Exception as e:  # noqa: BLE001 - a failed derotation must not stop the run
        result.update(status="failed", reason=f"{type(e).__name__}: {e}", traceback=traceback.format_exc())
    if result["status"] != "nothing":              # (nothing: _derotate said so, with the reason)
        result["elapsed_s"] = round(time.time() - t0, 1)
    return rec, result


def _derotate(rec, result, tgt, used, all_stacks, cfg, out: Path, prog, write_outputs, finish_frame) -> int:
    """run()'s work: rec and result are filled in. Returns how many stacks were combined; 0, with
    the result's status and reason, when the axis isn't found or nothing lines up with the target."""
    planet = rec["planet"]
    prof = planet_profile(cfg, planet)
    dc = cfg["derotate"]
    gear = tgt["res"].get("gear")
    g = globe(tgt["disc"], planet, tgt["mid"])
    _announce(rec, tgt, used, planet, result, prog)
    turn_like_target(tgt, all_stacks, prog.log)
    others = [s for s in used if s is not tgt]
    g = fit_globe(g, tgt["image"], planet, tgt["mid"])
    pole = find_pole(tgt, others, g, planet, prof, prog.log)
    if not pole["found"]:
        result.update(status="nothing", reason="the planet's axis could not be found from the stacks (derotating "
                                               "them lined their details up no better than leaving them, or turning "
                                               "them the other way): no derotated result")
        return 0
    left = refine(tgt, used, g, pole["pole_deg"])
    combine_scales.warn_left_out(result, left, prog)
    used = [s for s in used if s["registered"]]
    others = [s for s in used if s is not tgt]
    if not others:
        result.update(status="nothing", reason="no other stack lines up with the target once derotated: no "
                                               "derotated result")
        return 0
    rest = _timelapse_stacks(tgt, used, left, all_stacks, g, pole["pole_deg"], prog)
    rec.update(record(used), id=rec["id"], output=rec["output"])      # (the folder keeps its name)
    result.update({k: rec[k] for k in ("members", "files", "camera")})
    pole = dict(pole, refined=find_pole(tgt, others, g, planet, prof)["pole_deg"])
    p = pole["refined"] if pole["refined"] is not None else pole["pole_deg"]
    gains(tgt, used, g, p)
    image, noise, info = at_time(used, g, p, tgt["mid"], prof, planet, float(dc["residual"]), tgt["image"].shape)
    result["derotated"] = _derotated_record(tgt, used, info, g, p, pole, planet, prof, dc)
    prog.log(f"    the axis at {p:.0f} degrees in the picture (tilted {g['tilt_deg']:+.1f} towards us); "
             "turns " + ", ".join(f"{i['turn_deg']:+.0f}" for i in info) + " degrees")
    out.mkdir(parents=True, exist_ok=True)
    lossy = any(bool((s["res"].get("linear") or {}).get("lossy")) for s in used)
    gw = None if gear is None else dict(gear, mirrored=False)
    scale = float(tgt["res"]["linear"].get("scale") or 1.0)
    result["rgb_shift_before"] = tgt.get("rgb_shift")
    write_outputs(result, out, image, noise, scale, None, None, gw, cfg, planet, lossy, prog)
    if dc.get("timelapse", True):
        result["timelapse"] = timelapse(used + rest, tgt, g, p, cfg, prof, planet, out, scale, gw, lossy,
                                        finish_frame, prog, result.get("post"))
    return len(used)


def _timelapse_stacks(tgt, used, left, all_stacks, g, pole_deg, prog) -> list[dict]:
    """The night's other stacks for the timelapse: those with the target's channels that weren't left out of the
    result, without any that don't line up with the target although the planet had turned little."""
    rest = [s for s in all_stacks if s["channels"] == tgt["channels"] and not any(s is u for u in used)
            and s["rec"]["id"] not in dict(left)]
    for i, _why in refine(tgt, [s for s in rest if abs(s["turn"]) <= CHECK_TURN], g, pole_deg):
        rest = [s for s in rest if s["rec"]["id"] != i]
        prog.log(f"    {i}: not in the timelapse, it doesn't line up")
    return rest


def _first_result(rec: dict, tgt: dict, planet: str, out, prev) -> dict:
    """The result's record before derotating: the group's details, the central meridian at the target's
    time and the target's gear."""
    result = {k: rec.get(k) for k in ("id", "planet", "kind", "camera", "date", "start_utc", "duration_s",
                                      "files", "members")}
    result.update(tool=TOOL, version=__version__, output=str(out), base=rec["output"],
                  previous=str(prev) if prev else None, warnings=[])
    cm = ephem.central_meridian_at(planet, dt.datetime.fromtimestamp(tgt["mid"], dt.timezone.utc))
    if cm:                                           # at the time the stacks are derotated to
        result["central_meridian"] = cm
    gear = tgt["res"].get("gear")
    if gear is not None:
        result["gear"] = dict(gear, mismatches=list(gear.get("mismatches") or []))
    return result


def _announce(rec: dict, tgt: dict, used: list, planet: str, result: dict, prog) -> None:
    """Log what is derotated: how many stacks over how long, to which time and central meridian."""
    span = (max(s["mid"] for s in used) - min(s["mid"] for s in used)) / 60.0
    cm_txt = ephem.central_meridian_text(result.get("central_meridian"))
    prog.log(f"[{planet}] {rec['id']}  ({len(used)} stacks over {span:.0f} min, derotated to "
             f"{_iso(tgt['mid'])[11:16]} UTC, the time of {tgt['rec']['id']}"
             + (f", {cm_txt}" if cm_txt else "") + ")")


def _derotated_record(tgt, used, info, g, p, pole, planet, prof, dc) -> dict:
    """The result's 'derotated' record: the target, the axis and how it was found, and each stack's turn."""
    return {
        "target": tgt["rec"]["id"], "time_utc": _iso(tgt["mid"]),
        "rotation_period_h": prof.get("rotation_period_h"), "pole_deg": p,
        "pole_from": "the disc's outline and the stacks" if (g["polar_ratio"] < FLAT_ENOUGH or planet == "Saturn")
        else "the stacks", "axis_tilt_deg": round(g["tilt_deg"], 2), "limb_darkening_k": round(g["limb_k"], 3),
        "globe_px": round(2 * g["R"], 1), "blur_sigma_px": round(g["blur"], 2) or None, "fit": pole,
        "max_turn_deg": dc["max_turn_deg"], "residual": dc["residual"],
        "stacks": [dict(i, disc_px=round(s["disc"]["diameter"], 1), factor=round(s["factor"], 4),
                        registered=bool(s["registered"]), match=round(float(s["match"]), 3),
                        camera_turn_deg=round(float(s["camera_turn_deg"]), 2),
                        gain=[round(float(x), 4) for x in s["gain"]], rgb_shift_native_px=s.get("rgb_shift"),
                        minutes_from_target=round((s["mid"] - tgt["mid"]) / 60, 2))
                   for s, i in zip(used, info, strict=True)]}


def timelapse(stacks, tgt, g, pole, cfg, prof, planet, out: Path, scale, gear, lossy, finish_frame, prog, look=None):
    """The planet turning: frames every derotate.timelapse_step_deg degrees across the night's stacks,
    each the stacks within derotate.max_turn_deg of its time derotated to it and combined, finished
    alike (`look`: the derotated result's own finish, fixed, so the frames don't flicker), cropped
    alike; timelapse.gif and timelapse/frame_NNN.png. Returns its summary."""
    dc = cfg["derotate"]
    ok = [s for s in stacks if s["channels"] == tgt["channels"]]
    _match_gains(ok, tgt, g, pole, prof, planet)
    t_first, t_last = min(s["mid"] for s in ok), max(s["mid"] for s in ok)
    total = turn_deg(prof, t_last - t_first, planet)
    step = float(dc["timelapse_step_deg"])
    n = int(min(int(dc["timelapse_max_frames"]), math.floor(total / step) + 1))
    if n < 3 or len(ok) < 2:
        return {"frames": 0, "reason": "the stacks span less than three frames' turn"}
    times = np.linspace(t_first, t_last, n)
    fcfg = copy.deepcopy(cfg)
    fcfg["post"]["adapt"] = 0.0                     # (the faithful style: no per-capture fit to fix)
    frames_dir = out / "timelapse"
    frames_dir.mkdir(parents=True, exist_ok=True)
    half = int(round(0.5 * tgt["disc"]["diameter"] * float(cfg["post"]["pad_factor"])))
    cx, cy = int(round(tgt["disc"]["cx"])), int(round(tgt["disc"]["cy"]))
    pics, prog_frames = [], prog.frames("timelapse frames")
    for k, t in enumerate(times):
        near = [s for s in ok if abs(turn_deg(prof, t - s["mid"], planet)) <= float(dc["max_turn_deg"])]
        img, noise, _info = at_time(near, g, pole, t, prof, planet, float(dc["residual"]), tgt["image"].shape)
        fin = finish_frame(img, noise, scale, gear, fcfg, planet, lossy, look, tgt.get("rgb_shift"))
        pic = _crop(fin, cx, cy, half)
        u8 = np.clip(pic * 255 + 0.5, 0, 255).astype(np.uint8)
        sources.imwrite(frames_dir / f"frame_{k:03d}.png", u8)
        pics.append(u8)
        prog_frames(k + 1, n)
    gif = out / "timelapse.gif"
    write_gif(gif, pics, fps=float(dc["timelapse_fps"]))
    out_ = {"frames": n, "step_deg": round(total / max(n - 1, 1), 2), "from_utc": _iso(t_first), "to_utc": _iso(t_last),
            "turn_deg": round(total, 1), "gif": gif.name, "folder": frames_dir.name}
    out_.update(_central_meridians(planet, t_first, t_last))
    return out_


def _match_gains(ok: list[dict], tgt: dict, g, pole, prof, planet: str) -> None:
    """A brightness gain for each stack that has none (beyond the derotated result's stacks): it is
    derotated to the target and matched to it on the disc."""
    for s in ok:
        if "gain" not in s:
            d, _n, wt = derotated(dict(s, gain=None), g, pole, turn_deg(prof, tgt["mid"] - s["mid"], planet),
                                  tgt["image"].shape)
            inner = S.disc_mask(tgt["image"].shape, tgt["disc"], grow=0.85) > 0.5
            s["gain"] = S.match_gain(d, tgt["image"], inner & (wt > 0.9), 2.0)


def _central_meridians(planet: str, t_first: float, t_last: float) -> dict:
    """The planet's central meridian at the timelapse's first and last times, where known."""
    out = {}
    for key, t in (("from", t_first), ("to", t_last)):
        cm = ephem.central_meridian_at(planet, dt.datetime.fromtimestamp(t, dt.timezone.utc))
        if cm:
            out[f"central_meridian_{key}"] = {k: v for k, v in cm.items() if k != "at_utc"}
    return out


def _crop(img, cx, cy, half):
    h, w = img.shape[:2]
    out = np.zeros((2 * half, 2 * half) + img.shape[2:], img.dtype)
    x0, y0 = cx - half, cy - half
    sx0, sy0, sx1, sy1 = max(x0, 0), max(y0, 0), min(x0 + 2 * half, w), min(y0 + 2 * half, h)
    out[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = img[sy0:sy1, sx0:sx1]
    return out


def write_gif(path: Path, frames, fps: float = 8.0):
    """An animated GIF (looping) of 8-bit frames (BGR or grey), with Pillow."""
    from PIL import Image
    ims = []
    for f in frames:
        rgb = cv2.cvtColor(f, cv2.COLOR_BGR2RGB) if f.ndim == 3 else f
        ims.append(Image.fromarray(rgb).convert("P", palette=Image.Palette.ADAPTIVE, colors=255))
    ims[0].save(str(path), save_all=True, append_images=ims[1:], duration=int(round(1000 / max(fps, 0.5))),
                loop=0, optimize=False, disposal=2)


def candidates(units_, cfg):
    """Groups of a planet's night's stacks (combine_scales.candidates), when derotation is on."""
    if not cfg["derotate"].get("enabled", True):
        return []
    c = copy.deepcopy(cfg)
    c["combine"]["across_scales"] = True
    c["combine"]["enabled"] = True
    return combine_scales.candidates(units_, c)

