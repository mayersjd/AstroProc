"""Progress and result reporting, shared by every stage.

Two modes:
  * human (default): readable lines on stderr
  * json (--json):   one JSON object per line on stdout, for a GUI wrapper

Every JSON event has "event", "tool", "time", plus "session" inside a session
and "stage" inside a stage.
Event types:
  run_start      {"stages": [...], "root": str, "out": str, "sessions": [...]}
  session_start  {"session": str, "source": str, "out": str, "date": str}   (tool-specific)
  session_done   {"session": str, "status": str, "out": str}               (tool-specific)
  stage_start    {"stage": str, "total": int|null}
  progress       {"stage": str, "done": int, "total": int, "message": str}
  message        {"level": "info"|"warning", "message": str, "items": [str] (optional, warnings)}
  stage_done     {"stage": str, "summary": {...}, "outputs": {...}, "seconds": float}
  review_needed  {"stage": str, "message": str, "outputs": {...}}
  run_done       {"status": "ok"|"paused"|"error", "outputs": {...}}
  error          {"message": str, "stage": str|null, "traceback": str (a crash), "crash_file": str (where it was saved)}
  presets        {"items": [{"name", "tool", "finish": {...}, "builtin": bool (built in)}]}   (the preset command)

Each stage's time (stage_start to stage_done) is in its stage_done event, and a session whose
output is a run folder keeps them in that folder's stage_times.json (write_stage_times).
A stage that names its run's cover picture (`outputs.cover`, #212) has it kept in the session's
output folder as cover.json (astrocore.cover).
"""
from __future__ import annotations

import contextlib
import datetime as dt
import errno
import json
import os
import re
import sys
import time
import traceback as _traceback
from pathlib import Path

from . import layout

STAGE_TIMES = "stage_times.json"
CRASH_FILE = "crash.txt"
# a run folder: <base>_processed-YYYYMMDD-HHMM[-n]_v<version> (astrocore.sessions.new_run_folder)
_RUN_FOLDER = re.compile(r"_processed-\d{8}-\d{4}(?:-\d+)?_v[\w.+-]+$")


def clean(o):
    """Strict JSON: NaN and infinities become null (recursively); numpy scalars become Python numbers."""
    import math
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if hasattr(o, "item") and not isinstance(o, (str, bytes)):
        try:
            o = o.item()
        except (ValueError, AttributeError):
            pass
    if isinstance(o, float) and not math.isfinite(o):
        return None
    return o


def write_json(path, obj, indent: int = 2) -> None:
    from pathlib import Path
    Path(path).write_text(json.dumps(clean(obj), indent=indent, default=str), encoding="utf-8")


