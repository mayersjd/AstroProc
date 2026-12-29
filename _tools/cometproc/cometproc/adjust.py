"""A finished comet's looks drawn again from the half-size copy that the finish kept (astrocore.keep)."""
from __future__ import annotations

import numpy as np

from .finish import draw_look


class Redraw:
    """Draws the composite, comet and hdr looks with other finish settings, at half size."""

    def __init__(self, kept):
        self.kept = kept

    def draw(self, look: str, fs: dict) -> np.ndarray:
        k = self.kept
        x, levels = k.pictures["comet"], k.levels["comet"]
        if look != "comet" and "stars" in k.pictures:
            x = x + fs["stars"] * k.pictures["stars"]
            levels = levels + fs["stars"] * k.levels["stars"]
        y = draw_look(x, k.valid, k.noise, fs, look == "hdr", k.px, lambda before, after: k.after(levels, before, after))
        y[~k.valid] = 0
        return y
