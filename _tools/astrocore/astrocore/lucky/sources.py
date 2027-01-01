"""Frame sources of the lucky-imaging tools (planetproc, solarproc, lunarproc): SER, raw/compressed
AVI, MP4/MOV (OpenCV), still-image sequences (JPEG/TIFF/PNG), camera raw files (CR2, CR3, NEF, ARW, DNG ...)
and FITS (mono, Bayer or RGB; one file, a cube or a sequence).

Every source exposes the same small interface:

    src.n_frames, src.width, src.height
    src.bayer        -> None or 'RGGB' / 'GRBG' / 'GBRG' / 'BGGR' (frames are single-plane CFA)
    src.channels     -> 1 (mono or CFA) or 3 (BGR)
    src.max_value    -> full-scale value of the raw data (255, 4095, 65535 ...)
    src.timestamps() -> np.ndarray of UNIX seconds (UTC) per frame, or None
    src.iter_frames(indices=None) -> yields (index, ndarray) in increasing index order
    src.close()

Frames are returned in their native dtype (uint8/uint16) and orientation. Camera raw files are laid
out as a Bayer mosaic with the black level taken off (so 0 is black and `max_value` the white level);
FITS frames keep their values (a 16-bit file is 0..65535). `describe(src)` gives what a source knows
about its capture (camera, exposure, gain, filter, start time ...) for the gear match and the report.
"""
from __future__ import annotations

import datetime as _dt
import multiprocessing
import os
import re
import struct
from pathlib import Path

import cv2
import numpy as np

from .. import cvfiles as _cvfiles
from .. import resources as _resources
from .. import zips

VIDEO_EXTS = {".ser", ".avi", ".mp4", ".mov", ".m4v", ".mkv", ".wmv"}
STILL_EXTS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}     # read by OpenCV
FITS_EXTS = {".fit", ".fits", ".fts"}
RAW_EXTS = {".cr2", ".cr3", ".nef", ".arw", ".dng", ".orf", ".rw2", ".raf", ".pef"}
# still images, FITS too (it used to be listed but could not be read)
IMAGE_EXTS = STILL_EXTS | {".fit", ".fits"}

_SER_COLOR = {0: None, 8: "RGGB", 9: "GRBG", 10: "GBRG", 11: "BGGR",
              100: "RGB", 101: "BGR"}
_NET_EPOCH_TICKS = 621355968000000000  # .NET ticks at 1970-01-01
SER_FIRST_UTC = 946684800.0             # 2000-01-01: no SER video is older


def _ticks_to_unix(t):
    return (np.asarray(t, dtype=np.float64) - _NET_EPOCH_TICKS) / 1e7


# --------------------------------------------------------------------------- SER
def _read_ser_header(path, name):
    """A SER file's 178-byte header: (colour id, width, height, bit depth, frame count,
    (observer, instrument, telescope), UTC date ticks). `name` is the path as given, for the error."""
    with zips.open(path) as f:
        hdr = f.read(178)
    if len(hdr) < 178 or not hdr[:6].startswith(b"LUCAM-"):
        raise ValueError(f"{name}: not a SER file")
    (_lu, color, _le, w, h, depth, n) = struct.unpack("<7i", hdr[14:42])
    if w <= 0 or h <= 0 or not 1 <= depth <= 16:
        raise ValueError(f"{name}: damaged SER header (it says {w} x {h} pixels of {depth} bits)")
    names = tuple(hdr[a:b].split(b"\0")[0].decode("latin1").strip()
                  for a, b in ((42, 82), (82, 122), (122, 162)))
    _dt_local, dt_utc = struct.unpack("<2q", hdr[162:178])
    return color, w, h, depth, n, names, dt_utc


def _ser_colour(color, bayer_override):
    """A SER colour id's Bayer pattern (or the override) and its RGB/BGR order, each None when not one."""
    cfa = _SER_COLOR.get(color)
    bayer = bayer_override or (cfa if cfa in ("RGGB", "GRBG", "GBRG", "BGGR") else None)
    return bayer, (cfa if cfa in ("RGB", "BGR") else None)


def _header_time(ticks: int) -> float | None:
    """A SER header's UTC date as UNIX seconds; None when it isn't filled in or can't be right (before 2000, or
    ahead of this computer's clock by more than a day)."""
    t = float(_ticks_to_unix(ticks))
    return t if SER_FIRST_UTC <= t <= _dt.datetime.now(_dt.timezone.utc).timestamp() + 86400 else None


