"""--night with a date that no comet folder has (#1388)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cometproc.cli import main  # noqa: E402  (first: cometproc finds astrocore)
from astrocore import readers  # noqa: E402

NAME = "C2099 Z9 Synthetic"


def _library(tmp_path, days):
    """A comet folder with five frames taken after midnight on each of these days of January 2099."""
    lib = tmp_path / "Photos"
    folder = lib / NAME
    folder.mkdir(parents=True)
    for d in days:
        for i in range(5):
            readers.write_fits(folder / f"{d}_{i}.fits", np.zeros((16, 16)),
                               {"IMAGETYP": "Light", "EXPTIME": 60.0, "DATE-LOC": f"2099-01-{d:02d}T03:0{i}:00"})
    return lib


def test_the_nights_there_are_are_named(tmp_path, capsys):
    lib = _library(tmp_path, (13, 21))
    assert main(["inventory", "--root", str(lib), "--night", "2099-01-13"]) == 1
    said = capsys.readouterr()
    said = said.out + said.err
    assert f"no night 2099-01-13: {NAME} has 2099-01-12, 2099-01-20 (a night is named by the date of its evening" in said
    assert "no comet folders" not in said


def test_a_library_without_comets_still_says_so(tmp_path, capsys):
    (tmp_path / "Photos").mkdir()
    assert main(["inventory", "--root", str(tmp_path / "Photos"), "--night", "2099-01-13"]) == 1
    said = capsys.readouterr()
    assert "no comet folders with raw files found" in said.out + said.err
