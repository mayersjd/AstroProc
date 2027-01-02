"""Lunar eclipses, end to end (`eclipseproc run`).

A synthetic session from lunar_sim.py: the total lunar eclipse of 2022-05-16
from Dallas, bracketed every 15 minutes from penumbral to penumbral, the
camera clock on standard time (an hour off from daylight time) and 83 s fast,
the camera turned 31 degrees and drifting.

The library also holds a Moon folder from another night and a deep-sky
folder from the eclipse night (long exposures), neither of which is a lunar
eclipse session.

Checks:
  * sessions: only the eclipse folder is found, by its frames' dates (its name
    says nothing about an eclipse), and its results go to "Lunar Eclipse";
  * inventory: every Moon frame sorted as a lunar eclipse frame, type total;
  * stage 3: one setup, every bracket merged, the umbra's coverage of each
    moment against the ephemeris (at the true times), totality recognised,
    the partial and totality pictures;
  * composite: the camera's time zone and clock error, its angle on the sky;
  * timelapse: the Moon held still and the same size, the labels in local
    daylight time (general.timezone), the phase text.

Run from the repository root:  python tests/lunar_check.py [keep_dir]
"""
from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
from lunar_sim import LunarSim  # noqa: E402
from eclipseproc import cli  # noqa: E402
from astrocore import sunmoon as ephem  # noqa: E402
from astrocore import layout  # noqa: E402

SITE = (32.7767, -96.7970, 131.0)
CLOCK_FAST, ZONE = 83.0, -6
PSI0, DRIFT = 31.0, 0.5


def run_cli(argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cli.main(argv)
    return code, [json.loads(line) for line in buf.getvalue().splitlines() if line.strip()]


def shadow_check(path: Path, lay: dict) -> None:
    """The Earth's-shadow composite (#319): the Moons' dark parts lie inside the umbra's circle and their
    sunlit parts outside it, all around where there are Moons; turned or mirrored the wrong way, sunlit
    parts would fall inside."""
    from eclipseproc.lunar_composite import shadow_positions
    t = dt.datetime(2022, 5, 16, 4, 11, tzinfo=dt.timezone.utc)
    (x, y), = shadow_positions([t], 100.0)[0]
    sh = ephem.shadow(t)
    assert (y < 0) == (math.cos(math.radians(sh["pa"])) < 0) and (x > 0) == (math.sin(math.radians(sh["pa"])) > 0)
    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED).astype(np.float32).sum(-1) / (3 * 65535)
    cx, cy = lay["shadow_centre_px"]
    ru = lay["umbra_radius_moon_radii"] * lay["moon_radius_px"]
    yy, xx = np.indices(img.shape, dtype=np.float32)
    d = np.hypot(xx - cx, yy - cy) / ru
    moon = img > 0.02
    edges = np.arange(0.7, 1.3001, 0.025)
    prof = np.array([np.median(img[moon & (d >= a) & (d < a + 0.025)]) for a in edges[:-1]])
    step = edges[int(np.argmax(np.diff(prof))) + 1]          # where the brightness rises most steeply
    inside = img[moon & (d > 0.8) & (d < 0.95)]
    outside = img[moon & (d > 1.05) & (d < 1.2)]
    cut = 0.5 * (np.median(inside) + np.median(outside))
    lit_in, dark_out = float((inside > cut).mean()), float((outside < cut).mean())
    print(f"shadow composite: umbra {lay['umbra_radius_moon_radii']:.2f} Moon radii, the Moons brighten most "
          f"steeply at {step:.3f} of it; just inside {lit_in:.1%} sunlit, just outside {dark_out:.1%} shadowed "
          f"({inside.size} and {outside.size} px)")
    # each Moon turned 40 deg the wrong way: 25 % and 28 %
    assert inside.size > 1000 and outside.size > 1000 and 0.95 <= step <= 1.07, step
    assert lit_in < 0.05 and dark_out < 0.05, (lit_in, dark_out)


