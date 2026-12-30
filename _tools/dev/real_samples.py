#!/usr/bin/env python3
"""Make a real sample set from original photos, and check that it holds nothing personal (#1540).

    python dev/real_samples.py make RECIPE.json --photos D:\\Astrophotography --out D:\\sets
    python dev/real_samples.py check D:\\sets\\orion-nebula-1.zip

A set is a small photo library in a zip file: cropped photos of one target with its darks, flats and bias frames,
the gear (and, where a tool needs it, the site) that they were taken with, and a README with the credit and the licence.
The sets aren't in the repository. The maintainer looks at each one and publishes it as a file of a GitHub release;
sample_data/real_samples.json lists the published ones, and AstroProc's **Try the sample** downloads them.

The originals are only read. Nothing of them is copied but the pixels asked for and the few values that a tool reads:
every photo is written anew (a DNG by sample_data/dng.py, a SER by this script), so a camera's serial number, owner,
GPS position, thumbnail and maker notes can't come along. `make` ends with `check`, which reads each file back and
stops at any tag, name or text that isn't on its list.

The recipe says which photos, and it stays with the maintainer, because it names files on their computer:

  {"id": "orion-nebula-1", "title": "The Orion Nebula", "tool": "deepskyproc",
   "credit": "Jane Doe", "licence": "CC BY 4.0", "licence_url": "https://creativecommons.org/licenses/by/4.0/",
   "about": "One line on what the photos show.",
   "gear": {...}, "site": null,
   "photos": [{"files": ["M42/2026-01-15/IMG_0001.CR2", ...], "to": "M42 - Orion Nebula/2026-01-15/Light_{n:03d}.dng",
               "crop": [832, 300, 1792, 2048], "average": 2, "camera": "Canon EOS 20D (2x2)"}],
   "videos": [{"file": "Jupiter/2026-01-10/a.ser", "to": "Jupiter/2026-01-10/jupiter.ser", "crop": [500, 400, 240, 200],
               "frames": [0, 400], "camera": "ZWO ASI224MC", "settings": {"Gain": "300", "Exposure": "10ms"}}]}

- crop: left, top, width and height in the original's pixels, the same for a camera's lights, darks, flats and bias
  frames, so that each pixel keeps its own calibration. Even numbers keep the colour pattern (`average` n: multiples of 2 n).
- average: each n x n block of same-colour pixels becomes one, and the result is a colour mosaic again, 1/n the size.
  A block with a full pixel in it counts as full. The averages are rounded to the camera's own steps, which keeps the
  file small; where their noise is under about 2 steps, `times` 2 or 4 keeps finer ones.
- site: null leaves an empty site in the set. A site is named only where a tool can't do without (an eclipse), and
  only when the person who took the photos has agreed to publish it.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import json
import re
import struct
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "astrocore"), str(ROOT / "sample_data")]      # frames, which reads a raw, and dng
STAMP, README = ".real-sample.json", "README.txt"
GEAR, SITE = "sample_gear.json", "sample_site.json"
EMPTY_SITE = {"version": 1, "name": "", "latitude": None, "longitude": None, "elevation_m": 0.0, "timezone": "local"}
FULL = 0.98                         # a pixel this near the camera's white level counts as full
ZIP_DATE = (1980, 1, 1, 0, 0, 0)    # every file's date in the zip, so it says nothing of the computer


class SetError(Exception):
    """Why a set can't be made, or isn't fit to publish."""


# ------------------------------------------------------------------------------------ the pixels
def average_blocks(mosaic: np.ndarray, n: int, white: float, times: int = 1) -> np.ndarray:
    """A colour mosaic 1/n the size, its numbers multiplied by `times`. Each n x n block of same-colour pixels is
    averaged. A block with a full pixel becomes full."""
    h, w = (s // (2 * n) * (2 * n) for s in mosaic.shape)
    m = mosaic[:h, :w].astype(np.float64)
    out = np.empty((h // n, w // n))
    for y in (0, 1):
        for x in (0, 1):
            same = m[y::2, x::2]
            blocks = same.reshape(h // (2 * n), n, w // (2 * n), n)
            mean = blocks.mean(axis=(1, 3)) * times
            mean[blocks.max(axis=(1, 3)) >= FULL * white] = white * times
            out[y::2, x::2] = mean
    return np.rint(out)


def cut(mosaic: np.ndarray, crop, step: int = 2) -> np.ndarray:
    x, y, w, h = (int(v) for v in crop)
    if any(v % step for v in (x, y, w, h)):
        raise SetError(f"crop {list(crop)}: every number has to be a multiple of {step}, or the colours change places")
    if x < 0 or y < 0 or x + w > mosaic.shape[1] or y + h > mosaic.shape[0]:
        raise SetError(f"crop {list(crop)} leaves the photo ({mosaic.shape[1]} x {mosaic.shape[0]})")
    return mosaic[y:y + h, x:x + w]


def photo(src: Path, to: Path, item: dict, rights: str) -> None:
    """One camera raw, cropped and written anew."""
    import rawpy
    from astrocore import frames
    from dng import write_dng
    mosaic, meta = frames.read_raw_mosaic(src)
    with rawpy.imread(str(src)) as raw:
        matrix = np.asarray(raw.rgb_xyz_matrix, float)[:3, :3]
        wb = np.asarray(raw.camera_whitebalance[:3], float)
    exif = frames.read_raw_exif(src)
    when = dt.datetime.fromisoformat(exif["timestamp"])
    n = int(item.get("average", 1))
    img = cut(mosaic, item["crop"], 2 * n)
    white, times = float(meta["white"]), int(item.get("times", 1))
    if white * times > 65535:
        raise SetError(f"times {times}: the camera's white level ({white:.0f}) no longer fits in 16 bits")
    if n > 1:
        img = average_blocks(img, n, white, times)
    elif times > 1:
        raise SetError("times is for averaged photos: a single pixel has no finer steps")
    cfa = "".join("RGBG"[int(c)] for c in np.ravel(meta["cfa"]))
    write_dng(to, img, cfa=cfa, black=[round(b * times) for b in cell_blacks(meta)], white=round(white * times),
              make=item["camera"].split()[0], model=item["camera"], when=when, exposure_s=float(exif["exposure_s"]),
              iso=int(exif["iso"]), focal_mm=item.get("focal_mm"), matrix=matrix if matrix.any() else None,
              neutral=tuple(wb[1] / wb) if (wb > 0).all() else (1.0, 1.0, 1.0), rights=rights)


def cell_blacks(meta: dict) -> list[float]:
    """The black level of each pixel of the 2 x 2 cell, in reading order (the camera gives them by colour)."""
    return [float(meta["black"][int(c)]) for c in np.ravel(meta["cfa"])]


# ------------------------------------------------------------------------------------ a planet's video
_SER = struct.Struct("<14s7i40s40s40s2q")
_BPP = {100: 3, 101: 3}


def read_ser_header(path: Path) -> dict:
    with open(path, "rb") as f:
        head = f.read(_SER.size)
    if len(head) < _SER.size or not head.startswith(b"LUCAM-RECORDER"):
        raise SetError(f"{path.name} is not a SER video")
    _id, _lu, colour, little, w, h, depth, n, observer, instrument, telescope, local, utc = _SER.unpack(head)
    return {"colour": colour, "little": little, "w": w, "h": h, "depth": depth, "n": n, "planes": _BPP.get(colour, 1),
            "observer": observer, "instrument": instrument, "telescope": telescope, "local": local, "utc": utc}


def video(src: Path, to: Path, item: dict) -> None:
    """A stretch of a SER video, each frame cropped to the same region, with the frames' times. The header names the
    camera; its observer and telescope are left empty, and its local time is the UTC one."""
    h = read_ser_header(src)
    if h["planes"] != 1:
        raise SetError(f"{src.name}: only videos with one value a pixel can be cut")
    first, count = item.get("frames") or (0, h["n"])
    if first < 0 or count < 1 or first + count > h["n"]:
        raise SetError(f"{src.name} has {h['n']} frames, not {first} to {first + count}")
    kind = np.dtype("<u2" if h["depth"] > 8 else "u1")
    size = h["w"] * h["h"] * kind.itemsize
    frames = np.memmap(src, kind, "r", _SER.size, (h["n"], h["h"], h["w"]))
    times = np.zeros(0, "<i8")
    if src.stat().st_size >= _SER.size + h["n"] * (size + 8):
        times = np.fromfile(src, "<i8", h["n"], offset=_SER.size + h["n"] * size)[first:first + count]
    start = int(times[0]) if times.size else h["utc"]
    to.parent.mkdir(parents=True, exist_ok=True)
    x, y, w, hh = item["crop"]
    with open(to, "wb") as f:
        f.write(_SER.pack(b"LUCAM-RECORDER", 0, h["colour"], h["little"], w, hh, h["depth"], count, b"",
                          item["camera"].encode("ascii")[:40], b"", start, start))
        for i in range(first, first + count):
            f.write(np.ascontiguousarray(cut(frames[i], (x, y, w, hh))).tobytes())
        f.write(times.tobytes())
    if item.get("settings"):
        to.with_name(to.stem + ".CameraSettings.txt").write_text(
            f"[{item['camera']}]\n" + "".join(f"{k}={v}\n" for k, v in item["settings"].items()), encoding="ascii", newline="\n")


# ------------------------------------------------------------------------------------ the set
def readme(recipe: dict) -> str:
    changes = ["cropped to the part around the target", "written as new files, with only the metadata that the tools read"]
    averaged = sorted({int(p.get("average", 1)) for p in recipe.get("photos", [])} - {1})
    if averaged:
        changes.insert(1, "made smaller, by averaging blocks of " + " or ".join(f"{n} x {n}" for n in averaged) + " pixels of the same colour")
    return (f"{recipe['title']}: sample photos for AstroProc\n\n{recipe['about']}\n\n"
            f"Photos by {recipe['credit']}, licensed under {recipe['licence']} ({recipe['licence_url']}).\n"
            f"Changes to the original photos: {'; '.join(changes)}.\n\n"
            f"If you share the photos or a picture made from them, name {recipe['credit']} and the licence, and say what you changed.\n\n"
            f"This folder is a small photo library: point AstroProc's {recipe['tool']} at it, or let the last step of the tour\n"
            f"do it. {GEAR} and {SITE} are the gear and the site that the photos were taken with"
            f"{'' if recipe.get('site') else ' (the site is left empty)'}.\n")


def make(recipe: dict, photos: Path, out: Path, workers: int = 2) -> Path:
    """The set's zip in `out`, made from the originals under `photos` (`workers` at a time) and checked."""
    out.mkdir(parents=True, exist_ok=True)
    rights = f"{recipe['credit']}, {recipe['licence']}"
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        top = Path(tmp)
        with cf.ThreadPoolExecutor(max(1, workers)) as pool:        # (reading and packing leave Python's lock)
            jobs = [pool.submit(photo, photos / name, top / item["to"].format(n=n), item, rights)
                    for item in recipe.get("photos", []) for n, name in enumerate(item["files"], start=1)]
            for j in jobs:
                j.result()
        for item in recipe.get("videos", []):
            video(photos / item["file"], top / item["to"], item)
        for name, data in ((GEAR, recipe["gear"]), (SITE, recipe.get("site") or EMPTY_SITE),
                           (STAMP, {k: recipe[k] for k in ("id", "title", "tool", "credit", "licence", "licence_url")})):
            (top / name).write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        (top / README).write_text(readme(recipe), encoding="utf-8", newline="\n")
        done = out / f"{recipe['id']}.zip"
        with zipfile.ZipFile(done, "w") as z:
            for f in sorted(p for p in top.rglob("*") if p.is_file()):
                info = zipfile.ZipInfo(f.relative_to(top).as_posix(), ZIP_DATE)
                info.compress_type = zipfile.ZIP_STORED if f.suffix == ".dng" else zipfile.ZIP_DEFLATED     # (a DNG is packed already)
                info.external_attr = 0o644 << 16
                with open(f, "rb") as src, z.open(info, "w", force_zip64=False) as dst:
                    while block := src.read(1 << 20):
                        dst.write(block)
    bad = check(done, site=bool(recipe.get("site")))
    if bad:
        done.unlink()
        raise SetError("the set isn't fit to publish, so it was deleted:\n  " + "\n  ".join(bad))
    return done


