#!/usr/bin/env python3
"""The cameras' colour response, from the Academy Software Foundation's rawtoaces-data (#1284).

    git clone https://github.com/AcademySoftwareFoundation/rawtoaces-data
    python dev/camera_curves.py rawtoaces-data              # what it holds, and how the typical curves compare
    python dev/camera_curves.py rawtoaces-data --write      # put them in astrocore/data/light_curves.json

Each of its files is one camera's measured red, green and blue sensitivity, every 5 nm from 380 to 780 nm, under
the Apache License 2.0 (each file names its licence, and this script takes no file that names another). Kept
here: the cameras in astrocore's gear list, each colour as a share of the green's peak in thousandths, and three
typical curves for the cameras that nobody has measured: the middle value, wavelength by wavelength, of the
interchangeable-lens cameras of Canon, of Nikon, and of every maker.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from read_filter_charts import OUT, write

SOURCE = "https://github.com/AcademySoftwareFoundation/rawtoaces-data"
NM = list(range(380, 781, 5))
# the gear list's name of a camera -> the data's (maker, model)
NAMES = {"Canon EOS 400D": "Canon Digital Rebel XTi", "Canon EOS R6 Mark II": "Canon EOS R6m2",
         "Canon EOS 250D": "Canon EOS 200D II", "Sony Alpha 7 III": "Sony ILCE-7M3",
         "Sony Alpha 7S III": "Sony ILCE-7SM3"}
COMPACT = ("PowerShot", "DSC-", "D21", "Insta360", "L1D", "L2D")          # not cameras with exchangeable lenses


def load(folder: Path) -> dict[str, np.ndarray]:
    """{maker and model: (3, wavelengths) red, green, blue, as a share of the green's peak}."""
    out = {}
    for f in sorted((folder / "data" / "camera").glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        h = d["header"]
        if h.get("license") != "Apache-2.0":
            print(f"left out, its licence is {h.get('license')!r}: {f.name}")
            continue
        order = d["spectral_data"]["index"]["main"]
        rows = d["spectral_data"]["data"]["main"]
        a = np.array([[rows[str(n)][order.index(c)] for n in NM] for c in "RGB"], float)
        out[f"{h['manufacturer']} {h['model']}"] = np.clip(a / a[1].max(), 0, None)
    return out


def typical(cams: dict[str, np.ndarray], maker: str = "") -> tuple[np.ndarray, int]:
    use = [a for n, a in cams.items() if n.startswith(maker) and not any(c in n for c in COMPACT)]
    return np.median(use, axis=0), len(use)


def row(a: np.ndarray, **more) -> dict:
    return {**more, "from_nm": NM[0], "step_nm": 5,
            **{c: [int(round(v * 1000)) for v in a[i]] for i, c in enumerate(("red", "green", "blue"))}}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog=__doc__.split("\n\n", 1)[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path, help="a clone of rawtoaces-data")
    ap.add_argument("--write", action="store_true", help=f"put the curves in {OUT.name}")
    a = ap.parse_args()
    cams = load(a.folder)
    db = json.loads((OUT.parent / "gear_db.json").read_text(encoding="utf-8"))["cameras"]
    kept = {}
    for c in db:
        found = NAMES.get(c["name"], c["name"])
        found = next((n for n in cams if n.lower() == found.lower()), None)
        if found:
            kept[c["name"]] = row(cams[found], how="measured", source=SOURCE)
    typ = {}
    for key, maker in (("Canon", "Canon"), ("Nikon", "Nikon"), ("any", "")):
        t, n = typical(cams, maker)
        typ[key] = row(t, how=f"typical: the middle of {n} measured cameras", source=SOURCE)
    print(f"{len(cams)} measured cameras, {len(kept)} of them in the gear list: {', '.join(kept)}")
    print("not in the gear list: " + ", ".join(n for n in cams if n not in {NAMES.get(k, k) for k in kept}))
    if a.write:
        data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.is_file() else {}
        data["cameras"], data["typical"] = kept, typ
        write(data)
        print(f"written to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
