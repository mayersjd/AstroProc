"""Input formats beyond camera raw files.

frames.py reads camera raw files (rawpy) and their EXIF. These readers add:

* **FITS** (.fit, .fits, .fts) from astronomy cameras (ZWO, QHY, Player One ... through NINA,
  SharpCap, ASIAIR, APT): colour (Bayer pattern from BAYERPAT) or mono. Exposure, time,
  gain, camera, focal length, frame type (IMAGETYP: light/dark/flat/bias) and site come
  from the header. DATE-OBS is UTC; DATE-LOC (local) is used when present.
* **XISF** (.xisf), PixInsight's format (also written by N.I.N.A.): read by astrocore.xisf, with its
  FITS keywords (and the common XISF properties) standing in for a FITS header, so it is handled
  exactly like a FITS frame. Its pixels are always stored top row first.
* **JPEG / TIFF / PNG** (phones, JPEG-only cameras), used only for folders that hold no raw
  or FITS files. The pictures are already demosaiced and gamma-encoded: they are turned
  back into linear light (approximately) and laid out as a colour mosaic so the rest of the
  pipeline treats them like any other frame.
* **Video** (SER from SharpCap/FireCapture, AVI/MP4/MOV): every few seconds of video are
  averaged into one FITS frame (`video.seconds_per_frame`) with its time and exposure, written
  under `_processed\\<comet>\\_video_frames\\`; those frames are then processed like FITS subs.

`install()` registers these readers with frames.register_reader and the extra file
sources with sessions.register_file_source. A tool opts in by calling it when it is imported (cometproc does), so it
also runs in worker processes; without it only camera raw files are read.
"""
from __future__ import annotations

import datetime as dt
import math
import os
import re
import struct
import unicodedata
from pathlib import Path

import numpy as np

from . import monofilter, pointings, zips
from .folders import walk

FITS_EXTS = {".fit", ".fits", ".fts"}
XISF_EXTS = {".xisf"}
IMAGE_EXTS = {".jpg", ".jpeg", ".tif", ".tiff", ".png"}
VIDEO_EXTS = {".ser", ".avi", ".mp4", ".mov", ".mkv"}
VIDEO_DIR = "_video_frames"

# Bayer pattern names -> 2x2 colour indices (0 R, 1 G, 2 B, 3 second G), astrocore's convention
MONO_CFA = [[1, 1], [1, 1]]                      # astrocore.frames.MONO_CFA
_CFA = {"RGGB": [[0, 1], [3, 2]], "BGGR": [[2, 1], [3, 0]], "GRBG": [[1, 0], [2, 3]], "GBRG": [[1, 2], [0, 3]]}


# --------------------------------------------------------------------------- FITS

def read_fits_header(path: Path) -> tuple[dict, int]:
    """Primary header (keyword -> value) and the byte offset of the data."""
    hdr: dict = {}
    with zips.open(path) as fh:
        off = 0
        while True:
            block = fh.read(2880)
            if len(block) < 2880:
                raise ValueError(f"{path}: truncated FITS header")
            off += 2880
            for i in range(36):
                card = block[80 * i:80 * (i + 1)].decode("ascii", "replace")
                key = card[:8].strip()
                if key == "END":
                    return hdr, off
                if card[8:10] != "= ":
                    continue
                val = card[10:]
                if val.lstrip().startswith("'"):
                    s = val.lstrip()[1:]
                    end = s.find("'")
                    while end >= 0 and s[end + 1:end + 2] == "'":   # '' is an escaped quote
                        end = s.find("'", end + 2)
                    hdr[key] = s[:end if end >= 0 else None].replace("''", "'").rstrip()
                    continue
                val = val.split("/", 1)[0].strip()
                if val in ("T", "F"):
                    hdr[key] = val == "T"
                    continue
                try:
                    hdr[key] = int(val)
                except ValueError:
                    try:
                        hdr[key] = float(val.replace("D", "E"))
                    except ValueError:
                        hdr[key] = val


