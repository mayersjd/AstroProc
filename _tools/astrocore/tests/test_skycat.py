import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import skycat  # noqa: E402
from astrocore.platesolve import WCS  # noqa: E402


@pytest.mark.parametrize("name,expect", [
    ("M42 - Great Orion Nebula", "M 42"), ("M 31", "M 31"), ("Messier 45", "M 45"),
    ("NGC7000 North America", "NGC 7000"), ("ngc 2237", "NGC 2237"), ("IC434", "IC 434"),
    ("Andromeda Galaxy", "M 31"), ("Horsehead Nebula", "B 33"), ("Barnard 33 test", "B 33"), ("Melotte 111 - Coma", "Mel 111"), ("Rosette Nebula 2024", "NGC 2238"),
])
def test_find(name, expect):
    assert skycat.find(name).designation == expect


def test_every_object_is_found_by_its_own_name():
    """The planner lists objects by these names, and plans the one picked by its name (#1468)."""
    other = [(o.designation, getattr(skycat.find(o.designation), "name", None)) for o in skycat.catalogue()
             if skycat.find(o.designation) != o]
    assert [x for x in other if x[1] is None] == []
    assert len(other) < 5, other
    lmc = skycat.find("ESO056-115")
    assert "Large Magellanic Cloud" in lmc.common and skycat.find("ESO 056-115 Large Magellanic Cloud") == lmc
    assert skycat.find("UGC 5470 Leo I").name == skycat.find("ugc5470").name == "UGC 5470"
    assert skycat.find("IC0080 NED02").name == "IC0080 NED02" and skycat.find("IC 80 NED02 test").designation == "IC 80"


def test_find_nothing():
    assert skycat.find("Orion") is None and skycat.find("") is None and skycat.find("Jupiter") is None


def test_the_sample_nebula_has_a_place():
    """The sample library's made-up nebula, in its real star field (#1425); the catalogue itself doesn't have it."""
    o = skycat.find("NGC 9999 - Sample Nebula")
    assert (o.ra, o.dec, o.label) == (105.0, 35.0, "NGC 9999 Sample Nebula")
    assert o not in skycat.catalogue()


def test_catalogue_size_and_positions():
    cat = skycat.catalogue()
    assert len(cat) > 12000
    m42 = skycat.find("M42")
    assert (m42.ra, m42.dec) == pytest.approx((83.82, -5.39), abs=0.02)
    assert m42.kind == "cluster with nebula" and "Great Orion Nebula" in m42.common


def test_in_field_orientation():
    """M 31 field, 10"/px, north up: M 32 lies south (below) and a little east (left) of M 31's
    centre; M 110 north-west (up, right)."""
    m31 = skycat.find("M31")
    s = 10 / 3600
    w = WCS(m31.ra, m31.dec, 700.5, 500.5, [[-s, 0], [0, -s]])
    objs = {o["obj"].designation: o for o in skycat.in_field(w, (1000, 1400))}
    assert {"M 31", "M 32", "M 110"} <= set(objs)
    assert objs["M 32"]["y"] > objs["M 31"]["y"] and objs["M 32"]["x"] > 600
    assert objs["M 110"]["y"] < objs["M 31"]["y"] and objs["M 110"]["x"] > objs["M 31"]["x"]
    # M 31's major axis at PA 35 (east of north): on this picture 90 + 35 = 125 deg from +x
    assert objs["M 31"]["angle_deg"] == pytest.approx(125, abs=1)
    first = list(objs)[0]
    assert first.startswith("M ")                           # Messier objects first


@pytest.mark.parametrize("mirrored", [False, True])
@pytest.mark.parametrize("turned", [0.0, 70.0, 200.0])
def test_an_ellipse_lies_along_the_galaxy(turned, mirrored):
    """Two points 20' from M 31's middle along its catalogued major axis, put on the picture by the solution itself: the
    ellipse's angle goes through both, on a picture turned and mirrored any way, and its size is the catalogue's (#1699)."""
    m31 = skycat.find("M31")
    s, t = 10 / 3600, np.radians(turned)
    cd = np.array([[-s, 0], [0, -s]]) @ np.array([[np.cos(t), -np.sin(t)], [np.sin(t), np.cos(t)]])
    if mirrored:
        cd = cd @ np.diag([-1.0, 1.0])
    w = WCS(m31.ra, m31.dec, 700.5, 500.5, cd.tolist())
    o = next(o for o in skycat.in_field(w, (1000, 1400)) if o["obj"].designation == "M 31")
    pa, far = np.radians(m31.pa_deg), 20 / 60
    ends = w.world2pix(np.array([[m31.ra + k * far * np.sin(pa) / np.cos(np.radians(m31.dec)), m31.dec + k * far * np.cos(pa)]
                                 for k in (-1, 1)]))
    dx, dy = ends[1] - ends[0]
    off = (o["angle_deg"] - np.degrees(np.arctan2(-dy, dx)) + 90) % 180 - 90
    assert abs(off) < 1.0, (o["angle_deg"], off)
    assert o["maj_px"] == pytest.approx(m31.maj_arcmin * 6, rel=0.01) and o["min_px"] == pytest.approx(m31.min_arcmin * 6, rel=0.01)


def test_objects_near_the_corners_are_found():
    """Every catalogue object that the solution puts on a picture 14 degrees wide is in the list, and no other (#1699)."""
    w = WCS(187.7, 12.4, 1000.5, 700.5, [[-25 / 3600, 0], [0, -25 / 3600]])
    near = [o for o in skycat.catalogue() if abs(o.dec - 12.4) < 20 and abs(o.ra - 187.7) < 25]
    xy = w.world2pix(np.array([[o.ra, o.dec] for o in near]))
    on = {o.designation for o, (x, y) in zip(near, xy, strict=True) if 0 <= x < 2000 and 0 <= y < 1400 and o.messier}
    got = {o["obj"].designation for o in skycat.in_field(w, (1400, 2000), max_objects=5000) if o["obj"].messier}
    assert got == on and len(on) > 10
