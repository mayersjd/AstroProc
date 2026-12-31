"""The comparison within a tolerance (#1289): harmless differences pass, meaningful ones are named."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import borrowed  # noqa: E402
import compare_runs as C  # noqa: E402
import tolerance as T  # noqa: E402

NOISE = 0.002


def stack(seed=1, size=256):
    """A colour stack with a nebula, stars and white noise of a known level."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[:size, :size]
    img = 0.1 + 0.2 * np.exp(-((x - 120) ** 2 + (y - 140) ** 2) / 3000)
    for sx, sy, f in zip(rng.uniform(10, size - 10, 40), rng.uniform(10, size - 10, 40), rng.uniform(0.05, 0.6, 40), strict=True):
        img += f * np.exp(-((x - sx) ** 2 + (y - sy) ** 2) / (2 * 1.4 ** 2))
    return (np.stack([img, 0.8 * img, 0.6 * img], axis=2) + rng.normal(0, NOISE, (size, size, 3))).astype(np.float32)


def judge(a, b, **kw):
    return T.pictures({"": a}, {"": b}, **kw)


def test_the_noise_it_measures_is_the_noise_put_in():
    assert T.noise_of(stack()[..., 0]) == pytest.approx(NOISE, rel=0.1)       # the nebula's slope adds a little


def test_last_digits_pass_and_are_described():
    a = stack()
    b = a + np.random.default_rng(2).normal(0, 0.01 * NOISE, a.shape).astype(np.float32)
    ok, how = judge(a, b)
    assert ok and "x the noise" in how
    assert judge(a, a.copy()) == (True, "")


def test_a_few_scattered_pixels_pass():
    """A frame more or less rejected at a pixel here and there."""
    a = stack()
    b = a.copy()
    b[40, 50], b[90, 200], b[200, 30] = a[40, 50] + NOISE, a[90, 200] - NOISE, a[200, 30] + NOISE
    assert judge(a, b)[0]


PLANTED = {
    "a shift of half a pixel": (lambda a: ndimage.shift(a, (0, 0.5, 0), order=3, mode="nearest"), "moved"),
    "a shift of a fiftieth of a pixel": (lambda a: ndimage.shift(a, (0.02, 0, 0), order=3, mode="nearest"), "moved"),
    "one colour a tenth of a percent brighter": (lambda a: a * np.array([1, 1, 1.001], np.float32), "brightness"),
    "a faint gradient": (lambda a: a + np.linspace(-0.08, 0.08, a.shape[1], dtype=np.float32)[None, :, None] * NOISE,
                         "smooth"),
    "a line": (lambda a: _line(a), "touching"),
    "more noise": (lambda a: a + np.random.default_rng(3).normal(0, NOISE, a.shape).astype(np.float32), "over the limit"),
    "a pixel gone empty": (lambda a: _hole(a), "empty"),
}


def _line(a):
    b = a.copy()
    b[100, 100:112, 0] += NOISE          # 12 of 262,144 pixels: under the share allowed for scattered ones
    return b


def _hole(a):
    b = a.copy()
    b[5, 5] = np.nan
    return b


@pytest.mark.parametrize("name", PLANTED)
def test_planted_changes_are_told_apart(name):
    change, word = PLANTED[name]
    a = stack(size=512) if name == "a line" else stack()
    ok, how = judge(a, change(a).astype(np.float32))
    assert not ok and word in how, how


def test_whole_numbers_may_round_the_other_way():
    a = np.clip(stack() * 200, 0, 255)
    x, y = np.round(a).astype(np.uint8), np.round(a + 0.02).astype(np.uint8)
    assert (x != y).any() and judge(x, y)[0]
    assert not judge(x, np.clip(x.astype(int) + 3, 0, 255).astype(np.uint8))[0]


def stretched(x, top, kind):
    """A finished picture of a stack: a strong stretch, cut off at black in its faintest colour."""
    return np.round(np.clip(np.arcsinh(np.maximum(x - 0.08, 0) * 20) * 0.31, 0, 1) * top).astype(kind)


@pytest.mark.parametrize("eps", [0.001, 0.01])
def test_a_finished_picture_of_a_slightly_different_stack_passes(eps):
    """The stretch makes the noise uneven, and the black cut leaves blocks where most pixels are 0."""
    a = stack(size=512)
    b = a + np.random.default_rng(9).normal(0, eps * NOISE, a.shape).astype(np.float32)
    x, y = stretched(a, 65535, np.uint16), stretched(b, 65535, np.uint16)
    assert (x == 0).mean() > 0.1
    ok, how = judge(x, y)
    assert ok, how
    moved = ndimage.shift(a, (0, 0.1, 0), order=3, mode="nearest")
    assert not judge(x, stretched(moved, 65535, np.uint16))[0]


