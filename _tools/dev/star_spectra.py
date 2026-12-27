#!/usr/bin/env python3
"""The typical star spectra that astrocore ships, from Hubble's Next Generation Spectral Library (#1290).

    curl -LO https://archive.stsci.edu/pub/hlsp/stisngsl/v2/stis_ngsl_v2.zip     # 18 MB
    python dev/star_spectra.py stis_ngsl_v2.zip              # what it holds
    python dev/star_spectra.py stis_ngsl_v2.zip --write      # put the table in astrocore/data/star_spectra.json

The library (Heap and Lindler) has 379 stars of every kind, from 0.2 to 1 micrometre. Each gets a BP-RP colour from
its own spectrum, through bands shaped like Gaia's, with Vega (from Hubble's CALSPEC standards) at 0. For each colour
of the table, its spectrum is the middle one, wavelength by wavelength, of the 15 stars nearest to that colour. Stars
that the library marks as poor, or that sat too far from the middle of the slit, are left out. Needs astropy.

Gaia's own star spectra would serve too, but their licence allows no commercial use; this library's asks only for
the credit in DATA-CREDITS.md.
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import zipfile
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parents[1] / "astrocore" / "astrocore" / "data" / "star_spectra.json"
SOURCE = "https://archive.stsci.edu/prepds/stisngsl/"
NM = np.arange(380, 721, 5)
WIDE = np.arange(330.0, 1051.0, 2.0)
COLOURS = (-0.3, -0.15, 0.0, 0.15, 0.3, 0.45, 0.6, 0.75, 0.9, 1.05, 1.2, 1.4, 1.6)
NEAREST = 15
SLIT = 0.9              # further than this from the slit's middle (pixels), the makers call the correction unreliable
VEGA = -0.658          # raw_colour of CALSPEC's alpha_lyr_stis_012.fits, which this library doesn't have


def _ramp(x, a, b):
    return np.clip((x - a) / (b - a), 0, 1)


BP = _ramp(WIDE, 330, 400) * (1 - _ramp(WIDE, 660, 680)) * (0.55 + 0.2 * _ramp(WIDE, 400, 600))
RP = _ramp(WIDE, 618, 645) * (1 - 0.93 * _ramp(WIDE, 780, 1060)) * 0.78


def binned(nm: np.ndarray, photons: np.ndarray, at: np.ndarray, width: float) -> np.ndarray:
    """The mean of a spectrum in bins of `width` nm around the wavelengths `at`."""
    total = np.concatenate([[0], np.cumsum((photons[1:] + photons[:-1]) / 2 * np.diff(nm))])
    return (np.interp(at + width / 2, nm, total) - np.interp(at - width / 2, nm, total)) / width


def raw_colour(wide: np.ndarray) -> float:
    return float(-2.5 * np.log10((wide * BP).sum() / (wide * RP).sum()))


def load(path: Path) -> tuple[list[float], list[np.ndarray]]:
    """(colours, spectra in photons) of the library's good stars."""
    from astropy.io import fits
    colours, spectra = [], []
    with zipfile.ZipFile(path) as z:
        for name in sorted(n for n in z.namelist() if n.endswith(".fits")):
            with fits.open(io.BytesIO(z.read(name))) as h:
                head, t = h[0].header, h[1].data
                nm, flux = np.asarray(t["WAVELENGTH"], float) / 10, np.asarray(t["FLUX"], float)
            ok = np.isfinite(flux)
            nm, photons = nm[ok], nm[ok] * flux[ok]
            if nm.min() > WIDE[0] or nm.max() < 1000:
                continue
            s = binned(nm, photons, NM.astype(float), 5.0)
            if head.get("DATAQUAL") == "good" and abs(head.get("OFFSETPX") or 0) <= SLIT and (s > 0).all():
                colours.append(raw_colour(binned(nm, photons, WIDE, 2.0)) - VEGA)
                spectra.append(s / s[NM == 550])
    return colours, spectra


def table(colours: list[float], spectra: list[np.ndarray]) -> list[list[int]]:
    c, s = np.array(colours), np.log(np.array(spectra))
    rows = []
    for want in COLOURS:
        near = np.argsort(np.abs(c - want))[:NEAREST]
        print(f"BP-RP {want:5.2f}: {len(near)} stars from {c[near].min():.2f} to {c[near].max():.2f}")
        rows.append([int(round(1000 * v)) for v in np.exp(np.median(s[near], axis=0))])
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog=__doc__.split("\n\n", 1)[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("zip", type=Path, help="stis_ngsl_v2.zip")
    ap.add_argument("--write", action="store_true", help=f"write {OUT.name}")
    a = ap.parse_args()
    colours, spectra = load(a.zip)
    print(f"{len(colours)} good stars")
    rows = table(colours, spectra)
    if a.write:
        lines = ",\n  ".join(json.dumps(r) for r in rows)
        OUT.write_text(f'{{"source": {json.dumps(SOURCE)},\n "what": "photons at each wavelength, 1000 at 550 nm",\n'
                       f' "from_nm": {NM[0]}, "step_nm": {NM[1] - NM[0]},\n "bprp": {json.dumps(COLOURS)},\n'
                       f' "photons": [\n  {lines}\n ]}}\n', encoding="utf-8", newline="\n")
        print(f"written to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
