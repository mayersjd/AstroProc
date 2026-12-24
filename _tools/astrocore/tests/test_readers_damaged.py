"""Damaged reader inputs fail quickly with errors callers can report or skip."""
from __future__ import annotations

import datetime as dt
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import readers as R  # noqa: E402
from astrocore.lucky.sources import SerSource  # noqa: E402


def _ser_header(width: int = 4, height: int = 3, frames: int = 1) -> bytes:
    t0 = dt.datetime(2026, 1, 1)
    ticks = int((t0 - dt.datetime(1, 1, 1)).total_seconds() * 1e7)
    header = (
        b"LUCAM-RECORDER"
        + struct.pack("<7i", 0, 0, 0, width, height, 16, frames)
        + b"\0" * 120
        + struct.pack("<qq", ticks, ticks)
    )
    assert len(header) == 178
    return header


def test_truncated_fits_header_names_file(tmp_path):
    path = tmp_path / "header-cut.fits"
    path.write_bytes(b"SIMPLE  =                    T")

    with pytest.raises(ValueError, match=rf"{path.name}.*truncated FITS header"):
        R.read_fits_header(path)


def test_truncated_fits_data_names_file(tmp_path):
    path = tmp_path / "data-cut.fits"
    R.write_fits(path, np.zeros((8, 8), np.float32), {})
    _, data_offset = R.read_fits_header(path)
    path.write_bytes(path.read_bytes()[: data_offset + 127])

    with pytest.raises(OSError, match=rf"{path.name}.*truncated FITS data"):
        R.read_fits_data(path)


def test_incomplete_fits_image_header_is_a_value_error(tmp_path):
    path = tmp_path / "missing-bitpix.fits"
    text = f"{'SIMPLE  =                    T':<80}{'NAXIS   =                    2':<80}{'END':<80}"
    path.write_bytes((text + " " * (-len(text) % 2880)).encode("ascii"))

    with pytest.raises(ValueError, match=rf"{path.name}.*invalid FITS image header"):
        R.read_fits_data(path)


def test_huge_fits_dimensions_fail_before_allocation(tmp_path, monkeypatch):
    path = tmp_path / "hostile-size.fits"
    cards = [
        "SIMPLE  =                    T",
        "BITPIX  =                   16",
        "NAXIS   =                    2",
        "NAXIS1  =           2000000000",
        "NAXIS2  =           2000000000",
        "END",
    ]
    text = "".join(f"{card:<80}" for card in cards)
    path.write_bytes((text + " " * (-len(text) % 2880)).encode("ascii"))

    def unexpected_read(*args, **kwargs):
        pytest.fail("attempted to load pixels from a header-only file")

    monkeypatch.setattr(np, "fromfile", unexpected_read)
    with pytest.raises(OSError, match=rf"{path.name}.*truncated FITS data"):
        R.read_fits_data(path)


@pytest.mark.parametrize("dimension", ["0", "-1", "1E999"])
def test_invalid_fits_axis_names_file(tmp_path, dimension):
    path = tmp_path / "bad-axis.fits"
    R.write_fits(path, np.zeros((2, 3), np.float32), {})
    content = bytearray(path.read_bytes())
    offset = content.index(b"NAXIS1  = ") + 10
    content[offset:offset + 20] = f"{dimension:>20}".encode("ascii")
    path.write_bytes(content)

    with pytest.raises(ValueError, match=rf"{path.name}.*invalid FITS image dimensions"):
        R.read_fits_data(path)


def test_truncated_ser_header_names_file(tmp_path):
    path = tmp_path / "header-cut.ser"
    path.write_bytes(_ser_header()[:80])

    with pytest.raises(ValueError, match=rf"{path.name}.*truncated SER header"):
        R.read_ser_header(path)


def test_invalid_ser_dimensions_are_rejected(tmp_path):
    path = tmp_path / "bad-size.ser"
    path.write_bytes(_ser_header(width=-1))

    with pytest.raises(ValueError, match=rf"{path.name}.*invalid SER dimensions"):
        R.read_ser_header(path)


def test_ser_shorter_than_claimed_frame_count_fails_before_reading(tmp_path):
    path = tmp_path / "frames-cut.ser"
    one_frame = np.zeros((3, 4), dtype="<u2").tobytes()
    path.write_bytes(_ser_header(frames=2_000_000_000) + one_frame)

    with pytest.raises(OSError, match=rf"{path.name}.*truncated SER data"):
        list(R.ser_frames(path))


@pytest.mark.parametrize("header, says", [
    (_ser_header(width=-1), r"damaged SER header \(it says -1 x 3 pixels of 16 bits\)"),
    (_ser_header(width=30_000, height=30_000), r"no whole frame in the file"),
    (_ser_header(frames=0), r"no whole frame in the file"),
])
def test_lucky_imaging_says_what_is_wrong_with_a_ser(tmp_path, header, says):
    """The reader of the planet, Sun and Moon tools: a header with impossible sizes, or a file without one whole
    frame, is an error that names the file and the reason (never Python's own, or a capture of 0 frames)."""
    path = tmp_path / "damaged.ser"
    path.write_bytes(header + b"\0" * 20)              # one frame of 4 x 3 pixels needs 24 bytes
    with pytest.raises(ValueError, match=rf"{path.name}: {says}"):
        SerSource(path)


@pytest.mark.parametrize("contents", [b"", b"not an image\x00\xff"])
def test_damaged_jpeg_is_a_catchable_error(tmp_path, contents):
    path = tmp_path / "damaged.jpg"
    path.write_bytes(contents)

    assert R.frame_format(str(path)) == "image"
    with pytest.raises(OSError, match=path.name):
        R._image_mosaic(path)


def test_random_dng_is_still_classified_as_raw(tmp_path):
    path = tmp_path / "damaged.dng"
    path.write_bytes(b"random bytes")

    assert R.frame_format(str(path)) == "raw"
