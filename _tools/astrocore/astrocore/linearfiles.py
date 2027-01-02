"""The linear pictures that a run leaves for finishing by hand, as each tool's `info` lists them (`linear_files`, #1539).

A linear picture isn't stretched: its values are still in proportion to the light. The "untouched" one is the stack itself. On a
"prepared" one, some of the finish's steps have been done. AstroProc's Results tab (Finish it yourself…) and the READMEs' tables are made
from the entries.

Standard library only: `info` loads it.
"""
from __future__ import annotations

UNTOUCHED, PREPARED = "untouched", "prepared"


def entry(kind: str, of: str, files: tuple[str, ...], done: str, left: str, stage: str = "") -> dict:
    """One linear picture. of: what it shows. files: where it is in the run's folder, with * for a name that differs, one line for each file
    format. done, left: which steps have been done to it, and which haven't. stage: where a run that did only later stages finds it: session.json's
    `reused` has the folder under this name."""
    return {"kind": kind, "of": of, "files": list(files), "done": done, "left": left, **({"stage": stage} if stage else {})}


DISC = (entry(UNTOUCHED, "The stack", ("linear/stack_linear.tif",),
              "The best frames, calibrated, aligned and stacked. Brightness scaled to fit the file",
              "Sharpening, colour balance and the stretch"),)
