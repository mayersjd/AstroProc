"""The tour's **Try the sample** run ends without warnings (#476).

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
