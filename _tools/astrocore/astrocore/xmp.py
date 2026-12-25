"""The processing history as XMP inside the finished JPEG and TIFF pictures (#238).

A finished picture carries how it was made, so that it still says so once it has left its run
folder: the tool and its version, the step (and the look), the options it was made with and the
files it was made from. Photo editors and catalogues (Lightroom, darktable, digiKam, exiftool) read
it as ordinary XMP:

  xmp:CreatorTool        "deepskyproc 1.7.0"
  xmp:CreateDate         when the picture was written
  xmpMM:History          one event, action "produced": its time, the tool (and astrocore's version)
                         as softwareAgent, and a line of what was done as parameters
  astroproc:Tool, Version, AstrocoreVersion, Step, Look, Object
  astroproc:Options      the step's options as JSON
  astroproc:Inputs       the files it was made from, by name only

Only file names go in, never folders, since a picture is often shared and a folder can name its
owner; an option whose value is a path is left out for the same reason. A JPEG holds at most about
64 KB of XMP: when the options would not fit, they are left out and the rest still goes in.

How a tool uses it: it wraps its finish step in `processing(history)`, and astrocore.render's
write_jpeg and write_tiff16 embed the current history in every picture they write (a call can pass
its own with `history=`). `read(path)` gives the history back as a dict.

This module uses the standard library only. Writing the XMP never fails a run: a picture that
can't take it is left as it was.
"""
from __future__ import annotations

import contextlib
import contextvars
import datetime as dt
import json
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

NS = {
    "x": "adobe:ns:meta/",
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "xmp": "http://ns.adobe.com/xap/1.0/",
    "xmpMM": "http://ns.adobe.com/xap/1.0/mm/",
    "stEvt": "http://ns.adobe.com/xap/1.0/sType/ResourceEvent#",
    "astroproc": "https://github.com/mayersjd/AstroProc/ns/xmp/1.0/",
}
JPEG_HEADER = b"http://ns.adobe.com/xap/1.0/\x00"
JPEG_MAX = 65533 - len(JPEG_HEADER)        # an APP1 segment's room for the packet
TIFF_XMP_TAG = 700                         # XMLPacket
FIELDS = ("tool", "version", "astrocore", "step", "look", "object")

_CURRENT: contextvars.ContextVar[dict | None] = contextvars.ContextVar("astroproc_xmp_history", default=None)

for _p, _u in NS.items():
    ET.register_namespace(_p, _u)


# ============================================================================ the current history
@contextlib.contextmanager
def processing(history: dict | None):
    """Pictures written inside this block carry `history` (None: none)."""
    token = _CURRENT.set(dict(history) if history else None)
    try:
        yield
    finally:
        _CURRENT.reset(token)


def current() -> dict | None:
    """The history the pictures written now carry, or None."""
    h = _CURRENT.get()
    return dict(h) if h else None


def with_look(look: str) -> dict | None:
    """The current history for one look's pictures (None outside a `processing` block)."""
    h = current()
    if h is not None:
        h["look"] = look
    return h


def tool_version(tool: str) -> str:
    """A tool's version (its package's __version__), or "" when it can't be found."""
    import importlib
    try:
        return str(getattr(importlib.import_module(tool), "__version__", "") or "")
    except Exception:  # noqa: BLE001 - any tool name may come in; no version is no harm
        return ""


def history(tool: str, version: str | None, step: str, options: dict | None = None, inputs=(), object_name: str = "",
            **extra) -> dict:
    """A history record: the tool and its version (None: looked up), the step, its options and its
    inputs."""
    from . import __version__ as core_version
    if version is None:
        version = core_version if tool == "astrocore" else tool_version(tool)
    h = {"tool": tool, "version": str(version), "astrocore": core_version, "step": step,
         "options": options or {}, "inputs": [str(i) for i in inputs]}
    if object_name:
        h["object"] = object_name
    h.update(extra)
    return h


# ============================================================================ building and parsing
_PATHLIKE = re.compile(r"[\\/]|^[A-Za-z]:")


