"""A session's time-lapse (#323, solarproc.timelapse): which captures make a session, the discs placed on the
middle capture's, and the folder written beside the captures."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import solarproc  # noqa: E402,F401  (finds astrocore next to it)
from solarproc import timelapse as T  # noqa: E402


def _rep(rid, start, status="ok", kind="disc", flt="", cam="SunCam", mosaic=""):
    return {"id": rid, "start_utc": start, "status": status, "frame_kind": kind, "filter": flt, "camera": cam,
            "mosaic": mosaic, "output": f"/x/{rid}"}


def test_sessions_group_captures_minutes_apart():
    reps = [_rep("a", "2026-05-02T14:00:00Z"), _rep("b", "2026-05-02T14:10:00Z"), _rep("c", "2026-05-02T14:35:00Z"),
            _rep("d", "2026-05-02T16:00:00Z"), _rep("e", "2026-05-02T16:05:00Z"),
            _rep("panel", "2026-05-02T14:12:00Z", kind="surface"), _rep("m", "2026-05-02T14:14:00Z", mosaic="mo"),
            _rep("bad", "2026-05-02T14:15:00Z", status="failed"), _rep("ha", "2026-05-02T14:05:00Z", flt="H-alpha"),
            _rep("ha2", "2026-05-02T14:06:00Z", flt="H-alpha")]
    got = T.sessions(reps, max_gap_min=30, min_captures=3)
    assert [[r["id"] for r in s] for s in got] == [["a", "b", "c"]]
    assert [[r["id"] for r in s] for s in T.sessions(reps, 30, 2)] == [["a", "b", "c"], ["ha", "ha2"], ["d", "e"]]
    assert T.sessions(reps, max_gap_min=5, min_captures=3) == []


def _disc(cx, cy, r, shape=(200, 240), spot=0.0):
    yy, xx = np.mgrid[0:shape[0], 0:shape[1]].astype(np.float32)
    d = np.hypot(xx - cx, yy - cy) / r
    img = np.where(d < 1, 0.8 * (1 - 0.6 * (1 - np.sqrt(np.clip(1 - d * d, 0, 1)))), 0.02).astype(np.float32)
    img -= spot * (np.hypot(xx - cx - 0.3 * r, yy - cy) < 6)
    return np.repeat(img[..., None], 3, axis=2)


def test_align_places_each_disc_on_the_middle_one_and_matches_its_brightness():
    from astrocore import disks
    pics = [_disc(110, 98, 70) * 0.9, _disc(120, 100, 70), _disc(128, 104, 71.5) * 1.1]
    frames, how = T.align(pics)
    fits = [disks.fit_limb(f.mean(axis=2)) for f in frames]
    assert all(abs(f["cx"] - 120) < 0.6 and abs(f["cy"] - 100) < 0.6 and abs(f["r"] - 70) < 0.6 for f in fits)
    assert how[1] == {"shift_px": [0.0, 0.0], "scale": 1.0, "brightness": 1.0}
    assert abs(how[0]["brightness"] - 1 / 0.9) < 0.03 and abs(how[2]["scale"] - 70 / 71.5) < 0.01
    lv = [float(np.median(f[90:110, 110:130])) for f in frames]
    assert max(lv) - min(lv) < 0.01, "no flicker"


def test_run_auto_writes_the_folder(tmp_path):
    from astrocore.lucky import sources
    day = tmp_path / "Sun" / "2026-05-02"
    folders = []
    for k in range(3):
        f = day / f"sun_{1400 + 5 * k}_processed-20260502-1400_v0.6.0"
        f.mkdir(parents=True)
        sources.imwrite(f / "final.tif", (_disc(110 + 5 * k, 100, 70, spot=0.1 * k) * 65535).astype(np.uint16))
        (f / "report.json").write_text(json.dumps(_rep(f"sun_{1400 + 5 * k}", f"2026-05-02T14:{5 * k:02d}:00Z")))
        folders.append(f)

    class Rep:
        lines = []

        def info(self, m):
            self.lines.append(m)

        warning = info
    rep = Rep()
    made = T.run_auto(folders, {"timelapse": {"fps": 2}}, rep, "solarproc", "0.6.1")
    assert len(made) == 1
    out = Path(made[0]["folder"])
    assert out.parent == day and out.name.startswith("timelapse_processed-") and out.name.endswith("_v0.6.1")
    assert sorted(p.name for p in (out / "frames").iterdir()) == ["frame_000.png", "frame_001.png", "frame_002.png"]
    assert made[0]["images"] == [str(out / "timelapse.gif")] and (out / "timelapse.gif").is_file()
    from PIL import Image
    gif = Image.open(out / "timelapse.gif")
    assert gif.n_frames == 3 and gif.info["duration"] == 500
    r = json.loads((out / "report.json").read_text())
    assert r["span_min"] == 10.0 and r["fps"] == 2 and [c["id"] for c in r["captures"]] == ["sun_1400", "sun_1405",
                                                                                              "sun_1410"]
    assert "3 captures over 10 min" in rep.lines[-1]
    assert T.run_auto(folders, {"timelapse": {"enabled": False}}, rep, "solarproc", "0.6.1") == []
