"""Finding and grouping the captures of the lucky-imaging tools (planetproc, solarproc
and lunarproc): video, still sequences, camera raw and FITS.

scan() walks a photo library and returns a catalogue {"captures", "calibration", "ignored"}:

* a **target folder** is one whose path names the target (a word of `targets`, e.g. Sun or Solar for
  solarproc; Moon or Lunar for lunarproc), and everything under it is looked at; in a folder whose path
  names no target, the files whose own name names one are looked at (`Imaging/2026-01-10/Jupiter_0300.ser`),
  each as that target's; a folder name always wins over a file name;
* **videos** (SER, AVI, MP4, MOV ...) are one capture each (a SER is preferred over an AVI or MP4
  of the same name), with SharpCap's or FireCapture's settings file read when it is there;
* **still files** of one kind (JPEG/TIFF/PNG, camera raw, FITS) in a folder are grouped into bursts:
  files of the same size and exposure no more than `burst_gap_s` apart; a group smaller than
  `min_burst` is ignored unless `singles` (each file then is a capture of its own, as a single raw
  of the Sun often is); a multi-frame FITS cube is a capture of its own;
* **calibration** (darks, bias, flats, flat-darks) is told by a folder name on its path (dark, darks,
  bias, offset, flat, flats, dark flats, flat darks ...; also under a calibration folder such as
  Cameras), by SharpCap's FrameType, or by a FITS file's IMAGETYP; it goes to "calibration" with its
  `cal_type`, for calib.find_dark and flats.match;
* each capture is **probed** (one frame from its middle): "frame_kind" is "disc" (the whole disc in
  the frame) or "surface" (a close-up), imgutil.frame_kind.

mosaic_groups() then puts close-ups taken one after another with the same camera, frame size and
gear into mosaics. The catalogue is saved as catalog.json and catalog.csv (one line per capture; set
process = no to leave one out, and later scans keep that edit) by save_catalog.

Records hold: id, relpath, target, kind (ser, avi, mp4, burst, single, cube ...), source_kind (ser,
avi_raw, video, images, raw, fits), files, n_frames, width, height, bayer, bit_depth, camera,
camera_model, lens_focal_mm, exposure_ms, gain, filter, start_utc, duration_s, date, output,
frame_kind; calibration records the same and cal_type.
"""
from __future__ import annotations

import csv
import datetime as dt
import fnmatch
import json
import re
from pathlib import Path

from .. import zips
from ..folders import walk

PROCESSED_NAME = re.compile(r"(_pipp|_lapl\d|_ap\d+|_conv|_RS\d|drizzle|_stack|_final|_processed)", re.I)
RANK = {".ser": 0, ".mp4": 1, ".mov": 1, ".m4v": 1, ".mkv": 2, ".avi": 3, ".wmv": 4}
CAL_NAMES = {"dark": "dark", "darks": "dark", "bias": "bias", "biases": "bias", "offset": "bias",
             "offsets": "bias", "flat": "flat", "flats": "flat", "dark flats": "darkflat",
             "dark flat": "darkflat", "darkflat": "darkflat", "darkflats": "darkflat", "flat darks": "darkflat",
             "flat dark": "darkflat", "flatdark": "darkflat", "flatdarks": "darkflat"}
BURST_GAP_S = 8.0
MIN_BURST = 2
MOSAIC_GAP_S = 900.0
CSV_COLS = ["process", "id", "target", "kind", "frame_kind", "mosaic", "date", "camera", "filter", "start_utc",
            "duration_s", "n_frames", "width", "height", "bayer", "gain", "exposure_ms", "gear_setup", "gear_check",
            "eclipse", "results", "latest", "error"]


# --------------------------------------------------------------------------- small helpers
def _skip_dir(name: str, globs) -> bool:
    """A folder the scan never enters: any whose name starts with "_" (_processed, _tools, _reference,
    _plans...: the tools\' own and the library\'s reference material, never captures) or matches a glob."""
    return name.startswith("_") or any(fnmatch.fnmatch(name.lower(), g.lower()) for g in globs)