def _clean_value(v):
    """A JSON-safe copy of an option: no paths, no NaN, nothing that isn't plain data."""
    if isinstance(v, bool) or v is None or isinstance(v, int):
        return v
    if isinstance(v, float):
        return v if v == v and abs(v) != float("inf") else None
    if isinstance(v, str):
        return None if _PATHLIKE.search(v) else v
    if isinstance(v, dict):
        return _clean_dict(v)
    if isinstance(v, (list, tuple)):
        return _clean_list(v)
    return _clean_item(v)


def _clean_dict(v: dict) -> dict:
    """A dict's entries cleaned; keys starting "_" and values that clean away to nothing are left out."""
    out = {}
    for k, x in v.items():
        if str(k).startswith("_"):
            continue
        c = _clean_value(x)
        if c is not None or x is None:
            out[str(k)] = c
    return out


def _clean_list(v) -> list:
    """A list's items cleaned; text that looks like a path is left out."""
    return [_clean_value(x) for x in v if not (isinstance(x, str) and _PATHLIKE.search(x))]


def _clean_item(v):
    """A numpy scalar as its plain value, cleaned; anything else is dropped."""
    if not hasattr(v, "item"):
        return None
    try:
        return _clean_value(v.item())
    except (ValueError, AttributeError):
        return None


def _name(p) -> str:
    return re.split(r"[\\/]", str(p))[-1]


def _q(prefix: str, tag: str) -> str:
    return f"{{{NS[prefix]}}}{tag}"


def _agent(h: dict) -> str:
    s = f"{h.get('tool', '')} {h.get('version', '')}".strip()
    if h.get("astrocore") and h.get("tool") != "astrocore":
        s += f" (astrocore {h['astrocore']})"
    return s


def _parameters(h: dict) -> str:
    s = str(h.get("step") or "processed")
    if h.get("look"):
        s += f", look {h['look']}"
    if h.get("inputs"):
        s += " from " + ", ".join(h["inputs"])
    return s


def packet(h: dict, with_options: bool = True, when: dt.datetime | None = None) -> bytes:
    """The XMP packet (UTF-8) for a history record."""
    when = (when or dt.datetime.now().astimezone()).isoformat(timespec="seconds")
    inputs = [_name(i) for i in h.get("inputs") or ()]
    h = {**h, "inputs": inputs}
    meta = ET.Element(_q("x", "xmpmeta"))
    rdf = ET.SubElement(meta, _q("rdf", "RDF"))
    d = ET.SubElement(rdf, _q("rdf", "Description"), {_q("rdf", "about"): ""})
    ET.SubElement(d, _q("xmp", "CreatorTool")).text = f"{h.get('tool', '')} {h.get('version', '')}".strip()
    ET.SubElement(d, _q("xmp", "CreateDate")).text = when
    seq = ET.SubElement(ET.SubElement(d, _q("xmpMM", "History")), _q("rdf", "Seq"))
    ev = ET.SubElement(seq, _q("rdf", "li"), {_q("rdf", "parseType"): "Resource"})
    ET.SubElement(ev, _q("stEvt", "action")).text = "produced"
    ET.SubElement(ev, _q("stEvt", "when")).text = when
    ET.SubElement(ev, _q("stEvt", "softwareAgent")).text = _agent(h)
    ET.SubElement(ev, _q("stEvt", "parameters")).text = _parameters(h)
    for f in FIELDS:
        if h.get(f) not in (None, ""):
            tag = "AstrocoreVersion" if f == "astrocore" else f.capitalize()
            ET.SubElement(d, _q("astroproc", tag)).text = str(h[f])
    if with_options and h.get("options"):
        ET.SubElement(d, _q("astroproc", "Options")).text = json.dumps(
            _clean_value(h["options"]), sort_keys=True, separators=(",", ":"))
    if inputs:
        bag = ET.SubElement(ET.SubElement(d, _q("astroproc", "Inputs")), _q("rdf", "Bag"))
        for i in inputs:
            ET.SubElement(bag, _q("rdf", "li")).text = i
    body = ET.tostring(meta, encoding="unicode")
    return ('<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>\n' + body
            + '\n<?xpacket end="w"?>').encode("utf-8")


