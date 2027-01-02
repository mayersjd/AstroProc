"""The settings two runs recorded, and which differ (#199)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import runsettings as R  # noqa: E402
from astrocore import layout  # noqa: E402


def _write(p: Path, data: dict) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data))
    return p


def test_options_of_both_kinds():
    got = R.options_of({"options": {"stretch": "gentle", "sky_level": None},
                        "settings": {"stack": {"method": "best", "_comment": "x"}, "_meta": 1, "flat": 2},
                        "noise": {"before": 1}})
    assert got == {"finish.stretch": "gentle", "finish.sky_level": None, "stack.method": "best", "flat": 2}
    assert R.options_of([]) == {} and R.options_of({"frames": []}) == {}


def test_run_options_nearest_report_wins(tmp_path):
    run = tmp_path / "run"
    _write(layout.at(run, "report.json"), {"settings": {"stack": {"keep": 0.3}}})
    _write(layout.at(run / "a", "report.json"), {"settings": {"stack": {"keep": 0.5, "align": "disc"}}})
    _write(layout.at(run / "b", "report.json"), {"frames": []})
    (run / "c").mkdir()
    (run / "c" / "report.json").write_text("not json")
    opts, used = R.run_options(run)
    assert opts == {"stack.keep": 0.3, "stack.align": "disc"}
    assert used == [layout.at(run, "report.json"), layout.at(run / "a", "report.json")]
    assert R.run_options(tmp_path / "missing") == ({}, [])


def test_differences():
    a = {"finish.stretch": "normal", "finish.saturation": 1, "finish.looks": ["natural"], "stack.keep": 0.3,
         "x.on": True}
    b = {"finish.stretch": "gentle", "finish.saturation": 1.0, "finish.looks": ["natural"], "x.on": 1}
    d = R.differences(a, b)
    assert [x["key"] for x in d] == ["finish.stretch", "stack.keep", "x.on"]   # 1 == 1.0, but True isn't 1
    keep = d[1]
    assert keep["in_a"] and not keep["in_b"] and keep["b"] is None


def test_compare_and_shown(tmp_path):
    a = _write(layout.at(tmp_path / "a", "finish/report.json"), {"options": {"stretch": "normal", "denoise": None}})
    b = _write(layout.at(tmp_path / "b", "finish/report.json"), {"options": {"stretch": "strong", "denoise": None}})
    res = R.compare(a.parent.parent, b.parent.parent)
    assert res["same"] == 1 and [x["key"] for x in res["differences"]] == ["finish.stretch"]
    assert res["a"] == [str(a)] and res["b"] == [str(b)]
    assert R.shown(None) == "auto" and R.shown(["natural", "hdr"]) == "natural, hdr" and R.shown(False) == "off"
    assert R.shown(1.25) == "1.25" and R.shown("x", recorded=False) == "default (not recorded)"
    assert R.shown({"tiff16": True}) == '{"tiff16": true}'
