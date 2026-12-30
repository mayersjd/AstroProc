"""XISF, PixInsight's image format: read frames and write linear results.

An XISF file (monolithic, version 1.0) is an 8-byte signature `XISF0100`, the length of an XML header,
the header itself, then the pixel data the header points to. This module reads and writes that layout
itself, from the published specification [1]; no third-party code is used.

Read: the first <Image> of the file, mono or colour, 8/16/32-bit unsigned integers or 32/64-bit
floats, stored planar or interleaved, little- or big-endian, as an attachment, inline (base64 or hex) or
embedded, uncompressed or zlib-compressed (with or without byte shuffling). Its <FITSKeyword> elements
become a header dictionary like a FITS file's, and the common XISF properties (exposure time, start
time, camera, focal length, site, object, filter) fill the FITS keywords the file lacks. A
<ColorFilterArray> gives BAYERPAT. lz4 and zstd compression are refused with a clear message.

Write: one image, mono or RGB, as 32-bit float (bounds 0:1, which is what PixInsight expects of a
float image) or 16-bit unsigned, uncompressed, with FITS-style keywords.

[1] J. Conejero, *XISF Version 1.0 Specification*, Pleiades Astrophoto,
    https://pixinsight.com/doc/docs/XISF-1.0-spec/XISF-1.0-spec.html
"""
from __future__ import annotations

import base64
import math
import os
import struct
import zlib
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from . import zips

SIGNATURE = b"XISF0100"
NS = "http://www.pixinsight.com/xisf"
HEADER_MAX = 64 << 20                     # a header longer than this is not a real XISF header

_SAMPLE = {"UInt8": "u1", "UInt16": "u2", "UInt32": "u4", "Float32": "f4", "Float64": "f8"}

# XISF properties -> the FITS keyword they stand for (and a factor to the FITS unit)
_PROPS = {"Instrument:ExposureTime": ("EXPTIME", 1.0), "Observation:Time:Start": ("DATE-OBS", None),
          "Instrument:Camera:Name": ("INSTRUME", None), "Instrument:Camera:ISOSpeed": ("ISOSPEED", 1.0),
          "Instrument:Telescope:FocalLength": ("FOCALLEN", 1000.0),          # metres -> mm
          "Instrument:Telescope:Name": ("TELESCOP", None), "Instrument:Filter:Name": ("FILTER", None),
          "Observation:Object:Name": ("OBJECT", None), "Observation:Location:Latitude": ("SITELAT", 1.0),
          "Observation:Location:Longitude": ("SITELONG", 1.0), "Observation:Location:Elevation": ("SITEELEV", 1.0),
          "Instrument:Sensor:XPixelSize": ("XPIXSZ", 1.0), "Instrument:Sensor:YPixelSize": ("YPIXSZ", 1.0)}


def _tag(el) -> str:
    return el.tag.rsplit("}", 1)[-1]


def _xml(path: Path) -> tuple[ET.Element, int]:
    """The parsed XML header and the file's size."""
    size = zips.stat(path).st_size
    with zips.open(path) as fh:
        head = fh.read(16)
        if len(head) < 16 or head[:8] != SIGNATURE:
            raise ValueError(f"{path.name}: not an XISF file (no XISF0100 signature)")
        n = struct.unpack("<I", head[8:12])[0]
        if n <= 0 or n > HEADER_MAX or 16 + n > size:
            raise ValueError(f"{path.name}: the XISF header is cut short or damaged")
        text = fh.read(n)
    text = text.rstrip(b"\0")
    if b"<!DOCTYPE" in text or b"<!ENTITY" in text:      # XISF headers have none; refuse expansion tricks
        raise ValueError(f"{path.name}: the XISF header has a document type, which XISF doesn't use")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        raise ValueError(f"{path.name}: the XISF header isn't readable XML ({e})") from None
    return root, size


