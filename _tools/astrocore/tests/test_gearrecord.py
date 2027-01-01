"""The gear check's one record layout (astrocore.gearrecord, #335): written the same by every tool, read back in
each tool's own working shape, and older runs' shapes read as the same layout."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from astrocore import gearframes as GF
from astrocore import gearrecord as R

FLAT = {"choice": "auto", "confirmed": False, "setup": "Mak", "how": "camera's locked telescope setup",
        "camera": "ZWO ASI224MC", "pixel_um": 3.75, "focal_mm": 1250.0, "mirrored": False, "accessories": [],
        "expected_scale_arcsec_px": 0.619, "mismatches": ["the capture says Canon EOS 6D"],
        "measured_scale_arcsec_px": 0.62, "file": "/data/astro/astro_gear.json"}
GROUPS = {"choice": "auto", "confirmed": True, "paused_after": "inventory", "file": "/data/astro/astro_gear.json",
          "note": "no gear setups yet",
          "mismatches": ["300mm: no setup for 300 mm", "no setup for 300 mm"],
          "groups": {"300mm": {"setup": None, "how": "none matched", "mismatches": ["no setup for 300 mm"],
                               "frames": [{"camera": "Cam", "lens_focal_mm": 300.0, "count": 8}]},
                     "50mm": {"setup": "50 mm lens", "how": "lens focal length", "mismatches": []}}}


def test_flat_check_round_trips():
    rec = R.from_check("planetproc", FLAT)
    assert R.is_record(rec) and rec["format"] == R.FORMAT and rec["tool"] == "planetproc"
    assert list(rec["groups"]) == [R.ALL] and rec["choice"] == "auto" and rec["confirmed"] is False
    assert "choice" not in rec["groups"][R.ALL] and rec["groups"][R.ALL]["setup"] == "Mak"
    assert rec["mismatches"] == FLAT["mismatches"] and R.first(rec)["focal_mm"] == 1250.0
    assert rec["file"] == FLAT["file"] and "file" not in rec["groups"][R.ALL]      # the whole run's, once
    assert R.to_check(rec) == FLAT


def test_grouped_check_round_trips():
    rec = R.from_check("deepskyproc", GROUPS)
    assert list(rec["groups"]) == ["300mm", "50mm"] and rec["paused_after"] == "inventory"
    assert rec["mismatches"] == GROUPS["mismatches"] and rec["confirmed"] is True
    assert R.to_check(rec) == GROUPS
    assert [n for n, _e in R.entries(rec)] == ["300mm", "50mm"]


def test_mismatches_default_to_the_groups_each_once():
    rec = R.record("x", {"a": {"mismatches": ["m1", "m2"]}, "b": {"mismatches": ["m2", "m3"]}})
    assert rec["mismatches"] == ["m1", "m2", "m3"]


def test_older_shapes_read_as_the_layout():
    assert R.read(FLAT) == R.from_check("", FLAT)
    assert R.read(GROUPS)["groups"]["50mm"]["setup"] == "50 mm lens"
    assert R.read({"capture_camera": "ZWO ASI585MC"})["groups"][R.ALL]["capture_camera"] == "ZWO ASI585MC"
    assert R.read({"files": 3}) is None and R.read(None) is None and R.read([1]) is None
    done = R.from_check("cometproc", FLAT)
    assert R.read(done) == done and R.from_check("other", done)["tool"] == "cometproc"


def test_capture_and_report_on_disk():
    rec = R.from_check("lunarproc", FLAT)
    assert R.capture(rec) == FLAT and R.capture(FLAT) == FLAT and R.capture(None) is None
    disk = R.on_disk({"id": "c1", "gear": FLAT, "_image": object()}, "lunarproc")
    assert set(disk) == {"id", "gear"} and R.is_record(disk["gear"]) and disk["gear"]["tool"] == "lunarproc"
    assert R.on_disk({"id": "c2", "gear": None}, "x") == {"id": "c2", "gear": None}


def test_gear_json_is_written_in_the_layout_and_read_back(tmp_path):
    GF.write(tmp_path, GROUPS, "deepskyproc")
    on_disk = json.loads((tmp_path / "details" / GF.GEAR_JSON).read_text(encoding="utf-8"))
    assert R.is_record(on_disk) and on_disk["tool"] == "deepskyproc"
    assert GF.read(tmp_path) == GROUPS
    GF.write(tmp_path, FLAT, "eclipseproc")
    assert list(json.loads((tmp_path / "details" / GF.GEAR_JSON).read_text(encoding="utf-8"))["groups"]) == [R.ALL]
    assert GF.read(tmp_path) == FLAT
    old = tmp_path / "old"                                                       # a run from before #335
    old.mkdir()
    (old / GF.GEAR_JSON).write_text(json.dumps(FLAT), encoding="utf-8")
    assert GF.read(old) == FLAT


RECORDS = Path(__file__).resolve().parents[2] / "astrogui" / "tests" / "gear_records"
OLDER = sorted(p.name for p in RECORDS.glob("*.json"))


LAYOUT = {"format", "tool", "choice", "confirmed", "paused_after", "mismatches", "groups"}


def _no_copies(rec):
    """Nothing beside the layout's own keys at the top but "file" and "note", and those nowhere else."""
    assert LAYOUT <= set(rec) <= LAYOUT | set(R.NOTES)
    for name, e in rec["groups"].items():
        assert not set(e) & (set(R.TOP) | set(R.NOTES)), name


