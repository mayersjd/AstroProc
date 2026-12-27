"""dev/licence_texts.py: the texts made from Qt's list of what it uses and from Python's page, without the network."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("licence_texts", TOOLS / "dev" / "licence_texts.py")
T = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(T)


def _entry(**kw) -> dict:
    return {"Name": "Lib", "QDocModule": "qtcore", "License": "MIT License", "LicenseId": "MIT", "Copyright": "(c) Jane Doe", **kw}


def _tree(*entries, **files) -> dict[str, bytes]:
    out = {"src/3rdparty/lib/qt_attribution.json": json.dumps(list(entries)).encode(), "LICENSES/MIT.txt": b"Standard MIT\r\n",
           "LICENSES/Zlib.txt": b"Standard zlib\n"}
    return out | {k.replace("__", "/"): v for k, v in files.items()}


def test_an_entry_has_its_own_text_else_the_standard_one():
    files = _tree(_entry(Name="A", LicenseFile="LICENSE.A"), _entry(Name="B"), _entry(Name="C", LicenseId="MIT AND Zlib"),
                  _entry(Name="D", LicenseFile="../common"))
    files |= {"src/3rdparty/lib/LICENSE.A": b"A's own\n", "src/3rdparty/common": b"Shared\n"}
    got = {e["name"]: e["texts"] for e in T.qt_entries(files)}
    assert got == {"A": ["A's own\n"], "B": ["Standard MIT\n"], "C": ["Standard MIT\n", "Standard zlib\n"], "D": ["Shared\n"]}


def test_what_the_program_does_not_have_is_left_out():
    files = _tree(_entry(Name="kept"), _entry(Name="database", QDocModule="qtsql"), _entry(Name="build tool", QtParts=["tools"]))
    assert [e["name"] for e in T.qt_entries(files)] == ["kept"]


def test_a_library_without_any_text_stops_it():
    with pytest.raises(ValueError, match="no licence text for Odd"):
        T.qt_entries(_tree(_entry(Name="Odd", LicenseId="LicenseRef-Odd")))


def test_line_breaks_inside_qts_strings_are_read():
    files = {"qt_attribution.json": b'{"Name": "L", "QDocModule": "qtgui", "LicenseId": "MIT", "QtUsage": "one\ntwo"}', "LICENSES/MIT.txt": b"M\n"}
    text = T.qt_text("6.1.2", T.qt_entries(files))
    assert "* L: MIT. one two" in text


def test_each_text_is_there_once_with_everyone_it_covers():
    text = T.qt_text("6.1.2", T.qt_entries(_tree(_entry(Name="B", Version="2"), _entry(Name="A"))))
    assert text.startswith("Qt 6.1.2: ") and text.count("Standard MIT") == 1
    assert "The licence text of: A; B 2" in text and "    (c) Jane Doe" in text


def test_pythons_page_from_the_part_about_incorporated_software():
    page = "Terms\n=====\nPSF\n\nLicenses and Acknowledgements for Incorporated Software\n====\nOpenSSL\n"
    text = T.python_text(page, [("bzip2", "bzip2's\n")])
    assert "PSF" not in text and "OpenSSL" in text and text.rstrip().endswith("bzip2's")


def test_the_check_compares_with_the_lock_file(tmp_path, monkeypatch, capsys):
    (tmp_path / "requirements.lock").write_text("numpy==2.0\npyside6-essentials==6.9.1\n", encoding="utf-8")
    (tmp_path / "qt.txt").write_text("Qt 6.9.0: other projects' code\n", encoding="utf-8")
    monkeypatch.setattr(T, "OUT", tmp_path)
    monkeypatch.setattr(T.locked_qt, "__defaults__", (tmp_path / "requirements.lock",))
    assert T.main(["--check"]) == 1 and "run dev/licence_texts.py" in capsys.readouterr().out
    (tmp_path / "qt.txt").write_text("Qt 6.9.1: other projects' code\n", encoding="utf-8")
    assert T.main(["--check"]) == 0
