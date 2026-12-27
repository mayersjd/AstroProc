"""Which detail in a finished planet can be trusted: the finest scale the data support, and where on the disc the
noise wins at that scale.

Sharpening strengthens detail and noise alike, so a sharp result says nothing about which is which. The stack's
own noise does: the difference of two half-stacks. Ring by ring of spatial frequency, the disc's power is
compared with the noise's (restore.snr_curve). Going from coarse to fine, the scale where the noise becomes as
strong as the planet's own detail is the finest one to trust: there a perfect telescope's view and the stack
still agree to about 0.7 (their correlation, 1 / sqrt(1 + noise / signal)), and past it they soon stop agreeing.
Sharpening multiplies both by the same factor at each scale, so the figure is the finished picture's too.

It can only be too hopeful, never prove a detail real: what all the frames share isn't in the noise image (the
seeing's lasting distortions, a video's compression, dust). A small, very soft disc reads up to 40 % too fine,
because its edge leaks into the finer rings.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from . import _lucky  # noqa: F401 - astrocore found and new enough, or a clear error
from astrocore.lucky.imgutil import to_uint8
from astrocore.lucky.sharpen import _F_CENTERS, radial_filter

FILE = "reliable_detail.jpg"
COARSEST = 3.0             # rings coarser than a third of the disc hold its shading, not detail: they don't count
SHOWS = 0.01               # texture finer than the limit is worth a warning from this share of the disc's brightness
MAP_BAND = 0.2             # the map's scales: this wide (in ln f) about the finest reliable one
MAP_PERIODS = 1.0          # ... compared over a neighbourhood of this many periods (a Gaussian's sigma)
NO_NOISE = "this stack has no noise image of its own, as when another program made it"
AMBER = (66, 160, 240)     # BGR


def cutoff(snr, diameter: float, fc: float | None = None) -> tuple[float | None, str]:
    """(the finest trusted frequency in cycles/px, what sets it: "noise", "telescope" or "pixels"); None when
    not even the coarsest detail stands above the noise. fc: the telescope's own cut-off."""
    first = int(np.searchsorted(_F_CENTERS, COARSEST / max(diameter, 1.0)))
    under = [k for k in range(first, len(snr)) if snr[k] < 1.0]
    if not under:
        f, by = float(_F_CENTERS[-1]), "pixels"
    elif under[0] == first:
        return None, "noise"
    else:
        k = under[0]
        a, b = math.log(max(float(snr[k - 1]), 1e-6)), math.log(max(float(snr[k]), 1e-6))
        f, by = float(_F_CENTERS[k - 1] + a / max(a - b, 1e-9) * (_F_CENTERS[k] - _F_CENTERS[k - 1])), "noise"
    if fc and fc < f:
        f, by = float(fc), "telescope"
    return f, by


def noise_wins(lum, nlum, share: float, f: float, sd) -> np.ndarray:
    """Where on the disc the noise is as strong as the planet's detail at the scale of f, over a neighbourhood of
    about one period: over the whole disc the two are equal there, so it is some of the disc, seldom none. share: snr_curve's factor for noise that both halves have."""
    def band(q):
        return np.exp(-0.5 * (np.log(np.maximum(q, 1e-6) / f) / MAP_BAND) ** 2)
    s = MAP_PERIODS / f
    disc = (sd > 0).astype(np.float32)
    weight = np.maximum(cv2.GaussianBlur(disc, (0, 0), s), 1e-3)
    power = [cv2.GaussianBlur((radial_filter(np.asarray(x, np.float32), band) ** 2) * disc, (0, 0), s) / weight for x in (lum, nlum)]
    return (power[0] < 2.0 * share * power[1]) & (sd > 0)


def finer_contrast(final_lum, inner, f: float) -> float:
    """The texture finer than f in the finished picture, as a share of the disc's brightness."""
    fine = radial_filter(np.asarray(final_lum, np.float32), lambda q: 1.0 - np.exp(-0.5 * (np.asarray(q) / f) ** 8))
    return float(np.std(fine[inner]) / max(float(np.median(final_lum[inner])), 1e-9))


def _two(x: float) -> str:
    """Two figures: 0.87, 1.3, 13."""
    return f"{x:.2f}" if x < 0.995 else f"{x:.1f}" if x < 9.95 else f"{x:.0f}"


