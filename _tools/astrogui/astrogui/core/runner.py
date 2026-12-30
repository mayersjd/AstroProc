"""Run one job as child processes (no Qt): reads JSON events from stdout, text from stderr.

Callbacks are called from worker threads; the Qt layer turns them into signals.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import threading
import time
from pathlib import Path

from . import awake, bundle, diskspace, fingerprint, stagewatch, unpacked
from .discovery import Tool, child_env
from .jobs import (SETUP_ALL, STATUS_FAILED, STATUS_NOTHING, STATUS_RUNNING, EventTracker, Job, build_args, now_iso,
                   quote_cmd, setup_all_steps, setup_steps, status_for_exit, write_config)
from .paths import CREATE_NO_WINDOW, IS_WINDOWS, sub_dir

# what holds the computer awake during a job (#26); the checks put a stand-in here
AWAKE = awake.Awake


try:
    import psutil
except ImportError:   # an AstroProc set up before #227
    psutil = None


def _hold_tree(proc, hold: bool) -> bool:
    """Stop (hold) or carry on (release) a tool and every process it started; False when it can't be done here.
    On Linux and macOS the tool runs in a process group of its own, so one signal reaches them all; Windows has
    no such signal, so each process is suspended in turn (needs psutil)."""
    try:
        if not IS_WINDOWS:
            os.killpg(os.getpgid(proc.pid), signal.SIGSTOP if hold else signal.SIGCONT)
            return True
        if psutil is None:
            return False
        top = psutil.Process(proc.pid)
        procs = [top] + top.children(recursive=True)
        for p in procs:
            try:
                if hold:
                    p.suspend()
                else:
                    p.resume()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        return True
    except OSError:                      # gone already
        return False
    except Exception:   # noqa: BLE001 - psutil's own errors: the run carries on as it was
        return False


def held_text(seconds: float) -> str:
    """How long a run was paused, for the log: "40 s", "12 min", "1 h 5 min"."""
    s = int(round(seconds))
    if s < 60:
        return f"{s} s"
    m = s // 60
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60} min" if m % 60 else f"{m // 60} h"


def _count_lines(path) -> int:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return sum(1 for _ in f)
    except OSError:
        return 0


class JobProcess:
    """on_event(dict), on_text(str, is_error), on_done(job) are called from background threads.
    on_line(str, is_error, n), when given, is called instead of on_text: n is how many lines the log file
    holds once this line is written, so a window that has just read the file can skip a line it already has."""

    def __init__(self, job: Job, tool: Tool, on_event=None, on_text=None, on_done=None, on_line=None,
                 history=None, usual: dict | None = None, stop_long: bool = False, watch_every: float = 5.0):
        self.job = job
        self.history = list(history or [])  # earlier runs' (tool, input_bytes, output_bytes), for the space check
        self.usual = dict(usual or {})       # each stage's usual seconds, for the stage watch (#229)
        self.stop_long = stop_long           # stop a run whose stage runs far longer than usual
        self.watch_every = watch_every
        self._flagged: set = set()           # (stage, start) already flagged
        self._ev_lock = threading.Lock()
        self.tool = tool
        self.on_event = on_event or (lambda ev: None)
        self.on_text = on_text or (lambda s, err: None)
        self.on_line = on_line
        self._lines = 0                      # lines in the log file so far
        self.on_done = on_done or (lambda job: None)
        self.tracker = EventTracker(job, tool.stages, tool.review_points)
        self.proc: subprocess.Popen | None = None
        self.cancelled = False
        self._thread: threading.Thread | None = None
        self._finished = False
        self._log = None
        self._lock = threading.Lock()
        self.held = False                    # paused by the user (#235): the tool is stopped where it was
        self._held_at = 0.0
        self.held_seconds = 0.0              # all the time this run spent paused

    # ---------------------------------------------------------------- public
    def start(self) -> None:
        self._thread = threading.Thread(target=self._main, name=f"job-{self.job.id}", daemon=True)
        self._thread.start()

    def pause(self) -> bool:
        """Stop the tool where it is, with its files open, until resume(). False when the run isn't at a point
        that can be paused (between two steps, finished) or this computer can't."""
        p = self.proc
        if self.held or self.cancelled or p is None or p.poll() is not None or self._finished:
            return False
        if not _hold_tree(p, True):
            return False
        self.held = True
        self._held_at = time.monotonic()
        self._text("Paused by you: the tool is stopped where it was until you resume it.", False)
        return True

    def resume(self) -> bool:
        """Carry on with a run paused by pause()."""
        if not self.held:
            return False
        p = self.proc
        if p is not None and p.poll() is None:
            _hold_tree(p, False)
        held = time.monotonic() - self._held_at
        self.held = False
        self.held_seconds += held
        with self._ev_lock:
            if self.tracker.stage_t0 is not None:
                self.tracker.held_in_stage += held
        self._text(f"Resumed after a pause of {held_text(held)}.", False)
        return True

    def cancel(self) -> None:
        self.cancelled = True
        p = self.proc
        was_held = self.held
        self.held = False
        self._kill(p, was_held)

    def _kill(self, p, was_held: bool = False) -> None:
        """End the tool's process and its workers, if it is still running."""
        if p and p.poll() is None:
            try:
                if IS_WINDOWS:
                    # the tool's worker processes go too
                    subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True,
                                   creationflags=CREATE_NO_WINDOW, timeout=30)
                else:
                    os.killpg(os.getpgid(p.pid), signal.SIGTERM)
            except (OSError, subprocess.SubprocessError):
                try:
                    p.kill()
                except OSError:
                    pass
            if was_held and not IS_WINDOWS:
                _hold_tree(p, False)     # a stopped process only acts on the stop signal once it carries on

    def wait(self, timeout: float | None = None) -> bool:
        if self._thread:
            self._thread.join(timeout)
            return not self._thread.is_alive()
        return True

    @property
    def running(self) -> bool:
        """True from start() until the job has finished (set before on_done is called)."""
        return bool(self._thread) and not self._finished

    # ---------------------------------------------------------------- internals
    def _write_log(self, text: str) -> int:
        """Write a line to the log file; the file's line count after it."""
        with self._lock:
            if self._log:
                self._log.write(text + "\n")
                self._log.flush()
                self._lines += text.count("\n") + 1
            return self._lines

    def _show(self, text: str, err: bool, n: int) -> None:
        if self.on_line is not None:
            self._safe(self.on_line, text, err, n)
        else:
            self._safe(self.on_text, text, err)

    def _safe(self, fn, *args) -> None:
        """A problem in the GUI's display code must never stop a processing run."""
        try:
            fn(*args)
        except Exception as e:   # noqa: BLE001
            self._write_log(f"! (AstroProc display error: {type(e).__name__}: {e})")

    def _text(self, text: str, err: bool) -> None:
        self._show(text, err, self._write_log(("! " if err else "") + text))

    def _main(self) -> None:
        job = self.job
        run_dir = sub_dir("runs") / job.id
        run_dir.mkdir(parents=True, exist_ok=True)
        job.log_path = str(run_dir / "log.txt")
        job.status = STATUS_RUNNING
        job.started = now_iso()
        code: int | None = None
        try:
            self._lines = _count_lines(job.log_path)
            self._log = open(job.log_path, "a", encoding="utf-8")
            self._keep_awake()
            steps = self._steps(run_dir)
            job.argv = steps[-1]
            if job.command not in ("setup", SETUP_ALL):
                self._space_check()
            (run_dir / "job.json").write_text(json.dumps(job.to_dict(), indent=2), encoding="utf-8")
            code = self._run_steps(steps)
        except Exception as e:   # noqa: BLE001 - report anything to the GUI
            job.error = f"{type(e).__name__}: {e}"
            self._text(job.error, True)
            code = -1
        self._settle(code)
        self._finish(run_dir, code)

    def _keep_awake(self) -> None:
        """Ask the system not to sleep while this job runs (#26), from the thread that runs it; say so in the log
        when it can't. Let go in _finish."""
        self._awake = AWAKE()
        why_not = self._awake.hold()
        if why_not:
            self._text(f"The computer may go to sleep during this run: AstroProc couldn't keep it awake here "
                       f"({why_not}). A computer that sleeps holds the run up until it wakes.", False)

    def _steps(self, run_dir: Path) -> list[list[str]]:
        """The commands this job runs, in order; a tool run's config file is written first."""
        job = self.job
        if job.command == SETUP_ALL:
            return [*[list(a) for a in job.before], *setup_all_steps(self.tool.folder)]
        if job.command == "setup":
            return setup_steps(self.tool)
        job.config_path = write_config(job, run_dir)
        return [*[list(a) for a in job.before], self.tool.argv(build_args(job, self.tool, job.config_path))]

    def _run_steps(self, steps: list[list[str]]) -> int | None:
        """Run the steps in turn until one fails or the job is cancelled; the last step's exit code (None if
        none ran)."""
        code: int | None = None
        for argv in steps:
            if self.cancelled:
                break
            self._text(f"> {quote_cmd(argv)}", False)
            code = self._run_one(argv)
            if code != 0:
                break
        return code

    def _settle(self, code: int | None) -> None:
        """The finished job's exit code, status, error and output size."""
        job = self.job
        job.exit_code = code
        job.status = status_for_exit(code, self.cancelled)
        if job.command in ("setup", SETUP_ALL) and job.status == STATUS_NOTHING:
            job.status = STATUS_FAILED     # setup's exit 1 is a failure (a tool didn't finish), not "nothing to do"
        if job.status == "failed" and not job.error and code not in (None, -1):
            job.error = f"exit code {code}"
        job.finished = now_iso()
        if self.cancelled and job.root:
            for folder in unpacked.places(job.root, self.tracker.out):
                unpacked.tidy(folder)
        if job.status in ("done", "paused") and job.input_bytes:
            job.output_bytes = diskspace.output_bytes(job.sessions) or 0

    def _finish(self, run_dir: Path, code: int | None) -> None:
        """Say how the job ended, save it, close the log and tell the window."""
        job = self.job
        # a cancelled run's code is the kill's (1 on Windows, the interface's "nothing to process"), not the tool's
        self._text("Finished: cancelled (stopped with Cancel)" if job.status == "cancelled"
                   else f"Finished: {job.status} (exit {code})", job.status == "failed")
        try:
            (run_dir / "job.json").write_text(json.dumps(job.to_dict(), indent=2), encoding="utf-8")
        except OSError:
            pass
        with self._lock:
            if self._log:
                self._log.close()
                self._log = None
        if getattr(self, "_awake", None) is not None:
            self._awake.release()           # the computer may sleep again (#26)
        self._finished = True
        self._safe(self.on_done, job)

    def _run_one(self, argv: list[str]) -> int:
        kw = dict(cwd=str(self.tool.folder), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                  stderr=subprocess.PIPE, env={**child_env(), **(self.job.env or {})}, bufsize=0)
        if IS_WINDOWS:
            kw["creationflags"] = CREATE_NO_WINDOW
        else:
            kw["start_new_session"] = True
        self.proc = subprocess.Popen(argv, **kw)
        if self.cancelled:
            # Cancel came after the check before this step but before the process existed, so cancel() had
            # nothing to stop (#487): stop it now. Either cancel() sees self.proc or this sees self.cancelled.
            self._kill(self.proc)
        t_err = threading.Thread(target=self._read_err, args=(self.proc.stderr,), daemon=True)
        t_err.start()
        if self.usual:
            threading.Thread(target=self._watch, args=(self.proc,), daemon=True).start()
        for raw in iter(self.proc.stdout.readline, b""):
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            if not line.strip():
                continue
            ev = None
            if line.lstrip().startswith("{"):
                try:
                    ev = json.loads(line)
                except ValueError:
                    ev = None
            if isinstance(ev, dict) and "event" in ev:
                self._event(ev, line)
            else:
                self._text(line, False)
        code = self.proc.wait()
        t_err.join(5)
        return code

    def _event(self, ev: dict, line: str | None = None) -> None:
        """One event: into the log, the tracker and the window."""
        n = self._write_log("@ " + (line if line is not None else json.dumps(ev)))
        with self._ev_lock:                  # the stage watch adds events from its own thread
            try:
                text = self.tracker.handle(ev)
            except Exception as e:   # noqa: BLE001
                text = f"(AstroProc couldn't read this event: {type(e).__name__}: {e})"
        self._safe(self.on_event, ev)
        if text:
            self._show(text, ev.get("event") == "error", n)

    def _watch(self, proc) -> None:
        """While the tool runs: flag a stage that has run far longer than usual, once, and stop the run when
        the settings ask (#229)."""
        while proc.poll() is None and not self.cancelled:
            time.sleep(self.watch_every)
            if self.held:                    # a paused run isn't slow (#235)
                continue
            try:
                self._watch_once()
            except Exception:   # noqa: BLE001 - the watch never stops a run by failing
                pass

    def _watch_once(self) -> None:
        t = self.tracker
        stage, t0 = t.stage, t.stage_t0
        if not stage or t0 is None or (stage, t0) in self._flagged:
            return
        usual = self.usual.get(stage)
        elapsed = t.stage_elapsed() or 0.0
        if not stagewatch.is_long(elapsed, usual):
            return
        self._flagged.add((stage, t0))
        text = stagewatch.long_text(stage, elapsed, usual, self.stop_long)
        self.job.long_stage = text
        t.flag = f"The {stage} stage is taking far longer than usual: see the log"
        self._event({"event": "message", "tool": "astroproc", "level": "warning", "stage": stage,
                     "message": text})
        if self.stop_long and not self.cancelled:
            self.job.error = (f"Stopped: the {stage} stage ran far longer than usual "
                              f"(more than {stagewatch.MULTIPLE:g} times its usual time)")
            self.cancel()

    def _space_check(self) -> None:
        """Measure the input: its fingerprint (#224), and a warning event when the output may not fit (#222).
        Never stops the run."""
        job = self.job
        try:                                     # the run's fingerprint, for the duplicate-run guard (#224)
            core = bundle.astrocore_version(Path(self.tool.folder).parent)
            stats = diskspace.tree_stats(job.root) if job.root else None
            job.run_key = fingerprint.key(job, self.tool.version, core)
            job.fingerprint = fingerprint.fingerprint(job, self.tool.version, core, stats)
        except Exception:   # noqa: BLE001 - never holds up a run
            stats = None
        if not job.root:
            return
        try:
            job.input_bytes = stats["bytes"] if stats else 0
            text = diskspace.warning(job.tool, job.input_bytes, self.history,
                                     diskspace.free_bytes(diskspace.output_place(job.root, job.options)),
                                     stats.get("in_zips", 0) if stats else 0)
        except Exception:   # noqa: BLE001 - a check that can't be made never holds up a run
            return
        if text:
            self._event({"event": "message", "tool": "astroproc", "level": "warning", "message": text})

    def _read_err(self, stream) -> None:
        for raw in iter(stream.readline, b""):
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            if line.strip():
                self._text(line, True)

