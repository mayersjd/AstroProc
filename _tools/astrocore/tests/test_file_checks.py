"""Hand-edited gear and site files checked field by field, each problem with its place in the file (#228)."""
import json
from pathlib import Path

import pytest

from astrocore import gear, site

TOOLS = Path(__file__).resolve().parents[2]


def _gear(**over):
    g = {"version": 1,
         "cameras": [{"name": "ASI 533MC Pro", "pixel_um": 3.76, "sensor_mm": [11.31, 11.31], "colour": True,
                      "exif": ["ZWO ASI533MC Pro"]}],
         "optics": [{"name": "RedCat 51", "kind": "telescope", "focal_mm": 250, "aperture_mm": 51}],
         "accessories": [], "filters": [{"name": "L-eXtreme", "kind": "narrowband", "range_nm": [490, None]}],
         "mounts": [{"name": "AM5", "kind": "equatorial", "tracking": True, "payload_kg": None}],
         "setups": [{"name": "RedCat", "camera": "ASI 533MC Pro", "optic": "RedCat 51", "locked": True}],
         "folders": {"D:/Astro/M 42": "RedCat"}}
    g.update(over)
    return g


def test_a_good_gear_file_has_nothing_to_say():
    assert gear.file_problems(_gear()) == {"errors": [], "unknown": []}
    sample = json.loads((TOOLS / "sample_data" / "sample_gear.json").read_text(encoding="utf-8"))
    assert gear.file_problems(sample) == {"errors": [], "unknown": []}


def test_every_entry_of_the_built_in_list_passes():
    db = gear.database()
    found = gear.file_problems({part: db[part] for part in gear.PARTS})
    assert found == {"errors": [], "unknown": []}


def test_a_wrong_type_is_named_with_its_place():
    g = _gear()
    g["cameras"][0]["pixel_um"] = "3.76um"
    g["cameras"][0]["sensor_mm"] = [11.31]
    g["setups"][0]["locked"] = "yes"
    errors = gear.file_problems(g)["errors"]
    assert 'cameras, entry 1 (ASI 533MC Pro): pixel_um is "3.76um", should be a number' in errors
    assert "cameras, entry 1 (ASI 533MC Pro): sensor_mm is [11.31], should be two numbers, [width, height]" in errors
    assert 'setups, entry 1 (RedCat): locked is "yes", should be true or false' in errors


def test_an_unknown_key_is_reported_apart_from_the_errors():
    g = _gear(extra=1)
    g["optics"][0]["focal_lenght_mm"] = 250
    found = gear.file_problems(g)
    assert not found["errors"]
    assert found["unknown"] == ["top level: 'extra' is not a part of the gear file (not used)",
                                "optics, entry 1 (RedCat 51): 'focal_lenght_mm' is not an optic field (not used)"]
    g["accessories"] = [{"name": "Reducer", "factor": 0.8, "spacing": 55}]
    assert "accessories, entry 1 (Reducer): 'spacing' is not an accessory field (not used)" in \
        gear.file_problems(g)["unknown"]


def test_comment_keys_are_left_alone():
    g = _gear(_comment="mine")
    g["cameras"][0]["_note"] = "bought 2024"
    assert gear.file_problems(g) == {"errors": [], "unknown": []}


def test_entries_load_would_drop_are_reported():
    g = _gear(optics={"name": "RedCat 51"})
    g["cameras"].append({"kind": "dslr"})
    g["cameras"].append("Canon")
    errors = gear.file_problems(g)["errors"]
    assert 'optics: should be a list [...] of entries, not {"name": "RedCat 51"} (left out)' in errors
    assert "cameras, entry 2: has no name, so it is left out" in errors
    assert 'cameras, entry 3: is "Canon", not an entry {...} (left out)' in errors


def test_folders_and_version():
    errors = gear.file_problems(_gear(version="1", folders={"D:/x": 3}))["errors"]
    assert 'top level: version is "1", not a whole number' in errors
    assert "folders, D:/x: the setup is 3, should be a setup's name" in errors


def test_impossible_values_come_from_validate_once_the_types_are_right():
    g = _gear()
    g["optics"][0]["focal_mm"] = -250
    g["setups"][0]["optic"] = "Esprit"
    errors = gear.file_problems(g)["errors"]
    assert "optic RedCat 51: needs a focal length" in errors
    assert "setup RedCat: optic 'Esprit' is not in your optics" in errors


def test_read_problems_from_disk(tmp_path):
    f = tmp_path / "astro_gear.json"
    assert gear.read_problems(f) == {"errors": [], "unknown": []}
    f.write_text(json.dumps(_gear(extra=1)), encoding="utf-8")
    assert gear.read_problems(f)["unknown"]
    f.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError):
        gear.read_problems(f)


# ---------------------------------------------------------------- the site file

def _sites(*sites, locked=None, **over):
    d = {"version": 2, "locked": locked, "sites": list(sites)}
    d.update(over)
    return d


HOME = {"name": "Home", "latitude": 51.4779, "longitude": -0.0015, "elevation_m": 45.0, "timezone": "Europe/London"}


def test_a_good_site_file_has_nothing_to_say():
    assert site.file_problems(_sites(HOME)) == {"errors": [], "unknown": []}
    example = json.loads((TOOLS / "astro_site.example.json").read_text(encoding="utf-8"))
    assert site.file_problems(example) == {"errors": [], "unknown": []}
    assert site.file_problems({**HOME, "timezone": "UTC+2"}) == {"errors": [], "unknown": []}    # version 1


def test_site_types_unknown_keys_and_impossible_values():
    bad = {"name": "Dark", "latitude": 95, "longitude": 10, "timezone": "Mars/Olympus", "elev": 300}
    found = site.file_problems(_sites({**HOME, "elevation_m": "45 m"}, bad, extra=1))
    assert 'sites, entry 1 (Home): elevation_m is "45 m", should be a number' in found["errors"]
    assert any(e.startswith("sites, entry 2 (Dark): latitude 95") and "outside -90 to 90" in e for e in found["errors"])
    assert any(e.startswith("sites, entry 2 (Dark): timezone 'Mars/Olympus' is not a time zone") for e in found["errors"])
    assert found["unknown"] == ["top level: 'extra' is not a part of the site file (not used)",
                                "sites, entry 2 (Dark): 'elev' is not a site field (not used)"]


def test_a_mistyped_position_is_never_shown():
    found = site.file_problems(_sites({**HOME, "latitude": "51.4779"}))
    assert found["errors"] == ["sites, entry 1 (Home): latitude is text, should be a number"]
    assert "51.4" not in json.dumps(found)


def test_the_list_level_checks():
    assert site.file_problems(_sites(HOME, locked="Trip"))["errors"] == ["the locked site 'Trip' is not in the list"]
    assert site.file_problems(_sites(HOME, locked=3))["errors"] == \
        ["top level: locked is 3, should be a site's name or null"]
    assert site.file_problems({"sites": {"Home": HOME}})["errors"][0].startswith("sites: should be a list")


def test_load_all_names_the_place(tmp_path):
    f = tmp_path / "astro_site.json"
    f.write_text(json.dumps(_sites(HOME, {**HOME, "name": "Trip", "longitude": "east"})), encoding="utf-8")
    with pytest.raises(ValueError, match=r"sites, entry 2 \(Trip\): longitude is text, should be a number"):
        site.load_all(f)
    assert site.read_problems(tmp_path / "none.json") == {"errors": [], "unknown": []}
