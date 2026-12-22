"""The file viewer's loaders (#81), without Qt: what kind a file is, and its contents as the viewer shows them.

- **CSV**: read with its encoding, byte-order mark, line endings, delimiter and quoting as they are, and saved
  back changing only the cells that were edited: every other record keeps its own bytes, so an unedited save
  is byte-identical. A copy of the file as it was goes to `<name>.csv.bak` first (one level). A file changed
  on disk since it was read raises ChangedOnDisk, unless the save is forced.
- **JSON**: the parsed value as tree rows, and the text.
- **FITS**: the first picture in the file (a compressed or multi-part file too, through astropy), its header
  and a list of the file's parts.
- **Pictures with linear data** (a 16-bit or 32-bit TIFF, FITS): stretched to 8 bits for display.
- **SER, NPY, NPZ**: a short summary (size, frames, arrays) read from their headers, without loading the data.

numpy is imported here; astropy only when a FITS file is opened, so the window starts as fast as before.
"""
from __future__ import annotations

import csv
import io
import json
import os
import shutil
import struct
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

PICTURE = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
KINDS = {".gif": "movie", ".json": "json", ".csv": "csv", ".md": "markdown", ".txt": "text", ".log": "log",
         ".html": "html", ".htm": "html", ".tif": "tiff", ".tiff": "tiff", ".fits": "fits", ".fit": "fits",
         ".fts": "fits", ".fz": "fits", ".mp4": "video", ".ser": "summary", ".npz": "summary", ".npy": "summary"}
LARGE_BYTES = 200 * 1024 * 1024      # a file bigger than this asks before it loads


def kind_of(path) -> str | None:
    """'picture', 'movie', 'json', 'csv', 'markdown', 'text', 'log', 'html', 'tiff', 'fits', 'video' or
    'summary'; None for a file the viewer doesn't show (it opens in the system's program)."""
    ext = Path(path).suffix.lower()
    return "picture" if ext in PICTURE else KINDS.get(ext)


def too_large(path) -> bool:
    try:
        return os.path.getsize(path) > LARGE_BYTES
    except OSError:
        return False


def stamp(path) -> tuple[int, int]:
    """What says a file changed on disk: its modification time (ns) and size."""
    st = os.stat(path)
    return st.st_mtime_ns, st.st_size


# --------------------------------------------------------------------------------------------- CSV
class ChangedOnDisk(Exception):
    """The file changed on disk since it was read."""


@dataclass
class CsvDoc:
    path: Path
    rows: list[list[str]]            # the cells, record by record
    raw: list[str]                   # each record's own text, without its line ending
    ends: list[str]                  # each record's line ending ("" for a last record without one)
    encoding: str
    bom: bool
    delimiter: str
    quotechar: str
    stamp: tuple[int, int]
    original: bytes = field(repr=False, default=b"")


def _records(text: str) -> tuple[list[str], list[str]]:
    """The text split into records at line endings outside quotes: (records, their line endings)."""
    recs, ends, start, i, quoted, n = [], [], 0, 0, False, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            quoted = not quoted
        elif not quoted and c in "\r\n":
            end = "\r\n" if text.startswith("\r\n", i) else c
            recs.append(text[start:i])
            ends.append(end)
            i += len(end)
            start = i
            continue
        i += 1
    if start < n:
        recs.append(text[start:])
        ends.append("")
    return recs, ends


def _decode(data: bytes) -> tuple[str, str, bool]:
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8"), "utf-8", True
    try:
        return data.decode("utf-8"), "utf-8", False
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace"), "cp1252", False


def _dialect(text: str) -> tuple[str, str]:
    try:
        d = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
        return d.delimiter, d.quotechar or '"'
    except csv.Error:
        return ",", '"'


def read_csv(path) -> CsvDoc:
    path = Path(path)
    data = path.read_bytes()
    text, enc, bom = _decode(data)
    delim, quote = _dialect(text)
    raw, ends = _records(text)
    rows = [next(csv.reader([r], delimiter=delim, quotechar=quote), []) for r in raw]
    return CsvDoc(path, rows, raw, ends, enc, bom, delim, quote, stamp(path), data)


