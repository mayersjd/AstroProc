"""Photos in zip files: a zip in the photo library counts as a folder with the same photos in it (#1511).

A file in a zip has a path of its own, the zip's path and then the file's in it (`M 42\\night 1.zip\\lights\\L_001.fit`).
folders.walk gives these paths beside the ordinary ones, and every record names them, so a result always says where its
photos came from. A reader takes one of two ways to the file behind such a path:

* open(): the file itself, read in the zip without unpacking it, for headers and EXIF;
* local(): an ordinary file with the same bytes, unpacked the first time it's asked for, for whoever needs the pixels.

Both do nothing to an ordinary path, so the readers call them for every file.

**The copies** go in a folder of the run's own, `<library>\\_processed\\_unpacked\\<tool>-<time>-<process>\\`, which use()
names and the worker processes find through the environment. They are taken away when a target is done (clear()) and when
the run ends, and kept while a run is paused for review (keep()). A run that was stopped can't tidy up after itself: the
next one does (_sweep), for any run that no longer holds its folder's lock. Only files that were unpacked here are ever
deleted; the zip is only read.

**What isn't trusted:** a name in a zip never becomes a path on the disk (a copy is named after a hash), a file can't be
larger than the zip's list says it is, and its checksum has to match.
"""
from __future__ import annotations

import atexit
import builtins
import contextlib
import datetime as dt
import errno
import fnmatch
import hashlib
import io
import json
import os
import re
import shutil
import stat as _stat
import struct
import threading
import time
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path

ENV = "ASTROPROC_UNPACKED"           # the folder for this run's copies, for the worker processes too
FOLDER = "_unpacked"                 # under the results folder; the interface page describes it
OWNER, LOCK = "owner.json", "lock"
KEEP_DAYS = 14                       # a paused run's copies; they can always be unpacked again
ROOM_LEFT = 500_000_000              # bytes that unpacking leaves free on the disk
STORED, DEFLATE, DEFLATE64 = 0, 8, 9
_CHUNK = 1 << 20
_SEPS = {"/", "\\"}
_ODD = re.compile(r'[<>:"|?*\x00-\x1f]')          # what Windows allows in no file name


class DamagedFile(OSError):
    """A file in a zip that can't be unpacked as the zip's own list describes it."""


class NoRoom(OSError):
    """Too little room on the disk to unpack what a run needs."""


@dataclass(frozen=True)
class Entry:
    """One file in a zip."""
    zip: str
    name: str                 # its path in the zip, with "/"
    size: int
    mtime: float
    method: int
    crc: int
    offset: int               # of its local header
    packed: int               # its compressed bytes

    @property
    def path(self) -> Path:
        return Path(self.zip, *self.name.split("/"))


@dataclass
class _Index:
    """What a zip holds, from its own list: its files, its folders, and what is left out of it, with the reason."""
    files: dict = field(default_factory=dict)             # name -> Entry
    folders: dict = field(default_factory=lambda: {"": ([], [])})       # folder -> (names of its folders, of its files)
    notes: list = field(default_factory=list)


@dataclass(frozen=True)
class Stat:
    st_size: int
    st_mtime: float


# --------------------------------------------------------------------------- the zip's own list

_INDEXES: dict[str, tuple] = {}
_LOCK = threading.Lock()


def _index(path: str) -> _Index:
    """The zip's list, read once and again when the zip changes."""
    st = os.stat(path)
    stamp = (st.st_mtime_ns, st.st_size)
    with _LOCK:
        got = _INDEXES.get(path)
        if got is None or got[0] != stamp:
            got = (stamp, _read_index(path))
            _INDEXES[path] = got
    return got[1]


def _read_index(path: str) -> _Index:
    out = _Index()
    try:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
    except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError, struct.error) as e:
        out.notes.append(f"can't be read ({e})")
        return out
    left: dict[str, list[str]] = {}
    called: dict[str, str] = {}
    for info in infos:
        if info.is_dir() or info.filename.endswith("\\"):
            continue
        name, why = _safe_name(info)
        why = why or _unreadable(info)
        if why:
            left.setdefault(why, []).append(info.filename)
            continue
        while called.get(name, info.filename) != info.filename:       # two names that differ only in what isn't allowed
            name = re.sub(r"(~\d+)?(\.[^./]*)?$", lambda m: f"~{int((m[1] or '~1')[1:]) + 1}{m[2] or ''}", name, count=1)
        called[name] = info.filename
        out.files[name] = Entry(path, name, info.file_size, _written(info), info.compress_type, info.CRC,
                                info.header_offset, info.compress_size)
    for name in out.files:
        _add_to_folders(out.folders, name)
    for why, names in left.items():
        some = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
        out.notes.append(f"{len(names)} file{'s' if len(names) != 1 else ''} left out, {why}: {some}")
    return out


