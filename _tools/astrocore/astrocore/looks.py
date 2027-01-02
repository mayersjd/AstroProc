"""One look (natural, hdr, enhanced, eye) drawn from the finish's linear picture.

The finish draws its pictures here, and Redraw draws them again from the smaller copy that a run keeps (astrocore.keep):
the same code, so that what is chosen on the small copy is what a new finish gives."""
from __future__ import annotations

import numpy as np

from . import again, palettes
from . import finish as _finish
from . import frames as _frames
from .starcolour import recolour_stars, reduce_stars

LOOKS = ("natural", "hdr", "enhanced", "eye")
LINE_LOOKS = ("hoo", "soo")                 # the picture of a dual-band filter's two lines (dualband.make)


def star_key(look: str, fs: dict) -> tuple[str, float]:
    """The star colours (finish.star_colour, finish.star_colour_amount) that a look is drawn with."""
    return ("true", 1.0) if look == "eye" else (fs["star_colour"], fs["star_colour_amount"])


def draw(look: str, x: np.ndarray, share: np.ndarray | None, valid: np.ndarray, noise: float, fs: dict,
         stars: dict | None = None, px: float = 1.0, levels=None, starless: np.ndarray | None = None, steps=again.WHOLE
         ) -> tuple[np.ndarray, dict, dict]:
    """The picture (0..1) of a look, the stretch's values and what the star reduction did.

    x, share: the linear picture with the stars in their colours, and how much of each pixel is a star
    (starcolour.recolour_stars). stars: measure_stars()'s, for finish.star_reduction. px: the picture's size against the
    full one (0.5 for half), for the settings in pixels. levels: for a smaller x, a function that gives the full picture's
    brightness (finish.some_levels) from the picture before and after the compression of hdr and enhanced. starless: the
    linear picture without its stars (starlayers.without_stars), for finish.apart. steps: what takes the stretch's steps,
    with the same numbers either way (astrocore.again)."""
    if fs.get("apart") and starless is not None:
        y, p = _apart(look, x, share, starless, valid, noise, fs, stars, px, levels, steps)
    else:
        y, p, _ = _look(look, x, share, valid, noise, fs, stars, px, levels, steps)
    reduction = {"level": "off"}
    if fs["star_reduction"] != "off" and stars is not None:
        y, reduction = reduce_stars(y, stars, fs["star_reduction"], px)
    y[~valid] = 0
    return y, p, reduction


def _look(look: str, x: np.ndarray, share: np.ndarray | None, valid: np.ndarray, noise: float, fs: dict,
          stars: dict | None, px: float, levels, steps) -> tuple[np.ndarray, dict, np.ndarray]:
    """draw() before the star reduction, and the brightness that its stretch was measured on. levels: draw()'s, or that
    brightness itself, to stretch another picture the very same way."""
    given = isinstance(levels, (np.ndarray, again.Levels))

    def measured(before, after):
        if given:
            return levels
        return steps.levels(levels, before, after) if levels else _finish.some_levels(after.mean(axis=2), valid)

    if look in ("natural", "eye"):
        lv = measured(x, x)
        y, p = steps.stretch(x, valid, noise, fs, star_share=share, levels=lv)
        return y, p, lv
    if fs["hdr_method"] == "midtones":
        ph: dict = {}

        def tone(bright):
            out, info = _finish.hdr_midtones(bright, valid, fs, stars, px)
            ph.update(info)
            return out
        lv = measured(x, x)
        y, p = steps.stretch(x, valid, noise, fs, star_share=share, levels=lv, tone=tone)
    else:
        xc, ph = steps.compress(x, valid, noise, fs, px)
        lv = measured(x, xc)
        y, p = steps.stretch(xc, valid, noise, fs, white_pct=99.999, star_share=share, levels=lv)
    p.update(ph)
    if look == "enhanced":
        y = _finish.local_contrast(y, valid, fs["enhance_contrast"], fs["enhance_scale_px"] * px, steps.colour_stretch)
        es = fs["enhance_saturation"]
        if share is not None:
            es = (es * (1 - share) + share).astype(np.float32)
        y = steps.colour_stretch(y, y.mean(axis=2), np.maximum(y.mean(axis=2), 1e-6), es, keep_colour=share)
    return y, p, lv


def _apart(look: str, x: np.ndarray, share: np.ndarray | None, starless: np.ndarray, valid: np.ndarray, noise: float,
           fs: dict, stars: dict | None, px: float, levels, steps) -> tuple[np.ndarray, dict]:
    """finish.apart: the picture without its stars drawn as fs says, and the stars laid back over it with a stretch, a
    brightness and a colour of their own. What a star adds is what it adds in the look drawn with the stars' settings, so
    with the same settings for both the picture is the one that a single stretch gives."""
    own = {**fs, "stretch_method": "natural", "stretch_level": fs["apart_stretch"]}
    with_stars, _, lv = _look(look, x, share, valid, noise, own, stars, px, levels, steps)
    without, p, _ = _look(look, starless, None, valid, noise, own, stars, px, lv, steps)
    # a screen blend, 1 - (1 - a)(1 - b), solved for the stars. It can be a little below 0, where a star's colour takes
    # some of a channel away
    layer = 1 - (1 - with_stars) / np.maximum(1 - without, 1e-4)
    layer[1 - without < 1e-4] = 0
    del with_stars
    grey = layer.mean(axis=2, keepdims=True)
    layer = (grey + (layer - grey) * float(fs["apart_colour"])) * float(fs["apart_brightness"])
    if own["stretch_level"] != fs["stretch_level"] or fs["stretch_method"] != "natural":
        without, p, _ = _look(look, starless, None, valid, noise, fs, stars, px, lv, steps)
    p["apart"] = {k: float(fs[f"apart_{k}"]) for k in ("stretch", "brightness", "colour")}
    return np.clip(1 - (1 - without) * (1 - np.minimum(layer, 1)), 0, 1).astype(np.float32), p


