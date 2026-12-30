"""Jobs (one run of one tool), their command lines, and what their events mean."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .discovery import Tool, split_command, system_python, venv_python
from .paths import IS_WINDOWS, is_frozen

STATUS_QUEUED = "queued"
STATUS_RUNNING = "running"
STATUS_DONE = "done"
STATUS_PAUSED = "paused"           # stopped at a review point (exit 3)
STATUS_RESUMED = "resumed"         # paused, and a continuation was queued
STATUS_NOTHING = "nothing"         # exit 1
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"
FINISHED = {STATUS_DONE, STATUS_PAUSED, STATUS_RESUMED, STATUS_NOTHING, STATUS_FAILED, STATUS_CANCELLED}

EXIT_TEXT = {0: "ok", 1: "nothing to process", 2: "bad arguments or settings", 3: "paused for review",
             4: "a stage failed"}

IMAGE_EXT = (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp")


def now_iso() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def new_id() -> str:
    """A run's id: the time it was made, and 12 random digits. The queue finds a run by its id, and the id names
    the folder of its settings and log, so two runs made in the same second must not share one (#1110)."""
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:12]


@dataclass
class Job:
    tool: str
    command: str = "run"                  # run | <stage> | setup | setup-all
    root: str = ""
    start_stage: str | None = None        # run --from
    review: bool = False                  # run --review
    overwrite: bool = False
    workers: int | None = None
    gear_setup: str = ""                  # --gear-setup (AstroProc's Gear tab); "" or "auto" = match each capture
    gear_confirmed: bool = False          # --gear-confirmed: carry on when the gear check disagrees
    site_name: str = ""                   # --site-name (AstroProc's Site tab); "" or "auto" = the locked site, else automatic
    options: dict = field(default_factory=dict)   # flag -> True | "value" | ["v1", "v2"]
    extra: str = ""                       # extra arguments, typed by hand
    profile: str = ""                     # settings profile name (for display)
    config: dict | None = None            # the settings to pass (written to config.json at start)
    title: str = ""
    env: dict = field(default_factory=dict)       # extra environment for the tool (the sample run's gear and site files)
    before: list = field(default_factory=list)    # commands run first, in the tool's folder (the sample run makes
    #                                               its frames, #336); the run starts only if they succeed
    id: str = field(default_factory=new_id)
    status: str = STATUS_QUEUED
    exit_code: int | None = None
    created: str = field(default_factory=now_iso)
    started: str | None = None
    finished: str | None = None
    log_path: str | None = None
    config_path: str | None = None
    argv: list[str] = field(default_factory=list)  # the command actually run (filled at start)
    review_message: str = ""
    continues: str = ""                   # the id of the paused run this one continues
    resume_from: str | None = None
    resume_review: bool = False
    resume_gear_confirmed: bool = False
    error: str = ""
    traceback: str = ""                    # the stack trace of a crash, from the tool's error event (#241)
    crash_file: str = ""                   # where the tool saved it (crash.txt in the run folder)
    input_bytes: int = 0                   # the input folder's size at the start, for the free-space check (#222)
    output_bytes: int = 0                  # what a finished run wrote: the size of its run folders
    stage_seconds: dict = field(default_factory=dict)   # stage -> its times in this run, one a session (#229)
    long_stage: str = ""                   # the warning for a stage that ran far longer than usual
    run_key: str = ""                      # its choices and versions (core/fingerprint.py, #224)
    fingerprint: str = ""                  # ... and what was in the folder it processed, at the start
    sessions: dict = field(default_factory=dict)   # session name -> output folder
    outputs: list = field(default_factory=list)    # paths reported by the tool
    images: list = field(default_factory=list)     # finished image files reported by the tool
    warnings: int = 0
    parent: str | None = None              # the paused job this one continues
    title_of_command: str = ""             # e.g. "Plan a night" for an extra command
    ending: str = ""                       # how you want to finish its picture (core/guide.py): "here", "elsewhere" or ""
    ending_shown: bool = False             # AstroProc has opened it for you to finish

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Job":
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})

    def describe(self, long: bool = False) -> str:
        """The run's name in the window: the tool's title (TOOL_TITLES, else its folder name), what it does
        when that isn't a plain run, where a continued run starts, and the folder. Long: the full folder and
        whether it pauses for review, for a tooltip."""
        if self.title:
            return self.title
        name = TOOL_TITLES.get(self.tool) or self.tool
        if self.command == SETUP_ALL:
            return "Set up all tools"
        if self.command == "setup":
            return f"{name}: set up environment"
        head = self._head(name)
        if long:
            return self._long_text(head, name)
        target = Path(self.root).name if self.root else ""
        return head + (f" · {target}" if target else "")

    def _head(self, name: str) -> str:
        """The run's name, what it does when that isn't a plain run, and where a continued run starts."""
        head = name if self.command == "run" else f"{name}: {self.title_of_command or self.command}"
        if self.command == "run" and self.start_stage:
            head += f", from {self.start_stage}"
        return head

    def _long_text(self, head: str, name: str) -> str:
        """describe(long=True)'s text: the tool's folder name when its title differs, whether it pauses for
        review, and the full folder."""
        bits = [head, f"({self.tool})" if name != self.tool else ""]
        if self.command == "run":
            bits.append("pausing at review points" if self.review else "")
        if self.root:
            bits.append(f"in {self.root}")
        return " ".join(b for b in bits if b)

    # what a run is, as opposed to what happened when it ran: Run again copies these (it dropped the gear setup,
    # the site and an extra command's title, so a run that failed was run again with other gear)
    RESULT_FIELDS = ("id", "status", "exit_code", "created", "started", "finished", "log_path", "config_path",
                     "argv", "review_message", "continues", "resume_from", "resume_review", "resume_gear_confirmed",
                     "error", "traceback", "crash_file", "input_bytes", "output_bytes", "stage_seconds", "long_stage",
                     "run_key", "fingerprint", "sessions", "outputs", "images", "warnings", "parent", "ending_shown")

    def again(self) -> "Job":
        """The same run again, as a new queued job: every choice it was made with, nothing of how it went."""
        d = {k: v for k, v in self.to_dict().items() if k not in self.RESULT_FIELDS}
        return Job.from_dict(json.loads(json.dumps(d)))          # a deep copy: options and config are its own

    def continuation(self) -> "Job":
        """The job that continues this one after a review."""
        nxt = Job(tool=self.tool, command="run", root=self.root, start_stage=self.resume_from, continues=self.id,
                  review=self.resume_review, overwrite=self.overwrite, workers=self.workers,
                  gear_setup=self.gear_setup, site_name=self.site_name, gear_confirmed=self.gear_confirmed or self.resume_gear_confirmed,
                  options=dict(self.options), extra=self.extra, profile=self.profile,
                  config=self.config, parent=self.id, env=dict(self.env), ending=self.ending)
        return nxt