class SerSource:
    kind = "ser"

    def __init__(self, path, bayer_override=None):
        self.path = Path(path)
        color, w, h, depth, n, names, dt_utc = _read_ser_header(self.path, path)
        self.observer, self.instrument, self.telescope = names
        self.width, self.height, self.depth = w, h, depth
        planes = 3 if color in (100, 101) else 1
        bpp = 2 if depth > 8 else 1
        frame_bytes = w * h * planes * bpp
        size = zips.stat(self.path).st_size
        avail = (size - 178) // frame_bytes
        if avail < 1:
            raise ValueError(f"{path}: no whole frame in the file ({size:,} bytes; one frame of {w} x {h} "
                             f"pixels needs {frame_bytes:,}): cut short, or a damaged header")
        self.n_frames_header = int(n)      # what the header says, for cut_short(): 0 while still recording
        if n <= 0 or n > avail:  # truncated / unfinished capture
            n = int(avail)
        self.n_frames = int(n)
        self.channels = planes
        self.bayer, self._rgb_order = _ser_colour(color, bayer_override)
        # Most writers (SharpCap, FireCapture) store 16-bit little-endian whatever the flag says.
        dtype = np.dtype("<u2") if bpp == 2 else np.dtype("u1")
        shape = (self.n_frames, h, w, planes) if planes == 3 else (self.n_frames, h, w)
        self._file = zips.local(self.path)
        self._mm = np.memmap(self._file, dtype=dtype, mode="r", offset=178, shape=shape)
        self.max_value = 255 if bpp == 1 else 65535
        self.bytes_per_frame = frame_bytes
        self._trailer_off = 178 + frame_bytes * self.n_frames
        self._size = size
        self.header_utc = _header_time(dt_utc)      # the capture's start, for a file with no frame times
        self.fps = None

    def timestamps(self):
        need = self.n_frames * 8
        if self._size - self._trailer_off >= need:
            with open(self._file, "rb") as f:
                f.seek(self._trailer_off)
                t = np.frombuffer(f.read(need), dtype="<i8")
            if np.all(t > _NET_EPOCH_TICKS) and np.all(np.diff(t) >= 0):
                return _ticks_to_unix(t)
        return None

    def read(self, i):
        fr = np.asarray(self._mm[i])
        if self._rgb_order == "RGB":
            fr = fr[..., ::-1]
        return fr

    def iter_frames(self, indices=None):
        idx = range(self.n_frames) if indices is None else sorted(indices)
        for i in idx:
            yield i, self.read(i)

    def close(self):
        self._mm = None


