"""The frame browser (#202): a night's light frames in the order they were taken, with their grades and the reason
a frame was rejected, and an accept or reject by hand that the next run keeps. Qt-free.

The frame tools (deepskyproc, cometproc) write one row per frame to manifest.csv in the run folder. Its `cls`
column is the class the run uses and `auto_class` the one the tool measured; a row whose `cls` differs from
`auto_class` was set by hand, and every later stage, and a new run of the night, keeps it (astrocore's
inventory.load_overrides). Accepting or rejecting a frame here writes only that `cls` cell; the rest of the
file is written back as it was.

The pictures are the thumbnails on the run's contact sheets (contact_sheets/*.jpg, with tiles.json saying
where each frame's thumbnail is), so nothing has to read a raw file.
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
from dataclasses import dataclass
from pathlib import Path

from . import outputs

MANIFEST = "manifest.csv"
SHEETS = "contact_sheets"
TILES_FILE = "tiles.json"
LIGHTS = ("light", "reject")             # the frames a browser steps through: lights and graded-out lights


@dataclass
class Frame:
    path: str
    name: str
    timestamp: str
    cls: str                 # the class the run uses
    auto: str                # the class the tool measured
    group: str
    reasons: list[str]       # why it was graded as poor (empty when it is fine)
    score: float             # 0..1 within its group (1 = best), nan when not graded
    fwhm: float
    stars: float
    elong: float
    sky: float
    notes: str
    tile: tuple[str, float, float, float, float] | None = None   # (sheet file, x, y, w, h)

    @property
    def by_hand(self) -> bool:
        return bool(self.auto) and self.cls != self.auto

    @property
    def accepted(self) -> bool:
        return self.cls == "light"

    def grade(self) -> str:
        """The grade as a short text: "0.82 of 1" (its rank in its group), or "" when not graded."""
        return f"{self.score:.2f}" if math.isfinite(self.score) else ""

    def text(self) -> str:
        """What a frame is: its class, whether that was set by hand, why it was graded as poor, its numbers."""
        lines = [self._state_line()]
        if self.reasons:
            lines += ["Graded as poor:" if self.accepted else "Rejected because:", *(f"• {r}" for r in self.reasons)]
        nums = self._numbers()
        if nums:
            lines.append(", ".join(nums))
        if self.timestamp:
            lines.append(f"Taken {self.timestamp.replace('T', ' ')}" + (f", group {self.group}" if self.group else ""))
        lines += [n.strip() for n in self.notes.split("; ") if n.strip()]
        return "\n".join(lines)

    def _state_line(self) -> str:
        """"name: accepted" or "rejected", and whether that was set by hand against the tool."""
        state = "accepted" if self.accepted else "rejected"
        return f"{self.name}: {state}" + (f" by hand (the tool {'accepted' if self.auto == 'light' else 'rejected'} "
                                          f"it)" if self.by_hand else "")

    def _numbers(self) -> list[str]:
        """The frame's grade, star size, star count and elongation, each where it was measured."""
        nums = []
        if math.isfinite(self.score):
            nums.append(f"grade {self.score:.2f} (1 = the group's best)")
        if math.isfinite(self.fwhm) and self.fwhm > 0:
            nums.append(f"star size {self.fwhm:.1f} px")
        if math.isfinite(self.stars) and self.stars > 0:
            nums.append(f"{int(self.stars)} stars")
        if math.isfinite(self.elong) and self.elong > 0:
            nums.append(f"elongation {self.elong:.2f}")
        return nums