def _value(text: str):
    """A FITS keyword's value as XISF stores it: 'quoted text', T / F, a number, or bare text."""
    s = (text or "").strip()
    if s.startswith("'"):
        return s[1:-1].replace("''", "'").rstrip() if s.endswith("'") and len(s) > 1 else s[1:].rstrip()
    if s in ("T", "F"):
        return s == "T"
    try:
        return int(s)
    except ValueError:
        try:
            return float(s.replace("D", "E"))
        except ValueError:
            return s


def _image(root: ET.Element, path: Path) -> ET.Element:
    img = next((el for el in root if _tag(el) == "Image"), None)
    if img is None:
        raise ValueError(f"{path.name}: the XISF file holds no image")
    return img


def header(path) -> tuple[dict, dict]:
    """The first image's FITS-style keywords (keyword -> value, the XISF properties filling the gaps)
    and what the XISF header says about the pixels: geometry, sample format, colour space, storage,
    byte order, location, compression, bounds, cfa and data_end (where its data ends in the file)."""
    path = Path(path)
    root, size = _xml(path)
    img = _image(root, path)
    hdr, props, cfa = _image_keywords(img)
    _fill_from_properties(hdr, props, cfa)
    w, h, ch = _geometry(img, path)
    loc = (img.get("location") or "").split(":")
    info = {"width": w, "height": h, "channels": ch, "sample_format": img.get("sampleFormat", ""),
            "color_space": img.get("colorSpace", "Gray"), "storage": img.get("pixelStorage", "Planar"),
            "byte_order": img.get("byteOrder", "little"), "location": loc, "compression": img.get("compression"),
            "bounds": img.get("bounds"), "cfa": cfa, "size": size, "data_end": _data_end(loc), "properties": props,
            "element": img, "history": [el.get("comment", "") for el in img if _tag(el) == "FITSKeyword"
                                        and (el.get("name") or "").strip().upper() == "HISTORY"]}
    return hdr, info


def _image_keywords(img: ET.Element) -> tuple[dict, dict, str | None]:
    """The image's FITS keywords (the first of each, without COMMENT and HISTORY), its XISF properties
    (id -> value) and its colour filter array pattern (None without one)."""
    hdr: dict = {}
    props: dict = {}
    cfa = None
    for el in img:
        t = _tag(el)
        if t == "FITSKeyword":
            k = (el.get("name") or "").strip().upper()
            if k and k not in hdr and k not in ("COMMENT", "HISTORY", ""):
                hdr[k] = _value(el.get("value", ""))
        elif t == "Property":
            props[el.get("id", "")] = el.get("value") if el.get("value") is not None else (el.text or "")
        elif t == "ColorFilterArray":
            cfa = (el.get("pattern") or "").upper() or None
    return hdr, props, cfa


def _fill_from_properties(hdr: dict, props: dict, cfa: str | None) -> None:
    """Fill keywords the FITS keywords lack from the XISF properties (_PROPS; a number that won't read is
    left out) and BAYERPAT from a four-letter colour filter array."""
    for pid, (key, factor) in _PROPS.items():
        if key in hdr or pid not in props:
            continue
        v = props[pid]
        if factor is not None:
            try:
                v = float(v) * factor
            except (TypeError, ValueError):
                continue
        hdr[key] = v
    if cfa and "BAYERPAT" not in hdr and len(cfa) == 4:
        hdr["BAYERPAT"] = cfa


def _geometry(img: ET.Element, path: Path) -> tuple[int, int, int]:
    """Width, height and channels (1 when not given) from the image's geometry; ValueError when it is
    missing, unreadable or not positive."""
    try:
        geo = [int(x) for x in (img.get("geometry") or "").split(":")]
    except ValueError:
        geo = []
    if len(geo) < 2 or any(g <= 0 for g in geo):
        raise ValueError(f"{path.name}: the XISF image has no usable geometry ({img.get('geometry')!r})")
    return geo[0], geo[1], geo[2] if len(geo) > 2 else 1