def _line(doc: CsvDoc, cells: list[str]) -> str:
    buf = io.StringIO()
    csv.writer(buf, delimiter=doc.delimiter, quotechar=doc.quotechar, lineterminator="").writerow(cells)
    return buf.getvalue()


def csv_bytes(doc: CsvDoc, rows: list[list[str]]) -> bytes:
    """The file's bytes with `rows` in place of doc.rows: records whose cells are unchanged keep their own
    text, edited ones are written in the file's own delimiter and quoting. Rows can't be added or removed."""
    if len(rows) != len(doc.rows):
        raise ValueError("rows can't be added or removed")
    parts = [(r if new == old else _line(doc, new)) + e
             for r, e, old, new in zip(doc.raw, doc.ends, doc.rows, rows, strict=True)]
    out = "".join(parts).encode(doc.encoding, errors="replace")
    return (b"\xef\xbb\xbf" if doc.bom else b"") + out


def save_csv(doc: CsvDoc, rows: list[list[str]], force: bool = False) -> Path:
    """Save the edited cells: the file as it was to <name>.bak first, then the new bytes. Raises
    ChangedOnDisk when the file changed since it was read (unless force). Returns the backup's path."""
    if not force and stamp(doc.path) != doc.stamp:
        raise ChangedOnDisk(str(doc.path))
    bak = doc.path.with_name(doc.path.name + ".bak")
    shutil.copy2(doc.path, bak)
    data = csv_bytes(doc, rows)
    doc.path.write_bytes(data)
    doc.rows, doc.raw = [list(r) for r in rows], [p for p in _records(_decode(data)[0])[0]]
    doc.stamp, doc.original = stamp(doc.path), data
    return bak