def _f(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return float("nan")


def manifest_of(folder) -> Path | None:
    """The manifest.csv of the run `folder` is, or is in: in its details folder, in it (a run from before AstroProc 2.0), or in a folder above it (a run's `stacks`
    folder shows its run's frames), or, for a folder above the runs, None."""
    p = Path(folder)
    for d in (p, *list(p.parents)[:4]):
        m = outputs.find(d, MANIFEST)
        if m.is_file():
            return m
    return None


def has_frames(folder) -> bool:
    """Whether the folder's run has lights to browse (a frame tool's run past its inventory)."""
    m = manifest_of(folder) if folder else None
    if m is None:
        return False
    try:
        with open(m, newline="", encoding="utf-8") as fh:
            r = csv.DictReader(fh)
            if not {"cls", "auto_class", "path"} <= set(r.fieldnames or []):
                return False
            return any((row.get("cls") or "").strip() in LIGHTS for row in r)
    except (OSError, ValueError, csv.Error):
        return False


def _tiles(run: Path) -> dict[str, tuple]:
    """Each frame's thumbnail on the contact sheets, by path and by file name."""
    out: dict[str, tuple] = {}
    try:
        sheets = json.loads((run / SHEETS / TILES_FILE).read_text(encoding="utf-8")).get("sheets", {})
    except (OSError, ValueError, AttributeError):
        return out
    for sheet, tiles in (sheets or {}).items():
        if not isinstance(tiles, list) or not (run / SHEETS / sheet).is_file():
            continue
        for t in tiles:
            try:
                tile = (str(run / SHEETS / sheet), float(t["x"]), float(t["y"]), float(t["w"]), float(t["h"]))
            except (KeyError, TypeError, ValueError):
                continue
            if t.get("path"):
                out.setdefault(str(t["path"]), tile)
            if t.get("name"):
                out.setdefault("name:" + str(t["name"]), tile)
    return out


def _text(r: dict, key: str) -> str:
    return (r.get(key) or "").strip()


def _frame(r: dict, cls: str, tiles: dict) -> Frame:
    """One light's manifest row as a Frame, with its tile if the stack measured one."""
    path = r["path"]
    name = Path(path.replace("\\", "/")).name
    reasons = [q.strip() for q in (r.get("quality") or "").split("; ") if q.strip() and q.strip() != "ok"]
    return Frame(path=path, name=name, timestamp=_text(r, "timestamp"), cls=cls,
                 auto=_text(r, "auto_class"), group=_text(r, "group"),
                 reasons=reasons, score=_f(r.get("score")), fwhm=_f(r.get("fwhm_px")),
                 stars=_f(r.get("stars")), elong=_f(r.get("elong")), sky=_f(r.get("sky")),
                 notes=_text(r, "notes"), tile=tiles.get(path) or tiles.get("name:" + name))


def load(manifest) -> list[Frame]:
    """The lights in the manifest, in the order they were taken (then by name)."""
    m = Path(manifest)
    tiles = _tiles(m.parent)
    frames = []
    with open(m, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            cls = (r.get("cls") or "").strip()
            if cls in LIGHTS and r.get("path"):
                frames.append(_frame(r, cls, tiles))
    frames.sort(key=lambda f: (f.timestamp or "~", f.name))
    return frames


def _apply_classes(rows: list[dict], changes: dict[str, str]) -> int:
    """set_classes's changes made in the rows: how many changed."""
    changed = 0
    for r in rows:
        want = changes.get(r.get("path", ""))
        if want is None:
            continue
        if want == "auto":
            want = (r.get("auto_class") or "").strip() or r.get("cls", "")
        if want not in LIGHTS:
            raise ValueError(f"a frame can only be accepted or rejected here, not set to {want}")
        if (r.get("cls") or "").strip() not in LIGHTS:
            continue                       # a dark or a flat is not a light to accept or reject
        if r.get("cls") != want:
            r["cls"] = want
            changed += 1
    return changed


def set_classes(manifest, changes: dict[str, str]) -> int:
    """Write classes into manifest.csv: {path: "light" | "reject" | "auto"} ("auto" puts back the class the tool
    measured). Only those `cls` cells change; the other rows and columns, their order and the line endings stay
    as they were. The file is replaced in one step, so a crash leaves the old one. Returns the rows changed."""
    m = Path(manifest)
    raw = m.read_bytes()
    text = raw.decode("utf-8-sig")
    bom = raw.startswith(b"\xef\xbb\xbf")
    newline = "\r\n" if "\r\n" in text else "\n"
    reader = csv.DictReader(io.StringIO(text, newline=""))
    fields = list(reader.fieldnames or [])
    if "cls" not in fields or "path" not in fields:
        raise ValueError(f"{m} has no cls or path column")
    rows = list(reader)
    changed = _apply_classes(rows, changes)
    if not changed:
        return 0
    buf = io.StringIO(newline="")
    w = csv.DictWriter(buf, fieldnames=fields, lineterminator=newline, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    tmp = m.with_name(m.name + ".tmp")
    tmp.write_bytes((b"\xef\xbb\xbf" if bom else b"") + buf.getvalue().encode("utf-8"))
    os.replace(tmp, m)
    return changed


def counts(frames: list[Frame]) -> tuple[int, int, int]:
    """(accepted, rejected, set by hand)."""
    return (sum(f.accepted for f in frames), sum(not f.accepted for f in frames), sum(f.by_hand for f in frames))
