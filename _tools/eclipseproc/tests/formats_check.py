"""Frames that aren't camera raws, end to end (#34): a partial eclipse saved as JPEGs only, as 16-bit TIFFs only,
and as a mono astronomy camera's FITS.

The session is eclipse_sim.py's partial eclipse from New York, 2024-04-08 (camera clock 6 min 17 s fast), with
its flats, darks and bias. Each frame is written as a real file of the format, as a camera or a converter would
write it:

  * jpeg: 8-bit sRGB pictures, demosaiced, with EXIF time, exposure, ISO and camera;
  * tiff: 16-bit sRGB pictures, demosaiced, with no EXIF at all (the time from the file's date, as many converters leave it);
  * fits: a mono camera's 16-bit frames at full size, with DATE-OBS (the camera's clock, in UTC), EXPTIME,
    GAIN and IMAGETYP.

Checks, for each: the inventory finds the frames, says when they are pictures, sorts lights, flats, darks
and bias, and finds a partial eclipse from the frames alone; the whole run then finishes, recovers the
camera's clock error and the camera's angle, and writes the composite and the time-lapse.

These are synthetic frames only: no real JPEG-only or FITS eclipse set has been tried yet.

Run:  python tests/formats_check.py [jpeg|tiff|fits ...]
"""
from __future__ import annotations

import contextlib
import csv
import datetime as dt
import io
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
from eclipse_sim import BLACK, GAIN, WHITE, Sim  # noqa: E402
from eclipseproc import cli  # noqa: E402
from astrocore import layout  # noqa: E402

DAY, LAT, LON, H, TZ = dt.date(2024, 4, 8), 40.7128, -74.0060, 10.0, -4.0
CLOCK_FAST = 377.0
FORMATS = ("jpeg", "tiff", "fits")
KIND_TYPE = {"light": "Light Frame", "flat": "Flat Frame", "dark": "Dark Frame", "bias": "Bias Frame"}


def run_cli(argv) -> tuple[int, list[dict]]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cli.main(argv)
    return code, [json.loads(line) for line in buf.getvalue().splitlines() if line.strip()]


def _rgb(mosaic: np.ndarray) -> np.ndarray:
    """The RGGB mosaic as an RGB picture of the same size (demosaiced), black taken off, 0..1: the camera's own
    processing, as in its JPEGs."""
    m = np.clip(np.round(mosaic - BLACK), 0, 65535).astype(np.uint16)
    return np.clip(cv2.cvtColor(m, cv2.COLOR_BayerBG2RGB).astype(np.float32) / (WHITE - BLACK), 0, 1)


def _srgb(x: np.ndarray) -> np.ndarray:
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def _jpeg(path: Path, rgb: np.ndarray, exif: dict) -> None:
    from PIL import Image
    from PIL.TiffImagePlugin import IFDRational
    img = Image.fromarray((np.round(_srgb(rgb) * 255)).astype(np.uint8))
    e = Image.Exif()
    e[271], e[272] = "Canon", exif["camera"]
    sub = e.get_ifd(0x8769)
    t = dt.datetime.fromisoformat(exif["timestamp"])
    sub[36867] = t.strftime("%Y:%m:%d %H:%M:%S")                       # DateTimeOriginal
    sub[37521] = f"{t.microsecond // 1000:03d}"                          # SubSecTimeOriginal
    sub[33434] = IFDRational(1, round(1 / exif["exposure_s"])) if exif["exposure_s"] < 1 else exif["exposure_s"]
    sub[34855] = exif["iso"]
    img.save(path, quality=95, exif=e.tobytes())


def _tiff(path: Path, rgb: np.ndarray, exif: dict) -> None:
    cv2.imwrite(str(path), (np.round(_srgb(rgb) * 65535)).astype(np.uint16)[..., ::-1])
    t = time.mktime(dt.datetime.fromisoformat(exif["timestamp"]).timetuple())   # the camera's clock, local
    os.utime(path, (t, t))


def _fits(path: Path, mosaic: np.ndarray, kind: str, exif: dict, sim: Sim) -> None:
    from astrocore import readers as R
    # a mono sensor has no colour filters. In the simulation only the lights went through them: divided out of its flats
    # too, they would leave a pattern there that no mono camera's flat has (#1597)
    filters = GAIN[sim.cidx] if kind == "light" else 1.0
    mono = (mosaic - BLACK) / filters * 0.5 + 300.0
    t_cam = dt.datetime.fromisoformat(exif["timestamp"]) - dt.timedelta(hours=TZ)   # its clock, in UTC
    R.write_fits(path, np.clip(mono, 0, 65535).astype(np.uint16),
                 {"IMAGETYP": KIND_TYPE[kind], "EXPTIME": float(exif["exposure_s"]), "GAIN": 120,
                  "DATE-OBS": t_cam.isoformat(timespec="milliseconds"), "INSTRUME": "ZWO ASI174MM",
                  "PEDESTAL": 300})


