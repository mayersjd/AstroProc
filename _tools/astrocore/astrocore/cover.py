"""A run's cover picture: the one picture a tool names as what its run made (#212).

A tool names it in a stage's `stage_done` outputs as `cover` (a path); `astrocore.events.Reporter`
then keeps it in the session's output folder as `cover.json`, so a gallery or catalogue can show it
after the run, when the events are gone:

    {"tool": "deepskyproc", "stage": "finish", "picture": "M31_<optics>/natural.jpg", "written": "..."}

`picture` is relative to the folder, with `/` between its parts. A later stage that names a cover
replaces it. Stdlib only, so AstroProc can read it without the tools' packages.
"""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path

from . import layout

FILE_NAME = "cover.json"
PICTURE_EXT = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp")


def pick(images, prefer=()) -> str | None:
    """The cover among a stage's `images`: the first whose name (without its extension) is the first
    of `prefer` that any has, else the first JPEG or PNG-like picture, else None (only TIFF, FITS or
    nothing: no cover)."""
    pics = [str(p) for p in images or () if str(p).lower().endswith(PICTURE_EXT)]
    for name in prefer:
        for p in pics:
            if os.path.splitext(os.path.basename(p))[0] == name:
                return p
    return pics[0] if pics else None


def _inside(folder: Path, picture: Path) -> str | None:
    try:
        rel = picture.resolve().relative_to(folder.resolve())
    except (OSError, ValueError):
        return None
    return rel.as_posix()


def write(folder, picture, tool: str, stage: str | None = None) -> Path | None:
    """Keep `picture` as the cover of the run in `folder`. Nothing is written (None) when the picture
    isn't a file inside the folder, since the record must still hold when the library moves."""
    folder, picture = Path(folder), Path(picture)
    if not folder.is_dir() or not picture.is_file():
        return None
    rel = _inside(folder, picture)
    if rel is None:
        return None
    rec = {"tool": tool, "stage": stage, "picture": rel,
           "written": dt.datetime.now().isoformat(timespec="seconds")}
    p = layout.to(folder, FILE_NAME)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    tmp.replace(p)
    return p


def read(folder) -> Path | None:
    """The cover picture a tool named for the run in `folder`, or None: no cover.json, an unreadable
    one, or a picture that is gone or would lie outside the folder."""
    folder = Path(folder)
    try:
        rec = json.loads(layout.at(folder, FILE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    rel = rec.get("picture") if isinstance(rec, dict) else None
    if not isinstance(rel, str) or not rel or Path(rel).is_absolute() or ".." in Path(rel).parts:
        return None
    p = folder.joinpath(*rel.split("/"))
    return p if p.is_file() and _inside(folder, p) is not None else None
