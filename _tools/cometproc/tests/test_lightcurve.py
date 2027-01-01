"""The light curve across nights (lightcurve.py, `cometproc lightcurve`), on made-up night results.

Each night's results are written the way finish and locate write them (finished\\science.json,
locate.json, comet.csv), with magnitudes that follow m = H + 5 log Δ + 2.5 n log r exactly (plus
a little noise), so the fit must give back H and n.
"""
import copy
import csv
import datetime as dt
import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cometproc import lightcurve as LC  # noqa: E402  (first: cometproc finds astrocore)
from cometproc.cli import main  # noqa: E402
from cometproc.config import DEFAULTS  # noqa: E402
from astrocore import layout  # noqa: E402

H_TRUE, N_TRUE = 8.2, 3.3
COMET = "C2099 Z9 Synthetic"


class _Rep:
    def __init__(self):
        self.lines = []

    def info(self, m):
        self.lines.append(m)

    warning = info


def law(r, d, h=H_TRUE, n=N_TRUE):
    return h + 5 * math.log10(d) + 2.5 * n * math.log10(r)


def write_night(proc: Path, night: str, r_au: float, delta_au: float, m1: float | None, run="", phase=40.0,
                notes=None):
    """One night's results as cometproc writes them; run = '' (plain folder) or a stamp."""
    f = proc / COMET / (night + run)
    (f / "finished").mkdir(parents=True, exist_ok=True)
    (f / "comet.csv").write_text("file,x,y\n", encoding="utf-8")
    sky = {"utc_reference": f"{night}T03:00:00", "designation": "C/2099 Z9", "r_au": r_au, "delta_au": delta_au}
    (f / "locate.json").write_text(json.dumps({"sky": sky}), encoding="utf-8")
    phot = None
    if m1 is not None:
        aps = []
        for a, lab in [(20.0, "20"), (80.0, "80")]:
            aps.append({"aperture": lab, "radius_arcsec": a, "mag_v": m1 + (0.6 if a == 20 else 0.0), "error": 0.03})
        rho = 10000.0
        aps.append({"aperture": "10000 km", "radius_arcsec": rho / (725.27 * delta_au), "rho_km": rho,
                    "mag_v": m1 + 0.4, "error": 0.03, "afrho_cm": 1000.0 * r_au ** -1.5})
        phot = {"zero_point": 21.3, "zp_scatter": 0.04, "stars": 60, "apertures": aps,
                "m1_estimate": m1, "m1_aperture_arcsec": 80.0}
    sci = {"photometry": phot, "afrho": None, "notes": notes or [], "phase_angle_deg": phase,
           "r_au": r_au, "delta_au": delta_au, "tail_model": None}
    (f / "finished" / "science.json").write_text(json.dumps(sci), encoding="utf-8")
    return f


def make_library(tmp: Path, nights=6, noise=0.0, seed=1):
    rng = np.random.default_rng(seed)
    proc = tmp / "Astrophotography" / "_processed"
    for i in range(nights):
        r, d = 1.6 - 0.12 * i, 0.9 + 0.05 * i                        # inbound: r falls 1.6 -> 1.0 au
        write_night(proc, f"2099-01-{10 + 3 * i:02d}", r, d, law(r, d) + rng.normal(0, noise) if noise else law(r, d),
                    run="_processed-20990201-1200_v0.14.0")
    return tmp / "Astrophotography", proc


def settings():
    return copy.deepcopy(DEFAULTS)


def test_fit_recovers_h_and_n(tmp_path):
    lib, proc = make_library(tmp_path, nights=6, noise=0.05)
    rows, notes = LC.night_rows(proc / COMET)
    assert len(rows) == 6 and not notes
    fit = LC.fit_law(rows)
    assert fit["n_fitted"]
    assert fit["H"] == pytest.approx(H_TRUE, abs=0.15)
    assert fit["n"] == pytest.approx(N_TRUE, abs=0.4)
    assert fit["rms_mag"] < 0.1


