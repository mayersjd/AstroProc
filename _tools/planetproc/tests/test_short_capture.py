"""A SER whose header lists more frames than its file holds (a recording cut short by a crash or a
full disk): planetproc stacks the frames there and warns with the header's count and the frames read
(#109). The capture is synthetic, so the test needs no real data."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent
sys.path.insert(0, str(HERE.parent))
import planetproc  # noqa: E402,F401  (finds astrocore next to it)
from astrocore.lucky import sources  # noqa: E402

H, W, R = 128, 160, 26

def _frames(n=80):
    rng = np.random.default_rng(3)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

    def frame():
        cx, cy = W / 2 + rng.normal(0, 0.3), H / 2 + rng.normal(0, 0.3)
        disc = np.where(np.hypot(xx - cx, yy - cy) < R, 0.8, 0.0) * (0.9 + 0.1 * np.sin((yy - cy) / 4))
        return np.clip(disc * 230 + 4 + rng.normal(0, 1.0, disc.shape), 0, 255).astype(np.uint8)
    return [frame() for _ in range(n)]

def _short_ser(path: Path, n_header=80, n_held=14) -> Path:
    """A synthetic SER whose header says n_header frames but whose file stops after n_held."""
    full, written = sources.write_ser(path, _frames(n_header), instrument="ZWO ASI224MC")
    assert written == n_header
    path.write_bytes(full.read_bytes()[:178 + n_held * H * W])
    return path

def test_a_capture_cut_short_is_stacked_from_its_frames_with_a_warning(tmp_path):
    ser = _short_ser(tmp_path / "Jupiter" / "2026-01-10" / "cap.ser")
    out = tmp_path / "out"
    env = dict(os.environ, ASTRO_GEAR=str(tmp_path / "no_astro_gear.json"), PYTHONUTF8="1")
    r = subprocess.run([sys.executable, "-m", "planetproc", "file", str(ser), "--out", str(out)],
                       cwd=TOOL, capture_output=True, text=True, encoding="utf-8", env=env)
    assert r.returncode == 0, r.stderr
    rep = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert "capture cut short: 14 of 80 frames" in rep["warnings"]
    assert "capture cut short: 14 of 80 frames" in r.stderr
    assert rep["status"] == "ok" and rep["stack"]["frames_total"] == 14
    assert rep["stack"]["frames_contributing"] > 0