def _add_to_folders(folders: dict, name: str) -> None:
    parts = name.split("/")
    for i in range(len(parts) - 1):
        above, here = "/".join(parts[:i]), "/".join(parts[:i + 1])
        if here not in folders:
            folders[here] = ([], [])
            folders[above][0].append(parts[i])
    folders["/".join(parts[:-1])][1].append(parts[-1])


def _safe_name(info: zipfile.ZipInfo) -> tuple[str, str]:
    """(the file's path in the zip as it is used here, "") or ("", why it is refused)."""
    raw = info.filename.replace("\\", "/")
    if raw.startswith("/") or re.match(r"[A-Za-z]:/", raw) or ".." in raw.split("/"):
        return "", "whose names lead outside the zip"
    if _stat.S_IFMT(info.external_attr >> 16) not in (0, _stat.S_IFREG):
        return "", "which are links or other special files"
    parts = [_ODD.sub("_", p) for p in raw.split("/") if p not in ("", ".")]
    return "/".join(parts), "" if parts else "without a name"


def _unreadable(info: zipfile.ZipInfo) -> str:
    if info.flag_bits & 0x1:
        return "locked with a password"
    if info.filename.lower().endswith(".zip"):
        return "since a zip in a zip isn't opened"
    if info.compress_type not in (STORED, DEFLATE, DEFLATE64):
        return f"packed in a way that isn't read ({zipfile.compressor_names.get(info.compress_type, info.compress_type)})"
    return ""


def _written(info: zipfile.ZipInfo) -> float:
    """When the file was last written: from the zip's exact time when it has one, else its time to two seconds, which is
    the local time of the computer that made it."""
    extra, i = info.extra, 0
    while i + 4 <= len(extra):
        kind, n = struct.unpack("<HH", extra[i:i + 4])
        body = extra[i + 4:i + 4 + n]
        if kind == 0x5455 and len(body) >= 5 and body[0] & 1:             # "UT", from Unix and macOS
            return float(struct.unpack("<i", body[1:5])[0])
        if kind == 0x000A and len(body) >= 16 and body[4:8] == b"\x01\x00\x18\x00":                     # NTFS
            return struct.unpack("<Q", body[8:16])[0] / 1e7 - 11644473600.0
        i += 4 + n
    try:
        return time.mktime((*info.date_time, 0, 0, -1))
    except (OverflowError, ValueError):
        return 0.0


# --------------------------------------------------------------------------- paths

def split(path) -> tuple[str, str] | None:
    """(the zip, the path in it with "/", "" for the zip itself), or None for a path that isn't in a zip."""
    s = os.fspath(path)
    low = s.lower()
    i = low.find(".zip")
    while i >= 0:
        end = i + 4
        if (end == len(s) or s[end] in _SEPS) and os.path.isfile(s[:end]):
            return s[:end], s[end:].replace("\\", "/").strip("/")
        i = low.find(".zip", end)
    return None


def is_zip(path) -> bool:
    """Whether a path is a zip file itself."""
    return os.fspath(path).lower().endswith(".zip") and os.path.isfile(path)


def in_zip(path) -> bool:
    return bool((got := split(path)) and got[1])


def entry(path) -> Entry | None:
    """The file in a zip that a path means; None for a path that isn't in a zip."""
    got = split(path)
    if got is None or not got[1]:
        return None
    e = _index(got[0]).files.get(got[1])
    if e is None:
        raise FileNotFoundError(errno.ENOENT, "no such file in the zip", os.fspath(path))
    return e


def plain(path) -> Path:
    """A path in a zip as it would be if the zip were a folder of the same name, for ids and result folders."""
    got = split(path)
    return Path(path) if got is None else Path(os.path.splitext(got[0])[0], *got[1].split("/")) if got[1] else Path(got[0]).with_suffix("")