class Reporter:
    """The event reporter. This class is the frame tools' (deepskyproc, cometproc, eclipseproc,
    astroplan); astrocore.lucky.events.Reporter, the lucky-imaging tools', is a subclass that keeps
    that family's own fields and console lines. quiet: report nothing at all (worker processes)."""

    def __init__(self, tool: str, json_mode: bool = False, stream_human=None, stream_json=None,
                 quiet: bool = False):
        self.tool = tool
        self.json_mode = json_mode
        self.quiet = quiet
        self.human = stream_human or sys.stderr
        self.out = stream_json or sys.stdout
        self.stage: str | None = None
        self.session: str | None = None
        self._last_progress = 0.0
        self._stage_t0: float | None = None
        self._stage_began: str | None = None
        self._session_out: Path | None = None
        self._cover_out: Path | None = None    # the session's output folder, for its cover.json
        self._stage_text: str | None = None    # the current stage's line, for the stage gallery (#239)
        self.stage_times: list[dict] = []     # this session's stages: stage, started, seconds

    # -- low level -----------------------------------------------------------
    def _line(self, rec: dict) -> str:
        """One event as its JSON line."""
        return json.dumps(clean(rec), default=str)

    def emit(self, event: str, **fields) -> None:
        if not self.json_mode or self.quiet:
            return
        rec = {"event": event, "tool": self.tool,
               "time": dt.datetime.now().isoformat(timespec="seconds")}
        if self.session and "session" not in fields:
            rec["session"] = self.session
        if self.stage and "stage" not in fields:
            rec["stage"] = self.stage
        rec.update(fields)
        self.out.write(self._line(rec) + "\n")
        self.out.flush()

    def say(self, text: str = "") -> None:
        if not self.json_mode and not self.quiet:
            print(text, file=self.human, flush=True)

    # -- convenience ---------------------------------------------------------
    def run_start(self, stages, root, out, sessions=()):
        self.emit("run_start", stages=list(stages), root=str(root), out=str(out), sessions=list(sessions))
        self.say(f"Running: {' -> '.join(stages)}")

    def session_start(self, name: str, source, out, date: str):
        self._begin_session(out)
        self.session = name
        self.emit("session_start", source=str(source), out=str(out), date=date)
        self.say(f"\n### {name} ({date})\n    source: {source}\n    output: {out}")

    def session_done(self, status: str, out):
        self.emit("session_done", status=status, out=str(out))
        self.session = None
        self._session_out = None
        self._cover_out = None

    # -- stage timings -----------------------------------------------------------
    def _begin_session(self, out) -> None:
        """A new session: its stage times go to its run folder, if `out` is one. A run that carries
        on in that folder (after --review, or --overwrite) keeps the times already there."""
        self._session_out = Path(out) if out and _RUN_FOLDER.search(Path(out).name) else None
        self._cover_out = Path(out) if out else None   # where the session's cover.json goes (#212)
        rec = read_stage_times(self._session_out) if self._session_out is not None else None
        self.stage_times = [st for st in (rec or {}).get("stages", []) if isinstance(st, dict)]

    def _begin_stage(self, text: str | None = None) -> None:
        self._stage_text = text
        self._stage_t0 = time.monotonic()
        self._stage_began = dt.datetime.now().isoformat(timespec="seconds")

    def _end_stage(self, seconds: float | None = None, started: str | None = None) -> float | None:
        """The seconds since this stage started (or `seconds`, when the work was timed elsewhere, and
        `started`, when it began there), recorded for the session; None outside a stage."""
        if self._stage_t0 is None:
            return None
        sec = round(float(seconds) if seconds is not None else time.monotonic() - self._stage_t0, 1)
        self._stage_t0 = None
        rec = {"stage": self.stage, "started": started or self._stage_began, "seconds": sec}
        at = [i for i, st in enumerate(self.stage_times) if st.get("stage") == self.stage]
        if at:
            self.stage_times[at[0]] = rec          # the stage again (--overwrite, a second try): its new time
        else:
            self.stage_times.append(rec)
        if self._session_out is not None and not self.quiet:
            write_stage_times(self._session_out, self.tool, self.session, self.stage_times)
        return sec

    def stage_start(self, stage: str, total: int | None = None, text: str | None = None):
        self._begin_stage(text)
        self.stage = stage
        self.emit("stage_start", stage=stage, total=total)
        self.say(f"\n== {stage} ==" + (f"  {text}" if text else ""))

    def _progress_due(self, done: int, total, every_s: float) -> bool:
        """At most one progress event a second (every_s), and always the last one."""
        now = time.monotonic()
        if total and done < total and now - self._last_progress < every_s:
            return False
        self._last_progress = now
        return True

    def progress(self, done: int, total: int, message: str = "", every_s: float = 1.0):
        if not self._progress_due(done, total, every_s):
            return
        self.emit("progress", done=done, total=total, message=message)
        self.say(f"  {message + ' ' if message else ''}{done}/{total}")

    def info(self, text: str):
        self.emit("message", level="info", message=text)
        self.say(text)

    def warning(self, text: str, items=None):
        """A warning. `items`, when given, are its separate points (settings, frames, servers ...): the
        event carries them as a list, so AstroProc shows each on a line of its own under the warning."""
        items = [str(i) for i in items or ()]
        self.emit("message", level="warning", message=text, **({"items": items} if items else {}))
        self.say(f"WARNING: {text}" + "".join(f"\n  - {i}" for i in items))

    def stage_done(self, summary: dict | None = None, outputs: dict | None = None,
                   seconds: float | None = None, started: str | None = None):
        """The end of the current stage. seconds and started (local ISO time): its time and start when the
        work ran elsewhere (a worker process, whose stage_start is reported only when its result comes
        back); otherwise the time since stage_start, and when that was."""
        sec = self._end_stage(seconds, started)
        self._keep_cover((outputs or {}).get("cover"))
        self._keep_stage(outputs)
        self.emit("stage_done", summary=summary or {}, outputs=outputs or {},
                  **({"seconds": sec} if sec is not None else {}))
        if sec is not None and sec >= 1:
            self.say(f"   ({self.stage} took {duration_text(sec)})")
        self.stage = None

    def _keep_cover(self, picture) -> None:
        """A stage named its cover picture (`outputs.cover`): keep it in the session's folder
        (cover.json, astrocore.cover) for a gallery to find after the run."""
        out = self._cover_out
        if not picture or out is None or self.quiet:
            return
        from . import cover
        try:
            cover.write(out, picture, self.tool, self.stage)
        except OSError as e:
            self.warning(f"cover picture not recorded ({type(e).__name__}: {e})")

    def _keep_stage(self, outputs) -> None:
        """The stage's line and a small copy of its picture, in the session's stage gallery
        (stages.json, astrocore.stagegallery), so AstroProc can show the run stage by stage."""
        out = self._cover_out
        if out is None or self.quiet or not self.stage:
            return
        from . import stagegallery
        stagegallery.record(out, self.tool, self.stage, self._stage_text, outputs)

    def review_needed(self, message: str, outputs: dict | None = None):
        self.emit("review_needed", message=message, outputs=outputs or {})
        self.say(f"\nPAUSED FOR REVIEW: {message}")

    def run_done(self, status: str, outputs: dict | None = None):
        self.emit("run_done", status=status, outputs=outputs or {})

    def error(self, text: str, **fields):
        self.emit("error", message=text, stage=self.stage, **fields)
        if not self.quiet:
            print(f"ERROR: {text}", file=self.human, flush=True)

    def crash(self, e: BaseException, text: str | None = None) -> Path | None:
        """An unexpected error (a fault in the tool, not a problem with the inputs), as crashed()
        with its stack trace. Call it in the except block that caught `e`."""
        what, said = f"{type(e).__name__}: {e}", disk_trouble(e)
        if said:                                        # no fault in the tool: no trace, and nothing to report
            self.error((text or what).replace(what, said))
            return None
        trace = "".join(_traceback.format_exception(type(e), e, e.__traceback__))
        return self.crashed(text or what, trace)

    def crashed(self, message: str, trace: str) -> Path | None:
        """A crash whose stack trace is already text (one caught in a worker process): the error
        event carries the trace, and it is saved as crash.txt in the session's run folder, when
        there is one, for a bug report. The readable output prints the trace. Returns crash.txt's
        path, or None."""
        saved = None
        if self._session_out is not None and not self.quiet:
            saved = write_crash(self._session_out, self.tool, self.session, self.stage, message, trace)
        self.error(message, traceback=trace, **({"crash_file": str(saved)} if saved else {}))
        if not self.json_mode and not self.quiet:
            print(trace.rstrip("\n"), file=self.human, flush=True)
            if saved:
                print(f"(saved in {saved})", file=self.human, flush=True)
        return saved


