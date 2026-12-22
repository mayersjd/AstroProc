"""A folder dropped onto the window from the file manager (#27).

Dropping a folder is a quick way to say what to process: it becomes the Run tab's folder, ready for Run now or
Add to queue. Only one folder on this computer is taken; anything else is refused with one line saying why
and what to drop instead. Qt-free, so the checks can run without a window.
"""
from __future__ import annotations

from pathlib import Path


def folder_from_drop(paths: list[str]) -> tuple[str, str]:
    """(the folder, "") for a drop that is one folder, or ("", why not) for anything else. `paths` are the
    dropped items' local paths ("" for an item that isn't on this computer, such as a web link)."""
    if not paths:
        return "", "Nothing to use in that drop: drop a folder from your file manager."
    if len(paths) > 1:
        return "", f"{len(paths)} items were dropped: drop one folder at a time, since each run processes one folder."
    p = paths[0]
    if not p:
        return "", "That isn't a folder on this computer: drop a folder from your file manager."
    path = Path(p)
    if path.is_file():
        return "", (f"“{path.name}” is a file: drop the folder it is in, since a run processes a whole folder "
                    "(Choose… then picks what in it to process).")
    if not path.is_dir():
        return "", f"The dropped folder can't be found: {path}"
    return str(path), ""
