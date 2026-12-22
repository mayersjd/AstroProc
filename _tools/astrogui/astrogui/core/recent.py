"""Recent and favourite folders, and recent planner targets (#30).

Picking the same folder or target again should be one click. These lists are kept in AstroProc's own
settings (settings.json), newest first: the folders that runs were started or queued on, the folders marked
as favourites, and the targets the Planner planned. Qt-free, so the checks can run without a window.
"""
from __future__ import annotations

import os
from pathlib import Path

KEEP = 10                     # recent entries kept; favourites are kept until removed

RECENT_FOLDERS = "recent_folders"
FAVOURITE_FOLDERS = "favourite_folders"
RECENT_TARGETS = "recent_targets"


def folder_key(path: str) -> str:
    """Two spellings of one folder compare equal (a trailing slash; letter case on Windows)."""
    return os.path.normcase(os.path.normpath(path)) if path else ""


def target_key(name: str) -> str:
    """Two spellings of one target compare equal ("m 42" and "M 42 ")."""
    return " ".join(name.split()).casefold()


def remember(items: list[str], item: str, key=folder_key, keep: int = KEEP) -> list[str]:
    """`items` with `item` first, any other spelling of it taken out, and no more than `keep` (0: all)."""
    item = item.strip()
    if not item:
        return list(items)
    k = key(item)
    out = [item] + [i for i in items if key(i) != k]
    return out[:keep] if keep else out


def forget(items: list[str], item: str, key=folder_key) -> list[str]:
    """`items` without `item` (in any spelling)."""
    k = key(item.strip())
    return [i for i in items if key(i) != k]


def has(items: list[str], item: str, key=folder_key) -> bool:
    k = key(item.strip())
    return bool(k) and any(key(i) == k for i in items)


def existing(items: list[str]) -> list[str]:
    """The folders of `items` that are still there (a removed card reader's or deleted folder is left out of
    the menu, not off the list, so it comes back when the drive does)."""
    return [i for i in items if Path(i).is_dir()]