def model_check(out: Path, tl: dict) -> None:
    """The smooth timelapse's shadow between photographs (#320): frames between moments are rendered and
    marked, the photographs' own frames aren't; and the model, fitted to every moment but one partial
    moment, draws that moment's Moon: its brightness and its shadow's edge."""
    from eclipseproc import imaging, lunar_timelapse as LT, shadowmodel
    from eclipseproc.sessions import resolve_composite, resolve_lunar
    rep = json.loads(layout.at(out, "timelapse/report.json").read_text())
    n_r = sum(e["rendered"] for e in tl["smooth"])
    print(f"smooth: {n_r} of {len(tl['smooth'])} frames rendered from the shadow model, gains "
          f"{min(rep['shadow_model']['gains']):.2f}-{max(rep['shadow_model']['gains']):.2f}")
    assert rep["shadow_model"] and 0.3 * len(tl["smooth"]) < n_r < 0.95 * len(tl["smooth"]), n_r
    assert not any(e["rendered"] for e in tl["stepping"])
    ldir, cdir = resolve_lunar(out), resolve_composite(out)
    lrep = json.loads((ldir / "report.json").read_text())
    comp = json.loads((cdir / "report.json").read_text())
    offset = dt.timedelta(seconds=comp["clock"]["camera_minus_utc_s"])
    cam = LT._camera_angle(comp)
    moms = LT._moments(lrep, comp, ldir, offset)
    for m in moms:
        m["_mat"] = LT._tile_matrix("north", cam, m, None, 0.0)
    inp = LT.model_inputs(moms, lrep, {"W": 960, "H": 540, "r_out": 100.0, "cam": cam})
    k = min(range(len(moms)), key=lambda i: abs((moms[i]["coverage"] or 0) - 0.5))
    keep = [i for i in range(len(moms)) if i != k]
    model = shadowmodel.fit([inp["lins"][i] for i in keep], [inp["xs"][i] for i in keep], inp["disc"])
    secs = [(moms[i]["t_utc"] - moms[0]["t_utc"]).total_seconds() for i in keep]
    gain = float(np.interp((moms[k]["t_utc"] - moms[0]["t_utc"]).total_seconds(), secs, model.gains))
    disc = inp["disc"]
    pred = imaging.luminance(model.render(inp["xs"][k], gain))[disc]
    true = imaging.luminance(inp["lins"][k])[disc]
    lit = imaging.luminance(model.albedo)[disc] * gain
    err = float(np.median(np.abs(pred - true) / np.maximum(true, 1e-9)))
    cov_p, cov_t = float((pred < lit / 30).mean()), float((true < lit / 30).mean())
    print(f"shadow model, moment {moms[k]['idx']} left out ({moms[k]['coverage']:.2f} in the umbra): drawn within "
          f"{err:.1%} of the photograph (median), shadowed part {cov_p:.3f} drawn, {cov_t:.3f} photographed")
    assert err < 0.12 and abs(cov_p - cov_t) < 0.03, (err, cov_p, cov_t)


