"""End to end: an H-alpha capture through solarproc (#36), on synthetic data only (no real H-alpha or Ca-K
capture has been tried yet). Run: python tests/halpha_check.py  (prints ALL OK, exit 0).

The library: a mono camera behind an H-alpha filter (the gear setup says so), a whole disc with a mottled
chromosphere, a dark filament and three prominences a few percent as bright as the disc, drifting west.
The field is uneven, as an etalon's often is: one side of the frame a third brighter than the other, and a
flat shows the same. Checks: the H-alpha path is taken from the setup, the flat evens the field, the
prominences come out bright beside a disc that keeps its detail, in H-alpha's colour, and the inverted
picture is written.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import os
import shutil
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import solarproc  # noqa: E402,F401  (finds astrocore next to it)
from astrocore import sunmoon  # noqa: E402
from astrocore.lucky import sources, synthetic  # noqa: E402
from test_narrowband import PROMS, R, halpha_sun  # noqa: E402
from astrocore import layout  # noqa: E402

PIXEL_UM = 3.0
FAILS: list[str] = []


def check(cond, what):
    print(("  ok  " if cond else "  FAIL ") + what)
    if not cond:
        FAILS.append(what)


def write_gear(path, t):
    r_arcsec = sunmoon.apparent_radius_deg("sun", t)[0] * 3600
    focal = 206.265 * PIXEL_UM / (r_arcsec / R)
    g = {"version": 1,
         "cameras": [{"name": "Mono Cam", "kind": "planetary", "exif": ["SunCam HA"], "pixel_um": PIXEL_UM,
                      "pixels": [400, 400], "colour": False}],
         "optics": [{"name": "H-alpha scope", "kind": "telescope", "aperture_mm": 40, "focal_mm": round(focal, 2)}],
         "filters": [{"name": "Etalon", "kind": "h-alpha", "bandwidth_nm": 0.07}],
         "mounts": [{"name": "Dob", "kind": "altaz", "tracking": False}],
         "setups": [{"name": "H-alpha", "camera": "Mono Cam", "optic": "H-alpha scope", "mount": "Dob",
                     "filters": ["Etalon"], "locked": True}],
         "folders": {}}
    Path(path).write_text(json.dumps(g, indent=1))


def ser(path, frames, t0, step=0.05):
    path.parent.mkdir(parents=True, exist_ok=True)
    sources.write_ser(path, frames, instrument="SunCam HA", times=t0 + np.arange(len(frames)) * step)
    path.with_suffix(".CameraSettings.txt").write_text("[SunCam HA]\nGain=100\nExposure=4ms\n")


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="solarproc_halpha_"))
    lib = tmp / "lib"
    os.environ["ASTRO_GEAR"] = str(tmp / "astro_gear.json")
    os.environ["ASTRO_SITE"] = str(tmp / "astro_site.json")
    t0 = dt.datetime(2026, 5, 2, 14, 0, tzinfo=dt.timezone.utc)
    write_gear(tmp / "astro_gear.json", t0)
    day = lib / "Sun" / "2026-05-02"
    truth = halpha_sun(noise=0.0)
    frames, _b, _s = synthetic.capture(truth, 60, seed=4, drift_px=(0.2, 0.0), max_value=4095, warp_px=0.3)
    yy, xx = np.mgrid[0:400, 0:400].astype(np.float32)
    field = 0.85 + 0.3 * xx / 400                       # the etalon's uneven field: the right a third brighter
    frames = [np.clip(f.astype(np.float32) * field + 150, 0, 4095).astype(np.uint16) for f in frames]
    flat = [np.clip(3000 * field + 150 + np.random.default_rng(k).normal(0, 8, field.shape), 0, 4095).astype(np.uint16)
            for k in range(12)]
    ser(day / "ha_1400.ser", frames, t0.timestamp())
    ser(day / "flats" / "flat.ser", flat, t0.timestamp() + 900)
    dark = [np.full((400, 400), 150, np.uint16) + np.random.default_rng(k).integers(0, 3, (400, 400)).astype(np.uint16)
            for k in range(8)]
    ser(day / "darks" / "dark_4ms.ser", dark, t0.timestamp() + 600)
    from solarproc.cli import main as cli_main
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = cli_main(["run", "--root", str(lib), "--json"])
    ev = [json.loads(ln) for ln in buf.getvalue().splitlines() if ln.startswith("{")]
    cap = next((e for e in ev if e["event"] == "capture_done"), {})
    check(code == 0 and cap.get("status") == "ok", f"the H-alpha capture is processed (exit {code})")
    out = Path(cap.get("output", tmp))
    rep = json.loads(layout.at(out, "report.json").read_text()) if layout.at(out, "report.json").is_file() else {}
    light = rep.get("light") or {}
    check(light.get("light") == "h-alpha" and "setup" in light.get("how", ""), f"the H-alpha path, from the setup "
          f"({light})")
    check(not any("finished as white light" in w for w in rep.get("warnings", [])), "no white-light warning")
    check((rep.get("flat") or {}).get("darkest", 1) < 0.9, f"the flat is used ({rep.get('flat')})")
    fin = rep.get("finish") or {}
    pr = fin.get("prominences") or {}
    check(pr.get("found") and pr.get("boost", 0) > 3, f"the prominences found and raised ({pr})")
    # the flat evens the field: the linear stack's disc, left half against right half, near 1
    lin = cv2.imread(str(layout.at(out, "stack_linear.tif")), cv2.IMREAD_UNCHANGED).astype(np.float32)
    lin = lin if lin.ndim == 2 else lin.mean(-1)
    from astrocore import disks
    sf = disks.fit_limb(lin)
    sy, sx = np.mgrid[0:lin.shape[0], 0:lin.shape[1]].astype(np.float32)
    inner = np.hypot(sx - sf["cx"], sy - sf["cy"]) < 0.6 * sf["r"]
    ratio = float(np.median(lin[inner & (sx > sf["cx"])]) / np.median(lin[inner & (sx < sf["cx"])]))
    lf = (fin.get("limb") or {})
    r = lf.get("r", R)
    check(abs(ratio - 1) < 0.05, f"the flat evens the etalon's field: right over left {ratio:.3f} (a third uneven "
          "before)")
    final = cv2.imread(str(layout.at(out, "final.png")))
    inv = layout.at(out, "final_inverted.png")
    check(final is not None and inv.is_file(), "final.png and final_inverted.png written")
    if final is not None:
        b, g, rr = (float(final[..., k].mean()) for k in range(3))
        check(rr > g > b, f"in H-alpha's colour (B {b:.0f}, G {g:.0f}, R {rr:.0f})")
        crop = fin.get("crop") or {}
        if crop:
            # the prominences beyond the limb: three bright patches against a black sky
            half = crop["size"] / 2
            dcx, dcy = crop["disc_centre"][0] - (round(crop["disc_centre"][0]) - half), \
                crop["disc_centre"][1] - (round(crop["disc_centre"][1]) - half)
            fy, fx = np.mgrid[0:final.shape[0], 0:final.shape[1]].astype(np.float32)
            outside = np.hypot(fx - dcx, fy - dcy) > r + 3
            grey = final.max(-1)
            sky = float(np.median(grey[outside]))
            n, _lab, stats, _c = cv2.connectedComponentsWithStats((outside & (grey > 60)).astype(np.uint8))
            blobs = sorted(int(s[cv2.CC_STAT_AREA]) for s in stats[1:] if s[cv2.CC_STAT_AREA] >= 6)
            check(len(blobs) == len(PROMS) and sky < 5, f"the three prominences stand out against a black sky "
                  f"(patches {blobs}, sky {sky:.1f})")
    if not FAILS:
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        print("kept:", out)
    print("ALL OK" if not FAILS else f"{len(FAILS)} FAILED")
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
