"""The sunspot report (#322) on a made-up Sun: spots and groups counted, and where they lie."""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import solarproc  # noqa: E402,F401  (finds astrocore next to it)
from astrocore import disks  # noqa: E402
from astrocore.lucky import synthetic  # noqa: E402
from solarproc import finish as F  # noqa: E402
from solarproc import spots as SP  # noqa: E402

B0, L0, ROT = 5.0, 120.0, 25.0


def _on_stack(lat, cmd, r, rot=ROT, b0=B0):
    """Where a point on the Sun sits on a stack that has to be turned rot counter-clockwise for north up:
    offsets from the disc's centre in radii (x right, y down)."""
    la, lo, b = math.radians(lat), math.radians(cmd), math.radians(b0)
    x = math.cos(la) * math.sin(lo)                                   # west
    y = math.sin(la) * math.cos(b) - math.cos(la) * math.cos(lo) * math.sin(b)   # north
    xd, yd = x, -y                                                    # north up, y down
    a = math.radians(rot)
    return xd * math.cos(a) - yd * math.sin(a), xd * math.sin(a) + yd * math.cos(a)


def _sun(groups, r=300, size=700, seed=1):
    """A made-up Sun with spots at (lat, cmd, radius in radii, umbral depth)."""
    spots = [(*_on_stack(lat, cmd, r), sr, depth) for lat, cmd, sr, depth in groups]
    c = size / 2
    return synthetic.sun(size, size, c, c, r, granulation=0.03, spots=spots, seed=seed)


def test_heliographic_is_the_inverse_of_the_projection():
    for lat, cmd in ((0, 0), (20, -35), (-40, 60), (75, 10), (-10, -80)):
        dx, dy = _on_stack(lat, cmd, 1.0)
        got = SP.heliographic(dx * 200, dy * 200, 200, ROT, B0, L0)
        assert abs(got["lat_deg"] - lat) < 1e-6 and abs(got["cmd_deg"] - cmd) < 1e-6
        assert abs(got["lon_deg"] - (L0 + cmd) % 360) < 1e-6
    # the disc's centre is at B0 on the central meridian; west of it is at a larger longitude
    assert abs(SP.heliographic(0, 0, 100, 0, B0, L0)["lat_deg"] - B0) < 1e-9
    assert SP.heliographic(30, 0, 100, 0, 0, L0)["cmd_deg"] > 0


def test_spots_groups_and_positions():
    # one group of two spots, a single spot, and a pore (no umbra): 3 groups, 4 spots, R = 34
    img = _sun([(15, -22, 0.012, 0.85), (12, -16, 0.010, 0.85), (-20, 30, 0.015, 0.9), (4, 2, 0.006, 0.3)])
    fit = disks.fit_limb(img)
    assert fit["ok"]
    rep = SP.report(img, fit, ROT, {"P_deg": 0.0, "B0_deg": B0, "L0_deg": L0})
    assert rep["ok"] and (rep["groups"], rep["spots"], rep["R"]) == (3, 4, 34), rep
    by_lat = sorted(rep["list"], key=lambda e: e["lat_deg"])
    for e, (lat, cmd, n) in zip(by_lat, ((-20, 30, 1), (4, 2, 1), (13.5, -19, 2)), strict=True):
        assert abs(e["lat_deg"] - lat) < 2.0 and abs(e["cmd_deg"] - cmd) < 2.5 and e["spots"] == n, e
    assert by_lat[0]["where"].startswith("S20W") and by_lat[2]["where"].startswith("N1")
    assert rep["list"][0]["number"] == 1 and rep["list"][0]["area_msh"] >= rep["list"][-1]["area_msh"]


def test_a_spotless_sun_and_no_limb():
    img = _sun([], seed=4)
    fit = disks.fit_limb(img)
    rep = SP.report(img, fit, ROT, {"B0_deg": B0, "L0_deg": L0})
    assert (rep["groups"], rep["spots"], rep["R"]) == (0, 0, 0), rep["list"]
    assert SP.report(img, {"ok": False})["ok"] is False


def test_positions_on_the_disc_without_the_suns_north():
    img = _sun([(10, 0, 0.012, 0.85)])
    fit = disks.fit_limb(img)
    rep = SP.report(img, fit, None, None)
    assert rep["groups"] == 1 and "disc" in rep["list"][0] and "lat_deg" not in rep["list"][0]
    assert rep["positions"].startswith("on the disc only")


def test_labels_land_on_the_groups_in_the_finished_picture():
    img = _sun([(15, -22, 0.012, 0.85), (-20, 30, 0.015, 0.9)])
    fit = disks.fit_limb(img)
    rep = SP.report(img, fit, ROT, {"B0_deg": B0, "L0_deg": L0})
    geo = {"fit": fit}
    for rot in (None, ROT):
        final, ro = F.orient_crop(img, geo, rot, 0.08)
        for e in rep["list"]:
            fx, fy = SP.to_final(e["x"], e["y"], fit, rot, ro.get("crop"))
            # the spot is the darkest thing within a few pixels of where it is said to land
            y0, x0 = int(round(fy)), int(round(fx))
            win = final[y0 - 4:y0 + 5, x0 - 4:x0 + 5]
            assert win.min() < 0.6 * float(np.median(final[final > 0.3])), (rot, e["number"])
        pic = SP.labelled(final, rep, fit, rot, ro.get("crop"))
        assert pic is not None and pic.dtype == np.uint8 and pic.shape[:2] == final.shape[:2]
