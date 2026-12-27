#!/usr/bin/env python3
"""Make the sample photo library: SYNTHETIC captures with known answers, so you can try the tools
before pointing them at your own library. Nothing here is a real photo, though the Moon and Jupiter
are drawn from real maps of them.

    python sample_data/make_sample_data.py                 # writes sample_data/synthetic-sample (replaces it)
    python sample_data/make_sample_data.py --out D:\\Sample # somewhere else
    python sample_data/make_sample_data.py --only nebula --if-missing   # one target, if it isn't made yet
    python sample_data/make_sample_data.py --for deepskyproc --if-missing   # what deepskyproc's sample run uses

The library is not kept in the repository (#336): run_samples.py, dev/compare_runs.py samples and AstroProc's
sample run make it the first time it is needed, only the targets they use. A file in it, .sample.json, says
which targets are made and with which recipe; a library made with an older recipe is made again. AstroProc knows
the sample by that file and marks its results as synthetic (#1282); a README.txt says it to anyone who looks in.

The library (a photo library as the tools expect it, one folder per target and date):

  Jupiter/2026-01-10/         80-frame SER video of Jupiter (colour camera, a 400 x 320 region), and darks
  NGC 9999 - Sample Nebula/2026-01-15/8 light, 3 dark, 3 flat and 3 bias FITS frames of a star field with a nebula
  Moon/2026-05-26/            a whole lunar disc (30-frame SER, mono camera, drifting), darks and a flat
  Sun/2026-05-01/             a whole solar disc (30-frame SER, mono camera, drifting), darks and a flat
  Total Eclipse/2026-08-12/   the eclipse from Reykjavik: 54 DNG raws from a DSLR on a small
                              refractor (partial phases, diamond rings, beads, corona brackets),
                              flats, darks and bias (sample_eclipse.py)
  C2020 F3 NEOWISE/2020-07-18/ the comet from Greenwich: 23 DNG raws from a DSLR with a 200 mm lens
                              (30 s and 2 s frames), darks, flats and bias (sample_comet.py)

and, beside the library, sample_gear.json (the cameras, telescopes and lenses that "took" them),
sample_site.json (the Royal Observatory, Greenwich, first: the Moon's phase is drawn for that sky;
and Hallgrimskirkja, Reykjavik, where the eclipse frames' GPS puts them) and sample_astroplan.json
(astroplan's watch list for the sample run; not made by this script).

The pictures (#336): the Moon and Jupiter from the maps astroplan bundles (NASA's LRO mosaic and
Cassini's map), turned and lit for their dates; the Sun with limb darkening, granulation, faculae and
spot groups; the nebula with structure at every scale and dust lanes, in a real star field (2MASS's
stars around RA 105, Dec +35); the eclipse and the comet from sample_eclipse.py and sample_comet.py. The
frames get seeing, drift, noise, vignetting and calibration frames from astrocore.lucky.synthetic and
the code here, in 8 or 16 bits (the DSLR's raws are DNG with lossless compression, dng.py); the whole
library is about 80 MB. The Sun, the Moon and the comet are where the ephemeris and JPL Horizons put
them, and the comet's and the nebula's stars are the Two Micron All Sky Survey's (comet_neowise_sky.json and
nebula_sky.json, made by dev/sample_stars.py, so no internet is needed). The seeds
are fixed: the same script writes the same library.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
NAME = "synthetic-sample"                               # the library's folder says what its photos are (#1282)
DEFAULT_OUT = ROOT / "sample_data" / NAME
# The recipe: raise it whenever a generator changes what it draws, so that a library made before is made again.
# #336: 2 the Moon (LRO), 3 Jupiter (Cassini), 4 the Sun, 5 the nebula, 6 its real stars; #1281: 7 Jupiter's tones;
# #1417: 8 the nebula's and the comet's stars from 2MASS
RECIPE = 8
STAMP = ".sample.json"                                  # in the library: the recipe and the targets made
README = "README.txt"
README_TEXT = """SYNTHETIC SAMPLE: these are not real photos.

Every file here was made by a script that comes with AstroProc (_tools/sample_data/make_sample_data.py), so
that the tools can be tried and tested on photos with a known answer. The Moon and Jupiter are drawn from
NASA's maps of them, and the nebula and the comet stand among real stars, but nobody took these pictures.

If you share a result made from them, please say that it is synthetic.