def read_header(path) -> dict:
    """A frame's FITS-style header: a FITS file's primary header, or an XISF file's FITS keywords
    (with its XISF properties filling the gaps)."""
    p = Path(path)
    if p.suffix.lower() in XISF_EXTS:
        from . import xisf
        return xisf.header(p)[0]
    return read_fits_header(p)[0]


def read_fits_data(path: Path) -> tuple[np.ndarray, dict]:
    hdr, off = read_fits_header(path)
    try:
        bitpix, naxis = int(hdr["BITPIX"]), int(hdr.get("NAXIS", 0))
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{path}: invalid FITS image header") from exc
    if naxis < 2:
        raise ValueError(f"{path}: no image in the primary HDU")
    try:
        dims = [int(hdr[f"NAXIS{i}"]) for i in range(1, naxis + 1)]
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{path}: invalid FITS image dimensions") from exc
    if any(d <= 0 for d in dims):
        raise ValueError(f"{path}: invalid FITS image dimensions {dims}")
    try:
        dtype = {8: ">u1", 16: ">i2", 32: ">i4", 64: ">i8", -32: ">f4", -64: ">f8"}[bitpix]
    except KeyError as exc:
        raise ValueError(f"{path}: unsupported FITS BITPIX {bitpix}") from exc
    n = math.prod(dims)
    need = n * np.dtype(dtype).itemsize
    have = max(0, zips.stat(path).st_size - off)
    if have < need:
        raise OSError(f"{path}: truncated FITS data (need {need} bytes, found {have})")
    data = np.fromfile(zips.local(path), dtype=dtype, count=n, offset=off).astype(np.float32)
    if data.size != n:  # the file may have changed between the size check and the read
        raise OSError(f"{path}: truncated FITS data (need {n} values, found {data.size})")
    data = data.reshape(dims[::-1])                       # (planes,) rows, cols
    data = data * float(hdr.get("BSCALE", 1.0)) + float(hdr.get("BZERO", 0.0))
    return data, hdr


_PLAIN = str.maketrans({"ß": "ss", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D",
                        "ı": "i", "µ": "u", "’": "'", "–": "-", "—": "-"})


def fits_text(v, room: int = 68) -> str:
    """A text value as a FITS header can hold it: plain ASCII (#1705), its quotes doubled, in at most `room` characters.
    A letter loses its accent (Pléiades: Pleiades); one without a plain form becomes "?"."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", str(v).translate(_PLAIN)) if not unicodedata.combining(c))
    plain = "".join(c if " " <= c <= "~" else " " if c.isspace() else "?" for c in plain)
    while len(s := plain.replace("'", "''")) > room:
        plain = plain[:-1]
    return s


def write_fits(path: Path, img: np.ndarray, header: dict) -> None:
    """A 2-D (mosaic) or 3-plane image as 16-bit unsigned FITS (BZERO 32768)."""
    data = np.clip(np.round(img), 0, 65535).astype(np.float64) - 32768
    cards = {"SIMPLE": True, "BITPIX": 16, "NAXIS": img.ndim}
    for i, d in enumerate(reversed(img.shape), 1):
        cards[f"NAXIS{i}"] = int(d)
    cards.update(BZERO=32768, BSCALE=1)
    cards.update({k: v for k, v in header.items() if v is not None})

    def card(k, v):
        if isinstance(v, bool):
            s = "T" if v else "F"
            return f"{k:<8}= {s:>20}"
        if isinstance(v, (int, np.integer)):
            return f"{k:<8}= {int(v):>20d}"
        if isinstance(v, (float, np.floating)):
            return f"{k:<8}= {float(v)!r:>20}"[:80]
        return f"{k:<8}= '{fits_text(v, 66)}'"
    text = "".join(f"{card(k, v):<80}" for k, v in cards.items()) + f"{'END':<80}"
    text += " " * (-len(text) % 2880)
    raw = data.astype(">i2").tobytes()
    raw += b"\0" * (-len(raw) % 2880)
    tmp = Path(str(path) + ".part")
    with open(tmp, "wb") as fh:
        fh.write(text.encode("ascii"))
        fh.write(raw)
    os.replace(tmp, path)


def fits_cfa(hdr: dict) -> list | None:
    pat = str(hdr.get("BAYERPAT", hdr.get("COLORTYP", "")) or "").strip().upper()
    if pat not in _CFA:
        return None
    cfa = np.array(_CFA[pat])
    if int(hdr.get("XBAYROFF", 0) or 0) % 2:
        cfa = cfa[:, ::-1]
    if int(hdr.get("YBAYROFF", 0) or 0) % 2:
        cfa = cfa[::-1, :]
    return cfa.tolist()


def fits_frame_type(path: Path) -> str:
    """'light', 'dark', 'flat', 'bias', 'darkflat' or '' from IMAGETYP / FRAME."""
    try:
        hdr = read_header(path)
    except (OSError, ValueError, KeyError):
        return ""
    t = str(hdr.get("IMAGETYP", hdr.get("FRAME", "")) or "").lower()
    if "flat" in t and "dark" in t:
        return "darkflat"
    for k in ("bias", "offset", "dark", "flat", "light"):
        if k in t:
            return "bias" if k == "offset" else k
    return ""


_COMBINED_KEYS = ("STACKCNT", "NCOMBINE", "NIMAGES")               # Siril and MaxIm DL, IRAF, others


def _combined(hdr: dict) -> int:
    """How many frames a header's keywords say were combined (0: not said)."""
    for k in _COMBINED_KEYS:
        try:
            if (n := int(float(hdr.get(k) or 0))) > 0:
                return n
        except (TypeError, ValueError):
            continue
    return 0


