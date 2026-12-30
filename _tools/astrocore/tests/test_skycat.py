import sys
from pathlib import Path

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
