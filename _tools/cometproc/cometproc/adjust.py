"""A finished comet's looks drawn again from the half-size copy that the finish kept (astrocore.keep), and the edits
for `cometproc adjust` (astrocore.adjust)."""
from __future__ import annotations

import numpy as np

from astrocore.adjust import NOISE, Adjustable, group
from astrocore.again import Again, Recent

from .config import DEFAULTS, describe_settings
from .finish import draw_look

LOOKS = {"composite": "Comet and stars", "comet": "Comet alone", "hdr": "HDR"}
GROUPS = [
    group("brightness", "Brightness",
          ("finish.sky_level", "Sky and faint parts", "How bright the sky is, and with it the faint tail"),
          ("finish.shadows_mad", "Black point", "How far below the sky black begins: higher shows more of the noise, and "
                                                "no part of the sky turns black")),
    group("colour", "Colour", ("finish.saturation", "Colour strength", "How strong the colours are")),
    group("stars", "Stars", ("finish.stars", "Star brightness", "How bright the stars are behind the comet: 0 takes them out"),
          looks=("composite", "hdr")),
    group("coma", "Bright coma",
          ("finish.hdr_strength", "Strength", "How far the bright coma is brought down"),
          ("finish.hdr_scale", "Size", "What counts as the coma's own glow, as a share of the picture's width"),
          looks=("hdr",)),
    NOISE,
]


class Redraw:
    """Draws the composite, comet and hdr looks with other finish settings, at half size."""

    def __init__(self, kept):
        self.kept = kept
        self._steps, self._together = Again(), Recent()

    def _composite(self, amount: float) -> tuple[np.ndarray, np.ndarray]:
        """The comet with this much of the stars, and its levels."""
        k = self.kept
        return (k.pictures["comet"] + amount * k.pictures["stars"], k.levels["comet"] + amount * k.levels["stars"])

    def draw(self, look: str, fs: dict) -> np.ndarray:
        k = self.kept
        x, levels = k.pictures["comet"], k.levels["comet"]
        if look != "comet" and "stars" in k.pictures:
            x, levels = self._together.get((), (fs["stars"],), lambda: self._composite(fs["stars"]))
        y = draw_look(x, k.valid, k.noise, fs, look == "hdr", k.px, lambda before, after: k.after(levels, before, after), self._steps)
        y[~k.valid] = 0
        return y


def tool() -> Adjustable:
    return Adjustable(LOOKS, GROUPS, describe_settings(), Redraw, defaults=DEFAULTS["finish"])