def _walk(root: Path, skip_globs):
    for dirpath, dirnames, filenames in walk(root):
        dirnames[:] = sorted(d for d in dirnames if not _skip_dir(d, skip_globs))
        yield Path(dirpath), sorted(filenames)


def word_in(text: str, word: str) -> bool:
    return re.search(r"(^|[^a-z])" + re.escape(word.lower()) + r"([^a-z]|$)", text.lower()) is not None


def detect_target(rel_path, targets: dict) -> str | None:
    """The target a path names: `targets` maps a target to its words ({"Sun": ["sun", "solar"]})."""
    for part in Path(rel_path).parts:
        for name, words in targets.items():
            if any(word_in(part, w) for w in [name, *words]):
                return name
    return None


def name_target(file_name, targets: dict) -> str | None:
    """The target a file's own name (without its extension) names, as detect_target for a folder."""
    return detect_target(Path(Path(file_name).stem), targets)


def cal_type_of(rel_parts) -> str | None:
    """The calibration kind a folder name on the path says (nearest folder first)."""
    for part in reversed(list(rel_parts)):
        t = CAL_NAMES.get(part.lower().strip().replace("_", " ").replace("-", " "))
        if t:
            return t
    return None


def frame_type_kind(text) -> str | None:
    """A FrameType / IMAGETYP value as a calibration kind (None for a light)."""
    t = str(text or "").lower()
    if not t or "light" in t:
        return None
    if "flat" in t and "dark" in t:
        return "darkflat"
    for k in ("bias", "offset", "dark", "flat"):
        if k in t:
            return "bias" if k == "offset" else k
    return None


