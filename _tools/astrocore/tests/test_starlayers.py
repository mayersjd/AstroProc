"""Starless and stars-only layers (finish.star_layers): the classic method takes the stars out and
leaves the nebula, the two layers screen back to the picture, StarNet is used when found, and a
missing or failing StarNet falls back to the classic method."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import layout, starlayers as L  # noqa: E402
from astrocore.standin import make_program  # noqa: E402
from astrocore.starcolour import measure_stars  # noqa: E402

H, W = 300, 400
SIG = 2.0              # star sigma in pixels (FWHM ~4.7)
RNG = np.random.default_rng(7)
STARS = [(RNG.uniform(50, W - 50), RNG.uniform(50, H - 50), RNG.uniform(0.2, 0.7)) for _ in range(50)]  # off the edges


class Rep:
    def __init__(self):
        self.warnings, self.infos = [], []

    def warning(self, msg, items=None):
        self.warnings.append(msg)

    def info(self, msg, items=None):
        self.infos.append(msg)


def _nebula():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    neb = 0.08 + 0.25 * np.exp(-(((xx - 210) / 90) ** 2 + ((yy - 140) / 60) ** 2))
    return np.stack([neb * 1.1, neb * 0.8, neb * 0.9], axis=2).astype(np.float32)


def _picture():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    stars = np.zeros((H, W), np.float32)
    for x, y, a in STARS:
        stars += a * np.exp(-0.5 * ((xx - x) ** 2 + (yy - y) ** 2) / SIG ** 2)
    neb = _nebula()
    img = 1 - (1 - neb) * (1 - np.clip(stars, 0, 1)[..., None])
    img += RNG.normal(0, 0.003, img.shape).astype(np.float32)
    return np.clip(img, 0, 1).astype(np.float32)


def _on_stars(img, m=None):
    """The picture at the stars' centres: all of them, or the star-shaped ones a measurement found."""
    pts = [(x, y) for x, y, ok in zip(m["x"], m["y"], m["starlike"], strict=True) if ok] if m else [(x, y) for x, y, _ in STARS]
    return np.array([img[int(round(y)), int(round(x))].mean() for x, y in pts])


def test_mode_of():
    assert L.mode_of(None) == "off" and L.mode_of(False) == "off" and L.mode_of("Classic") == "classic"
    warned = []
    assert L.mode_of("magic", warned.append) == "off" and warned


def test_classic_removes_stars_and_screens_back():
    img = _picture()
    valid = np.ones((H, W), bool)
    m = measure_stars(img, valid, None)
    starless, n = L.classic(img, m)
    assert n >= 20
    before = _on_stars(img, m) - _on_stars(_nebula(), m)
    after = _on_stars(starless, m) - _on_stars(_nebula(), m)
    assert np.median(after) < 0.15 * np.median(before)            # the stars are gone ...
    assert np.all(starless <= img + 1e-6)                          # ... nothing got brighter ...
    far = np.ones((H, W), bool)                                    # ... and the nebula away from them is untouched
    for x, y, _ in STARS:
        far[max(0, int(y) - 35):int(y) + 36, max(0, int(x) - 35):int(x) + 36] = False
    assert np.abs(starless - img)[far].max() < 1e-4
    st = L.stars_only(img, starless)
    assert st.min() >= 0 and np.abs(L.screen(starless, st) - img).max() < 1e-4


def test_make_with_classic_writes_both_layers(tmp_path):
    img = _picture()
    valid = np.ones((H, W), bool)
    m = measure_stars(img, valid, None)
    rep = Rep()
    info, images = L.make(img, valid, "natural", m, {"star_layers": "classic"}, None, tmp_path, rep)
    assert info["engine"] == "classic" and info["look"] == "natural" and info["stars_removed"] >= 20
    for name in ("starless.tif", "stars.tif", "starless.jpg", "stars.jpg"):
        assert (tmp_path / "finished" / name).is_file()
    back = L.screen(L._read_tiff(layout.at(tmp_path, "finish/starless.tif")), L._read_tiff(layout.at(tmp_path, "finish/stars.tif")))
    assert np.abs(back - img).max() < 2e-3                          # 16-bit rounding only


