"""Runs under `_processed`: the latest ones across every tool, and what one run produced. Qt-free.

Every run of every tool is a folder named `<base>_processed-<YYYYMMDD-HHMM>[-n]_v<version>`
(`astro-pipeline-interface.md`, *Output*); a same-minute collision adds `-n`. Folders from before
runs were stamped (plain names) are not runs here: they carry no time to sort by. Never raises on
odd folders.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import outputs

RUN_RE = re.compile(r"^(?P<base>.+?)_processed-(?P<stamp>\d{8}-\d{4})(?:-(?P<n>\d+))?_v(?P<version>[\w.+-]+)$")
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"}
MAX_DEPTH = 4                      # `_processed/<Object>/<date>/<run>` is 3 deep; combined runs one more
MAX_FILES = 20000                  # a summary of a huge run stops counting here (and says so)
STAGE_TIMES = "stage_times.json"  # how long each stage took, written by the tools (astrocore.events)
NOTE_FILE = "note.txt"             # your note on a run (#219), written by AstroProc's Results tab only
STAR_FILE = "starred.txt"          # a run you starred as a keeper (#220), written by the Results tab only
OWN_FILES = {NOTE_FILE, STAR_FILE}  # yours, not something the run produced
COVER_FILE = "cover.json"          # the picture a tool named as its run's cover (#212; astrocore.cover)
STAGES_FILE = "stages.json"        # a picture and a line for each stage of a run (#239; astrocore.stagegallery)


@dataclass
class Run:
    path: Path
    obj: str                       # the imaging object folder (`Jupiter`, `Solar Eclipse`, ...)
    base: str                      # what the run is named after (a date, a capture, `combined`)
    when: datetime
    version: str
    n: int = 1                      # 2, 3 ... for a second run in the same minute

    @property
    def label(self) -> str:
        what = self.base if self.base and self.base != self.obj else ""
        again = f" (run {self.n})" if self.n > 1 else ""
        return f"{self.obj}  ·  {what + '  ·  ' if what else ''}{self.when:%Y-%m-%d %H:%M}{again}  ·  v{self.version}"

    @property
    def short_label(self) -> str:
        """Two short lines for the Latest runs list: what, then when and the version."""
        what = self.base if self.base and self.base != self.obj else ""
        again = f" (run {self.n})" if self.n > 1 else ""
        return (f"{self.obj}" + (f" · {what}" if what else "")
                + f"\n{self.when:%Y-%m-%d %H:%M}{again} · v{self.version}")


@dataclass
class Summary:
    run: Run | None = None
    pictures: int = 0
    finished: int = 0              # pictures in a `finished` folder
    files: dict[str, int] = field(default_factory=dict)       # other files by extension (without the dot)
    size: int = 0                  # bytes, everything counted
    newest: datetime | None = None # the last file written
    truncated: bool = False
    gear_warnings: int = 0
    stage_times: list[tuple[str, float]] = field(default_factory=list)   # (stage, seconds), in order
    note: str = ""                 # the run's note (note.txt), "" when it has none
    synthetic_flats: list[str] = field(default_factory=list)   # light groups calibrated with a synthetic flat
    detail: str = ""                                            # planetproc: how fine a detail can be trusted (#1292)
    sample: Sample | None = None   # a run on the sample library, or on a set of real sample photos

    @property
    def other_files(self) -> int:
        return sum(self.files.values())


SAMPLE_STAMP = ".sample.json"          # in the sample library's folder (sample_data/make_sample_data.py)
SAMPLE_MARK = "Synthetic sample"       # the mark on its runs, and what it means:
SAMPLE_NOTE = "Synthetic sample: made by a script, not real photos"
REAL_STAMP = ".real-sample.json"       # in a set of real sample photos (dev/real_samples.py): whose they are


@dataclass(frozen=True)
class Sample:
    """What to say of a run on sample photos: its mark in the lists, and the line that explains it. Real ones (#1540)
    are somebody's work under a licence, so the line names both."""
    mark: str
    note: str
    real: bool = False


SYNTHETIC = Sample(SAMPLE_MARK, SAMPLE_NOTE)


def sample_of(folder: Path) -> Sample | None:
    """The sample that this folder (a library, its _processed, or anything in it) belongs to, or None."""
    if is_sample(folder):
        return SYNTHETIC
    try:
        d = json.loads((_library_of(folder) / REAL_STAMP).read_text(encoding="utf-8"))
        return Sample("Sample photos", f"Sample photos by {d['credit']}, {d['licence']}; cropped", real=True)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def is_sample(folder: Path) -> bool:
    """Is this folder in the sample library, whose photos a script makes (#1282)? Told by the file that script
    leaves beside `_processed`, never by a folder's name: a real folder can be called Jupiter too."""
    return (_library_of(folder) / SAMPLE_STAMP).is_file()


def _library_of(folder: Path) -> Path:
    """The library whose _processed this folder is or is in, else the folder itself."""
    folder = Path(folder)
    return next((p.parent for p in (folder, *folder.parents) if p.name == "_processed"), folder)


def parse_run(path: Path, processed: Path | None = None) -> Run | None:
    m = RUN_RE.match(path.name)
    if not m:
        return None
    try:
        when = datetime.strptime(m["stamp"], "%Y%m%d-%H%M")
    except ValueError:
        return None
    obj = ""
    if processed is not None:
        try:
            rel = path.relative_to(processed).parts
            obj = rel[0] if len(rel) > 1 else ""
        except ValueError:
            pass
    base = m["base"]
    return Run(path=path, obj=obj or base, base=base, when=when, version=m["version"], n=int(m["n"] or 1))


def find_runs(processed: Path, limit: int | None = 30) -> list[Run]:
    """The newest runs under `processed`, newest first (at most `limit`; every run with None)."""
    runs: list[Run] = []

    def walk(d: Path, depth: int) -> None:
        try:
            entries = sorted(os.scandir(d), key=lambda e: e.name)
        except OSError:
            return
        for e in entries:
            try:
                if not e.is_dir(follow_symlinks=False) or e.name.startswith((".", "_tmp")):
                    continue
            except OSError:
                continue
            p = Path(e.path)
            run = parse_run(p, processed)
            if run:
                runs.append(run)             # a run's own subfolders are not runs
            elif depth < MAX_DEPTH:
                walk(p, depth + 1)

    if processed.is_dir():
        walk(processed, 1)
    runs.sort(key=lambda r: (r.when, r.n, str(r.path)), reverse=True)
    return runs if limit is None else runs[:limit]


def starred_runs(processed: Path) -> list[Run]:
    """Every run under `processed` you starred, however old, newest first (#220)."""
    return [r for r in find_runs(processed, None) if is_starred(r.path)]


def is_starred(run_folder: Path) -> bool:
    """Is the run starred (its starred.txt there)?"""
    return (Path(run_folder) / STAR_FILE).is_file()


def set_starred(run_folder: Path, on: bool) -> Path:
    """Star a run (a keeper) or take its star off. The star is a file of its own in the run's folder, like the
    note, so it stays with the run when the folder is copied or moved. Raises OSError."""
    path = Path(run_folder) / STAR_FILE
    if not on:
        path.unlink(missing_ok=True)
        return path
    if not path.is_file():
        path.write_text(f"Starred in AstroProc's Results tab on {datetime.now():%Y-%m-%d %H:%M}.\n", encoding="utf-8")
    return path


def run_of(folder: Path, processed: Path | None = None) -> Run | None:
    """The run `folder` is, or is inside of (a run's `finished` folder shows its run)."""
    for p in (folder, *folder.parents):
        run = parse_run(p, processed)
        if run:
            return run
        if processed is not None and p == processed:
            break
    return None


def _count_file(s: Summary, name: str, size: int, in_finished: bool) -> None:
    """One file into the summary: its size, and a picture (one in a `finished` folder too) or a file by its
    extension."""
    s.size += size
    ext = os.path.splitext(name)[1].lower()
    if ext in IMAGE_EXT:
        s.pictures += 1
        if in_finished:
            s.finished += 1
    elif ext:
        s.files[ext[1:]] = s.files.get(ext[1:], 0) + 1


def _walk(s: Summary, d: Path, depth: int, in_finished: bool, tally: list) -> None:
    """Count the files under `d` into the summary; `tally` is [files seen, newest modification time]. Stops
    (truncated) at MAX_FILES; hidden folders and those deeper than MAX_DEPTH are left out."""
    try:
        entries = list(os.scandir(d))
    except OSError:
        return
    for e in entries:
        if tally[0] >= MAX_FILES:
            s.truncated = True
            return
        try:
            if e.is_dir(follow_symlinks=False):
                if depth < MAX_DEPTH and not e.name.startswith("."):
                    _walk(s, Path(e.path), depth + 1, in_finished or e.name.lower() == "finished", tally)
                continue
            if e.name in OWN_FILES:          # your note and star, not something the run produced
                continue
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue
        tally[0] += 1
        tally[1] = max(tally[1], st.st_mtime)
        _count_file(s, e.name, st.st_size, in_finished)


def _run_details(s: Summary, folder: Path, processed: Path | None) -> None:
    """The run's stage times and note, and the gear warnings for the folder."""
    if s.run is not None:
        s.stage_times = stage_times(s.run.path)
        s.note = read_note(s.run.path)
        s.synthetic_flats = synthetic_flats(s.run.path)
        s.detail = reliable_detail(s.run.path)
    try:
        from . import gearinfo
        info = gearinfo.find(folder, processed)
        s.gear_warnings = info.warnings if info else 0
    except Exception:        # noqa: BLE001 - an odd record must never break the summary
        pass


def synthetic_flats(run: Path) -> list[str]:
    """The light groups this run calibrated with a synthetic flat (calibrate.synthetic_flat: approximate), from
    its calibration/calibration.json; [] when there is none or it can't be read."""
    try:
        groups = json.loads(outputs.find(run, "calibration/calibration.json").read_text(encoding="utf-8"))["groups"]
        return sorted(g for g, i in groups.items() if ((i or {}).get("synthetic_flat") or {}).get("used"))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def reliable_detail(run: Path) -> str:
    """planetproc's sentence on the finest detail to trust in a capture's result (report.json's detail); "" when
    the run has none (another tool, or an earlier version)."""
    try:
        return str(json.loads(outputs.find(run, "report.json").read_text(encoding="utf-8"))["detail"]["text"])
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def summarize(folder: Path, processed: Path | None = None) -> Summary:
    """What is in `folder` (a run, or any folder inside one): counts, size, newest file."""
    s = Summary(run=run_of(folder, processed), sample=sample_of(folder))
    tally = [0, 0.0]
    if folder.is_dir():
        _walk(s, folder, 0, folder.name.lower() == "finished", tally)
    if tally[1]:
        s.newest = datetime.fromtimestamp(tally[1])
    _run_details(s, folder, processed)
    return s


_UNREADABLE = object()          # a cover file that is there but can't be read


def _cover_record(p: Path):
    """The cover file of the run in folder p, as read; None when there is none, _UNREADABLE when it can't be read."""
    try:
        return json.loads(outputs.find(p, COVER_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return _UNREADABLE


def _cover_picture(p: Path, rec) -> Path | None:
    """The picture a cover file in folder p names, when it is a plain path inside p and is there."""
    rel = rec.get("picture") if isinstance(rec, dict) else None
    if not isinstance(rel, str) or not rel or Path(rel).is_absolute() or ".." in rel.split("/"):
        return None
    pic = p.joinpath(*rel.split("/"))
    return pic if pic.is_file() else None


def cover_of(folder: Path, processed: Path | None = None) -> Path | None:
    """The cover picture a tool named for the run `folder` is, or is inside of (its cover.json, written by
    the tools: astro-pipeline-interface.md), or None: none named, or a picture that is gone. The picture
    must lie in the folder that names it."""
    folder = Path(folder)
    for p in (folder, *folder.parents)[:MAX_DEPTH + 1]:
        if p.name in outputs.NAMES:
            continue                # its cover.json is the run's, and names the picture from there
        rec = _cover_record(p)
        if rec is _UNREADABLE:
            return None
        if rec is not None:
            return _cover_picture(p, rec)
        if (processed is not None and p == Path(processed)) or parse_run(p, processed):
            break                   # a run's folder ends the search: a cover above it is not its own
    return None


@dataclass
class Stage:
    """One stage of a run in its stage gallery: what it did and the picture after it. `before` is the picture
    of the last earlier stage that has one."""
    number: int
    stage: str
    text: str
    picture: Path | None
    before: Path | None

    @property
    def caption(self) -> str:
        return f"{self.number}. {self.stage}" + (f": {self.text}" if self.text else "")


def _stage_items(folder: Path):
    """The stages.json's list of stages and the folder's resolved path; None when there is no list."""
    try:
        rec = json.loads(outputs.find(folder, STAGES_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    items = rec.get("stages") if isinstance(rec, dict) else None
    if not isinstance(items, list):
        return None
    try:
        return items, folder.resolve()
    except OSError:
        return None


def _stage_picture(folder: Path, top: Path, rel) -> Path | None:
    """A stage's picture: `rel` inside the folder, a file that is there; None otherwise."""
    if not (isinstance(rel, str) and rel and not Path(rel).is_absolute() and ".." not in rel.split("/")):
        return None
    p = folder.joinpath(*rel.split("/"))
    try:
        if p.is_file() and p.resolve().is_relative_to(top):
            return p
    except OSError:
        pass
    return None


def stages_of(run_folder: Path) -> list[Stage]:
    """The stages of the run in `run_folder`, in the order they ran, from its stages.json (written by the tools:
    astro-pipeline-interface.md); [] when it has none. A picture that is gone, or would lie outside the folder,
    counts as none."""
    folder = Path(run_folder)
    found = _stage_items(folder)
    if found is None:
        return []
    items, top = found
    out: list[Stage] = []
    last: Path | None = None
    for s in items:
        if not isinstance(s, dict) or not isinstance(s.get("stage"), str) or not s["stage"]:
            continue
        pic = _stage_picture(folder, top, s.get("picture"))
        text = s.get("text") if isinstance(s.get("text"), str) else ""
        out.append(Stage(len(out) + 1, s["stage"], text, pic, last))
        if pic is not None:
            last = pic
    return out


def read_note(run_folder: Path) -> str:
    """The note on a run (its note.txt), "" when it has none."""
    try:
        return (Path(run_folder) / NOTE_FILE).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""


def write_note(run_folder: Path, text: str) -> Path:
    """Keep a note on a run in its note.txt (a file of its own: the tools write their report.json files again
    when a run continues, and planetproc's runs are found by theirs). An empty note removes the file.
    Raises OSError."""
    path = Path(run_folder) / NOTE_FILE
    text = (text or "").strip()
    if not text:
        path.unlink(missing_ok=True)
        return path
    tmp = path.with_suffix(".txt.tmp")
    tmp.write_text(text + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def stage_times(run_folder: Path) -> list[tuple[str, float]]:
    """A run's stage times from its stage_times.json: [(stage, seconds)], [] when it has none."""
    try:
        rec = json.loads(outputs.find(run_folder, STAGE_TIMES).read_text(encoding="utf-8"))
        return [(str(st["stage"]), float(st["seconds"])) for st in rec.get("stages", [])
                if isinstance(st, dict) and st.get("stage") and st.get("seconds") is not None]
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return []


def duration_text(seconds: float) -> str:
    """A stage's time for people: "4.2 s", "3 min 05 s", "1 h 02 min" (as astrocore.events)."""
    x = float(seconds)
    if x < 60:
        return f"{x:.1f} s"
    m, x = divmod(int(round(x)), 60)
    if m < 60:
        return f"{m} min {x:02d} s"
    h, m = divmod(m, 60)
    return f"{h} h {m:02d} min"


def human_size(n: int) -> str:
    x = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if x < 1024 or unit == "GB":
            return f"{x:.0f} {unit}" if unit == "B" else f"{x:.1f} {unit}"
        x /= 1024
    return f"{n} B"


def summary_lines(s: Summary) -> list[str]:
    """The summary as plain lines for the Results tab."""
    out: list[str] = []
    if s.sample:
        out.append(s.sample.note)
    if s.run:
        out.append(f"Run {s.run.when:%Y-%m-%d %H:%M}, version {s.run.version}")
    out.append(_pictures_line(s))
    if s.files:
        out.append(_files_line(s))
    out.append(f"{human_size(s.size)} in all" + (f", last written {s.newest:%Y-%m-%d %H:%M}" if s.newest else ""))
    if s.stage_times:
        out.append(_took_line(s.stage_times))
    if s.detail:
        out.append(s.detail)
    if s.synthetic_flats:
        out.append("Synthetic flat (approximate, fitted to the lights' sky): " + ", ".join(s.synthetic_flats))
    return out


def _pictures_line(s: Summary) -> str:
    """How many pictures, how many finished, and whether the count stopped early."""
    pics = f"{s.pictures} picture{'s' if s.pictures != 1 else ''}"
    if s.finished:
        pics += f", {s.finished} of them finished"
    return pics + (" (counting stopped early)" if s.truncated else "")


def _files_line(s: Summary) -> str:
    """The other files, by kind, the six most common named."""
    top = sorted(s.files.items(), key=lambda kv: (-kv[1], kv[0]))
    shown = ", ".join(f"{n} {ext.upper()}" for ext, n in top[:6])
    more = f" and {len(top) - 6} more kinds" if len(top) > 6 else ""
    return f"{s.other_files} other file{'s' if s.other_files != 1 else ''}: {shown}{more}"


def _took_line(stage_times) -> str:
    """How long the run took, in all and stage by stage."""
    total = sum(sec for _st, sec in stage_times)
    each = ", ".join(f"{st} {duration_text(sec)}" for st, sec in stage_times)
    return f"Took {duration_text(total)}: {each}" if len(stage_times) > 1 else f"Took {each}"