def name_of(folder) -> str:
    """A folder's name; a zip's without its ending, as the folder it stands for would be called."""
    p = Path(folder)
    return p.stem if p.suffix.lower() == ".zip" and is_zip(p) else p.name


def stat(path):
    """os.stat, with a file's size and time in a zip."""
    e = entry(path)
    return os.stat(path) if e is None else Stat(e.size, e.mtime)


def is_file(path) -> bool:
    try:
        return os.path.isfile(path) if not in_zip(path) else entry(path) is not None
    except OSError:
        return False


def is_dir(path) -> bool:
    """Whether a path is a folder, a zip, or a folder in one."""
    if (got := split(path)) is None:
        return os.path.isdir(path)
    try:
        return got[1] in _index(got[0]).folders
    except OSError:
        return False


def exists(path) -> bool:
    return is_file(path) or is_dir(path)


def listdir(folder) -> list[str]:
    """os.listdir, of a zip or a folder in one too."""
    if (got := split(folder)) is None:
        return os.listdir(folder)
    dirs, files = _index(got[0]).folders.get(got[1], ([], []))
    return [*dirs, *files]


def beside(path, pattern: str) -> list[Path]:
    """The files next to a photo whose names fit a pattern (Path.glob on its folder), in name order."""
    p = Path(path)
    if split(p) is None:
        return sorted(p.parent.glob(pattern))
    return sorted(p.parent / n for n in listdir(p.parent)
                  if fnmatch.fnmatchcase(n.lower(), pattern.lower()) and is_file(p.parent / n))


def walk(zip_path):
    """os.walk of a zip, or of a folder in one. Files that also lie unpacked beside the zip are left out, or a zip that was
    unpacked by hand and kept would count every photo twice."""
    top, inner = split(zip_path)
    _hold()
    index = _index(top)
    unpacked = _Unpacked(top)
    left_out = []

    def level(folder: str):
        dirs, files = (list(x) for x in index.folders.get(folder, ([], [])))
        mine = [f for f in files if not unpacked.has(index.files[f"{folder}/{f}" if folder else f])]
        left_out.extend(files[:len(files) - len(mine)])
        yield os.path.join(top, *folder.split("/")) if folder else top, dirs, mine
        for d in dirs:
            yield from level(f"{folder}/{d}" if folder else d)

    yield from level(inner)
    _note(top, index.notes)
    if left_out:
        _note(top, [f"{len(left_out)} of its files also lie unpacked beside it: those are used, not the zip's"], "info")


class _Unpacked:
    """Which files of a zip lie beside it already, where unpacking it by hand puts them: in the zip's own folder or in
    a folder with the zip's name, under the same path and with the same size."""

    def __init__(self, zip_path: str):
        self.tops = [os.path.dirname(zip_path) or ".", os.path.splitext(zip_path)[0]]
        self.sizes: dict[str, dict] = {}

    def has(self, e: Entry) -> bool:
        parts = e.name.split("/")
        return any(self._in(os.path.join(top, *parts[:-1])).get(parts[-1]) == e.size for top in self.tops)

    def _in(self, folder: str) -> dict:
        if folder not in self.sizes:
            try:
                with os.scandir(folder) as found:
                    self.sizes[folder] = {f.name: f.stat().st_size for f in found if f.is_file()}
            except OSError:
                self.sizes[folder] = {}
        return self.sizes[folder]


# --------------------------------------------------------------------------- what the log should say

_NOTES: list[tuple[str, str]] = []
_SAID: set[str] = set()


def _note(zip_path: str, notes: list[str], level: str = "warning") -> None:
    for n in notes:
        text = f"{zip_path}: {n}"
        if text not in _SAID:
            _SAID.add(text)
            _NOTES.append((level, text))


def say(rep) -> None:
    """Report what was left out of the zips that were looked into since the last call: a line for each zip and reason."""
    for level, text in _NOTES:
        (rep.warning if level == "warning" else rep.info)(text)
    _NOTES.clear()


# --------------------------------------------------------------------------- reading