# ------------------------------------------------------------------------------------ nothing personal in it
# every tag that dng.py writes for a real photo, and nothing else: no GPS (34853), maker notes, serial number or owner
_TEXT_TAGS = {271: "camera", 272: "camera", 305: "software", 306: "time", 33432: "rights", 50708: "camera",
              36867: "time", 36868: "time", 37521: "fraction", 42036: "lens"}
_NUMBER_TAGS = {254, 256, 257, 258, 259, 262, 274, 277, 284, 322, 323, 324, 325, 33421, 33422, 34665, 50706, 50707, 50713, 50714,
                50717, 50721, 50728, 50778, 33434, 33437, 34855, 36864, 37386}
_TIME = re.compile(r"\d{4}:\d\d:\d\d \d\d:\d\d:\d\d")
_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8}
_PERSONAL = {"a path on a computer": re.compile(r"\b[A-Za-z]:[\\/]|/home/|/Users/|/mnt/"),
             "an e-mail address": re.compile(r"[\w.+-]+@[\w-]+\.\w"),
             "a serial number": re.compile(r"serial", re.IGNORECASE)}
_SETTINGS = re.compile(r"(\[[\w .()-]+\]|(Gain|Exposure)=[\w .()]+)")


def tiff_values(data: bytes) -> list[tuple[int, int, bytes]]:
    """(tag, type, value) of every entry in a little-endian TIFF's directories, the Exif one included."""
    if data[:4] != b"II*\0":
        raise SetError("not a DNG that this script wrote")
    out, todo, seen = [], [struct.unpack_from("<I", data, 4)[0]], set()
    while todo:
        at = todo.pop()
        if at in seen:
            continue
        seen.add(at)
        n = struct.unpack_from("<H", data, at)[0]
        for i in range(n):
            tag, typ, count = struct.unpack_from("<HHI", data, at + 2 + 12 * i)
            size = _SIZES.get(typ, 1) * count
            where = at + 10 + 12 * i if size <= 4 else struct.unpack_from("<I", data, at + 10 + 12 * i)[0]
            value = data[where:where + size]
            out.append((tag, typ, value))
            if tag in (330, 34665, 34853, 40965):               # another directory: sub-images, Exif, GPS, interoperability
                todo += struct.unpack(f"<{count}I", value)
        after = struct.unpack_from("<I", data, at + 2 + 12 * n)[0]
        todo += [after] if after else []
    return out


