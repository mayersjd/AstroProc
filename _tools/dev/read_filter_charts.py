#!/usr/bin/env python3
"""Read the filters' transmission curves off their makers' charts (#1284, #1283).

    python dev/read_filter_charts.py CHARTS_DIR              # download what is missing, read, print a table
    python dev/read_filter_charts.py CHARTS_DIR --write      # and put the curves in astrocore/data/light_curves.json
    python dev/read_filter_charts.py CHARTS_DIR --proof DIR  # each reading drawn back over its chart, to look at

Makers publish their curves as pictures. This script says exactly how the numbers in the repository came from
them: which picture, where its axes lie in pixels, and which colour the curve has. The pictures themselves are
their makers' and aren't in the repository, so they are downloaded into CHARTS_DIR.

How it reads: in every pixel column of the plot, the middle of the pixels that have the curve's colour. Where a
marker or another curve hides it, the value is interpolated. The result is one value a nanometre, in whole
percent. A chart's line is 2 px thick, about half a percent and at most a nanometre and a half here; on a steep
flank a nanometre can be tens of percent, so the flanks are good to about 1 nm and the flat parts to about 1 %.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "astrocore" / "astrocore" / "data" / "light_curves.json"
OPTOLONG, ASTRONOMIK = "https://optolong.com", "https://www.astronomik.com"


@dataclass(frozen=True)
class Chart:
    key: str
    name: str
    page: str                           # the maker's page that shows the chart
    image: str
    x: tuple[float, float, float, float]    # pixel, nm, pixel, nm: two points of the wavelength axis
    y: tuple[float, float]              # pixel rows of 0 % and 100 %
    colour: str                         # the curve's colour: red, green, blue or white, or the line's own #rrggbb
    grid: tuple[float, ...] = ()        # rows of white grid lines, which a white curve is told from
    host: str = OPTOLONG


_E = tuple(np.linspace(99, 459.5, 11))
_M = tuple(np.linspace(99, 433, 11))
_L = tuple(np.linspace(100.5, 628, 11))
_LRGB = "/uploads/images/20210508/27fe738c2ce6a5a69e998d648cc17b60.png"
_LX = (134.5, 300, 1124.5, 1000)


def _astronomik(key: str, name: str, page: str, image: str, x, y, colour: str) -> Chart:
    """Astronomik's charts fill the area under the curve in a pale tone of its colour, so the line's own is given."""
    return Chart(f"astronomik-{key}", f"Astronomik {name}", f"/Lichtverschmutzung/{page}/", f"/media/{image}", x, y, colour,
                 host=ASTRONOMIK)


CHARTS = (
    Chart("optolong-l-pro", "Optolong L-Pro", "/cms/document/detail/id/13.html",
          "/uploads/images/20210703/eb917cc4efb4f6591d2d660c9922c256.png", (58, 350, 803, 750), (428, 51), "red"),
    Chart("optolong-l-enhance", "Optolong L-eNhance", "/cms/document/detail/id/14.html",
          "/uploads/images/20210703/48c07ebe8a88353aa27c0031c7e973d0.png", (72, 300, 1043, 1000), (459.5, 99), "white", _E),
    Chart("optolong-uhc", "Optolong UHC", "/cms/document/detail/id/73.html",
          "/uploads/images/20191118/e259f256bebcc9153292fe96c686f5a6.jpg", (54.5, 400, 749.5, 700), (349, 41.5), "red"),
    Chart("optolong-cls", "Optolong CLS", "/cms/document/detail/id/114.html",
          "/uploads/images/20201125/e085b4b197c55d6190a2acc936b35f86.png", (69, 400, 980, 700), (583, 37), "red"),
    Chart("optolong-cls-ccd", "Optolong CLS-CCD", "/cms/document/detail/id/115.html",
          "/uploads/images/20201125/4276f77d8ab9183c27d9390edbe08d29.png", (70, 300, 976, 1100), (583, 37), "red"),
    Chart("optolong-moon-skyglow", "Optolong Moon & Skyglow", "/cms/document/detail/id/104.html",
          "/uploads/images/20220531/091441ca986aeee51fdb448f554eb8ce.png", (68, 300, 980, 1100), (433, 99), "white", _M),
    Chart("optolong-l", "Optolong L (LRGB set)", "/cms/document/detail/id/49.html", _LRGB, _LX, (628, 100.5), "white", _L),
    Chart("optolong-r", "Optolong R (LRGB set)", "/cms/document/detail/id/49.html", _LRGB, _LX, (628, 100.5), "red"),
    Chart("optolong-g", "Optolong G (LRGB set)", "/cms/document/detail/id/49.html", _LRGB, _LX, (628, 100.5), "green"),
    Chart("optolong-b", "Optolong B (LRGB set)", "/cms/document/detail/id/49.html", _LRGB, _LX, (628, 100.5), "blue"),
    _astronomik("cls", "CLS", "CLS", "64/57/62/1783582981/astronomik_cls_trans.png", (97, 370, 869, 749.5), (534, 82), "#55aaff"),
    _astronomik("cls-ccd", "CLS-CCD", "CLS-CCD", "5e/c5/0c/1783582982/astronomik_cls-ccd_trans.png",
                (97, 380.5, 867.5, 1050.5), (534, 82), "#5500ff"),
    _astronomik("uhc", "UHC", "UHC", "fc/1a/70/1783582991/astronomik_uhc_trans.png", (100, 370.3, 859, 720), (532, 80), "#0000ff"),
    _astronomik("uhc-e", "UHC-E", "UHC-E", "c8/cb/5d/1783582991/astronomik_uhc-e_trans.png",
                (98, 370.3, 857, 720), (534, 82), "#0000ff"),
)


def _mask(img, colour: str):
    """Where the picture has the curve's colour."""
    b, g, r = (img[..., k].astype(int) for k in range(3))
    if colour.startswith("#"):
        want = [int(colour[i:i + 2], 16) for i in (1, 3, 5)]
        return np.max([np.abs(have - w) for have, w in zip((r, g, b), want, strict=True)], axis=0) < 50
    if colour == "red":
        return (r > 110) & (r > 2 * g) & (r > 2 * b)
    if colour == "green":
        return (g > 90) & (g > 1.6 * r) & (g > 1.6 * b)
    if colour == "blue":
        return (b > 90) & (b > 1.8 * r) & (b > 1.8 * g)
    return (np.minimum(np.minimum(r, g), b) > 110) & (np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b) < 40)


