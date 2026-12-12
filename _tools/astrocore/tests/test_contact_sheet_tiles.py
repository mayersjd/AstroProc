"""contact_sheets/tiles.json: where each frame's thumbnail is on its sheet, for AstroProc's hover (#225).

AstroProc's side (astrogui/tests/contactsheet_check.py) reads this layout; a change here needs one there.
"""
import json

import numpy as np
from PIL import Image

from astrocore import inventory as inv
from astrocore.frames import Frame


def _frames(n_light, n_reject):
    rng = np.random.default_rng(4)
    frames, smalls = [], {}
    for i in range(n_light + n_reject):
        f = Frame(path=f"/lib/M31/2026-01-15/IMG_{i:04d}.CR2", timestamp=f"2026-01-15T22:{i:02d}:00",
                  exposure_s=60.0, iso=800, fwhm_px=3.0, stars=40)
        f.auto_class = f.cls = "light" if i < n_light else "reject"
        if f.cls == "reject":
            f.quality = "few stars (6 vs 40: cloud/haze?)"
        frames.append(f)
        smalls[f.path] = rng.random((40, 60, 3)).astype(np.float32)
    return frames, smalls


def test_tiles_say_where_each_frame_is(tmp_path):
    frames, smalls = _frames(3, 2)
    out = tmp_path / "contact_sheets"
    written = inv.write_contact_sheets(frames, smalls, out)
    data = json.loads((out / inv.TILES_FILE).read_text(encoding="utf-8"))
    assert data["version"] == 1 and set(data["sheets"]) == {"light.jpg", "reject.jpg"}
    assert sorted(written) == sorted(str(out / n) for n in data["sheets"])
    rej = data["sheets"]["reject.jpg"]
    assert [t["name"] for t in rej] == ["IMG_0003.CR2", "IMG_0004.CR2"]
    assert rej[0]["path"] == frames[3].path
    w, h = Image.open(out / "reject.jpg").size
    for t in rej:                                          # inside the sheet, and not overlapping
        assert 0 <= t["x"] and t["x"] + t["w"] <= w and 0 <= t["y"] and t["y"] + t["h"] <= h
    assert rej[0]["x"] + rej[0]["w"] <= rej[1]["x"]


def test_pages_each_have_their_tiles(tmp_path):
    frames, smalls = _frames(5, 0)
    out = tmp_path / "contact_sheets"
    inv.write_contact_sheets(frames, smalls, out, per_page=2, cols=2)
    sheets = json.loads((out / inv.TILES_FILE).read_text(encoding="utf-8"))["sheets"]
    assert {k: len(v) for k, v in sheets.items()} == {"light_p1.jpg": 2, "light_p2.jpg": 2, "light_p3.jpg": 1}
    assert sheets["light_p2.jpg"][1]["y"] == sheets["light_p2.jpg"][0]["y"]        # 2 columns: one row