def _data_end(loc: list[str]) -> int | None:
    """Where an attached image's data ends in the file (position + size); None when it isn't attached or
    the numbers don't read."""
    if loc[0] == "attachment" and len(loc) >= 3:
        try:
            return int(loc[1]) + int(loc[2])
        except ValueError:
            return None
    return None


def damage(path) -> str | None:
    """A file shorter than its header says (a copy that stopped half way), or a damaged header; None if
    neither shows."""
    try:
        _, info = header(path)
    except OSError as e:
        return f"can't be opened: {e.strerror or e}"
    except ValueError:
        return f"cut short or damaged in its header, at {zips.stat(path).st_size:,} bytes"
    if info["data_end"] and info["size"] < info["data_end"]:
        return f"cut short: {info['size']:,} of {info['data_end']:,} bytes"
    return None


def _unshuffle(raw: bytes, item: int) -> bytes:
    if item <= 1:
        return raw
    n = len(raw) // item
    a = np.frombuffer(raw[:n * item], np.uint8).reshape(item, n).T.reshape(-1)
    return a.tobytes() + raw[n * item:]


def _attached_bytes(path: Path, info: dict, loc: list[str]) -> bytes:
    """The bytes of an image attached to the file: its block, after checking the file reaches that far."""
    if len(loc) < 3:
        raise ValueError(f"{path.name}: the XISF image's location is incomplete")
    pos, n = int(loc[1]), int(loc[2])
    if pos + n > info["size"]:
        raise ValueError(f"{path.name}: cut short: {info['size']:,} of {pos + n:,} bytes")
    with open(zips.local(path), "rb") as fh:
        fh.seek(pos)
        return fh.read(n)


def _text_bytes(info: dict, loc: list[str], name: str) -> bytes:
    """The bytes of an image written into the header itself: inline in the <Image> element's text, or
    embedded in its <Data> child, as base64 or hex."""
    el = info["element"]
    if loc[0] == "embedded":
        el = next((c for c in el if _tag(c) == "Data"), None)
        if el is None:
            raise ValueError(f"{name}: the XISF image's embedded data is missing")
        enc = (el.get("encoding") or "base64").lower()
    else:
        enc = loc[1].lower() if len(loc) > 1 else "base64"
    text = "".join((el.text or "").split())
    return base64.b64decode(text) if enc.startswith("base64") else bytes.fromhex(text)


def _decompress(raw: bytes, comp: str, name: str) -> bytes:
    """The stored bytes undone of their compression (zlib, with or without byte shuffling); ValueError for
    a codec AstroProc can't read."""
    if not comp:
        return raw
    parts = comp.split(":")
    codec = parts[0].lower()
    if codec not in ("zlib", "zlib+sh"):
        raise ValueError(f"{name}: the XISF image is compressed with {codec.split('+')[0]}, which AstroProc "
                         "can't read; save it uncompressed or with zlib compression in PixInsight")
    raw = zlib.decompress(raw)
    return _unshuffle(raw, int(parts[2]) if len(parts) > 2 else 1) if codec.endswith("+sh") else raw


def _raw_bytes(path: Path, info: dict) -> bytes:
    loc, name = info["location"], path.name
    if loc[0] == "attachment":
        raw = _attached_bytes(path, info, loc)
    elif loc[0] in ("inline", "embedded"):
        raw = _text_bytes(info, loc, name)
    else:
        raise ValueError(f"{name}: the XISF image's data is stored as {':'.join(loc)!r}, which isn't supported")
    return _decompress(raw, info["compression"], name)