def disk_trouble(e: BaseException) -> str | None:
    """What to say, and what to do, when `e` is a full disk, or a file or folder that can't be written or read (#1701);
    None for any other error."""
    if not isinstance(e, OSError):
        return disk_trouble(e.__cause__) if e.__cause__ is not None else None
    path = Path(os.fsdecode(e.filename)) if isinstance(e.filename, (str, bytes, os.PathLike)) else None
    # (NumPy gives a write that was cut short no number, only these words)
    if e.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)) or (e.errno is None and re.search(r"\d+ requested and \d+ written", str(e))):
        return (f"the disk is full{f', writing {path}' if path else ''}. Make room on the disk that holds the results, then "
                "run it again: your photos and earlier results are as they were")
    if e.errno not in (errno.EROFS, errno.EACCES, errno.EPERM):
        return None
    if path is not None and path.is_file() and not os.access(path, os.R_OK):
        return f"{path} can't be read: this account has no permission for it"
    return (f"{path or 'a file'} can't be written: its folder is read-only, or the file is open in another program. Close that "
            "program or make the folder writable, then run it again; --out sends the results to another folder")


def failure(e: BaseException) -> dict:
    """For one capture of several: {"status", "reason", and for a fault in the tool its "traceback"}. Call it in the except
    block that caught `e`."""
    said = disk_trouble(e)
    return {"status": "failed", "reason": said} if said else \
        {"status": "failed", "reason": f"{type(e).__name__}: {e}", "traceback": _traceback.format_exc()}


