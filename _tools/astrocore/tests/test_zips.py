"""Photos in zip files (astrocore.zips): the same files, names and bytes as from a folder, and nothing outside it (#1511)."""
import datetime as dt
import errno
import io
import os
import struct
import subprocess
import sys
import time
import zipfile
import zlib
from pathlib import Path

import numpy as np
import pytest

from astrocore import folders, zips
from astrocore.exifcache import ExifCache

TOOLS = Path(__file__).resolve().parents[2]
RNG = np.random.default_rng(7)
PHOTO = RNG.integers(0, 40, 300_000, dtype=np.uint8).tobytes() + b"end"            # packs to about two thirds


@pytest.fixture(autouse=True)
def _fresh():
    yield
    zips.end()
    zips._NOTES.clear()
    zips._SAID.clear()


def make_zip(path: Path, files: dict, method=zipfile.ZIP_DEFLATED) -> Path:
    with zipfile.ZipFile(path, "w", method) as z:
        for name, data in files.items():
            info = zipfile.ZipInfo(name, (2024, 3, 9, 21, 30, 10))
            info.compress_type = method
            info.external_attr = 0o100644 << 16             # an ordinary file, as zip programs on Unix and macOS write it
            z.writestr(info, data)
    return path


def make_zip64(path: Path, files: dict) -> Path:
    """A zip packed with Deflate64, as Windows' own zip folders pack large files: zipfile can list one, not write one."""
    inflate64 = pytest.importorskip("inflate64")
    body, central = b"", b""
    for name, data in files.items():
        d = inflate64.Deflater()
        packed = d.deflate(data) + d.flush()
        raw = name.encode()
        head = struct.pack("<HHHHHLLLHH", 21, 0, 9, 0xABC0, 0x5869, zlib.crc32(data), len(packed), len(data), len(raw), 0)
        central += b"PK\x01\x02" + struct.pack("<H", 21) + head + struct.pack("<HHHLL", 0, 0, 0, 0, len(body)) + raw
        body += b"PK\x03\x04" + head + raw + packed
    end = b"PK\x05\x06" + struct.pack("<HHHHLLH", 0, 0, len(files), len(files), len(central), len(body), 0)
    path.write_bytes(body + central + end)
    return path


def makers():
    return [("stored", lambda p, f: make_zip(p, f, zipfile.ZIP_STORED)), ("deflate", make_zip), ("deflate64", make_zip64)]


@pytest.mark.parametrize("make", [m for _, m in makers()], ids=[n for n, _ in makers()])
def test_a_zip_reads_like_a_folder(tmp_path, make):
    z = make(tmp_path / "M 42.zip", {"lights/L_001.fit": PHOTO, "lights/L_002.fit": b"small", "darks/D.fit": PHOTO[::-1]})
    found = {Path(d) / f for d, _, files in folders.walk(tmp_path) for f in files}
    assert found == {z / "lights" / "L_001.fit", z / "lights" / "L_002.fit", z / "darks" / "D.fit"}
    p = z / "lights" / "L_001.fit"
    assert zips.stat(p).st_size == len(PHOTO) and zips.is_file(p) and not zips.is_file(z / "lights") and zips.is_dir(z / "lights")
    with zips.open(p) as fh:                        # in place: back and forth, as an EXIF reader goes
        assert fh.read(10) == PHOTO[:10]
        fh.seek(-3, io.SEEK_END)
        assert fh.read() == b"end"
        fh.seek(1000)
        assert fh.read(500) == PHOTO[1000:1500]
    zips.use(tmp_path / "_processed", "tool", tmp_path)
    copy = zips.local(p)
    assert copy.read_bytes() == PHOTO and copy.suffix == ".fit" and copy.is_relative_to(tmp_path / "_processed" / "_unpacked")
    assert zips.local(p) == copy
    assert abs(os.path.getmtime(copy) - zips.stat(p).st_mtime) < 0.01


def test_ordinary_paths_are_left_alone(tmp_path):
    f = tmp_path / "a.zip.fit"
    f.write_bytes(b"x")
    odd = tmp_path / "folder.zip"
    odd.mkdir()
    (odd / "b.fit").write_bytes(b"y")
    for p in (f, odd / "b.fit"):
        assert zips.split(p) is None and zips.entry(p) is None and zips.local(p) == p and zips.stat(p).st_size == 1
    assert zips.name_of(odd) == "folder.zip"
    assert {Path(d) / x for d, _, fs in folders.walk(tmp_path) for x in fs} == {f, odd / "b.fit"}


