"""The scan notes what each raw calibration photo is without decoding it (#1188): a library can hold thousands."""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import numpy as np
import pytest

TOOLS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS / "astrocore"))
sys.path.insert(0, str(TOOLS / "sample_data"))
from astrocore import frames  # noqa: E402
from astrocore.lucky import calib, captures, sources  # noqa: E402

pytest.importorskip("rawpy")
from dng import write_dng  # noqa: E402

PLANETS = {"Jupiter": []}


def _raw(path: Path, second: int, model="Canon EOS Sample", size=(64, 96), exposure_s=30.0, iso=800, level=2100):
    path.parent.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(second)
    write_dng(path, level + rng.normal(0, 8, size), when=dt.datetime(2026, 1, 10, 3, 0) + dt.timedelta(seconds=second),
              model=model, exposure_s=exposure_s, iso=iso)
    return path


@pytest.fixture
def library(tmp_path):
    """Two cameras, one of them at two frame sizes, darks and flats in several folders, and a burst of Jupiter."""
    n = 0
    for folder, kw in (("Darks/30s", {}), ("Darks/10s", {"exposure_s": 10.0}), ("Darks/iso 1600", {"iso": 1600}),
                       ("Flats", {"exposure_s": 0.01, "level": 9000}), ("Small/Darks", {"size": (32, 48)}),
                       ("Other/Darks", {"model": "Canon EOS Other"})):
        for _i in range(4):
            _raw(tmp_path / "Cameras" / folder / f"IMG_{n:04d}.dng", n * 3, **kw)
            n += 1
    for i in range(3):
        _raw(tmp_path / "Jupiter" / "2026-01-10" / f"IMG_9{i}.dng", 900 + i, exposure_s=0.02)
    return tmp_path


@pytest.fixture
def decoded(monkeypatch):
    """The raw files that are decoded, by name."""
    names, real = [], frames.read_mosaic
    monkeypatch.setattr(frames, "read_mosaic", lambda p: names.append(Path(p).name) or real(p))
    return names


def _scan(lib):
    cat = captures.scan(lib, PLANETS, probe_frames=False)
    cat.pop("scanned_utc")
    return cat


def test_one_photo_of_each_camera_and_size_is_decoded(library, decoded):
    cat = _scan(library)
    assert sum(len(c["files"]) for c in cat["calibration"]) == 24
    assert len([n for n in decoded if not n.startswith("IMG_9")]) == 3
    assert len([n for n in decoded if n.startswith("IMG_9")]) == 3          # the capture's own frames, as before


def test_the_catalogue_is_the_same_as_when_every_photo_is_decoded(library, monkeypatch):
    quick = _scan(library)
    real = sources.RawSource.__init__
    monkeypatch.setattr(sources.RawSource, "__init__", lambda self, paths, layouts=None: real(self, paths))
    assert _scan(library) == quick
    dark = next(c for c in quick["calibration"] if "10s" in c["relpath"])
    assert (dark["width"], dark["height"], dark["bayer"], dark["camera"]) == (96, 64, "RGGB", "Canon EOS Sample")
    assert (dark["exposure_ms"], dark["gain"], dark["bit_depth"], dark["n_frames"]) == (10000.0, 800, 16, 4)


def test_a_file_that_is_no_raw_photo_is_still_left_out(library):
    bad = library / "Cameras" / "Darks" / "30s" / "IMG_8000.dng"
    bad.write_bytes(b"not a photo")
    ignored = _scan(library)["ignored"]
    assert [Path(i["file"]).name for i in ignored] == ["IMG_8000.dng"] and "unreadable" in ignored[0]["reason"]


def test_a_photo_without_a_camera_name_is_decoded(library, decoded, monkeypatch):
    real = frames.read_exif
    monkeypatch.setattr(frames, "read_exif", lambda p, gps=False: {k: v for k, v in real(p, gps).items() if k != "camera"})
    _scan(library)
    assert len([n for n in decoded if not n.startswith("IMG_9")]) == 24


def test_a_photo_that_cannot_be_decoded_is_passed_over_when_the_master_is_made(library, tmp_path, monkeypatch):
    """Its header reads, so the scan can't tell: the master dark is made from the others, the first file too. (Whether
    a file cut short decodes depends on the system's LibRaw, so the error is made here.)"""
    folder = library / "Cameras" / "Darks" / "30s"
    first = sorted(folder.iterdir())[0]
    rec = next(c for c in _scan(library)["calibration"] if "30s" in c["relpath"])
    assert len(rec["files"]) == 4 and rec["files"][0] == str(first)
    real = frames.read_mosaic

    def read(p):
        if Path(p) == first:
            raise OSError("data cut short")
        return real(p)
    monkeypatch.setattr(frames, "read_mosaic", read)
    master = calib.build_master(rec, tmp_path / "cache", log=lambda *_a: None)
    want = calib.build_master({"files": rec["files"][1:], "cal_type": "dark"}, tmp_path / "cache", log=lambda *_a: None)
    assert np.array_equal(master, want)
    with pytest.raises(OSError, match="cut short"):
        sources.RawSource([first])
