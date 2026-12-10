"""A SER whose header lists more frames than its file holds (a recording cut short by a crash or a
full disk): lunarproc stacks the frames there and warns with the header's count and the frames read
(#109). The capture is synthetic, so the test needs no real data."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent
sys.path.insert(0, str(HERE.parent))
import lunarproc  # noqa: E402,F401  (finds astrocore next to it)
from astrocore.lucky import sources, synthetic  # noqa: E402

SIZE, N_HEADER, N_HELD = 160, 80, 14

def _short_ser(path: Path) -> Path:
    """A synthetic 8-bit SER of the Moon whose header says N_HEADER frames but whose file holds N_HELD."""
    truth = synthetic.moon(SIZE, SIZE, SIZE / 2, SIZE / 2, 60, phase_deg=60, seed=1)
    frames, _blur, _shift = synthetic.capture(truth, N_HEADER, seed=1, max_value=255)
    ser, written = sources.write_ser(path, frames)
    assert written == N_HEADER
    path.write_bytes(ser.read_bytes()[:178 + N_HELD * SIZE * SIZE])
    return path

def test_a_capture_cut_short_is_stacked_from_its_frames_with_a_warning(tmp_path):
    ser = _short_ser(tmp_path / "Moon" / "2026-05-01" / "moon_1200.ser")
    out = tmp_path / "out"
    env = dict(os.environ, ASTRO_GEAR=str(tmp_path / "no_astro_gear.json"), PYTHONUTF8="1")
    r = subprocess.run([sys.executable, "-m", "lunarproc", "file", str(ser), "--out", str(out)],
                       cwd=TOOL, capture_output=True, text=True, encoding="utf-8", env=env)
    assert r.returncode == 0, r.stderr
    rep = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert "capture cut short: 14 of 80 frames" in rep["warnings"]
    assert "capture cut short: 14 of 80 frames" in r.stderr
    assert rep["status"] == "ok" and rep["n_frames"] == 14
    assert rep["stack"]["frames_contributing"] > 0