This folder can be deleted: AstroProc makes it again when it is needed. Results of runs on it are in
_processed.
"""
PARTS = ("jupiter", "nebula", "moon", "sun", "eclipse", "comet")
# the targets each tool's sample run uses
FOR_TOOL = {"planetproc": ("jupiter",), "deepskyproc": ("nebula",), "lunarproc": ("moon",), "solarproc": ("sun",),
            "eclipseproc": ("eclipse",), "cometproc": ("comet",), "astroplan": ()}
sys.path.insert(0, str(Path(__file__).resolve().parent))          # dng, sample_dslr, sample_eclipse, sample_comet
for tool in ("astrocore", "deepskyproc", "planetproc", "solarproc", "lunarproc", "astroplan"):
    sys.path.insert(0, str(ROOT / tool))
sys.path.insert(0, str(ROOT / "deepskyproc" / "tests"))

SITE = {"lat": 51.4779, "lon": -0.0015, "h": 45.0}      # the Royal Observatory, Greenwich
PIXEL_UM = 3.75
MOON_H, MOON_W = 600, 800                              # the Moon frames (#336)
MOON_R = 240.0                                         # the Moon's radius in them


def ser(path: Path, frames, t0: float, camera: str, bayer=None, step: float = 0.05, settings: str = ""):
    from astrocore.lucky import sources
    path.parent.mkdir(parents=True, exist_ok=True)
    sources.write_ser(path, frames, bayer=bayer, instrument=camera,
                      times=t0 + np.arange(len(frames)) * step)
    path.with_name(path.stem + ".CameraSettings.txt").write_text(
        f"[{camera}]\nGain=100\nExposure=4ms\n{settings}")


def dark_frames(n: int, shape, level: int, seed: int):
    rng = np.random.default_rng(seed)
    return [(level + rng.integers(0, 3, shape)).astype(np.uint8) for _ in range(n)]


def flat_frames(vig, n: int, level: float, black: float, seed: int):
    rng = np.random.default_rng(seed)
    return [np.clip(level * vig + black + rng.normal(0, 1.5, vig.shape), 0, 255).astype(np.uint8) for _ in range(n)]


def vignette(h, w, dust_at):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    v = 1 - 0.25 * (np.hypot(xx - w / 2, yy - h / 2) / (0.65 * w)) ** 2
    return (v * (1 - 0.3 * (np.hypot(xx - dust_at[0], yy - dust_at[1]) < 5))).astype(np.float32)


# ------------------------------------------------------------------------------ the planet
JUP_H, JUP_W = 320, 400                                # Jupiter's frames: a region of the camera's sensor (#336)
JUP_R = 80.0                                           # Jupiter's equatorial radius in them, px
JUP_T0 = dt.datetime(2026, 1, 10, 3, 0, tzinfo=dt.timezone.utc)


def _pa(ra, dec, ra2, dec2) -> float:
    """The position angle (deg, from north through east) of the direction (ra2, dec2) seen from (ra, dec)."""
    ra, dec, ra2, dec2 = (np.radians(v) for v in (ra, dec, ra2, dec2))
    return float(np.degrees(np.arctan2(np.cos(dec2) * np.sin(ra2 - ra),
                                       np.sin(dec2) * np.cos(dec) - np.cos(dec2) * np.sin(dec) * np.cos(ra2 - ra)))
                 % 360)


def jupiter_look(t0: dt.datetime):
    """How Jupiter looks at t0, from astrocore's built-in ephemeris (no internet): its size, the face turned to
    us (System II's central meridian), the north pole's tilt and position angle, and the phase and the Sun's
    direction, as astroplan's framing preview takes them from Horizons."""
    from astroplan import discs
    from astroplan import targets as T

    from astrocore import planets as P
    from astrocore import sunmoon
    b = P.builtin("Jupiter", t0)
    pole_pa = _pa(b["ra"], b["dec"], *P.POLES["Jupiter"])
    g = np.array(P.geocentric("Jupiter", t0))                         # the Earth to Jupiter (au, equatorial)
    s_ra, s_dec, s_km = sunmoon.geocentric(t0)["sun"]
    ra, de = np.radians(s_ra), np.radians(s_dec)
    s_au = s_km / 149597870.7 * np.array([np.cos(de) * np.cos(ra), np.cos(de) * np.sin(ra), np.sin(de)])
    to_sun, to_earth = s_au - g, -g
    phase = float(np.degrees(np.arccos(np.dot(to_sun, to_earth) / (np.linalg.norm(to_sun) * np.linalg.norm(to_earth)))))
    cm = P.central_meridian("Jupiter", t0, "system_II")
    return discs.Look(name="Jupiter", kind=T.PLANET, diam_arcsec=b["ang_diam"], illum=(1 + np.cos(np.radians(phase))) / 2,
                      sun_pa=_pa(b["ra"], b["dec"], s_ra, s_dec) if phase > 0.3 else None, phase_deg=phase,
                      pole_pa=pole_pa, tilt=P.sub_earth_latitude("Jupiter", t0), sub_lon_east=-cm)


def jupiter_truth(t0: dt.datetime, h: int, w: int, r: float) -> np.ndarray:
    """Jupiter at t0 (B, G, R float32, 0..1, north up, east left, centred): Cassini's map that astroplan bundles
    (data/maps/jupiter.jpg, PIA07782, NASA/JPL/Space Science Institute; see DATA-CREDITS.md) on the flattened
    globe, as astroplan's framing preview draws it (#336). The map is from December 2000, so its Great Red Spot
    isn't where it was that night.

    The map's tones are taken as they are (#1281). It is a picture made to be looked at, and undoing a screen's
    curve (a power of 2.2) would seem to be the way back to linear light, but it isn't: it makes the belts far
    darker than Jupiter's. Measured reflectivities (Mendikoa et al. 2017, A&A 607, A72, table A1, central
    meridian) put the North Equatorial Belt at 0.85, 0.79 and 0.72 of the Equatorial Zone in R, V and B. The
    map has 0.81, 0.64 and 0.49 as it is, and 0.62, 0.37 and 0.21 with the power."""
    from astroplan import discs
    rgba = np.asarray(discs.render(jupiter_look(t0), r), dtype=np.float32) / 255.0
    lin = rgba[..., :3] * rgba[..., 3:]
    side = lin.shape[0]
    out = np.zeros((h, w, 3), np.float32)
    y0, x0 = int(round(h / 2 - side / 2)), int(round(w / 2 - side / 2))
    out[y0:y0 + side, x0:x0 + side] = lin[..., ::-1]                   # RGB -> BGR
    return np.clip(out * (0.85 / max(float(np.percentile(lin[lin.sum(axis=2) > 0], 99.9)), 1e-6)), 0, 1)


def planet(out: Path, gear_focal: dict):
    import cv2
    rng = np.random.default_rng(7)
    h, w, r = JUP_H, JUP_W, JUP_R
    sky = jupiter_truth(JUP_T0, h, w, r)

    def disc():                                         # one frame: drift, seeing blur, noise
        m = np.float32([[1, 0, rng.normal(0, 3.0)], [0, 1, rng.normal(0, 3.0)]])
        img = cv2.warpAffine(sky, m, (w, h), flags=cv2.INTER_LINEAR)
        img = cv2.GaussianBlur(img, (0, 0), float(rng.uniform(1.2, 3.0)))
        return np.clip(img + rng.normal(0, 0.02, img.shape), 0, 1)

    def mosaic(bgr):                                    # RGGB
        raw = np.zeros(bgr.shape[:2], np.float32)
        raw[0::2, 0::2] = bgr[0::2, 0::2, 2]
        raw[0::2, 1::2] = bgr[0::2, 1::2, 1]
        raw[1::2, 0::2] = bgr[1::2, 0::2, 1]
        raw[1::2, 1::2] = bgr[1::2, 1::2, 0]
        return raw

    from astrocore import planets as P
    from astrocore.lucky import sources
    day = out / "Jupiter" / "2026-01-10"
    day.mkdir(parents=True, exist_ok=True)
    start = "2026-01-10T03:00:00.0000000Z"
    sources.write_ser(day / "2026-01-10-0300_0_.ser", ((mosaic(disc()) * 235).astype(np.uint8) for _ in range(80)),
                      bayer="RGGB", instrument="ZWO ASI224MC")
    template = "[ZWO ASI224MC]\nFrameType={ft}\nColour Space=RAW8\nGain=300\nExposure=5.0000ms\nStartCapture={s}\nFrameCount={n}\n"
    (day / "2026-01-10-0300_0_.CameraSettings.txt").write_text(template.format(ft="Light", s=start, n=80))
    dk = out / "Cameras" / "ZWO ASI 224MC" / "Darks"
    dk.mkdir(parents=True, exist_ok=True)
    sources.write_ser(dk / "2026-01-09-2200_0_.ser",
                      (np.full((h, w), 3, np.uint8) + rng.integers(0, 2, (h, w)).astype(np.uint8) for _ in range(10)),
                      bayer="RGGB", instrument="ZWO ASI224MC")
    (dk / "2026-01-09-2200_0_.CameraSettings.txt").write_text(
        template.format(ft="Dark", s="2026-01-09T22:00:00.0000000Z", n=10))
    r_arcsec = P.builtin("Jupiter", JUP_T0)["ang_diam"] / 2
    gear_focal["Jupiter"] = round(206.265 * PIXEL_UM / (r_arcsec / r))


# ------------------------------------------------------------------------------ the nebula
NH, NW = 600, 900                                      # the nebula frames (a Bayer mosaic, RGGB; #336)
VIGNETTING = 0.4                                       # how much darker the corners are (the flats show it)
BLACK = 128.0                                          # the sensor's black level, ADU
NEB_FWHM = 2.6                                         # the stars' FWHM, px: about 6.7" at the lens's 2.6"/px
NEB_MAG_LIMIT = 17.5                                   # the faintest star drawn (G)
NEB_MAG_SAT = 10.5                                     # a star this bright fills one frame's 12 bits in its core
NEB_SCALE = 206.265 * 3.76 / 300.0                     # arcsec a px: the sample 300 mm lens and 3.76 um pixels
NEB_SKY = Path(__file__).resolve().parent / "nebula_sky.json"   # 2MASS around the field (#336, #1417)


def _octaves(rng, h, w, sigmas, slope=0.8):
    """Multi-scale noise: gaussian-smoothed noise at each sigma, the larger scales stronger (1 / f^slope)."""
    from scipy import ndimage
    out = np.zeros((h, w), np.float32)
    for s in sigmas:
        n = ndimage.gaussian_filter(rng.normal(0, 1, (h, w)).astype(np.float32), s)
        out += n / max(float(n.std()), 1e-9) * s ** slope
    return out / max(float(out.std()), 1e-9)


def nebula_stars():
    """The real stars of the sample field on the sensor (#336): x, y (px), G and BP-RP, for the stars within 20 px
    of the frame. A gnomonic projection about the field's centre, north up and east left (as seen), at the
    sample 300 mm lens's 2.6" a px. A star with no BP-RP gets 0.9, the field's usual colour."""
    sky = json.loads(NEB_SKY.read_text(encoding="utf-8"))
    s = np.array([[r[0], r[1], r[2], 0.9 if r[3] is None else r[3]] for r in sky["stars"]], float)
    ra, dec = np.radians(s[:, 0]), np.radians(s[:, 1])
    a0, d0 = np.radians(sky["centre"][0]), np.radians(sky["centre"][1])
    cosc = np.sin(d0) * np.sin(dec) + np.cos(d0) * np.cos(dec) * np.cos(ra - a0)
    xi = np.cos(dec) * np.sin(ra - a0) / cosc
    eta = (np.cos(d0) * np.sin(dec) - np.sin(d0) * np.cos(dec) * np.cos(ra - a0)) / cosc
    scale = np.radians(NEB_SCALE / 3600)
    x, y = NW / 2 - xi / scale, NH / 2 - eta / scale
    keep = (x > -20) & (x < NW + 20) & (y > -20) & (y < NH + 20)
    return x[keep], y[keep], s[keep, 2], np.clip(s[keep, 3], -0.2, 3.0)


def nebula_scene():
    """The sky (#336): a real star field, 2MASS's stars around RA 105, Dec +35 down to G 17.5 with magnitudes and
    colours estimated from their own (nebula_sky.json, so the frames come out the same without the internet), and
    an emission nebula with structure at every scale: a bright core and a fainter wing, filaments, knots and
    dark dust lanes, H-alpha red outside and the oxygen teal of its hot core. Positions in px, fluxes in ADU a
    frame, the nebula in ADU a pixel."""
    from scipy import ndimage
    rng = np.random.default_rng(11)
    x, y, g, bprp = nebula_stars()
    peak = 3900.0 * 2 * np.pi * (NEB_FWHM / 2.3548) ** 2                  # total ADU that fills the core
    flux = peak * 10 ** (-0.4 * (g - NEB_MAG_SAT))
    c = np.clip(bprp - 0.82, -1.0, 2.5)
    colour = np.stack([np.exp(0.35 * c), np.ones_like(c), np.exp(-0.45 * c)], axis=-1)   # R, G, B
    yy, xx = np.mgrid[0:NH, 0:NW].astype(np.float32)
    cx, cy = NW * 0.55, NH * 0.47
    u, v = (xx - cx) / 210, (yy - cy) / 150
    env = np.exp(-(u ** 2 + v ** 2) ** 0.8) + 0.55 * np.exp(-(((xx - cx + 190) / 140) ** 2 + ((yy - cy - 70) / 90) ** 2))
    tex = _octaves(rng, NH, NW, (2, 4, 8, 16, 32, 64))
    # filaments: ridges of noise drawn out along one direction, only where a larger pattern allows (wisps)
    big = max(NH, NW) + 200
    streak = ndimage.gaussian_filter(rng.normal(0, 1, (big, big)).astype(np.float32), (6, 30))
    streak = ndimage.rotate(streak, 35, reshape=False, order=1)[100:100 + NH, 100:100 + NW]
    ridge = ndimage.gaussian_filter(np.clip(1 - np.abs(streak / max(float(streak.std()), 1e-9)), 0, None) ** 4, 2.0)
    patch = np.clip(_octaves(rng, NH, NW, (40, 80)) - 0.2, 0, None)
    fil = ridge * patch
    knots = ndimage.gaussian_filter((rng.random((NH, NW)) > 0.99993).astype(np.float32), 2.0) * 40
    # dust: fractal clouds of every size, and one dark lane curving across the core
    lane = np.exp(-((yy - cy - 25 - 0.0018 * (xx - cx) ** 2 + 0.25 * (xx - cx)) / 14) ** 2)
    dust = (np.clip(_octaves(rng, NH, NW, (5, 12, 25, 50)) - 0.7, 0, None) * 0.9
            + lane * np.clip(0.6 + 0.5 * _octaves(rng, NH, NW, (4, 9)), 0, None))
    gas = env * np.exp(0.5 * tex) * (0.8 + 0.8 * fil) + env * knots
    gas *= np.exp(-1.8 * dust)
    gas = 300 * gas / float(np.percentile(gas, 99.95))
    core = np.exp(-((u / 0.55) ** 2 + (v / 0.5) ** 2))                    # the hot core: oxygen's teal
    neb = np.stack([gas * (1.0 - 0.35 * core), gas * (0.38 + 0.35 * core), gas * (0.30 + 0.55 * core)])
    return x, y, flux, colour, neb.astype(np.float32)


def nebula_frame(kind, exposure, seed, dither=(0.0, 0.0), scene=None):
    """One RGGB mosaic (float ADU): a light, a dark (kind 'dark') or a bias (kind 'bias')."""
    from scipy import ndimage
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:NH, 0:NW].astype(np.float32)
    rgb = np.zeros((3, NH, NW), np.float32)
    if kind == "light":
        x, y, flux, colour, neb = scene
        beta = 3.0
        alpha = NEB_FWHM / (2 * np.sqrt(2 ** (1 / beta) - 1))
        for xs, ys, f, c in zip(x + dither[0], y + dither[1], flux, colour, strict=True):
            half = 6 if f < 2e4 else 16
            x0, x1, y0, y1 = int(xs) - half, int(xs) + half + 1, int(ys) - half, int(ys) + half + 1
            if x1 < 0 or y1 < 0 or x0 >= NW or y0 >= NH:
                continue
            x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, NW), min(y1, NH)
            r2 = ((xx[y0:y1, x0:x1] - xs) ** 2 + (yy[y0:y1, x0:x1] - ys) ** 2) / alpha ** 2
            g = (beta - 1) / (np.pi * alpha ** 2) * (1 + r2) ** (-beta) * f        # a Moffat star (beta 3)
            for ch in range(3):
                rgb[ch, y0:y1, x0:x1] += g * c[ch]
        for ch in range(3):
            rgb[ch] += ndimage.shift(neb[ch], (dither[1], dither[0]), order=1, mode="nearest")
        sky = 400 * (1 + 0.08 * xx / NW) * exposure / 120.0       # a faint sky glow
        rgb += sky[None] * np.array([1.1, 1.0, 0.8], np.float32)[:, None, None]
        rgb *= (1 - VIGNETTING * (np.hypot(xx - NW / 2, yy - NH / 2) / (0.6 * NW)) ** 2)[None]   # vignetting
    if kind == "flat":                                                # an evenly lit screen through the same vignetting
        # near the flat check's 45 % of the 16-bit range the FITS files say they have: dimmer flats made the
        # sample's own run warn that its flats were under-exposed (#476)
        rgb += 26000 * np.array([1.1, 1.0, 0.8], np.float32)[:, None, None]
        rgb *= (1 - VIGNETTING * (np.hypot(xx - NW / 2, yy - NH / 2) / (0.6 * NW)) ** 2)[None]
    raw = np.zeros((NH, NW), np.float32)                              # RGGB
    raw[0::2, 0::2] = rgb[0][0::2, 0::2]
    raw[0::2, 1::2] = rgb[1][0::2, 1::2]
    raw[1::2, 0::2] = rgb[1][1::2, 0::2]
    raw[1::2, 1::2] = rgb[2][1::2, 1::2]
    if kind not in ("bias", "flat"):
        raw += 0.04 * exposure                                          # dark current
        hot = np.random.default_rng(5).integers(0, [NH, NW], (30, 2))   # the same hot pixels in every frame
        raw[hot[:, 0], hot[:, 1]] += 0.9 * exposure
    raw += rng.normal(0, 1, raw.shape) * np.sqrt(np.clip(raw, 0, None) + 9)          # shot and read noise
    raw += BLACK + np.random.default_rng(6).normal(0, 1.5, (NH, 1))                  # bias, with row banding
    return np.clip(np.rint(raw), 0, 65535 if kind == "flat" else 4095)   # 12-bit frames; flats as bright as asked