def _stream(e: Entry):
    """The file's bytes in pieces, as they come out of the zip."""
    with builtins.open(e.zip, "rb") as fh:
        fh.seek(e.offset)
        head = fh.read(30)
        if len(head) < 30 or head[:4] != b"PK\x03\x04":
            raise DamagedFile(errno.EIO, "the zip is damaged where this file starts", str(e.path))
        fh.seek(sum(struct.unpack("<HH", head[26:30])), io.SEEK_CUR)
        left = e.packed
        unpack = _unpacker(e)
        while left > 0:
            got = fh.read(min(_CHUNK, left))
            if not got:
                raise DamagedFile(errno.EIO, "the zip ends in the middle of this file", str(e.path))
            left -= len(got)
            try:
                yield from unpack(got)
            except (zlib.error, ValueError, RuntimeError, EOFError) as why:
                raise DamagedFile(errno.EIO, f"damaged in the zip ({why})", str(e.path)) from why


def _unpacker(e: Entry):
    """A function that takes packed bytes and yields unpacked ones, never far more than _CHUNK at a time."""
    if e.method == STORED:
        return lambda data: (data,)
    if e.method == DEFLATE64:
        import inflate64
        inflater = inflate64.Inflater()
        # (its output can't be limited, so it gets little at a time: Deflate64 makes a byte into 1032 at most)
        return lambda data: (inflater.inflate(data[i:i + 4096]) for i in range(0, len(data), 4096))
    d = zlib.decompressobj(-15)

    def inflate(data):
        while not d.eof:
            out = d.decompress(data, _CHUNK)
            yield out
            data = d.unconsumed_tail
            if not data and len(out) < _CHUNK:          # (a full piece may have more behind it, though no input is left)
                return
    return inflate


class _Member(io.RawIOBase):
    """A file in a zip, read in place. What was read stays in memory, so going back costs nothing: a header reader
    jumps about in the first few kilobytes of a photo, and never asks for the rest."""

    def __init__(self, e: Entry):
        super().__init__()
        self.entry, self.name = e, str(e.path)
        self._pieces, self._have, self._at = _stream(e), bytearray(), 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._at

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        self._at = max(0, offset + {io.SEEK_SET: 0, io.SEEK_CUR: self._at, io.SEEK_END: self.entry.size}[whence])
        return self._at

    def readinto(self, buffer) -> int:
        want = min(self._at + len(buffer), self.entry.size)
        while len(self._have) < want:
            piece = next(self._pieces, None)
            if piece is None:
                break
            self._have += piece
        got = self._have[self._at:min(want, len(self._have))]
        buffer[:len(got)] = got
        self._at += len(got)
        return len(got)

    def close(self) -> None:
        if not self.closed:
            self._pieces.close()
            self._have = bytearray()
        super().close()


def open(path):          # used as zips.open, in the place of the built-in one
    """A file opened for reading its bytes, in a zip too (without unpacking it). For the pixels, use local()."""
    e = entry(path)
    return builtins.open(path, "rb") if e is None else io.BufferedReader(_Member(e), 1 << 16)


def for_rawpy(path):
    """What rawpy opens a camera raw file from: its path, or for one in a zip the file, read into memory. For a look at one
    file's settings; local() is for its pixels."""
    return open(path) if in_zip(path) else os.fspath(path)


# --------------------------------------------------------------------------- the copies

def _copy_of(e: Entry, folder: str) -> str:
    """Where a file's copy goes. A new version of the zip gets new names; the ending stays, since readers go by it."""
    st = os.stat(e.zip)
    key = hashlib.sha256(f"{e.zip}|{st.st_mtime_ns}|{st.st_size}|{e.name}".encode("utf-8", "surrogatepass")).hexdigest()[:24]
    ending = re.sub(r"[^a-z0-9.]", "", os.path.splitext(e.name)[1].lower())[:12]
    return os.path.join(folder, key + ending)


def local(path) -> Path:
    """An ordinary file with the bytes of a path: the path itself, or for a file in a zip its copy, unpacked now if it
    isn't there yet. Any process of the run may ask for it."""
    e = entry(path)
    if e is None:
        return Path(path)
    folder = os.environ.get(ENV, "")
    if not folder:
        raise OSError(errno.EINVAL, "this command doesn't unpack zip files", str(path))
    copy = _copy_of(e, folder)
    if not os.path.isfile(copy):
        _hold()
        _unpack(e, copy)
    return Path(copy)