def check_dng(name: str, data: bytes, rights: str, cameras: set[str]) -> list[str]:
    try:
        entries = tiff_values(data)
    except (SetError, struct.error) as e:
        return [f"{name}: can't be read back ({e})"]
    bad, end = [], {}
    for tag, _typ, value in entries:
        if tag in (324, 325):
            end[tag] = struct.unpack("<I", value)[0]
        if tag in _NUMBER_TAGS:
            continue
        what, text = _TEXT_TAGS.get(tag), value.rstrip(b"\0").decode("latin-1")
        fine = {"camera": any(text == c or text == c.split()[0] or text.endswith(" " + c) for c in cameras), "time": bool(_TIME.fullmatch(text)),
                "software": text == "AstroProc sample data", "rights": text == rights, "fraction": text.isdigit(),
                "lens": bool(re.fullmatch(r"Sample \d+mm lens", text))}.get(what, False)
        if not fine:
            bad.append(f"{name}: tag {tag} ({text[:40]!r}) isn't one that a sample may have")
    if end.get(324, 0) + end.get(325, 0) != len(data):
        bad.append(f"{name}: there is something after the pixels")
    return bad


def check_ser(name: str, head: bytes, size: int, cameras: set[str]) -> list[str]:
    if len(head) < _SER.size or not head.startswith(b"LUCAM-RECORDER"):
        return [f"{name}: not a SER video"]
    _id, _lu, _colour, _little, w, h, depth, n, observer, instrument, telescope, local, utc = _SER.unpack(head[:_SER.size])
    bad = [f"{name}: the {what} is filled in ({v.decode('latin-1').strip()!r})"
           for what, v in (("observer", observer), ("telescope", telescope)) if v.strip(b"\0 ")]
    if instrument.rstrip(b"\0").decode("latin-1") not in cameras:
        bad.append(f"{name}: the camera {instrument.decode('latin-1').strip()!r} isn't in the set's gear")
    if local != utc:
        bad.append(f"{name}: its local time tells the time zone")
    frames = _SER.size + n * w * h * (2 if depth > 8 else 1)
    if size not in (frames, frames + 8 * n):
        bad.append(f"{name}: there is something after the frames")
    return bad