def nebula(out: Path):
    from astrocore import readers as R

    def fits(path, img, t, imagetyp, exposure):
        path.parent.mkdir(parents=True, exist_ok=True)
        R.write_fits(path, img, {"IMAGETYP": imagetyp, "EXPTIME": float(exposure), "GAIN": 100,
                                 "DATE-OBS": t.isoformat(timespec="milliseconds"), "INSTRUME": "ZWO ASI533MC Pro",
                                 "BAYERPAT": "RGGB", "XBAYROFF": 0, "YBAYROFF": 0, "FOCALLEN": 300.0,
                                 "XPIXSZ": 3.76, "YPIXSZ": 3.76})

    exp = 120.0
    t = dt.datetime(2026, 1, 15, 21, 0, tzinfo=dt.timezone.utc)
    tgt = out / "NGC 9999 - Sample Nebula" / "2026-01-15"
    scene = nebula_scene()
    drng = np.random.default_rng(3)
    for i in range(8):                                                  # dithered a few pixels between frames
        d = tuple(drng.uniform(-5, 5, 2))
        fits(tgt / f"Light_{i:03d}.fits", nebula_frame("light", exp, 100 + i, d, scene),
             t + dt.timedelta(seconds=(exp + 5) * i), "Light Frame", exp)
    for i in range(3):
        fits(tgt / "Darks" / f"Dark_{i:03d}.fits", nebula_frame("dark", exp, 200 + i),
             t + dt.timedelta(minutes=30, seconds=(exp + 5) * i), "Dark Frame", exp)
        fits(tgt / "Flats" / f"Flat_{i:03d}.fits", nebula_frame("flat", 0.5, 400 + i),
             t + dt.timedelta(minutes=40, seconds=i), "Flat Frame", 0.5)
        fits(tgt / "Bias" / f"Bias_{i:03d}.fits", nebula_frame("bias", 0.01, 300 + i),
             t + dt.timedelta(minutes=45, seconds=i), "Bias Frame", 0.01)