def read(c: Chart, img) -> tuple[np.ndarray, np.ndarray]:
    """(wavelengths, shares passed 0..1) of the chart's curve, one value a nanometre."""
    m = _mask(img, c.colour)
    y0, y1 = c.y
    x0, n0, x1, n1 = c.x
    top, bottom = int(min(y0, y1)) - 4, int(max(y0, y1)) + 3
    grid = [int(round(g)) for g in c.grid]
    xs, vs = [], []
    last = y0                                       # every curve here begins at the bottom of its chart
    for x in range(int(np.ceil(min(x0, x1))) + 2, int(max(x0, x1)) - 1):
        rows = np.nonzero(m[top:bottom + 1, x])[0] + top
        if c.colour == "white":
            # a grid line's pixels, unless the curve runs along or through it there
            off = np.array([r for r in rows if all(abs(r - g) > 1 for g in grid)])
            if off.size:
                rows = off
            else:
                rows = rows[np.abs(rows - last) < 6]
        if not rows.size:
            continue
        # the group of touching pixels nearest to where the curve was: other marks have the same colour here and there
        groups = np.split(rows, np.nonzero(np.diff(rows) > 2)[0] + 1)
        if len(groups) > 1:
            groups = [min(groups, key=lambda g: min(abs(g[0] - last), abs(g[-1] - last)))]
        g = np.concatenate(groups)
        row = (g[0] + g[-1]) / 2
        last = row
        xs.append(x)
        vs.append((row - y0) / (y1 - y0))
    nm = n0 + (np.array(xs) - x0) * (n1 - n0) / (x1 - x0)
    lo, hi = int(np.ceil(nm[0])), int(np.floor(nm[-1]))
    grid_nm = np.arange(lo, hi + 1)
    # the mean over each nanometre, so that a flank's columns all count
    fine = np.interp(np.arange(lo - 0.5, hi + 0.5001, 0.1), nm, vs)
    out = np.array([fine[i * 10:i * 10 + 11].mean() for i in range(len(grid_nm))])
    return grid_nm, np.clip(np.round(out, 2), 0, 1)