def test_a_folder_name_without_its_ending(tmp_path):
    assert zips.name_of(make_zip(tmp_path / "M 42 - Orion.zip", {"a.fit": b"x"})) == "M 42 - Orion"
    assert zips.name_of(tmp_path / "M 42.1") == "M 42.1"


def test_a_search_can_leave_a_folder_in_a_zip_out(tmp_path):
    make_zip(tmp_path / "x.zip", {"_junk/a.fit": b"1", "keep/b.fit": b"2", "__MACOSX/keep/._b.fit": b"3"})
    found = []
    for d, dirs, files in folders.walk(tmp_path):
        dirs[:] = [n for n in dirs if not n.startswith("_")]
        found += [Path(d) / f for f in files]
    assert [f.name for f in found] == ["b.fit"]
    for _d, dirs, files in folders.walk(tmp_path):
        assert not files
        dirs[:] = []                                       # the zip itself is left out as a folder is


def test_a_zip_unpacked_by_hand_and_kept_doesnt_count_twice(tmp_path):
    files = {"night/a.fit": b"aa", "night/b.fit": b"bbb"}
    for where in (tmp_path / "beside", tmp_path / "in its name" / "lights"):
        zip_at = tmp_path / "beside" if where.name == "beside" else tmp_path / "in its name"
        (where / "night").mkdir(parents=True)
        make_zip(zip_at / "lights.zip", files)
        (where / "night" / "a.fit").write_bytes(b"aa")
        (where / "night" / "b.fit").write_bytes(b"other bytes")             # another file of the same name
        found = [Path(d) / f for d, _, fs in folders.walk(zip_at) for f in fs]
        assert sorted(found) == sorted([where / "night" / "a.fit", where / "night" / "b.fit",
                                        zip_at / "lights.zip" / "night" / "b.fit"])
    rep = Said()
    zips.say(rep)
    assert rep.infos and "lie unpacked beside it" in rep.infos[0] and not rep.warnings


class Said:
    def __init__(self):
        self.infos, self.warnings, self.errors = [], [], []
        self.info, self.warning, self.error = self.infos.append, self.warnings.append, self.errors.append


# --------------------------------------------------------------------------- what isn't trusted

def test_names_that_lead_outside_and_links_are_refused(tmp_path):
    lib = tmp_path / "lib"
    lib.mkdir()
    z = lib / "bad.zip"
    with zipfile.ZipFile(z, "w") as f:
        for name in ("../up.fit", "/top.fit", "C:/drive.fit", "a/../../b.fit", "..\\back.fit", "\\\\server\\share.fit"):
            f.writestr(zipfile.ZipInfo(name), b"bad")
        link = zipfile.ZipInfo("link.fit")
        link.external_attr = 0o120777 << 16
        f.writestr(link, "/etc/passwd")
        f.writestr("good/ok.fit", b"good")
    zips.use(lib / "_processed", "tool", lib)
    found = [Path(d) / n for d, _, fs in folders.walk(lib) for n in fs]
    assert found == [z / "good" / "ok.fit"]
    rep = Said()
    zips.say(rep)
    assert len(rep.warnings) == 2 and "6 files left out" in rep.warnings[0] and "outside" in rep.warnings[0] and "links" in rep.warnings[1]
    zips.local(found[0])
    assert sorted(p.name for p in tmp_path.iterdir()) == ["lib"]


def test_copies_have_names_that_every_system_allows(tmp_path):
    long = "/".join(["a folder with quite a long name"] * 12) + "/NUL.fit"
    names = {"M42 10:30.fit": b"1", "M42 10_30.fit": b"2", "CON.cr2": b"3", "Ünïcode ☆.fit": b"4", "end. ": b"5", long: b"6",
             "A.FIT": b"7", "a.fit": b"8"}
    make_zip(tmp_path / "x.zip", names)
    zips.use(tmp_path / "_processed", "tool", tmp_path)
    found = [Path(d) / n for d, _, fs in folders.walk(tmp_path) for n in fs]
    assert len(found) == len(names)
    copies = {zips.local(p): zips.open(p).read() for p in found}
    assert len(copies) == len(names) and sorted(copies.values()) == [b"1", b"2", b"3", b"4", b"5", b"6", b"7", b"8"]
    for c, data in copies.items():
        assert c.read_bytes() == data and len(c.name) < 40 and c.name.isascii() and c.name == c.name.lower()