# ------------------------------------------------------------------------------ the Moon
def moon_truth(t0: dt.datetime, h: int, w: int, r: float) -> np.ndarray:
    """The Moon as a mono camera sees it at t0 from the sample site (float32, 0..1, north up, east left): the
    LRO colour mosaic that astroplan bundles (data/maps/moon.jpg, NASA/GSFC/Arizona State University; see
    DATA-CREDITS.md) on the globe turned by the libration and the axis, lit at the phase and from the bright
    limb's direction, as astroplan's framing preview draws it (#336)."""
    from astroplan import discs
    from astroplan import targets as T

    from astrocore import sunmoon
    md = sunmoon.moon_disc(t0, SITE)
    lk = discs.Look(name="Moon", kind=T.MOON, diam_arcsec=2 * md["sd_deg"] * 3600, illum=md["illuminated"],
                    sun_pa=md["bright_limb_pa_deg"], phase_deg=md["phase_angle_deg"], pole_pa=md["P_deg"],
                    tilt=md["libration_lat_deg"], sub_lon_east=md["libration_lon_deg"])
    rgba = np.asarray(discs.render(lk, r), dtype=np.float32) / 255.0
    lin = rgba[..., :3] ** 2.2 * rgba[..., 3:]                          # back to linear light
    lum = lin @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    side = lum.shape[0]
    truth = np.zeros((h, w), np.float32)
    y0, x0 = int(round(h / 2 - side / 2)), int(round(w / 2 - side / 2))
    truth[y0:y0 + side, x0:x0 + side] = lum
    return np.clip(truth * (0.82 / max(float(np.percentile(lum[lum > 0], 99.9)), 1e-6)), 0, 1)


