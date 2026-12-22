"""A finish others can teach (#324): lunarproc's references, made from hand-processed pictures.

astrocore.lucky.teach does the work (as planetproc's and solarproc's `fit`): `lunarproc fit STACK
RESULT` finds the settings of lunarproc's own finish (finish.py: sharpening strength and cut-off, the
terminator lift, contrast, gamma) that reproduce the hand-made picture best, compared on the lit part of
the disc. The brightness is fitted; a grey picture also sets finish.colour to neutral (a coloured one
leaves the colour as it is set, since how strongly a "mineral Moon" was coloured isn't one of the
settings fitted). A reference holds settings for each kind of light (white light, or a red or blue
filter); finish.reference names it.
"""
from __future__ import annotations

import numpy as np

from astrocore.lucky import teach as _T
from astrocore.lucky.imgutil import to_lum

from . import __version__
from . import finish as F

LIGHTS = ("white-light", "red", "blue")
INNER = 0.97                                      # the lit part out to this share of the radius is compared


def colour_of(result: np.ndarray, where: np.ndarray) -> str | None:
    """'neutral' when the hand-made picture is grey; None (the colour isn't learnt) when it is coloured."""
    if result.ndim != 3:
        return "neutral"
    b, g, r = (float(np.median(result[..., c][where])) for c in range(3))
    return "neutral" if max(abs(r - g), abs(g - b)) < 0.03 * max(g, 1e-6) else None


def _finish_lum(stack, noise, fc, geo):
    """lunarproc's finish (sharpen and tone) on the stack's brightness, in its own frame."""
    img = to_lum(np.asarray(stack, np.float32))
    nl = None if noise is None else to_lum(np.asarray(noise, np.float32))
    sharp, _ = F.sharpen(img, nl, fc, geo)
    y, _ = F.tone(sharp, fc, geo)
    return to_lum(y)


def _region(geo, shape):
    fit = geo["fit"]
    h, w = shape
    rho = np.hypot(np.arange(w, dtype=np.float32)[None, :] - fit["cx"],
                   np.arange(h, dtype=np.float32)[:, None] - fit["cy"]) / fit["r"]
    return (rho < INNER) & geo["lit"]


TEACHER = _T.Teacher(
    tool="lunarproc", version=__version__, body="the Moon", lights=LIGHTS,
    keys=("sharpen_strength", "sharpen_cut", "terminator_lift", "contrast", "gamma"),
    bounds={"sharpen_strength": (0.0, 3.0), "sharpen_cut": (0.2, 1.2), "terminator_lift": (0.0, 1.0),
            "contrast": (0.0, 3.0), "gamma": (0.6, 3.0)},
    steps={"sharpen_strength": 0.5, "sharpen_cut": 0.2, "terminator_lift": 0.25, "contrast": 0.5, "gamma": 0.3},
    ratio_keys=("sharpen_strength", "contrast"),
    grid=(("sharpen_strength", (0.0, 1.0, 2.0)), ("contrast", (0.0, 0.5, 1.5))),
    measure=F.measure, finish_lum=_finish_lum, region=_region, colour_of=colour_of,
    fixed={"colour": "neutral"})
