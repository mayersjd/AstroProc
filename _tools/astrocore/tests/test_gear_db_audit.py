"""Sanity checks on the built-in gear database (see the gear DB audit)."""
import json
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "astrocore" / "data" / "gear_db.json"
BAD_HOSTS = ("scribd.com", "menu-filler", "wp-json")


def _entries():
    d = json.loads(DB.read_text(encoding="utf8"))
    for part in ("cameras", "optics", "accessories", "filters", "mounts"):
        for e in d[part]:
            yield part, e


def test_unique_names_and_sources():
    seen = set()
    for part, e in _entries():
        assert (part, e["name"]) not in seen
        seen.add((part, e["name"]))
        assert e.get("source"), e["name"]
        assert not any(b in e["source"] for b in BAD_HOSTS), e["name"]
        assert isinstance(e.get("verified"), bool), e["name"]


def test_pixel_pitch_matches_sensor():
    for part, e in _entries():
        if part == "cameras" and e.get("pixels") and e.get("sensor_mm") and e.get("pixel_um"):
            pitch = e["sensor_mm"][0] / e["pixels"][0] * 1000
            assert abs(pitch / e["pixel_um"] - 1) < 0.06, e["name"]


def test_backfocus_is_positive_where_given():
    import json
    from astrocore import gear
    db = json.load(open(gear.__file__.replace("gear.py", "data/gear_db.json")))
    for a in db["accessories"]:
        if "backfocus_mm" in a:
            assert a["backfocus_mm"] > 0, a["name"]
            assert a["kind"] in ("reducer", "flattener", "corrector"), a["name"]


def test_focal_ratios_match_focal_length_and_aperture():
    """A slip in one of the three numbers shows here (#1283)."""
    for part, e in _entries():
        if part == "optics":
            ratio = e.get("f_ratio") or e.get("f_number")
            assert abs(e["focal_mm"] / e["aperture_mm"] / ratio - 1) < 0.02, e["name"]


def test_the_makers_asked_for_are_there():
    names = [e["name"] for part, e in _entries() if part == "optics"]
    for maker in ("Askar", "Takahashi", "Vixen", "Meade", "Sharpstar", "SVBONY"):
        assert sum(n.startswith(maker + " ") for n in names) >= 5, maker
    assert sum("Dobsonian" in n for n in names) >= 15
