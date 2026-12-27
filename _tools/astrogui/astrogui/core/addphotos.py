"""Add photos: copy files from a camera card or a download folder into the photo library, in the folders the tools
look for (docs/LIBRARY.md), without guessing what they are (#479).

You say what the files are (the target, and lights, darks, flats, bias or dark flats); the helper works out the
night from each file's time, as the tools do (noon to noon), and copies:

    <library>/<target>/<night>/            the lights
    <library>/<target>/<night>/Darks/      darks; Flats/, Bias/ and Dark Flats/ the same way

The originals are never moved or changed. A file already there with the same name and the same content is
skipped; one with the same name and other content gets a new name (IMG_0001 (2).CR2), so nothing is
overwritten. Each copy is written under a temporary name and renamed when complete, so a copy that is
cancelled or fails leaves nothing half-written. No Qt here: the dialog is astrogui/ui/addphotos_dialog.py.
"""
from __future__ import annotations

import datetime as dt
import filecmp
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .resultslink import leads_to_results

# what the files are, and the subfolder of the night they go in ("" = the night's folder itself)
KINDS = {"lights": "", "darks": "Darks", "flats": "Flats", "bias": "Bias", "dark flats": "Dark Flats"}
PART = ".astroproc-copy"            # a copy in progress; renamed to the real name when complete
# characters Windows doesn't allow in a folder name, and names it reserves
_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def night_of(when: dt.datetime) -> dt.date:
    """The night a photo belongs to, as the tools count it: from noon to noon on the camera's clock, so a photo
    taken at 02:00 belongs to the evening before."""
    return (when - dt.timedelta(hours=12)).date()


def file_time(path: Path) -> dt.datetime:
    """When the file was made, as far as the file system knows: its modification time, which a camera sets and
    copying from a card keeps. The tools read the photo's own time later; this only names the night's folder."""
    return dt.datetime.fromtimestamp(Path(path).stat().st_mtime)


def target_problem(name: str) -> str:
    """Why a target name can't be a folder name, or ""."""
    name = name.strip()
    if not name:
        return "Type the target's name."
    if _BAD.search(name):
        return 'A folder name can\'t hold any of < > : " / \\ | ? *.'
    if name.rstrip(" .") != name or name.split(".")[0].upper() in _RESERVED:
        return "Windows doesn't allow that folder name."
    if name.startswith("_"):
        return "Folders starting with _ are AstroProc's own (_processed); choose another name."
    return ""


# the one-click setup's folders at the top of the AstroProc folder (#1275), which can be the photo library
SETUP_FOLDERS = ("windows", "macos", "linux")
_SETUP_FILE = re.compile(r"(setup|uninstall)(\.(bat|command|sh|cmd|ps1))?$", re.I)


def is_setup_folder(p: Path) -> bool:
    """Whether a folder is one of AstroProc's setup folders (Windows, macOS, Linux): one of those names, holding
    the setup or uninstall scripts and nothing else but hidden files. A photo folder that happens to have one of
    those names, even one a download's setup script was unpacked into, holds other things too, so it stays a
    target."""
    p = Path(p)
    if p.name.lower() not in SETUP_FOLDERS or not p.is_dir():
        return False
    try:
        names = [c.name for c in p.iterdir() if not c.name.startswith(".")]
    except OSError:
        return False
    return bool(names) and all(_SETUP_FILE.match(n) for n in names)


def existing_targets(library: Path) -> list[str]:
    """The folders at the top of the library, to offer as targets (AstroProc's own, the setup folders and hidden
    ones left out)."""
    try:
        return sorted((p.name for p in Path(library).iterdir()
                       if p.is_dir() and not p.name.startswith(("_", ".")) and p.name != "Cameras"
                       and not leads_to_results(p) and not is_setup_folder(p)), key=str.lower)
    except OSError:
        return []


@dataclass
class Copy:
    src: Path
    dest: Path
    size: int
    skip: bool = False              # the same file is already there


@dataclass
class Plan:
    copies: list[Copy] = field(default_factory=list)
    nights: dict[dt.date, int] = field(default_factory=dict)     # night -> files

    @property
    def to_copy(self) -> list[Copy]:
        return [c for c in self.copies if not c.skip]

    @property
    def bytes(self) -> int:
        return sum(c.size for c in self.to_copy)


def plan(files: list[Path], library: Path, target: str, kind: str, night: dt.date | None = None) -> Plan:
    """Where each file goes. `night` puts them all in one night's folder; None works it out per file."""
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}: {', '.join(KINDS)}")
    problem = target_problem(target)
    if problem:
        raise ValueError(problem)
    out = Plan()
    taken: set[str] = set()                                    # names this plan already gives out (_key)
    for src in sorted(Path(f) for f in files):
        n = night or night_of(file_time(src))
        folder = Path(library) / target.strip() / n.isoformat()
        if KINDS[kind]:
            folder = folder / KINDS[kind]
        dest, skip = _free_name(folder, src, taken)
        taken.add(_key(dest))
        out.copies.append(Copy(src, dest, src.stat().st_size, skip))
        out.nights[n] = out.nights.get(n, 0) + 1
    return out


def _key(path: Path, pathmod=os.path) -> str:
    """A path as the file system compares it: on Windows IMG_0001.CR2 and img_0001.cr2 are one file."""
    return pathmod.normcase(str(path))


def _free_name(folder: Path, src: Path, taken: set[str]) -> tuple[Path, bool]:
    """The destination for src in folder: its own name, unless another file has it. (path, True) when the
    same file is already there."""
    stem, suffix = src.stem, src.suffix
    for i in range(1, 10000):
        dest = folder / (src.name if i == 1 else f"{stem} ({i}){suffix}")
        if _key(dest) in taken:
            continue
        if not dest.exists():
            return dest, False
        if dest.is_file() and dest.stat().st_size == src.stat().st_size and filecmp.cmp(src, dest, shallow=False):
            return dest, True
    raise OSError(f"no free name for {src.name} in {folder}")


def space_problem(p: Plan, library: Path, margin: int = 512 * 1024 ** 2) -> str:
    """Why the copies won't fit on the library's drive (keeping half a gigabyte free), or ""."""
    try:
        free = shutil.disk_usage(Path(library)).free
    except OSError:
        return ""
    need = p.bytes
    if need + margin > free:
        return (f"The copies need {need / 1024 ** 3:.1f} GB, and the library's drive has "
                f"{free / 1024 ** 3:.1f} GB free.")
    return ""


def copy_plan(p: Plan, progress=None, cancelled=lambda: False) -> dict:
    """Copy what the plan says. progress(done_files, total_files, done_bytes) after each file; cancelled() is
    asked between files. Returns {"copied", "skipped", "failed": [(name, why)], "cancelled"}."""
    todo = p.to_copy
    res = {"copied": 0, "skipped": len(p.copies) - len(todo), "failed": [], "cancelled": False}
    done_bytes = 0
    for i, c in enumerate(todo):
        if cancelled():
            res["cancelled"] = True
            break
        part = c.dest.with_name(c.dest.name + PART)
        try:
            c.dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(c.src, part)                          # the time too: the tools may read it
            if c.dest.exists():                                # appeared meanwhile: never overwrite
                raise FileExistsError(f"{c.dest.name} appeared in the meantime")
            os.replace(part, c.dest)
            res["copied"] += 1
            done_bytes += c.size
        except OSError as e:
            res["failed"].append((c.src.name, str(e)))
            try:
                part.unlink(missing_ok=True)
            except OSError:
                pass
        if progress:
            progress(i + 1, len(todo), done_bytes)
    return res