def picture(c: Chart, folder: Path):
    """The chart's picture, downloaded into the folder the first time."""
    import cv2
    path = folder / c.image.rsplit("/", 1)[-1]
    if not path.is_file():
        folder.mkdir(parents=True, exist_ok=True)
        ask = urllib.request.Request(c.host + c.image, headers={"User-Agent": "AstroProc-filter-charts"})
        with urllib.request.urlopen(ask, timeout=60) as r:
            path.write_bytes(r.read())
    img = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise SystemExit(f"{path} isn't a picture: delete it and run again")
    return img


def entry(c: Chart, nm, share) -> dict:
    """The curve as light_curves.json keeps it."""
    return {"name": c.name, "how": "read off the maker's chart", "source": c.host + c.page, "from_nm": int(nm[0]),
            "step_nm": 1, "percent": [int(round(v * 100)) for v in share]}


def proof(c: Chart, img, nm, share):
    """The chart, with the reading drawn over it in yellow."""
    import cv2
    x0, n0, x1, n1 = c.x
    px = x0 + (nm - n0) * (x1 - x0) / (n1 - n0)
    py = c.y[0] + share * (c.y[1] - c.y[0])
    out = img.copy()
    cv2.polylines(out, [np.round(np.stack([px, py], 1)).astype(np.int32)], False, (0, 255, 255), 1, cv2.LINE_AA)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog=__doc__.split("\n\n", 1)[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("charts", type=Path, help="folder for the makers' pictures (not in the repository)")
    ap.add_argument("--write", action="store_true", help=f"put the curves in {OUT.name}")
    ap.add_argument("--proof", type=Path, metavar="DIR", help="write each chart with its reading drawn over it")
    a = ap.parse_args()
    curves = {}
    for c in CHARTS:
        img = picture(c, a.charts)
        nm, share = read(c, img)
        curves[c.key] = entry(c, nm, share)
        at = {n: float(np.interp(n, nm, share)) for n in (486.1, 500.7, 546.1, 589.3, 656.3, 672.4)}
        print(f"{c.key:24} {nm[0]}-{nm[-1]} nm  " + "  ".join(f"{n:g}: {v:4.0%}" for n, v in at.items()))
        if a.proof:
            import cv2
            a.proof.mkdir(parents=True, exist_ok=True)
            cv2.imencode(".png", proof(c, img, nm, share))[1].tofile(str(a.proof / f"{c.key}.png"))
    if a.write:
        data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.is_file() else {}
        data["filters"] = {**data.get("filters", {}), **curves}
        write(data)
        print(f"written to {OUT}")
    return 0


def write(data: dict) -> None:
    """light_curves.json, one curve a line, so that a change shows in a diff."""
    parts = []
    for part, items in data.items():
        if isinstance(items, dict):
            rows = ",\n".join(f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in sorted(items.items()))
            parts.append(f" {json.dumps(part)}: {{\n{rows}\n }}")
        else:
            parts.append(f" {json.dumps(part)}: {json.dumps(items, ensure_ascii=False)}")
    OUT.write_text("{\n" + ",\n".join(parts) + "\n}\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    sys.exit(main())
