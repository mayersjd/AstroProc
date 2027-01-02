"""Earthshine (#326): bracketed exposures of a crescent merged, so the earthlit part and the sunlit crescent
show together."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import lunarproc  # noqa: E402,F401  (finds astrocore next to it)
from astrocore import disks  # noqa: E402
from astrocore.lucky import sources, synthetic  # noqa: E402
from lunarproc import cli  # noqa: E402
from lunarproc import earthshine as E  # noqa: E402
from astrocore import layout  # noqa: E402

H = W = 300
CX = CY = 150
R = 115
EARTHSHINE = 0.0008      # the earthlit part against the crescent's level


def _scene():
    truth = synthetic.moon(H, W, CX, CY, R, phase_deg=125, sky=0.0, level=0.5, seed=2)
    disc = disks.circle_mask((H, W), CX, CY, R).astype(np.float32)
    ground = synthetic.moon(H, W, CX, CY, R, phase_deg=0, sky=0.0, level=1.0, seed=3)
    return (truth + EARTHSHINE * cv2.GaussianBlur(disc, (0, 0), 1.0) * (1 + 0.3 * (ground - 0.5))).astype(np.float32)


def _run(folder: Path, scene, factor, shift, ms, seed, gain=200):
    """A run folder as `lunarproc run` leaves one: stack_linear.tif divided by its 99.95th percentile."""
    rng = np.random.default_rng(seed)
    img = cv2.warpAffine(scene * factor, np.float32([[1, 0, shift[0]], [0, 1, shift[1]]]), (W, H),
                         flags=cv2.INTER_CUBIC)
    img = np.clip(img + rng.normal(0, 0.002, img.shape), 0, 1).astype(np.float32)
    norm = float(np.percentile(img, 99.95))
    folder.mkdir(parents=True)
    sources.imwrite(folder / "stack_linear.tif", (img / norm).astype(np.float32))
    (folder / "report.json").write_text(json.dumps({"id": folder.name, "exposure_ms": ms, "gain": gain,
                                                    "linear": {"normalised_by": norm, "scale": 1.0}}))
    return folder


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    d = tmp_path_factory.mktemp("earthshine")
    scene = _scene()
    folders = [_run(d / "long", scene, 300.0, (3.4, -2.2), 600.0, 1),
               _run(d / "short", scene, 1.0, (0.0, 0.0), 2.0, 2),
               _run(d / "mid", scene, 20.0, (-1.3, 0.8), 40.0, 3)]
    lit, earth = E.lit_and_earthlit(scene, {"cx": CX, "cy": CY, "r": R})
    true_ratio = float(np.median(scene[earth]) / np.percentile(scene[lit], 99.9))
    return folders, scene, true_ratio


def test_read_run_undoes_the_runs_normalising(runs):
    folders, scene, _ = runs
    r = E.read_run(folders[1])                      # the short one: never clipped, factor 1
    assert r["exposure_ms"] == 2.0 and r["scale"] == 1.0
    assert abs(float(np.percentile(r["image"], 99.9)) - float(np.percentile(scene, 99.9))) < 0.02


def test_merge_scales_places_and_keeps_the_earthlit_part(runs):
    folders, scene, true_ratio = runs
    hdr, rep = E.merge([E.read_run(f) for f in folders], log=lambda *_: None)
    assert rep["longest"] == "long" and [r["name"] for r in rep["runs"]] == ["mid", "short"]
    mid, short = rep["runs"]
    assert mid["factor_how"].startswith("measured") and abs(mid["factor"] / 15.0 - 1) < 0.02
    assert abs(short["factor"] / 300.0 - 1) < 0.02
    assert np.hypot(mid["shift_px"][0] - 4.7, mid["shift_px"][1] + 3.0) < 0.6
    assert np.hypot(short["shift_px"][0] - 3.4, short["shift_px"][1] + 2.2) < 0.6
    assert not rep["clipped_left"]
    # on the longest exposure's frame and level: the crescent no longer clipped, the earthlit part as it was
    want = cv2.warpAffine(scene * 300.0, np.float32([[1, 0, 3.4], [0, 1, -2.2]]), (W, H), flags=cv2.INTER_CUBIC)
    lit, earth = E.lit_and_earthlit(want, {"cx": CX + 3.4, "cy": CY - 2.2, "r": R})
    assert float(hdr[lit].max()) > 50
    assert abs(float(np.median(hdr[lit] / want[lit])) - 1) < 0.02
    assert abs(float(np.median(hdr[earth] / want[earth])) - 1) < 0.02
    picture, srep = E.show(hdr, disks.fit_limb(hdr))
    assert abs(srep["earthlit_to_sunlit"] / true_ratio - 1) < 0.05
    fit = disks.fit_limb(hdr)
    _, earth_m = E.lit_and_earthlit(hdr, fit)
    assert abs(float(np.median(picture[earth_m])) - E.EARTHLIT_LEVEL) < 0.03


def test_the_command_writes_the_pictures_and_report(runs, tmp_path):
    folders, _, _ = runs
    out = tmp_path / "es"
    code = cli.main(["earthshine", *[str(f) for f in folders], "--out", str(out)])
    assert code == 0
    for name in ("finished/earthshine.jpg", "finished/earthshine.png", "finished/earthshine.tif", "linear/earthshine_linear.tif", "details/report.json"):
        assert (out / name).is_file(), name
    rep = json.loads(layout.at(out, "report.json").read_text())
    assert rep["command"] == "earthshine" and len(rep["merge"]["runs"]) == 2


def test_one_exposure_or_no_stack_is_refused(runs, tmp_path):
    folders, _, _ = runs
    assert cli.main(["earthshine", str(folders[0]), "--out", str(tmp_path / "a")]) != 0
    (tmp_path / "empty").mkdir()
    assert cli.main(["earthshine", str(folders[0]), str(tmp_path / "empty"), "--out", str(tmp_path / "b")]) != 0
    assert cli.main(["earthshine", str(folders[0]), str(tmp_path / "nowhere")]) != 0


# ---------------------------------------------------------------- a normal run finds them by itself (#326)
def _rep(rid, start, ms, lit=0.2, status="ok", flt="", mosaic=""):
    return {"id": rid, "start_utc": start, "exposure_ms": ms, "status": status, "filter": flt, "mosaic": mosaic,
            "moon": {"illuminated": lit}, "output": f"/x/{rid}"}


def test_bracket_sets_find_a_crescents_exposures_minutes_apart():
    reps = [_rep("a", "2026-03-01T19:00:00Z", 2.0), _rep("b", "2026-03-01T19:03:00Z", 40.0),
            _rep("c", "2026-03-01T19:06:00Z", 600.0),
            _rep("later", "2026-03-01T20:30:00Z", 2.0), _rep("later2", "2026-03-01T20:32:00Z", 2.5),  # alike
            _rep("half", "2026-03-02T19:00:00Z", 2.0, lit=0.6), _rep("half2", "2026-03-02T19:02:00Z", 600.0, lit=0.6),
            _rep("failed", "2026-03-03T19:00:00Z", 2.0, status="failed"),
            _rep("ok", "2026-03-03T19:01:00Z", 600.0),
            _rep("red", "2026-03-04T19:00:00Z", 2.0, flt="R"), _rep("blue", "2026-03-04T19:01:00Z", 600.0, flt="B"),
            _rep("p1", "2026-03-05T19:00:00Z", 2.0, mosaic="m"), _rep("p2", "2026-03-05T19:01:00Z", 600.0, mosaic="m")]
    sets = E.bracket_sets(reps)
    assert [[r["id"] for r in s] for s in sets] == [["a", "b", "c"]]
    assert E.bracket_sets(reps, min_ratio=1.1)[1][0]["id"] == "later"      # 2.5 / 2.0 is enough at 1.1
    assert [r["id"] for r in E.bracket_sets(reps, max_lit=0.7)[1]] == ["half", "half2"]
    assert E.bracket_sets(reps, max_gap_min=2.0) == []                      # 3 minutes apart: no set


class _Rep:
    def __init__(self):
        self.warnings, self.infos = [], []

    def warning(self, m):
        self.warnings.append(m)

    def info(self, m):
        self.infos.append(m)


def test_a_run_merges_them_and_turns_the_picture_like_its_own(runs, tmp_path):
    folders, _scene_, _true = runs
    night = tmp_path / "Moon" / "2026-03-01"
    times = {"short": "2026-03-01T19:00:00Z", "mid": "2026-03-01T19:03:00Z", "long": "2026-03-01T19:06:00Z"}
    copies = []
    for f in folders:
        dst = night / f.name
        dst.mkdir(parents=True)
        for p in f.iterdir():
            dst.joinpath(p.name).write_bytes(p.read_bytes())
        rep = json.loads(layout.at(dst, "report.json").read_text())
        rep.update(status="ok", start_utc=times[f.name], moon={"illuminated": 0.18},
                   orientation={"rotation_deg": 90.0 if f.name == "long" else 0.0})
        (dst / "report.json").write_text(json.dumps(rep))
        copies.append(dst)
    from lunarproc import config
    cfg = config.load_config()
    rep = _Rep()
    made = E.run_auto(copies, cfg, rep, "lunarproc", "0.0.0")
    assert len(made) == 1 and not rep.warnings
    out = Path(made[0]["folder"])
    assert out.parent == night and out.name.startswith("earthshine_processed-")
    report = json.loads(layout.at(out, "report.json").read_text())
    assert report["orientation"]["rotation_deg"] == 90.0 and report["orientation"]["from"].endswith("long")
    assert sorted(Path(r).name for r in report["runs"]) == ["long", "mid", "short"]
    assert any(i.endswith("earthshine.png") for i in made[0]["images"])
    assert all(Path(i).is_file() for i in made[0]["images"]), "the pictures are named by their full paths"
    # turned by the longest's angle: the crescent, lit on the scene's right, ends up at the top
    pic = sources._imread(str(out / "finished" / "earthshine.png"))
    lum = pic.mean(axis=2) if pic.ndim == 3 else pic
    h = lum.shape[0]
    assert lum[: h // 3].mean() > 2 * lum[2 * h // 3:].mean()
    cfg["earthshine"]["enabled"] = False
    assert E.run_auto(copies, cfg, rep, "lunarproc", "0.0.0") == []


def test_a_run_merges_after_the_captures(monkeypatch):
    """The command line's run goes through astrocore's stage_process, which calls the tool's after_process."""
    from lunarproc import pipeline
    seen = {}
    monkeypatch.setattr(E, "run_auto", lambda folders, cfg, rep, tool, version:
                        seen.update(folders=folders) or [{"folder": "/x/es", "images": ["/x/es/earthshine.png"]}])
    assert pipeline.TOOL_SPEC.after_process is not None
    summary, outputs = {"processed": 3}, {"captures": {"a": "/x/a", "b": "/x/b"}, "images": ["p"]}
    pipeline.TOOL_SPEC.after_process({}, None, summary, outputs)
    assert seen["folders"] == ["/x/a", "/x/b"] and summary["earthshine"] == 1
    assert outputs["earthshine"] == ["/x/es"] and outputs["images"] == ["p", "/x/es/earthshine.png"]


def test_placing_a_picture_on_itself_at_an_odd_size():
    """#1077: phaseCorrelate is half a pixel off along an axis whose padded length is odd (75, 135); the
    earthshine frames' placement pads to an even length first, so a picture on itself moves by nothing."""
    rng = np.random.default_rng(3)
    for h, w in ((135, 135), (75, 125), (128, 135)):
        img = cv2.GaussianBlur(rng.random((h, w)).astype(np.float32), (0, 0), 1.5)
        fit = {"cx": w / 2, "cy": h / 2}
        dx, dy = E.place(img, fit, img, fit, np.ones((h, w), bool))
        assert abs(dx) < 0.05 and abs(dy) < 0.05, (h, w, dx, dy)
