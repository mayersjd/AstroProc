"""A run's linear pictures, for finishing by hand (#1539): the files that the tool's `info` lists (`linear_files`, astrocore.linearfiles),
found in the run, or in the earlier run whose stages it used. Qt-free."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from . import outputs

INFO = "session.json"
BEFORE = ("", "finished/", "hdr/", "ring/", "lunar/")     # where a run from before AstroProc 2.0 kept what is now in `linear`
HIDDEN = {*outputs.NAMES, "stacks", "hdr", "ring", "lunar"}      # folders that say nothing about what the picture is of
FORMATS = {".fits": "FITS", ".tif": "TIFF", ".xisf": "XISF"}


@dataclass(frozen=True)
class Picture:
    of: str                      # what it shows
    where: str                   # its folder inside the run, "" at the run's top
    files: tuple[Path, ...]      # the same picture, one file a format; the first is the one to take
    done: str                    # what has been done to it
    left: str                    # and what is left to do
    untouched: bool

    @property
    def title(self) -> str:
        """"All nights together, 550mm"."""
        return f"{self.of}, {self.where}" if self.where else self.of


def _info(folder: Path) -> dict:
    try:
        d = json.loads((Path(folder) / INFO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _parts(run_folder: Path) -> list[Path]:
    """The folders that hold a result with its session.json: the run's own, or one for each capture in a planet's night."""
    run_folder = Path(run_folder)
    if (run_folder / INFO).is_file():
        return [run_folder]
    return sorted(p.parent for p in run_folder.glob(f"*/{INFO}"))


def _matches(folder: Path, patterns: list[str]) -> dict[Path, list[Path]]:
    """{a picture's folder: its files, in the patterns' order}."""
    found: dict[Path, list[Path]] = {}
    for pattern in patterns:
        tries = [pattern] if "linear/" not in pattern else [pattern, *(pattern.replace("linear/", old) for old in BEFORE)]
        for f in next((hits for t in tries if (hits := sorted(folder.glob(t)))), []):
            if f.is_file():
                found.setdefault(f.parent, []).append(f)
    return found


def _earlier(info: dict, stage: str) -> Path | None:
    """The earlier run whose `stage` this one used, None when it did its own."""
    used = (info.get("reused") or {}).get(stage) if stage else None
    if not isinstance(used, str) or not used:
        return None
    p = Path(used)
    return outputs.result_of(p.parent) if p.name == stage else p                               # the stage's folder, or the run it is in


def _apart(found: dict[Path, list[Path]]) -> list[list[Path]]:
    """The files of each picture: a folder's files are one picture's formats, unless two share a format."""
    out = []
    for files in found.values():
        formats = [f.suffix.lower() for f in files]
        out += [[f] for f in files] if len(set(formats)) < len(formats) else [files]
    return out


def pictures(run_folder: Path, tools: dict) -> list[Picture]:
    """The run's linear pictures, in the order its tool lists them."""
    found = []
    for part in _parts(run_folder):
        info = _info(part)
        tool = tools.get(str(info.get("tool") or ""))
        for e in ((tool.info or {}).get("linear_files") or []) if tool else []:
            home = part
            hits = _matches(part, e["files"])
            if not hits and (before := _earlier(info, e.get("stage", ""))):
                home, hits = before, _matches(before, e["files"])
            for files in _apart(hits):
                inside = files[0].parent.relative_to(home).parts
                where = [part.name if part != Path(run_folder) else "", *(p for p in inside if p not in HIDDEN)]
                found.append(Picture(e["of"], " / ".join(w for w in where if w), tuple(files), e["done"], e["left"], e["kind"] == "untouched"))
    return found


def why_none(run_folder: Path, tools: dict) -> str:
    """Why the run has no linear picture to finish by hand, "" when it has one."""
    if pictures(run_folder, tools):
        return ""
    names = {str(_info(p).get("tool") or "") for p in _parts(run_folder)}
    if not any((t := tools.get(n)) and (t.info or {}).get("linear_files") for n in names):
        return "The tool that made this run leaves no linear picture."
    return "This run has no linear picture: it stopped before its stack, or the files were deleted or switched off in the settings."
