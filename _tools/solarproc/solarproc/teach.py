"""A finish others can teach (#321): solarproc's references, made from hand-processed pictures.

astrocore.lucky.teach does the work (as planetproc's `fit`): `solarproc fit STACK RESULT` finds the
settings of solarproc's own finish (finish.py: sharpening strength and cut-off, limb flattening,
contrast, gamma) that reproduce the hand-made picture best, and the colour it was given (grey, the
solar tint or the camera's). A reference holds settings for each kind of light (white light, H-alpha,
Ca-K); finish.reference names it.
"""
from __future__ import annotations

import numpy as np

from astrocore.lucky import teach as _T
from astrocore.lucky.imgutil import to_lum

from . import __version__
from . import finish as F

LIGHTS = ("white-light", "h-alpha", "ca-k")
INNER = 0.95                                      # the disc out to this share of its radius is compared


def colour_of(result: np.ndarray, where: np.ndarray) -> str:
    """The colour the hand-made picture was given: 'neutral' (grey), 'solar' (warm: red over green over
    blue, as finish.py's tint) or 'as-shot' (anything else)."""
    if result.ndim != 3:
        return "neutral"
    b, g, r = (float(np.median(result[..., c][where])) for c in range(3))
    if max(abs(r - g), abs(g - b)) < 0.03 * max(g, 1e-6):
        return "neutral"
    if r > g > b and b < 0.8 * r:
        return "solar"
    return "as-shot"


def _finish_lum(stack, noise, fc, geo):
    """solarproc's finish (sharpen and tone) in the stack's frame: its brightness."""
    sharp, _ = F.sharpen(stack, noise, fc, geo)
    y, _ = F.tone(sharp, fc, geo)
    return to_lum(y)


def _region(geo, shape):
    fit = geo["fit"]
    h, w = shape
    rho = np.hypot(np.arange(w, dtype=np.float32)[None, :] - fit["cx"],
                   np.arange(h, dtype=np.float32)[:, None] - fit["cy"]) / fit["r"]
    return rho < INNER


TEACHER = _T.Teacher(
    tool="solarproc", version=__version__, body="the Sun", lights=LIGHTS,
    keys=("sharpen_strength", "sharpen_cut", "flatten_limb", "contrast", "gamma"),
    bounds={"sharpen_strength": (0.0, 3.0), "sharpen_cut": (0.2, 1.2), "flatten_limb": (0.0, 1.0),
            "contrast": (0.0, 4.0), "gamma": (0.6, 3.0)},
    steps={"sharpen_strength": 0.5, "sharpen_cut": 0.2, "flatten_limb": 0.25, "contrast": 0.6, "gamma": 0.3},
    ratio_keys=("sharpen_strength", "contrast"),
    grid=(("sharpen_strength", (0.0, 1.0, 2.0)), ("contrast", (0.0, 1.0, 2.5))),
    measure=F.measure, finish_lum=_finish_lum, region=_region, colour_of=colour_of,
    fixed={"colour": "neutral"})
