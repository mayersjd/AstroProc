"""XISF (PixInsight's format): files written by the test in the layouts the specification allows (planar or
interleaved, either byte order, attached, inline or embedded, zlib with or without shuffling), read as
frames through the same reader registry as FITS, and linear stacks written for PixInsight."""
import base64
import struct
import sys
import zlib
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import frames as F  # noqa: E402
from astrocore import inventory as I  # noqa: E402
from astrocore import readers as R  # noqa: E402
from astrocore import render  # noqa: E402
from astrocore import xisf  # noqa: E402

R.install()

NS = "http://www.pixinsight.com/xisf"


def _file(path, img_attrs: str, children: str = "", data: bytes = b"", place: str = "attachment",
          extra_root: str = "") -> Path:
    """A monolithic XISF file written by hand, as another program might write it."""
    def xml(pos):
        loc = f'location="attachment:{pos}:{len(data)}"' if place == "attachment" else f'location="{place}"'
        return (f'<?xml version="1.0" encoding="UTF-8"?>\n<xisf version="1.0" xmlns="{NS}">{extra_root}'
                f'<Image {img_attrs} {loc}>{children}</Image></xisf>').encode()
    pos = 16 + len(xml(0)) + 16
    head = xml(pos)
    with open(path, "wb") as fh:
        fh.write(b"XISF0100" + struct.pack("<II", len(head), 0) + head)
        if place == "attachment":
            fh.write(b"\0" * (pos - 16 - len(head)) + data)
    return Path(path)


def test_write_and_read_back(tmp_path):
    rng = np.random.default_rng(3)
    rgb = rng.random((5, 7, 3)).astype(np.float32)
    p = xisf.write(tmp_path / "a.xisf", rgb, {"EXPTIME": 120.0, "OBJECT": "M 31", "IMAGETYP": "Light",
                                               "STACKCNT": 12, "OK": True, "NOPE": None, "BAD": float("nan"),
                                               "NOTE": "it's linear"})
    a, hdr, info = xisf.read(p)
    assert a.shape == (3, 5, 7) and np.allclose(a, np.moveaxis(rgb, -1, 0))
    assert hdr == {"EXPTIME": 120.0, "OBJECT": "M 31", "IMAGETYP": "Light", "STACKCNT": 12, "OK": True,
                   "NOTE": "it's linear"}
    assert isinstance(hdr["EXPTIME"], float) and info["bounds"] == "0:1" and info["color_space"] == "RGB"
    raw = Path(p).read_bytes()
    assert raw[:8] == b"XISF0100" and int(info["location"][1]) % 4096 == 0
    mono = rng.random((4, 6)) * 70000
    xisf.write(tmp_path / "b.xisf", mono, {"BAYERPAT": "RGGB"}, "UInt16")
    b, hdr, info = xisf.read(tmp_path / "b.xisf")
    assert b.shape == (4, 6) and np.allclose(b, np.clip(np.round(mono), 0, 65535)) and info["sample_format"] == "UInt16"
    with pytest.raises(ValueError, match="Float32 and UInt16"):
        xisf.write(tmp_path / "c.xisf", mono, None, "Float64")


@pytest.mark.parametrize("storage,order,fmt", [("Planar", "little", "UInt16"), ("Normal", "little", "UInt16"),
                                               ("Planar", "big", "Float32"), ("Normal", "big", "UInt8"),
                                               ("Planar", "little", "Float64"), ("Normal", "little", "UInt32")])
def test_layouts(tmp_path, storage, order, fmt):
    rng = np.random.default_rng(5)
    planes = rng.integers(0, 200, (3, 4, 5)).astype(np.float64)
    dt = np.dtype((">" if order == "big" else "<") + {"UInt8": "u1", "UInt16": "u2", "UInt32": "u4",
                                                      "Float32": "f4", "Float64": "f8"}[fmt])
    arr = planes.transpose(1, 2, 0) if storage == "Normal" else planes
    p = _file(tmp_path / "l.xisf", f'geometry="5:4:3" sampleFormat="{fmt}" colorSpace="RGB" '
              f'pixelStorage="{storage}" byteOrder="{order}"' + (' bounds="0:255"' if fmt.startswith("F") else ""),
              data=np.ascontiguousarray(arr.astype(dt)).tobytes())
    a, _, info = xisf.read(p)
    assert np.allclose(a, planes)
    adu = xisf.to_adu(a, info)
    assert adu.max() <= 65535.0 + 1e-3


def test_compressed_inline_and_embedded(tmp_path):
    img = np.arange(24, dtype="<u2").reshape(4, 6)
    raw = img.tobytes()
    z = zlib.compress(raw)
    p = _file(tmp_path / "z.xisf", f'geometry="6:4:1" sampleFormat="UInt16" compression="zlib:{len(raw)}"', data=z)
    assert np.array_equal(xisf.read(p)[0], img)
    shuf = np.frombuffer(raw, np.uint8).reshape(-1, 2).T.tobytes()      # byte shuffling, item size 2
    p = _file(tmp_path / "zs.xisf", f'geometry="6:4:1" sampleFormat="UInt16" compression="zlib+sh:{len(raw)}:2"',
              data=zlib.compress(shuf))
    assert np.array_equal(xisf.read(p)[0], img)
    p = _file(tmp_path / "in.xisf", 'geometry="6:4:1" sampleFormat="UInt16"',
              children=base64.b64encode(raw).decode(), place="inline:base64")
    assert np.array_equal(xisf.read(p)[0], img)
    p = _file(tmp_path / "em.xisf", 'geometry="6:4:1" sampleFormat="UInt16"',
              children=f'<Data encoding="hex">{raw.hex()}</Data>', place="embedded")
    assert np.array_equal(xisf.read(p)[0], img)
    p = _file(tmp_path / "lz.xisf", f'geometry="6:4:1" sampleFormat="UInt16" compression="lz4:{len(raw)}"', data=raw)
    with pytest.raises(ValueError, match="compressed with lz4, which AstroProc can't read"):
        xisf.read(p)