def _record_in(path):
    d = json.loads(path.read_text(encoding="utf-8"))
    return d["gear"] if path.name.endswith("session.json") else d


@pytest.mark.parametrize("name", OLDER)
def test_every_older_shape_reads_as_the_layout_without_copies(name):
    """What each tool wrote before #335, and what it wrote in format 1 (with a single entry's keys at the top
    too): both read as what is written now, which format2/ holds, with every value and none of them twice."""
    tool = name.split("_")[0]
    old, one, now = _record_in(RECORDS / name), _record_in(RECORDS / "format1" / name), _record_in(RECORDS / "format2" / name)
    assert one["format"] == 1 and now["format"] == R.FORMAT and now["tool"] == tool
    _no_copies(now)
    assert R.from_check(tool, old) == R.from_check(tool, one) == R.from_check(tool, now) == now
    assert R.read(old, tool) == R.read(one) == R.read(now) == now
    for k, v in old.items():                                   # nothing lost, and each in its place
        at = now["groups"][R.ALL] if "groups" not in old and k not in R.TOP + R.NOTES else now
        assert at[k] == v, k
    assert R.to_check(now) == R.to_check(one) == {**R.to_check(old), **{k: v for k, v in R.to_check(now).items() if k in R.TOP}}
    assert {n.split("_")[0] for n in OLDER} == {"cometproc", "deepskyproc", "eclipseproc", "lunarproc", "planetproc", "solarproc"}


def test_no_copies_in_gear_json_and_report_json(tmp_path):
    for check, tool in ((FLAT, "cometproc"), (GROUPS, "deepskyproc")):
        GF.write(tmp_path, check, tool)
        _no_copies(json.loads((tmp_path / "details" / GF.GEAR_JSON).read_text(encoding="utf-8")))
    _no_copies(R.on_disk({"id": "c1", "gear": FLAT}, "planetproc")["gear"])
    one = {**R.from_check("planetproc", FLAT), "format": 1, **FLAT}                # a capture's from AstroProc 1.x
    one["groups"] = {R.ALL: {k: v for k, v in FLAT.items() if k not in R.TOP}}
    assert R.capture(one) == FLAT and R.on_disk({"gear": one}, "")["gear"] == R.from_check("planetproc", FLAT)


def test_standard_library_only():
    """AstroProc loads gearrecord.py straight from the tools folder: no numpy, no relative imports."""
    src = Path(R.__file__)
    code = ("import importlib.util, sys; s = importlib.util.spec_from_file_location('gr', sys.argv[1]); "
            "m = importlib.util.module_from_spec(s); s.loader.exec_module(m); "
            "print(sorted(k for k in sys.modules if k.split('.')[0] in ('numpy', 'astrocore')))")
    out = subprocess.run([sys.executable, "-I", "-c", code, str(src)], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"
