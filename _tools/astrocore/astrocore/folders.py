"""Walking a photo library's folders without going into the results.

AstroProc keeps a link named `Results` at the top of its folder that opens `<library>/_processed` (astrogui's
core/resultslink.py). With AstroProc inside the photo library, a search that follows it takes the results of earlier
runs for photos. os.walk doesn't go into symbolic links, but it does go into Windows' directory junctions, which is
what the link is there (#1189).

Links in general are left alone: a photo folder can be a junction to another drive.
"""
from __future__ import annotations

import os
import stat
from pathlib import Path

RESULTS_LINK = "Results"             # astrogui's core/resultslink.NAME, beside its _tools folder
TOOLS_FOLDER = "_tools"
_JUNCTION = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)


def is_link(p) -> bool:
    """A symbolic link, or a Windows directory junction. (Not every reparse point: a OneDrive folder is one too.)"""
    try:
        st = os.lstat(p)
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode) or getattr(st, "st_reparse_tag", 0) == _JUNCTION


def is_results_link(p) -> bool:
    """Whether a folder is a link to results: AstroProc's own (`Results`, beside `_tools`), wherever it leads, or
    any link to a folder whose name starts with "_" (_processed), which a search never goes into by its name."""
    p = Path(p)
    if not is_link(p):
        return False
    if p.name.lower() == RESULTS_LINK.lower() and (p.parent / TOOLS_FOLDER).is_dir():
        return True
    try:
        return os.path.basename(os.path.realpath(p)).startswith("_")
    except OSError:
        return False


def walk(top):
    """os.walk(top), from the top down, without the links to results. As there, folders taken out of the second
    list aren't gone into."""
    for dirpath, dirs, files in os.walk(top):
        dirs[:] = [d for d in dirs if not is_results_link(os.path.join(dirpath, d))]
        yield dirpath, dirs, files
