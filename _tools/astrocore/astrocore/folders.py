"""Walking a photo library's folders without going into the results.

AstroProc keeps a link named `Results` at the top of its folder that opens `<library>/_processed` (astrogui's
core/resultslink.py). With AstroProc inside the photo library, a search that follows it takes the results of earlier
runs for photos. os.walk doesn't go into symbolic links, but it does go into Windows' directory junctions, which is
what the link is there (#1189).

Links in general are left alone: a photo folder can be a junction to another drive.

A zip file counts as a folder with the same photos in it (zips, #1511).
"""
from __future__ import annotations

import os
import stat
from pathlib import Path

from . import zips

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
    """os.walk(top), from the top down, without the links to results, and into zip files: a zip is in the second list
    with the folders. As there, folders taken out of the second list aren't gone into."""
    if zips.split(top) is not None:
        yield from zips.walk(top)
        return
    for dirpath, dirs, files in os.walk(top):
        dirs[:] = [d for d in dirs if not is_results_link(os.path.join(dirpath, d))]
        packed = {f for f in files if f.lower().endswith(".zip")}
        if not packed:
            yield dirpath, dirs, files
            continue
        both = dirs + sorted(packed)
        yield dirpath, both, [f for f in files if f not in packed]
        # os.walk can't go into the zips, and what they hold belongs between the folders, in the order that `both` has now
        dirs[:] = [] if any(d in packed for d in both) else both
        for d in both if not dirs else ():
            p = os.path.join(dirpath, d)
            if d in packed:
                yield from zips.walk(p)
            elif not os.path.islink(p):
                yield from walk(p)