def parse(data: bytes) -> dict | None:
    """A history record from an XMP packet (None when it holds none of ours)."""
    d = _description(data)
    if d is None:
        return None
    h = _our_fields(d)
    if not h:
        return None
    e = d.find(_q("astroproc", "Options"))
    if e is not None and e.text:
        try:
            h["options"] = json.loads(e.text)
        except ValueError:
            pass
    h["inputs"] = [li.text or "" for li in d.iterfind(f"{_q('astroproc', 'Inputs')}/{_q('rdf', 'Bag')}/{_q('rdf', 'li')}")]
    _add_xmp_fields(h, d)
    return h


def _description(data: bytes):
    """The packet's rdf:Description element, or None when there is no readable one."""
    text = data.decode("utf-8", "replace").lstrip("﻿")
    m = re.search(r"<x:xmpmeta.*</x:xmpmeta>", text, re.S)
    if not m:
        return None
    try:
        root = ET.fromstring(m.group(0))
    except ET.ParseError:
        return None
    return root.find(f"{_q('rdf', 'RDF')}/{_q('rdf', 'Description')}")


def _our_fields(d) -> dict:
    """Our own fields (FIELDS) that the description holds, with text."""
    h: dict = {}
    for f in FIELDS:
        tag = "AstrocoreVersion" if f == "astrocore" else f.capitalize()
        e = d.find(_q("astroproc", tag))
        if e is not None and e.text:
            h[f] = e.text
    return h


def _add_xmp_fields(h: dict, d) -> None:
    """The standard XMP fields: the creating tool, the date and the first history event."""
    for tag, key in (("CreatorTool", "creator_tool"), ("CreateDate", "when")):
        e = d.find(_q("xmp", tag))
        if e is not None and e.text:
            h[key] = e.text
    ev = d.find(f"{_q('xmpMM', 'History')}/{_q('rdf', 'Seq')}/{_q('rdf', 'li')}")
    if ev is not None:
        h["event"] = {k: (ev.findtext(_q("stEvt", k)) or "") for k in ("action", "when", "softwareAgent", "parameters")}


# ============================================================================ JPEG
def _jpeg_segments(data: bytes):
    """(start, end, marker) of each segment before the image data; raises ValueError on a bad file."""
    if data[:2] != b"\xff\xd8":
        raise ValueError("not a JPEG")
    i = 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            raise ValueError("bad JPEG marker")
        marker = data[i + 1]
        if marker in (0xDA, 0xD9):               # start of scan / end: the header is over
            return
        n = struct.unpack(">H", data[i + 2:i + 4])[0]
        yield i, i + 2 + n, marker
        i += 2 + n


def embed_jpeg(path, xmp: bytes) -> bool:
    """Adds (or replaces) the XMP APP1 segment, after the JFIF and Exif segments."""
    path = Path(path)
    data = path.read_bytes()
    segs = list(_jpeg_segments(data))
    end_hdr = segs[-1][1] if segs else 2
    kept = [(s, e, m) for s, e, m in segs
            if not (m == 0xE1 and data[s + 4:s + 4 + len(JPEG_HEADER)] == JPEG_HEADER)]
    at = 0
    for k, (_, _, m) in enumerate(kept):
        if m in (0xE0, 0xE1):
            at = k + 1
    seg = b"\xff\xe1" + struct.pack(">H", 2 + len(JPEG_HEADER) + len(xmp)) + JPEG_HEADER + xmp
    parts = [data[:2], *(data[s:e] for s, e, _ in kept[:at]), seg, *(data[s:e] for s, e, _ in kept[at:]),
             data[end_hdr:]]
    path.write_bytes(b"".join(parts))
    return True


def _read_jpeg(data: bytes) -> bytes | None:
    for s, e, m in _jpeg_segments(data):
        if m == 0xE1 and data[s + 4:s + 4 + len(JPEG_HEADER)] == JPEG_HEADER:
            return data[s + 4 + len(JPEG_HEADER):e]
    return None


# ============================================================================ TIFF
_TYPE_SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}


