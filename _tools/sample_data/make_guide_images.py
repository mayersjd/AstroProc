#!/usr/bin/env python3
"""Make the pictures in the README and docs/USER-GUIDE.md from the samples' results.

    python sample_data/run_samples.py --real        # downloads the real sample photos first if they aren't there (#1540)
    python sample_data/run_samples.py               # makes the synthetic sample library first if it isn't there
    python sample_data/make_guide_images.py         # writes docs/images/*.jpg
    python sample_data/make_guide_images.py --real  # only the ones of the real photos

The real photos' pictures (real-*.jpg) come from sample_data/real/*/_processed, and each names the photographer and the
licence. The synthetic ones use the newest result of each tool under sample_data/synthetic-sample/_processed, and have "Synthetic
sample" written in them (#1282), since they are seen without their captions too.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "astrocore"))
from astrocore import readers as R  # noqa: E402

LIB = HERE / "synthetic-sample"
PROC = LIB / "_processed"
OUT = ROOT / "docs" / "images"
H = 340
MARK = "Synthetic sample"


def newest(pattern: str) -> Path:
    found = sorted(PROC.glob(pattern), key=lambda p: p.stat().st_mtime)
    if not found:
        sys.exit(f"nothing matches {pattern} under {PROC}: run run_samples.py first")
    return found[-1]


def panel(img: np.ndarray, caption: str, h: int = H, mark: str = MARK) -> np.ndarray:
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    s = h / img.shape[0]
    img = cv2.resize(img, (max(1, round(img.shape[1] * s)), h), interpolation=cv2.INTER_CUBIC)
    for colour, width in (((0, 0, 0), 3), ((235, 235, 235), 1)):        # an outline, to read on the Sun too
        cv2.putText(img, mark, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.45, colour, width, cv2.LINE_AA)
    bar = np.full((34, img.shape[1], 3), 24, np.uint8)
    cv2.putText(bar, caption, (8, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (235, 235, 235), 1, cv2.LINE_AA)
    return np.vstack([img, bar])


def row(panels: list[np.ndarray], gap: int = 6) -> np.ndarray:
    hmax = max(p.shape[0] for p in panels)
    padded = [np.pad(p, ((0, hmax - p.shape[0]), (0, gap), (0, 0)), constant_values=24) for p in panels]
    return np.hstack(padded)[:, :-gap]


def save(name: str, img: np.ndarray) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(OUT / name), img, [cv2.IMWRITE_JPEG_QUALITY, 88])
    print("wrote", (OUT / name).relative_to(ROOT), img.shape[1], "x", img.shape[0])


def real() -> None:
    """The pictures made from the sets of real photos."""
    from_set = {}
    listed = {f"real-{s['sha256'][:8]}" for s in json.loads((HERE / "real_samples.json").read_text(encoding="utf-8"))["sets"]}
    for stamp in (HERE / "real").glob("real-*/.real-sample.json"):
        if stamp.parent.name not in listed:
            continue                                         # a set from before a change to the list
        d = json.loads(stamp.read_text(encoding="utf-8"))
        from_set[d["tool"]] = (stamp.parent / "_processed", f"{d['credit']}, {d['licence']}")

    def one(tool: str, pattern: str, caption: str, h: int = H) -> np.ndarray:
        if tool not in from_set:
            sys.exit(f"no real photos for {tool} here: run run_samples.py --real first")
        folder, credit = from_set[tool]
        found = sorted(folder.glob(pattern), key=lambda p: p.stat().st_mtime)
        if not found:
            sys.exit(f"nothing matches {pattern} under {folder}")
        img = cv2.imread(str(found[-1]))
        return panel(img, caption, h, f"Photos: {credit}")

    save("real-results.jpg", row([
        one("deepskyproc", "M*/combined_*/*+RGB/finished/natural.jpg", "The Whirlpool Galaxy: 24 x 5 min"),
        one("planetproc", "Jupiter/*/*/finished/final.png", "Jupiter: 400 frames of video"),
        one("eclipseproc", "Solar Eclipse/*/finished/corona_natural_black-moon.jpg", "The solar corona: 11 exposure times"),
    ]))
    save("real-eclipse.jpg", one("eclipseproc", "Solar Eclipse/*/finished/phases_sky.jpg",
                                 "eclipseproc: the phases of the total eclipse of 8 April 2024", h=520))
    save("real-comet.jpg", one("cometproc", "C2022 E3 ZTF/*/finished/composite.jpg",
                               "cometproc: comet C/2022 E3 (ZTF), 29 photos of 60 s", h=520))


def main() -> None:
    if "--real" in sys.argv[1:]:
        real()
        return
    synthetic()
    real()


def synthetic() -> None:
    neb = newest("NGC 9999*/combined_*/300mm/finished/natural.jpg")
    jup = newest("Jupiter/*/*/finished/final.png")
    moon = newest("Moon/*/*/finished/final.png")
    sun = newest("Sun/*/*/finished/final.png")
    # the four tools' finished pictures, side by side
    save("sample-results.jpg", row([
        panel(cv2.imread(str(neb)), "deepskyproc: a nebula, 8 x 120 s"),
        panel(cv2.imread(str(jup)), "planetproc: Jupiter"),
        panel(cv2.imread(str(moon)), "lunarproc: the Moon"),
        panel(cv2.imread(str(sun)), "solarproc: the Sun"),
    ]))
    # the eclipse and the comet
    sky = newest("Solar Eclipse/*/finished/phases_sky.jpg")
    corona = newest("Solar Eclipse/*/finished/corona_natural_black-moon.jpg")
    comet = newest("C2020 F3 NEOWISE/*/finished/composite.jpg")
    save("sample-eclipse-comet.jpg", row([
        panel(cv2.imread(str(sky)), "eclipseproc: the phases along the Sun's path", h=300),
        panel(cv2.imread(str(corona)), "eclipseproc: the corona (HDR)", h=300),
        panel(cv2.imread(str(comet)), "cometproc: C/2020 F3 (NEOWISE)", h=300),
    ]))
    # one night's way from a single frame to the finished picture
    light = sorted(LIB.glob("NGC 9999*/*/Light_000.fits"))[0]
    mosaic, _hdr = R.read_fits_data(light)
    rgb = cv2.cvtColor(np.clip(mosaic, 0, 65535).astype(np.uint16), cv2.COLOR_BayerBG2BGR)   # OpenCV names the pattern from the other end
    lo, hi = np.percentile(rgb, (1, 99.7))
    one = (np.clip((rgb - lo) / (hi - lo), 0, 1) ** 0.6 * 255).astype(np.uint8)
    stack = newest("NGC 9999*/20*/stacks/*/details/preview.jpg")
    save("sample-nebula-steps.jpg", row([
        panel(one, "one light frame, as it comes off the sensor (stretched)"),
        panel(cv2.imread(str(stack)), "the night's stack (calibrated, aligned, rejected)"),
        panel(cv2.imread(str(neb)), "finished: background and colour"),
    ]))


if __name__ == "__main__":
    main()