class Redraw:
    """Draws a finished picture's looks again from the half-size copy that it kept (keep.Kept)."""

    def __init__(self, kept):
        self.kept = kept
        self.lines = kept.lines and Redraw(kept.lines)          # a dual-band filter's two lines (dualband.make)
        self._painted: dict = {}
        self._ends: dict = {}                                   # what a draft mixes its stars' colours from
        self._steps = again.Again()
        self._remixed, self._shrunk = again.Recent(), again.Recent(3)

    def painted(self, look: str, fs: dict) -> tuple[np.ndarray, np.ndarray]:
        """The linear picture with its stars in the look's colours, and each pixel's share of star."""
        mode, amount = star_key(look, fs)
        key = (mode, amount, *self._paint_key(fs))
        if key not in self._painted:
            self._painted = {key: self._paint(fs, mode, amount)}    # the last one only: a picture is large
        return self._painted[key]

    def _paint_key(self, fs: dict) -> tuple:
        """The settings that the stars' paint depends on, besides its mode and amount."""
        return (fs["eye_reference_k"], fs.get("eye_colour_scale", 1.0),
                *(fs.get(k) for k in ("palette", *palettes.STRENGTH.values())))

    def _paint(self, fs: dict, mode: str, amount: float) -> tuple[np.ndarray, np.ndarray]:
        k, mix = self.kept, self._mix(fs)
        x, stars = k.pictures["clean"], k.stars
        y, share, _, _ = recolour_stars(mix(x) if mix else x, k.valid, None, fs, mode, amount,
                                        measured=mix.stars(stars) if mix else stars)
        y[~k.valid] = 0
        return y, share

    def _ends_at(self, look: str, fs: dict) -> tuple:
        """Two paints that the one for fs lies between: (amount, paint, amount, paint), or (amount, paint, None, None)
        when that very one is there."""
        mode, amount = star_key(look, fs)
        key = (mode, *self._paint_key(fs))
        if mode == "white" or (mode, amount, *key[1:]) in self._painted:
            return amount, self.painted(look, fs), None, None
        if key not in self._ends:
            last = next((k[1] for k in self._painted if (k[0], *k[2:]) == key), None)       # (that one is there already)
            a0 = 1.0 if last is None else last
            first = self._painted[mode, a0, *key[1:]] if last is not None else self._paint(fs, mode, a0)
            a1 = a0 + 1 if a0 <= 1 else a0 - 1
            self._ends = {key: (a0, first, a1, self._paint(fs, mode, a1))}
        return self._ends[key]

    def painted_draft(self, look: str, fs: dict, rest: Redraw) -> tuple[np.ndarray, np.ndarray]:
        """painted() for a draft, from what `rest` has painted, which draws the same picture at this size or larger.
        Painting goes star by star, which is slow. What it adds grows evenly with the amount, but where stars overlap,
        so a moving amount is mixed from two that are painted once."""
        by = round(rest.kept.px / self.kept.px)
        a0, p0, a1, p1 = rest._ends_at(look, fs)

        def small(p):
            return p if by == 1 else self._shrunk.get(p, (by,), lambda: (
                np.stack([_frames.block_mean(p[0][..., i], by) for i in range(3)], axis=-1), _frames.block_mean(p[1], by)))
        x0, share = small(p0)
        if p1 is None:
            return x0, share
        x1, share = small(p1)
        return x0 + np.float32((star_key(look, fs)[1] - a0) / (a1 - a0)) * (x1 - x0), share

    def _mix(self, fs: dict) -> palettes.Mix | None:
        """What mixes the lines of a narrowband palette's picture, as the settings say; None for any other picture."""
        m = self.kept.meta
        return palettes.Mix(m["palette"], fs, m["ranges"], self.kept.px) if m.get("palette") and palettes.changed(fs) else None

    def _levels(self, fs: dict) -> np.ndarray:
        """The full picture's brightness, as the lines' mix changes it."""
        k = self.kept
        x = k.pictures["clean"]
        mix = self._mix(fs)
        if not mix:
            return k.levels["clean"]
        return self._remixed.get((x,), self._paint_key(fs), lambda: k.remixed(k.levels["clean"], x, mix(x)))

    def draft(self, look: str, fs: dict, rest: Redraw | None = None) -> tuple[np.ndarray, dict]:
        """draw() while a slider moves: close to it, and without painting the stars anew. rest: what draws the picture once
        the slider rests, at this size or larger."""
        return self.draw(look, fs, rest if rest is not None and rest.kept.px >= self.kept.px else self)

    def draw(self, look: str, fs: dict, rest: Redraw | None = None) -> tuple[np.ndarray, dict]:
        """A look at half size (0..1) with the finish settings fs (finish.resolve_options'), and its values. rest: for a
        draft only (draft())."""
        if look in LINE_LOOKS:
            return self.lines.draw("natural", {**fs, "star_reduction": "off"}, rest and rest.lines)
        k = self.kept
        fs = {**fs, "_filled": bool(k.meta.get("filled"))}          # a nebula fills the frame (finish.level_stats)
        x, share = self.painted_draft(look, fs, rest) if rest else self.painted(look, fs)
        starless, mix = k.starless("clean", fs) if fs.get("apart") else None, self._mix(fs)
        y, p, _ = draw(look, x, share, k.valid, k.noise, fs, k.stars, k.px,
                       lambda before, after: k.after(self._levels(fs), before, after),
                       mix(starless) if mix and starless is not None else starless, self._steps)
        return y, p
