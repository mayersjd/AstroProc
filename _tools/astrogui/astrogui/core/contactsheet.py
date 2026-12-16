"""A frame on a contact sheet, on hover (#225). Qt-free.

The frame tools (deepskyproc, cometproc) write their contact sheets with a tiles.json beside them: where
each frame's thumbnail sits on its sheet and which file it is. The text shown for a thumbnail comes from
manifest.csv, beside the contact_sheets folder, read when the sheet is opened, so a class set by hand
shows as it now is.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

TILES_FILE = "tiles.json"
MANIFEST = "manifest.csv"


class Sheet:
    """The thumbnails of one contact sheet and the manifest rows of their frames."""

    def __init__(self, tiles: list[dict], rows: dict[str, dict]):
        self.tiles, self.rows = tiles, rows

    def tile_at(self, x: float, y: float) -> dict | None:
        for t in self.tiles:
            if t["x"] <= x < t["x"] + t["w"] and t["y"] <= y < t["y"] + t["h"]:
                return t
        return None

    def text_at(self, x: float, y: float) -> str | None:
        """What to show for the thumbnail under (x, y) on the sheet, or None between thumbnails."""
        t = self.tile_at(x, y)
        return None if t is None else frame_text(t, self.rows)


def load(sheet_path) -> Sheet | None:
    """The sheet's thumbnails, or None when it isn't a contact sheet with a tiles.json (an older run's, or
    another picture)."""
    p = Path(sheet_path)
    tiles_file = p.parent / TILES_FILE
    if not tiles_file.is_file():
        return None
    try:
        tiles = json.loads(tiles_file.read_text(encoding="utf-8")).get("sheets", {}).get(p.name)
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(tiles, list) or not tiles:
        return None
    try:
        tiles = [{**t, **{k: float(t[k]) for k in ("x", "y", "w", "h")}} for t in tiles if isinstance(t, dict)]
    except (KeyError, TypeError, ValueError):
        return None
    return Sheet(tiles, read_manifest(p.parent.parent / MANIFEST))


def read_manifest(path) -> dict[str, dict]:
    """manifest.csv's rows by path and by file name ({} when it can't be read)."""
    rows: dict[str, dict] = {}
    try:
        with open(path, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r.get("path"):
                    rows[r["path"]] = r
                    rows.setdefault("name:" + Path(r["path"]).name, r)
    except (OSError, ValueError, csv.Error):
        return {}
    return rows


def frame_text(tile: dict, rows: dict[str, dict]) -> str:
    """The frame's name and class, why it was rejected (the manifest's quality: one reason a line), whether
    its class was set by hand, and its notes."""
    r = rows.get(tile.get("path", "")) or rows.get("name:" + str(tile.get("name", ""))) or {}
    name = tile.get("name") or Path(tile.get("path", "")).name
    if not r:
        return f"{name}\nNot in manifest.csv"
    cls, auto = (r.get("cls") or "").strip(), (r.get("auto_class") or "").strip()
    lines = [f"{name}: {cls}" if cls else name]
    lines += _class_lines(cls, auto, _split_list(r.get("quality"), drop="ok"))
    lines += _split_list(r.get("notes"))
    return "\n".join(lines)


def _split_list(text, drop: str = "") -> list[str]:
    """A manifest field's "; "-separated entries, trimmed, without empty ones (or `drop`)."""
    return [q.strip() for q in (text or "").split("; ") if q.strip() and q.strip() != drop]


def _class_lines(cls: str, auto: str, reasons: list[str]) -> list[str]:
    """Why the frame was rejected or graded as poor, and whether its class was set by hand."""
    by_hand = f"set by hand (measured as {auto})" if auto and cls and auto != cls else ""
    if cls == "reject":
        return ["Rejected because:", *(f"• {q}" for q in reasons)] if reasons else [f"Rejected: {by_hand or 'by hand'}"]
    lines = []
    if reasons:
        lines += ["Graded as poor:", *(f"• {q}" for q in reasons)]
    if by_hand:
        lines.append(f"Class {by_hand}")
    return lines