def _unpack(e: Entry, copy: str) -> None:
    """Write a file's copy: whole and checked, or not at all."""
    os.makedirs(os.path.dirname(copy), exist_ok=True)
    if shutil.disk_usage(os.path.dirname(copy)).free < e.size + ROOM_LEFT:
        raise NoRoom(errno.ENOSPC, f"no room to unpack it ({_size(e.size)})", str(e.path))
    part = f"{copy}.{os.getpid()}-{threading.get_ident()}.part"
    size = crc = 0
    try:
        with builtins.open(part, "wb") as fh:
            for piece in _stream(e):
                size += len(piece)
                if size > e.size:
                    raise DamagedFile(errno.EIO, "damaged in the zip (it is larger than the zip says)", str(e.path))
                crc = zlib.crc32(piece, crc)
                fh.write(piece)
        if size != e.size or crc != e.crc:
            raise DamagedFile(errno.EIO, "damaged in the zip (its checksum is wrong)", str(e.path))
        os.utime(part, (e.mtime, e.mtime))
        try:
            os.replace(part, copy)
        except PermissionError:                 # Windows: another worker unpacked it meanwhile and has it open
            if not os.path.isfile(copy):
                raise
    finally:
        if os.path.exists(part):
            _remove(part)


def _size(n: float) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.0f} MB"


def packed(paths) -> list[Entry]:
    """The files among these that are in zips and have no copy yet."""
    folder = os.environ.get(ENV, "")
    out = []
    for p in dict.fromkeys(os.fspath(p) for p in paths):
        try:
            e = entry(p)
        except OSError:
            continue
        if e is not None and not (folder and os.path.isfile(_copy_of(e, folder))):
            out.append(e)
    return out


def check_room(paths) -> int:
    """Before a target: is there room for its photos that are in zips? Copies of earlier targets, kept for a review, go first
    when there isn't. Returns the bytes that will be unpacked; NoRoom says how much is missing."""
    todo = packed(paths)
    folder = os.environ.get(ENV, "")
    if not todo or not folder:
        return 0
    need = sum(e.size for e in todo)
    if _free(folder) < need + ROOM_LEFT:
        clear()
        need = sum(e.size for e in packed(paths))
        if (free := _free(folder)) < need + ROOM_LEFT:
            raise NoRoom(errno.ENOSPC, f"not enough room to unpack the photos: {_size(need)} are needed on the disk of "
                                       f"{Path(folder).parent.parent}, and {_size(free)} are free")
    return need


def _free(folder: str) -> int:
    p = Path(folder)
    while not p.is_dir() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free


# --------------------------------------------------------------------------- the run's folder

class _Run:
    """The main process's hold on its folder of copies."""
    folder: Path | None = None
    lock = None
    owner: dict = {}
    paused = False
    made: Path | None = None             # the results folder, when there was none before this run


def use(results: Path, tool: str, root: Path) -> None:
    """Name this run's folder for copies, under a results folder (`<library>\\_processed`), and tidy up after runs that
    were stopped. The folder is made when the first zip is met. A paused run of the same tool on the same root is
    carried on: its copies are used again."""
    end()
    parent = Path(results) / FOLDER
    _Run.owner = {"tool": tool, "root": os.path.abspath(root), "state": "running"}
    kept = _sweep(parent, _Run.owner)
    _Run.folder = kept or parent / f"{tool}-{dt.datetime.now():%Y%m%d-%H%M%S}-{os.getpid()}"
    os.environ[ENV] = str(_Run.folder)
    if kept:
        _hold()
    atexit.register(end)


def _hold() -> None:
    """Make the run's folder and lock it, once, in the process that called use()."""
    if _Run.folder is None or _Run.lock is not None:
        return
    try:
        results = _Run.folder.parent.parent
        _Run.made = None if results.is_dir() else results
        _Run.folder.mkdir(parents=True, exist_ok=True)
        _Run.lock = builtins.open(_Run.folder / LOCK, "a+b")
        _lock(_Run.lock)
        _write_owner("running")
    except OSError:                  # a results folder that can't be written: the run itself will say so
        pass


def _write_owner(state: str) -> None:
    _Run.owner = dict(_Run.owner, state=state, since=dt.datetime.now().isoformat(timespec="seconds"))
    (_Run.folder / OWNER).write_text(json.dumps(_Run.owner, indent=1), encoding="utf-8")


