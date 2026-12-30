"""A narrowband picture's lines in other colours (finish.palette, #1317).

A narrowband palette puts one spectral line in each of the picture's three colours: SHO has SII as red, H-alpha as
green and OIII as blue, HOO has H-alpha as red and OIII as green and blue. mixed() takes a finished linear palette
picture and gives it another palette and a strength for each line. The stars get their own colours afterwards
(starcolour), so a mix changes the nebula.

"dynamic" lets the mix differ from place to place, after Ludovic Reymond's dynamic narrowband combinations on The
Coldest Nights: green is H-alpha where H-alpha and OIII are both bright and OIII elsewhere, and with three lines red is SII
where OIII is bright and H-alpha elsewhere. His expressions work on stretched pictures; here they only say how much of
each line a place gets, and the lines that are mixed stay linear."""
from __future__ import annotations

import numpy as np

LINE = {"S": "SII", "H": "Ha", "O": "OIII"}
OWN = ("HOO", "SOO", "SHO")                     # what the finish makes itself
CHOICES = ("own", "SHO", "HSO", "OHS", "HOO", "dynamic")
STRENGTH = {"Ha": "palette_ha", "OIII": "palette_oiii", "SII": "palette_sii"}
STAR_PX = 10                                    # what is narrower than twice this many pixels doesn't change the dynamic mix


def lines_of(palette: str) -> tuple[str, ...]:
    """The lines that a palette is made of, as the picture's red, green and blue have them, each once."""
    return tuple(dict.fromkeys(LINE[c] for c in palette))


def choices_for(palette: str) -> list[str]:
    """The palettes that a picture's own lines allow, "own" first."""
    have = set(lines_of(palette))
    out = [c for c in CHOICES if c in ("own", "dynamic") or set(lines_of(c)) <= have]
    out = [c for c in out if c != palette]
    return out if "Ha" in have else [c for c in out if c != "dynamic"]


def ranges(x: np.ndarray, valid: np.ndarray, palette: str) -> dict[str, tuple[float, float]]:
    """Each line's sky, and how bright its brightest nebulosity is above that, for the dynamic mix."""
    from .dualband import nebula_range
    return {LINE[c]: nebula_range(x[..., palette.index(c)], valid) for c in dict.fromkeys(palette)}


def changed(fs: dict) -> bool:
    return fs.get("palette", "own") != "own" or any(float(fs.get(k, 1.0)) != 1.0 for k in STRENGTH.values())


def mixed(x: np.ndarray, palette: str, fs: dict, span: dict[str, tuple[float, float]], px: float = 1.0) -> np.ndarray:
    """The linear picture x, whose colours are the lines of `palette`, with finish.palette and each line's strength
    (finish.palette_ha, _oiii and _sii); x itself when nothing is to change. span: ranges() of the full-size picture. px: x's
    size against it. A palette that asks for a line that isn't there is left as it is."""
    return _mix(x, palette, fs, span, lambda a: _smooth(a, px)) if changed(fs) else x


def mixed_stars(m: dict | None, palette: str, fs: dict, span: dict[str, tuple[float, float]]) -> dict | None:
    """The measured stars (starcolour.measure_stars) as they are in the picture that mixed() makes: the light of each and
    the sky round it go with the lines, and the colour that it is to get stays."""
    if not m or not m["n"] or not changed(fs):
        return m
    bg = np.asarray(m["bg"], np.float32)
    flux = _mix(np.asarray(m["flux"], np.float32), palette, fs, span, lambda a: a, bg)
    least = 1e-3 * flux.mean(axis=-1, keepdims=True)            # (a line that is left out has none of a star's light)
    return {**m, "bg": _mix(bg, palette, fs, span, lambda a: a), "flux": np.maximum(flux, least)}


class Mix:
    """One mix of a palette's lines, for pictures and for their measured stars."""

    def __init__(self, palette: str, fs: dict, span: dict[str, tuple[float, float]], px: float = 1.0):
        self.palette, self.fs, self.span, self.px = palette, fs, span, px

    def __call__(self, x: np.ndarray) -> np.ndarray:
        return mixed(x, self.palette, self.fs, self.span, self.px)

    def stars(self, m: dict | None) -> dict | None:
        return mixed_stars(m, self.palette, self.fs, self.span)


def _mix(x: np.ndarray, palette: str, fs: dict, span: dict[str, tuple[float, float]], smooth, seen: np.ndarray | None = None) -> np.ndarray:
    """The lines (x's last axis) in the colours asked for. seen: the light that decides a dynamic mix, x's own when None."""
    at = {LINE[c]: palette.index(c) for c in dict.fromkeys(palette)}
    planes = {k: x[..., i] * np.float32(fs.get(STRENGTH[k], 1.0)) for k, i in at.items()}
    want = str(fs.get("palette", "own"))
    if want == "dynamic" and "Ha" in planes:
        seen = x if seen is None else seen
        return _dynamic(planes, {k: _shown(smooth(seen[..., i]), *span.get(k, (0.0, 0.0))) for k, i in at.items()})
    if want in ("own", "dynamic") or not set(lines_of(want)) <= set(planes):
        want = palette
    return np.stack([planes[LINE[c]] for c in want], axis=-1).astype(np.float32)


def _smooth(a: np.ndarray, px: float) -> np.ndarray:
    """A line's light without its stars, so that a star doesn't change the mix round it."""
    import cv2
    r = max(1, round(STAR_PX * px))
    a = cv2.medianBlur(np.ascontiguousarray(a, np.float32), 3)
    a = cv2.morphologyEx(a, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
    return cv2.GaussianBlur(a, (0, 0), r / 2)


def _shown(a: np.ndarray, sky: float, top: float) -> np.ndarray:
    """How bright a line's light is in a stretched picture, 0 to 1: the sky at 0, its brightest nebulosity at 1."""
    return np.sqrt(np.clip((a - sky) / top, 0, 1)) if top > 0 else np.zeros_like(a)


def _dynamic(planes: dict[str, np.ndarray], shown: dict[str, np.ndarray]) -> np.ndarray:
    def share(a):
        return a ** (1 - a)
    ha, oiii = planes["Ha"], planes["OIII"]
    k = share(shown["OIII"] * shown["Ha"])
    green = k * ha + (1 - k) * oiii
    red = ha
    if "SII" in planes:
        k = share(shown["OIII"])
        red = k * planes["SII"] + (1 - k) * ha
    return np.stack([red, green, oiii], axis=-1).astype(np.float32)
