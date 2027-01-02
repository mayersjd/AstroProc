"""Mars across nights (nights.py): results of three nights, with the disc's size, the axis's direction in
the picture and the central meridian changing, put on the planet's longitude and combined; against a
known answer (an albedo map rendered for each night, lit by the Sun from the ephemeris).
`python -m pytest tests/test_nights.py`."""
from __future__ import annotations

import datetime as dt
import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planetproc import cli, derotate, nights as N  # noqa: E402
from astrocore import planets  # noqa: E402
from astrocore.lucky import sources  # noqa: E402
from astrocore.lucky.imgutil import to_uint16  # noqa: E402
from astrocore import layout  # noqa: E402

SIZE = 220
UTC = dt.timezone.utc
NIGHTS = [  # (time, disc diameter px, the axis's direction in the picture, deg)
    (dt.datetime(2026, 12, 10, 3, 0, tzinfo=UTC), 170.0, 70.0),
    (dt.datetime(2026, 12, 11, 4, 30, tzinfo=UTC), 176.0, 100.0),
    (dt.datetime(2026, 12, 13, 2, 0, tzinfo=UTC), 160.0, 40.0),
]
K = 0.8


def albedo_map(w=720, seed=4):
    """Mars made up: albedo 0.2-1 in features of several sizes; east longitude across, north up."""
    rng = np.random.default_rng(seed)
    h = w // 2
    m = np.zeros((h, w), np.float32)
    for s, a in ((40, 1.0), (14, 0.5), (5, 0.25)):
        n = cv2.GaussianBlur(rng.normal(0, 1, (h, w * 2)).astype(np.float32), (0, 0), s)[:, w // 2: w // 2 + w]
        m += a * n / n.std()
    return np.clip(0.6 + 0.12 * m, 0.2, 1.0)


def sample_map(M, lon_w, lat):
    h, w = M.shape
    x = ((2 * math.pi - lon_w) % (2 * math.pi)) / (2 * math.pi) * w - 0.5
    y = (math.pi / 2 - lat) / math.pi * h - 0.5
    return cv2.remap(np.hstack([M, M, M]), (x + w).astype(np.float32), y.astype(np.float32), cv2.INTER_LINEAR,
                     borderMode=cv2.BORDER_REFLECT)


def render(M, when, D, pole, seed):
    """The night's picture: each pixel's point on the globe (as seen at `when`, its axis at `pole` in the
    picture), its albedo, lit by Minnaert's law with the Sun where the ephemeris puts it."""
    disc = {"cx": SIZE / 2 + 3.3, "cy": SIZE / 2 - 2.1, "major": D, "minor": D, "angle_deg": 0.0, "diameter": D}
    g = derotate.globe(disc, "Mars", when.timestamp())
    cm = planets.central_meridian("Mars", when, "longitude")
    sun = N.sun_geometry("Mars", when)
    inside, lam, lat, mu = N.view_to_body((SIZE, SIZE), g, pole)
    ls, lo = math.radians(sun["lat_deg"]), math.radians(sun["off_deg"])
    mu0 = np.cos(lat) * math.cos(ls) * np.cos(lam - lo) + np.sin(lat) * math.sin(ls)
    a = sample_map(M, math.radians(cm) - lam, lat)
    img = np.where(inside & (mu0 > 0), a * np.clip(mu0, 0, 1) ** K * np.clip(mu, 1e-3, 1) ** (K - 1), 0.0)
    img = cv2.GaussianBlur(img.astype(np.float32), (0, 0), 1.2)
    img = img + np.random.default_rng(seed).normal(0, 0.004, img.shape) + 0.02
    return np.clip(img, 0, None).astype(np.float32)


def write(folder: Path, img, when, pole, planet="Mars"):
    """A result folder as planetproc leaves one: stack_linear.tif, report.json (derotated: the axis)."""
    folder.mkdir(parents=True)
    sources.imwrite(folder / "stack_linear.tif", to_uint16(np.clip(img / np.percentile(img, 99.95) * 0.9, 0, 1)))
    rep = {"planet": planet, "start_utc": when.strftime("%Y-%m-%dT%H:%M:%SZ"), "duration_s": 0,
           "linear": {"stack": "stack_linear.tif", "scale": 1.0}}
    if pole is not None:
        rep["derotated"] = {"time_utc": when.strftime("%Y-%m-%dT%H:%M:%SZ"), "pole_deg": pole, "limb_darkening_k": K}
    (folder / "report.json").write_text(json.dumps(rep))
    return folder


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    d = tmp_path_factory.mktemp("nights")
    M = albedo_map()
    folders = [write(d / f"night{i}", render(M, when, D, pole, i), when, pole if i != 2 else None)
               for i, (when, D, pole) in enumerate(NIGHTS)]          # the third night wasn't derotated
    return M, folders


def test_a_point_goes_to_the_globe_and_back():
    g = {"cx": 101.0, "cy": 97.0, "R": 80.0, "q": 0.994, "tilt_deg": 18.0}
    inside, lam, lat, mu = N.view_to_body((200, 200), g, 63.0)
    x, y, mu2 = N.body_to_view(g, 63.0, lam, lat)
    yy, xx = np.mgrid[0:200, 0:200]
    m = inside & (mu > 0.05)
    assert np.abs(x[m] - xx[m]).max() < 1e-3 and np.abs(y[m] - yy[m]).max() < 1e-3
    assert np.abs(mu2[m] - mu[m]).max() < 1e-6


def test_the_nights_combine_on_the_planets_longitude(made):
    M, folders = made
    nights = [N.read_night(f) for f in folders]
    picture, tgt, rep = N.combine(nights, log=lambda *_: None)
    assert rep["target"] == "night1"                       # the biggest disc with an axis
    lines = {ln["name"]: ln for ln in rep["nights"]}
    assert all(ln["used"] for ln in lines.values())
    assert abs((lines["night2"]["pole_deg"] - 40.0 + 180) % 360 - 180) <= 3    # searched
    assert abs(lines["night0"]["pole_deg"] - 70.0) <= 3 and abs(lines["night0"]["longitude_nudge_deg"]) <= 1
    assert all(abs(ln["gain"] - 1) < 0.08 for ln in lines.values())
    assert [n["side"] for n in nights] == [1.0, 1.0, 1.0]
    inside, lam, lat, _mu = tgt["_body"]
    truth = sample_map(M, math.radians(tgt["cm"]) - lam, lat)
    seen = tgt["_wsum"] > 0.5
    assert seen.sum() > 1.15 * (tgt["_w"] > 0.5).sum()     # the other nights add ground the target saw poorly
    assert np.corrcoef(tgt["_albedo_all"][seen], truth[seen])[0, 1] > 0.97
    night_side = inside & (picture < 1e-6)
    assert night_side.sum() > 100                          # lit as the target night was: its night side dark


def test_the_map_matches_the_planet(made):
    M, folders = made
    nights = [N.read_night(f) for f in folders]
    _picture, tgt, rep = N.combine(nights, log=lambda *_: None)
    mp = N.planet_map(nights, tgt, rep)
    h, w = mp.shape
    truth = cv2.resize(M, (w, h), interpolation=cv2.INTER_AREA)
    lat = 90 - (np.arange(h) + 0.5) * 180 / h
    ok = (mp > 0) & (np.abs(lat)[:, None] < 60)
    assert ok.mean() > 0.3
    assert np.corrcoef(mp[ok], truth[ok])[0, 1] > 0.9


def test_the_command_writes_the_picture_and_map(made, tmp_path):
    _M, folders = made
    out = tmp_path / "out"
    assert cli.main(["nights", *[str(f) for f in folders], "--out", str(out)]) == 0
    for name in ("finished/final.png", "finished/final.tif", "linear/stack_linear.tif", "finished/map.png", "linear/map_linear.tif", "details/report.json"):
        assert (out / name).is_file(), name
    rep = json.loads(layout.at(out, "report.json").read_text())
    assert rep["command"] == "nights" and rep["nights"]["target"] == "night1"


def test_what_cant_be_combined_is_refused(made, tmp_path):
    M, folders = made
    assert cli.main(["nights", str(folders[0]), "--out", str(tmp_path / "a")]) != 0           # one night
    no_axis = [write(tmp_path / f"n{i}", render(M, when, D, pole, i), when, None)
               for i, (when, D, pole) in enumerate(NIGHTS[:2])]
    assert cli.main(["nights", *map(str, no_axis), "--out", str(tmp_path / "b")]) != 0     # none derotated
    jup = write(tmp_path / "jupiter", render(M, *NIGHTS[0][:3], 0), NIGHTS[0][0], 70.0, planet="Jupiter")
    assert cli.main(["nights", str(folders[0]), str(jup), "--out", str(tmp_path / "c")]) != 0
