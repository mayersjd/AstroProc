"""Progress and result reporting of the lucky-imaging tools (the shared astro-pipeline event format).
A tool keeps `TOOL` as its default name.

Two modes:
  * human (default): readable lines on stderr
  * json (--json):   one JSON object per line on stdout, for a GUI wrapper (AstroProc)

Every JSON event has "event", "tool", "time", plus "session" (the capture id) inside a capture and
"stage" inside a stage. Event types:
  run_start      {"stages": [...], "root": str, "out": str, "sessions": [...]}
  session_start  {"session": str, "source": str, "out": str, "date": str}
  stage_start    {"stage": str, "total": int|null}
  progress       {"done": int, "total": int, "message": str}
  message        {"level": "info"|"warning", "message": str, "items": [str] (optional, warnings)}
  stage_done     {"summary": {...}, "outputs": {..., "images": [...]}}
  capture_done   {"capture": str, "status": str, "output": str}            (lucky-imaging tools' extra)
  session_done   {"session": str, "status": str, "out": str}
  review_needed  {"message": str, "outputs": {...}}
  run_done       {"status": "ok"|"paused"|"nothing"|"error", "outputs": {...}}
  error          {"message": str, "stage": str|null}

No heavy imports here (used by `info`).
"""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

from .. import events as _events

TOOL = "lucky"


def clean(o):
    """Strict JSON: NaN/inf -> null (recursively); numpy scalars/arrays -> Python values; paths -> str;
    dates and times -> ISO 8601."""
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)):
        return [clean(v) for v in o]
    if isinstance(o, Path):
        return str(o)
    if isinstance(o, (dt.datetime, dt.date)):
        return o.isoformat()
    o = _plain(o)
    if isinstance(o, float) and not math.isfinite(o):
        return None
    return o


def _plain(o):
    """A numpy array as its (cleaned) list and a numpy scalar as its Python value; anything else as is."""
    if hasattr(o, "tolist") and not isinstance(o, (str, bytes)):
        try:
            return clean(o.tolist())
        except (TypeError, ValueError):
            pass
    if hasattr(o, "item") and not isinstance(o, (str, bytes)):
        try:
            o = o.item()
        except (ValueError, AttributeError, TypeError):
            pass
    return o


def dumps(obj, indent=None) -> str:
    return json.dumps(clean(obj), indent=indent, default=str, allow_nan=False)


def write_json(path, obj, indent: int = 2) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(dumps(obj, indent=indent), encoding="utf-8")
    tmp.replace(p)


class Reporter(_events.Reporter):
    """astrocore.events.Reporter with this family's fields and console lines: session_start and
    session_done name the session in their own fields, progress events allow an unknown total and
    print nothing, messages are stripped, and the console lines differ a little (the library on the
    run line, no source line, no blank line before a stage). Its JSON is strict (NaN and infinities
    as null; paths, dates, sets and numpy values made plain: `dumps`)."""

    def __init__(self, tool: str = TOOL, json_mode: bool = False, quiet: bool = False,
                 stream_human=None, stream_json=None):
        super().__init__(tool, json_mode, stream_human=stream_human, stream_json=stream_json, quiet=quiet)

    def _line(self, rec: dict) -> str:
        return dumps(rec)

    # -- this family's own ------------------------------------------------------
    def run_start(self, stages, root, out, sessions=()):
        self.emit("run_start", stages=list(stages), root=str(root), out=str(out), sessions=list(sessions))
        self.say(f"Running: {' -> '.join(stages)}  ({root})")

    def session_start(self, name: str, source, out, date: str | None):
        self._begin_session(out)
        self.session = name
        self.emit("session_start", session=name, source=str(source), out=str(out), date=date)
        self.say(f"\n### {name} ({date or 'undated'})\n    output: {out}")

    def session_done(self, status: str, out):
        self.emit("session_done", session=self.session, status=status, out=str(out))
        self.session = None
        self._session_out = None
        self._cover_out = None

    def stage_start(self, stage: str, total: int | None = None, text: str | None = None):
        self._begin_stage(text)
        self.stage = stage
        self._last_progress = 0.0
        self.emit("stage_start", stage=stage, total=total)
        self.say(f"== {stage} ==" + (f"  {text}" if text else ""))

    def progress(self, done: int, total: int | None, message: str = "", every_s: float = 1.0):
        if not self._progress_due(done, total, every_s):
            return
        self.emit("progress", done=int(done), total=None if total is None else int(total), message=message)

    def info(self, text: str):
        self.emit("message", level="info", message=str(text).strip())
        self.say(text)

    # -- adapters for the processing code -----------------------------------
    def log(self, text: str):
        """Free-form progress text from the processing code (info message)."""
        self.info(text)

    def frames(self, label: str):
        """A progress(done, total) callback for frame loops inside a capture."""
        def cb(done, total):
            self.progress(done, total, label)
        return cb

    def replay(self, said: list) -> None:
        """Report what a Kept reporter kept, in its order."""
        for level, text in said:
            (self.warning if level == "warning" else self.info)(text)


class Kept(Reporter):
    """A reporter for a capture processed in a worker process: it writes nothing and keeps what is said, so the
    main process can report it (Reporter.replay) with the capture's result."""

    def __init__(self, tool: str = TOOL):
        super().__init__(tool, quiet=True)
        self.said: list[tuple[str, str]] = []

    def info(self, text: str):
        self.said.append(("info", str(text)))

    def warning(self, text: str, items=None):
        self.said.append(("warning", str(text) + "".join(f"\n  - {i}" for i in items or ())))