# --------------------------------------------------------------------------- command lines
def option_args(tool: Tool, command: str, options: dict) -> list[str]:
    """The options' arguments, then the positional values (a key with no leading "-", such as FILE), in the
    order the tool's help lists them, after the options (#159)."""
    args: list[str] = []
    values: list[str] = []
    for flag, val in options.items():
        if not tool.supports(command, flag):
            continue
        if not flag.startswith("-"):
            for v in (val if isinstance(val, list) else [val]):
                if v not in (None, True, False) and str(v).strip():
                    values.append(str(v).strip())
            continue
        if val is True:
            args.append(flag)
        elif val in (None, False, "", []):
            continue
        elif isinstance(val, list):
            for v in val:
                if str(v).strip():
                    args += [flag, str(v).strip()]
        else:
            args += [flag, str(val)]
    return args + values


def _job_flags(job: Job, cmd: str, config_path: str | None) -> list[tuple[str, object]]:
    """The flags a job may pass, in the order they go on the command line, each with its value: a string to pass
    after the flag, True for a bare switch, or None/False to leave the flag out."""
    run = cmd == "run"
    return [
        ("--root", job.root or None),
        ("--from", (job.start_stage or None) if run else None),
        ("--review", run and bool(job.review)),
        ("--config", config_path or None),
        ("--workers", str(int(job.workers)) if job.workers else None),
        ("--overwrite", bool(job.overwrite)),
        ("--gear-setup", job.gear_setup or "auto"),
        ("--site-name", job.site_name if job.site_name and job.site_name != "auto" else None),
        ("--gear-confirmed", bool(job.gear_confirmed)),
    ]


