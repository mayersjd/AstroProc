#!/usr/bin/env python3
"""The list of a download's own files, `_tools/release.json`, written into it when a release is packed (#1280).

    python _tools/dev/release_files.py FOLDER --system windows

With it, AstroProc's update can tell the release's files from yours, which may sit in the same folder. FOLDER is the
unpacked download, complete and with its program; `release.yml` runs this just before it packs the file.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "astrogui"))
from astrogui.core import suite, updating as U


def write(folder: Path, system: str) -> dict:
    """Write the list, without the __pycache__ folders that trying the program left (deleted here); ValueError when the folder isn't a download, or holds a file that would be somebody's own."""
    program = folder / U.PROGRAMS[system]
    if not program.exists():
        raise ValueError(f"no {program.name} in {folder}")
    for cache in list(folder.rglob(U.CACHE)):
        shutil.rmtree(cache)
    listed = U.list_files(folder, suite.version(folder / "_tools"), system)
    text = json.dumps(listed, indent=0, sort_keys=True) + "\n"
    if U.read_manifest(text) is None:
        odd = [p for p in listed["files"] if U.is_yours(p) or not U.safe_path(p)]
        raise ValueError(f"the list can't be used: version {listed['version']!r}, odd paths {odd[:5]}")
    (folder / "_tools" / U.MANIFEST).write_text(text, encoding="utf-8", newline="\n")
    return listed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("folder", type=Path)
    ap.add_argument("--system", choices=sorted(U.PROGRAMS), required=True)
    a = ap.parse_args(argv)
    try:
        listed = write(a.folder, a.system)
    except (OSError, ValueError) as e:
        print(f"ERROR: {e}")
        return 1
    print(f"{U.MANIFEST}: AstroProc {listed['version']} for {listed['system']}, {len(listed['files'])} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