def moon(out: Path, gear_focal: dict):
    from astrocore import sunmoon
    from astrocore.lucky import orient, synthetic
    t0 = dt.datetime(2026, 5, 26, 2, 0, tzinfo=dt.timezone.utc)
    day = out / "Moon" / "2026-05-26"
    h, w, r = MOON_H, MOON_W, MOON_R
    truth = moon_truth(t0, h, w, r)
    off = np.radians(orient.drift_offset_deg("moon", t0, SITE)["offset_deg"])
    frames, _b, _s = synthetic.capture(truth, 30, seed=2, drift_px=(1.2 * np.cos(off), -1.2 * np.sin(off)),
                                       max_value=255, blur=(0.9, 2.2))
    vig = vignette(h, w, (w * 0.58, h * 0.45))
    frames = [np.clip(f.astype(np.float32) * vig + 12, 0, 255).astype(np.uint8) for f in frames]
    ser(day / "moon_0200.ser", frames, t0.timestamp(), "SampleCam Moon")
    ser(day / "flats" / "flat.ser", flat_frames(vig, 5, 190, 12, 3), t0.timestamp() + 900, "SampleCam Moon")
    ser(day / "darks" / "dark_4ms.ser", dark_frames(5, (h, w), 12, 4), t0.timestamp() + 600, "SampleCam Moon")
    r_arcsec = sunmoon.apparent_radius_deg("moon", t0, SITE)[0] * 3600
    gear_focal["Moon"] = 206.265 * PIXEL_UM / (r_arcsec / r)