def is_master(hdr: dict) -> bool:
    """Whether a header says that the file is a ready-made calibration master: a type such as "Master Dark", or a
    dark, flat or bias in which more than one frame was combined."""
    t = str(hdr.get("IMAGETYP", hdr.get("FRAME", "")) or "").lower()
    return any(k in t for k in ("bias", "offset", "dark", "flat")) and ("master" in t or _combined(hdr) > 1)


def master_info(path: Path, hdr: dict | None = None) -> dict | None:
    """What a ready-made calibration master's header says of it (#1391): how many frames were combined in it
    (0: not said), its size, and which of gain, focal length and camera are missing. None for any other file."""
    path = Path(path)
    if path.suffix.lower() not in FITS_EXTS | XISF_EXTS:
        return None
    try:
        hdr = read_header(path) if hdr is None else hdr
        if not is_master(hdr):
            return None
        if path.suffix.lower() in XISF_EXTS:
            from . import xisf
            info = xisf.header(path)[1]
            size, said = [info["width"], info["height"]], " ".join(info["history"])
        else:
            size = [int(hdr.get("NAXIS1", 0)), int(hdr.get("NAXIS2", 0))]
            with zips.open(path) as fh:
                said = fh.read(read_fits_header(path)[1]).decode("ascii", "replace")
    except (OSError, ValueError, KeyError, TypeError):
        return None
    m = re.search(r"numberOfImages:\s*(\d+)", said)                 # PixInsight tells it in the history
    missing = [what for what, keys in (("gain", ("ISOSPEED", "GAIN")), ("focal length", ("FOCALLEN",)),
                                       ("camera", ("INSTRUME",))) if not any(hdr.get(k) not in (None, "") for k in keys)]
    return {"combined": _combined(hdr) or (int(m[1]) if m else 0), "size": size, "missing": missing}


def fits_clock_is_utc(path: Path) -> bool:
    """FITS times are UTC (DATE-OBS) unless the file also has a local time (DATE-LOC)."""
    try:
        hdr = read_header(path)
    except (OSError, ValueError):
        return False
    return "DATE-LOC" not in hdr and "DATE-OBS" in hdr