def check_text(name: str, text: str, site: bool) -> list[str]:
    bad = [f"{name}: {what}" for what, seen in _PERSONAL.items() if seen.search(text)]
    if name.endswith(".CameraSettings.txt"):
        bad += [f"{name}: the line {ln[:60]!r}" for ln in text.splitlines() if ln and not _SETTINGS.fullmatch(ln)]
    if name == SITE and not site and json.loads(text) != EMPTY_SITE:
        bad.append(f"{name}: names a place")
    return bad


def check(path: Path, site: bool = False) -> list[str]:
    """What keeps a set from being published: every file in it read back. [] when it is fit. `site`: this set may name
    the place that its photos were taken from."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        missing = [n for n in (README, STAMP, GEAR, SITE) if n not in names]
        if missing:
            return [f"{n} is missing" for n in missing]
        bad = ["the zip has a comment"] if z.comment else []
        stamp, gear = (json.loads(z.read(n)) for n in (STAMP, GEAR))
        rights = f"{stamp['credit']}, {stamp['licence']}"
        cameras = {str(m) for c in gear.get("cameras", []) for m in c.get("exif", [])}
        for i in z.infolist():
            p = PurePosixPath(i.filename)
            if p.is_absolute() or ".." in p.parts or "\\" in i.filename or i.date_time != ZIP_DATE or i.comment or i.extra:
                bad.append(f"{i.filename}: its entry in the zip has a date, a comment or a path that it shouldn't")
            if p.suffix == ".dng":
                bad += check_dng(i.filename, z.read(i), rights, cameras)
            elif p.suffix == ".ser":
                with z.open(i) as f:
                    bad += check_ser(i.filename, f.read(_SER.size), i.file_size, cameras)
            elif i.filename in (README, STAMP, GEAR, SITE) or p.name.endswith(".CameraSettings.txt"):
                bad += check_text(i.filename, z.read(i).decode("utf-8"), site)
            else:
                bad.append(f"{i.filename}: a kind of file that a set doesn't have")
    return bad


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="command", required=True)
    m = sub.add_parser("make", help="make a set's zip from the originals that a recipe names, and check it")
    m.add_argument("recipe", type=Path)
    m.add_argument("--photos", type=Path, required=True, help="the folder that the recipe's file names start from (only read)")
    m.add_argument("--out", type=Path, required=True, help="where the zip goes")
    m.add_argument("--workers", type=int, default=2, help="photos at a time (each needs about 1 GB of memory for 20 megapixels)")
    c = sub.add_parser("check", help="read every file of a set back, and say what is personal in it")
    c.add_argument("zips", type=Path, nargs="+")
    c.add_argument("--site", action="store_true", help="the set may name the place that its photos were taken from (an eclipse)")
    a = ap.parse_args(argv)
    if a.command == "check":
        bad = [f"{z.name}: {b}" for z in a.zips for b in check(z, a.site)]
        print("\n".join(bad) if bad else "nothing personal found")
        return 1 if bad else 0
    try:
        done = make(json.loads(a.recipe.read_text(encoding="utf-8")), a.photos, a.out, a.workers)
    except SetError as e:
        print(e)
        return 1
    import hashlib
    print(f"{done}\nsize {done.stat().st_size}\nsha256 {hashlib.sha256(done.read_bytes()).hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