def _flag_args(tool: Tool, cmd: str, flag: str, value) -> list[str]:
    """`[flag]` or `[flag, value]` when the job sets the flag and the tool's command takes it, else nothing."""
    if value is None or value is False or not tool.supports(cmd, flag):
        return []
    return [flag] if value is True else [flag, value]


def build_args(job: Job, tool: Tool, config_path: str | None = None) -> list[str]:
    """The tool's arguments for this job (everything after `python -m <tool>`)."""
    cmd = job.command
    args = [cmd]
    for flag, value in _job_flags(job, cmd, config_path):
        args += _flag_args(tool, cmd, flag, value)
    args += option_args(tool, cmd, job.options)
    if job.extra.strip():
        args += split_command(job.extra)
    return args + _flag_args(tool, cmd, "--json", True)


# the command of the job that sets up every tool at once (AstroProc's "Set up all tools"), with the one-click setup
SETUP_ALL = "setup-all"


# where the one-click setup is (#1275): Windows' in a Windows folder beside the tools folder, which only the
# Windows download carries; on macOS and Linux the part their scripts share, in the tools folder itself, which every
# download and clone has (macOS/setup.command waits for Return when it fails, which a job shouldn't)
WINDOWS_SETUP = ("Windows", "setup.bat")
POSIX_SETUP = "setup_uv.sh"


def setup_script(tools_dir: Path, windows: bool = IS_WINDOWS) -> Path | None:
    """The one-click setup, when this copy has it: Windows\\setup.bat beside the tools folder on Windows, and
    _tools/setup_uv.sh (what macOS/setup.command and Linux/setup.sh run) elsewhere.

    It installs uv when it is missing and lets uv download Python 3.13, so it works on a computer with no Python:
    what a downloaded release needs, since the program carries its own Python but the tools do not."""
    tools_dir = Path(tools_dir)
    script = tools_dir.parent.joinpath(*WINDOWS_SETUP) if windows else tools_dir / POSIX_SETUP
    return script if script.is_file() and (tools_dir / "setup_all.py").is_file() else None


def setup_script_argv(script: Path, cwd: Path, *args: str, windows: bool = IS_WINDOWS) -> list[str]:
    """How to run the one-click setup from `cwd`. The script's path is given relative to `cwd`, so cmd.exe never
    has to take a quoted path apart (`cmd /c "C:\\My Photos\\setup.bat" --only x` is split wrongly)."""
    try:
        rel = os.path.relpath(script, cwd)
    except ValueError:                      # another drive on Windows: no relative path
        rel = str(script)
    if windows:
        return ["cmd", "/d", "/c", rel, *args]
    return ["sh", rel, *args]


def setup_all_tool(tools_dir: Path) -> Tool:
    """A stand-in tool for the "Set up all tools" job: the queue runs every job with a tool, and this one runs
    in the tools folder."""
    return Tool(name=SETUP_ALL, folder=Path(tools_dir), package=None, launcher=None)


