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
