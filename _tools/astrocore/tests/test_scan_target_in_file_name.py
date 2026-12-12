"""A capture whose target is named only in its file name is found (#132): `Imaging/2026-01-10/Jupiter_0300.ser`
gave "Found 0 captures". A folder name still wins, and files that name no target are still left alone."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore.lucky import captures  # noqa: E402
from astrocore.lucky.sources import write_ser  # noqa: E402

PLANETS = {"Jupiter": [], "Saturn": [], "Mars": []}


def _ser(path: Path, n: int = 4):
    path.parent.mkdir(parents=True, exist_ok=True)
    write_ser(path, np.full((n, 24, 32), 1000, np.uint16))


def _ids(cat):
    return {c["id"]: c["target"] for c in cat["captures"]}


def test_a_target_named_only_in_the_file_name_is_found(tmp_path):
    night = tmp_path / "Imaging" / "2026-01-10"
    _ser(night / "Jupiter_0300.ser")
    _ser(night / "saturn-0410.ser")
    _ser(night / "capture_0500.ser")             # names no planet: not a capture
    _ser(night / "Jupiterish_0600.ser")          # a word of the name only, as for folders
    cat = captures.scan(tmp_path, PLANETS, probe_frames=False)
    assert _ids(cat) == {"Imaging/2026-01-10/Jupiter_0300": "Jupiter",
                         "Imaging/2026-01-10/saturn-0410": "Saturn"}
    c = next(c for c in cat["captures"] if c["target"] == "Jupiter")
    assert c["date"] == "2026-01-10" and c["output"].endswith(str(Path("Imaging", "2026-01-10", "Jupiter_0300")))


def test_the_folder_name_wins_over_the_file_name(tmp_path):
    _ser(tmp_path / "Jupiter" / "2026-01-10" / "Saturn_0300.ser")
    _ser(tmp_path / "Mars" / "Mars_0100.ser")
    cat = captures.scan(tmp_path, PLANETS, probe_frames=False)
    assert _ids(cat) == {"Jupiter/2026-01-10/Saturn_0300": "Jupiter", "Mars/Mars_0100": "Mars"}


def test_the_sun_and_the_moon_by_their_words(tmp_path):
    _ser(tmp_path / "2026-05-01" / "solar_0930.ser")
    _ser(tmp_path / "2026-05-01" / "moon_2130.ser")
    assert _ids(captures.scan(tmp_path, {"Sun": ["solar"]}, probe_frames=False)) == {"2026-05-01/solar_0930": "Sun"}
    assert _ids(captures.scan(tmp_path, {"Moon": ["lunar"]}, probe_frames=False)) == {"2026-05-01/moon_2130": "Moon"}


def test_name_target():
    assert captures.name_target("Jupiter_0300.ser", PLANETS) == "Jupiter"
    assert captures.name_target("2026-01-10-0300_0-Mars.ser", PLANETS) == "Mars"
    assert captures.name_target("capture.ser", PLANETS) is None
    assert captures.name_target("Jupiter.ser", {"Saturn": []}) is None


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