def setup_all_steps(tools_dir: Path, frozen: bool | None = None) -> list[list[str]]:
    """Set up every tool's .venv with the one-click setup, keeping the program that runs this (a release's).

    From the program the desktop shortcut is made too (to the program); from source, no shortcut."""
    script = setup_script(tools_dir)
    if script is None:
        raise RuntimeError(f"There is no one-click setup with {tools_dir} (Windows\\setup.bat, setup_uv.sh), so the tools "
                           f"can't be set up from here. Set up each tool with Set up environment… instead.")
    frozen = is_frozen() if frozen is None else frozen
    args = ["--keep-exe", "--no-launch"] + ([] if frozen else ["--no-shortcut"])
    return [setup_script_argv(script, Path(tools_dir), *args)]


# an update of a clone, step by step (#1280)
UPDATE_TITLE = "Update AstroProc"


def update_clone_job(tools_dir: Path, window_too: bool = False, frozen: bool | None = None) -> Job:
    """The job that updates a git clone: the new code, then every tool's environment. A pull that isn't a plain step
    forward changes nothing and fails, so setup doesn't run. window_too: AstroProc's own environment and program as
    well, where a running program can be replaced (Linux); elsewhere they come after it (window_setup)."""
    before = [["git", "pull", "--ff-only"]]
    if window_too:
        before.append([*window_setup(tools_dir, [], frozen), "--no-launch"])
    return Job(tool=SETUP_ALL, command=SETUP_ALL, root=str(tools_dir), title=UPDATE_TITLE, before=before, env={"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"})


def window_setup(tools_dir: Path, pids: list[int], frozen: bool | None = None) -> list[str]:
    """After such an update changed the window itself: the setup command that waits until the running AstroProc has
    ended, sets its environment up, builds the program again when this copy runs one, and starts AstroProc. Run it in
    a terminal, from the tools folder."""
    script = setup_script(tools_dir)
    if script is None:
        raise RuntimeError(f"There is no one-click setup with {tools_dir}. Run setup yourself to finish the update.")
    frozen = is_frozen() if frozen is None else frozen
    return setup_script_argv(script, Path(tools_dir), "--only", "astrogui", "--no-shortcut",
                             *([] if frozen else ["--no-exe"]), *(x for p in pids for x in ("--after", str(p))))


def tools_without_venv(tools) -> list[Tool]:
    """The tools that have no .venv of their own (and no Python chosen for them in AstroProc settings)."""
    return [t for t in tools if t.package and (t.launcher is None or t.launcher.kind not in ("venv", "custom"))]


def offer_setup_all(tools, tools_dir: Path, frozen: bool | None = None) -> list[Tool]:
    """The tools "Set up all tools" would set up, when AstroProc should offer it as it starts: only the program
    (a downloaded release has no environments yet, and maybe no Python), and only with the one-click setup here."""
    frozen = is_frozen() if frozen is None else frozen
    if not frozen or setup_script(tools_dir) is None:
        return []
    return tools_without_venv(tools)


def setup_steps(tool: Tool) -> list[list[str]]:
    """Create the tool's .venv and install its requirements: with the one-click setup when this copy has it (it
    needs no Python on the computer), else with the computer's Python and pip."""
    script = setup_script(tool.folder.parent)
    if script is not None:
        return [setup_script_argv(script, tool.folder, "--only", tool.folder.name, "--keep-exe", "--no-launch",
                                  "--no-shortcut")]
    return pip_setup_steps(tool)


def pip_setup_steps(tool: Tool) -> list[list[str]]:
    """Create the tool's .venv and install its requirements."""
    vp = venv_python(tool.folder)
    steps: list[list[str]] = []
    if not vp.exists():
        py = system_python()
        if not py:
            raise RuntimeError("No Python 3 found. Install Python 3.13 (64-bit) from python.org first.")
        steps.append(py + ["-m", "venv", ".venv"])
    steps.append([str(vp), "-m", "pip", "install", "--upgrade", "pip"])
    # the tool's lock file when it has one: the versions setup_all.py installs too (#240)
    for name in ("requirements.lock", "requirements.txt"):
        if (tool.folder / name).exists():
            steps.append([str(vp), "-m", "pip", "install", "-r", name])
            break
    return steps


