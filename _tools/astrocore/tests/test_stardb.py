"""Which ASTAP star database a field needs, what is installed and which one ASTAP takes (#1303)."""
import re
from pathlib import Path

import numpy as np
import pytest

from astrocore import platesolve, stardb


def folder(tmp_path, *names) -> Path:
    """A stand-in program folder with these databases."""
    d = tmp_path / "astap"
    d.mkdir(exist_ok=True)
    for n in names:
        (d / f"{n.lower()}_0101{'.001' if n == 'W08' else '.290' if n == 'G05' else '.1476'}").write_bytes(b"")
    (d / "astap_cli").write_text("")
    (d / "deep_sky.csv").write_text("")
    return d / "astap_cli"


@pytest.fixture(autouse=True)
def no_database_of_this_computer(monkeypatch):
    monkeypatch.setattr(stardb, "USUAL", ())


@pytest.mark.parametrize("names", [(), ("D50",), ("D80", "W08", "G05")])
def test_what_is_installed(tmp_path, names):
    assert stardb.installed(folder(tmp_path, *names)) == sorted(names)
    assert stardb.installed(tmp_path / "gone" / "astap") == []


def test_the_usual_places_count_too(tmp_path, monkeypatch):
    usual = folder(tmp_path, "D50").parent
    monkeypatch.setattr(stardb, "USUAL", (str(usual),))
    assert stardb.installed(tmp_path / "bin" / "astap") == ["D50"]


@pytest.mark.parametrize("field,want", [(0.3, "D80"), (0.5, "D80"), (0.6, "D50"), (1.4, "D50"), (5.9, "D50"), (6.5, "G05"),
                                        (12, "G05"), (19.9, "G05"), (20.5, "W08"), (30, "W08")])
def test_the_advice_for_a_field(field, want):
    row = stardb.needed(field)
    assert row["name"] == want and stardb.suits(want, field) and re.match(r"[\d.]+ [MG]B$", row["size"])


@pytest.mark.parametrize("field,want", [(0.3, "D80"), (0.7, "D50"), (7, "G05"), (25, "W08")])
def test_astap_chooses_among_several(field, want):
    assert stardb.chosen(["D05", "D50", "D80", "G05", "W08"], field) == want


def test_astap_takes_what_there_is_when_the_right_one_is_missing():
    assert stardb.chosen(["D50"], 0.3) == "D50" and not stardb.suits("D50", 0.3)
    assert stardb.chosen(["D50"], 25) == "D50" and stardb.chosen([], 1) is None
    assert stardb.chosen(["H18"], 1) is None and stardb.suits("H18", 1), "an older name isn't judged"


def test_every_name_in_the_table_is_known():
    data = stardb.table()
    names = {d["name"] for d in data["databases"]}
    assert set(data["advise"]) <= names and {n for r in data["chosen"] for n in r["names"]} <= names
    assert data["source"].startswith("https://www.hnsky.org/") and re.match(r"20\d\d-\d\d-\d\d$", data["read"])


def test_for_the_gear():
    got = stardb.for_gear({"Refractor": 1.2, "SCT": 0.35, "Lens": 14.0, "Planet": 0.08}, ["D50"])
    assert got["suits"] == {"Refractor": "D50"} and got["small"] == ["Planet"]
    assert {s: row["name"] for s, row in got["lacks"].items()} == {"SCT": "D80", "Lens": "G05"}
    assert stardb.for_gear({"SCT": 0.35}, ["D50", "D80"])["suits"] == {"SCT": "D80"}
    assert stardb.for_gear({"SCT": 0.35}, ["D50", "D80"], "d50")["lacks"]["SCT"]["name"] == "D80", "the settings name D50"


@pytest.mark.parametrize("system,astap,where,kind", [
    ("win32", None, r"C:\Program Files\astap", ".exe"),
    ("win32", r"D:\Jane Doe\astap\astap.exe", r"ASTAP's folder (D:\Jane Doe\astap)", ".exe"),
    ("darwin", None, "/usr/local/opt/astap", ".pkg"), ("darwin", "/Applications/ASTAP.app/Contents/MacOS/astap", "/usr/local/opt/astap", ".pkg"),
    ("linux", "/usr/bin/astap", "/opt/astap", ".deb"), ("linux", "/opt/astap/astap", "/opt/astap", ".deb"),
    ("linux", "/home/jane/astap/astap_cli", "/home/jane/astap, beside ASTAP", ".zip")])
def test_where_it_goes_on_each_system(system, astap, where, kind):
    said = stardb.how_to_get(stardb.needed(1.0), astap, system)
    assert said.startswith("Get D50 (about 900 MB) from https://www.hnsky.org/astap.htm") and kind in said
    assert f"It goes into {where}" in said or f"It goes into ASTAP's folder ({where})" in said, said
    assert ("administrator" in said) == (system == "win32")


def test_a_failed_solve_says_when_the_database_doesnt_suit(tmp_path, monkeypatch):
    monkeypatch.setattr(platesolve, "_run_astap", lambda *_a: (None, "not solved (no match)"))
    solve = lambda astap, scale, extra=None: platesolve.solve(str(astap), np.ones((400, 600)), "x", tmp_path / "w",
                                                              scale_half=scale, extra=extra)[1]
    astap = folder(tmp_path, "D50")
    assert solve(astap, 36.0) == "not solved (no match)", "4 degrees: D50 suits it"
    assert "ASTAP takes D50 for a field 0.4 degrees high, which needs D80" in solve(astap, 3.6)
    assert solve(astap, None) == "not solved (no match)", "a field that isn't known isn't judged"
    assert "D20 (platesolve.database) wasn't found" in solve(astap, 36.0, ["-D", "d20"])
    (tmp_path / "empty").mkdir()
    assert "no star database was found" in solve(tmp_path / "empty" / "astap", 36.0)
