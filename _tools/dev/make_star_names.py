#!/usr/bin/env python3
"""Make astrocore's list of named stars (data/star_names.csv) from the IAU Catalog of Star Names.

    python dev/make_star_names.py IAU-CSN.txt

IAU-CSN.txt is the text version that the IAU's Working Group on Star Names publishes:
https://www.pas.rochester.edu/~emamajek/WGSN/IAU-CSN.txt. Its header says how it may be used, and
DATA-CREDITS.md credits it. Kept here: the name (with its accents), the star's Bayer letter or
number and constellation, its magnitude and its J2000 position.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "astrocore" / "astrocore" / "data" / "star_names.csv"
# name, name with accents, catalogue designation, letter, letter in Greek, constellation ... magnitude, band, HIP, HD, RA, Dec
ROW = re.compile(r"^(?P<ascii>.{18})(?P<name>.{18})(?P<cat>.{13})(?P<id>\S+)\s+(?P<greek>\S+)\s+(?P<con>[A-Z][A-Za-z]{2})\s.*?"
                 r"\s(?P<mag>-?\d+\.\d+|_)\s+(?P<band>\S+)\s+\S+\s+\S+\s+(?P<ra>\d+\.\d+)\s+(?P<dec>-?\d+\.\d+)\s+\d{4}-\d\d-\d\d")


def rows(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        if not line.strip() or line[0] in "#$":
            continue
        m = ROW.match(line)
        if m is None:
            raise SystemExit(f"this line doesn't read: {line!r}")
        if m["mag"] == "_":                      # a pulsar or a neutron star: nothing to see in a picture
            continue
        letter = "" if m["greek"] == "_" else f"{m['greek']} {m['con']}"
        out.append({"name": m["name"].strip(), "designation": letter or m["cat"].strip(), "mag": m["mag"],
                    "ra": f"{float(m['ra']):.4f}", "dec": f"{float(m['dec']):.4f}"})
    return sorted(out, key=lambda r: float(r["mag"]))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", type=Path)
    a = ap.parse_args(argv)
    got = rows(a.source.read_text(encoding="utf-8"))
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["name", "designation", "mag", "ra", "dec"], lineterminator="\n")
        w.writeheader()
        w.writerows(got)
    print(f"{OUT}: {len(got)} named stars")
    return 0


if __name__ == "__main__":
    sys.exit(main())