@contextlib.contextmanager
def recorded(result: dict):
    """Around the writing of a capture's report: a full disk there makes the capture a failed one, as it does earlier, and
    doesn't stop the run. One that had failed already keeps its reason."""
    try:
        yield
    except OSError as e:
        if result.get("status") != "failed":
            result.update(failure(e))


def duration_text(seconds: float) -> str:
    """A stage's time for people: "4.2 s", "3 min 05 s", "1 h 02 min"."""
    s = float(seconds)
    if s < 60:
        return f"{s:.1f} s"
    m, s = divmod(int(round(s)), 60)
    if m < 60:
        return f"{m} min {s:02d} s"
    h, m = divmod(m, 60)
    return f"{h} h {m:02d} min"


def began_at(t0: float) -> str:
    """A start time (time.time()) as stage_times.json writes it: local, to the second."""
    return dt.datetime.fromtimestamp(t0).isoformat(timespec="seconds")


def write_stage_times(folder, tool: str, session: str | None, stages: list[dict]) -> None:
    """stage_times.json in a run folder: how long each stage of this run took, in order. Rewritten
    after each stage, so a run that stops partway keeps the stages it finished. Never raises: a
    timing record must not fail a run."""
    try:
        folder = Path(folder)
        if not folder.is_dir():
            return
        rec = {"tool": tool, "session": session, "stages": stages,
               "total_seconds": round(sum(float(s.get("seconds") or 0) for s in stages), 1)}
        path = layout.to(folder, STAGE_TIMES)
        tmp = path.with_name(STAGE_TIMES + ".tmp")
        tmp.write_text(json.dumps(clean(rec), indent=2), encoding="utf-8")
        tmp.replace(path)
    except (OSError, TypeError, ValueError):
        pass


def write_crash(folder, tool: str, session: str | None, stage: str | None, message: str,
                trace: str) -> Path | None:
    """crash.txt in a run folder: what failed, where, and the stack trace. None when it can't be
    written (never raises: the error is reported anyway)."""
    try:
        folder = Path(folder)
        if not folder.is_dir():
            return None
        head = [f"tool: {tool}", f"time: {dt.datetime.now().isoformat(timespec='seconds')}"]
        head += [f"session: {session}"] if session else []
        head += [f"stage: {stage}"] if stage else []
        path = layout.to(folder, CRASH_FILE)
        path.write_text("\n".join(head + [f"error: {message}", "", trace]), encoding="utf-8")
        return path
    except OSError:
        return None


def read_stage_times(folder) -> dict | None:
    """A run folder's stage_times.json, or None (none written, or unreadable)."""
    try:
        rec = json.loads(layout.at(folder, STAGE_TIMES).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return rec if isinstance(rec, dict) and isinstance(rec.get("stages"), list) else None
