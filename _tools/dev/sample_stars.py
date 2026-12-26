#!/usr/bin/env python3
"""The real stars of the sample library's nebula and comet, from the Two Micron All Sky Survey (#1417).

    python dev/sample_stars.py              # downloads both fields, and says how many stars each list gets
    python dev/sample_stars.py --write      # and puts them in sample_data/nebula_sky.json and comet_neowise_sky.json

2MASS (Skrutskie and others 2006) measured the whole sky in near-infrared light (J, H and Ks), and its catalogue is
in the public domain. The sample cameras need each star's brightness and colour in visible light, so both are
estimated from J and Ks with the relations between 2MASS and Gaia magnitudes that Riello and others (2021) publish:
the BP-RP that gives the star's J-Ks, then the G that goes with it. They are estimates, good enough for a made-up
photo and no catalogue to measure against.

The stars come from NASA/IPAC's Infrared Science Archive (IRSA). Raise RECIPE in sample_data/make_sample_data.py
after writing new lists.
"""
from __future__ import annotations

import argparse
import csv
import http.client
import io
import json
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np

SAMPLES = Path(__file__).resolve().parents[1] / "sample_data"
TAP = "https://irsa.ipac.caltech.edu/TAP/sync"
G_J = (0.01798, 1.389, -0.09338)          # G - J  = a + b c + d c^2, c = BP-RP (Riello and others 2021, table C.2)
G_KS = (-0.0981, 2.089, -0.1579)          # G - Ks, the same way
COLOURS = (-0.3, 2.5)                     # the BP-RP that the estimates are held to
USUAL = 0.9                               # the colour of a star without a Ks: the one the sample scripts give it
# file: centre (RA, Dec), radius (deg), faintest G
FIELDS = {"nebula_sky.json": ((105.0, 35.0), 0.42, 17.5), "comet_neowise_sky.json": ((135.1, 48.12), 0.45, 15.0)}


def download(centre: tuple[float, float], radius: float) -> list[dict]:
    """2MASS's point sources within `radius` of `centre`."""
    query = ("SELECT ra, dec, j_m, k_m, ph_qual, cc_flg, mp_flg FROM fp_psc WHERE CONTAINS(POINT('ICRS', ra, dec), "
             f"CIRCLE('ICRS', {centre[0]}, {centre[1]}, {radius})) = 1")
    url = TAP + "?" + urllib.parse.urlencode({"QUERY": query, "FORMAT": "csv"})
    for left in (2, 1, 0):                                        # the archive's connection drops now and then
        try:
            with urllib.request.urlopen(url, timeout=90) as r:
                return list(csv.DictReader(io.StringIO(r.read().decode("utf-8"))))
        except (OSError, http.client.HTTPException):
            if not left:
                raise
    return []


def visible(j: np.ndarray, ks: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(G, BP-RP) estimated from J and Ks; a star without a Ks (NaN) gets the usual colour's G and no BP-RP."""
    a, b, d = (k - i for i, k in zip(G_J, G_KS, strict=True))                  # J - Ks as a polynomial of BP-RP
    colour = (-b + np.sqrt(np.maximum(b * b - 4 * d * (a - (j - ks)), 0))) / (2 * d)
    colour = np.clip(colour, *COLOURS)
    c = np.where(np.isfinite(colour), colour, USUAL)
    return j + G_J[0] + G_J[1] * c + G_J[2] * c * c, colour


def star_list(rows: list[dict], faintest: float) -> list[list]:
    """[RA, Dec, G, BP-RP or None], brightest first. Leaves out what 2MASS marks as an artefact of a bright star
    (a capital in cc_flg), as a minor planet, or as not detected in J."""
    good = [r for r in rows if not any(f.isupper() for f in r["cc_flg"]) and r["mp_flg"] == "0" and r["ph_qual"][0] in "ABCDE"]
    j = np.array([float(r["j_m"]) for r in good])
    ks = np.array([float(r["k_m"]) if r["ph_qual"][2] in "ABCDE" else np.nan for r in good])      # U, X, F: no Ks measured
    g, colour = visible(j, ks)
    out = [[round(float(r["ra"]), 6), round(float(r["dec"]), 6), round(float(m), 3), round(float(c), 3) if np.isfinite(c) else None]
           for r, m, c in zip(good, g, colour, strict=True) if round(float(m), 3) < faintest]
    return sorted(out, key=lambda s: s[2])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write", action="store_true", help="put the lists in sample_data")
    args = ap.parse_args()
    for name, (centre, radius, faintest) in FIELDS.items():
        rows = download(centre, radius)
        stars = star_list(rows, faintest)
        print(f"{name}: {len(rows)} sources, {len(stars)} stars brighter than G {faintest} "
              f"({sum(s[3] is None for s in stars)} without a colour)")
        if args.write:
            path = SAMPLES / name
            sky = json.loads(path.read_text(encoding="utf-8"))
            sky["stars"] = stars
            head = json.dumps({k: v for k, v in sky.items() if k != "stars"}, separators=(",", ":"))[:-1]
            body = ",\n".join(json.dumps(s, separators=(",", ":")) for s in stars)
            path.write_text(f'{head},"stars":[{body}]}}\n', encoding="utf-8", newline="\n")
            print("wrote", path)


if __name__ == "__main__":
    main()
