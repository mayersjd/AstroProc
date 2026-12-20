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
    for name in ("earthshine.jpg", "earthshine.png", "earthshine.tif", "earthshine_linear.tif", "report.json"):
        assert (out / name).is_file(), name
    rep = json.loads((out / "report.json").read_text())
    assert rep["command"] == "earthshine" and len(rep["merge"]["runs"]) == 2


def test_one_exposure_or_no_stack_is_refused(runs, tmp_path):
    folders, _, _ = runs
    assert cli.main(["earthshine", str(folders[0]), "--out", str(tmp_path / "a")]) != 0
    (tmp_path / "empty").mkdir()
    assert cli.main(["earthshine", str(folders[0]), str(tmp_path / "empty"), "--out", str(tmp_path / "b")]) != 0
    assert cli.main(["earthshine", str(folders[0]), str(tmp_path / "nowhere")]) != 0
