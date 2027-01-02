"""A mono camera's filters put together into colour pictures (#1307), on fields with a known answer."""
import copy
import json

import numpy as np
import pytest

from deepskyproc import channels                    # (first: importing deepskyproc finds astrocore beside it)
from deepskyproc.config import DEFAULTS

from astrocore import render
from astrocore.events import Reporter
from astrocore import layout

H, W = 360, 480


@pytest.mark.parametrize("filters, names", [
    ("L R G B", ["LRGB"]), ("R G B", ["RGB"]), ("Ha OIII", ["HOO"]), ("Ha OIII SII", ["HOO", "SHO"]),
    ("L R G B Ha OIII SII", ["LRGB", "HOO", "SHO"]), ("L Ha", []), ("Ha SII", []), ("L R G", []), ("", [])])
def test_every_picture_that_the_filters_allow(filters, names):
    assert list(channels.palettes(filters.split())) == names


def _scene(seed=1, n=160):
    """A field's light in red, green and blue: stars of many colours and a red nebula, on no background."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    img = 0.02 * np.exp(-((x - 200) ** 2 + (y - 170) ** 2) / (2 * 60 ** 2))[..., None] * np.array([1.0, 0.3, 0.4])
    xs, ys = rng.uniform(12, W - 12, n), rng.uniform(12, H - 12, n)
    flux, tint = 10 ** rng.uniform(-1.6, 0.3, n), np.exp(rng.normal(0, 0.35, (n, 3)))
    for cx, cy, f, t in zip(xs, ys, flux, tint, strict=True):
        a, b = int(cy), int(cx)
        s = np.s_[a - 9:a + 10, b - 9:b + 10]
        g = np.exp(-((x[s] - cx) ** 2 + (y[s] - cy) ** 2) / (2 * 1.5 ** 2)) if 9 <= a < H - 10 and 9 <= b < W - 10 else 0
        if np.ndim(g):
            img[s] += (f * g)[..., None] * t
    return img.astype(np.float32)


def test_luminance_takes_noise_out_and_leaves_the_colours():
    """L is the sum of the three with its own background: brightness ends with the noise that the four together allow,
    and the light of every colour stays what it was, in the nebula and in bright stars."""
    truth = _scene()
    rng = np.random.default_rng(5)
    noise = np.array([0.0030, 0.0030, 0.0030, 0.0020])
    share = np.array([0.35, 0.40, 0.25])
    y, x = np.mgrid[0:H, 0:W]
    rgb = (truth + rng.normal(0, 1, truth.shape) * noise[:3]).astype(np.float32)
    lum = (truth @ share + 0.013 + 0.004 * x / W + rng.normal(0, noise[3], (H, W))).astype(np.float32)
    out, info = channels.with_luminance(rgb, lum, np.ones((H, W), bool), noise)
    assert np.allclose(info["luminance_shares"], share, atol=0.03)
    before, after = ((p - truth) @ share for p in (rgb, out))
    of_three = np.sqrt((share ** 2 * noise[:3] ** 2).sum())
    best = 1 / np.sqrt(1 / of_three ** 2 + 1 / noise[3] ** 2)
    assert before.std() == pytest.approx(of_three, rel=0.03) and after.std() == pytest.approx(best, rel=0.05)
    for part in (np.hypot(x - 200, y - 170) < 40, truth.max(axis=2) > 0.2):
        assert np.allclose(out[part].mean(axis=0), truth[part].mean(axis=0), rtol=0.02)


def test_a_luminance_that_says_nothing_changes_nothing():
    """When L has far more noise than the three colours, they stay as they are."""
    rng = np.random.default_rng(6)
    truth = _scene(2)
    rgb = truth + rng.normal(0, 0.001, truth.shape).astype(np.float32)
    lum = (truth.sum(axis=2) / 3 + rng.normal(0, 0.2, (H, W))).astype(np.float32)
    out, _ = channels.with_luminance(rgb, lum, np.ones((H, W), bool), [0.001, 0.001, 0.001, 0.2])
    assert np.abs(out - rgb).max() < 1e-4


class _Log(Reporter):
    def __init__(self):
        super().__init__("deepskyproc")
        self.said = []

    def info(self, m, *a, **k):
        self.said.append(m)
    warning = info


def _integration(out, optics, plane, noise, seed):
    """One filter's integration as integrate leaves it, and what integrate says of it."""
    d, stk = out / optics, out / "stacks" / optics
    d.mkdir(parents=True)
    stk.mkdir(parents=True)
    img = plane + np.random.default_rng(seed).normal(0, noise, plane.shape)
    render.write_float(d / "combined_float32.tif", np.dstack([img] * 3).astype(np.float32))
    np.savez(d / "maps.npz", covered=np.ones(plane.shape, bool), weight=np.ones(plane.shape, np.float32))
    (d / "report.json").write_text(json.dumps({"reference": {"night": "n", "group": optics}, "total_exposure_s": 600.0,
                                               "stacks": [{"night": "n", "group": optics, "frames": 10}]}))
    (stk / "report.json").write_text(json.dumps({"stack_scale_arcsec_px": 1.4}))
    return {"status": "ok", "optics": optics, "out": str(d), "reference_dir": str(stk), "stacks": 1,
            "total_exposure_s": 600.0, "images": []}


