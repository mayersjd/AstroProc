"""The picture diagnosis in the Results tab (#1249): the diagnosis.json files a run's finish wrote (astrocore.diagnose),
their findings in words, and the run from finish with the settings they name. Reading only; the run is a Job for the
Queue, which the window adds after asking."""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path

from . import outputs
from .jobs import Job

FILE = "diagnosis.json"
MAX_DEPTH = 3                     # <run>/<optics>/details/finish/diagnosis.json is the deepest


@dataclass
class Diagnosis:
    path: Path                    # the diagnosis.json
    picture: str                  # which picture: the look, and the optics folder when there are several
    findings: list = field(default_factory=list)
    changes: dict = field(default_factory=dict)      # {"finish": {key: value}}


def _changes(rep: dict) -> dict:
    """The settings the findings name, as astrocore.diagnose.changes does (the window doesn't import astrocore)."""
    out = {}
    for f in rep.get("findings") or []:
        if f.get("level") == "change" and str(f.get("setting", "")).startswith("finish."):
            out[f["setting"].split(".", 1)[1]] = f.get("to")
    return {"finish": out} if out else {}


def _files(folder: Path, depth: int = 0):
    try:
        entries = sorted(folder.iterdir())
    except OSError:
        return
    for p in entries:
        if p.is_file() and p.name == FILE:
            yield p
        elif p.is_dir() and depth < MAX_DEPTH and not p.name.startswith((".", "_")):
            yield from _files(p, depth + 1)


def _part(d: Path, run: Path) -> str:
    """The optics folder whose picture it is, "" for the run's own."""
    top = outputs.result_of(d.parent if d.name == "finish" else d)
    return top.name if top != run and top != d else ""


def find(folder: Path) -> list[Diagnosis]:
    """Every picture diagnosis under folder (a run, or one of its folders), in folder order. A file that can't be
    read is left out."""
    out = []
    folder = Path(folder)
    for p in _files(folder):
        try:
            rep = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(rep, dict) or rep.get("kind") != "picture":
            continue
        where = _part(p.parent, folder)
        look = str(rep.get("look") or "picture")
        out.append(Diagnosis(p, f"{where}, {look}" if where else look, list(rep.get("findings") or []),
                             _changes(rep)))
    return out


def all_changes(found: list[Diagnosis]) -> dict:
    """The settings every diagnosis names, together; a setting two pictures want set differently is left out (one
    run from finish makes every picture of the run), with its name in "_differ"."""
    merged: dict = {}
    differ: set = set()
    for d in found:
        for k, v in (d.changes.get("finish") or {}).items():
            if k in merged and merged[k] != v:
                differ.add(k)
            merged.setdefault(k, v)
    for k in differ:
        merged.pop(k, None)
    out = {"finish": merged} if merged else {}
    if differ:
        out["_differ"] = sorted(differ)
    return out


def change_lines(changes: dict) -> list[str]:
    return [f"finish.{k}: {v}" for k, v in (changes.get("finish") or {}).items()]


def finding_text(f: dict) -> str:
    text = str(f.get("message") or "")
    if f.get("level") == "change" and f.get("setting"):
        text += f" Change {f['setting']} from {f.get('now')} to {f.get('to')}."
    return text


def source_of(run_folder: Path) -> str:
    """The photo folder the run was made from (session.json's source), "" when it doesn't say."""
    try:
        info = json.loads((Path(run_folder) / "session.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return str(info.get("source") or "") if isinstance(info, dict) else ""


def rerun_job(tool: str, root: str, base_config: dict | None, changes: dict, profile: str = "") -> Job:
    """A run of tool on root from finish, with base_config (the settings the Run tab would use) and the changes."""
    cfg = copy.deepcopy(base_config) if base_config else {}
    cfg.setdefault("finish", {})
    cfg["finish"] = {**cfg["finish"], **(changes.get("finish") or {})}
    n = len(changes.get("finish") or {})
    return Job(tool=tool, command="run", root=root, start_stage="finish", config=cfg,
               profile=(profile + " + " if profile else "") + "the picture check's changes",
               title=f"{tool}: finish again with {n} setting{'s' if n != 1 else ''} the picture check names")
