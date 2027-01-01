"""The linear pictures for finishing by hand (#1539) are what `info` says of them."""
import copy
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deepskyproc import cli  # noqa: E402  (before astrocore: it finds the folder that holds it)
from deepskyproc.config import DEFAULTS  # noqa: E402
from astrocore import finish, linearfiles, render  # noqa: E402
from astrocore.events import Reporter  # noqa: E402
from astrocore import layout  # noqa: E402

H, W = 260, 380


def scene() -> np.ndarray:
    """A nebula and 60 stars on a sky with a gradient, and noise."""
    rng = np.random.default_rng(5)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    img = (0.02 + 0.02 * xx / W)[..., None] + (0.03 * np.exp(-((xx - 190) ** 2 + (yy - 130) ** 2) / 2500))[..., None] * [1, .4, .5]
    for _ in range(60):
        x, y, peak = rng.uniform(12, W - 12), rng.uniform(12, H - 12), 0.03 * 10 ** rng.uniform(0, 1.2)
        img += (peak * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / 6))[..., None]
    return (img + rng.normal(0, 0.001, img.shape)).astype(np.float32)


def finished(folder: Path, **changes):
    settings = copy.deepcopy(DEFAULTS)
    settings["platesolve"]["enabled"] = False
    settings["finish"].update({"looks": ["natural"], "chart": False, "colour": "none", "star_white_balance": "none", "adjustable": False,
                               "crop": "none", "engine": "builtin"} | changes)
    folder.mkdir()
    render.write_float(folder / "combined_float32.tif", scene())
    finish.finish_one(layout.at(folder, "combined_float32.tif"), folder, settings, Reporter("deepskyproc"), None)
    return folder


def sky_noise(img) -> float:
    d = np.diff(img[..., 1], axis=1)
    return float(1.4826 * np.median(np.abs(d)) / 2 ** 0.5)


def test_the_prepared_picture_has_the_gradient_removed_and_the_stack_s_own_noise(tmp_path):
    out = finished(tmp_path / "a")
    prepared, calibrated, stack = render.read_fits(layout.at(out, "linear_prepared.fits")), render.read_float(layout.at(out, "linear_calibrated_float32.tif")), scene()
    assert prepared.shape == stack.shape
    assert abs(sky_noise(prepared) / sky_noise(stack) - 1) < 0.02, "no noise reduction"
    assert sky_noise(calibrated) < 0.5 * sky_noise(stack), "the other one is noise reduced, as it says"
    edges = [np.median(p[:, -40:, 1]) - np.median(p[:, :40, 1]) for p in (stack, prepared)]
    assert edges[0] > 0.015 and abs(edges[1]) < 0.001, "the gradient is gone"
    taken = stack - prepared                                    # with the other steps off, only a smooth sky was taken away
    assert np.abs(np.diff(taken, axis=0)).max() < 2e-4 and np.abs(np.diff(taken, axis=1)).max() < 2e-4


def test_with_no_noise_reduction_the_two_differ_only_in_the_middles_of_overexposed_stars(tmp_path):
    out = finished(tmp_path / "a", noise_reduction="off", sky_colour="keep")
    a, b = render.read_fits(layout.at(out, "linear_prepared.fits")), render.read_float(layout.at(out, "linear_calibrated_float32.tif"))
    same = np.abs(a - b).max(axis=2) < 1e-6
    assert 0.99 < same.mean() < 1
    assert np.allclose(a.mean(axis=2), b.mean(axis=2), atol=1e-6), "only the colour, never the brightness"


def test_the_setting_leaves_it_out_and_changes_nothing_else(tmp_path):
    a, b = finished(tmp_path / "a"), finished(tmp_path / "b", linear_prepared=False)
    assert {p.name for p in a.rglob("*")} - {p.name for p in b.rglob("*")} == {"linear_prepared.fits"}
    assert np.array_equal(render.read_float(layout.at(a, "natural.tif")), render.read_float(layout.at(b, "natural.tif")))


def test_info_names_what_a_finish_writes(tmp_path):
    finished(tmp_path / "300mm")
    listed = cli.tool_info()["linear_files"]
    assert [e["kind"] for e in listed].count(linearfiles.UNTOUCHED) == 2
    for e in listed:
        if e["of"].startswith("Ready"):
            assert all(list(tmp_path.glob(f)) for f in e["files"]), e["files"]
    said = {Path(f).name for e in listed for f in e["files"]}
    assert {p.name for p in (tmp_path / "300mm/linear").glob("linear_*")} <= said, "every linear picture is listed"