def quote_cmd(argv: list[str]) -> str:
    def q(a: str) -> str:
        return f'"{a}"' if (not a or any(c in a for c in ' \t&()[]{}^=;!\'+,`~')) else a
    return " ".join(q(a) for a in argv)


# A tool's title by folder name ("planetproc" -> "Planetary processing"), filled in by the window when it finds
# the tools, so a run is named the way the tool list names it.
TOOL_TITLES: dict[str, str] = {}


# --------------------------------------------------------------------------- events
_FROM = re.compile(r"--from\s+(\"[^\"]+\"|\S+)")
_RESUME = re.compile(r"[;,.]?\s*(?:then\s+)?(?:resume|continue)\s+with:\s*", re.IGNORECASE)
_TOKEN = re.compile(r'"[^"]*"|\S+')
SWITCHES = {"--review", "--gear-confirmed", "--overwrite", "--json", "--offline"}


def _command_end(text: str) -> int:
    """Where the command line at the start of `text` ends: the tool's name and command ("deepskyproc run", or
    "<python> -m deepskyproc run" as the tools write it since #122), then its flags and their values (a flag's value
    may be quoted); a bare "--", a word after a value or a switch, or the end stops it."""
    toks = [m.group(0) for m in _TOKEN.finditer(text)]
    head = 3 if len(toks) > 1 and toks[1] == "-m" else 1     # the index of the command word
    pos, prev = 0, None
    for i, m in enumerate(_TOKEN.finditer(text)):
        tok = m.group(0)
        if i <= head or (tok.startswith("--") and tok != "--") or (
                prev is not None and prev.startswith("--") and prev not in SWITCHES and not tok.startswith("--")):
            pos, prev = m.end(), tok if i > head else None
            continue
        break
    return pos


def review_text(message: str) -> str:
    """A review_needed message for the window: without its command line ("then resume with: deepskyproc run
    --root ... --from calibrate", a gear check's "continue with: … --gear-confirmed"), which the window's Continue
    does instead, keeping what the tool says after it (deepskyproc's calibration check), with a capital."""
    t = (message or "").strip()
    m = _RESUME.search(t)
    if m:
        head, rest = t[:m.start()].rstrip(), t[m.end():]
        tail = rest[_command_end(rest):].strip().lstrip("-").strip()
        if head.lower().endswith("anyway"):               # a gear check: "to use this gear anyway, continue with: …"
            head += ", press Continue"
        t = head.rstrip(";,: ")
        if tail:
            t = (t + ("" if t[-1:] in ".!?" else ".") + " " if t else "") + tail[:1].upper() + tail[1:]
    t = t.replace("another --gear-setup", "another gear setup").strip().rstrip(";,: ")
    if t and t[-1] not in ".!?)":
        t += "."
    return t[:1].upper() + t[1:]


def parse_resume(message: str, stage: str | None, stages: list[str], review_points: list[str]):
    """(next stage, keep pausing) from a review_needed message such as
    '..., then resume with: deepskyproc run --root "X" --from calibrate --review'."""
    m = _FROM.search(message or "")
    nxt = m.group(1).strip('"') if m else None
    if nxt is None and stage in stages:
        i = stages.index(stage)
        nxt = stages[i + 1] if i + 1 < len(stages) else None
    if m:
        review = "--review" in message[m.end():] or "--review" in message
    else:
        review = bool(nxt and any(stages.index(r) >= stages.index(nxt) for r in review_points
                                  if r in stages and nxt in stages and r != stages[-1]))
    return nxt, review


