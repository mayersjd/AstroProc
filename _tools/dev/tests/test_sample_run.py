"""The tour's **Try the sample** run ends without warnings (#476), and the sample eclipse finds its Moon (#1142).

For many people it is their first result, and a warning there (such as flats under-exposed) made the project's
own demo look broken. This runs Deep-sky processing on the sample library made and run exactly as the window
does: the sample's gear and site files (``tour.sample_env``) and the tool's own settings, with ``--json``. Any
warning fails it. With ASTAP the nebula is plate-solved too, since its stars are real ones (#1425): a stand-in
that knows where they are answers for it here. No internet: the chart does without the catalogues that it would
download, and says so in a note (#1631)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

TOOLS = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(TOOLS), str(TOOLS / "astrogui"), str(TOOLS / "astrocore")]

from astrocore import layout  # noqa: E402
from astrogui.core import tour  # noqa: E402
from run_all_tests import offline  # noqa: E402


class _Deepsky:
    name = "deepskyproc"

    class launcher:  # noqa: N801 - stands in for the tool's launcher
        python = [sys.executable]


FAKE_ASTAP = r"""
# stand-in for ASTAP: finds how far the picture's stars are from where the sample draws them (its frames are only
# shifted against each other) and answers with the field's true solution, in the picture's half-size pixels
import json, sys
from pathlib import Path
import numpy as np
from scipy import ndimage
sys.path.insert(0, {astrocore!r})
from astrocore import readers
a = sys.argv[1:]
o = a[a.index("-o") + 1]
img = np.squeeze(np.asarray(readers.read_fits_data(Path(a[a.index("-f") + 1]))[0], float))
peaks = (img == ndimage.maximum_filter(img, 7)) & (img > np.percentile(img, 99.5))
py, px = np.nonzero(peaks)
t = json.loads(Path({truth!r}).read_text())
sx, sy = np.array(t["stars"]).T
dx, dy = (px[:, None] - sx[None]).ravel(), (py[:, None] - sy[None]).ravel()
near = (np.abs(dx) < 60) & (np.abs(dy) < 60)
dx, dy = dx[near], dy[near]
n = np.array([np.sum((np.abs(dx - x) < 1) & (np.abs(dy - y) < 1)) for x, y in zip(dx, dy)])
if n.max() < 10:
    Path(o + ".ini").write_text("PLTSOLVD=F\nERROR=no match\n")
    sys.exit(1)
at = (np.abs(dx - dx[n.argmax()]) < 1) & (np.abs(dy - dy[n.argmax()]) < 1)
k = dict(t["wcs"])
k["CRPIX1"] += float(dx[at].mean())
k["CRPIX2"] += float(dy[at].mean())
Path(o + ".ini").write_text("PLTSOLVD=T\n" + "".join(f"{{n}}={{v}}\n" for n, v in k.items()))
"""


def _stand_in_astap(folder: Path) -> str:
    """ASTAP's stand-in for the sample nebula, and what it needs to know of the sky."""
    from astrocore.standin import make_program
    sys.path.insert(0, str(TOOLS / "sample_data"))
    import make_sample_data as M
    x, y, g, _colour = M.nebula_stars()
    bright = np.argsort(g)[:60]
    cd = 2 * M.NEB_SCALE / 3600
    sky = json.loads(M.NEB_SKY.read_text(encoding="utf-8"))["centre"]
    # north up, east left, rows counted down; a half-size pixel's centre is at 2 i + 0.5
    truth = {"stars": np.column_stack([(x[bright] - 0.5) / 2, (y[bright] - 0.5) / 2]).tolist(),
             "wcs": {"CRVAL1": sky[0], "CRVAL2": sky[1], "CRPIX1": (M.NW / 2 - 0.5) / 2 + 1,
                     "CRPIX2": (M.NH / 2 - 0.5) / 2 + 1, "CD1_1": -cd, "CD1_2": 0.0, "CD2_1": 0.0, "CD2_2": -cd}}
    (folder / "truth.json").write_text(json.dumps(truth), encoding="utf-8")
    return make_program(folder / "astap_cli", FAKE_ASTAP.format(astrocore=str(TOOLS / "astrocore"),
                                                                truth=str(folder / "truth.json")))


@pytest.mark.parametrize("astap", [
    pytest.param(False, id="no ASTAP", marks=pytest.mark.thorough),         # each push: astrogui's tour_check.py
    pytest.param(True, id="with ASTAP")])