def test_jpegs_of_slightly_different_pictures_pass():
    cv2 = pytest.importorskip("cv2")
    a = stack(size=512)
    b = a + np.random.default_rng(9).normal(0, 0.01 * NOISE, a.shape).astype(np.float32)

    def jpeg(x):
        return cv2.imdecode(cv2.imencode(".jpg", stretched(x, 255, np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 92])[1], 1)
    ok, how = judge(jpeg(a), jpeg(b), jpeg=True)
    assert ok and how, how
    ok, how = judge(jpeg(a), jpeg(a * np.array([1, 1, 1.1], np.float32)), jpeg=True)
    assert not ok, how


def test_numbers():
    assert T.same_value({"fwhm": 2.345, "n": 8}, {"fwhm": 2.346, "n": 8})        # one step of its last digit
    assert T.same_value({"k": 1.23456}, {"k": 1.23499})                          # under 0.1 %
    assert not T.same_value({"k": 1.23}, {"k": 1.25})
    assert not T.same_value({"n": 8}, {"n": 9})
    assert not T.same_value({"scale": 2.0}, {"scale": 2.1})
    assert not T.same_value({"on": True}, {"on": 1})
    assert not T.same_value({"a": 1.0}, {"b": 1.0})
    assert T.same_value("noise 0.0123, 8 frames", "noise 0.0124, 8 frames")
    assert not T.same_value("noise 0.0123, 8 frames", "noise 0.0123, 9 frames")
    assert not T.same_value("night 2026-01-15", "night 2026-01-16")
    assert not T.same_value("good", "poor")


def _folder(d: Path, img, fwhm, text="8 frames\n"):
    d.mkdir()
    np.save(d / "stack.npy", img)
    (d / "report.json").write_text(json.dumps({"fwhm": fwhm, "frames": 8}))
    (d / "note.txt").write_text(text)


def test_the_command_says_which_comparison_ran(tmp_path, capsys):
    a = stack()
    near = a + np.random.default_rng(2).normal(0, 0.01 * NOISE, a.shape).astype(np.float32)
    _folder(tmp_path / "a", a, 2.345)
    _folder(tmp_path / "b", near, 2.346)
    folders = [str(tmp_path / "a"), str(tmp_path / "b")]
    assert C.main(["trees", *folders]) == 1                                      # exact stays the default
    assert "Comparison: exact" in capsys.readouterr().out
    out = tmp_path / "r.json"
    assert C.main(["trees", *folders, "--tolerance", "--report", str(out)]) == 0
    said = capsys.readouterr().out
    assert "within a tolerance (0.1 x the noise)" in said and "\nWITHIN THE TOLERANCE" in said
    rep = json.loads(out.read_text())
    assert [len(rep[k]) for k in ("identical", "within", "differ")] == [1, 2, 0]
    assert C.main(["trees", *folders, "--tolerance", "0.001"]) == 1
    assert C.main(["trees", folders[0], folders[0], "--tolerance"]) == 0
    assert "\nIDENTICAL" in capsys.readouterr().out


def test_a_shift_fails_the_command_with_a_tolerance(tmp_path, capsys):
    a = stack()
    _folder(tmp_path / "a", a, 2.345)
    _folder(tmp_path / "b", ndimage.shift(a, (0, 0.5, 0), order=3, mode="nearest"), 2.345)
    assert C.main(["trees", str(tmp_path / "a"), str(tmp_path / "b"), "--tolerance"]) == 1
    assert "moved by" in capsys.readouterr().out


def test_fits_pictures_are_judged_by_their_pixels(tmp_path, monkeypatch):
    fits = borrowed.need("astropy.io.fits", monkeypatch)
    a = np.moveaxis(stack(), 2, 0)
    n = C.Norm({}, False)
    for name, img in (("a", a), ("near", a * np.float32(1 + 1e-6)), ("far", a * np.float32(1.01))):
        fits.PrimaryHDU(img).writeto(tmp_path / f"{name}.fits")
    read = {k: C.normalise(tmp_path / f"{k}.fits", n) for k in ("a", "near", "far")}
    assert C.same(*read["a"], *read["near"], T.LIMIT)[0]
    assert not C.same(*read["a"], *read["near"])[0]
    ok, how = C.same(*read["a"], *read["far"], T.LIMIT)
    assert not ok and "brightness" in how
