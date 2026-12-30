"""Real sample photos (#1540): the small sets that **Try the sample** offers, their download and their folder. No Qt.

`_tools/sample_data/real_samples.json` lists the published sets. Each is a zip file of a GitHub release: a photo library
of one target, with the gear (and for an eclipse the site) that it was taken with. dev/real_samples.py makes and checks
them. A set is downloaded once, when it is asked for, with the same checks as an update (core/releaseupdate.py): from
this repository's releases only, and its size and SHA-256 have to be the ones in the list.

A set is unpacked beside AstroProc's settings, in a folder named by its checksum. The name says nothing of the target on
purpose: the tools take a folder called Jupiter or eclipse on the way to the photos for the target's own folder.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, fields
from pathlib import Path

from . import releaseupdate as R
from .runs import REAL_STAMP
from .updating import safe_path

LIST = Path("sample_data") / "real_samples.json"        # in the tools folder
FROM = re.compile(re.escape(R.FROM) + r"sample-photos-\d+/[\w.-]+\.zip")
GEAR, SITE = "sample_gear.json", "sample_site.json"


@dataclass(frozen=True)
class RealSet:
    id: str
    title: str
    tool: str
    about: str
    url: str
    size: int               # of the zip, bytes
    sha256: str
    unpacked: int           # of the photos, bytes
    results: int            # about how much a run writes, bytes
    minutes: float          # about how long a run takes
    credit: str
    licence: str
    licence_url: str

    @property
    def folder(self) -> str:
        return f"real-{self.sha256[:8]}"


def read_sets(tools_dir: Path) -> list[RealSet]:
    """The published sets, [] without a list. An entry that isn't right is left out: the rest still work."""
    try:
        entries = json.loads((Path(tools_dir) / LIST).read_text(encoding="utf-8"))["sets"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    out = []
    for e in entries if isinstance(entries, list) else []:
        try:
            s = RealSet(**{f.name: e[f.name] for f in fields(RealSet)})
        except (KeyError, TypeError):
            continue
        numbers = (s.size, s.unpacked, s.results, s.minutes)
        if (all(isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 for v in numbers)
                and FROM.fullmatch(str(s.url)) and re.fullmatch(r"[0-9a-f]{64}", str(s.sha256))):
            out.append(s)
    return out


def offered(tools_dir: Path, tools: dict) -> list[RealSet]:
    """The sets whose tool is set up here."""
    return [s for s in read_sets(tools_dir) if getattr(tools.get(s.tool), "ok", False)]


def library(base: Path, s: RealSet) -> Path:
    """Where the set's photos are, or go: `base` is AstroProc's own folder for samples."""
    return Path(base) / s.folder


def have(base: Path, s: RealSet) -> bool:
    """Whether the set was downloaded before. The folder gets its name last, so one that is there is whole."""
    lib = library(base, s)
    return all((lib / n).is_file() for n in (REAL_STAMP, GEAR, SITE))


def env(lib: Path) -> dict:
    """The run reads the set's own gear and site, never the user's."""
    return {"ASTRO_GEAR": str(Path(lib) / GEAR), "ASTRO_SITE": str(Path(lib) / SITE)}


def room_problem(base: Path, s: RealSet, free: int | None = None) -> str:
    """Why the disk can't take the set and a run on it, or ""."""
    need = s.results + (0 if have(base, s) else s.size + s.unpacked)
    try:
        Path(base).mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(base).free if free is None else free
    except OSError as e:
        return f"{base} can't be used: {e.strerror or e}."
    if free < need:
        return f"It needs about {need / 1e6:.0f} MB of free space in {base}; there are {free / 1e6:.0f} MB."
    return ""


def get(s: RealSet, base: Path, progress: Callable[[int, int], None] | None = None,
        stopped: Callable[[], bool] = lambda: False, opener=None) -> Path:
    """The set's library, downloaded and unpacked when it isn't there yet. R.UpdateError (R.Stopped for Cancel) says why
    it can't be had; nothing of it is left behind then."""
    lib = library(base, s)
    if have(base, s):
        return lib
    why = room_problem(base, s)
    if why:
        raise R.UpdateError(why)
    archive, new = Path(base) / f"{s.id}.zip", lib.with_name(lib.name + ".new")
    try:
        R.fetch(R.Asset("", archive.name, s.url, s.size, s.sha256), archive, progress, stopped, opener)
        shutil.rmtree(new, ignore_errors=True)
        with zipfile.ZipFile(archive) as z:
            files = z.infolist()
            if not all(safe_path(i.filename) for i in files) or sum(i.file_size for i in files) > 1.1 * s.unpacked:
                raise R.UpdateError("The download isn't laid out as a sample set is.")
            for i in files:
                if stopped():
                    raise R.Stopped("Stopped. Nothing was kept.")
                z.extract(i, new)
        if not all((new / n).is_file() for n in (REAL_STAMP, GEAR, SITE)):
            raise R.UpdateError("The download isn't laid out as a sample set is.")
        if lib.exists():                                # a folder that somebody took files out of: its results stay
            if (lib / "_processed").exists():
                os.replace(lib / "_processed", new / "_processed")
            shutil.rmtree(lib, ignore_errors=True)
        os.replace(new, lib)
        return lib
    except (OSError, ValueError, zipfile.BadZipFile) as e:
        raise R.UpdateError(f"The photos can't be unpacked: {getattr(e, 'strerror', None) or e}.") from e
    finally:
        archive.unlink(missing_ok=True)
        shutil.rmtree(new, ignore_errors=True)