def test_the_sample_run_has_no_warnings(tmp_path, astap):
    pytest.importorskip("cv2")
    pytest.importorskip("rawpy")
    lib = tmp_path / "library"
    # made as the window makes it, before the run (#336)
    subprocess.run([sys.executable, *tour.sample_make_argv(TOOLS, _Deepsky(), lib)[1:]], cwd=TOOLS, check=True,
                   capture_output=True)
    # a computer with ASTAP, or without: whatever this one has. The camera's colours, so that no star catalogue is asked for
    program = _stand_in_astap(tmp_path) if astap else str(tmp_path / "none")
    env = {**offline(os.environ), **tour.sample_env(TOOLS), "PYTHONIOENCODING": "utf-8"}
    out = subprocess.run([sys.executable, "-m", "deepskyproc", "run", "--root", str(lib), "--workers", "1", "--json",
                          "--set", f"platesolve.astap_path={program}", "--set", "finish.colour=matrix", "--set", "platesolve.distortion=off"],
                         cwd=TOOLS / "deepskyproc", env=env, capture_output=True, text=True, encoding="utf-8", timeout=900)
    events = [json.loads(line) for line in out.stdout.splitlines() if line.startswith("{")]
    assert out.returncode == 0, out.stderr[-2000:]
    done = [e for e in events if e["event"] == "run_done"]
    assert done and done[-1]["status"] == "ok"
    warnings = [e["message"] for e in events if e["event"] == "message" and e.get("level") != "info"]
    assert not warnings, "the sample run warned:\n" + "\n".join(warnings)
    said = [e.get("message", "") for e in events]
    assert any("ASTAP not found" in m for m in said) is not astap, "without ASTAP, it says so as a note"
    solves = [json.loads(p.read_text(encoding="utf-8")).get("plate_solve") or {}
              for p in (lib / "_processed").rglob("details/finish/report.json")]
    assert solves and all((s.get("status") == "solved") is astap for s in solves), solves
    if astap:
        assert list((lib / "_processed").rglob("details/finish/chart.jpg")), "a solved picture has its chart"
        assert solves[0]["hint"]["object"] == "NGC 9999 Sample Nebula", "ASTAP is told where to look"
        assert abs(solves[0]["ra_deg"] - 105.0) < 0.05 and abs(solves[0]["dec_deg"] - 35.0) < 0.05, solves


@pytest.mark.thorough         # each push: eclipseproc's small_disc_check.py and composite_check.py --small
def test_the_sample_eclipse_finds_the_moon(tmp_path):
    """The sample eclipse is taken through a short lens. Its HDR has to find the Moon in most of its frames, which
    the earthshine, the runs' alignment and the timelapse rest on (#1142: it looked for a 1000 px Moon)."""
    pytest.importorskip("cv2")
    pytest.importorskip("rawpy")
    lib = tmp_path / "library"
    subprocess.run([sys.executable, str(TOOLS / "sample_data" / "make_sample_data.py"), "--out", str(lib), "--for",
                    "eclipseproc"], cwd=TOOLS, check=True, capture_output=True)
    env = {**offline(os.environ), **tour.sample_env(TOOLS), "PYTHONIOENCODING": "utf-8"}
    for stage in ("inventory", "calibrate", "hdr"):
        out = subprocess.run([sys.executable, "-m", "eclipseproc", stage, "--root", str(lib), "--workers", "1", "--json"],
                             cwd=TOOLS / "eclipseproc", env=env, capture_output=True, text=True, encoding="utf-8",
                             timeout=900)
        assert out.returncode == 0, stage + out.stderr[-2000:] + out.stdout[-2000:]
    session = next((lib / "_processed" / "Solar Eclipse").glob("*_processed-*"))
    scale = json.loads(layout.at(session, "summary.json").read_text(encoding="utf-8"))["plate_scale"]
    assert scale["body"] == "sun" and 0.97 < scale["moon_radius_px"] / scale["sun_radius_px"] < 1.08, scale
    report = json.loads(layout.at(session, "hdr/report.json").read_text(encoding="utf-8"))
    assert report["alignment"].get("moon_track_rms_px"), "the Moon's track wasn't fitted"
    messages = [json.loads(line).get("message", "") for line in out.stdout.splitlines() if line.startswith("{")]
    found = [m for m in messages if m.startswith("Moon limb fitted in ")]
    fitted, frames = map(int, found[0].split()[4].split("/"))
    assert fitted >= 0.75 * frames, found[0]
    assert not [m for m in messages if "no aligned frames" in m]
