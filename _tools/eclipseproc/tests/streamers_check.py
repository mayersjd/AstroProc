"""The streamers look (#1104): streamers.look_streamers on drawn coronas with noise of known strength.

Each corona is drawn as a colour mosaic with noise, and the colours filled in as the HDR stage does. It is rendered twice
with different noise: what the two pictures share is real, and their difference is noise.

  * the noise worked out from the picture (its variance) is right within 30 % in every band;
  * streamers come out at least 0.8 times as strong as in the enhanced look, with less than a quarter of its grain, and
    stand out of the grain at least 6 times better;
  * streamers half as strong, near the noise, still stand at least 5 times above the grain (together with the
    strength asked for above, this brackets NOISE_MARGIN: a smaller one lets grain through, a larger one takes detail);
  * streamers that fade with distance show at 1.5 Moon radii, with 0.15 to 0.4 of the strength they have next to the Moon;
  * no rings: in a smooth corona without noise, what is left next to the Moon is under 0.3 of 255 levels;
  * no wide band where the frame's edge cuts the circles round the Sun: a smooth corona stays within 3 of 255 levels of
    a smooth curve, here and in the enhanced look;
  * a corona with the same noise but no streamers stays smooth: no false ones;
  * arcs round the middle of the camera's frame, as an imperfect flat leaves, are taken out, and streamers stay;
  * a small Moon (a short lens) works too.

Run from the eclipseproc folder:  python tests/streamers_check.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import eclipseproc  # noqa: E402,F401  (finds astrocore)
from eclipseproc import imaging as im  # noqa: E402
from eclipseproc import render as rd  # noqa: E402
from eclipseproc import streamers as st  # noqa: E402
from eclipseproc.config import load_config  # noqa: E402

BAD = 0


def check(ok, what):
    global BAD
    BAD += not ok
    print(("ok   " if ok else "FAIL ") + what)


class Scene:
    """A corona on a frame whose middle isn't the Sun: 28 narrow streamers, contrast 0.4 %, falling as r^-5."""

    def __init__(self, r_moon=230.0, shape=(1000, 1500), noise=0.003):
        self.r, self.shape, self.noise = r_moon, shape, noise
        h, w = shape
        self.c = (w / 2 + 0.25 * r_moon, h / 2 - 0.2 * r_moon)
        yy, xx = np.indices(shape, np.float32)
        self.rr = np.hypot(xx - self.c[0], yy - self.c[1])
        self.pa = np.arctan2(yy - self.c[1], xx - self.c[0])
        self.mid = np.hypot(xx - (w - 1) / 2, yy - (h - 1) / 2)
        self.valid = self.rr > r_moon
        self.pattern = np.sin(28 * self.pa)

    def draw(self, streamers=0.004, arcs=0.0, seed=0) -> np.ndarray:
        lum = 1000 * np.maximum(self.rr / self.r, 0.9) ** -5 * (1 + streamers * self.pattern) * \
            (1 + arcs * np.sin(2 * np.pi * self.mid / (0.18 * self.r)))
        # noise a fixed share of the light at the limb, growing as the light falls (photons)
        sig = self.noise * np.sqrt(np.maximum(lum, 1) * 1000)
        raw = (lum + np.random.default_rng(seed).normal(0, 1, self.shape) * sig).astype(np.float32)
        return im.demosaic_bilinear(raw, [[0, 1], [3, 2]]) * self.valid[..., None]

    def look(self, fn, hs, **kw) -> np.ndarray:
        return fn(self.draw(**kw), self.valid, self.c, self.r, hs).mean(axis=-1)

    def measure(self, fn, hs, **kw) -> tuple[float, float]:
        """(how strong the streamers are, the grain) between 1.2 and 1.75 Moon radii, 0..1 scale."""
        a, b = (self.look(fn, hs, seed=s, **kw) for s in (1, 2))
        sel = (self.rr > 1.2 * self.r) & (self.rr < 1.75 * self.r)
        p = self.pattern[sel] - self.pattern[sel].mean()
        both = 0.5 * (a + b)[sel]
        fine = (a - b) - cv2.GaussianBlur(a - b, (0, 0), 0.05 * self.r)
        return float((both * p).sum() / (p * p).sum()), float(fine[sel].std() / np.sqrt(2))