def main() -> None:
    keep = (Path(sys.argv[sys.argv.index("--keep") + 1]) if "--keep" in sys.argv  # dev/compare_runs.py check
            else Path(sys.argv[1]) if len(sys.argv) > 1 else None)
    sim = LunarSim(dt.datetime(2022, 5, 15, 12, tzinfo=dt.timezone.utc), *SITE, camera_utc_offset_h=ZONE,
                   clock_fast_s=CLOCK_FAST, psi0_deg=PSI0, drift_deg_h=DRIFT)
    with tempfile.TemporaryDirectory() as td:
        lib = Path(td) / "Astrophotography"
        tmp = Path(td) / "shoot"
        sim.shoot(tmp)
        src = lib / "Moon" / "2022-05-15"
        for name, f in sim.files.items():
            sub = {"flat": "flats", "dark": "darks", "bias": "bias"}.get(f["kind"], "")
            (src / sub).mkdir(parents=True, exist_ok=True)
            (src / sub / name).write_bytes(b"")
        # not sessions: a Moon folder from another night, deep-sky frames from the eclipse night
        other = lambda kind, t, exp, iso: sim.add(tmp, kind, t, exp, iso)                    # noqa: E731
        (lib / "Moon" / "2022-06-14").mkdir(parents=True)
        for k in range(12):
            n = other("light", dt.datetime(2022, 6, 15, 3, 0, k, tzinfo=dt.timezone.utc), 1 / 250, 100)
            (lib / "Moon" / "2022-06-14" / n).write_bytes(b"")
        (lib / "M13 - Hercules").mkdir()
        for k in range(12):
            n = other("dark", sim.ecl["U2"] + dt.timedelta(minutes=k), 30.0, 1600)
            (lib / "M13 - Hercules" / n).write_bytes(b"")
        sim.install()
        print(f"{sum(f['kind'] == 'light' for f in sim.files.values())} frames incl. other folders")
        site = ["--set", f"general.site_lat={SITE[0]}", "--set", f"general.site_lon={SITE[1]}",
                "--set", f"general.site_height_m={SITE[2]}", "--set", "general.timezone=America/Chicago"]
        code, ev = run_cli(["run", "--root", str(lib), "--json", "--workers", "6"] + site)
        for e in ev:
            if e["event"] == "error" or (e["event"] == "message" and e.get("level") == "warning"):
                print("  |", e.get("level", "error"), e["message"][:200])
        assert code == 0, [e for e in ev if e["event"] == "error"]
        start = next(e for e in ev if e["event"] == "run_start")
        print("sessions:", [(s["name"], s["kind"]) for s in start["sessions"]])
        assert [(s["name"], s["kind"]) for s in start["sessions"]] == [("2022-05-15", "lunar")], start["sessions"]
        out = Path(next(e for e in ev if e["event"] == "session_start")["out"])
        assert out.parent.name == "Lunar Eclipse", out
        done = {e["stage"]: e for e in ev if e["event"] == "stage_done"}
        if keep:
            shutil.copytree(out, keep / "lunar", dirs_exist_ok=True)

        inv = done["inventory"]["summary"]
        print("inventory:", inv["eclipse_type"], inv["counts"])
        n_light = sum(1 for f in sim.files.values() if f["kind"] == "light" and f["t"].year == 2022
                      and f["t"].month == 5)
        assert inv["eclipse_type"] == "total" and inv["counts"].get("lunar") == n_light, inv

        # stage 3: coverage of every moment against the ephemeris at its true time
        lr = json.loads(layout.at(out, "lunar/report.json").read_text())
        errs = []
        for m in lr["moments"]:
            t_true = (dt.datetime.fromisoformat(m["cam_time"]) - dt.timedelta(seconds=CLOCK_FAST)) \
                .replace(tzinfo=dt.timezone(dt.timedelta(hours=ZONE)))
            sh = ephem.shadow(t_true)
            pred = ephem.umbra_fraction(sh["sep"], sh["r_umbra"] + 0.07 * (sh["r_penumbra"] - sh["r_umbra"]),
                                        sh["sd_moon"])
            errs.append(abs(pred - m["coverage"]))
        print(f"stage 3: {len(lr['setups'])} setup(s), {len(lr['moments'])} moments, coverage vs ephemeris "
              f"max error {max(errs):.3f}; picks {sorted(lr['picks'])}")
        assert len(lr["setups"]) == 1 and len(lr["moments"]) >= 18
        assert max(errs) < 0.08, errs
        assert set(lr["picks"]) == {"partial", "totality"}
        for name in ("moon_partial_natural.jpg", "moon_partial_enhanced.jpg", "moon_totality_natural.jpg",
                     "moon_totality_enhanced.jpg"):
            assert layout.at(out, f"lunar/{name}").exists(), name
        img = cv2.imread(str(layout.at(out, "lunar/moon_partial_natural.jpg"))).astype(np.float32)
        h, w = img.shape[:2]
        yy, xx = np.indices((h, w))
        disc = np.hypot(xx - w / 2, yy - h / 2) < 0.6 * (w / 2.5)
        b, g, r = img[disc].T
        dark = (b + g + r) < np.percentile(b + g + r, 30)
        print(f"partial picture: umbra red/blue {r[dark].mean() / max(b[dark].mean(), 1):.2f}, "
              f"darkest part {img[disc].sum(-1)[dark].mean() / 3:.0f}/255 (visible)")
        assert r[dark].mean() > 1.5 * b[dark].mean() and img[disc].sum(-1)[dark].mean() / 3 > 20

        # composite: clock and camera
        comp = json.loads(layout.at(out, "composite/report.json").read_text())
        clk, ca = comp["clock"], comp["camera_angle"]
        psi_t0 = PSI0 + DRIFT * (dt.datetime.fromisoformat(ca["t0"]) - sim.ecl["P1"]).total_seconds() / 3600
        print(f"composite: zone {clk['assumed_zone_hours']}, clock error {clk['camera_clock_error_s']} s "
              f"(truth {CLOCK_FAST}), camera {ca['psi0_deg']:.2f} deg (truth {psi_t0:.2f}), mirrored {ca['mirrored']}")
        assert clk["assumed_zone_hours"] == ZONE and abs(clk["camera_clock_error_s"] - CLOCK_FAST) < 60, clk
        assert not ca["mirrored"] and abs(((ca["psi0_deg"] - psi_t0) + 180) % 360 - 180) < 1.5, ca
        assert sorted(Path(x).name for x in comp["images"]) == ["phases_arc.jpg", "phases_arc.tif",
                                                                "phases_shadow.jpg", "phases_shadow.tif",
                                                                "phases_sky.jpg", "phases_sky.tif"]
        shadow_check(layout.at(out, "composite/phases_shadow.tif"), comp["layouts"]["shadow"])
        # timelapse: Moon held still, labels in daylight time
        tdir = out / "details" / "timelapse"
        tl = json.loads((tdir / "timeline.json").read_text())
        for version in ("stepping", "smooth"):
            cap = cv2.VideoCapture(str(out / "finished" / f"lunar_timelapse_{version}.mp4"))
            cs_, rs_ = [], []
            k = 0
            while True:
                ok, f = cap.read()
                if not ok:
                    break
                H, W = f.shape[:2]
                if k % 7 == 0:
                    lum = f.astype(np.float32).sum(-1)
                    lum[:150] = 0                                    # (the overlay)
                    m = (lum > 25).astype(np.uint8)
                    n, lab, st, cen = cv2.connectedComponentsWithStats(m)
                    if n > 1:
                        i = 1 + int(np.argmax(st[1:, 4]))
                        cs_.append(cen[i])
                        rs_.append(math.sqrt(st[i, 4] / math.pi))
                k += 1
            cap.release()                   # closed: Windows can't delete an open file
            c = np.array(cs_)
            off = float(np.hypot(c[:, 0] - W / 2, c[:, 1] - H / 2).max())
            print(f"{version}: {k} frames, Moon centre within {off:.2f} px, radius {min(rs_):.1f}-{max(rs_):.1f} px")
            assert abs(k - len(tl[version])) <= 1
            assert off < 2.0 and max(rs_) - min(rs_) < 3.0, (off, min(rs_), max(rs_))
        texts = [e["text"] for e in tl["smooth"]]
        u2_local = (sim.ecl["U2"] - dt.timedelta(hours=5)).strftime("%H:%M")       # CDT
        first_tot = next(t for t in texts if t["phase"].startswith("Totality"))
        print("first totality frame:", first_tot, "(U2 at", u2_local, "CDT)")
        assert first_tot["time"][:5] in (u2_local, (sim.ecl["U2"] - dt.timedelta(hours=5, minutes=-1)).strftime("%H:%M"))
        assert any("in Earth's umbra" in t["phase"] for t in texts) and any(t["phase"] == "Penumbral eclipse"
                                                                            for t in texts)
        model_check(out, tl)
    print("lunar check passed")


if __name__ == "__main__":
    main()
