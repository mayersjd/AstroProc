"""Rounding a picture to 8 bits without steps (#1626).

Eight bits hold 256 levels. Where a picture changes slowly and has no grain, rounding turns the change into
steps with an edge between them, which show as contour lines. A little noise added before the rounding hides them: a
pixel between two levels then falls on one or the other, as often as it is near it. Half a level of noise halves what is
left of the steps in a JPEG, and more noise only shows as grain.

The noise is the same in every run and in all the colours, so a run's files can be compared byte for byte and
grey stays grey. A value that is a whole level already is kept: black, white, and drawings and text made in 8 bits.
(The window's export has its own copy, astrogui/core/postexport.py, because it doesn't import astrocore: change both together.)
"""
from __future__ import annotations

import functools

import numpy as np

NOISE = 0.5              # levels, rms
SIZE = 1024              # px: the noise repeats after this many
STRIP = 64               # rows rounded at a time
WHOLE = 1e-3             # a value this near a level counts as that level


@functools.lru_cache(maxsize=1)
def _noise() -> np.ndarray:
    return np.random.default_rng(1626).normal(0, NOISE, (SIZE, SIZE)).astype(np.float32)


def to_uint8(img01: np.ndarray) -> np.ndarray:
    """A picture of 0..1 (H x W or H x W x C) as 8 bits, dithered. In strips, so that a large picture needs little memory."""
    h, w = img01.shape[:2]
    out = np.empty(img01.shape, np.uint8)
    for y in range(0, h, STRIP):
        x = np.nan_to_num(img01[y:y + STRIP].astype(np.float32))
        np.clip(x, 0, 1, out=x)
        x *= 255.0
        level = np.rint(x)
        whole = np.abs(x - level) <= WHOLE
        n = _noise()[np.arange(y, y + x.shape[0]) % SIZE][:, np.arange(w) % SIZE]
        x += n if x.ndim == 2 else n[..., None]
        np.rint(x, out=x)
        np.copyto(x, level, where=whole)
        out[y:y + STRIP] = np.clip(x, 0, 255, out=x)
    return out
