"""A night whose starlight has another colour than the reference's (#1286).

A target lower in the sky, or behind haze, is redder as well as dimmer. Matched with one factor, that colour goes into the
combined picture. measure() compares the same stars in both, colour by colour; judge() says what to do about it:

* nothing clear (under CLEAR times its own error, or under SMALLEST): one factor for all colours, as if not measured;
* what air and haze do, green between red and blue and no more than AIR_LIMIT apart: a factor for each colour;
* anything else, such as a filter on one of the nights: one factor, and a warning. A filter changes starlight and a
  nebula's lines differently, so factors that suit the stars would tint the nebula.

Colours are compared as natural logarithms: ln 1.05 is about 0.05, a 5 % difference.
"""
from __future__ import annotations

import math

import numpy as np

from astrocore import frames as _frames
from astrocore import stars as _stars

STARS = 150                 # the brightest matched stars measured
FEWEST = 12                 # fewer say too little about a colour
CLEAR = 4.0                 # a colour's difference counts from this many times its own error
SMALLEST = 0.01             # and from this size: seeing and flats do as much
AIR_LIMIT = 0.35            # blue against red: about 2.5 more air masses at 0.15 mag each, a target 17 deg up
FAR = 0.15                  # from about one more air mass: worth telling
MAG = 2.5 / math.log(10)    # magnitudes per unit of the natural logarithm


def _half(img: np.ndarray, c: int) -> np.ndarray:
    return _frames.block_mean(img[..., c], 2)


def measure(img: np.ndarray, st: dict, ref: np.ndarray, ref_st: dict, pairs: np.ndarray, scale: float) -> dict:
    """How the stack's star colours differ from the reference's: {"stars", "rgb", "error"}. `rgb` is what each colour
    needs on top of the one factor for the light, as a natural logarithm, and `error` its uncertainty."""
    a, b = zip(*(_stars.matched_flux(_half(img, c), st, _half(ref, c), ref_st, pairs, scale, STARS) for c in range(3)),
               strict=True)
    return compare(np.stack(a, 1), np.stack(b, 1))


def compare(fa: np.ndarray, fb: np.ndarray) -> dict:
    """measure()'s answer from the stars' fluxes in the stack and in the reference (a row per star, a column per
    colour)."""
    good = np.isfinite(fa).all(1) & np.isfinite(fb).all(1) & (fa > 0).all(1) & (fb > 0).all(1)
    n = int(good.sum())
    if n < FEWEST:
        return {"stars": n}
    fa, fb = fa[good], fb[good]
    d = np.log(fb / fa) - np.log(fb.sum(1) / fa.sum(1))[:, None]        # star by star, so a star's brightness cancels
    rgb = np.median(d, axis=0)
    spread = 1.4826 * np.median(np.abs(d - rgb), axis=0)
    return {"stars": n, "rgb": [float(v) for v in rgb], "error": [float(1.2533 * s / math.sqrt(n)) for s in spread]}


def judge(m: dict) -> dict:
    """What to do about a measured difference: {"verdict": "same" / "air" / "other" / "few stars", "factors"}. The
    factors go on top of the one for the light, and are None when that one does for every colour."""
    if "rgb" not in m:
        return {"verdict": "few stars", "factors": None}
    rgb, err = np.array(m["rgb"]), np.array(m["error"])
    if np.abs(rgb).max() < SMALLEST or not (np.abs(rgb) > CLEAR * err).any():
        return {"verdict": "same", "factors": None}
    r, g, b = rgb
    slack = max(0.02, 3 * float(err.max()))
    if min(r, b) - slack <= g <= max(r, b) + slack and abs(b - r) <= AIR_LIMIT:
        return {"verdict": "air", "factors": [float(v) for v in np.exp(rgb)]}
    return {"verdict": "other", "factors": None}


def in_words(m: dict, j: dict, name: str) -> tuple[str, str] | None:
    """("info" or "warning", sentence) for a night far off in colour; None when there is nothing to tell."""
    if j["verdict"] not in ("air", "other"):
        return None
    r, g, b = m["rgb"]
    if j["verdict"] == "other":
        shares = ", ".join(f"{c} {100 * (math.exp(-v) - 1):+.0f}%" for c, v in (("red", r), ("green", g), ("blue", b)))
        return "warning", (f"{name}: its stars' colours differ from the reference's in a way that air and haze don't "
                           f"({shares}): another filter or camera on one of the nights? Matched on the light only, because "
                           "a filter changes a nebula's light differently from the stars'")
    if abs(b - r) < FAR:
        return None
    why = "redder than the reference (lower in the sky, or haze)" if b > r else \
        "bluer than the reference, which was lower in the sky or in haze"
    return "info", f"{name}: {MAG * abs(b - r):.2f} mag {why}: matched colour by colour"