# ------------------------------------------------------------------------------ the Sun
SUN_H, SUN_W = 600, 800                                # the Sun's frames (#336)
SUN_R = 240.0                                          # the Sun's radius in them, px
SUN_T0 = dt.datetime(2026, 5, 1, 14, 0, tzinfo=dt.timezone.utc)
SUN_KM_PER_DEG = 696000.0 * np.pi / 180               # heliographic degree at the photosphere, km
# the sunspots, heliographic: (latitude, longitude from the central meridian (west +), the umbra's radius in
# degrees, the penumbra's in umbra radii): two groups south of the equator and one north, as in a busy month
SPOTS = [(-17.0, -28.0, 0.95, 2.4), (-15.5, -20.0, 0.40, 2.2), (-18.5, -35.0, 0.30, 2.6),
         (-16.0, -24.5, 0.08, 2.0), (12.0, 34.0, 0.60, 2.3), (13.0, 40.0, 0.25, 2.5), (-9.0, 62.0, 0.40, 2.2)]


def _helio(h, w, r, p_deg, b0_deg):
    """Per pixel of an h x w frame with the Sun centred, radius r, celestial north up, east left: the
    heliographic latitude and the longitude from the central meridian (deg, west +), mu (the cosine of
    the angle from the disc's centre) and whether it is on the disc."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    x, y = (xx + 0.5 - w / 2) / r, (h / 2 - yy - 0.5) / r            # x right (west), y up (north)
    p, b0 = np.radians(p_deg), np.radians(b0_deg)
    u = x * np.cos(p) + y * np.sin(p)                                 # towards the Sun's west
    v = -x * np.sin(p) + y * np.cos(p)                                # towards the Sun's north
    rr = u * u + v * v
    on = rr < 1
    z = np.sqrt(np.clip(1 - rr, 0, 1))
    lat = np.degrees(np.arcsin(np.clip(v * np.cos(b0) + z * np.sin(b0), -1, 1)))
    lon = np.degrees(np.arctan2(u, z * np.cos(b0) - v * np.sin(b0)))
    return lat, lon, z, on


def sun_truth(t0: dt.datetime, h: int, w: int, r: float, seed: int = 1) -> np.ndarray:
    """The Sun in white light at t0 (float32, 0..1, celestial north up, east left), as a mono camera behind
    a solar film sees it (#336): the limb darkening of the visible continuum, granulation at its real size
    for the image scale (cells about 1,400 km across, so only a faint mottle at a few arcseconds a pixel),
    faculae brightest towards the limb and around the spot groups, and spot groups with a dark umbra and a
    penumbra of radial filaments, foreshortened on the globe turned by the day's P and B0."""
    import cv2

    from astrocore import sunmoon
    rng = np.random.default_rng(seed)
    disc = sunmoon.sun_disc(t0)
    lat, lon, mu, on = _helio(h, w, r, disc["P_deg"], disc["B0_deg"])
    # limb darkening at about 550 nm (Pierce and Slaughter 1977): I/I0 = 1 - 0.47 (1 - mu) - 0.23 (1 - mu)^2
    img = 1 - 0.47 * (1 - mu) - 0.23 * (1 - mu) ** 2
    # granulation: about 1,400 km cells of 15 % contrast, averaged down to the pixel
    px_km = disc["sd_deg"] * 3600 / r * 725.0                          # km a pixel at the disc's centre
    cell = 1400.0 / px_km
    g = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), max(0.5, cell / 2.5))
    g /= max(float(g.std()), 1e-9)
    img *= 1 + 0.15 * min(1.0, cell / 2.0) * g * np.sqrt(np.clip(mu, 0, 1))
    # faculae: a network of bright patches (supergranule edges, about 30,000 km), seen towards the limb
    net = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), max(1.0, 30000.0 / px_km / 4))
    net = np.clip(net / max(float(net.std()), 1e-9) - 0.8, 0, None)
    near = np.zeros((h, w), np.float32)
    for slat, slon, ur, _pr in SPOTS:                                  # plage around each group
        d = np.hypot(lat - slat, (lon - slon) * np.cos(np.radians(slat)))
        near = np.maximum(near, np.exp(-((d / (6 * ur + 4)) ** 2)))
    img *= 1 + 0.18 * net * (1 - mu) ** 1.5 * (0.4 + 1.6 * near)
    # the spots: an umbra at a quarter of the photosphere, a penumbra at 75 % with radial filaments; their
    # edges a little ragged
    for k, (slat, slon, ur, pr) in enumerate(SPOTS):
        dy = lat - slat
        dx = (lon - slon) * np.cos(np.radians(slat))
        d = np.hypot(dx, dy)
        ang = np.arctan2(dy, dx)
        wobble = 1 + 0.12 * np.sin(3 * ang + k) + 0.08 * np.sin(5 * ang + 2 * k)
        dn = d / (ur * wobble)
        fil = 1 + 0.10 * np.sin(ang * rng.integers(28, 40) + rng.uniform(0, 6.3))
        pen = np.clip((pr - dn) / 0.25, 0, 1) * np.clip((dn - 1) / 0.15 + 1, 0, 1)
        umb = np.clip((1 - dn) / 0.15, 0, 1)
        img *= 1 - pen * (0.25 * fil) - umb * 0.8
    img = np.where(on, img, 0.0)
    return np.clip(img * 0.8, 0, 1).astype(np.float32)


