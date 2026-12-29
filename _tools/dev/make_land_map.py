#!/usr/bin/env python3
"""Make astroplan's map of the land and its list of cities (data/land.xz, data/cities.csv) from Natural Earth.

    python dev/make_land_map.py ne_50m_land.zip ne_50m_lakes.zip ne_110m_populated_places_simple.zip

The three files are Natural Earth's (https://www.naturalearthdata.com/downloads/), which puts all its maps in the
public domain (https://www.naturalearthdata.com/about/terms-of-use/); DATA-CREDITS.md credits it. Kept here: the
outlines of the land and of the lakes above a size, to a hundredth of a degree (about 1 km), and each city's name,
country, position and number of people.

land.xz, unpacked: for each outline its kind (0 land, 1 lake) and its number of points (little-endian uint16 and
uint32), then the longitudes and the latitudes (int16, hundredths of a degree, each as the step from the one before).
"""
from __future__ import annotations

import argparse
import csv
import io
import lzma
import struct
import sys
import zipfile
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parents[1] / "astroplan" / "astroplan" / "data"
LAKE_KM = 60.0              # a lake narrower than this either way is left out
SMALL_DEG = 0.03            # so is an island smaller than this


def _part(source: Path, ext: str) -> bytes:
    with zipfile.ZipFile(source) as z:
        return z.read(next(n for n in z.namelist() if n.endswith(ext)))


def shapes(raw: bytes) -> list[list[np.ndarray]]:
    """A shapefile's records: each a list of point arrays (longitude, latitude), one for a point record."""
    out, at = [], 100
    while at < len(raw):
        length = struct.unpack(">i", raw[at + 4:at + 8])[0] * 2
        body = raw[at + 8:at + 8 + length]
        kind = struct.unpack("<i", body[:4])[0]
        if kind == 1:
            out.append([np.frombuffer(body[4:20], "<f8").reshape(1, 2)])
        elif kind == 5:
            n_parts, n_points = struct.unpack("<ii", body[36:44])
            starts = [*struct.unpack(f"<{n_parts}i", body[44:44 + 4 * n_parts]), n_points]
            pts = np.frombuffer(body[44 + 4 * n_parts:], "<f8").reshape(-1, 2)
            out.append([pts[a:b] for a, b in zip(starts, starts[1:], strict=False)])
        else:
            raise SystemExit(f"a shape of kind {kind}, which this script doesn't read")
        at += 8 + length
    return out


def table(raw: bytes) -> list[dict]:
    """A dBase file's rows, as text."""
    n, head, width = struct.unpack("<IHH", raw[4:12])
    fields, at = [], 32
    while raw[at] != 0x0D:
        fields.append((raw[at:at + 11].split(b"\0")[0].decode("ascii"), raw[at + 16]))
        at += 32
    out = []
    for i in range(n):
        row, at, got = raw[head + i * width:head + (i + 1) * width], 1, {}
        for name, size in fields:
            got[name] = row[at:at + size].decode("utf-8").strip()
            at += size
        out.append(got)
    return out


def outline(pts: np.ndarray) -> np.ndarray:
    """The points in hundredths of a degree, without repeats."""
    p = np.round(pts * 100).astype(np.int32)
    keep = np.ones(len(p), bool)
    keep[1:] = (p[1:] != p[:-1]).any(axis=1)
    return p[keep]


def pack(rings: list[tuple[int, np.ndarray]]) -> bytes:
    out = io.BytesIO()
    for kind, p in rings:
        out.write(struct.pack("<HI", kind, len(p)))
        for col in (p[:, 0], p[:, 1]):
            steps = np.diff(col, prepend=0)
            out.write(np.asarray(steps, "<i2").tobytes())
    return lzma.compress(out.getvalue(), preset=9 | lzma.PRESET_EXTREME)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("land", "lakes", "cities"):
        ap.add_argument(name, type=Path)
    a = ap.parse_args(argv)
    rings = []
    for kind, source in ((0, a.land), (1, a.lakes)):
        for parts in shapes(_part(source, ".shp")):
            for k, pts in enumerate(parts):
                span = np.ptp(pts, axis=0)
                if (kind or k) and min(span) < LAKE_KM / 111.2:      # a lake, or a hole in the land
                    continue
                p = outline(pts)
                if max(span) >= SMALL_DEG and len(p) >= 4:
                    rings.append((1 if kind or k else 0, p))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "land.xz").write_bytes(pack(rings))
    where = shapes(_part(a.cities, ".shp"))
    towns = [{"name": r["name"], "country": r["adm0name"], "lat": f"{w[0][0, 1]:.3f}", "lon": f"{w[0][0, 0]:.3f}",
              "people": str(int(float(r["pop_max"])))} for r, w in zip(table(_part(a.cities, ".dbf")), where, strict=True)]
    towns.sort(key=lambda r: -int(r["people"]))
    with open(OUT / "cities.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(towns[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(towns)
    print(f"{OUT / 'land.xz'}: {len(rings)} outlines, {sum(len(p) for _k, p in rings)} points; cities.csv: {len(towns)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