def test_horizons_phase_reaches_the_light_curve(tmp_path, monkeypatch):
    from astrocore import horizons
    from cometproc import ephem, science, skygeom

    data = Path(__file__).parent / "data"
    table = (data / "horizons_c2022_e3_observer.txt").read_text(encoding="utf-8")
    old_table = (data / "horizons_c2022_e3_legacy.txt").read_text(encoding="utf-8")
    t0 = dt.datetime(2023, 2, 15, 19, 0, tzinfo=dt.timezone.utc)
    t1 = t0 + dt.timedelta(minutes=5)
    cfg = settings()
    designation = "C/2022 E3"
    cfg["ephemeris"]["designation"] = designation
    site = {"timezone": "UTC"}
    cache = tmp_path / cfg["general"]["output_dirname"] / "_calibration" / "cometproc" / "horizons"
    old = horizons.query(horizons.comet_command(designation), t0, t1, site, cache_dir=cache,
                         fetch=lambda *_: (old_table, None))
    assert old["ok"] and math.isnan(old["rows"][0]["phase"])

    monkeypatch.setattr(horizons, "_fetch", lambda *_: (None, "offline"))
    offline = ephem.query(designation, t0, t1, site, cache_dir=cache)
    assert offline["ok"] and offline["source"].startswith("cache")
    assert math.isnan(offline["rows"][0]["phase"])

    calls = []

    def fetch(params, _timeout):
        calls.append(params)
        assert "24" in params["QUANTITIES"].strip("'").split(",")
        return table, None

    monkeypatch.setattr(horizons, "_fetch", fetch)
    proc = tmp_path / "lightcurve"
    night = write_night(proc, "2023-02-15", 1.24, 0.55, 9.9, phase=None)
    sky = {}
    skygeom._ephemeris(cfg["ephemeris"], ["first", "last"], tmp_path, night, sky, "first", _Rep(),
                       None, cfg, site, t0.replace(tzinfo=None), {"first": 2, "last": 5})
    assert len(calls) == 1
    phase = science._phase_angle(night, sky)
    assert phase == pytest.approx(50.50618, abs=1e-5)
    assert ephem.query(designation, t0, t1, site, cache_dir=cache)["source"].startswith("cache")
    assert len(calls) == 1

    finished = night / "finished"
    report = json.loads((finished / "science.json").read_text(encoding="utf-8"))
    report["phase_angle_deg"] = phase
    science._write_science(night, report, sky, None)
    assert "phase angle 50.5°" in layout.at(night, "finish/science.txt").read_text(encoding="utf-8")

    write_night(proc, "2023-02-16", 1.23, 0.56, 9.8)
    result = LC.build(proc / COMET, cfg, "0.33.0", _Rep())
    with layout.at(Path(result["out"]), "lightcurve.csv").open(encoding="utf-8", newline="") as csv_file:
        assert next(csv.DictReader(csv_file))["phase_deg"] == "50.51"
    text_rows = layout.at(Path(result["out"]), "lightcurve.txt").read_text(encoding="utf-8").splitlines()
    assert any(line.startswith("2023-02-15") and "50.5" in line.split() for line in text_rows)


def test_exact_law_exactly(tmp_path):
    lib, proc = make_library(tmp_path, nights=4)
    fit = LC.fit_law(LC.night_rows(proc / COMET)[0])
    assert fit["H"] == pytest.approx(H_TRUE, abs=1e-6) and fit["n"] == pytest.approx(N_TRUE, abs=1e-6)


def test_two_nights_hold_n(tmp_path):
    lib, proc = make_library(tmp_path, nights=2)
    fit = LC.fit_law(LC.night_rows(proc / COMET)[0], n_fixed=4.0, min_nights=3)
    assert not fit["n_fitted"] and fit["n"] == 4.0 and "n held at 4" in fit["note"]
    rows = LC.night_rows(proc / COMET)[0]
    assert fit["H"] == pytest.approx(sum(r["m1"] - 5 * math.log10(r["delta_au"]) - 10 * math.log10(r["r_au"])
                                         for r in rows) / 2, abs=1e-6)