def sun(out: Path, gear_focal: dict):
    from astrocore import sunmoon
    from astrocore.lucky import orient, synthetic
    t0 = SUN_T0
    day = out / "Sun" / "2026-05-01"
    h, w, r = SUN_H, SUN_W, SUN_R
    truth = sun_truth(t0, h, w, r)
    off = np.radians(orient.drift_offset_deg("sun", t0, SITE)["offset_deg"])
    frames, _b, _s = synthetic.capture(truth, 30, seed=2, drift_px=(1.2 * np.cos(off), -1.2 * np.sin(off)),
                                       max_value=255, blur=(0.9, 2.2))
    vig = vignette(h, w, (w * 0.36, h * 0.62))
    frames = [np.clip(f.astype(np.float32) * vig + 12, 0, 255).astype(np.uint8) for f in frames]
    ser(day / "sun_1400.ser", frames, t0.timestamp(), "SampleCam Sun")
    ser(day / "flats" / "flat.ser", flat_frames(vig, 5, 190, 12, 5), t0.timestamp() + 900, "SampleCam Sun")
    ser(day / "darks" / "dark_4ms.ser", dark_frames(5, (h, w), 12, 6), t0.timestamp() + 600, "SampleCam Sun")
    r_arcsec = sunmoon.apparent_radius_deg("sun", t0)[0] * 3600
    gear_focal["Sun"] = 206.265 * PIXEL_UM / (r_arcsec / r)