# -------------------------------------------------------------------------------------------- JSON
def read_json(path) -> tuple[object, str, str | None]:
    """(value, text, error): the parsed value (None when it doesn't parse), the file's text, and why not."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    try:
        return json.loads(text), text, None
    except ValueError as e:
        return None, text, str(e)


def json_rows(value) -> list[tuple[str, str, object]]:
    """A JSON object's or list's children as (key, what it shows, the child when it has children of its own)."""
    items = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else []
    out = []
    for k, v in items:
        if isinstance(v, dict):
            out.append((str(k), f"{{{len(v)}}}", v))
        elif isinstance(v, list):
            out.append((str(k), f"[{len(v)}]", v))
        else:
            out.append((str(k), json.dumps(v, ensure_ascii=False), None))
    return out


def read_text(path) -> str:
    return Path(path).read_text(encoding="utf-8", errors="replace")


# --------------------------------------------------------------------------- pictures with linear data
def stretch(a, linear: bool | None = None):
    """An array (H x W, H x W x 3/4, or a 3 x H x W cube) as an 8-bit picture for display: black and white
    points from its percentiles, and an asinh stretch when the data is linear (its middle far below its top,
    as a stack's is). Returns (uint8 array H x W or H x W x 3, a note on what was done)."""
    import numpy as np
    a = np.asarray(a, dtype=np.float64)
    if a.ndim == 3 and a.shape[0] in (3, 4) and a.shape[2] not in (3, 4):
        a = np.moveaxis(a, 0, -1)
    if a.ndim == 3:
        a = a[..., :3]
    a = np.where(np.isfinite(a), a, np.nan)
    lo, mid, hi = np.nanpercentile(a, [0.5, 50, 99.8]) if np.isfinite(a).any() else (0.0, 0.0, 1.0)
    span = (hi - lo) or 1.0
    x = np.clip((np.nan_to_num(a, nan=lo) - lo) / span, 0, 1)
    if linear is None:
        linear = (mid - lo) / span < 0.15
    if linear:
        k = 50.0
        x = np.arcsinh(k * x) / np.arcsinh(k)
    note = "stretched for display (asinh)" if linear else "levels set for display"
    return (x * 255 + 0.5).astype(np.uint8), note


@dataclass
class FitsView:
    data: object                      # the picture's array, or None when the file has none
    header: str                       # its header, one card a line
    parts: list[str]                  # the file's parts (HDUs): number, name, kind, size
    note: str                         # which part and plane is shown


def _hdu_line(i: int, h) -> str:
    shape = getattr(h, "shape", None) or ()
    kind = type(h).__name__.replace("HDU", "")
    return f"{i}: {h.name or '(no name)'}, {kind}" + (f", {' x '.join(str(s) for s in shape)}" if shape else "")


def read_fits(path) -> FitsView:
    """The first part of a FITS file that holds a picture (astropy: compressed and multi-part files too),
    its header and the file's parts. A cube shows its first plane, unless it is 3 colour planes."""
    from astropy.io import fits
    with fits.open(path, memmap=False) as hdul:
        parts = [_hdu_line(i, h) for i, h in enumerate(hdul)]
        for i, h in enumerate(hdul):
            if h.is_image and h.data is not None and h.data.ndim >= 2:
                data, note = h.data, f"part {i}"
                if data.ndim == 3 and data.shape[0] not in (3, 4):
                    note += f", plane 1 of {data.shape[0]}"
                    data = data[0]
                elif data.ndim > 3:
                    data = data.reshape((-1,) + data.shape[-2:])[0]
                    note += ", its first plane"
                return FitsView(data.copy(), h.header.tostring(sep="\n", endcard=False, padding=False).rstrip(),
                                parts, note)
        head = hdul[0].header.tostring(sep="\n", endcard=False, padding=False).rstrip()
    return FitsView(None, head, parts, "no picture in this file (tables only)")


# ------------------------------------------------------------------------------------------ summaries
SER_COLOURS = {0: "mono", 8: "Bayer RGGB", 9: "Bayer GRBG", 10: "Bayer GBRG", 11: "Bayer BGGR", 16: "Bayer CYYM",
               17: "Bayer YCMY", 18: "Bayer YMCY", 19: "Bayer MYYC", 100: "RGB", 101: "BGR"}


def _ser(path: Path) -> list[str]:
    with open(path, "rb") as fh:
        head = fh.read(178)
    if len(head) < 178 or not head.startswith(b"LUCAM-RECORDER"):
        return ["Not a SER video (its header is missing)."]
    _lu, colour, _le, w, h, depth, frames = struct.unpack("<7i", head[14:42])
    obs, inst, tel = (head[o:o + 40].split(b"\0")[0].decode("latin-1").strip() for o in (42, 82, 122))
    lines = [f"SER video: {frames} frames of {w} x {h}, {depth}-bit, {SER_COLOURS.get(colour, f'colour {colour}')}"]
    lines += [f"{k}: {v}" for k, v in (("Camera", inst), ("Telescope", tel), ("Observer", obs)) if v]
    return lines


def _npy_header(fh) -> tuple[tuple, str]:
    import numpy as np
    version = np.lib.format.read_magic(fh)
    shape, _fortran, dtype = (np.lib.format.read_array_header_1_0(fh) if version == (1, 0)
                              else np.lib.format.read_array_header_2_0(fh))
    return shape, str(dtype)


def _shape(shape) -> str:
    return " x ".join(str(s) for s in shape) or "a single value"


def _npy(path: Path) -> list[str]:
    with open(path, "rb") as fh:
        shape, dtype = _npy_header(fh)
    return [f"numpy array: {_shape(shape)}, {dtype}"]


def _npz(path: Path) -> list[str]:
    lines = []
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            with z.open(name) as fh:
                shape, dtype = _npy_header(fh)
            lines.append(f"{name.removesuffix('.npy')}: {_shape(shape)}, {dtype}")
    return [f"numpy archive: {len(lines)} array{'s' if len(lines) != 1 else ''}"] + lines


def summary(path) -> list[str]:
    """A SER, NPY or NPZ file in a few lines, read from its headers (the data isn't loaded)."""
    path = Path(path)
    ext = path.suffix.lower()
    try:
        lines = _ser(path) if ext == ".ser" else _npy(path) if ext == ".npy" else _npz(path)
    except (OSError, ValueError, zipfile.BadZipFile, struct.error) as e:
        lines = [f"Couldn't read it: {e}"]
    return lines + [f"{os.path.getsize(path) / 1e6:.1f} MB"]