def _fits_exif(path: Path, gps: bool = False) -> dict:
    hdr = read_header(path)
    out: dict = {}
    for k in ("EXPTIME", "EXPOSURE"):
        if k in hdr:
            out["exposure_s"] = float(hdr[k])
            break
    for k in ("ISOSPEED", "GAIN"):
        if k in hdr:
            try:
                out["iso"] = int(round(float(hdr[k])))
            except (TypeError, ValueError):
                pass
            break
    ts = _fits_timestamp(hdr)
    if ts is not None:
        out["timestamp"] = ts
    if hdr.get("FOCALLEN"):
        out["focal_mm"] = float(hdr["FOCALLEN"])
    out["camera"] = str(hdr.get("INSTRUME", "") or "FITS camera").strip()
    t = _fits_temperature(hdr)
    if t is not None:
        out["temperature_c"] = t
    f = monofilter.of_frame(hdr, path)
    if f:
        out["filter"] = f
    out.update(pointings.of_header(hdr))
    if is_master(hdr) and (m := master_info(path, hdr)):
        out["master"] = m
    return out


def _fits_timestamp(hdr) -> str | None:
    """The capture time from DATE-LOC, else DATE-OBS (with TIME-OBS when the date has no time)."""
    ts = hdr.get("DATE-LOC") or hdr.get("DATE-OBS")
    if not ts:
        return None
    s = str(ts).replace("Z", "")
    if "T" not in s and hdr.get("TIME-OBS"):
        s = f"{s}T{hdr['TIME-OBS']}"
    try:
        return dt.datetime.fromisoformat(s[:26]).isoformat(timespec="milliseconds")
    except ValueError:
        return None


def _fits_temperature(hdr) -> float | None:
    """The first plausible temperature: the air's first (what moves the focus), then the sensor's (#233)."""
    for k in FITS_TEMPERATURE_KEYS:
        try:
            v = float(hdr[k])
        except (KeyError, TypeError, ValueError):
            continue
        if TEMPERATURE_RANGE[0] <= v <= TEMPERATURE_RANGE[1]:
            return round(v, 1)
    return None


FITS_TEMPERATURE_KEYS = ("AMB-TEMP", "AMBTEMP", "AOCAMBT", "FOCTEMP", "FOCUSTEM", "CCD-TEMP")
TEMPERATURE_RANGE = (-50.0, 80.0)        # as astrocore.frames.TEMPERATURE_RANGE


def _fits_mosaic(path: Path) -> tuple[np.ndarray, dict]:
    data, hdr = read_fits_data(path)
    hdr = dict(hdr, _mono=monofilter.is_mono(hdr, path))
    white = float(hdr.get("DATAMAX") or 0.0)
    if int(hdr["BITPIX"]) < 0 and data.size and float(np.nanmax(data)) <= 1.0 and white <= 1.0:
        # PixInsight and Siril write floats from 0 to 1: put on the scale of a 16-bit camera file, as XISF is (#1391)
        data = np.nan_to_num(data) * np.float32(65535.0)
        white = 65535.0
    white = white or (65535.0 if int(hdr["BITPIX"]) in (16, 8) else float(np.max(data)))
    return _mosaic(data, hdr, white, float(hdr.get("PEDESTAL") or 0.0), "fits")


def _xisf_mosaic(path: Path) -> tuple[np.ndarray, dict]:
    from . import xisf
    data, hdr, info = xisf.read(path)
    hdr = dict(hdr, ROWORDER="TOP-DOWN", _mono=monofilter.is_mono(hdr, path))                # XISF pixels are always top row first
    black = float(hdr.get("PEDESTAL") or 0.0) if info["sample_format"] == "UInt16" else 0.0
    return _mosaic(xisf.to_adu(data, info), hdr, 65535.0, black, "xisf")