def test_locked_nested_and_unknown_files_are_named(tmp_path):
    z = make_zip(tmp_path / "x.zip", {"a.fit": b"a", "more.zip": b"PK", "locked.fit": b"b"})
    data = bytearray(z.read_bytes())
    at = data.rfind(b"PK\x01\x02", 0, data.rfind(b"locked.fit"))
    data[at + 8] |= 1                                    # the flag for a password, in the zip's list
    z.write_bytes(data)
    assert [n for _, _, fs in folders.walk(tmp_path) for n in fs] == ["a.fit"]
    rep = Said()
    zips.say(rep)
    assert any("password: locked.fit" in w for w in rep.warnings) and any("zip in a zip" in w for w in rep.warnings)
    zips.say(rep)
    assert len(rep.warnings) == 2                        # said once


def test_a_broken_zip_is_named(tmp_path):
    (tmp_path / "half.zip").write_bytes(make_zip(tmp_path / "x.zip", {"a.fit": PHOTO}).read_bytes()[:5000])
    assert [n for _, _, fs in folders.walk(tmp_path) for n in fs] == ["a.fit"]
    rep = Said()
    zips.say(rep)
    assert len(rep.warnings) == 1 and "half.zip" in rep.warnings[0] and "can't be read" in rep.warnings[0]


def _damaged(z: Path, change) -> Path:
    data = bytearray(z.read_bytes())
    change(data)
    z.write_bytes(data)
    return z / "a.fit"


def test_a_damaged_file_leaves_no_copy(tmp_path):
    zips.use(tmp_path / "_processed", "tool", tmp_path)

    def flip(data):
        data[2000] ^= 0xFF

    def false_size(data):                                # the list says 10 bytes: the rest must not reach the disk
        at = data.rfind(b"PK\x01\x02")
        data[at + 24:at + 28] = struct.pack("<L", 10)

    def cut(data):
        at = data.rfind(b"PK\x01\x02")
        data[at + 20:at + 24] = struct.pack("<L", 1000)
    for i, (change, method, says) in enumerate(((flip, zipfile.ZIP_STORED, "checksum"), (flip, zipfile.ZIP_DEFLATED, "damaged"),
                                                (false_size, zipfile.ZIP_DEFLATED, "larger"), (cut, zipfile.ZIP_DEFLATED, "damaged"))):
        p = _damaged(make_zip(tmp_path / f"{i}.zip", {"a.fit": PHOTO}, method), change)
        with pytest.raises(zips.DamagedFile, match=says):
            zips.local(p)
        kept = [f for f in Path(os.environ[zips.ENV]).iterdir() if f.name not in (zips.OWNER, zips.LOCK)]
        assert not kept, says


@pytest.mark.parametrize("make", [make_zip, make_zip64])
def test_a_file_just_over_a_piece_is_whole(tmp_path, make):
    """The last bytes of a file with an even end, as a black edge is, come out when its input is used up already: those of
    a file a little larger than the pieces that it is unpacked in were lost, and it was called damaged (#1658)."""
    zips.use(tmp_path / "_processed", "x", tmp_path)
    for more in range(0, 300, 20):
        data = os.urandom(1 << 16) + bytes(2 * zips._CHUNK + more - (1 << 16))
        z = make(tmp_path / f"{more}.zip", {"L.fit": data})
        assert zips.local(z / "L.fit").read_bytes() == data, more
    zips.end()


def test_too_little_room_is_said_before_anything_is_unpacked(tmp_path, monkeypatch):
    z = make_zip(tmp_path / "x.zip", {"a.fit": PHOTO, "b.fit": PHOTO})
    zips.use(tmp_path / "_processed", "tool", tmp_path)
    assert zips.check_room([z / "a.fit", z / "b.fit"]) == 2 * len(PHOTO)
    old = zips.local(z / "a.fit")
    assert zips.check_room([z / "a.fit", z / "b.fit"]) == len(PHOTO)            # one is there already
    monkeypatch.setattr(zips, "_free", lambda folder: zips.ROOM_LEFT + 1000)
    with pytest.raises(zips.NoRoom, match="not enough room"):
        zips.check_room([z / "b.fit"])
    assert not old.exists()                                                      # an earlier target's copies went first
    assert zips.check_room([tmp_path / "ordinary.fit"]) == 0
    monkeypatch.setattr(zips.shutil, "disk_usage", lambda p: type("U", (), {"free": 10})())
    with pytest.raises(zips.NoRoom):
        zips.local(z / "b.fit")


