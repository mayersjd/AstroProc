"""One look (natural, hdr, enhanced, eye) drawn from the finish's linear picture.

The finish draws its pictures here, and Redraw draws them again from the smaller copy that a run keeps (astrocore.keep):
the same code, so that what is chosen on the small copy is what a new finish gives."""
from __future__ import annotations

import numpy as np

from . import finish as _finish
from . import palettes
from .starcolour import recolour_stars, reduce_stars

LOOKS = ("natural", "hdr", "enhanced", "eye")
LINE_LOOKS = ("hoo", "soo")                 # the picture of a dual-band filter's two lines (dualband.make)


def star_key(look: str, fs: dict) -> tuple[str, float]:
    """The star colours (finish.star_colour, finish.star_colour_amount) that a look is drawn with."""
    return ("true", 1.0) if look == "eye" else (fs["star_colour"], fs["star_colour_amount"])


def draw(look: str, x: np.ndarray, share: np.ndarray | None, valid: np.ndarray, noise: float, fs: dict,
         stars: dict | None = None, px: float = 1.0, levels=None, starless: np.ndarray | None = None
         ) -> tuple[np.ndarray, dict, dict]:
    """The picture (0..1) of a look, the stretch's values and what the star reduction did.

    x, share: the linear picture with the stars in their colours, and how much of each pixel is a star
    (starcolour.recolour_stars). stars: measure_stars()'s, for finish.star_reduction. px: the picture's size against the
    full one (0.5 for half), for the settings in pixels. levels: for a smaller x, a function that gives the full picture's
    brightness (finish.some_levels) from the picture before and after the compression of hdr and enhanced. starless: the
    linear picture without its stars (starlayers.without_stars), for finish.apart."""
    if fs.get("apart") and starless is not None:
        y, p = _apart(look, x, share, starless, valid, noise, fs, stars, px, levels)
    else:
        y, p, _ = _look(look, x, share, valid, noise, fs, stars, px, levels)
    reduction = {"level": "off"}
    if fs["star_reduction"] != "off" and stars is not None:
        y, reduction = reduce_stars(y, stars, fs["star_reduction"], px)
    y[~valid] = 0
    return y, p, reduction


def _look(look: str, x: np.ndarray, share: np.ndarray | None, valid: np.ndarray, noise: float, fs: dict,
          stars: dict | None, px: float, levels) -> tuple[np.ndarray, dict, np.ndarray]:
    """draw() before the star reduction, and the brightness that its stretch was measured on. levels: draw()'s, or that
    brightness itself, to stretch another picture the very same way."""
    given = isinstance(levels, np.ndarray)

    def measured(before, after):
        if given:
            return levels
        return levels(before, after) if levels else _finish.some_levels(after.mean(axis=2), valid)

    if look in ("natural", "eye"):
        lv = measured(x, x)
        y, p = _finish.stretch(x, valid, noise, fs, star_share=share, levels=lv)
        return y, p, lv
    if fs["hdr_method"] == "midtones":
        ph: dict = {}

        def tone(bright):
            out, info = _finish.hdr_midtones(bright, valid, fs, stars, px)
            ph.update(info)
            return out
        lv = measured(x, x)
        y, p = _finish.stretch(x, valid, noise, fs, star_share=share, levels=lv, tone=tone)
    else:
        xc, ph = _finish.hdr_compress(x, valid, noise, fs, px)
        lv = measured(x, xc)
        y, p = _finish.stretch(xc, valid, noise, fs, white_pct=99.999, star_share=share, levels=lv)
    p.update(ph)
    if look == "enhanced":
        y = _finish.local_contrast(y, valid, fs["enhance_contrast"], fs["enhance_scale_px"] * px)
        es = fs["enhance_saturation"]
        if share is not None:
            es = (es * (1 - share) + share).astype(np.float32)
        y = _finish.colour_stretch(y, y.mean(axis=2), np.maximum(y.mean(axis=2), 1e-6), es, keep_colour=share)
    return y, p, lv