# --------------------------------------------------------------------------- raw AVI
class RawAviSource:
    """Uncompressed 8/16-bit single-plane AVI (SharpCap/FireCapture RAW8 'Y800'/pal8).

    Parses the RIFF structure (including OpenDML AVIX extensions) to index frames,
    giving fast random access and the untouched Bayer mosaic.
    """
    kind = "avi_raw"

    def __init__(self, path, bayer=None):
        self.path = Path(path)
        self._f = open(zips.local(self.path), "rb")
        self.width = self.height = None
        self.bitcount = None
        self.bottom_up = False
        self._offsets = []
        self.fps = None
        try:
            self._parse()
            if not self._offsets:
                raise ValueError("no raw frames found")
        except BaseException:
            self._f.close()          # open_source falls back to VideoSource on the same file
            raise
        self.n_frames = len(self._offsets)
        self.channels = 1
        self.bayer = bayer
        self.max_value = 255 if self.bitcount == 8 else 65535
        self.depth = self.bitcount

    def _parse(self):
        f = self._f
        size = os.fstat(f.fileno()).st_size
        pos = 0
        while pos + 12 <= size:
            f.seek(pos)
            hdr = f.read(12)
            cid, csz = hdr[:4], struct.unpack("<I", hdr[4:8])[0]
            if cid != b"RIFF":
                break
            self._walk(pos + 12, pos + 8 + csz)
            pos += 8 + csz + (csz & 1)

    def _walk(self, start, end):
        f = self._f
        pos = start
        while pos + 8 <= end:
            f.seek(pos)
            h = f.read(8)
            if len(h) < 8:
                return
            cid, csz = h[:4], struct.unpack("<I", h[4:8])[0]
            if cid == b"LIST":
                f.seek(pos + 8)
                self._walk(pos + 12, pos + 8 + csz)
            elif cid == b"strh":
                self._stream_header(f.read(min(csz, 56)))
            elif cid == b"strf" and self.width is None:
                self._stream_format(f.read(min(csz, 40)))
            elif cid[2:4] in (b"db", b"dc") and self.width:
                stride = ((self.width * self.bitcount // 8) + 3) & ~3
                if csz >= stride * self.height:
                    self._offsets.append(pos + 8)
            pos += 8 + csz + (csz & 1)

    def _stream_header(self, d: bytes) -> None:
        """A stream header (strh): the video stream's frame rate."""
        if d[:4] == b"vids" and len(d) >= 28:
            scale, rate = struct.unpack("<2I", d[20:28])
            if scale:
                self.fps = rate / scale

    def _stream_format(self, d: bytes) -> None:
        """The video stream's format (strf, a BITMAPINFOHEADER): its size and bit depth; raises ValueError
        for a compressed AVI or a bit depth other than 8 or 16."""
        if len(d) < 16:
            return
        _bs, w, hgt, _pl, bc = struct.unpack("<IiiHH", d[:16])
        comp = d[16:20] if len(d) >= 20 else b"\0\0\0\0"
        if comp not in (b"\0\0\0\0", b"Y800", b"Y8  ", b"GREY", b"Y16 "):
            raise ValueError(f"compressed AVI ({comp!r})")
        self.width, self.bitcount = w, bc
        self.height = abs(hgt)
        self.bottom_up = hgt > 0 and comp == b"\0\0\0\0"
        if bc not in (8, 16):
            raise ValueError(f"unsupported AVI bit depth {bc}")

    def timestamps(self):
        return None

    def read(self, i):
        stride = ((self.width * self.bitcount // 8) + 3) & ~3
        self._f.seek(self._offsets[i])
        buf = self._f.read(stride * self.height)
        dt = np.uint8 if self.bitcount == 8 else np.dtype("<u2")
        a = np.frombuffer(buf, dtype=np.uint8).reshape(self.height, stride)
        a = a[:, : self.width * self.bitcount // 8]
        if dt is not np.uint8:
            a = a.view("<u2")
        if self.bottom_up:
            a = a[::-1]
        return np.ascontiguousarray(a)

    def iter_frames(self, indices=None):
        idx = range(self.n_frames) if indices is None else sorted(indices)
        for i in idx:
            yield i, self.read(i)

    def close(self):
        try:
            self._f.close()
        except Exception:
            pass


# --------------------------------------------------------------------------- compressed video
DECODE_THREADS = 8                  # that decode one video, at most
DECODE_SHARE: int | None = None     # in a process that works on one of several captures (lucky.sidebyside): how many
                                    # threads may decode its video
_TURNS = {90: -1, 180: 2, 270: 1}   # a video's note to turn its frames (degrees clockwise) as np.rot90's k


def decode_threads() -> int:
    """How many threads decode a video. Captures processed side by side each get their share (DECODE_SHARE), and
    any other worker process decodes on one: the others are busy already."""
    if DECODE_SHARE is not None:
        return max(1, min(DECODE_THREADS, DECODE_SHARE))
    if multiprocessing.parent_process() is not None:
        return 1
    return min(DECODE_THREADS, _resources.cores_to_use())


def _open_video(path, threads: int):
    """The video opened by OpenCV, decoded on that many threads: OpenCV itself takes one. The frames are the same
    for any number. Where that can't be asked for (another OpenCV, or a file FFmpeg doesn't read), as OpenCV opens it."""
    prop = getattr(cv2, "CAP_PROP_N_THREADS", None)
    if threads > 1 and prop is not None:
        try:
            cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG, [prop, int(threads)])
            if cap.isOpened():
                return cap
            cap.release()
        except cv2.error:
            pass
    return cv2.VideoCapture(str(path))


def _leave_unturned(cap) -> int:
    """Have OpenCV hand a video's frames over as they were recorded, not turned as the file asks for (a phone held
    upright): np.rot90's k that turns them, or 0 when there is nothing to turn or OpenCV can't leave it."""
    try:
        k = _TURNS.get(int(cap.get(cv2.CAP_PROP_ORIENTATION_META)), 0)
        if k and cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0) and not cap.get(cv2.CAP_PROP_ORIENTATION_AUTO):
            return k
    except (AttributeError, cv2.error):
        pass
    return 0


class VideoSource:
    """Any OpenCV/FFmpeg-decodable video (phone MP4/MOV, DSLR movies, compressed AVI).

    turned_views: for a tool that needs only a small part of each frame. The frames of a video that asks to be
    turned are then views of the frames as recorded (np.rot90), with the same shape and values: turning every whole
    frame takes longer than decoding it. A part of one has to be copied (np.ascontiguousarray) before OpenCV works
    on it. threads: that decode it (decode_threads())."""
    kind = "video"

    def __init__(self, path, turned_views=False, threads=None):
        self.path = Path(path)
        self.turned_views, self.threads = turned_views, threads
        self._file = zips.local(self.path)
        cap = cv2.VideoCapture(str(self._file))
        if not cap.isOpened():
            raise ValueError(f"cannot open video {path}")
        self.fps = cap.get(cv2.CAP_PROP_FPS) or None
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        ok, fr = cap.read()
        cap.release()
        if not ok:
            raise ValueError(f"cannot decode video {path}")
        self.height, self.width = fr.shape[:2]
        self.n_frames = max(n, 1)
        self.channels = 3
        self.bayer = None
        self.max_value = 255 if fr.dtype == np.uint8 else 65535
        self.depth = 8 if fr.dtype == np.uint8 else 16
        self.start_utc = mp4_creation_time(self._file)

    def timestamps(self):
        if self.fps and self.start_utc:
            return self.start_utc + np.arange(self.n_frames) / self.fps
        return None

    def iter_frames(self, indices=None):
        want = None if indices is None else set(int(i) for i in indices)
        last = None if want is None else (max(want) if want else -1)
        cap = _open_video(self._file, self.threads or decode_threads())
        turn = _leave_unturned(cap) if self.turned_views else 0
        i = 0
        try:
            while True:
                if last is not None and i > last:
                    break
                if want is not None and i not in want:
                    if not cap.grab():
                        break
                    i += 1
                    continue
                ok, fr = cap.read()
                if not ok:
                    break
                yield i, (np.rot90(fr, turn) if turn else fr)
                i += 1
        finally:
            cap.release()
        if indices is None:
            self.n_frames = i  # container frame counts are sometimes wrong

    def close(self):
        pass


# --------------------------------------------------------------------------- image sequence
class ImageSequenceSource:
    kind = "images"

    def __init__(self, paths):
        self.paths = [Path(p) for p in paths]
        first = _imread(self.paths[0])
        if first is None:
            raise ValueError(f"cannot read {self.paths[0]}")
        self.height, self.width = first.shape[:2]
        self.channels = 1 if first.ndim == 2 else 3
        self.n_frames = len(self.paths)
        self.bayer = None
        self.max_value = 255 if first.dtype == np.uint8 else 65535
        self.depth = 8 if first.dtype == np.uint8 else 16
        self.path = self.paths[0]
        self.fps = None

    def timestamps(self):
        ts = [filename_time(p) for p in self.paths]
        if all(t is not None for t in ts):
            return np.array(ts, dtype=np.float64)
        return None

    def iter_frames(self, indices=None):
        idx = range(self.n_frames) if indices is None else sorted(indices)
        for i in idx:
            im = _imread(self.paths[i])
            if im is None or im.shape[:2] != (self.height, self.width):
                continue  # skip unreadable / differently-sized frames
            if im.ndim == 3 and im.shape[2] == 4:
                im = im[..., :3]
            yield i, im

    def close(self):
        pass


def _imread(p):
    return _cvfiles.imread(p, cv2.IMREAD_UNCHANGED | cv2.IMREAD_IGNORE_ORIENTATION)


def imwrite(path, img):
    """Write a picture on any path: astrocore.cvfiles.imwrite. An 8- or 16-bit JPEG, PNG or TIFF whose name
    doesn't say it is linear carries the sRGB profile (astrocore.colourprofile, #1229)."""
    _cvfiles.imwrite(path, img)
    from .. import colourprofile
    if colourprofile.wanted(path, getattr(img, "dtype", None)):
        colourprofile.embed(path, grey=np.ndim(img) == 2 or np.shape(img)[-1] == 1)


# --------------------------------------------------------------------------- metadata helpers
def mp4_creation_time(path):
    """Read creation_time (UTC) from the 'mvhd' atom of an MP4/MOV, as UNIX seconds."""
    try:
        with open(zips.local(path), "rb") as f:
            size = os.fstat(f.fileno()).st_size
            pos = 0
            while pos + 8 <= size:
                f.seek(pos)
                h = f.read(8)
                sz, typ = struct.unpack(">I", h[:4])[0], h[4:8]
                hl = 8
                if sz == 1:
                    sz = struct.unpack(">Q", f.read(8))[0]
                    hl = 16
                elif sz == 0:
                    sz = size - pos
                if typ == b"moov":
                    f.seek(pos + hl)
                    moov = f.read(min(sz - hl, 1 << 20))
                    k = moov.find(b"mvhd")
                    if k < 0:
                        return None
                    ver = moov[k + 4]
                    if ver == 1:
                        ct = struct.unpack(">Q", moov[k + 8:k + 16])[0]
                    else:
                        ct = struct.unpack(">I", moov[k + 8:k + 12])[0]
                    if ct == 0:
                        return None
                    return ct - 2082844800  # 1904 -> 1970
                if sz < 8:
                    break
                pos += sz
    except Exception:
        return None
    return None


_FN_PATTERNS = [
    # SharpCap: 2026-01-10-0300_0  (UTC)
    (re.compile(r"(\d{4})-(\d{2})-(\d{2})-(\d{2})(\d{2})_(\d)"), "sharpcap"),
    # FireCapture: Jupiter_260110_030015 or 2026-01-10-0300_0-...
    (re.compile(r"(?<!\d)(\d{2})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})(?!\d)"), "fc"),
    # phones/cameras: 20210718_005352 (local time)
    (re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})[_-](\d{2})(\d{2})(\d{2})"), "local"),
]


def filename_time(path, local_utc_offset_h=None):
    """Best-effort capture time from a filename, as UNIX seconds (UTC where knowable)."""
    name = Path(path).stem
    m = _FN_PATTERNS[0][0].search(name)
    if m:
        y, mo, d, hh, mm, tenth = map(int, m.groups())
        t = _dt.datetime(y, mo, d, hh, mm, tzinfo=_dt.timezone.utc).timestamp()
        return t + tenth * 6.0
    m = _FN_PATTERNS[2][0].search(name)
    if m:
        y, mo, d, hh, mm, ss = map(int, m.groups())
        try:
            t = _dt.datetime(y, mo, d, hh, mm, ss)
        except ValueError:
            return None
        if local_utc_offset_h is None:
            return t.replace(tzinfo=_dt.timezone.utc).timestamp() - _local_offset_seconds(t)
        return t.replace(tzinfo=_dt.timezone.utc).timestamp() - local_utc_offset_h * 3600
    return None


def _local_offset_seconds(naive):
    try:
        return naive.astimezone().utcoffset().total_seconds()
    except Exception:
        return 0.0


def read_sharpcap_settings(capture_path):
    """Find and parse '<stem>.CameraSettings*.txt' (SharpCap) next to a capture."""
    p = Path(capture_path)
    cands = zips.beside(p, p.stem + ".CameraSettings*.txt") + zips.beside(p, p.stem + "*.CameraSettings*.txt")
    for c in cands:
        d = parse_ini_like(c)
        if d:
            d["_file"] = str(c)
            return d
    # FireCapture writes '<stem>.txt'
    fc = p.with_suffix(".txt")
    if zips.is_file(fc):
        d = parse_ini_like(fc)
        if d:
            d["_file"] = str(fc)
            return d
    return None


def _settings_text(data: bytes) -> str:
    """A capture program's settings file as text, the same on every system: UTF-8 (a byte-order mark is
    dropped), else Windows-1252, which some capture programs write."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def parse_ini_like(path):
    out = {}
    try:
        with zips.open(path) as f:
            text = _settings_text(f.read())
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("[") and line.endswith("]"):
                out.setdefault("Camera", line[1:-1])
                continue
            if "=" in line:
                k, v = line.split("=", 1)
            elif ":" in line:
                k, v = line.split(":", 1)
            else:
                continue
            out[k.strip()] = v.strip()
    except OSError:
        return {}
    return out


def _num(s):
    if s is None:
        return None
    m = re.search(r"[-+]?\d*\.?\d+", str(s))
    return float(m.group()) if m else None


def _exposure_ms(exp) -> float | None:
    """A settings file's exposure in milliseconds ("12.5ms", "0.5s", or a plain number of ms)."""
    exp_ms = _num(exp)
    if exp_ms is not None and exp and "s" in exp and "ms" not in exp:
        exp_ms *= 1000.0
    return exp_ms


def _first_given(d: dict, keys) -> str | None:
    """The first of `keys` the settings give a value for."""
    for k in keys:
        if d.get(k):
            return d.get(k)
    return None


def settings_summary(d):
    """Normalise a SharpCap/FireCapture settings dict to a few common fields."""
    if not d:
        return {}
    out = {
        "camera": d.get("Camera"),
        "gain": _num(d.get("Gain")),
        "exposure_ms": _exposure_ms(d.get("Exposure") or d.get("Shutter")),
        "colour_space": d.get("Colour Space") or d.get("ColorSpace"),
        "temperature_c": _num(d.get("Temperature")),
        "frame_count": _num(d.get("FrameCount")),
        "duration_s": _num(d.get("Duration")),
        "start_utc": d.get("StartCapture"),
        "end_utc": d.get("EndCapture"),
        "frame_type": d.get("FrameType"),
        "filter": _first_given(d, ("Filter", "FilterWheel", "Filter Wheel", "FilterName")),
    }
    return {k: v for k, v in out.items() if v is not None}


def _norm_iso(s):
    """An ISO time without its Z: the times in capture files are UTC, whether or not they say so."""
    return str(s).strip().rstrip("Z")


def parse_iso_utc(s):
    if not s:
        return None
    try:
        return _dt.datetime.fromisoformat(_norm_iso(s)).replace(tzinfo=_dt.timezone.utc).timestamp()
    except ValueError:
        return None


# --------------------------------------------------------------------------- SER writer
_SER_COLOR_ID = {None: 0, "RGGB": 8, "GRBG": 9, "GBRG": 10, "BGGR": 11}


def write_ser(path, frames, bayer=None, instrument="planetproc", times=None, observer="planetproc"):
    """Write an iterable of equally-sized uint8/uint16 frames (mono/CFA or BGR) to a SER file, with
    each frame's time (UNIX seconds, one per frame) in its trailer when `times` is given."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    w = h = depth = None
    color = None
    with open(path, "wb") as f:
        f.write(b"\0" * 178)
        for fr in frames:
            if w is None:
                h, w = fr.shape[:2]
                depth = 16 if fr.dtype == np.uint16 else 8
                color = 101 if fr.ndim == 3 else _SER_COLOR_ID.get(bayer, 0)
            f.write(np.ascontiguousarray(fr.astype("<u2" if depth == 16 else "u1")).tobytes())
            n += 1
        if times is not None and len(times) == n:
            f.write((np.asarray(times, np.float64) * 1e7 + _NET_EPOCH_TICKS).astype("<i8").tobytes())
        f.seek(0)
        f.write(_ser_header_bytes(color, w, h, depth, n, observer, instrument, times))
    return path, n


def _ser_header_bytes(color, w, h, depth, n, observer, instrument, times):
    """The 178-byte SER header for what write_ser wrote (zeros where no frame came), dated by the
    first frame's time when `times` is given."""
    hdr = b"LUCAM-RECORDER" + struct.pack("<7i", 0, color or 0, 0, w or 0, h or 0, depth or 8, n)
    hdr += observer.encode("latin1", "replace")[:40].ljust(40, b"\0") + \
        instrument.encode("latin1", "replace")[:40].ljust(40, b"\0")
    hdr += b"".ljust(40, b"\0")
    t0 = int(times[0] * 1e7 + _NET_EPOCH_TICKS) if times is not None and n else 0
    return hdr + struct.pack("<2q", t0, t0)


# --------------------------------------------------------------------------- shared helpers
_BAYER_LETTER = {0: "R", 1: "G", 2: "B", 3: "G"}


def _bayer_name(cfa):
    """'RGGB' from astrocore's 2x2 colour indices (0 R, 1 G, 2 B, 3 second G), or None."""
    name = "".join(_BAYER_LETTER[int(cfa[y][x])] for y in (0, 1) for x in (0, 1))
    return name if name in ("RGGB", "GRBG", "GBRG", "BGGR") else None


def local_time_to_unix(iso):
    """A camera's local time (EXIF has no zone) as UNIX seconds, using this computer's zone."""
    try:
        t = _dt.datetime.fromisoformat(_norm_iso(iso))
    except ValueError:
        return None
    if t.tzinfo is not None:
        return t.timestamp()
    return t.replace(tzinfo=_dt.timezone.utc).timestamp() - _local_offset_seconds(t)


def describe(src):
    """What a source knows about its capture: its kind, size, depth, Bayer pattern and frame count,
    the first frame's time, and (raw and FITS) camera, exposure, gain, filter and the like."""
    out = {"kind": getattr(src, "kind", None), "n_frames": getattr(src, "n_frames", None),
           "width": getattr(src, "width", None), "height": getattr(src, "height", None),
           "channels": getattr(src, "channels", None), "bayer": getattr(src, "bayer", None),
           "max_value": getattr(src, "max_value", None)}
    try:
        ts = src.timestamps()
    except Exception:  # noqa: BLE001 - a missing trailer or header is no reason to fail a description
        ts = None
    out["start_utc"] = float(ts[0]) if ts is not None and len(ts) else getattr(src, "start_utc", None)
    out.update(getattr(src, "meta", None) or {})
    return {k: v for k, v in out.items() if v is not None}


# --------------------------------------------------------------------------- camera raw
class RawSource:
    """Camera raw files (CR2, CR3, NEF, ARW, DNG, ORF, RW2, RAF, PEF), one or a burst, through
    astrocore.frames.read_mosaic: the Bayer mosaic (X-Trans binned to one, as everywhere in astrocore)
    with the black level of each colour taken off, so 0 is black and `max_value` the white level.
    Frames of another size are skipped, and those that can't be read.

    layouts: for a scan, which needs to know what many files hold but not their pictures. A dict that its calls
    share: only the first file of each camera and frame size is decoded, and the others take its Bayer pattern
    and levels (#1188). Such a source describes its file; open it again without layouts to read frames."""
    kind = "raw"

    def __init__(self, paths, layouts: dict | None = None):
        from .. import frames as _frames
        self._frames = _frames
        self.paths = [Path(p) for p in paths]
        if not self.paths:
            raise ValueError("no raw files")
        self._exif = {}
        shape, meta = self._layout(layouts)
        self.height, self.width = shape
        self.channels = 1
        black = np.asarray(meta["black"], np.float32)
        self.black = float(black.mean())
        self.max_value = max(int(round(float(meta["white"]) - self.black)), 1)
        self.depth = 8 if self.max_value <= 255 else 16
        self.bayer = _bayer_name(meta["cfa"])
        self.n_frames = len(self.paths)
        self.path = self.paths[0]
        self.fps = None
        ex = self.exif(self.paths[0])
        self.meta = {k: v for k, v in {
            "camera": ex.get("camera"), "exposure_s": ex.get("exposure_s"), "iso": ex.get("iso"),
            "focal_mm": ex.get("focal_mm"), "black_level": self.black, "white_level": float(meta["white"]),
        }.items() if v is not None}
        if meta.get("binned", 1) != 1:
            self.meta["binned"] = meta["binned"]

    def _layout(self, layouts: dict | None) -> tuple:
        """(shape, meta) of the frames: read_mosaic's, of the first file that can be read, or an earlier file's
        from the same camera and of the same size (layouts)."""
        key = self._sensor(self.paths[0]) if layouts is not None else None
        if key is not None and key in layouts:
            return layouts[key]
        error = None
        for p in self.paths:
            try:
                img, meta = self._frames.read_mosaic(p)
            except Exception as e:  # noqa: BLE001 - as in iter_frames, a file that can't be read is passed over
                error = error or e
                continue
            if key is not None:
                layouts[key] = (img.shape, meta)
            return img.shape, meta
        raise error

    def _sensor(self, p: Path) -> tuple | None:
        """The camera and the frame's size, from the file's header alone; None when it doesn't say (then the
        file has to be decoded). A damaged header raises, as decoding it would."""
        camera = self.exif(p).get("camera")
        if not camera or self._frames.registered_reader(p).get("mosaic"):
            return None
        import rawpy
        with rawpy.imread(zips.for_rawpy(p)) as raw:
            s = raw.sizes
        return (p.suffix.lower(), camera, s.raw_height, s.raw_width, s.height, s.width, s.top_margin, s.left_margin)

    def exif(self, p: Path) -> dict:
        """A file's EXIF data, read once; {} when it can't be."""
        if p not in self._exif:
            try:
                self._exif[p] = self._frames.read_exif(p) or {}
            except Exception:  # noqa: BLE001 - metadata is a bonus
                self._exif[p] = {}
        return self._exif[p]

    def timestamps(self):
        """Each file's EXIF time (the camera's clock, taken as this computer's zone), else its name; None when a
        file has neither (its own date, which the EXIF reader falls back to, is when it was written)."""
        out = []
        for p in self.paths:
            ex = self.exif(p)
            ts = ex.get("timestamp") if ex.get("timestamp_from") != "file date" else None
            t = local_time_to_unix(ts) if ts else None
            if t is None:
                t = filename_time(p)
            if t is None:
                return None
            out.append(t)
        return np.array(out, dtype=np.float64)

    def _read(self, p):
        img, meta = self._frames.read_mosaic(p)
        if img.shape != (self.height, self.width):
            return None
        cfa = np.asarray(meta["cfa"], int)
        black = np.asarray(meta["black"], np.float32)
        out = img.astype(np.float32, copy=True)
        for y in (0, 1):
            for x in (0, 1):
                out[y::2, x::2] -= black[min(int(cfa[y, x]), len(black) - 1)]
        return np.clip(np.rint(out), 0, 65535).astype(np.uint16)

    def iter_frames(self, indices=None):
        idx = range(self.n_frames) if indices is None else sorted(indices)
        for i in idx:
            try:
                fr = self._read(self.paths[i])
            except Exception:  # noqa: BLE001 - an unreadable frame is skipped, like a bad image
                fr = None
            if fr is not None:
                yield i, fr

    def close(self):
        pass


# --------------------------------------------------------------------------- FITS
NO_BZERO_BELOW = -1000         # a 16-bit FITS file without BZERO: values this far below 0 ...
NO_BZERO_SHARE = 0.01          # ... in at least this share of the pixels are unsigned ones stored less 32768


def _header_text(value) -> str | None:
    """A FITS header value as trimmed text, or None when it is empty."""
    return str(value or "").strip() or None


def _fits_layout(path, hdr):
    """A FITS header's axis lengths (NAXIS1 first) and whether it holds three colour planes
    (a Bayer pattern means a mono cube instead); errors for no image or more than three axes."""
    naxis = int(hdr.get("NAXIS", 0))
    if naxis < 2:
        raise ValueError(f"{path}: no image in the primary HDU")
    dims = [int(hdr[f"NAXIS{i}"]) for i in range(1, naxis + 1)]
    colour = naxis == 3 and dims[2] == 3 and not hdr.get("BAYERPAT")
    if naxis > 3:
        raise ValueError(f"{path}: unsupported FITS layout {dims}")
    return dims, colour


def _header_number(hdr, names) -> float | None:
    """The first of `names` the header has, as a number (None when it has none, or the first it
    has isn't a number)."""
    for n in names:
        if hdr.get(n) is not None:
            try:
                return float(hdr[n])
            except (TypeError, ValueError):
                return None
    return None


class FitsSource:
    """FITS from astronomy cameras (SharpCap, FireCapture, ASIAIR, NINA ...): a file, a folder's files
    or a multi-frame cube (NAXIS3 frames of a mono or Bayer sensor). Mono frames stay mono (often
    behind a solar or narrowband filter: the FILTER header goes to `meta`); a Bayer pattern comes
    from BAYERPAT (and the BAYOFFSET keys, ROWORDER BOTTOM-UP read as flipped); three planes are
    colour. Integer data keep their values (BZERO 32768 -> 0..65535); floating-point data are rounded
    and clipped to 0..65535. Frames of another size are skipped. A 16-bit file whose header leaves out
    the BZERO of its unsigned values (stored less 32768, as FITS asks) gets it back: `notes` says so."""
    kind = "fits"

    def __init__(self, paths):
        from .. import readers as _readers
        self._readers = _readers
        self.paths = [Path(p) for p in paths]
        if not self.paths:
            raise ValueError("no FITS files")
        self._index = []                       # (file number, plane or None)
        self._hdrs = []
        self._maps = {}
        shape0 = self._read_headers()
        hdr0, _, _, colour, _ = self._hdrs[0]
        self.height, self.width = shape0[0], shape0[1]
        self.channels = 3 if colour else 1
        self._set_bayer(hdr0, colour)
        self.bitpix = int(hdr0["BITPIX"])
        self.max_value = 255 if self.bitpix == 8 else 65535
        self.depth = 8 if self.bitpix == 8 else 16
        self.n_frames = len(self._index)
        self.path = self.paths[0]
        self.fps = None
        self.start_utc = parse_iso_utc(str(hdr0.get("DATE-OBS") or ""))      # known without a DATE-END too (#1727)
        self.meta = self._meta(hdr0)
        self._offset = self._missing_bzero()
        self.notes = [] if not self._offset else [
            "the FITS header has no BZERO, though the 16-bit values were stored less 32768: 32768 is added back "
            "(without it, every dark pixel would be black)"]

    def _missing_bzero(self) -> float:
        """What to add to 16-bit values whose header lacks the BZERO of unsigned data (32768), else 0. Programs that
        leave it out store a camera's 0 as -32768, so dark pixels lie far below zero. In a picture with its dark taken
        off, only noise does, by a few hundred at most. Decided once for the whole capture, from its first, middle and
        last frame, so that all its frames are read alike."""
        if any(int(h["BITPIX"]) != 16 or "BZERO" in h or float(h.get("BSCALE", 1.0)) != 1.0 for h, *_ in self._hdrs):
            return 0.0
        n = len(self._index)
        for i in sorted({0, n // 2, n - 1}):
            k, plane = self._index[i]
            try:
                data = self._map(k)
            except (OSError, ValueError):       # a file that ends early: reading its frames says so
                continue
            if float(np.mean(np.asarray(data[plane] if plane is not None else data) < NO_BZERO_BELOW)) >= NO_BZERO_SHARE:
                return 32768.0
        return 0.0

    def _read_headers(self) -> tuple[int, int, bool]:
        """Every file's header, and the frames it holds (a cube's planes) in self._index; files of
        another size than the first are skipped. Returns the first file's (height, width, colour)."""
        shape0 = None
        for p in self.paths:
            hdr, off = self._readers.read_fits_header(p)
            dims, colour = _fits_layout(p, hdr)
            naxis, h, w = len(dims), dims[1], dims[0]
            if shape0 is None:
                shape0 = (h, w, colour)
            elif (h, w, colour) != shape0:
                continue                       # another size: skipped, like an unreadable image
            self._hdrs.append((hdr, off, dims, colour, p))
            n = 1 if (naxis == 2 or colour) else dims[2]
            for j in range(n):
                self._index.append((len(self._hdrs) - 1, None if (naxis == 2 or colour) else j))
        return shape0

    def _set_bayer(self, hdr0, colour: bool) -> None:
        """The Bayer pattern from the first header (flipped for ROWORDER BOTTOM-UP), and the flip."""
        cfa = None if colour else self._readers.fits_cfa(hdr0)
        self.bayer = _bayer_name(cfa) if cfa else None
        self._flip = str(hdr0.get("ROWORDER", "")).upper() == "BOTTOM-UP"
        if self._flip and self.bayer:
            self.bayer = _bayer_name(np.array(cfa)[::-1])

    @staticmethod
    def _meta(hdr):
        m = {"camera": _header_text(hdr.get("INSTRUME", "")),
             "filter": _header_text(hdr.get("FILTER", "")),
             "frame_type": _header_text(hdr.get("IMAGETYP", hdr.get("FRAMETYP", ""))),
             "telescope": _header_text(hdr.get("TELESCOP", ""))}
        for key, names in (("exposure_s", ("EXPTIME", "EXPOSURE")), ("gain", ("GAIN", "ISOSPEED")),
                           ("focal_mm", ("FOCALLEN",)), ("temperature_c", ("CCD-TEMP", "SET-TEMP"))):
            m[key] = _header_number(hdr, names)
        return {k: v for k, v in m.items() if v is not None}

    def _map(self, k):
        if k not in self._maps:
            hdr, off, dims, _, path = self._hdrs[k]
            dtype = {8: "u1", 16: ">i2", 32: ">i4", 64: ">i8", -32: ">f4", -64: ">f8"}[int(hdr["BITPIX"])]
            self._maps[k] = np.memmap(zips.local(path), dtype=dtype, mode="r", offset=off, shape=tuple(dims[::-1]))
        return self._maps[k]

    def _frame(self, i):
        k, plane = self._index[i]
        hdr, _, _, colour, _ = self._hdrs[k]
        data = self._map(k)
        arr = np.asarray(data[plane] if plane is not None else data)
        bscale, bzero = float(hdr.get("BSCALE", 1.0)), float(hdr.get("BZERO", self._offset))
        if arr.dtype.kind == "f":
            arr = np.clip(np.rint(arr * bscale + bzero), 0, 65535).astype(np.uint16)
        elif int(hdr["BITPIX"]) != 8:
            arr = np.clip(arr.astype(np.int64) * bscale + bzero, 0, 65535).astype(np.uint16) \
                if bscale != 1.0 else np.clip(arr.astype(np.int32) + int(bzero), 0, 65535).astype(np.uint16)
        else:
            arr = np.array(arr, np.uint8)
        if colour:
            arr = np.moveaxis(arr, 0, -1)[..., ::-1]      # planes -> H x W x 3, RGB -> BGR
        if self._flip:
            arr = arr[::-1]
        return np.ascontiguousarray(arr)

    def timestamps(self):
        """DATE-OBS (UTC) of each file; a cube's frames are spread from DATE-OBS to DATE-END, and
        None when the cube has no end time (its start is in start_utc). An exposure in the header doesn't
        give the frames' times: a camera may wait between them, and some headers have it in other units."""
        out = []
        for k, (hdr, _, _dims, _, _) in enumerate(self._hdrs):
            t0 = parse_iso_utc(str(hdr.get("DATE-OBS") or ""))
            if t0 is None:
                return None
            n = sum(1 for kk, _ in self._index if kk == k)
            if n == 1:
                out.append(t0)
                continue
            t1 = parse_iso_utc(str(hdr.get("DATE-END") or ""))
            if t1 is None or t1 <= t0:
                return None
            out.extend(np.linspace(t0, t1, n))
        return np.array(out, dtype=np.float64)

    def iter_frames(self, indices=None):
        idx = range(self.n_frames) if indices is None else sorted(indices)
        for i in idx:
            yield i, self._frame(i)

    def close(self):
        self._maps = {}


# --------------------------------------------------------------------------- factory
def _kind_of(ext):
    if ext in RAW_EXTS:
        return "raw"
    if ext in FITS_EXTS:
        return "fits"
    if ext in STILL_EXTS:
        return "images"
    if ext in VIDEO_EXTS:
        return "video"
    return None


def cut_short(src) -> str | None:
    """A warning when a capture holds fewer frames than its header says (a crash or a full disk while
    recording, #109): "capture cut short: 14 of 80 frames". The frames that are there are read as usual.
    None for a whole capture, one whose header gives no count, and any kind without a header count."""
    said = getattr(src, "n_frames_header", 0) or 0
    if said > src.n_frames:
        return f"capture cut short: {src.n_frames} of {said} frames (the file ends early; the {src.n_frames} are stacked)"
    return None


def reading_notes(src) -> list[str]:
    """What the report should say about how a capture was read: frames missing at its end (cut_short), and what the
    source put right itself (its `notes`)."""
    short = cut_short(src)
    return ([short] if short else []) + list(getattr(src, "notes", None) or [])


def _open_sequence(paths: list, bayer_hint, **video):
    """A list of paths opened as one capture: a sequence of one kind, or a list holding one video."""
    if not paths:
        raise ValueError("no files to open")
    kinds = {_kind_of(p.suffix.lower()) for p in paths}
    if kinds == {"video"} and len(paths) == 1:
        return _open_file(paths[0], bayer_hint, **video)
    if len(kinds) > 1:
        raise ValueError("cannot combine " + " and ".join(sorted(k or "unknown files" for k in kinds))
                         + " in one capture")
    return _sequence_of(kinds.pop(), paths)


def _sequence_of(kind, paths: list):
    """A sequence of files of one kind as its capture source."""
    if kind == "raw":
        return RawSource(paths)
    if kind == "fits":
        return FitsSource(paths)
    if kind == "images":
        return ImageSequenceSource(paths)
    raise ValueError(f"unsupported file type: {paths[0]}" if kind is None
                     else "a capture is one video; open them one at a time")


def _open_file(p: Path, bayer_hint, **video):
    """One file opened as a capture, by its extension. video: VideoSource's options."""
    ext = p.suffix.lower()
    if ext == ".ser":
        return SerSource(p, bayer_override=None)
    if ext == ".avi":
        try:
            return RawAviSource(p, bayer=bayer_hint)
        except Exception:
            return VideoSource(p, **video)
    kind = _kind_of(ext)
    if kind == "video":
        return VideoSource(p, **video)
    if kind == "raw":
        return RawSource([p])
    if kind == "fits":
        return FitsSource([p])
    if kind == "images":
        return ImageSequenceSource([p])
    raise ValueError(f"unsupported file type: {p}")


def open_source(path_or_paths, bayer_hint=None, **video):
    """Open a capture. A list of paths is a sequence (a burst) of one kind: images, camera raw files
    or FITS files; a list holding one video is that video. Mixed kinds are refused. video: how a compressed
    video is read (VideoSource's turned_views and threads); the other kinds don't need it."""
    if isinstance(path_or_paths, (list, tuple)):
        return _open_sequence([Path(p) for p in path_or_paths], bayer_hint, **video)
    return _open_file(Path(path_or_paths), bayer_hint, **video)