def check_noise_model(hs) -> None:
    s = Scene()
    blurs = st.band_blurs(s.r)
    pics = [np.log(im.luminance(s.draw(seed=k)) + 1.0) for k in (3, 4)]
    w = s.valid.astype(np.float32)
    sel = (s.rr > 1.3 * s.r) & (s.rr < 1.8 * s.r)
    band = lambda e, k: st._blur(e * w, blurs[k]) - st._blur(e * w, blurs[k + 1])        # noqa: E731
    mean = lambda e: e - np.log(1000 * np.maximum(s.rr / s.r, 0.9) ** -5 + 1.0)          # noqa: E731
    guess = st._local_variance(band(mean(pics[0]), 0), w)
    off = []
    for k, step in enumerate(st.noise_ladder(tuple(blurs), True)):
        true = float((band(pics[0] - pics[1], k)[sel] ** 2).mean() / 2)
        off.append(float((guess[sel] * step).mean() / true))
    check(max(abs(x - 1) for x in off[:4]) < 0.3, f"the noise in each band, over the true: {[round(x, 2) for x in off]}")


def check_no_rings(hs) -> None:
    """The corona's fall with distance is taken out without steps: they drew rings hugging the Moon (#1192)."""
    s = Scene(r_moon=330.0, shape=(1400, 1900), noise=0.0)
    y = s.look(st.look_streamers, hs, streamers=0.0) * 255
    k = np.floor(s.rr).astype(int)
    at = lambda px: float(y[k == int(s.r) + px].mean())           # noqa: E731
    line = np.array([at(px) for px in range(8, 70)])
    rough = line - np.convolve(np.pad(line, 6, mode="reflect", reflect_type="odd"), np.ones(13) / 13, "valid")
    check(rough.std() < 0.3, f"rings next to the Moon in a smooth corona: {rough.std():.2f} of 255 levels rms")


def check_fading(hs, waves=60) -> None:
    """Streamers whose contrast fades with distance, 2 % at the limb and 0.12 % at 1.5 Moon radii, in noise. They show
    out there, but fainter than next to the Moon. They were drawn half as strongly there, though 16 times fainter (#1625)."""
    s = Scene(r_moon=340.0, shape=(1400, 1900), noise=0.0004)
    wave = np.sin(waves * s.pa)
    s.pattern = wave * np.maximum(s.rr / s.r, 0.9) ** -7
    keep, seen = st.detail, []

    def note(*a):
        seen.append(keep(*a))
        return seen[-1]
    st.detail = note
    try:
        for seed in (11, 12):
            s.look(st.look_streamers, hs, streamers=0.02, seed=seed)
    finally:
        st.detail = keep
    (a, _), (b, _) = seen
    ring = lambda lo, hi: s.valid & (s.rr > lo * s.r) & (s.rr < hi * s.r)                    # noqa: E731
    drawn = lambda q: float((a[q] * wave[q]).sum() / (wave[q] ** 2).sum())                   # noqa: E731
    near, far, out = drawn(ring(1.08, 1.2)), drawn(ring(1.45, 1.55)), ring(1.45, 1.55)
    noise = float((a - b)[out].std() / np.sqrt(2))
    check(0.15 < far / near < 0.4 and far > 8 * noise,
          f"streamers that fade: drawn {near:.4f} next to the Moon, {far:.4f} at 1.5 Moon radii, with noise of {noise:.4f}")


