"""A run's stage gallery: one small picture after each stage, with a line on what the stage did (#239).

`astrocore.events.Reporter` keeps it as each stage ends, in the session's output folder:

    stages/01_inventory.jpg, stages/03_stack.jpg, ...       small copies (at most SIZE pixels a side)
    stages.json
        {"tool": "deepskyproc", "stages": [
            {"stage": "inventory", "text": "sorting and grading frames, planning calibration",
             "picture": "stages/01_inventory.jpg", "source": "contact_sheets/light.jpg", "written": "..."},
            {"stage": "calibrate", "text": "building master calibration frames", "picture": null, ...},
            ...]}

A stage's picture is the one it names as `stage_picture` in its `stage_done` outputs, else its `cover`,
else the first picture among its `images` (a `preview` first), else its light-frame contact sheet; a stage
with none still gets its line, with `picture` null. The stages are in the order they ran, and a stage
that runs again (--overwrite, a second try) replaces its entry. Each stage's picture is the "after" of
that stage and the "before" of the next stage that has one.

Paths are relative to the folder, with `/` between their parts. Writing needs Pillow for the small
copies (without it the picture is copied as it is); reading is stdlib only, so AstroProc can show the
gallery without the tools' packages. Writing never raises: a gallery must not fail a run.
"""
from __future__ import annotations

import datetime as dt
import json
import shutil
from pathlib import Path

from . import cover

FILE_NAME = "stages.json"
FOLDER = "stages"
SIZE = 480
SHEET_NAMES = ("light", "light_p1")


def picture_of(outputs: dict | None) -> str | None:
    """The picture that shows what a stage did, from its stage_done `outputs`, or None."""
    outputs = outputs or {}
    for key in ("stage_picture", "cover"):
        p = outputs.get(key)
        if isinstance(p, (str, Path)) and str(p).lower().endswith(cover.PICTURE_EXT):
            return str(p)
    for key, prefer in (("images", ("preview",)), ("contact_sheets", SHEET_NAMES)):
        items = outputs.get(key)
        if isinstance(items, (list, tuple)):
            p = cover.pick(items, prefer)
            if p:
                return p
    return None


def _small(src: Path, dest: Path) -> bool:
    """A copy of `src` at most SIZE pixels a side, as a JPEG at `dest`; a plain copy without Pillow."""
    try:
        from PIL import Image
    except ImportError:
        shutil.copyfile(src, dest)
        return True
    with Image.open(src) as im:
        im.thumbnail((SIZE, SIZE))
        im.convert("RGB").save(dest, "JPEG", quality=85)
    return True


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in name) or "stage"


def read(folder) -> dict | None:
    """The stages.json of the run in `folder` as written, or None (none, or unreadable)."""
    try:
        rec = json.loads((Path(folder) / FILE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return rec if isinstance(rec, dict) and isinstance(rec.get("stages"), list) else None


def record(folder, tool: str, stage: str | None, text: str | None, outputs: dict | None) -> Path | None:
    """Add (or replace) `stage` in the gallery of the run in `folder`: its line and a small copy of its
    picture. Returns the stages.json path, or None when nothing could be written."""
    try:
        folder = Path(folder)
        if not stage or not folder.is_dir():
            return None
        rec = read(folder) or {}
        stages = [s for s in rec.get("stages", []) if isinstance(s, dict)]
        at = next((i for i, s in enumerate(stages) if s.get("stage") == stage), None)
        number = (at if at is not None else len(stages)) + 1
        entry = {"stage": stage, "text": text or "", "picture": None, "source": None,
                 "written": dt.datetime.now().isoformat(timespec="seconds")}
        src = picture_of(outputs)
        src_path = Path(src) if src else None
        if src_path is not None and src_path.is_file():
            entry["source"] = cover._inside(folder, src_path) or src_path.name
            gallery = folder / FOLDER
            gallery.mkdir(exist_ok=True)
            dest = gallery / f"{number:02d}_{_safe(stage)}.jpg"
            try:
                _small(src_path, dest)
                entry["picture"] = f"{FOLDER}/{dest.name}"
            except (OSError, ValueError):
                entry["picture"] = None
        if at is not None:
            old = stages[at].get("picture")
            if old and old != entry["picture"]:
                (folder / old).unlink(missing_ok=True)
            stages[at] = entry
        else:
            stages.append(entry)
        out = {"tool": tool, "stages": stages}
        p = folder / FILE_NAME
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(out, indent=2), encoding="utf-8")
        tmp.replace(p)
        return p
    except (OSError, TypeError, ValueError):
        return None


def stages(folder) -> list[dict]:
    """The run's stages in order, each {"stage", "text", "picture" (a Path, or None), "before" (the
    picture of the last earlier stage that has one, or None)}; [] with no gallery. A picture that is
    gone, or would lie outside the folder, counts as none."""
    folder = Path(folder)
    rec = read(folder)
    if rec is None:
        return []
    out, last = [], None
    for s in rec["stages"]:
        if not isinstance(s, dict) or not isinstance(s.get("stage"), str):
            continue
        pic = None
        rel = s.get("picture")
        if isinstance(rel, str) and rel and not Path(rel).is_absolute() and ".." not in Path(rel).parts:
            p = folder.joinpath(*rel.split("/"))
            if p.is_file() and cover._inside(folder, p) is not None:
                pic = p
        text = s.get("text")
        out.append({"stage": s["stage"], "text": text if isinstance(text, str) else "", "picture": pic,
                    "before": last})
        if pic is not None:
            last = pic
    return out
