"""The tour's **Try the sample** run ends without warnings (#476), and the sample eclipse finds its Moon (#1142).

For many people it is their first result, and a warning there (flats under-exposed, a plate solve that
couldn't succeed on invented stars) made the project's own demo look broken. This runs Deep-sky processing
on the sample library made and run exactly as the window does: the sample's gear and site files
(``tour.sample_env``) and its settings (``tour.SAMPLE_CONFIG``), with ``--json``. Any warning fails it."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS / "astrogui"))

from astrogui.core import tour  # noqa: E402


class _Deepsky:
    name = "deepskyproc"

    class launcher:  # noqa: N801 - stands in for the tool's launcher
        python = [sys.executable]


def test_the_sample_run_has_no_warnings(tmp_path):
    pytest.importorskip("cv2")
    pytest.importorskip("rawpy")
    lib = tmp_path / "library"
    # made as the window makes it, before the run (#336)
    subprocess.run([sys.executable, *tour.sample_make_argv(TOOLS, _Deepsky(), lib)[1:]], cwd=TOOLS, check=True,
                   capture_output=True)
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps(tour.SAMPLE_CONFIG), encoding="utf-8")
    env = {**os.environ, **tour.sample_env(TOOLS), "PYTHONIOENCODING": "utf-8"}
    out = subprocess.run([sys.executable, "-m", "deepskyproc", "run", "--root", str(lib), "--workers", "1",
                          "--config", str(cfg), "--json"], cwd=TOOLS / "deepskyproc", env=env,
                         capture_output=True, text=True, encoding="utf-8", timeout=900)
    events = [json.loads(line) for line in out.stdout.splitlines() if line.startswith("{")]
    assert out.returncode == 0, out.stderr[-2000:]
    done = [e for e in events if e["event"] == "run_done"]
    assert done and done[-1]["status"] == "ok"
    warnings = [e["message"] for e in events if e["event"] == "message" and e.get("level") != "info"]
    assert not warnings, "the sample run warned:\n" + "\n".join(warnings)
    assert any("plate solving off" in e.get("message", "") for e in events), \
        "the sample run says plainly that it doesn't plate-solve"


def test_the_sample_eclipse_finds_the_moon(tmp_path):
    """The sample eclipse is taken through a short lens. Its HDR has to find the Moon in most of its frames, which
    the earthshine, the runs' alignment and the timelapse rest on (#1142: it looked for a 1000 px Moon)."""
    pytest.importorskip("cv2")
    pytest.importorskip("rawpy")
    lib = tmp_path / "library"
    subprocess.run([sys.executable, str(TOOLS / "sample_data" / "make_sample_data.py"), "--out", str(lib), "--for",
                    "eclipseproc"], cwd=TOOLS, check=True, capture_output=True)
    env = {**os.environ, **tour.sample_env(TOOLS), "PYTHONIOENCODING": "utf-8"}
    for stage in ("inventory", "calibrate", "hdr"):
        out = subprocess.run([sys.executable, "-m", "eclipseproc", stage, "--root", str(lib), "--workers", "1", "--json"],
                             cwd=TOOLS / "eclipseproc", env=env, capture_output=True, text=True, encoding="utf-8",
                             timeout=900)
        assert out.returncode == 0, stage + out.stderr[-2000:] + out.stdout[-2000:]
    session = next((lib / "_processed" / "Solar Eclipse").glob("*_processed-*"))
    scale = json.loads((session / "summary.json").read_text(encoding="utf-8"))["plate_scale"]
    assert scale["body"] == "sun" and 0.97 < scale["moon_radius_px"] / scale["sun_radius_px"] < 1.08, scale
    report = json.loads((session / "hdr" / "report.json").read_text(encoding="utf-8"))
    assert report["alignment"].get("moon_track_rms_px"), "the Moon's track wasn't fitted"
    messages = [json.loads(line).get("message", "") for line in out.stdout.splitlines() if line.startswith("{")]
    found = [m for m in messages if m.startswith("Moon limb fitted in ")]
    fitted, frames = map(int, found[0].split()[4].split("/"))
    assert fitted >= 0.75 * frames, found[0]
    assert not [m for m in messages if "no aligned frames" in m]