def test_bad_files(tmp_path):
    (tmp_path / "x.xisf").write_bytes(b"SIMPLE  =                    T")
    with pytest.raises(ValueError, match="not an XISF file"):
        xisf.read(tmp_path / "x.xisf")
    p = _file(tmp_path / "d.xisf", 'geometry="2:2:1" sampleFormat="UInt16"', data=b"\0" * 8)
    raw = p.read_bytes().replace(b'<?xml version="1.0" encoding="UTF-8"?>\n',
                                 b'<!DOCTYPE x [<!ENTITY a "aa">]>\n'.ljust(39))
    (tmp_path / "e.xisf").write_bytes(raw)
    with pytest.raises(ValueError, match="document type"):
        xisf.read(tmp_path / "e.xisf")
    p = _file(tmp_path / "c.xisf", 'geometry="2:2:1" sampleFormat="Complex32"', data=b"\0" * 32)
    with pytest.raises(ValueError, match="Complex32 samples aren't supported"):
        xisf.read(p)
    good = xisf.write(tmp_path / "g.xisf", np.zeros((10, 10), np.float32))
    cut = tmp_path / "cut.xisf"
    cut.write_bytes(Path(good).read_bytes()[:-50])
    assert xisf.damage(good) is None and xisf.damage(cut) == "cut short: 4,446 of 4,496 bytes"
    assert I.file_damage(cut) == "cut short: 4,446 of 4,496 bytes" and I.file_damage(good) is None
    with pytest.raises(ValueError, match="cut short"):
        xisf.read(cut)


def test_a_frame_through_the_reader_registry(tmp_path):
    """A one-shot-colour light saved by N.I.N.A. or PixInsight: read like a FITS frame, with its facts."""
    rng = np.random.default_rng(1)
    img = rng.integers(100, 4000, (40, 60)).astype("<u2")
    kw = ('<FITSKeyword name="IMAGETYP" value="\'Light Frame\'" comment=""/>'
          '<FITSKeyword name="GAIN" value="120" comment=""/>'
          '<FITSKeyword name="ROWORDER" value="\'BOTTOM-UP\'" comment="ignored: XISF is top-down"/>'
          '<Property id="Instrument:ExposureTime" type="Float32" value="30"/>'
          '<Property id="Observation:Time:Start" type="TimePoint" value="2024-10-15T01:02:03.500Z"/>'
          '<Property id="Instrument:Camera:Name" type="String">ZWO ASI2600MC Pro</Property>'
          '<Property id="Instrument:Telescope:FocalLength" type="Float32" value="0.4"/>'
          '<Property id="Observation:Location:Latitude" type="Float64" value="51.48"/>'
          '<Property id="Observation:Location:Longitude" type="Float64" value="-0.5"/>'
          '<ColorFilterArray pattern="GBRG" width="2" height="2"/>')
    p = _file(tmp_path / "Light_001.xisf", 'geometry="60:40:1" sampleFormat="UInt16" colorSpace="Gray"',
              children=kw, data=img.tobytes())
    assert p.suffix in F.FRAME_EXTS
    m, meta = F.read_mosaic(p)
    assert np.allclose(m, img) and meta["format"] == "xisf" and meta["white"] == 65535.0
    assert meta["cfa"] == [[1, 2], [0, 3]]                     # GBRG, not flipped by the FITS ROWORDER
    ex = F.read_exif(p)
    assert ex["exposure_s"] == 30.0 and ex["iso"] == 120 and ex["focal_mm"] == pytest.approx(400.0)
    assert ex["timestamp"].startswith("2024-10-15T01:02:03.5") and ex["camera"].startswith("ZWO")
    assert R.fits_frame_type(p) == "light" and F.declared_frame_type(p) == "light"
    assert R.fits_clock_is_utc(p) and R.frame_format(str(p)) == "fits"
    assert R.fits_site(str(p)) == {"latitude": 51.48, "longitude": -0.5}


def test_float_frames_are_put_on_the_camera_scale(tmp_path):
    rgb = np.full((3, 4, 4), 0.5, np.float32)
    p = _file(tmp_path / "f.xisf", 'geometry="4:4:3" sampleFormat="Float32" colorSpace="RGB" bounds="0:1"',
              data=rgb.tobytes())
    m, meta = F.read_mosaic(p)
    assert meta["white"] == 65535.0 and np.allclose(m, 0.5 * 65535, atol=1)


def test_linear_stack_for_pixinsight(tmp_path):
    rgb = np.dstack([np.linspace(-0.1, 1.2, 12).reshape(3, 4)] * 3).astype(np.float32)
    render.write_xisf(tmp_path / "stack.xisf", rgb, {"OBJECT": "M 42", "EXPTIME": 3600.0, "STACKCNT": 60})
    a, hdr, info = xisf.read(tmp_path / "stack.xisf")
    assert a.min() == 0 and a.max() == 1 and info["bounds"] == "0:1"
    assert np.allclose(a[0], np.clip(rgb[..., 0], 0, 1))
    assert hdr["OBJECT"] == "M 42" and hdr["STACKCNT"] == 60