def unknown(why: str) -> dict:
    return {"known": False, "why": why, "text": f"Which detail is reliable isn't known: {why}."}


def judge(lum, nlum, curve, geo: dict, final_lum, arcsec_px: float | None, fc: float | None, final_scale: float = 1.0,
          lossy: bool = False) -> tuple[dict, np.ndarray | None]:
    """(the report, the map of where the noise wins or None) for a stack `lum` with its noise `nlum` (both as the
    finish measured them) and the finished picture `final_lum`, before its crop. curve: (snr, share) on the disc
    (post._disc_curve). arcsec_px: the stack's image scale; final_scale: the finished picture's size against it."""
    f, by = cutoff(curve[0], geo["diameter"], fc)
    if f is None:
        return {"known": True, "limited_by": by, "finest_px": None,
                "text": "No detail on the disc stands reliably above the noise."}, None
    px = final_scale / f
    size = (f"about {_two(arcsec_px / f)} arcseconds ({_two(px)} pixels)" if arcsec_px else f"about {_two(px)} pixels")
    wins = noise_wins(lum, nlum, curve[1], f, geo["sd"])
    area = float(wins.sum() / max((geo["sd"] > 0).sum(), 1))
    finer = finer_contrast(final_lum, geo["inner"], f)
    text = f"Detail finer than {size} is not reliable here."
    if by == "telescope":
        text += " That is the telescope's own limit."
    elif by == "pixels":
        text = f"Detail is reliable down to {size}, the finest the picture's pixels hold."
    if by != "pixels" and finer >= SHOWS:
        text += " The picture still shows texture that fine: take it for noise."
    if lossy:
        text += " The video was compressed, which adds false detail that this figure can miss."
    rep = {"known": True, "limited_by": by, "finest_px": round(px, 2),
           "finest_arcsec": round(arcsec_px / f, 3) if arcsec_px else None, "noise_area": round(area, 3),
           "finer_contrast": round(finer, 4), "text": text}
    return rep, wins


def picture(final, wins, rep: dict, path=None, width: int = 640) -> np.ndarray:
    """The finished picture in grey with amber where the noise wins, a ring as wide as the finest reliable
    detail, and the sentence below. final, wins: cropped alike."""
    g = final if final.ndim == 2 else final.mean(axis=2)
    k = max(1.0, width / g.shape[1])
    size = (int(round(g.shape[1] * k)), int(round(g.shape[0] * k)))
    g = np.clip(cv2.resize(g.astype(np.float32), size, interpolation=cv2.INTER_CUBIC), 0, 1)
    out = np.repeat(g[..., None], 3, axis=2)
    m = cv2.GaussianBlur(cv2.resize(wins.astype(np.float32), size, interpolation=cv2.INTER_LINEAR), (0, 0), k)[..., None]
    out = to_uint8(out * (1 - 0.55 * m) + 0.55 * m * (0.35 + 0.65 * out) * np.float32(AMBER) / 255.0)
    if rep.get("finest_px"):
        r = max(2, int(round(0.5 * rep["finest_px"] * k)))
        c = (24 + r, 24 + r)
        cv2.circle(out, c, r, (235, 235, 235), 1, cv2.LINE_AA)
        cv2.putText(out, "finest reliable detail", (c[0] + r + 8, c[1] + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (235, 235, 235), 1,
                    cv2.LINE_AA)
    lines = _wrap(rep["text"] + (" Amber: here the noise is stronger than the planet's own detail already at that size." if wins.any() else ""),
                  size[0] - 20)
    strip = np.full((14 + 20 * len(lines), size[0], 3), 24, np.uint8)
    for i, ln in enumerate(lines):
        cv2.putText(strip, ln, (10, 22 + 20 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (225, 225, 225), 1, cv2.LINE_AA)
    out = np.vstack([out, strip])
    if path is not None:
        from astrocore.lucky.sources import imwrite
        imwrite(path, out)
    return out


def _wrap(text: str, width: int) -> list[str]:
    lines = [""]
    for word in text.split():
        t = f"{lines[-1]} {word}".strip()
        if lines[-1] and cv2.getTextSize(t, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)[0][0] > width:
            lines.append(word)
        else:
            lines[-1] = t
    return lines