def _tiff_ifd0(f):
    """(byte order, offset of IFD0, its entries as (tag, type, count, raw 4 bytes), next IFD offset)."""
    f.seek(0)
    head = f.read(8)
    if head[:2] == b"II":
        bo = "<"
    elif head[:2] == b"MM":
        bo = ">"
    else:
        raise ValueError("not a TIFF")
    if struct.unpack(bo + "H", head[2:4])[0] != 42:
        raise ValueError("not a classic TIFF (BigTIFF is left as it is)")
    off = struct.unpack(bo + "I", head[4:8])[0]
    f.seek(off)
    n = struct.unpack(bo + "H", f.read(2))[0]
    entries = []
    for _ in range(n):
        tag, typ, count = struct.unpack(bo + "HHI", f.read(8))
        entries.append((tag, typ, count, f.read(4)))
    nxt = struct.unpack(bo + "I", f.read(4))[0]
    return bo, off, entries, nxt


def embed_tiff(path, xmp: bytes) -> bool:
    """Adds (or replaces) the XMLPacket tag of IFD0."""
    return set_tiff_tag(path, TIFF_XMP_TAG, 1, xmp)


def set_tiff_tag(path, tag: int, typ: int, data: bytes) -> bool:
    """Adds (or replaces) a tag of IFD0 whose value is `data` (type BYTE or UNDEFINED). The data and a new IFD0
    go at the end of the file and the header points at the new IFD; everything else stays where it is.
    Also used for the colour profile (astrocore.colourprofile)."""
    with open(path, "r+b") as f:
        bo, _, entries, nxt = _tiff_ifd0(f)
        f.seek(0, 2)
        end = f.tell()
        if end + len(data) + 12 * (len(entries) + 1) + 64 > 0xFFFFFFFF:
            return False
        pad = end % 2
        f.write(b"\0" * pad)
        data_at = end + pad
        f.write(data)
        entries = [e for e in entries if e[0] != tag]
        raw = data.ljust(4, b"\0") if len(data) <= 4 else struct.pack(bo + "I", data_at)
        entries.append((tag, typ, len(data), raw))
        entries.sort(key=lambda e: e[0])
        here = f.tell()
        pad = here % 2
        f.write(b"\0" * pad)
        ifd_at = here + pad
        f.write(struct.pack(bo + "H", len(entries)))
        for t, ty, count, rw in entries:
            f.write(struct.pack(bo + "HHI", t, ty, count) + rw)
        f.write(struct.pack(bo + "I", nxt))
        f.seek(4)
        f.write(struct.pack(bo + "I", ifd_at))
    return True


def read_tiff_tag(path, tag: int) -> bytes | None:
    """The raw value of a tag of IFD0, or None."""
    with open(path, "rb") as f:
        bo, _, entries, _ = _tiff_ifd0(f)
        for t, typ, count, raw in entries:
            if t != tag:
                continue
            size = _TYPE_SIZE.get(typ, 1) * count
            if size <= 4:
                return raw[:size]
            f.seek(struct.unpack(bo + "I", raw)[0])
            return f.read(size)
    return None


def _read_tiff(path) -> bytes | None:
    return read_tiff_tag(path, TIFF_XMP_TAG)


# ============================================================================ the public calls
def embed(path, h: dict | None = None) -> bool:
    """Writes history `h` (default: the current one) into a JPEG or TIFF file. False when there was
    nothing to write or the file couldn't take it; the picture is then left as it was."""
    h = h if h is not None else current()
    if not h:
        return False
    suffix = Path(path).suffix.lower()
    try:
        if suffix in (".jpg", ".jpeg"):
            data = packet(h)
            if len(data) > JPEG_MAX:
                data = packet(h, with_options=False)
            if len(data) > JPEG_MAX:
                return False
            return embed_jpeg(path, data)
        if suffix in (".tif", ".tiff"):
            return embed_tiff(path, packet(h))
    except (OSError, ValueError, struct.error):
        return False
    return False


def read_packet(path) -> bytes | None:
    """The raw XMP packet of a JPEG or TIFF file, or None."""
    suffix = Path(path).suffix.lower()
    try:
        if suffix in (".jpg", ".jpeg"):
            return _read_jpeg(Path(path).read_bytes())
        if suffix in (".tif", ".tiff"):
            return _read_tiff(path)
    except (OSError, ValueError, struct.error):
        return None
    return None


def read(path) -> dict | None:
    """The processing history written into a finished JPEG or TIFF, or None."""
    data = read_packet(path)
    return parse(data) if data else None