def read(path) -> tuple[np.ndarray, dict, dict]:
    """The first image's pixels, top row first, as float32 in the file's own units: (rows, cols) for one
    channel, (channels, rows, cols) for more. Also the header dictionary and the info (see header())."""
    path = Path(path)
    hdr, info = header(path)
    fmt = info["sample_format"]
    if fmt not in _SAMPLE:
        raise ValueError(f"{path.name}: XISF {fmt or 'unknown'} samples aren't supported "
                         f"(only {', '.join(_SAMPLE)})")
    dt = np.dtype(("<" if info["byte_order"] != "big" else ">") + _SAMPLE[fmt])
    w, h, ch = info["width"], info["height"], info["channels"]
    raw = _raw_bytes(path, info)
    need = w * h * ch * dt.itemsize
    if len(raw) < need:
        raise ValueError(f"{path.name}: cut short: the image needs {need:,} bytes of pixels, {len(raw):,} are there")
    a = np.frombuffer(raw[:need], dt)
    if info["storage"].lower() == "normal":                # interleaved: pixel by pixel, channels together
        a = a.reshape(h, w, ch).transpose(2, 0, 1)
    else:                                                  # planar: each channel's plane in turn
        a = a.reshape(ch, h, w)
    a = a.astype(np.float32)
    return (a[0] if ch == 1 else a), hdr, info


def to_adu(data: np.ndarray, info: dict) -> np.ndarray:
    """Pixels on a 0..65535 scale, as a 16-bit camera gives them: integers stretched to fill it and floats
    mapped from their bounds (0:1 when the file gives none)."""
    fmt = info["sample_format"]
    if fmt == "UInt8":
        return data * 257.0
    if fmt == "UInt16":
        return data
    if fmt == "UInt32":
        return data / 65537.0
    lo, hi = 0.0, 1.0
    if info.get("bounds"):
        try:
            lo, hi = (float(x) for x in info["bounds"].split(":"))
        except ValueError:
            lo, hi = 0.0, 1.0
    if not hi > lo:
        lo, hi = 0.0, 1.0
    return (np.nan_to_num(data) - lo) * (65535.0 / (hi - lo))


def _kw_value(v) -> str:
    if isinstance(v, bool):
        return "T" if v else "F"
    if isinstance(v, (int, np.integer)):
        return str(int(v))
    if isinstance(v, (float, np.floating)):
        s = f"{float(v):.10G}"
        return s if any(c in s for c in ".EN") else s + ".0"
    return "'" + str(v).replace("'", "''") + "'"


def write(path, img: np.ndarray, keywords: dict | None = None, sample_format: str = "Float32") -> str:
    """One image as an uncompressed XISF file: img is (rows, cols) or (rows, cols, 3) RGB, top row first.
    Float32 writes the values as they are with bounds 0:1, so give it values from 0 to 1; UInt16 rounds
    and clips them to 0..65535. keywords become FITSKeyword elements (None and non-finite values are left
    out)."""
    path = Path(path)
    if sample_format not in ("Float32", "UInt16"):
        raise ValueError(f"XISF writing supports Float32 and UInt16, not {sample_format}")
    a = np.asarray(img)
    if a.ndim == 3:
        if a.shape[2] != 3:
            raise ValueError("a colour XISF image needs 3 channels (R, G, B)")
        planes = np.moveaxis(a, -1, 0)
    elif a.ndim == 2:
        planes = a[None]
    else:
        raise ValueError("an XISF image is (rows, cols) or (rows, cols, 3)")
    ch, h, w = planes.shape
    if sample_format == "Float32":
        data = np.ascontiguousarray(np.nan_to_num(planes).astype("<f4")).tobytes()
    else:
        data = np.ascontiguousarray(np.clip(np.round(np.nan_to_num(planes)), 0, 65535).astype("<u2")).tobytes()
    root = ET.Element("xisf", {"version": "1.0", "xmlns": NS,
                               "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance"})
    attrs = {"geometry": f"{w}:{h}:{ch}", "sampleFormat": sample_format,
             "colorSpace": "RGB" if ch == 3 else "Gray", "pixelStorage": "Planar", "location": "attachment:{pos}:{n}"}
    if sample_format == "Float32":
        attrs["bounds"] = "0:1"
    im = ET.SubElement(root, "Image", attrs)
    for k, v in (keywords or {}).items():
        if v is None or (isinstance(v, float) and not math.isfinite(v)):
            continue
        ET.SubElement(im, "FITSKeyword", {"name": str(k).upper()[:8], "value": _kw_value(v), "comment": ""})
    meta = ET.SubElement(root, "Metadata")
    ET.SubElement(meta, "Property", {"id": "XISF:CreatorApplication", "type": "String", "value": "AstroProc"})

    def build(pos: int) -> bytes:
        im.set("location", f"attachment:{pos}:{len(data)}")
        return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode").encode("utf-8")

    pos = 16 + len(build(0)) + 20          # room for the position's own digits
    pos += -pos % 4096                     # data on a block boundary, as PixInsight writes it
    xml = build(pos)
    tmp = Path(str(path) + ".part")
    with open(tmp, "wb") as fh:
        fh.write(SIGNATURE + struct.pack("<II", len(xml), 0))
        fh.write(xml)
        fh.write(b"\0" * (pos - 16 - len(xml)))
        fh.write(data)
    os.replace(tmp, path)
    return str(path)