def fmt_utc(t) -> str | None:
    if t is None:
        return None
    return dt.datetime.fromtimestamp(float(t), dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_DATE = re.compile(r"(?<!\d)(\d{4})[-_.](\d{2})[-_.](\d{2})(?!\d)")


def capture_date(rel_parts, start_utc) -> str | None:
    """The session date: from the folder names (your own dating), else the capture's time (UTC)."""
    for part in reversed(list(rel_parts)):
        m = _DATE.search(part)
        if m:
            try:
                return dt.date(int(m[1]), int(m[2]), int(m[3])).isoformat()
            except ValueError:
                continue
    return start_utc[:10] if start_utc else None


LIBRARY_MARKS = ("_processed", "Cameras")       # what a photo library holds beside its targets


def _subfolders(folder: Path) -> list[str]:
    try:
        return [n for n in zips.listdir(folder) if not n.startswith(("_", ".")) and zips.is_dir(folder / n)]
    except OSError:
        return []


def _holds_targets(folder: Path, targets: dict) -> bool:
    """Whether a folder is a library by what is in it: target folders. In a folder that names a target itself, only one
    called exactly as a target, or that names another one, says so: Jupiter may hold "Jupiter 2026-01-10" or "Jupiter IR"."""
    own = detect_target(Path(folder.name), targets)
    for name in _subfolders(folder):
        sub = detect_target(Path(name), targets)
        if sub and (own is None or sub != own or name.lower() == sub.lower()):
            return True
    return False


def library_root(folder, targets: dict) -> Path:
    """The photo library: the folder itself, or the folder above the target folder it is inside
    (so --root may be the library or e.g. its Sun\\2026-05-01 folder).

    A target's name can stand anywhere above a library, as in C:\\Users\\Sun\\Pictures (#1583). So what the folders hold
    decides first: the folder given is the library when target folders or a library's own folders are in it, and else the
    nearest one above with a library's own folders, when a target's name lies between the two. With neither, the names
    decide, from the folder up: its own, those of the dates above it, and at most one other between it and a target's."""
    folder = Path(folder)
    itself = folder if zips.split(folder) is None else Path(zips.split(folder)[0]).parent
    if _holds_targets(folder, targets) or any((folder / m).is_dir() for m in LIBRARY_MARKS):
        return itself
    for up in folder.parents:
        if any((up / m).is_dir() for m in LIBRARY_MARKS):
            if detect_target(folder.relative_to(up), targets):
                return up
            break
    others, found = 0, None
    for p in (folder, *folder.parents):
        if not p.name:
            break
        if detect_target(Path(p.name), targets):
            found = p.parent                                # (Jupiter/Jupiter 2026-01-10: the upper one)
        elif found is not None:
            break
        elif not _DATE.search(p.name):
            others += 1
            if others > 1:
                break
    return itself if found is None else found


def within(path, folder) -> bool:
    try:
        Path(path).resolve().relative_to(Path(folder).resolve())
        return True
    except ValueError:
        return False


def utc_of(rec: dict) -> dt.datetime | None:
    s = rec.get("start_utc")
    if not s:
        return None
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


# --------------------------------------------------------------------------- records
def _sources():
    from . import sources
    return sources


def _taken_time(p: Path, kind: str, exif: dict | None = None) -> float | None:
    """When a still file was taken (UNIX seconds, UTC): FITS DATE-OBS, else EXIF (camera clock, this
    computer's zone), else the filename; None when none of them says. exif: its EXIF data, when already read."""
    S = _sources()
    try:
        if kind == "fits":
            src = S.FitsSource([p])
            start = src.start_utc
            src.close()
            if start is not None:
                return float(start)
        else:
            from .. import frames as F
            from .. import readers
            readers.install()
            ex = exif or F.read_exif(p) or {}
            if ex.get("timestamp") and ex.get("timestamp_from") != "file date":
                t = S.local_time_to_unix(ex["timestamp"])
                if t is not None:
                    return float(t)
    except Exception:  # noqa: BLE001 - an odd header is no reason to drop the file
        pass
    t = S.filename_time(p)
    return float(t) if t is not None else None


def _meta_of(src) -> dict:
    d = _sources().describe(src)
    out = {"width": d.get("width"), "height": d.get("height"), "n_frames": d.get("n_frames"),
           "bayer": d.get("bayer"), "channels": getattr(src, "channels", None), "source_kind": d.get("kind"), "camera": d.get("camera"),
           "camera_model": d.get("camera"), "filter": d.get("filter"), "frame_type": d.get("frame_type"),
           "lens_focal_mm": d.get("focal_mm"),
           "bit_depth": getattr(src, "depth", None) or (8 if (d.get("max_value") or 0) <= 255 else 16)}
    if d.get("exposure_s") is not None:
        out["exposure_ms"] = round(float(d["exposure_s"]) * 1000.0, 4)
    if d.get("gain") is not None:
        out["gain"] = d["gain"]
    elif d.get("iso") is not None:
        out["gain"] = d["iso"]
    return {k: v for k, v in out.items() if v is not None}


def exif_meta(p: Path) -> dict:
    """Camera, exposure, ISO and lens focal length of a JPEG/TIFF/PNG from its EXIF."""
    try:
        from .. import frames as F
        from .. import readers
        readers.install()
        ex = F.read_exif(p) or {}
    except Exception:  # noqa: BLE001
        return {}
    out = {"camera": ex.get("camera"), "camera_model": ex.get("camera"), "lens_focal_mm": ex.get("focal_mm"),
           "gain": ex.get("iso")}
    if ex.get("exposure_s"):
        out["exposure_ms"] = round(float(ex["exposure_s"]) * 1000.0, 4)
    return {k: v for k, v in out.items() if v is not None}


_exif_meta = exif_meta              # the old name


def video_record(path: Path) -> dict:
    """One video's record: its source, SharpCap/FireCapture settings, frame count and times."""
    S = _sources()
    rec = {"files": [str(path)], "kind": path.suffix.lower().lstrip(".")}
    summ = _video_settings(rec, path, S)
    try:
        src = S.open_source(str(path))
    except Exception as e:  # noqa: BLE001 - unreadable or unsupported
        rec["error"] = str(e)
        return rec
    try:
        rec.update(width=src.width, height=src.height, n_frames=src.n_frames, source_kind=src.kind,
                   bit_depth=getattr(src, "depth", None) or (8 if src.max_value <= 255 else 16), bayer=src.bayer)
        inst = getattr(src, "instrument", None)
        rec["camera"] = (inst or summ.get("camera") or "").strip() or None
        rec["camera_model"] = rec["camera"]
        start, end = _video_span(src, summ, path, S)
        rec["start_utc"] = fmt_utc(start)
        rec["duration_s"] = round(end - start, 3) if (start is not None and end is not None) else None
        rec["fps"] = _video_fps(src, start, end)
        if not rec.get("camera") and src.kind == "video":
            _video_camera(rec, path, src)
    finally:
        src.close()
    return rec


def _video_settings(rec: dict, path: Path, S) -> dict:
    """Add the capture software's settings beside the video (gain, exposure, filter, ...) to rec;
    returns their summary."""
    settings = S.read_sharpcap_settings(path)
    summ = S.settings_summary(settings)
    rec.update({k: summ[k] for k in ("gain", "exposure_ms", "colour_space", "temperature_c", "frame_type")
                if k in summ})
    flt = summ.get("filter") or filter_from_name(path.stem)
    if flt:
        rec["filter"] = flt
    if settings:
        rec["settings_file"] = settings.get("_file")
    return summ


def _video_span(src, summ: dict, path: Path, S) -> tuple:
    """The video's start and end (UTC seconds or None): from its frame times, else the settings, the
    source, the file name or a SER header's date, with the end from the duration or the frame rate."""
    start, end = S.parse_iso_utc(summ.get("start_utc")), S.parse_iso_utc(summ.get("end_utc"))
    try:
        ts = src.timestamps()
    except Exception:  # noqa: BLE001
        ts = None
    if ts is not None and len(ts):
        start, end = float(ts[0]), float(ts[-1])
    if start is None:
        start = getattr(src, "start_utc", None) or S.filename_time(path) or getattr(src, "header_utc", None)
    if end is None and start is not None:
        if summ.get("duration_s"):
            end = start + summ["duration_s"]
        elif getattr(src, "fps", None):
            end = start + src.n_frames / src.fps
    return start, end


def _video_fps(src, start, end):
    """The source's frame rate, or the frame count over the span when it has none."""
    fps = getattr(src, "fps", None)
    return round(fps, 3) if fps else (round(src.n_frames / (end - start), 2)
                                      if start is not None and end is not None and end > start else None)


def _video_camera(rec: dict, path: Path, src) -> None:
    """A phone or camera video: the camera from a still of the same name beside it (its EXIF)."""
    sib = next((path.with_suffix(e) for e in (".jpg", ".JPG", ".jpeg") if zips.is_file(path.with_suffix(e))), None)
    ex = exif_meta(sib) if sib else {}
    rec["camera"] = ex.get("camera") or f"video {src.width}x{src.height}"
    rec["camera_model"] = ex.get("camera_model")


def filter_from_name(stem: str) -> str | None:
    """A colour filter named in a file's name, as FireCapture and others put it there
    ("Moon_221015_R", "moon-blue-2200", "jup_IR685"): one word of the name that lucky.lrgb.channel_of
    reads as R, G, B, L or IR. None when there is none, or more than one."""
    from .lrgb import channel_of
    words = [w for w in re.split(r"[_\-. ]+", str(stem)) if w and not w.isdigit()]
    hits = [w for w in words if channel_of(w) and (len(w) > 1 or w.isupper())]
    return hits[0] if len(hits) == 1 else None


def _family(ext: str) -> str | None:
    S = _sources()
    if ext in S.RAW_EXTS:
        return "raw"
    if ext in S.FITS_EXTS:
        return "fits"
    if ext in S.STILL_EXTS:
        return "images"
    return None


def _still_key(it) -> tuple:
    m = it[4]
    return (it[3], m.get("width"), m.get("height"), m.get("exposure_ms"), m.get("filter"), m.get("frame_type"))


def _bursts(items: list[tuple], gap_s: float) -> list[list[tuple]]:
    """Still files (time, name, path, family, meta, when it was taken or None) in bursts: the same family, size, exposure,
    filter and frame type, each file within gap_s of the one before."""
    items = sorted(items, key=lambda x: (x[3], x[0], x[1]))
    groups, cur = [], []
    for it in items:
        if cur and (_still_key(it) != _still_key(cur[-1]) or it[0] - cur[-1][0] > gap_s):
            groups.append(cur)
            cur = []
        cur.append(it)
    if cur:
        groups.append(cur)
    return groups


def still_groups(folder: Path, names, gap_s: float = BURST_GAP_S,
                 layouts: dict | None = None) -> tuple[list[dict], list[dict]]:
    """A folder's still files grouped into captures: (groups, ignored). Each group is a dict with
    "files", "taken" (when each was taken, None for those that don't say), "meta" (the first file's),
    "family"; a FITS cube is a group of its own. Files that don't say when they were taken are grouped by
    their own dates, which tell what was written together but not when it was taken (#1728).
    layouts: for calibration frames, of which a library can hold thousands: a dict to share between folders, so
    that one camera raw file of each camera and size is decoded, not every one (sources.RawSource)."""
    S = _sources()
    items, ignored, cubes = [], [], []
    for n in names:
        p = folder / n
        fam = _family(p.suffix.lower())
        if fam is None or PROCESSED_NAME.search(n):
            continue
        try:
            src = S.RawSource([p], layouts=layouts) if fam == "raw" else S.open_source([p])
            meta = _meta_of(src)
            n_frames = src.n_frames
            src.close()
        except Exception as e:  # noqa: BLE001
            ignored.append({"file": str(p), "reason": f"unreadable: {e}"})
            continue
        if fam == "images":
            meta.update(exif_meta(p))
        taken = _taken_time(p, fam, src.exif(p) if fam == "raw" else None)
        if fam == "fits" and n_frames > 1:
            cubes.append({"files": [str(p)], "taken": [taken], "meta": meta, "family": fam, "cube": True})
            continue
        items.append((taken if taken is not None else zips.stat(p).st_mtime, n, p, fam, meta, taken))
    groups = _bursts(items, gap_s)
    out = [{"files": [str(i[2]) for i in g], "taken": [i[5] for i in g], "meta": g[0][4], "family": g[0][3],
            "cube": False} for g in groups]
    return out + cubes, ignored


def probe(rec: dict) -> dict:
    """One frame from the middle of a capture: its kind ("disc" or "surface") and how bright it is."""
    from .imgutil import frame_kind, superpixel_lum, to_lum
    import numpy as np
    S = _sources()
    files = rec["files"]
    src = S.open_source(files if len(files) > 1 else files[0], bayer_hint=rec.get("bayer"))
    try:
        mid = max(0, src.n_frames // 2)
        fr = next((f for _, f in src.iter_frames([mid])), None)
        if fr is None:
            fr = next((f for _, f in src.iter_frames([0])), None)
        if fr is None:
            return {"probe_error": "no readable frame"}
        lum = superpixel_lum(fr) if (src.bayer and fr.ndim == 2) else to_lum(fr.astype(np.float32))
        return {"frame_kind": frame_kind(lum),
                "probe_peak": round(float(np.percentile(lum, 99.5)) / max(src.max_value, 1), 4)}
    finally:
        src.close()


# --------------------------------------------------------------------------- the scan
def _scan_todo(root: Path, walk_roots, skip, targets: dict, cal_roots) -> list:
    """(folder, names, rel, target, is_cal_root) for each folder (or each target's files in it) to read."""
    todo = []
    for wr in walk_roots:
        for folder, names in _walk(wr, skip):
            rel = zips.plain(folder).relative_to(root)
            top = rel.parts[0].lower() if rel.parts else ""
            target = detect_target(rel, targets)
            if target or top in cal_roots:
                todo.append((folder, names, rel, target, top in cal_roots))
                continue
            # no folder on the path names a target: the files whose own name names one
            by_target: dict = {}
            for n in names:
                tgt = name_target(n, targets)
                if tgt:
                    by_target.setdefault(tgt, []).append(n)
            for tgt, own in by_target.items():
                todo.append((folder, own, rel, tgt, False))
    return todo


def _folder_videos(folder: Path, names, video_exts, ignored: list) -> dict:
    """The folder's videos by stem, the best container of each (the others go to `ignored`)."""
    vids = {}
    for n in names:
        p = folder / n
        ext = p.suffix.lower()
        if ext in video_exts and not PROCESSED_NAME.search(n):
            k = p.stem.lower()
            if k not in vids or RANK.get(ext, 9) < RANK.get(vids[k].suffix.lower(), 9):
                if k in vids:
                    ignored.append({"file": str(vids[k]), "reason": f"duplicate of {n}"})
                vids[k] = p
            else:
                ignored.append({"file": str(p), "reason": f"duplicate of {vids[k].name}"})
    return vids


def taken_span(g: dict) -> tuple[float | None, float | None]:
    """A group of stills' start (UNIX seconds; None when no file says when it was taken) and how long it lasted (s;
    None for one file, or when a file doesn't say)."""
    known = [t for t in g["taken"] if t is not None]
    lasted = round(max(known) - min(known), 3) if len(g["files"]) > 1 and len(known) == len(g["files"]) else None
    return (min(known) if known else None), lasted


def _group_record(g: dict, rel: Path):
    """(record, stem) for a group of stills: a cube, a single image or a burst."""
    m, files = g["meta"], g["files"]
    first = Path(files[0])
    if g["cube"]:
        kind, stem = "cube", first.stem
    elif len(files) == 1:
        kind, stem = "single", first.stem
    else:
        kind, stem = "burst", f"{first.stem}_burst{len(files)}"
    start, lasted = taken_span(g)
    rec = {**m, "files": files, "kind": kind, "relpath": str(rel / first.name),
           "start_utc": fmt_utc(start), "duration_s": lasted}
    if not g["cube"]:
        rec["n_frames"] = len(files)
    return rec, stem


def _probe_captures(captures: list, progress) -> None:
    for i, c in enumerate(captures):
        if c.get("error"):
            continue
        if progress:
            progress(i + 1, len(captures), f"looking at {Path(c['files'][0]).name}")
        try:
            c.update(probe(c))
        except Exception as e:  # noqa: BLE001
            c["probe_error"] = f"{type(e).__name__}: {e}"


class _Catalogue:
    """What scan() gathers: the captures, the calibration frames and what it left out, and its progress."""

    def __init__(self, root: Path, out_root: Path, total: int, log, progress, probe_frames: bool = True):
        self.probe_frames = probe_frames
        self.root, self.out_root, self.total = root, out_root, total
        self.log, self.progress = log, progress
        self.captures, self.calibration, self.ignored = [], [], []
        self.layouts: dict = {}          # the calibration raws' cameras and sizes met so far (still_groups)
        self.done = 0

    def add(self, rec, rel, stem, target, is_cal_root):
        cal = cal_type_of(rel.parts) or frame_type_kind(rec.get("frame_type"))
        if cal or is_cal_root:
            rec["cal_type"] = cal or "unknown"
            self.calibration.append(rec)
            return
        rec["target"] = target
        rec["id"] = str(rel / stem).replace("\\", "/")
        rec["date"] = capture_date(rel.parts, rec.get("start_utc"))
        rec["output"] = str(self.out_root / rel / stem)
        self.captures.append(rec)
        if zips.in_zip(rec["files"][0]) and self.probe_frames:
            _probe_captures([rec], None)              # now, while it is unpacked

    def read_videos(self, vids: dict, rel, target, is_cal_root):
        for _k, p in sorted(vids.items()):
            self.done += 1
            if self.progress:
                self.progress(self.done, self.total, f"reading {p.name}")
            self.log(f"  reading {p.relative_to(self.root)}")
            rec = video_record(p)
            rec["relpath"] = str(rel / p.name)
            self.add(rec, rel, p.stem, target, is_cal_root)
            zips.drop([p])

    def read_stills(self, folder, names, rel, target, is_cal_root, burst_gap_s, min_burst, singles):
        is_cal = is_cal_root or cal_type_of(rel.parts) is not None
        groups, bad = still_groups(folder, names, burst_gap_s, self.layouts if is_cal else None)
        self.ignored += bad
        self.done += sum(len(g["files"]) for g in groups)
        if self.progress and groups:
            self.progress(min(self.done, self.total), self.total, f"reading {folder.name}")
        for g in groups:
            files = g["files"]
            cal = cal_type_of(rel.parts) or frame_type_kind(g["meta"].get("frame_type"))
            if not g["cube"] and len(files) < min_burst and not singles and not (cal or is_cal_root):
                for f in files:
                    self.ignored.append({"file": f, "reason": "single image (not part of a burst)"})
                continue
            rec, stem = _group_record(g, rel)
            self.add(rec, rel, stem, target, is_cal_root)
        zips.drop(folder / n for n in names)


def scan(root, targets: dict, out_root=None, *, skip_dirs=(), calibration_dirs=("Cameras",),
         burst_gap_s: float = BURST_GAP_S, min_burst: int = MIN_BURST, singles: bool = True,
         probe_frames: bool = True, log=None, progress=None, only=None) -> dict:
    """Catalogue the library `root` (see the module notes). `out_root`: the shared output folder
    (default <root>/_processed), never scanned; each capture's "output" is its folder there:
    <out_root>/<rel folder>/<stem>. `only`: look for captures in that folder only (the library's
    calibration folders are always read)."""
    root = Path(root)
    out_root = Path(out_root) if out_root else root / "_processed"
    log = log or (lambda *a, **k: None)
    S = _sources()
    skip = list(skip_dirs) + [out_root.name]
    cal_roots = [c.lower() for c in calibration_dirs]
    walk_roots = [root]
    if only is not None and Path(only).resolve() != root.resolve():
        walk_roots = [Path(only)] + [root / c for c in (*calibration_dirs, *(f"{c}.zip" for c in calibration_dirs))
                                     if zips.is_dir(root / c)]
    todo = _scan_todo(root, walk_roots, skip, targets, cal_roots)
    cat = _Catalogue(root, out_root, sum(len(n) for _, n, _, _, _ in todo) or 1, log, progress, probe_frames)
    for folder, names, rel, target, is_cal_root in todo:
        vids = _folder_videos(folder, names, S.VIDEO_EXTS, cat.ignored)
        cat.read_videos(vids, rel, target, is_cal_root)
        cat.read_stills(folder, names, rel, target, is_cal_root, burst_gap_s, min_burst, singles)
    if probe_frames:
        _probe_captures([c for c in cat.captures if not zips.in_zip(c["files"][0])], progress)
    return {"root": str(root), "scanned_utc": fmt_utc(dt.datetime.now(dt.timezone.utc).timestamp()),
            "captures": cat.captures, "calibration": cat.calibration, "ignored": cat.ignored}


# --------------------------------------------------------------------------- mosaics
def _mosaic_candidate(c: dict) -> bool:
    """A close-up to process, with a start time: it can be a mosaic's panel."""
    return (c.get("frame_kind") == "surface" and not c.get("error") and c.get("process", "yes") != "no"
            and utc_of(c) is not None)


def _starts_new_mosaic(c: dict, p: dict, same, max_gap_s: float) -> bool:
    """Whether capture c can't follow panel p in the same mosaic: another folder, a difference in
    one of `same`, or a start more than max_gap_s after p's."""
    gap = (utc_of(c) - utc_of(p)).total_seconds()
    return (Path(c["id"]).parent != Path(p["id"]).parent or any(c.get(k) != p.get(k) for k in same)
            or gap > max_gap_s)


def mosaic_groups(captures: list[dict], max_gap_s: float = MOSAIC_GAP_S, min_panels: int = 2,
                  same=("camera", "width", "height", "bayer", "filter", "gear_setup")) -> list[list[dict]]:
    """Close-ups (frame_kind "surface") taken one after another (each starting within `max_gap_s`
    of the one before), in the same folder, with the same camera, frame size, filter and gear: the
    panels of one mosaic. A capture with process = no, or with no start time, is in none. Returns
    the groups (each oldest first) of at least `min_panels`."""
    cands = [c for c in captures if _mosaic_candidate(c)]
    cands.sort(key=lambda c: (str(Path(c["id"]).parent), *(str(c.get(k)) for k in same), utc_of(c)))
    groups, cur = [], []
    for c in cands:
        if cur and _starts_new_mosaic(c, cur[-1], same, max_gap_s):
            groups.append(cur)
            cur = []
        cur.append(c)
    if cur:
        groups.append(cur)
    return [g for g in groups if len(g) >= min_panels]


def undated_close_ups(captures: list[dict]) -> dict:
    """{folder: how many} close-ups to process without a start time lie in one folder, for folders with two or more:
    they could be a mosaic's panels, but which were taken one after another isn't known."""
    n: dict = {}
    for c in captures:
        if (c.get("frame_kind") == "surface" and not c.get("error") and c.get("process", "yes") != "no"
                and utc_of(c) is None):
            folder = str(Path(c["id"]).parent).replace("\\", "/")
            n[folder] = n.get(folder, 0) + 1
    return {k: v for k, v in n.items() if v >= 2}


def mosaic_id(group: list[dict]) -> str:
    """A mosaic's id: its folder and the panels' first and last start times, <folder>/mosaic_HHMM-HHMM."""
    a, b = utc_of(group[0]), utc_of(group[-1])
    folder = str(Path(group[0]["id"]).parent).replace("\\", "/")
    name = f"mosaic_{a:%H%M}-{b:%H%M}"
    return f"{folder}/{name}" if folder not in ("", ".") else name


# --------------------------------------------------------------------------- the catalogue files
def read_edits(folder) -> dict:
    """Your edits in catalog.csv: {id: "yes" or "no"} (the process column)."""
    p = Path(folder) / "catalog.csv"
    edits = {}
    if not p.exists():
        return edits
    try:
        with open(p, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                cid = (row.get("id") or "").strip()
                if cid:
                    v = (row.get("process") or "yes").strip().lower()
                    edits[cid] = "no" if v in ("no", "n", "0", "false", "skip") else "yes"
    except (OSError, csv.Error, UnicodeDecodeError):
        return {}
    return edits


def apply_edits(cat: dict, folder) -> dict:
    edits = read_edits(folder)
    for c in cat["captures"]:
        c["process"] = edits.get(c["id"], c.get("process", "yes"))
    return cat


def unreadable_note(cat: dict) -> str:
    """For the warning that nothing was found: the files that couldn't be read, with the first one's reason; "" if none.
    Without it the warning points to the folders' names only (#1150)."""
    bad = [i for i in cat.get("ignored", []) if str(i.get("reason", "")).startswith("unreadable")]
    if not bad:
        return ""
    more = f"{len(bad)} files could not be read; the first, " if len(bad) > 1 else "one file could not be read: "
    return f". {more}{Path(bad[0]['file']).name}: {str(bad[0]['reason']).removeprefix('unreadable: ')}"


def refresh_versions(cat: dict) -> dict:
    """'results' (how many finished runs) and 'latest' (the newest result folder) per capture."""
    from .runs import results
    for c in cat["captures"]:
        found = results(Path(c["output"]))
        c["results"] = len(found)
        c["latest"] = str(found[-1]) if found else ""
    return cat


def save_catalog(cat: dict, folder, cols=CSV_COLS, log=None) -> Path:
    """catalog.json (everything) and catalog.csv (one line per capture; edit 'process') in `folder`."""
    from ..events import write_json
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    refresh_versions(cat)
    write_json(folder / "catalog.json", cat)
    try:
        with open(folder / "catalog.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(cols), extrasaction="ignore")
            w.writeheader()
            for c in cat["captures"]:
                w.writerow({**c, "process": c.get("process", "yes")})
    except PermissionError:
        if log:
            log(f"could not update {folder / 'catalog.csv'} (open in another program?); catalog.json is current")
    return folder / "catalog.json"


def load_catalog(folder) -> dict:
    with open(Path(folder) / "catalog.json", encoding="utf-8") as f:
        cat = json.load(f)
    return apply_edits(cat, folder)