def _paths_in(obj) -> list[str]:
    out: list[str] = []
    if isinstance(obj, str):
        if ("/" in obj or "\\" in obj) and len(obj) < 1000:
            out.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            out += _paths_in(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out += _paths_in(v)
    return out


# A warning's items follow it in the log, one line each, starting with this. The progress panel shows
# them as sub-bullets under the warning.
WARN_ITEM = "WARNING:  - "


class EventTracker:
    """Follows one job's events: stages, progress, sessions, review, outputs. Qt-free."""

    def __init__(self, job: Job, stages: list[str], review_points: list[str]):
        self.job = job
        self.stages = list(stages)
        self.review_points = list(review_points)
        self.stage_state: dict[str, str] = {s: "pending" for s in self.stages}   # pending|running|done|skipped
        self.ever_done: set[str] = set()     # stages done in any session of the run, shown as done at its end (#1259)
        self.stage: str | None = None
        self.session: str | None = None
        self.done = 0
        self.total: int | None = None
        self.message = ""
        self.review = False
        self.stage_t0: float | None = None   # when the running stage started (time.monotonic), for the stage watch
        self.held_in_stage = 0.0             # seconds the running stage spent paused by the user (#235)
        self.out = ""                        # the folder that the run said it writes to (run_start)
        self.flag = ""                       # the running stage has run far longer than usual (#229)
        if job.command == "run" and job.start_stage in self.stages:
            for s in self.stages[:self.stages.index(job.start_stage)]:
                self.stage_state[s] = "skipped"
        elif job.command in self.stages:
            for s in self.stages:
                self.stage_state[s] = "skipped" if s != job.command else "pending"

    def stage_elapsed(self) -> float | None:
        """Seconds the running stage has been going, leaving out the time it was paused (#235)."""
        if self.stage_t0 is None:
            return None
        return time.monotonic() - self.stage_t0 - self.held_in_stage

    def _add_outputs(self, outputs):
        for p in _paths_in(outputs):
            if p not in self.job.outputs:
                self.job.outputs.append(p)
            if p.lower().endswith(IMAGE_EXT) and p not in self.job.images:
                self.job.images.append(p)

    def handle(self, ev: dict) -> str | None:
        """Update from one event; returns a line for the log (or None)."""
        kind = ev.get("event", "")
        if ev.get("session"):
            self.session = ev["session"]
        name = self._HANDLERS.get(kind)
        return getattr(self, name)(ev) if name else None

    def _on_run_start(self, ev: dict) -> str:
        self.out = str(ev.get("out") or "")
        if ev.get("stages"):
            for s in ev["stages"]:
                if s not in self.stage_state:
                    self.stages.append(s)
                    self.stage_state[s] = "pending"
            for s in self.stages:
                if s not in ev["stages"] and self.stage_state.get(s) == "pending":
                    self.stage_state[s] = "skipped"
        n = len(ev.get("sessions") or [])
        return f"Run started: {' -> '.join(ev.get('stages') or [])}" + (f"  ({n} sessions)" if n else "")

    def _on_session_start(self, ev: dict) -> str:
        name = ev.get("session") or ev.get("source") or "?"
        if ev.get("out"):
            self.job.sessions[name] = ev["out"]
        # a new session goes through the stages again
        for s in self.stages:
            if self.stage_state.get(s) == "done":
                self.stage_state[s] = "pending"
        return f"### {name}" + (f"  ->  {ev['out']}" if ev.get("out") else "")

    def _on_session_done(self, ev: dict) -> str:
        st = ev.get("status", "")
        return f"    {ev.get('session') or self.session or ''}: {st}"

    def _on_stage_start(self, ev: dict) -> str:
        self.stage = ev.get("stage")
        self.stage_t0 = time.monotonic()
        self.held_in_stage = 0.0
        self.flag = ""
        if self.stage:
            self.stage_state[self.stage] = "running"
            if self.stage not in self.stages:
                self.stages.append(self.stage)
        self.done, self.total = 0, ev.get("total")
        self.message = ""
        return f"== {self.stage}" + (f" ({self.total})" if self.total else "")

    def _on_progress(self, ev: dict) -> None:
        self.done = ev.get("done") or 0
        self.total = ev.get("total")
        self.message = ev.get("message") or ""
        return None

    def _on_message(self, ev: dict) -> str:
        lvl = ev.get("level", "info")
        if lvl == "warning":
            self.job.warnings += 1
            items = ev.get("items") if isinstance(ev.get("items"), list) else []
            return "\n".join([f"WARNING: {ev.get('message', '')}"] + [f"{WARN_ITEM}{i}" for i in items])
        return ev.get("message", "")

    def _record_stage_seconds(self, st: str, ev: dict) -> None:
        """Keep a finished stage's time, less the time it was paused (#235)."""
        secs = ev.get("seconds")
        if not isinstance(secs, (int, float)) and self.stage_t0 is not None:
            secs = time.monotonic() - self.stage_t0
        if isinstance(secs, (int, float)):
            secs -= self.held_in_stage       # a pause isn't the stage's time (#235)
        if isinstance(secs, (int, float)) and secs > 0:
            self.job.stage_seconds.setdefault(st, []).append(round(float(secs), 2))

    def _on_stage_done(self, ev: dict) -> str:
        st = ev.get("stage") or self.stage
        if st:
            self.stage_state[st] = "done"
            self.ever_done.add(st)
            self._record_stage_seconds(st, ev)
        self.stage_t0 = None
        self.held_in_stage = 0.0
        self.flag = ""
        self._add_outputs(ev.get("outputs"))
        self.done = self.total or self.done
        return f"   {st} done"

    def _on_review_needed(self, ev: dict) -> str:
        self.review = True
        msg = ev.get("message", "")
        self.job.review_message = msg
        nxt, rv = parse_resume(msg, ev.get("stage") or self.stage, self.stages, self.review_points)
        self.job.resume_from, self.job.resume_review = nxt, rv
        self.job.resume_gear_confirmed = "--gear-confirmed" in msg
        self._add_outputs(ev.get("outputs"))
        return f"PAUSED FOR REVIEW: {msg}"

    def _on_run_done(self, ev: dict) -> str:
        self._add_outputs(ev.get("outputs"))
        # a later session (the combined result) went through only its own stages; at the end, every stage done in
        # any session shows as done, not as never run (#1259)
        for s in self.ever_done:
            if self.stage_state.get(s) == "pending":
                self.stage_state[s] = "done"
        return f"Run finished: {ev.get('status', '')}"

    def _on_error(self, ev: dict) -> str:
        self.job.error = ev.get("message", "")
        if ev.get("traceback"):                       # a crash: keep its trace for the banner and bug report
            self.job.traceback = str(ev["traceback"])
            self.job.crash_file = str(ev.get("crash_file") or "")
        return f"ERROR{' in ' + ev['stage'] if ev.get('stage') else ''}: {ev.get('message', '')}"

    def _on_tool_done(self, ev: dict) -> str:
        """Tool-specific events (planetproc's capture_done ...)."""
        kind = ev.get("event", "")
        self._add_outputs({k: v for k, v in ev.items() if k not in ("event", "tool", "time")})
        return f"   {kind}: {ev.get('status') or ''} {ev.get('output') or ''}".rstrip()

    # each event's handler; unknown events add nothing to the log
    _HANDLERS = {"run_start": "_on_run_start", "session_start": "_on_session_start",
                 "session_done": "_on_session_done", "stage_start": "_on_stage_start", "progress": "_on_progress",
                 "message": "_on_message", "stage_done": "_on_stage_done", "review_needed": "_on_review_needed",
                 "run_done": "_on_run_done", "error": "_on_error", "capture_done": "_on_tool_done",
                 "done": "_on_tool_done"}

    @property
    def fraction(self) -> float | None:
        if self.total:
            return max(0.0, min(1.0, self.done / self.total))
        return None


def status_for_exit(code: int | None, cancelled: bool) -> str:
    if cancelled:
        return STATUS_CANCELLED
    return {0: STATUS_DONE, 1: STATUS_NOTHING, 3: STATUS_PAUSED}.get(code, STATUS_FAILED)


def write_config(job: Job, folder: Path) -> str | None:
    if not job.config:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / "config.json"
    p.write_text(json.dumps(job.config, indent=2) + "\n", encoding="utf-8")
    return str(p)