# ------------------------------------------------------------------------------ gear and site
def write_gear_and_site(beside: Path, focal: dict, eclipse: dict, comet: dict):
    import sample_dslr
    import sample_eclipse
    gear = {
        "version": 1,
        "cameras": [
            {"name": "Sample Sun Cam", "kind": "planetary", "exif": ["SampleCam Sun"], "pixel_um": PIXEL_UM,
             "pixels": [SUN_W, SUN_H], "colour": False},
            {"name": "Sample Moon Cam", "kind": "planetary", "exif": ["SampleCam Moon"], "pixel_um": PIXEL_UM,
             "pixels": [MOON_W, MOON_H], "colour": False},
            {"name": "ZWO ASI224MC", "kind": "planetary", "exif": ["ZWO ASI224MC"], "pixel_um": PIXEL_UM,
             "pixels": [1304, 976], "colour": True},
            {"name": "ZWO ASI533MC Pro", "kind": "astro", "exif": ["ZWO ASI533MC Pro"], "pixel_um": 3.76,
             "pixels": [3008, 3008], "colour": True},
            sample_dslr.gear_camera(),
        ],
        "optics": [
            {"name": "Sample 50 mm scope (Sun)", "kind": "telescope", "aperture_mm": 25, "focal_mm": round(focal["Sun"], 1)},
            {"name": "Sample 50 mm scope (Moon)", "kind": "telescope", "aperture_mm": 25, "focal_mm": round(focal["Moon"], 1)},
            {"name": "Sample planet scope", "kind": "telescope", "aperture_mm": 150, "focal_mm": focal["Jupiter"]},
            {"name": "Sample 300 mm lens", "kind": "lens", "aperture_mm": 60, "focal_mm": 300},
            {"name": "Sample small refractor (eclipse)", "kind": "telescope", "aperture_mm": 30,
             "focal_mm": round(eclipse["focal_mm"], 1)},
            {"name": "Sample 200 mm lens", "kind": "lens", "aperture_mm": 71, "focal_mm": comet["focal_mm"]},
        ],
        "filters": [{"name": "Sample solar film", "kind": "white-light", "od": 5.0}],
        "mounts": [{"name": "Sample mount", "kind": "altaz", "tracking": False},
                   {"name": "Sample tracking mount", "kind": "equatorial", "tracking": True}],
        "setups": [
            {"name": "Sample Sun", "camera": "Sample Sun Cam", "optic": "Sample 50 mm scope (Sun)", "mount": "Sample mount",
             "filters": ["Sample solar film"], "locked": True},
            {"name": "Sample Moon", "camera": "Sample Moon Cam", "optic": "Sample 50 mm scope (Moon)", "mount": "Sample mount",
             "locked": True},
            {"name": "Sample planet", "camera": "ZWO ASI224MC", "optic": "Sample planet scope", "mount": "Sample mount",
             "locked": True},
            {"name": "Sample 300 mm lens", "camera": "ZWO ASI533MC Pro", "optic": "Sample 300 mm lens",
             "mount": "Sample mount", "locked": True},
            # the DSLR: its locked setup is the telescope (the eclipse frames have no lens in EXIF); the
            # comet frames name their 200 mm lens, so they match the lens setup
            {"name": "Sample eclipse", "camera": sample_dslr.CAMERA, "optic": "Sample small refractor (eclipse)",
             "mount": "Sample tracking mount", "locked": True},
            {"name": "Sample 200 mm lens", "camera": sample_dslr.CAMERA, "optic": "Sample 200 mm lens",
             "mount": "Sample tracking mount"},
        ],
        "folders": {},
    }
    (beside / "sample_gear.json").write_text(json.dumps(gear, indent=1) + "\n")
    site = json.loads((ROOT / "astro_site.example.json").read_text(encoding="utf-8"))
    lat, lon, h = sample_eclipse.SITE
    site["sites"].append({"name": "Hallgrimskirkja, Reykjavik (the sample eclipse)", "latitude": lat, "longitude": lon,
                          "elevation_m": h, "timezone": "Atlantic/Reykjavik"})
    (beside / "sample_site.json").write_text(json.dumps(site, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def made(out: Path) -> set[str]:
    """The targets already made in the library at `out` with this recipe (none if it was made with another)."""
    try:
        stamp = json.loads((Path(out) / STAMP).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    if not isinstance(stamp, dict) or stamp.get("recipe") != RECIPE:
        return set()
    return set(stamp.get("parts") or []) & set(PARTS)


def make(out: Path, parts=PARTS, fresh: bool = True) -> list[str]:
    """Make these targets in the library at `out` (fresh: the library replaced first; else the targets made
    there with this recipe are kept). With every target, sample_gear.json and sample_site.json are written beside
    it. Returns the targets made."""
    out = Path(out).resolve()
    parts = [p for p in PARTS if p in set(parts)]
    have = set() if fresh else made(out)
    if out.exists() and (fresh or not have):
        # made with another recipe, or before the recipes: made again from nothing, the results of runs on it
        # (_processed) kept
        for p in out.iterdir():
            if p.name != "_processed":
                shutil.rmtree(p) if p.is_dir() else p.unlink()
    out.mkdir(parents=True, exist_ok=True)
    (out / README).write_text(README_TEXT, encoding="utf-8")
    todo = [p for p in parts if p not in have]
    focal = {}
    eclipse = comet = None
    for part in todo:
        if part == "jupiter":
            print("Jupiter ...", flush=True)
            planet(out, focal)
        elif part == "nebula":
            print("Sample Nebula ...", flush=True)
            nebula(out)
        elif part == "moon":
            print("Moon ...", flush=True)
            moon(out, focal)
        elif part == "sun":
            print("Sun ...", flush=True)
            sun(out, focal)
        elif part == "eclipse":
            import sample_eclipse
            print("Total Eclipse ...", flush=True)
            eclipse = sample_eclipse.write(out)
        elif part == "comet":
            import sample_comet
            print("C2020 F3 NEOWISE ...", flush=True)
            comet = sample_comet.write(out)
        (out / STAMP).write_text(json.dumps({"recipe": RECIPE, "parts": sorted(have | {part})}) + "\n",
                                 encoding="utf-8")
        have.add(part)
    if set(todo) == set(PARTS):              # the gear's focal lengths come from the targets just made
        write_gear_and_site(out.parent, focal, eclipse, comet)
    return todo


def ensure(out: Path = DEFAULT_OUT, parts=PARTS) -> Path:
    """The library at `out` with these targets in it, made now if they aren't (#336). Returns `out`."""
    if not set(parts) <= made(out):
        make(out, parts, fresh=False)
    return Path(out)


def parts_for(tools) -> list[str]:
    """The targets the sample runs of these tools use."""
    return [p for p in PARTS if any(p in FOR_TOOL.get(t, PARTS) for t in tools)]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="where the library goes (replaced, unless --if-missing)")
    ap.add_argument("--only", action="append", choices=PARTS, metavar="TARGET",
                    help=f"make only this target (repeatable): {', '.join(PARTS)}")
    ap.add_argument("--for", dest="tools", default="", metavar="TOOLS",
                    help="make only the targets these tools' sample runs use (comma-separated tool names)")
    ap.add_argument("--if-missing", action="store_true",
                    help="keep what is already made with this recipe, and make only what is missing")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    parts = list(a.only or [])
    if a.tools:
        parts += parts_for([t.strip() for t in a.tools.split(",") if t.strip()])
    parts = [p for p in PARTS if p in set(parts)] if (a.only or a.tools) else list(PARTS)
    if not parts:
        print("nothing to make for those tools")
        return
    if a.if_missing and set(parts) <= made(out):
        print(f"already made: {out}")
        return
    make(out, parts, fresh=not a.if_missing)
    total = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    beside = ", sample_gear.json and sample_site.json beside it" if set(parts) == set(PARTS) else ""
    print(f"done: {out}  ({total / 1e6:.1f} MB){beside}")


if __name__ == "__main__":
    main()