# --------------------------------------------------------------------------- when the copies go

def _copies(lib: Path) -> list[Path]:
    return [f for f in (lib / "_processed").rglob("*") if f.is_file() and f.name not in (zips.OWNER, zips.LOCK)]


def test_copies_go_when_the_target_is_done_and_when_the_run_ends(tmp_path):
    z = make_zip(tmp_path / "x.zip", {"a.fit": b"a", "b.fit": b"b"})
    before = z.read_bytes()
    zips.use(tmp_path / "_processed", "tool", tmp_path)
    zips.local(z / "a.fit")
    zips.clear()
    assert not _copies(tmp_path)
    mine = zips.local(z / "b.fit").parent / "notes.txt"
    mine.write_text("not unpacked here")
    zips.end()
    assert _copies(tmp_path) == [mine] and zips.ENV not in os.environ             # only what was unpacked is deleted
    assert z.read_bytes() == before


def test_a_run_without_zips_makes_no_folder(tmp_path):
    (tmp_path / "a.fit").write_bytes(b"a")
    zips.use(tmp_path / "_processed", "tool", tmp_path)
    assert [f for _, _, fs in folders.walk(tmp_path) for f in fs] == ["a.fit"]
    zips.end()
    assert not (tmp_path / "_processed").exists()


def test_a_paused_run_is_carried_on_with_its_copies(tmp_path):
    z = make_zip(tmp_path / "x.zip", {"a.fit": b"a"})
    zips.use(tmp_path / "_processed", "tool", tmp_path)
    copy = zips.local(z / "a.fit")
    zips.keep()
    zips.end()
    assert copy.exists()
    for tool, root in (("other", tmp_path), ("tool", tmp_path / "M31")):       # another tool leaves them, and the same one elsewhere
        zips.use(tmp_path / "_processed", tool, root)
        zips.end()
        assert copy.exists(), (tool, root)
    zips.use(tmp_path / "_processed", "tool", tmp_path)
    assert zips.local(z / "a.fit") == copy
    zips.end()
    assert not copy.exists() and not (tmp_path / "_processed" / "_unpacked").exists()


def test_copies_of_a_run_paused_long_ago_go(tmp_path, monkeypatch):
    z = make_zip(tmp_path / "x.zip", {"a.fit": b"a"})
    zips.use(tmp_path / "_processed", "tool", tmp_path)
    copy = zips.local(z / "a.fit")
    zips.keep()
    zips.end()
    late = time.time() + (zips.KEEP_DAYS + 1) * 86400
    monkeypatch.setattr(zips.time, "time", lambda: late)
    zips.use(tmp_path / "_processed", "other", tmp_path)
    assert not copy.exists()


def test_on_a_disk_without_locks_only_old_copies_go(tmp_path, monkeypatch):
    """Some network drives have no locks: whether the run is still going can't be told there, so recent copies stay."""
    z = make_zip(tmp_path / "x.zip", {"a.fit": b"a"})
    zips.use(tmp_path / "_processed", "tool", tmp_path)
    copy = zips.local(z / "a.fit")
    zips.keep()
    zips.end()

    def no_locks(fh):
        raise OSError(errno.ENOLCK, "no locks here")
    monkeypatch.setattr(zips, "_lock", no_locks)
    zips.use(tmp_path / "_processed", "other", tmp_path)
    zips.end()
    assert copy.exists()
    late = time.time() + (zips.KEEP_DAYS + 1) * 86400
    monkeypatch.setattr(zips.time, "time", lambda: late)
    zips.use(tmp_path / "_processed", "other", tmp_path)
    assert not copy.exists()


STOPPED = """
import os, sys, time
sys.path.insert(0, sys.argv[1])
from astrocore import zips
zips.use(sys.argv[2] + "/_processed", "tool", sys.argv[2])
print(zips.local(sys.argv[2] + "/x.zip/a.fit"), flush=True)
time.sleep(60)
"""