def _apart(look: str, x: np.ndarray, share: np.ndarray | None, starless: np.ndarray, valid: np.ndarray, noise: float,
           fs: dict, stars: dict | None, px: float, levels) -> tuple[np.ndarray, dict]:
    """finish.apart: the picture without its stars drawn as fs says, and the stars laid back over it with a stretch, a
    brightness and a colour of their own. What a star adds is what it adds in the look drawn with the stars' settings, so
    with the same settings for both the picture is the one that a single stretch gives."""
    own = {**fs, "stretch_method": "natural", "stretch_level": fs["apart_stretch"]}
    with_stars, _, lv = _look(look, x, share, valid, noise, own, stars, px, levels)
    without, p, _ = _look(look, starless, None, valid, noise, own, stars, px, lv)
    # a screen blend, 1 - (1 - a)(1 - b), solved for the stars. It can be a little below 0, where a star's colour takes
    # some of a channel away
    layer = 1 - (1 - with_stars) / np.maximum(1 - without, 1e-4)
    layer[1 - without < 1e-4] = 0
    del with_stars
    grey = layer.mean(axis=2, keepdims=True)
    layer = (grey + (layer - grey) * float(fs["apart_colour"])) * float(fs["apart_brightness"])
    if own["stretch_level"] != fs["stretch_level"] or fs["stretch_method"] != "natural":
        without, p, _ = _look(look, starless, None, valid, noise, fs, stars, px,
                              lv)
    p["apart"] = {k: float(fs[f"apart_{k}"]) for k in ("stretch", "brightness", "colour")}
    return np.clip(1 - (1 - without) * (1 - np.minimum(layer, 1)), 0, 1).astype(np.float32), p


class Redraw:
    """Draws a finished picture's looks again from the half-size copy that it kept (keep.Kept)."""

    def __init__(self, kept):
        self.kept = kept
        self.lines = kept.lines and Redraw(kept.lines)          # a dual-band filter's two lines (dualband.make)
        self._painted: dict = {}

    def painted(self, look: str, fs: dict) -> tuple[np.ndarray, np.ndarray]:
        """The linear picture with its stars in the look's colours, and each pixel's share of star."""
        k = self.kept
        mode, amount = star_key(look, fs)
        key = (mode, amount, fs["eye_reference_k"], fs.get("eye_colour_scale", 1.0),
               *(fs.get(k) for k in ("palette", *palettes.STRENGTH.values())))
        if key not in self._painted:
            mix = self._mix(fs)
            x, stars = k.pictures["clean"], k.stars
            y, share, _, _ = recolour_stars(mix(x) if mix else x, k.valid, None, fs, mode, amount,
                                            measured=mix.stars(stars) if mix else stars)
            y[~k.valid] = 0
            self._painted = {key: (y, share)}                       # the last one only: a picture is large
        return self._painted[key]

    def _mix(self, fs: dict) -> palettes.Mix | None:
        """What mixes the lines of a narrowband palette's picture, as the settings say; None for any other picture."""
        m = self.kept.meta
        return palettes.Mix(m["palette"], fs, m["ranges"], self.kept.px) if m.get("palette") and palettes.changed(fs) else None

    def _levels(self, fs: dict) -> np.ndarray:
        """The full picture's brightness, as the lines' mix changes it."""
        k = self.kept
        x = k.pictures["clean"]
        mix = self._mix(fs)
        return k.remixed(k.levels["clean"], x, mix(x)) if mix else k.levels["clean"]

    def draw(self, look: str, fs: dict) -> tuple[np.ndarray, dict]:
        """A look at half size (0..1) with the finish settings fs (finish.resolve_options'), and its values."""
        if look in LINE_LOOKS:
            return self.lines.draw("natural", {**fs, "star_reduction": "off"})
        k = self.kept
        x, share = self.painted(look, fs)
        starless, mix = k.starless("clean", fs) if fs.get("apart") else None, self._mix(fs)
        y, p, _ = draw(look, x, share, k.valid, k.noise, fs, k.stars, k.px,
                       lambda before, after: k.after(self._levels(fs), before, after),
                       mix(starless) if mix and starless is not None else starless)
        return y, p
