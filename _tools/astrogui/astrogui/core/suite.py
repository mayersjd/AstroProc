"""The suite's version: the one line of _tools/VERSION. Qt-free.

A release is one version of the whole suite, and the window (astrogui) is one part of it with a version of its
own. The number is read from the tools folder each time, not built into the program, so `git pull` changes it
without a rebuild. A tools folder without the file (older than it) falls back on the copy in the program."""
from __future__ import annotations

import re
from pathlib import Path

from .helpdocs import bundled_dir

FILE = "VERSION"
DEV = "+dev"            # after a release: that release plus later changes
_FORM = re.compile(r"\d+\.\d+\.\d+(\+dev)?")


def _read(path: Path) -> str:
    try:        # utf-8-sig: an editor on Windows may have added a byte-order mark
        v = path.read_text(encoding="utf-8-sig", errors="replace").strip()
    except OSError:
        return ""
    return v if _FORM.fullmatch(v) else ""


def version(tools_dir: Path | str | None) -> str:
    """The suite's version, such as 1.5.0 or 1.5.0+dev; "" when no file gives one."""
    for base in (tools_dir, bundled_dir()):
        v = _read(Path(base) / FILE) if base else ""
        if v:
            return v
    return ""


def name(tools_dir: Path | str | None) -> str:
    """"AstroProc 1.5.0", for the title bar and reports; "AstroProc" when the version isn't known."""
    return f"AstroProc {version(tools_dir)}".strip()


def is_dev(v: str) -> bool:
    return v.endswith(DEV)
