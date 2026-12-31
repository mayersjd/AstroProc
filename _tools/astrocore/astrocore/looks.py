"""One look (natural, hdr, enhanced, eye) drawn from the finish's linear picture.

The finish draws its pictures here, and Redraw draws them again from the smaller copy that a run keeps (astrocore.keep):
the same code, so that what is chosen on the small copy is what a new finish gives."""
from __future__ import annotations

import numpy as np

from . import finish as _finish
from .starcolour import recolour_stars, reduce_stars

LOOKS = ("natural", "hdr", "enhanced", "eye")


def star_key(look: str, fs: dict) -> tuple[str, float]:
    """The star colours (finish.star_colour, finish.star_colour_amount) that a look is drawn with."""
    return ("true", 1.0) if look == "eye" else (fs["star_colour"], fs["star_colour_amount"])


def draw(look: str, x: np.ndarray, share: np.ndarray | None, valid: np.ndarray, noise: float, fs: dict,
         stars: dict | None = None, px: float = 1.0, levels=None) -> tuple[np.ndarray, dict, dict]:
    """The picture (0..1) of a look, the stretch's values and what the star reduction did.

    x, share: the linear picture with the stars in their colours, and how much of each pixel is a star
    (starcolour.recolour_stars). stars: measure_stars()'s, for finish.star_reduction. px: the picture's size against the
    full one (0.5 for half), for the settings in pixels. levels: for a smaller x, a function that gives the full picture's
    brightness (finish.some_levels) from the picture before and after the compression of hdr and enhanced."""
    if look in ("natural", "eye"):
        y, p = _finish.stretch(x, valid, noise, fs, star_share=share, levels=levels and levels(x, x))
    else:
        if fs["hdr_method"] == "midtones":
            ph: dict = {}

            def tone(bright):
                out, info = _finish.hdr_midtones(bright, valid, fs, stars, px)
                ph.update(info)
                return out
            y, p = _finish.stretch(x, valid, noise, fs, star_share=share, levels=levels and levels(x, x), tone=tone)
        else:
            xc, ph = _finish.hdr_compress(x, valid, noise, fs, px)
            y, p = _finish.stretch(xc, valid, noise, fs, white_pct=99.999, star_share=share,
                                   levels=levels and levels(x, xc))
        p.update(ph)
        if look == "enhanced":
            y = _finish.local_contrast(y, valid, fs["enhance_contrast"], fs["enhance_scale_px"] * px)
            es = fs["enhance_saturation"]
            if share is not None:
                es = (es * (1 - share) + share).astype(np.float32)
            y = _finish.colour_stretch(y, y.mean(axis=2), np.maximum(y.mean(axis=2), 1e-6), es, keep_colour=share)
    reduction = {"level": "off"}
    if fs["star_reduction"] != "off" and stars is not None:
        y, reduction = reduce_stars(y, stars, fs["star_reduction"], px)
    y[~valid] = 0
    return y, p, reduction


class Redraw:
    """Draws a finished picture's looks again from the half-size copy that it kept (keep.Kept)."""

    def __init__(self, kept):
        self.kept = kept
        self._painted: dict = {}

    def painted(self, look: str, fs: dict) -> tuple[np.ndarray, np.ndarray]:
        """The linear picture with its stars in the look's colours, and each pixel's share of star."""
        k = self.kept
        mode, amount = star_key(look, fs)
        key = (mode, amount, fs["eye_reference_k"], fs.get("eye_colour_scale", 1.0))
        if key not in self._painted:
            y, share, _, _ = recolour_stars(k.pictures["clean"], k.valid, None, fs, mode, amount, measured=k.stars)
            y[~k.valid] = 0
            self._painted = {key: (y, share)}                       # the last one only: a picture is large
        return self._painted[key]

    def draw(self, look: str, fs: dict) -> tuple[np.ndarray, dict]:
        """A look at half size (0..1) with the finish settings fs (finish.resolve_options'), and its values."""
        k = self.kept
        x, share = self.painted(look, fs)
        y, p, _ = draw(look, x, share, k.valid, k.noise, fs, k.stars, k.px,
                       lambda before, after: k.after(k.levels["clean"], before, after))
        return y, p
