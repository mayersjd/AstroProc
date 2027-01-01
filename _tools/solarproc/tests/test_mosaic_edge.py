"""A mosaic that ends on the Sun's surface has no bright rim along its edge (#1726), in white light and in H-alpha, as
shot and turned."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "astrocore"))
from astrocore.lucky import disctool as D  # noqa: E402
from astrocore.lucky import orient  # noqa: E402
from solarproc import config  # noqa: E402
from solarproc.pipeline import TOOL_SPEC  # noqa: E402
from astrocore import layout  # noqa: E402


def _surface(n, seed=3):
    g = np.random.default_rng(seed)
    x = np.ones((n, n), np.float32)
    for s, a in ((1.5, 0.03), (4, 0.04)):                                  # (nothing large: a rim could be the surface's own)
        t = cv2.GaussianBlur(g.normal(size=(n, n)).astype(np.float32), (0, 0), s)
        x += a * t / t.std()
    return x * 1000


@pytest.mark.parametrize("light", ["", "Ha 0.5A"])
@pytest.mark.parametrize("turn", [None, 30.0])
def test_no_rim_where_the_panels_end_on_the_surface(tmp_path, light, turn):
    scene = _surface(460)
    cfg = config.load_config()
    cfg["finish"]["camera_pa_deg"] = turn
    cfg["finish"]["orientation"] = "celestial" if turn else "as-shot"
    gear = {"light": "h-alpha"} if light else None
    panels = []
    for k, (y, x) in enumerate(((0, 0), (110, 150))):                       # two panels: two corners of the picture are empty
        rec = {"id": f"Sun/p{k}", "files": [], "start_utc": f"2026-05-01T09:0{k}:00Z"}
        panels.append((rec, {"id": rec["id"], "gear": gear, "_panel": {"image": scene[y:y + 300, x:x + 300], "scale": 1.0}}))
    said = []
    res = D.process_mosaic(TOOL_SPEC, {"id": "Sun/mosaic_0900-0901", "date": "2026-05-01"}, panels, cfg,
                           SimpleNamespace(log=said.append), tmp_path / "m")
    assert res["status"] == "ok", (res.get("reason"), said)
    out = tmp_path / "m"
    linear = cv2.imread(str(layout.at(out, "stack_linear.tif")), cv2.IMREAD_UNCHANGED)
    share = (300 * 300 * 2 - 150 * 190) / (450 * 410)                       # what the panels cover of their box
    assert (linear > 0).mean() == pytest.approx(share, abs=0.02)            # outside them, the stack is still empty
    pictures = ["final.png"] + (["final_inverted.png"] if light else [])
    for name in pictures:
        pic = cv2.imread(str(layout.at(out, name)), cv2.IMREAD_UNCHANGED).astype(np.float32)
        pic = pic if pic.ndim == 2 else pic.mean(-1)
        covered, _rep = orient.rotate_crop((linear > 0).astype(np.float32), {"ok": False}, turn, 0.0)
        depth = cv2.distanceTransform(cv2.copyMakeBorder((covered > 0.99).astype(np.uint8), 1, 1, 1, 1, cv2.BORDER_CONSTANT),
                                      cv2.DIST_L2, 5)[1:-1, 1:-1]
        assert pic.shape == covered.shape and not pic[covered < 0.5].any()
        rim, rest = np.median(pic[(depth > 0) & (depth <= 4)]), np.median(pic[depth > 12])
        assert rim == pytest.approx(rest, rel=0.08), (name, rim, rest)
    assert json.loads(layout.at(out, "report.json").read_text(encoding="utf-8"))["status"] == "ok"