def check_no_band(hs) -> None:
    """A smooth corona that falls faster in some directions, on a frame whose edge cuts the circles round the Sun: a dark
    band ran parallel to the limb, 17 levels from trough to crest (#1624)."""
    s = Scene(r_moon=340.0, shape=(1155, 1734))
    s.c = (963.0, 671.0)
    yy, xx = np.indices(s.shape, np.float32)
    s.rr, pa = np.hypot(xx - s.c[0], yy - s.c[1]), np.arctan2(yy - s.c[1], xx - s.c[0])
    s.valid = (s.rr > s.r) & (s.mid < 0.51 * s.shape[1])
    lum = np.maximum(s.rr / s.r, 0.9) ** (-5 + 0.5 * np.cos(2 * pa) + 0.4 * np.sin(pa))
    rgb = np.repeat((lum * s.valid)[..., None], 3, -1).astype(np.float32)
    side = s.valid & (np.cos(pa - np.pi) > 0.95)                                # where the data reaches furthest
    k = np.round(s.rr / s.r / 0.05).astype(int)
    at = np.arange(25, 44)                                                     # 1.25 to 2.15 Moon radii
    for name, fn in (("streamers", st.look_streamers), ("enhanced", rd.look_enhanced)):
        y = fn(rgb, s.valid, s.c, s.r, hs).mean(axis=-1) * 255
        line = np.array([y[side & (k == i)].mean() for i in at])
        band = np.ptp(line - np.polyval(np.polyfit(np.log(at), line, 4), np.log(at)))
        check(band < 3, f"band parallel to the limb in the {name} look of a smooth corona: {band:.1f} of 255 levels")


def main() -> int:
    hs = load_config()["hdr"]
    check_noise_model(hs)
    s = Scene()
    (sig0, grain0), (sig1, grain1) = s.measure(rd.look_enhanced, hs), s.measure(st.look_streamers, hs)
    check(sig1 > 0.8 * sig0 and sig1 / grain1 > 6 * sig0 / grain0, f"streamers {sig0:.4f} in the enhanced look, {sig1:.4f} in this one")
    check(grain1 < 0.25 * grain0, f"grain {grain0:.4f} in the enhanced look, {grain1:.4f} in this one")
    sig2, grain2 = s.measure(st.look_streamers, hs, streamers=0.002)
    check(sig2 > 5 * grain2, f"streamers half as strong: {sig2:.4f}, grain {grain2:.4f}")
    check_no_rings(hs)
    check_no_band(hs)
    check_fading(hs)
    plain = s.look(st.look_streamers, hs, streamers=0.0, seed=5)
    ring = (s.rr > 1.2 * s.r) & (s.rr < 1.75 * s.r)
    k = (s.rr[ring] / 4).astype(int)
    flat = np.bincount(k, plain[ring]) / np.maximum(np.bincount(k), 1)
    false = float((plain[ring] - flat[k]).std())
    check(false < 0.15 * sig1, f"no false streamers in a smooth corona with that noise: {false:.4f} against {sig1:.4f}")
    # arcs of the optics, as strong as the streamers
    a = s.look(st.look_streamers, hs, arcs=0.004, seed=6)
    keep, st.optics_arcs = st.optics_arcs, lambda f, *_a: np.zeros_like(f)
    b = s.look(st.look_streamers, hs, arcs=0.004, seed=6)
    st.optics_arcs = keep
    out = (s.rr > 1.55 * s.r) & (s.rr < 1.75 * s.r)
    q = np.sin(2 * np.pi * s.mid / (0.18 * s.r))[out]
    size = lambda v, p: float(((v[out] - v[out].mean()) * (p - p.mean())).sum() / ((p - p.mean()) ** 2).sum())  # noqa: E731
    check(size(a, q) < 0.35 * size(b, q), f"arcs round the frame's middle: {size(b, q):.4f} left in, {size(a, q):.4f} taken out")
    p = s.pattern[out]
    # in a corona without arcs, looking for them costs the streamers little
    c = s.look(st.look_streamers, hs, seed=6)
    st.optics_arcs = lambda f, *_a: np.zeros_like(f)
    b = s.look(st.look_streamers, hs, seed=6)
    st.optics_arcs = keep
    check(size(c, p) > 0.85 * size(b, p), f"streamers there, no arcs drawn: {size(b, p):.4f}, {size(c, p):.4f} with the arcs looked for")
    small = Scene(r_moon=30.0, shape=(300, 400), noise=0.001)
    y = small.look(st.look_streamers, hs, seed=7)
    check(np.isfinite(y).all() and y[(small.rr > 1.3 * 30) & (small.rr < 2 * 30)].std() > 0.005, "a Moon 60 px across")
    half = st.look_streamers(s.draw(seed=8), s.valid, s.c, s.r, {**hs, "resolution": "half"})
    check(np.isfinite(half).all(), "half resolution")
    print("streamers look: " + (f"{BAD} FAILED" if BAD else "all passed"))
    return 1 if BAD else 0


if __name__ == "__main__":
    raise SystemExit(main())