def _mosaic(data: np.ndarray, hdr: dict, white: float, black: float, fmt: str) -> tuple[np.ndarray, dict]:
    """A FITS-style image (planes first, or one plane) as a colour mosaic with its levels."""
    if data.ndim == 3:                                   # RGB planes: lay them out as a mosaic
        img = rgb_to_mosaic(np.moveaxis(data[:3], 0, -1))
        cfa = _CFA["RGGB"]
    else:
        img = data
        # a mono camera's pixels all count for the whole picture; where nothing says that it is one, a pattern is
        # assumed (a colour camera's file may leave it out, and a mono one's comes out grey either way)
        cfa = fits_cfa(hdr) or (MONO_CFA if hdr.get("_mono") else _CFA["RGGB"])
    if str(hdr.get("ROWORDER", "")).upper() == "BOTTOM-UP":
        img = img[::-1]
        if fits_cfa(hdr):
            cfa = np.array(cfa)[::-1].tolist()
    from .frames import _clip_level
    img = img.astype(np.float32)
    return img, {"black": [black] * 4, "white": white, "cfa": cfa, "shape": img.shape,
                 "clip": _clip_level(img, black, white), "format": fmt}


# --------------------------------------------------------------------------- JPEG / TIFF / PNG

def srgb_to_linear(x: np.ndarray) -> np.ndarray:
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def rgb_to_mosaic(rgb: np.ndarray) -> np.ndarray:
    h, w = (rgb.shape[0] // 2) * 2, (rgb.shape[1] // 2) * 2
    m = np.empty((h, w), np.float32)
    m[0::2, 0::2] = rgb[0:h:2, 0:w:2, 0]
    m[0::2, 1::2] = rgb[0:h:2, 1:w:2, 1]
    m[1::2, 0::2] = rgb[1:h:2, 0:w:2, 1]
    m[1::2, 1::2] = rgb[1:h:2, 1:w:2, 2]
    return m


def _image_mosaic(path: Path) -> tuple[np.ndarray, dict]:
    from . import cvfiles
    img = cvfiles.imread(path)
    if img is None:
        raise OSError(f"cannot read {path}")
    if img.ndim == 2:
        img = np.repeat(img[..., None], 3, axis=2)
    img = img[..., :3][..., ::-1].astype(np.float32)
    full = 65535.0 if img.max() > 255 else 255.0
    lin = srgb_to_linear(np.clip(img / full, 0, 1)) * 65535.0
    m = rgb_to_mosaic(lin)
    return m, {"black": [0.0] * 4, "white": 65535.0, "cfa": _CFA["RGGB"], "shape": m.shape,
               "clip": 65535.0 * 0.99, "format": "image"}


# --------------------------------------------------------------------------- SER video

def read_ser_header(path: Path) -> dict:
    with zips.open(path) as fh:
        h = fh.read(178)
    if h[:14] != b"LUCAM-RECORDER":
        raise ValueError(f"{path}: not a SER file")
    if len(h) < 178:
        raise ValueError(f"{path}: truncated SER header (need 178 bytes, found {len(h)})")
    color, little, w, ht, depth, frames = struct.unpack("<6i", h[18:42])
    if w <= 0 or ht <= 0 or not 1 <= depth <= 16 or frames < 0:
        raise ValueError(
            f"{path}: invalid SER dimensions/count "
            f"(width={w}, height={ht}, depth={depth}, frames={frames})"
        )
    instrument, telescope = h[82:122], h[122:162]       # h[42:82] is the observer
    dt_local, dt_utc = struct.unpack("<qq", h[162:178])
    return {"color": color, "width": w, "height": ht, "depth": depth, "frames": frames,
            "instrument": instrument.split(b"\0")[0].decode("latin-1").strip(),
            "telescope": telescope.split(b"\0")[0].decode("latin-1").strip(),
            "date_utc": _ticks(dt_utc), "date_local": _ticks(dt_local), "little": little}


def _ticks(t: int) -> dt.datetime | None:
    if t <= 0:
        return None
    try:
        return dt.datetime(1, 1, 1) + dt.timedelta(microseconds=(t & 0x3FFFFFFFFFFFFFFF) / 10)
    except OverflowError:
        return None


def ser_frames(path: Path):
    """Yields (frame index, image (H, W) or (H, W, 3) float32, utc time or None)."""
    name, path = path, zips.local(path)
    hd = read_ser_header(path)
    bpp = 1 if hd["depth"] <= 8 else 2
    planes = 3 if hd["color"] in (100, 101) else 1
    size = hd["width"] * hd["height"] * planes * bpp
    stamps = []
    tail = 178 + size * hd["frames"]
    file_size = os.path.getsize(path)
    if file_size < tail:
        raise OSError(f"{name}: truncated SER data (need {tail} bytes, found {file_size})")
    if file_size >= tail + 8 * hd["frames"]:
        with open(path, "rb") as fh:
            fh.seek(tail)
            stamps = [_ticks(t) for t in struct.unpack(f"<{hd['frames']}q", fh.read(8 * hd["frames"]))]
    # the SER 'LittleEndian' flag is set inconsistently by capture programs; 16-bit data is little-endian
    dtype = np.uint8 if bpp == 1 else "<u2"
    with open(path, "rb") as fh:
        for i in range(hd["frames"]):
            fh.seek(178 + i * size)
            raw = fh.read(size)
            if len(raw) != size:
                raise OSError(f"{name}: truncated SER frame {i} (need {size} bytes, found {len(raw)})")
            a = np.frombuffer(raw, dtype=dtype).astype(np.float32)
            a = a.reshape(hd["height"], hd["width"], planes) if planes == 3 else a.reshape(hd["height"], hd["width"])
            if hd["color"] == 101:
                a = a[..., ::-1]
            yield i, a, (stamps[i] if stamps else None)


SER_CFA = {8: "RGGB", 9: "GRBG", 10: "GBRG", 11: "BGGR"}


# --------------------------------------------------------------------------- video -> FITS frames

def _video_source(path: Path):
    """A video's frames as (index, image, time) with its Bayer pattern, frame rate (None for SER:
    the timestamps give it), camera name and start time."""
    if path.suffix.lower() == ".ser":
        hd = read_ser_header(path)
        return ser_frames(path), SER_CFA.get(hd["color"]), None, hd["instrument"] or "SER camera", hd["date_utc"]
    import cv2
    cap = cv2.VideoCapture(str(zips.local(path)))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    start = dt.datetime.utcfromtimestamp(zips.stat(path).st_mtime) - dt.timedelta(seconds=n / fps)

    def gen():
        i = 0
        while True:
            ok, f = cap.read()
            if not ok:
                break
            yield i, f[..., ::-1].astype(np.float32) * 257.0, start + dt.timedelta(seconds=i / fps)
            i += 1
    return gen(), None, fps, "video", start


def _video_frame_header(img: np.ndarray, n_acc: int, t_first, t_last, step, fps_guess, start, camera: str,
                        cfa, path: Path) -> dict:
    """The FITS header of one averaged video frame."""
    # from the first frame's start to the last frame's end
    span = ((t_last - t_first).total_seconds() + (step or 0.0)) if (t_first and t_last) else \
        n_acc / (fps_guess or 1)
    exp = max(span, n_acc / (fps_guess or 30.0))
    return {"EXPTIME": round(exp, 4), "DATE-OBS": (t_first or start).isoformat(timespec="milliseconds")
            if (t_first or start) else None, "INSTRUME": camera, "NFRAMES": n_acc, "IMAGETYP": "Light",
            "BAYERPAT": cfa if (img.ndim == 2 and cfa) else ("RGGB" if img.ndim == 3 else None),
            "SRCVIDEO": path.name}


def _reuse_frames(out_dir: Path, stamp: Path, key: str) -> list[Path] | None:
    """The frames already extracted from this video (None: there are none, or they are from another
    version of it or other settings, and are deleted)."""
    done = sorted(out_dir.glob("*.fits"))
    if done and stamp.exists() and stamp.read_text(encoding="utf-8") == key:
        return done
    for f in done:
        f.unlink()
    return None


def _frame_step(t, t_last, step, fps_guess):
    """Seconds per video frame: from the gap since the last frame's time when the video gives no frame
    rate (SER), else `step` as it was."""
    if t is not None and t_last is not None and t > t_last and fps_guess is None:
        return (t - t_last).total_seconds()
    return step


def _run_span(t, t_first, step, n_acc: int, fps_guess) -> float:
    """Seconds a run of video frames covers: from its first frame's start to its last frame's end, or
    from the frame count when the frames have no times."""
    return ((t - t_first).total_seconds() + (step or 0.0)) if (t and t_first) else n_acc / (fps_guess or 30.0)


def _video_groups(frames, fps_guess, seconds_per_frame: float, progress=None):
    """Average the video's frames in runs of `seconds_per_frame`: yields (average, frames in it, first
    frame's time, last frame's time, seconds per video frame) for each run, the last run however short.
    The seconds per frame come from the timestamps when the video gives no frame rate (SER)."""
    acc, n_acc, t_first, t_last = None, 0, None, None
    step = 1.0 / fps_guess if fps_guess else None
    for i, img, t in frames:
        step = _frame_step(t, t_last, step, fps_guess)
        if acc is None:
            acc = np.zeros_like(img, dtype=np.float64)
            t_first = t
        acc += img
        n_acc += 1
        t_last = t
        if _run_span(t, t_first, step, n_acc, fps_guess) >= seconds_per_frame:
            yield acc / n_acc, n_acc, t_first, t_last, step
            acc, n_acc = None, 0
        if progress and i % 200 == 0:
            progress(i)
    if acc is not None and n_acc:
        yield acc / n_acc, n_acc, t_first, t_last, step


def extract_video(path: Path, out_dir: Path, seconds_per_frame: float, reporter=None) -> list[Path]:
    """Average every `seconds_per_frame` of a video into one FITS frame. Returns the frames
    (re-uses them if the video hasn't changed since)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = out_dir / "source.txt"
    key = f"{path}|{zips.stat(path).st_size}|{int(zips.stat(path).st_mtime)}|{seconds_per_frame}"
    done = _reuse_frames(out_dir, stamp, key)
    if done:
        return done
    written = []
    frames, cfa, fps_guess, camera, start = _video_source(path)
    progress = (lambda i: reporter.progress(i, i + 1, f"{path.name}: averaging video frames", every_s=2)) \
        if reporter else None
    for idx, (img, n_acc, t_first, t_last, step) in enumerate(
            _video_groups(frames, fps_guess, seconds_per_frame, progress)):
        mosaic = img if img.ndim == 2 else rgb_to_mosaic(img)
        hdr = _video_frame_header(img, n_acc, t_first, t_last, step, fps_guess, start, camera, cfa, path)
        out = out_dir / f"{path.stem}_{idx:04d}.fits"
        write_fits(out, mosaic, hdr)
        written.append(out)
    stamp.write_text(key, encoding="utf-8")
    return written


def extract_videos(target: Path, out_base: Path, settings: dict, reporter=None) -> int:
    """Videos in a comet folder -> FITS frames under <output>/<comet>/_video_frames/<video>/."""
    n = 0
    for dirpath, dirs, files in walk(target):
        dirs[:] = sorted(d for d in dirs if not d.startswith(("_", ".")))
        for f in sorted(files):
            if Path(f).suffix.lower() in VIDEO_EXTS:
                p = Path(dirpath) / f
                try:
                    fr = extract_video(p, out_base / zips.name_of(target) / VIDEO_DIR / p.stem,
                                       settings["video"]["seconds_per_frame"], reporter)
                    n += len(fr)
                    if reporter:
                        reporter.info(f"{p.name}: {len(fr)} frames of {settings['video']['seconds_per_frame']} s")
                except Exception as e:  # noqa: BLE001
                    if reporter:
                        reporter.warning(f"{p.name}: video not read ({type(e).__name__}: {e})")
    return n


# --------------------------------------------------------------------------- registering with astrocore

VIDEO_ROOT: Path | None = None       # <library>\_processed, set by the command line before the file search
_INSTALLED = False


def _image_exif(path: Path, gps: bool = False) -> dict:
    from . import frames as F
    out = F.read_raw_exif(path, gps=gps)
    if not out.get("timestamp"):
        # the day the file was written, often when it was copied: "timestamp_from" says so, for whoever has
        # a better source (lucky.captures takes the time in the file's name first)
        out["timestamp_from"] = "file date"
        out["timestamp"] = dt.datetime.fromtimestamp(zips.stat(path).st_mtime).isoformat(timespec="milliseconds")
    return out


def video_frames(folder: Path, found: list, limit: int | None, exclude: Path | None) -> list[Path]:
    """File source: the frames averaged from this folder's videos."""
    root = Path(exclude) if exclude is not None else VIDEO_ROOT
    if root is not None:
        vid = root / zips.name_of(folder) / VIDEO_DIR
        if vid.is_dir():
            found = found + sorted(vid.rglob("*.fits"))
    return found


def image_frames(folder: Path, found: list, limit: int | None, exclude: Path | None) -> list[Path]:
    """File source: JPEG/TIFF/PNG pictures, only for a folder with no raw, FITS or video frames."""
    if found:
        return found
    out = []
    for dirpath, dirs, files in walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith(("_", ".")))
        for f in sorted(files):
            if Path(f).suffix.lower() in IMAGE_EXTS:
                out.append(Path(dirpath) / f)
                if limit and len(out) >= limit:
                    return out
    return out