def test_copies_of_a_run_that_was_killed_go_at_the_next_and_a_running_ones_stay(tmp_path):
    make_zip(tmp_path / "x.zip", {"a.fit": b"a"})
    p = subprocess.Popen([sys.executable, "-c", STOPPED, str(TOOLS / "astrocore"), str(tmp_path)], stdout=subprocess.PIPE, text=True)
    try:
        copy = Path(p.stdout.readline().strip())
        assert copy.is_file()
        zips.use(tmp_path / "_processed", "tool", tmp_path)
        zips.end()
        assert copy.is_file()                              # its run is still going
    finally:
        p.kill()
        p.wait()
        p.stdout.close()
    zips.use(tmp_path / "_processed", "other", tmp_path)
    assert not copy.exists()


def test_a_copy_that_another_program_holds_is_left_for_the_next_run(tmp_path, monkeypatch):
    z = make_zip(tmp_path / "x.zip", {"a.fit": b"a"})
    zips.use(tmp_path / "_processed", "tool", tmp_path)
    copy = zips.local(z / "a.fit")
    real = os.remove
    monkeypatch.setattr(zips.time, "sleep", lambda s: None)

    def held(p):
        if Path(p) == copy:
            raise PermissionError(13, "in use")
        real(p)
    monkeypatch.setattr(zips.os, "remove", held)
    zips.end()
    assert copy.exists()
    monkeypatch.setattr(zips.os, "remove", real)
    zips.use(tmp_path / "_processed", "other", tmp_path)
    assert not copy.exists()


def test_a_command_that_doesnt_unpack_says_so(tmp_path):
    z = make_zip(tmp_path / "x.zip", {"a.fit": b"a"})
    with pytest.raises(OSError, match="doesn't unpack"):
        zips.local(z / "a.fit")


# --------------------------------------------------------------------------- headers and times

def test_times_in_a_zip(tmp_path):
    z = tmp_path / "x.zip"
    when = int(dt.datetime(2024, 3, 9, 20, 30, 11, tzinfo=dt.timezone.utc).timestamp())
    with zipfile.ZipFile(z, "w") as f:
        a = zipfile.ZipInfo("unix.fit", (2024, 3, 9, 21, 30, 10))
        a.extra = struct.pack("<HHBi", 0x5455, 5, 1, when)
        f.writestr(a, b"x")
        b = zipfile.ZipInfo("windows.fit", (2024, 3, 9, 21, 30, 10))
        ticks = (when + 11644473600) * 10_000_000 + 5_000_000
        b.extra = struct.pack("<HHLHHQQQ", 0x000A, 32, 0, 1, 24, ticks, ticks, ticks)
        f.writestr(b, b"x")
        f.writestr(zipfile.ZipInfo("plain.fit", (2024, 3, 9, 21, 30, 10)), b"x")
    assert zips.stat(z / "unix.fit").st_mtime == when and zips.stat(z / "windows.fit").st_mtime == when + 0.5
    assert zips.stat(z / "plain.fit").st_mtime == time.mktime((2024, 3, 9, 21, 30, 10, 0, 0, -1))


def test_the_same_night_from_a_zip_as_from_a_folder(tmp_path):
    from astrocore import frames, readers, sessions
    readers.install()
    folder = tmp_path / "in a folder" / "M 42 - Orion" / "lights"
    folder.mkdir(parents=True)
    for i in range(6):
        readers.write_fits(folder / f"L_{i}.fit", RNG.integers(900, 1100, (40, 60)).astype(np.float32),
                           {"EXPTIME": 30.0, "GAIN": 100, "DATE-OBS": f"2024-03-09T22:0{i}:00", "INSTRUME": "Cam", "BAYERPAT": "RGGB",
                            "IMAGETYP": "Light"})
    packed = tmp_path / "in a zip"
    packed.mkdir()
    make_zip(packed / "M 42 - Orion.zip", {f"lights/{f.name}": f.read_bytes() for f in folder.iterdir()})
    general = {"target_match": [r"^M\s?\d"], "target_include": [], "target_exclude": [], "calibration_dirs": ["Cameras"],
               "output_dirname": "_processed", "combined_dirname": "combined", "night_split_hour": 12, "min_session_files": 5}
    nights = []
    for lib in (tmp_path / "in a folder", packed):
        zips.use(lib / "_processed", "tool", lib)
        _, found, combined = sessions.resolve_sessions(lib, {"general": general}, ExifCache(lib / "cache.json"))
        assert len(found) == len(combined) == 1
        s = found[0]
        assert s.object == "M 42 - Orion" and s.out == lib / "_processed" / "M 42 - Orion" / "2024-03-09"
        pixels = [frames.read_mosaic(Path(f))[0] for f in s.files]
        nights.append(([Path(f).name for f in s.files], [frames.read_exif(Path(f)) for f in s.files], pixels))
    (names, exif, pixels), (names2, exif2, pixels2) = nights
    assert names == names2 and exif == exif2 and all(np.array_equal(a, b) for a, b in zip(pixels, pixels2, strict=True))
    assert str(packed / "M 42 - Orion.zip" / "lights" / "L_0.fit") in found[0].files       # records name the zip