def _attached_data(path: Path, im) -> tuple[bytes, int]:
    """The bytes of an uncompressed attached image, and their count."""
    loc = (im.get("location") or "").split(":")
    if len(loc) != 3 or loc[0] != "attachment" or im.get("compression"):
        raise ValueError(f"{path.name}: keywords can only be added to an uncompressed attached image")
    pos, n = int(loc[1]), int(loc[2])
    with open(path, "rb") as fh:
        fh.seek(pos)
        data = fh.read(n)
    if len(data) != n:
        raise ValueError(f"{path.name}: the image data is cut short")
    return data, n


def _replace_keywords(im, keywords: dict, drop: tuple) -> None:
    """The image's FITS keywords of those names and the names in `drop` taken out, and `keywords` put in
    where the keywords are, before any other element."""
    names = {str(k).upper()[:8] for k in keywords} | {str(k).upper()[:8] for k in drop}
    for el in [e for e in im if _tag(e) == "FITSKeyword" and (e.get("name") or "").strip().upper() in names]:
        im.remove(el)
    first_other = next((i for i, e in enumerate(im) if _tag(e) != "FITSKeyword"), len(im))
    new = []
    for k, v in keywords.items():
        if v is None or (isinstance(v, float) and not math.isfinite(v)):
            continue
        el = ET.Element("FITSKeyword", {"name": str(k).upper()[:8], "value": _kw_value(v), "comment": ""})
        new.append(el)
    for i, el in enumerate(new):
        im.insert(first_other + i, el)


def add_keywords(path, keywords: dict, drop: tuple = ()) -> str:
    """Keywords added to an XISF file whose image is one uncompressed attachment (as write() makes),
    replacing those of the same names and the names in `drop`; the pixel data's bytes are kept as they are
    (only where the header puts them may change)."""
    path = Path(path)
    root, _size = _xml(path)
    for el in root.iter():                     # ElementTree keeps the namespace in tags; write a plain one
        if el.tag.startswith("{"):
            el.tag = _tag(el)
    root.set("xmlns", NS)
    im = _image(root, path)
    data, n = _attached_data(path, im)
    _replace_keywords(im, keywords, drop)

    def build(at: int) -> bytes:
        im.set("location", f"attachment:{at}:{n}")
        return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode").encode("utf-8")

    at = 16 + len(build(0)) + 20
    at += -at % 4096
    xml = build(at)
    tmp = Path(str(path) + ".part")
    with open(tmp, "wb") as fh:
        fh.write(SIGNATURE + struct.pack("<II", len(xml), 0))
        fh.write(xml)
        fh.write(b"\0" * (at - 16 - len(xml)))
        fh.write(data)
    os.replace(tmp, path)
    return str(path)