STANDIN = r'''
import sys, cv2, numpy as np
src, dst = sys.argv[1], sys.argv[2]
img = cv2.imread(src, cv2.IMREAD_UNCHANGED)
out = cv2.GaussianBlur(img, (0, 0), 6)      # a crude "starless" picture
cv2.imwrite(dst, np.minimum(out, img))
'''


def test_starnet_used_when_found(tmp_path):
    exe = make_program(tmp_path / "starnet++", STANDIN)
    img = _picture()
    valid = np.ones((H, W), bool)
    rep = Rep()
    info, _ = L.make(img, valid, "natural", None, {"star_layers": "auto", "starnet_path": exe}, None,
                     tmp_path, rep)
    assert info["engine"] == "starnet" and info["starnet"] == exe and not rep.warnings
    starless = L._read_tiff(layout.at(tmp_path, "finish/starless.tif"))
    assert np.median(_on_stars(starless)) < np.median(_on_stars(img))


def test_missing_or_failing_starnet_falls_back(tmp_path):
    img = _picture()
    valid = np.ones((H, W), bool)
    m = measure_stars(img, valid, None)
    rep = Rep()
    info, _ = L.make(img, valid, "natural", m, {"star_layers": "starnet", "starnet_path": str(tmp_path / "none")},
                     None, tmp_path, rep)
    assert info["engine"] == "classic" and any("not found" in w for w in rep.warnings)
    bad = make_program(tmp_path / "starnet2", "import sys\nsys.exit(3)\n")
    rep = Rep()
    info, _ = L.make(img, valid, "natural", m, {"star_layers": "auto", "starnet_path": bad}, None, tmp_path, rep)
    assert info["engine"] == "classic" and any("StarNet failed" in w for w in rep.warnings)


def test_find_starnet_in_library_tools(tmp_path):
    d = tmp_path / "_tools" / "StarNetv2CLI_Win"
    d.mkdir(parents=True)
    (d / "starnet++.exe").write_bytes(b"")
    assert L.find_starnet({}, tmp_path) == str(d / "starnet++.exe")


def test_finish_writes_the_layers_only_when_on(tmp_path):
    import copy
    import json

    from astrocore import defaults, finish, render
    from astrocore.events import Reporter

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    lin = np.zeros((H, W), np.float32)
    for x, y, a in STARS:
        lin += 40 * a * np.exp(-0.5 * ((xx - x) ** 2 + (yy - y) ** 2) / SIG ** 2)
    rgb = (np.repeat(lin[..., None], 3, axis=2) + RNG.normal(0, 0.05, (H, W, 3))) * 1e-3 + 0.02
    src = tmp_path / "combined_float32.tif"
    render.write_float(src, rgb.astype(np.float32))
    settings = copy.deepcopy(defaults.DEFAULTS)
    settings["finish"].update(looks=["natural"], crop="none", chart=False)
    settings["platesolve"]["enabled"] = False
    finish.finish_one(src, tmp_path / "off", settings, Reporter("test"), None)
    assert json.loads(layout.at(tmp_path / "off", "finish/report.json").read_text())["star_layers"] is None
    assert not layout.at(tmp_path / "off", "starless.tif").exists()
    settings["finish"]["star_layers"] = "classic"
    finish.finish_one(src, tmp_path / "on", settings, Reporter("test"), None)
    on = json.loads(layout.at(tmp_path / "on", "finish/report.json").read_text())["star_layers"]
    assert on["engine"] == "classic" and on["look"] == "natural" and on["stars_removed"] >= 10
    assert layout.at(tmp_path / "on", "starless.tif").is_file() and layout.at(tmp_path / "on", "stars.tif").is_file()
    said = []
    assert finish.resolve_options({**defaults.DEFAULTS["finish"], "star_layers": "ml"},
                                  said.append)["star_layers"] == "off" and said