def install() -> None:
    """Register FITS, XISF, JPEG/TIFF/PNG and video frames with astrocore's frame readers and file
    search. Safe to call more than once."""
    global _INSTALLED
    if _INSTALLED:
        return
    from . import frames as F
    from . import sessions as S
    F.register_reader(FITS_EXTS, mosaic=_fits_mosaic, exif=_fits_exif, frame_type=fits_frame_type)
    F.register_reader(XISF_EXTS, mosaic=_xisf_mosaic, exif=_fits_exif, frame_type=fits_frame_type)
    F.register_reader(IMAGE_EXTS, mosaic=_image_mosaic, exif=_image_exif, frame=False)
    S.register_file_source(video_frames)
    S.register_file_source(image_frames)
    F.note_installer(install)          # and again in every worker process (astrocore.workers.pool)
    _INSTALLED = True


def _deg(v) -> float | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    parts = [float(x) for x in re.split(r"[\s:]+", str(v).strip().replace("+", "")) if x not in ("", "-")]
    if not parts:
        return None
    sign = -1.0 if str(v).strip().startswith("-") else 1.0
    val = abs(parts[0]) + (parts[1] / 60 if len(parts) > 1 else 0) + (parts[2] / 3600 if len(parts) > 2 else 0)
    return sign * val


def fits_site(path: str) -> dict | None:
    """Observing site written by the capture program (SITELAT / SITELONG / SITEELEV), if any."""
    try:
        hdr = read_header(path)
        lat, lon = _deg(hdr.get("SITELAT")), _deg(hdr.get("SITELONG"))
    except (OSError, ValueError, KeyError):
        return None
    if lat is None or lon is None:
        return None
    out = {"latitude": lat, "longitude": lon}
    if hdr.get("SITEELEV") is not None:
        try:
            out["elevation_m"] = float(hdr["SITEELEV"])
        except (TypeError, ValueError):
            pass
    return out


def has_video(target: Path) -> bool:
    for _dirpath, dirs, files in walk(target):
        dirs[:] = [d for d in dirs if not d.startswith(("_", "."))]
        if any(Path(f).suffix.lower() in VIDEO_EXTS for f in files):
            return True
    return False


def frame_format(path: str) -> str:
    """'fits' for a frame with a FITS-style header (FITS or XISF; read it with read_header), 'image' for
    JPEG/TIFF/PNG, 'raw' for camera raw files."""
    ext = Path(path).suffix.lower()
    return "fits" if ext in FITS_EXTS | XISF_EXTS else "image" if ext in IMAGE_EXTS else "raw"