def test_newest_run_with_results_is_used(tmp_path):
    lib, proc = make_library(tmp_path, nights=3)
    night = "2099-01-13"
    write_night(proc, night, 1.48, 0.95, 5.0)                        # plain folder: the oldest run
    write_night(proc, night, 1.48, 0.95, 6.0, run="_processed-20990301-0900_v0.14.0")       # the newest
    newer_no_science = proc / COMET / (night + "_processed-20990302-0900_v0.14.0")
    newer_no_science.mkdir()                                          # a newer run that stopped before finish
    rows = {r["night"]: r for r in LC.night_rows(proc / COMET)[0]}
    assert rows[night]["m1"] == 6.0 and rows[night]["run_folder"].endswith("20990301-0900_v0.14.0")


def test_night_without_photometry_noted(tmp_path):
    lib, proc = make_library(tmp_path, nights=3)
    write_night(proc, "2099-02-01", 1.0, 1.1, None, run="_processed-20990202-1200_v0.14.0",
                notes=["photometry needs a plate solve (install ASTAP)"])
    rows, notes = LC.night_rows(proc / COMET)
    assert len(rows) == 4 and sum(r["m1"] is None for r in rows) == 1
    assert any("2099-02-01: no magnitude (photometry needs a plate solve" in n for n in notes)
    fit = LC.fit_law(rows)
    assert fit["nights"] == 3


def test_build_writes_outputs_in_a_stamped_folder(tmp_path):
    lib, proc = make_library(tmp_path, nights=5, noise=0.03)
    res = LC.build(proc / COMET, settings(), "0.14.0", _Rep())
    out = Path(res["out"])
    assert res["status"] == "ok" and out.parent == proc / COMET and out.name.startswith("lightcurve_processed-")
    assert out.name.endswith("_v0.14.0")
    assert (out / "finished" / "lightcurve.png").exists()
    for f in ("lightcurve.csv", "lightcurve.json", "lightcurve.txt"):
        assert (out / "details" / f).exists(), f
    csv_lines = layout.at(out, "lightcurve.csv").read_text(encoding="utf-8").splitlines()
    assert len(csv_lines) == 6 and "afrho_cm_10000 km" in csv_lines[0] and "mag_80" in csv_lines[0]
    txt = layout.at(out, "lightcurve.txt").read_text(encoding="utf-8")
    assert "Magnitude law: m = 8." in txt
    again = LC.build(proc / COMET, settings(), "0.14.0", _Rep())
    assert again["out"] != res["out"]                                 # never overwritten
    # the light-curve folder is not mistaken for a night
    assert len(LC.night_rows(proc / COMET)[0]) == 5


def test_command_and_comet_folders(tmp_path, capsys):
    lib, proc = make_library(tmp_path, nights=3)
    (proc / "M42 - Orion Nebula" / "2022-02-10").mkdir(parents=True)   # deepskyproc's: not a comet
    assert [p.name for p in LC.comet_dirs(lib, settings())] == [COMET]
    assert main(["lightcurve", "--root", str(lib), "--json"]) == 0
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    done = next(e for e in events if e["event"] == "run_done")
    assert done["status"] == "ok" and f"{COMET} light curve" in done["outputs"]
    assert any(e["event"] == "session_start" and e.get("session") == f"{COMET} light curve" for e in events)
    assert main(["lightcurve", "--root", str(lib), "--only", "C2000 A1 Nothing"]) == 1


def test_info_lists_the_command():
    from cometproc.cli import tool_info
    info = tool_info()
    assert "lightcurve" in info["commands"]
    assert any(c["name"] == "lightcurve" for c in info["extra_commands"])
    assert any(s["key"] == "lightcurve.n_fixed" for s in info["settings"])
