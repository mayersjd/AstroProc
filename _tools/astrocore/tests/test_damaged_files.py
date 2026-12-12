"""Damaged files found in the scan (#237): an empty file, a FITS file cut short in its header or in its data.
The scan marks them class "error" (left out of everything after it) and its warning names each one and why.

The readers' own behaviour on damaged files is #87 (test_readers_damaged.py); this is the scan's report.
"""
from types import SimpleNamespace

import numpy as np

from astrocore import inventory as I
from astrocore import readers
from astrocore.frames import process_file
from astrocore.readers import write_fits

readers.install()


def _fits(path, h=120, w=160):
    img = np.random.default_rng(1).integers(100, 4000, (h, w)).astype(np.float64)
    write_fits(path, img, {"EXPTIME": 60.0, "IMAGETYP": "Light Frame"})
    return path


def _cut(path, n):
    data = path.read_bytes()
    path.write_bytes(data[:n])
    return path


def test_file_damage_finds_the_usual_damage(tmp_path):
    good = _fits(tmp_path / "good.fits")
    size = good.stat().st_size
    assert I.file_damage(good) is None
    empty = tmp_path / "empty.dng"
    empty.write_bytes(b"")
    assert I.file_damage(empty) == "an empty file"
    head = _cut(_fits(tmp_path / "head.fits"), 1000)
    assert I.file_damage(head) == "cut short in its header, at 1,000 bytes"
    half = _cut(_fits(tmp_path / "half.fit"), 2880 + 1000)
    assert I.file_damage(half) == f"cut short: 3,880 of {2880 + 120 * 160 * 2:,} bytes"
    assert size >= 2880 + 120 * 160 * 2
    other = tmp_path / "x.cr2"
    other.write_bytes(b"\0" * 500)                        # a raw it can't judge by size: left to the reader
    assert I.file_damage(other) is None
    assert I.file_damage(tmp_path / "gone.fits").startswith("can't be opened")


def test_the_scan_leaves_damaged_files_out(tmp_path):
    good = _fits(tmp_path / "Light_000.fits")
    half = _cut(_fits(tmp_path / "Light_001.fits"), 2880 + 500)
    empty = tmp_path / "Light_002.fits"
    empty.write_bytes(b"")
    frames = [SimpleNamespace(**process_file(str(p), thumb=False)[0]) for p in (good, half, empty)]
    assert frames[0].cls != "error"
    assert [f.cls for f in frames[1:]] == ["error", "error"]
    text = I.unreadable_warning(frames)
    assert text.startswith("2 file(s) could not be read and are left out")
    assert "Light_001.fits (cut short: 3,380 of" in text and "Light_002.fits (an empty file)" in text
    assert "Light_000" not in text and str(tmp_path) not in text


def test_the_warning(tmp_path):
    assert I.unreadable_warning([SimpleNamespace(cls="light", path="a", notes="")]) is None
    bad = [SimpleNamespace(cls="error", path=str(tmp_path / f"f{i}.dng"), notes="") for i in range(7)]
    for f in bad:
        open(f.path, "wb").write(b"x" * 10)
        f.notes = "EXIF read failed: x; raw read failed: b'Input/output error'"
    text = I.unreadable_warning(bad)
    assert text.startswith("7 file(s)") and "f0.dng (Input/output error)" in text
    assert "f4.dng" in text and "f5.dng" not in text and "and 2 more" in text


def test_read_problem_without_the_path(tmp_path):
    p = tmp_path / "a.nef"
    p.write_bytes(b"x" * 10)
    fr = SimpleNamespace(path=str(p), notes=f"raw read failed: {p}: unsupported file format")
    assert I.read_problem(fr) == "unsupported file format"
    assert I.read_problem(SimpleNamespace(path=str(p), notes="")) == "unreadable"
