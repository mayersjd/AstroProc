"""Field flatness (#329, astrocore.flatness): synthetic star fields that are even, tilted toward one
corner or curved toward every corner, the pictures, and the stack report's entry."""
from __future__ import annotations

import json

import numpy as np

from astrocore import flatness

H, W = 900, 1350


def _field(kind: str = "flat", n: int = 600, seed: int = 1) -> np.ndarray:
    """A sky of n Gaussian stars whose width follows `kind`: even, growing toward the top-left, or
    growing with the distance from the centre."""
    rng = np.random.default_rng(seed)
    img = rng.normal(100, 3, (H, W)).astype(np.float32)
    yy, xx = np.mgrid[-12:13, -12:13]
    for _ in range(n):
        x, y = rng.uniform(20, W - 20), rng.uniform(20, H - 20)
        u, v = (x - W / 2) / (W / 2), (y - H / 2) / (H / 2)
        s = 1.4
        if kind == "tilt":
            s *= 1.2 - 0.125 * u - 0.125 * v
        elif kind == "curve":
            s *= 1 + 0.18 * (u * u + v * v)
        ix, iy = int(x), int(y)
        img[iy - 12:iy + 13, ix - 12:ix + 13] += rng.uniform(200, 2000) * np.exp(
            -((xx - (x - ix)) ** 2 + (yy - (y - iy)) ** 2) / (2 * s * s))
    return img


def test_even_field_names_nothing():
    m = flatness.measure(_field("flat"))
    assert m["ok"] and m["flat"]
    assert m["tilt"] < flatness.LIMIT and abs(m["curvature"]) < flatness.LIMIT
    assert m["verdict"].startswith("even")
    assert len(m["zones_fwhm_px"]) == flatness.GRID


def test_a_galaxy_in_one_part_is_named():
    """The knots of a galaxy were measured as stars 3.5 times as wide, and the field was "even ... within 262 %" (#1682)."""
    even = [[3.3, 3.4, 3.5, None, 3.3]] * 5
    assert flatness._verdict([], even) == "even: star size within 6 % across the field"
    galaxy = [list(row) for row in even]
    galaxy[2][1] = 11.9
    assert flatness._verdict([], galaxy).startswith("even: star size within 6 % across the field, but for 1 of its 20 parts, where")


def test_tilt_toward_a_corner():
    m = flatness.measure(_field("tilt"))
    assert m["ok"] and not m["flat"]
    assert m["tilt"] >= flatness.LIMIT and abs(m["curvature"]) < flatness.LIMIT
    assert m["tilt_toward"] == "the top-left"
    assert "toward the top-left" in m["verdict"] and "the bottom-right" in m["verdict"]
    assert m["zones_fwhm_px"][0][0] > m["zones_fwhm_px"][-1][-1]


def test_field_curvature_toward_every_corner():
    m = flatness.measure(_field("curve"))
    assert m["ok"] and not m["flat"]
    assert m["curvature"] >= flatness.LIMIT and m["tilt"] < flatness.LIMIT
    assert "corners" in m["verdict"] and "back focus" in m["verdict"]


def test_too_few_stars_or_too_little_field():
    assert not flatness.measure(_field("flat", n=10))["ok"]
    valid = np.zeros((H, W), bool)
    valid[: H // 3] = True
    m = flatness.measure(_field("flat"), valid)
    assert not m["ok"] and "covered" in m["note"]


def test_report_writes_pictures_and_json(tmp_path):
    rgb = np.repeat(_field("tilt")[..., None], 3, axis=2)
    m = flatness.report(tmp_path, rgb, None, "lights_1")
    assert m["ok"]
    assert sorted(p.split("/")[-1].split("\\")[-1] for p in m["images"]) == ["flatness.png",
                                                                             "flatness_corners.jpg"]
    from PIL import Image
    tile = Image.open(tmp_path / "details" / "flatness_corners.jpg")
    assert tile.size == (3 * flatness.TILE + 8,) * 2
    json.dumps(m)                                    # goes into report.json as it is
    assert flatness.message("lights_1", m).startswith("lights_1: field flatness: stars toward the top-left")


def test_report_never_raises(tmp_path):
    m = flatness.report(tmp_path, np.zeros((5, 5, 3), np.float32))
    assert not m["ok"] and m["images"] == []
