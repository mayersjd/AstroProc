"""What changed between runs of the sample library (#230)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

from astrocore import runcompare as rc
from astrocore import layout

ROOT = Path(__file__).resolve().parents[2]


def _run(parent: Path, stamp: str, version: str, shift: float = 0.0, fwhm: float = 2.5, extra: bool = False,
         base: str = "2026-01-15") -> Path:
    d = parent / f"{base}_processed-{stamp}_v{version}"
    (d / "finished").mkdir(parents=True)
    img = (np.tile(np.linspace(0, 200, 64), (48, 1))[..., None] * np.ones(3)).astype(np.float64)
    cv2.imwrite(str(d / "finished" / "natural.jpg"), np.clip(img + shift, 0, 255).astype(np.uint8),
                [cv2.IMWRITE_JPEG_QUALITY, 95])
    cv2.imwrite(str(d / "finished" / "natural.tif"), (np.clip(img + shift, 0, 255) * 257).astype(np.uint16))
    (d / "report.json").write_text(json.dumps({
        "status": "ok", "fwhm_px": fwhm, "frames": 8, "seconds": 12.3 + shift,
        "updated": f"2026-12-{10 + int(shift) % 10:02d}T10:00:00", "out": str(d),
        "images": [str(layout.at(d, "finish/natural.jpg"))], "stacks": [{"group": "a", "stars": 400}]}))
    (d / "frames.csv").write_text(f"name,fwhm_px,path\nIMG_1,{fwhm},{d}\\IMG_1\nIMG_2,2.0,{d}\\IMG_2\n")
    (d / "log.txt").write_text(f"ran at {stamp}\n")
    if extra:
        (d / "finished" / "new_chart.jpg").write_bytes((d / "finished" / "natural.jpg").read_bytes())
    return d


def test_parse_and_series(tmp_path):
    p = tmp_path / "_processed" / "NGC 9999"
    a = _run(p, "20261201-1000", "1.7.0")
    b = _run(p, "20261213-1800", "1.8.0")
    assert rc.parse(a) == {"base": "2026-01-15", "stamp": "20261201-1000", "n": 1, "version": "1.7.0"}
    assert rc.parse(tmp_path) is None
    s = rc.series(tmp_path / "_processed")
    assert list(s.values()) == [[a, b]]
    assert rc.pairs(tmp_path / "_processed") == [(a, b)]


def test_nothing_moved(tmp_path):
    p = tmp_path / "_processed" / "NGC 9999"
    a = _run(p, "20261201-1000", "1.7.0")
    b = _run(p, "20261213-1800", "1.8.0")
    r = rc.compare(a, b)
    assert r["changed"] == [] and r["added"] == [] and r["removed"] == []
    assert r["compared"] == 4 and (r["old_version"], r["new_version"]) == ("1.7.0", "1.8.0")
    assert "Nothing moved" in rc.markdown([r], tmp_path / "_processed")


def test_a_run_from_before_the_three_folders_is_compared_with_a_new_one(tmp_path):
    p = tmp_path / "_processed" / "NGC 9999"
    a, b, c = (_run(p, stamp, v, fwhm=w) for stamp, v, w in (("20261201-1000", "1.9.0", 2.5), ("20270101-1800", "2.0.0", 2.5),
                                                             ("20270102-1800", "2.0.0", 2.9)))
    for run in (b, c):
        (run / "details").mkdir()
        for f in ("report.json", "frames.csv"):
            (run / f).rename(run / "details" / f)
    same, moved = rc.compare(a, b), rc.compare(a, c)
    assert same["compared"] == 4 and not (same["changed"] or same["added"] or same["removed"])
    assert {x["file"] for x in moved["changed"]} == {"details/report.json", "details/frames.csv"} and not moved["added"]


def test_what_moved(tmp_path):
    p = tmp_path / "_processed" / "NGC 9999"
    a = _run(p, "20261201-1000", "1.7.0")
    b = _run(p, "20261213-1800", "1.8.0", shift=12, fwhm=2.9, extra=True)
    r = rc.compare(a, b)
    by = {c["file"]: c for c in r["changed"]}
    assert set(by) == {"finished/natural.jpg", "finished/natural.tif", "report.json", "frames.csv"}
    assert by["finished/natural.jpg"]["kind"] == "picture" and by["finished/natural.jpg"]["mean"] > 0.03
    assert by["report.json"]["details"] == ["fwhm_px: 2.5 -> 2.9"]          # times, folders and seconds left out
    assert by["frames.csv"]["details"] == ["row 1 fwhm_px: 2.5 -> 2.9"]
    assert r["added"] == ["finished/new_chart.jpg"] and r["removed"] == []
    text = rc.markdown([r], tmp_path / "_processed", {"astrocore": "1.22.0", "_before": "astrocore 1.21.0"})
    assert "1 of 1 runs have outputs that moved" in text and "`report.json`: 1 value moved" in text
    assert "NGC 9999/2026-01-15_processed-20261213-1800_v1.8.0" in text and "astrocore 1.21.0" in text


def test_small_differences_and_sizes(tmp_path):
    p = tmp_path / "_processed" / "Sun"
    a = _run(p, "20261201-1000", "0.1.0")
    b = _run(p, "20261213-1800", "0.1.0", fwhm=2.5000001)
    assert rc.compare(a, b)["changed"] == []
    cv2.imwrite(str(b / "finished" / "natural.jpg"), np.zeros((10, 10, 3), np.uint8))
    c = rc.compare(a, b)["changed"]
    assert c[0]["file"] == "finished/natural.jpg" and c[0]["what"] == "size 64x48 -> 10x10"


def test_pairs_with_runs_from_before(tmp_path):
    proc = tmp_path / "_processed"
    a1 = _run(proc / "NGC 9999", "20261201-1000", "1.7.0")
    a2 = _run(proc / "NGC 9999", "20261205-1000", "1.7.0")
    j1 = _run(proc / "Jupiter", "20261201-1000", "0.3.0", base="cap")
    before = set(rc.runs(proc))
    a3 = _run(proc / "NGC 9999", "20261213-1800", "1.8.0", fwhm=3.0)
    j2 = _run(proc / "Jupiter", "20261213-1800", "0.3.0", base="cap")
    m1 = _run(proc / "Moon", "20261213-1800", "0.2.0", base="cap")
    pairs = dict((new, old) for old, new in rc.pairs(proc, before))
    assert pairs == {a3: a2, j2: j1, m1: None} and a1 not in pairs.values()
    res = rc.compare_all(proc, before)
    assert rc.moved(res) == 1
    assert "A first run of this data" in rc.markdown(res, proc)
    assert rc.pairs(proc, set(rc.runs(proc))) == []            # nothing new since


def test_hashed_names_paired(tmp_path):
    p = tmp_path / "_processed" / "NGC 9999"
    a = _run(p, "20261201-1000", "1.7.0")
    b = _run(p, "20261213-1800", "1.8.0")
    (a / "flat_ISO100_168ad1537366.json").write_text('{"level": 1.0}')
    (b / "flat_ISO100_41077eacee97.json").write_text('{"level": 1.5}')
    r = rc.compare(a, b)
    assert r["added"] == [] and r["removed"] == []
    assert [c["details"] for c in r["changed"]] == [["level: 1 -> 1.5"]]


def test_nested_run_folders_compared_on_their_own(tmp_path):
    p = tmp_path / "_processed" / "NGC 9999"
    a = _run(p, "20261201-1000", "1.7.0")
    b = _run(p, "20261213-1800", "1.8.0")
    _run(b, "20261213-1810", "1.8.0", base="inner", fwhm=9.0)
    assert rc.compare(a, b)["added"] == []


def test_run_samples_compare_only(tmp_path):
    lib = tmp_path / "library"
    proc = lib / "_processed" / "NGC 9999"
    _run(proc, "20261201-1000", "1.7.0")
    _run(proc, "20261213-1800", "1.8.0", fwhm=3.1)
    out = subprocess.run([sys.executable, str(ROOT / "sample_data" / "run_samples.py"), "--library", str(lib),
                          "--compare-only"], capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    assert "fwhm_px: 2.5 -> 3.1" in out.stdout
    md = (lib / "_processed" / "sample_changes.md").read_text(encoding="utf-8")
    js = json.loads((lib / "_processed" / "sample_changes.json").read_text(encoding="utf-8"))
    assert "1 of 1 runs have outputs that moved" in md and js["runs"][0]["changed"]