def test_a_camera_raw_in_a_zip(tmp_path):
    """Its EXIF, its pixels and the camera's colour matrix, which rawpy reads."""
    sys.path.insert(0, str(TOOLS / "sample_data"))
    import dng
    from astrocore import finish, frames
    from astrocore.lucky.sources import RawSource
    folder = tmp_path / "raws"
    folder.mkdir()
    dng.write_dng(folder / "IMG_1.DNG", RNG.integers(2048, 9000, (64, 96)).astype(np.uint16), when=dt.datetime(2024, 3, 9, 22, 0, 5),
                  exposure_s=30.0, iso=800, focal_mm=200.0, model="Test Camera")
    z = make_zip(tmp_path / "M 42.zip", {"IMG_1.DNG": (folder / "IMG_1.DNG").read_bytes()})
    a, b = folder / "IMG_1.DNG", z / "IMG_1.DNG"
    assert frames.read_exif(b) == frames.read_exif(a) and frames.read_exif(b)["exposure_s"] == 30.0
    colour = finish.camera_colour(str(b))
    assert colour["matrix"] == finish.camera_colour(str(a))["matrix"] and "note" not in colour       # (without a copy)
    layouts = {}
    zips.use(tmp_path / "_processed", "tool", tmp_path)
    assert np.array_equal(frames.read_mosaic(b)[0], frames.read_mosaic(a)[0])
    assert RawSource([b], layouts=layouts).width == RawSource([b], layouts=layouts).width == 96 and len(layouts) == 1


def test_captures_in_a_zip_are_catalogued_like_a_folders(tmp_path):
    """The same captures, ids and results folders; a video is unpacked to be read, and taken away again."""
    from astrocore.lucky import captures
    from astrocore.lucky.sources import write_ser
    a, b = tmp_path / "in a folder", tmp_path / "in a zip"
    day = a / "Jupiter" / "2024-03-09"
    (day / "Darks").mkdir(parents=True)
    b.mkdir()
    t0 = dt.datetime(2024, 3, 9, 22, 0, tzinfo=dt.timezone.utc).timestamp()
    frame = np.zeros((40, 60), np.uint8)
    frame[10:30, 20:40] = 200
    write_ser(day / "jup1.ser", [frame] * 12, times=[t0 + i * 0.1 for i in range(12)])
    (day / "jup1.CameraSettings.txt").write_text("[Cam]\nGain=250\nExposure=10ms\n")
    write_ser(day / "Darks" / "dark.ser", [frame // 50] * 4, times=[t0 - 60 + i for i in range(4)])
    make_zip(b / "Jupiter.zip", {p.relative_to(a / "Jupiter").as_posix(): p.read_bytes() for p in day.rglob("*") if p.is_file()})
    found = []
    for lib in (a, b):
        zips.use(lib / "_processed", "tool", lib)
        cat = captures.scan(lib, {"Jupiter": []}, burst_gap_s=8.0)
        assert [c for c in cat["captures"] if c.get("error")] == [] and len(cat["captures"]) == len(cat["calibration"]) == 1
        found.append([{k: v for k, v in c.items() if k not in ("files", "output", "settings_file")} | {
            "output": Path(c["output"]).relative_to(lib).as_posix()} for c in cat["captures"] + cat["calibration"] if "output" in c])
        assert not [f for f in _copies(lib)]
    assert found[0] == found[1] and found[0][0]["id"] == "Jupiter/2024-03-09/jup1" and found[0][0]["gain"] == 250
    assert cat["captures"][0]["files"] == [str(b / "Jupiter.zip" / "2024-03-09" / "jup1.ser")]
