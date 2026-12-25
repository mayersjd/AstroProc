"""An sRGB colour profile inside every finished JPEG, PNG and 16-bit TIFF picture (#1229).

Without a profile, a program has to guess what a picture's numbers mean, and the same picture can look
different in an editor, a browser and on a wide-gamut screen. The finished pictures are made for an sRGB
screen (deepskyproc's colour is calibrated to sRGB's primaries and stretched for display; the planet, Sun
and Moon pictures are shown as they are), so they say so.

The profile is added after the picture is written, as astrocore.xmp adds the processing history: the image
data is left byte for byte. A colour picture gets data/sRGB.icc, a grey one data/sGray.icc (the same tone
curve; a one-channel file can't carry an RGB profile). Both are made by dev/make_srgb_icc.py, the same
bytes every time.

  JPEG   an APP2 "ICC_PROFILE" segment, after the JFIF and Exif ones
  PNG    an iCCP chunk after IHDR (an sRGB chunk, which would say the same, is dropped)
  TIFF   tag 34675 (InterColorProfile) in the first image's directory

Linear files get none (`*_linear.tif`, float32 TIFFs, FITS, XISF): their numbers aren't for a screen.
Like the history, adding it never fails a run: a file that can't take it is left as it was.
"""
from __future__ import annotations

import struct
import zlib
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
JPEG_MARK = b"ICC_PROFILE\0"
TIFF_TAG = 34675
PICTURES = (".jpg", ".jpeg", ".png", ".tif", ".tiff")


@lru_cache(maxsize=2)
def profile(grey: bool = False) -> bytes:
    """The profile's bytes: sRGB, or the grey one with sRGB's tone curve."""
    return (DATA / ("sGray.icc" if grey else "sRGB.icc")).read_bytes()


def wanted(path, dtype=None) -> bool:
    """Should a picture written to `path` carry the profile? A JPEG, PNG or TIFF of 8 or 16 bits whose name
    doesn't say it is linear."""
    p = Path(path)
    if p.suffix.lower() not in PICTURES or "linear" in p.stem.lower():
        return False
    return dtype is None or str(dtype) in ("uint8", "uint16")


def embed(path, grey: bool = False) -> bool:
    """Adds the profile to a JPEG, PNG or TIFF file (replacing one it has). False when the file couldn't take
    it; it is then left as it was."""
    suffix = Path(path).suffix.lower()
    icc = profile(grey)
    try:
        if suffix in (".jpg", ".jpeg"):
            return _embed_jpeg(path, icc)
        if suffix == ".png":
            return _embed_png(path, icc)
        if suffix in (".tif", ".tiff"):
            from . import xmp
            return xmp.set_tiff_tag(path, TIFF_TAG, 7, icc)
    except (OSError, ValueError, struct.error, zlib.error):
        return False
    return False


def read(path) -> bytes | None:
    """The profile a JPEG, PNG or TIFF file carries, or None."""
    suffix = Path(path).suffix.lower()
    try:
        if suffix in (".jpg", ".jpeg"):
            data = Path(path).read_bytes()
            parts = [data[s + 4 + len(JPEG_MARK) + 2:e] for s, e, m in _segments(data)
                     if m == 0xE2 and data[s + 4:s + 4 + len(JPEG_MARK)] == JPEG_MARK]
            return b"".join(parts) or None
        if suffix == ".png":
            for typ, body in _chunks(Path(path).read_bytes()):
                if typ == b"iCCP":
                    return zlib.decompress(body[body.index(b"\0") + 2:])
            return None
        if suffix in (".tif", ".tiff"):
            from . import xmp
            return xmp.read_tiff_tag(path, TIFF_TAG)
    except (OSError, ValueError, struct.error, zlib.error):
        return None
    return None


# ============================================================================ JPEG
def _segments(data: bytes):
    from .xmp import _jpeg_segments
    return _jpeg_segments(data)


def _embed_jpeg(path, icc: bytes) -> bool:
    """One APP2 segment (a profile under 64 KB, as these are), after the JFIF and Exif segments."""
    if len(icc) > 65519:
        return False
    path = Path(path)
    data = path.read_bytes()
    if data[:2] != b"\xff\xd8":
        return False
    segs = list(_segments(data))
    end_hdr = segs[-1][1] if segs else 2
    kept = [(s, e, m) for s, e, m in segs if not (m == 0xE2 and data[s + 4:s + 4 + len(JPEG_MARK)] == JPEG_MARK)]
    at = 0
    for k, (_, _, m) in enumerate(kept):
        if m in (0xE0, 0xE1):
            at = k + 1
    seg = b"\xff\xe2" + struct.pack(">H", 2 + len(JPEG_MARK) + 2 + len(icc)) + JPEG_MARK + b"\x01\x01" + icc
    parts = [data[:2], *(data[s:e] for s, e, _ in kept[:at]), seg, *(data[s:e] for s, e, _ in kept[at:]),
             data[end_hdr:]]
    path.write_bytes(b"".join(parts))
    return True


# ============================================================================ PNG
PNG_SIG = b"\x89PNG\r\n\x1a\n"


def _chunks(data: bytes):
    if data[:8] != PNG_SIG:
        raise ValueError("not a PNG")
    i = 8
    while i + 8 <= len(data):
        n, typ = struct.unpack(">I4s", data[i:i + 8])
        yield typ, data[i + 8:i + 8 + n]
        i += 12 + n


def _chunk(typ: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + typ + body + struct.pack(">I", zlib.crc32(typ + body) & 0xFFFFFFFF)


def _embed_png(path, icc: bytes) -> bool:
    """An iCCP chunk right after IHDR; an older iCCP and an sRGB chunk are dropped (only one may say it)."""
    path = Path(path)
    data = path.read_bytes()
    out = [PNG_SIG]
    for typ, body in _chunks(data):
        if typ in (b"iCCP", b"sRGB"):
            continue
        out.append(_chunk(typ, body))
        if typ == b"IHDR":
            out.append(_chunk(b"iCCP", b"sRGB\0\0" + zlib.compress(icc, 9)))
    path.write_bytes(b"".join(out))
    return True