def _lock(fh) -> bool:
    """Take a file's lock without waiting. The system lets go of it when the process ends, however it ends. False when
    another process has it; OSError where the disk has no locks."""
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError as e:
        if e.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
            return False
        raise


def _abandoned(folder: Path) -> dict | None:
    """What a folder of copies says about its run, when that run has ended: {} for one that was stopped. None: leave it."""
    old = time.time() - folder.stat().st_mtime
    try:
        with builtins.open(folder / LOCK, "a+b") as fh:
            if not _lock(fh):
                return None
    except OSError:                   # no locks here (some network drives): only an old one is surely abandoned
        return {} if old > KEEP_DAYS * 86400 else None
    try:
        owner = json.loads((folder / OWNER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {} if old > 60 else None                      # (one that is being made this moment)
    return owner if owner.get("state") == "paused" and old < KEEP_DAYS * 86400 else {}


def _sweep(parent: Path, me: dict) -> Path | None:
    """Take away the copies of runs that were stopped, and of ones paused long ago. Returns the folder of a paused run that
    this one carries on."""
    kept = None
    try:
        folders = sorted(d for d in parent.iterdir() if d.is_dir() and re.search(r"-\d{8}-\d{6}-\d+$", d.name))
    except OSError:
        return None
    for d in folders:
        try:
            owner = _abandoned(d)
        except OSError:
            continue
        if owner and kept is None and all(owner.get(k) == me[k] for k in ("tool", "root")):
            kept = d
        elif owner is not None and (not owner or owner.get("root") == me["root"] and owner.get("tool") == me["tool"]):
            _remove_folder(d)
    return kept


_COPY = re.compile(r"[0-9a-f]{24}(\.[a-z0-9.]*)?$")


def _is_ours(name: str) -> bool:
    return bool(_COPY.match(re.sub(r"\.\d+-\d+\.part$", "", name)))


def clear() -> None:
    """A target is done: take its copies away."""
    if _Run.folder is None or not _Run.folder.is_dir():
        return
    for f in _Run.folder.iterdir():
        if _is_ours(f.name):
            _remove(f)


def drop(paths) -> None:
    """These files are done with: take their copies away. For a worker process too, which has no hold on the folder."""
    folder = os.environ.get(ENV, "")
    if not folder:
        return
    for p in paths:
        try:
            e = entry(p)
        except OSError:
            continue
        if e is not None and os.path.exists(copy := _copy_of(e, folder)):
            _remove(copy)


def keep() -> None:
    """The run is pausing for review: leave the copies for the run that carries it on."""
    if _Run.lock is not None:
        _Run.paused = True


def end() -> None:
    """The run is over: take its copies away, unless it is paused."""
    folder, lock, paused, made = _Run.folder, _Run.lock, _Run.paused, _Run.made
    if lock is not None and paused and folder.is_dir() and any(_is_ours(f.name) for f in folder.iterdir()):
        _write_owner("paused")
    else:
        paused = False
    _Run.folder, _Run.lock, _Run.paused, _Run.made = None, None, False, None
    if folder is not None and os.environ.get(ENV) == str(folder):
        del os.environ[ENV]
    if lock is not None:
        lock.close()
        if not paused:
            _remove_folder(folder)
            if made is not None:
                with contextlib.suppress(OSError):       # (only when nothing else was put in it)
                    made.rmdir()


def _remove(path) -> None:
    """Delete a copy. Windows refuses while another program holds it (a virus scanner, say): tried again for a moment, and
    then left for the next run."""
    for wait in (0, 0.1, 0.3, 1.0):
        time.sleep(wait)
        try:
            os.remove(path)
            return
        except FileNotFoundError:
            return
        except OSError:
            continue


def _remove_folder(folder: Path) -> None:
    """Delete a folder of copies: the files that were put there, then the folder if nothing else is in it."""
    try:
        for f in folder.iterdir():
            if _is_ours(f.name):
                _remove(f)
        if any(f.name not in (OWNER, LOCK) for f in folder.iterdir()):
            return                        # (the next run finds what is left by them)
        _remove(folder / OWNER)
        _remove(folder / LOCK)
        folder.rmdir()
        folder.parent.rmdir()             # (only when this was the last one)
    except OSError:
        pass
