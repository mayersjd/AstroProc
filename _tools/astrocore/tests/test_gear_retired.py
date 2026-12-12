"""Retired gear (#215): kept in the gear file for old results, left out of setups() and of
automatic matching, still used through a folder assignment or by name (--gear-setup)."""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import gear as G  # noqa: E402

GEAR = {"version": 1,
        "cameras": [{"name": "Canon EOS 20D", "kind": "dslr", "exif": ["Canon EOS 20D"], "pixel_um": 6.4,
                     "pixels": [3504, 2336]},
                    {"name": "Old 350D", "kind": "dslr", "exif": ["Canon EOS 350D DIGITAL"], "pixel_um": 6.4,
                     "pixels": [3456, 2304]}],
        "optics": [{"name": "Mak 90", "kind": "telescope", "focal_mm": 1250.0, "aperture_mm": 90},
                   {"name": "200 mm lens", "kind": "lens", "focal_mm": 200}],
        "accessories": [{"name": "Reducer 0.63x", "kind": "reducer", "factor": 0.63}],
        "mounts": [], "filters": [],
        "setups": [{"name": "Mak", "camera": "Canon EOS 20D", "optic": "Mak 90"},
                   {"name": "Mak reduced", "camera": "Canon EOS 20D", "optic": "Mak 90",
                    "accessories": ["Reducer 0.63x"]},
                   {"name": "20D lens", "camera": "Canon EOS 20D", "optic": "200 mm lens"},
                   {"name": "350D lens", "camera": "Old 350D", "optic": "200 mm lens"}],
        "folders": {"/captures/old": "Mak reduced"}}


def _gear(**retire):
    g = copy.deepcopy(GEAR)
    for part, names in retire.items():
        for x in g[part]:
            if x["name"] in names:
                x["retired"] = True
    return G.normalise(g)


def test_nothing_retired_changes_nothing():
    g = _gear()
    assert [s.name for s in G.setups(g)] == ["Mak", "Mak reduced", "20D lens", "350D lens"]
    assert not any(s.retired for s in G.setups(g))
    assert G.match(g, "Canon EOS 20D").how == G.BY_SCALE


def test_retired_setup_is_left_out_but_kept():
    g = _gear(setups=["Mak reduced"])
    assert [s.name for s in G.setups(g)] == ["Mak", "20D lens", "350D lens"]
    assert [s.name for s in G.setups(g, retired=True)] == ["Mak", "Mak reduced", "20D lens", "350D lens"]
    m = G.match(g, "Canon EOS 20D")                   # one telescope setup left: no choice by scale
    assert m.setup.name == "Mak" and m.how == "only setup"
    assert G.match(g, "Canon EOS 20D", 790) is None    # the reducer's focal length no longer picks it
    r = G.resolve(g, "Mak reduced")                    # --gear-setup NAME still finds it
    assert r is not None and r.retired and r.to_dict()["retired"] is True


def test_folder_assignment_still_uses_a_retired_setup():
    g = _gear(setups=["Mak reduced"])
    m = G.match(g, "Canon EOS 20D", folder="/captures/old/M 42/2026-01-05")
    assert m.how == "folder" and m.setup.name == "Mak reduced" and m.setup.retired


def test_retired_camera_or_optic_retires_its_setups():
    g = _gear(cameras=["Old 350D"])
    assert "350D lens" not in [s.name for s in G.setups(g)]
    assert G.is_retired(g, "350D lens") and not G.is_retired(g, "20D lens")
    assert G.match(g, "Canon EOS 350D DIGITAL", 200) is None
    g = _gear(optics=["200 mm lens"])
    assert [s.name for s in G.setups(g)] == ["Mak", "Mak reduced"]
    assert G.match(g, "Canon EOS 20D", 200) is None    # a lens frame matches nothing now


def test_retired_accessory_or_filter_leaves_setups_alone():
    g = _gear(accessories=["Reducer 0.63x"])
    assert "Mak reduced" in [s.name for s in G.setups(g)]


def test_file_round_trip_and_validation(tmp_path):
    g = _gear(setups=["Mak reduced"])
    g["cameras"][0]["retired"] = False                 # an unticked box is not written
    p = G.save(g, tmp_path / "astro_gear.json")
    back = G.load(p)
    assert back["setups"][1]["retired"] is True and "retired" not in back["cameras"][0]
    bad = copy.deepcopy(back)
    bad["optics"][0]["retired"] = "yes"
    assert any("retired must be true or false" in x for x in G.validate(bad))