def _moved(plane, dx, dy, deg):
    import cv2
    m = cv2.getRotationMatrix2D((W / 2, H / 2), deg, 1.0)
    m[:, 2] += dx, dy
    return cv2.warpAffine(plane, m, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)


def test_filters_lined_up_and_put_together(tmp_path):
    """Seven filters, each framed a little differently: every picture is on the luminance's frame, with the light of the
    right filter in each colour."""
    rgb = _scene(3)
    ha, oiii, sii = rgb[..., 0], 0.5 * rgb[..., 1] + 0.2 * rgb[..., 2], 0.6 * rgb[..., 0] + 0.1 * rgb[..., 1]
    planes = {"L": rgb.mean(axis=2), "R": rgb[..., 0], "G": rgb[..., 1], "B": rgb[..., 2], "Ha": ha, "OIII": oiii, "SII": sii}
    rng = np.random.default_rng(8)
    res = [_integration(tmp_path, f"550mm+{f}", p if f == "L" else _moved(p, *rng.uniform(-6, 6, 2), rng.uniform(-0.5, 0.5)),
                        0.001, i) for i, (f, p) in enumerate(planes.items())]
    log = _Log()
    made = {r["palette"]: r for r in channels.run(res, tmp_path, copy.deepcopy(DEFAULTS), log)}
    assert list(made) == ["LRGB", "HOO", "SHO"], log.said
    want = {"LRGB": rgb, "HOO": np.dstack([ha, oiii, oiii]), "SHO": np.dstack([sii, ha, oiii])}
    for name, truth in want.items():
        d = tmp_path / f"550mm+{name}"
        got, cov = render.read_float(layout.at(d, "combined_float32.tif")), np.load(layout.at(d, "maps.npz"))["covered"]
        assert cov[20:-20, 20:-20].all() and made[name]["reference_dir"].endswith("550mm+L")
        off = np.abs(got - truth)[20:-20, 20:-20]
        assert np.percentile(off, 99) < 0.006, (name, np.percentile(off, 99))
        for k in range(3):                                      # bright pixels: the filters' stars on top of each other
            hot = truth[20:-20, 20:-20, k] > 0.3
            assert got[20:-20, 20:-20, k][hot].mean() == pytest.approx(truth[20:-20, 20:-20, k][hot].mean(), rel=0.03)
        rep = json.loads(layout.at(d, "report.json").read_text())
        assert rep["palette"] == name and rep["lined_up_on"] == "L" and rep["optics"] == f"550mm+{name}"


def test_filters_are_lined_up_when_one_s_image_scale_is_not_known(tmp_path):
    """The optics are the same, so the scale is, whichever of the filters lacks it."""
    ha = _scene(3)[..., 0]
    res = [_integration(tmp_path, f"550mm+{f}", _moved(ha, dx, 1, 0.1), 0.001, dx) for dx, f in enumerate(("Ha", "OIII", "SII"))]
    (tmp_path / "stacks" / "550mm+OIII" / "report.json").write_text("{}")
    log = _Log()
    assert [r["palette"] for r in channels.run(res, tmp_path, copy.deepcopy(DEFAULTS), log)] == ["HOO", "SHO"], log.said


def test_a_filter_that_cannot_be_lined_up_is_left_out_with_a_warning(tmp_path):
    rgb = _scene(4)
    planes = {"R": rgb[..., 0], "G": rgb[..., 1], "B": rgb[..., 2], "Ha": rgb[..., 0], "OIII": np.zeros((H, W), np.float32)}
    log = _Log()
    made = channels.run([_integration(tmp_path, f"550mm+{f}", p, 0.001, i) for i, (f, p) in enumerate(planes.items())],
                        tmp_path, copy.deepcopy(DEFAULTS), log)
    assert [r["palette"] for r in made] == ["RGB"] and any("OIII could not be lined up on G" in m for m in log.said)


def test_filters_that_make_no_picture_say_what_would(tmp_path):
    p = _scene(5)[..., 0]
    log = _Log()
    assert channels.run([_integration(tmp_path, f"550mm+{f}", p, 0.001, 1) for f in ("L", "Ha")], tmp_path,
                        copy.deepcopy(DEFAULTS), log) == []
    assert "no colour picture from Ha, L" in log.said[0]
    assert channels.run([_integration(tmp_path / "c", "200mm", p, 0.001, 1)], tmp_path, copy.deepcopy(DEFAULTS), _Log()) == []
