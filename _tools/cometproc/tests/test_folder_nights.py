"""A comet folder's own cometproc.json decides how its photos are sorted into nights (#1591)."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cometproc.cli import main  # noqa: E402  (first: cometproc finds astrocore)
from astrocore import readers  # noqa: E402

ONE, TWO = "C2099 Z9 Synthetic", "C2098 Y8 Synthetic"


@pytest.fixture
def library(tmp_path):
    """Two comets with six frames before and six after 12:00 UTC on one date, and no local time in them."""
    lib = tmp_path / "Photos"
    for name in (ONE, TWO):
        (lib / name).mkdir(parents=True)
        for hour in (11, 12):
            for i in range(6):
                readers.write_fits(lib / name / f"{hour}_{i}.fits", np.zeros((16, 16)),
                                   {"IMAGETYP": "Light", "EXPTIME": 60.0, "DATE-OBS": f"2099-01-13T{hour}:0{i}:00"})
    return lib


def nights(lib, *more) -> dict:
    main(["inventory", "--root", str(lib), *more])
    return {n: sorted(p.name[:10] for p in (lib / "_processed" / n).glob("2099*")) for n in (ONE, TWO)}


BOTH, FIRST = ["2099-01-12", "2099-01-13"], ["2099-01-12"]


def test_the_folders_own_split_hour_counts_for_that_folder_only(library):
    (library / ONE / "cometproc.json").write_text(json.dumps({"general": {"night_split_hour": 18}}), encoding="utf-8")
    assert nights(library) == {ONE: FIRST, TWO: BOTH}


def test_the_command_line_still_comes_first(library):
    (library / ONE / "cometproc.json").write_text(json.dumps({"general": {"night_split_hour": 18}}), encoding="utf-8")
    assert nights(library, "--set", "general.night_split_hour=12") == {ONE: BOTH, TWO: BOTH}


def test_so_do_the_fewest_photos_of_a_night(library):
    (library / ONE / "cometproc.json").write_text(json.dumps({"general": {"min_session_files": 7, "small_sets": False}}), encoding="utf-8")
    assert nights(library) == {ONE: [], TWO: BOTH}


def test_a_file_that_cannot_be_read_is_still_said(library, capsys):
    (library / ONE / "cometproc.json").write_text("{not json", encoding="utf-8")
    main(["inventory", "--root", str(library)])
    said = capsys.readouterr()
    assert "bad cometproc.json" in said.out + said.err


@pytest.mark.parametrize("place", ["Comet photos", "comet-c2099-z9-1"])
def test_a_folder_that_only_holds_comets_is_not_one(library, place):
    """A folder with no more than the word "comet" in its name was taken for one comet, with the nights of all in it (#1679)."""
    lib = library.rename(library.with_name(place))                       # as the library itself
    assert nights(lib) == {ONE: BOTH, TWO: BOTH} and not (lib.parent / "_processed").exists()
    inside = lib.parent / "Library" / place                              # and as a folder in a library
    inside.parent.mkdir()
    lib.rename(inside)
    assert nights(inside.parent) == {ONE: BOTH, TWO: BOTH}


def test_a_comet_without_a_number_keeps_its_own_folders(tmp_path):
    """"Comet Synthetic" is a comet: its photos lie in it, or in folders that are no comet's."""
    for name in ("first evening", "C"):
        folder = tmp_path / "Photos" / "Comet Synthetic" / name
        folder.mkdir(parents=True)
        for i in range(6):
            readers.write_fits(folder / f"{i}.fits", np.zeros((16, 16)), {"IMAGETYP": "Light", "EXPTIME": 60.0, "DATE-OBS": f"2099-01-13T22:0{i}:00"})
    main(["inventory", "--root", str(tmp_path / "Photos")])
    assert [p.name for p in (tmp_path / "Photos" / "_processed").iterdir() if p.name.startswith("Comet")] == ["Comet Synthetic"]