def write(sim: Sim, fmt: str, lib: Path) -> dict[str, dict]:
    """The session's frames as files of `fmt` in place of the simulation's empty raws: {file name: frame}."""
    out = {}
    for p in sorted(lib.rglob("*.CR2")):
        f = sim.files[p.name]
        mosaic, _ = sim.mosaic(p)
        name = p.with_suffix({"jpeg": ".JPG", "tiff": ".tif", "fits": ".fits"}[fmt])
        if fmt == "jpeg":
            _jpeg(name, _rgb(mosaic), f["exif"])
        elif fmt == "tiff":
            _tiff(name, _rgb(mosaic), f["exif"])
        else:
            _fits(name, mosaic, f["kind"], f["exif"], sim)
        p.unlink()
        out[name.name] = f
    return out


def one(fmt: str, tmp: Path) -> None:
    sim = Sim(DAY, LAT, LON, H, utc_offset_h=TZ, clock_fast_s=CLOCK_FAST)
    lib = tmp / fmt / "Astrophotography"
    folder = lib / "Eclipse 2024-04-08 New York"
    sim.shoot(folder, burst_every_s=900)
    files = write(sim, fmt, folder)
    n_light = sum(f["kind"] == "light" for f in files.values())
    print(f"--- {fmt}: {sim.type} eclipse, {len(files)} files, {n_light} lights")

    code, ev = run_cli(["inventory", "--root", str(lib), "--json", "--workers", "4"])
    assert code == 0, [e for e in ev if e["event"] == "error"]
    out = Path(next(e for e in ev if e["event"] == "session_start")["out"])
    inv = json.loads(layout.at(out, "summary.json").read_text(encoding="utf-8"))
    print("inventory:", inv["frames_format"], inv["eclipse_type"], inv["counts"])
    assert inv["raw_files"] == len(files), inv
    assert inv["frames_format"] == ("fits" if fmt == "fits" else "pictures"), inv
    assert inv["eclipse_type"] == "partial", inv
    assert (fmt == "fits") != any("processed from pictures" in w for w in inv["warnings"]), inv["warnings"]
    assert (fmt == "tiff") == any("without an exposure time" in w for w in inv["warnings"]), inv["warnings"]
    with open(layout.at(out, "manifest.csv"), encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    want = {"light": "partial", "flat": "flat", "dark": "dark", "bias": "bias"}
    wrong = [(Path(r["path"]).name, r["cls"], want[files[Path(r["path"]).name]["kind"]]) for r in rows
             if r["cls"] != want[files[Path(r["path"]).name]["kind"]]]
    print("frames sorted wrongly:", wrong[:6])
    # a camera's JPEG has the black level taken off, so its darks and bias look alike: either will do
    assert all(fmt != "fits" and {c, k} <= {"dark", "bias"} for _n, c, k in wrong), wrong

    site = ["--set", f"general.site_lat={LAT}", "--set", f"general.site_lon={LON}",
            "--set", f"general.site_height_m={H}"]
    code, ev = run_cli(["run", "--root", str(lib), "--from", "calibrate", "--json", "--workers", "4"] + site)
    for e in ev:
        if e["event"] == "error" or (e["event"] == "message" and e.get("level") == "warning"):
            print("  |", e.get("level", "error"), e["message"][:200])
    assert code == 0, [e for e in ev if e["event"] == "error"]
    out = Path(next(e for e in ev if e["event"] == "session_start")["out"])
    comp = json.loads(layout.at(out, "composite/report.json").read_text())
    clk, cam = comp["clock"], comp["camera_angle"]
    psi = sim.psi_deg(dt.datetime.fromisoformat(cam["t0"]))
    print(f"composite: clock error {clk['camera_clock_error_s']} s (truth {CLOCK_FAST}), zone "
          f"{clk['assumed_zone_hours']}, camera {cam['psi0_deg']:.2f} deg (truth {psi % 360:.2f})")
    assert comp["eclipse_type"] == "partial" and comp["centre"] == "greatest", comp["centre"]
    if fmt == "fits":                    # the clock read as UTC: only its error is left
        assert abs(clk["camera_clock_error_s"] - CLOCK_FAST) < 4, clk
    else:
        assert clk["assumed_zone_hours"] == TZ and abs(clk["camera_clock_error_s"] - CLOCK_FAST) < 4, clk
    assert abs(((cam["psi0_deg"] - psi) + 180) % 360 - 180) < 1.0, (cam, psi)
    assert {"phases_arc.jpg", "phases_sky.jpg"} <= {Path(x).name for x in comp["images"]}, comp["images"]
    assert layout.at(out, "timelapse/eclipse_timelapse_stepping.mp4").is_file()
    print(f"{fmt} check passed")


def main() -> None:
    which = [a for a in sys.argv[1:] if a in FORMATS] or list(FORMATS)
    with tempfile.TemporaryDirectory() as td:
        for fmt in which:
            one(fmt, Path(td))
    print("formats check passed")


if __name__ == "__main__":
    main()
