"""Checks AstroProc's Qt-free core against a fake tool and (if given) the real tools.

    python tests/core_check.py [REAL_TOOLS_DIR]
"""
import dataclasses
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")

from astrogui.core import discovery, jobs, profiles, runner, state  # noqa: E402
from astrogui.core.helpparse import parse_help  # noqa: E402,F401  (import check)

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


# ---------------------------------------------------------------- tools dir: fake + real
tools_dir = Path(tempfile.mkdtemp(prefix="tools_")) / "_tools"
tools_dir.mkdir()
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools_dir / "fakeproc")
real = Path(sys.argv[1]) if len(sys.argv) > 1 else None
if real:
    for d in real.iterdir():
        if d.is_dir():
            shutil.copytree(d, tools_dir / d.name, ignore=shutil.ignore_patterns("__pycache__", ".venv"))
(tools_dir / "astrogui").mkdir()      # must be skipped
library = tools_dir.parent

tools = {t.name: t for t in discovery.discover(tools_dir, force=True)}
check("astrogui" not in tools, "astrogui folder is not a tool")
fake = tools["fakeproc"]
check(fake.ok, f"fakeproc probed ({fake.error})")
check(fake.stages == ["inventory", "calibrate", "stack", "finish"], "fakeproc stages")
check(fake.review_points == ["inventory", "stack"], "fakeproc review points")
opts = {o.flag: o for o in fake.options["run"]}
check(set(opts) >= {"--target", "--night", "--mode", "--fail", "--root", "--review", "--from"}, "fake run options parsed")
check(opts["--target"].repeatable and opts["--target"].kind == "dir", "--target is a repeatable folder")
check(opts["--mode"].choices == ["fast", "slow"], "--mode choices")
check(opts["--fail"].kind == "switch", "--fail is a switch")
check(opts["--root"].required, "--root required")
check("inventory" in fake.options, "stage command options parsed")
check([d["name"] for d in fake.extra_commands] == ["plan"] and fake.extra("plan")["title"] == "Plan a night",
      "extra command listed")
check({o.flag for o in fake.options.get("plan", [])} >= {"--designation", "--days", "--root"}, "extra command options parsed")
check(not fake.root_required("plan") and fake.root_required("run"), "root optional for the extra command")
check(any(s.get("choices") == ["mean", "median"] for s in fake.settings), "setting choices passed through")
check(fake.setting_flags == {"--method": "stack.method"},
      f"an option that sets one setting is known as one, a setting the tool doesn't list left out ({fake.setting_flags})")

# a tool with no .venv whose fallback Python lacks its requirements is flagged before any run
_req = tools_dir / "fakeproc" / "requirements.txt"
# (a package this Python has, whatever it is: astrogui's own .venv has no numpy or OpenCV)
from importlib.metadata import distributions  # noqa: E402
_here = next(d.metadata["Name"] for d in distributions() if d.metadata["Name"])
_req.write_text(f"{_here}\nnot-a-real-package-xyz>=1\n", encoding="utf-8")
_gone = discovery.missing_packages([sys.executable], tools_dir / "fakeproc")
check(_gone == ["not-a-real-package-xyz"], f"only the missing requirement is reported ({_gone})")
_req.write_text("", encoding="utf-8")
check(discovery.missing_packages([sys.executable], tools_dir / "fakeproc") == [], "nothing missing when requirements are met")
_req.write_text("not-a-real-package-xyz>=1\n", encoding="utf-8")
_t = discovery.probe("fakeproc", tools_dir / "fakeproc", "fakeproc",
                     discovery.resolve_launcher(tools_dir / "fakeproc", "fakeproc"))
check(not _t.ok and "no .venv" in (_t.error or "") and "not-a-real-package-xyz" in (_t.error or "")
      and "Set up environment" not in (_t.error or ""),
      f"tool without .venv and missing packages is flagged, the fix left to the Run tab's box: {_t.error}")
_req.unlink()

# choosing what to process: the tool's list command and --only (the Run tab's Choose... button)
from astrogui.core import choose  # noqa: E402
spec = choose.choose_spec(fake, "run")
check(spec is not None and spec["option"] == "--only" and choose.choose_spec(fake, "plan") is None,
      "choose offered for run, not for the extra command")
got = {}
lr = choose.ListRun(fake, spec, str(tools_dir), {"stack": {"sigma": 2.0}},
                    on_progress=lambda t: got.setdefault("progress", t),
                    on_done=lambda items, err: got.update(items=items, err=err))
lr.start()
check(lr.wait(60) and got.get("err") is None and [i["id"] for i in got.get("items") or []]
      == ["M1", "M1/2026-01-01", "M1/2026-01-02", "M2", "M2/2026-02-01"], f"list run: {got}")
check("reading dates" in (got.get("progress") or ""), "list progress passed on")
items = got.get("items") or []
check(choose.leaves(items) == ["M1/2026-01-01", "M1/2026-01-02", "M2/2026-02-01"], "leaves")
check(choose.default_ticks(items) == {"M1/2026-01-01", "M1/2026-01-02"}, "an unticked item starts unticked")
check(choose.collapse(items, {"M1/2026-01-01", "M1/2026-01-02", "M2/2026-02-01"}) == ["M1", "M2"]
      and choose.collapse(items, {"M1/2026-01-02", "M2/2026-02-01"}) == ["M1/2026-01-02", "M2"]
      and choose.collapse(items, set()) == [], "collapse names whole parents")
check(choose.expand(items, ["M1", "m2/2026-02-01"]) == {"M1/2026-01-01", "M1/2026-01-02", "M2/2026-02-01"},
      "expand ids to leaves (any case)")
check(choose.summary(items, {"M1/2026-01-02"}) == "1 of 3 nights ticked", "summary")
bad = {}
lr2 = choose.ListRun(fake, spec, str(tools_dir / "nope"), None, on_done=lambda i, e: bad.update(items=i, err=e))
lr2.start()
check(lr2.wait(60) and bad.get("items") is None and "folder not found" in (bad.get("err") or ""),
      f"list error reported ({bad})")
ja = jobs.build_args(jobs.Job(tool="fakeproc", root="E:/Lib", options={"--only": ["M1/2026-01-02", "M2"]}), fake)
check(ja.count("--only") == 2 and "M1/2026-01-02" in ja and "M2" in ja, f"--only passed per id ({ja})")

# cache: second discover comes from cache, and a code change invalidates it
t2 = discovery.discover(tools_dir)
check(any(t.name == "fakeproc" and t.ok for t in t2), "cached discovery")
fp1 = discovery.fingerprint(tools_dir)
(tools_dir / "fakeproc" / "fakeproc" / "extra.py").write_text("# changed\n")
check(discovery.fingerprint(tools_dir) != fp1, "editing a tool changes the fingerprint")
(tools_dir / "sharedcore" / "sharedcore").mkdir(parents=True)
(tools_dir / "sharedcore" / "sharedcore" / "__init__.py").write_text("x = 1\n")
fp2 = discovery.fingerprint(tools_dir)
check("sharedcore" not in {t[0] for t in discovery.find_tool_folders(tools_dir)}, "shared code folder is not a tool")
(tools_dir / "sharedcore" / "sharedcore" / "__init__.py").write_text("x = 22\n")
check(discovery.fingerprint(tools_dir) != fp2, "editing shared code (astrocore) changes the fingerprint")

# ---------------------------------------------------------------- command line
job = jobs.Job(tool="fakeproc", root=str(library), review=True, workers=2,
               options={"--target": [str(library / "M42"), str(library / "M31")], "--mode": "fast",
                        "--fail": False, "--nonexistent": "x"},
               extra='--night 2026-11-01', config={"stack": {"sigma": 2.5}})
args = jobs.build_args(job, fake, "C:/cfg.json")
check(args[:3] == ["run", "--root", str(library)], "args start with run --root")
check("--review" in args and "--json" in args and args.count("--target") == 2, "review, json, repeated target")
check("--nonexistent" not in args and "--fail" not in args, "unsupported/false options left out")
check(args[args.index("--workers") + 1] == "2" and "--config" in args, "workers and config")
check(args[-3:] == ["--night", "2026-11-01", "--json"], "extra arguments before --json")
for typed, words in (                               # quotes round a word or an option's value; elsewhere they are letters (#1621)
        (r'run --root="D:\My Photos" --x', ["run", r"--root=D:\My Photos", "--x"]),
        (r'--root="D:\Photos"', [r"--root=D:\Photos"]),
        (r"--root='/data/my photos'", ["--root=/data/my photos"]),
        (r'"--root=D:\My Photos"', [r"--root=D:\My Photos"]),
        (r'"D:\My Photos"\M31 x', [r"D:\My Photos\M31", "x"]),
        (r"--root D:\O'Brien\Photos --x", ["--root", r"D:\O'Brien\Photos", "--x"]),
        (r"--root=D:\O'Brien\Photos", [r"--root=D:\O'Brien\Photos"]),
        ("""--set a="b c" """, ["--set", 'a="b', 'c"']),
        ('--night= ""', ["--night=", ""]), ("  ", []), ("", [])):
    check(discovery.split_command(typed) == words, f"{typed!r} is {words}")
check(discovery.split_command(shlex.quote("--note=it's here")) == ["--note=it's here"], "what the command line passes on is read back")
for typed in ('--root "D:\\My', "--root='x", '"a" "'):
    try:
        check(discovery.split_command(typed) is None, f"{typed!r} isn't read")
    except ValueError as e:
        check(str(e) == "No closing quotation", f"{typed!r}: {e}")
check(discovery.split_command(r'--target "D:\Astro\M 42" --x') == [r"--target", r"D:\Astro\M 42", "--x"],
      "Windows paths survive splitting")

# ---------------------------------------------------------------- resume parsing
nxt, rv = jobs.parse_resume('x, then resume with: deepskyproc run --root "E:\\A B" --from calibrate --review',
                            "inventory", ["inventory", "calibrate", "stack", "integrate", "finish"], ["inventory", "stack"])
check((nxt, rv) == ("calibrate", True), "resume parsed from message")
nxt, rv = jobs.parse_resume("check it", "stack", ["inventory", "calibrate", "stack", "integrate", "finish"],
                            ["inventory", "stack"])
check((nxt, rv) == ("integrate", False), "resume derived from stage")


# ---------------------------------------------------------------- keeping the computer awake (#26)
from astrogui.core import awake  # noqa: E402


class _K32:
    def __init__(self, ok=1):
        self.calls, self.ok = [], ok

    def SetThreadExecutionState(self, flags):  # noqa: N802 (the Windows name)
        self.calls.append(flags)
        return self.ok


k = _K32()
a = awake.Awake("win32", kernel32=k)
check(a.hold() == "" and a.held and k.calls == [awake.ES_CONTINUOUS | awake.ES_SYSTEM_REQUIRED],
      "Windows: a run asks the system to stay awake")
a.release()
a.release()
check(not a.held and k.calls[1:] == [awake.ES_CONTINUOUS], "and lets go once when it ends")
check("refused" in awake.Awake("win32", kernel32=_K32(0)).hold(), "Windows saying no is reported")


class _Proc:
    def __init__(self, argv, quits=False):
        self.argv, self.quits, self.returncode, self.ended = argv, quits, (1 if quits else None), False

    def poll(self):
        return self.returncode

    def terminate(self):
        self.ended, self.returncode = True, 0

    def wait(self, t=None):
        return self.returncode

    def kill(self):
        self.ended = True


made = []
mac = awake.Awake("darwin", popen=lambda argv, **kw: made.append(_Proc(argv)) or made[-1], which=lambda n: "/usr/bin/" + n,
                  settle_s=0.05)
check(mac.hold() == "" and made[-1].argv[:3] == ["caffeinate", "-i", "-w"] and made[-1].argv[3] == str(os.getpid()),
      "macOS: caffeinate holds it, for as long as AstroProc runs")
mac.release()
check(made[-1].ended and not mac.held, "and is stopped when the run ends")
lin = awake.Awake("linux", popen=lambda argv, **kw: made.append(_Proc(argv)) or made[-1], which=lambda n: n, settle_s=0.05)
check(lin.hold("a test") == "" and made[-1].argv[0] == "systemd-inhibit" and "--why=a test" in made[-1].argv,
      "Linux: systemd-inhibit holds it")
lin.release()
check(made[-1].ended, "and is stopped")
no_tool = awake.Awake("linux", which=lambda n: None)
check("isn't on this computer" in no_tool.hold() and not no_tool.held, "without systemd-inhibit nothing is held, and says why")
quick = awake.Awake("linux", popen=lambda argv, **kw: _Proc(argv, quits=True), which=lambda n: n, settle_s=0.05)
check("stopped at once" in quick.hold() and not quick.held, "a helper that fails at once (no logind) is reported")

held_by_jobs = []


class _Stand:
    def __init__(self):
        self.held = False

    def hold(self, why="x"):
        self.held = True
        held_by_jobs.append("hold")
        return "a test says no" if len(held_by_jobs) == 1 else ""

    def release(self):
        held_by_jobs.append("release")


runner.AWAKE = _Stand


# ---------------------------------------------------------------- ids
many = [jobs.Job(tool="fakeproc").id for _ in range(3000)]          # (four random digits gave dozens of pairs here)
check(len(set(many)) == len(many), f"runs made in the same second have ids of their own ({len(many) - len(set(many))} pairs)")
check(jobs.Job.from_dict({"tool": "fakeproc", "id": "20260101-120000-1a2b"}).id == "20260101-120000-1a2b",
      "a saved run keeps the shorter id it was made with")

# ---------------------------------------------------------------- running
def run(job, tool):
    events, texts = [], []
    jp = runner.JobProcess(job, tool, on_event=events.append, on_text=lambda s, e: texts.append((s, e)))
    jp.start()
    jp.wait(60)
    return jp, events, texts


j1 = jobs.Job(tool="fakeproc", root=str(library), review=True, config={"stack": {"sigma": 2.5}})
jp, ev, tx = run(j1, fake)
check(j1.status == "paused" and j1.exit_code == 3, f"paused at first review ({j1.status}, {j1.exit_code})")
check((j1.resume_from, j1.resume_review) == ("calibrate", True), f"resume from calibrate with review ({j1.resume_from})")
check(any('config seen: {"stack": {"sigma": 2.5}}' in s for s, e in tx), "config file reached the tool")
check(jp.tracker.stage_state["inventory"] == "done", "inventory marked done")
check(Path(j1.log_path).exists() and "@ {" in Path(j1.log_path).read_text(), "log written with events")
check(held_by_jobs[:2] == ["hold", "release"], f"a job holds the computer awake while it runs, and lets go ({held_by_jobs})")
check("couldn't keep it awake here (a test says no)" in Path(j1.log_path).read_text(),
      "where it can't, the run's log says so")
check(j1.sessions.get("Fake 2026-11-01", "").endswith("2026-11-01"), "session folder recorded")

j2 = j1.continuation()
jp, ev, tx = run(j2, fake)
check(j2.status == "paused" and j2.resume_from == "finish", f"second pause after stack ({j2.status}, {j2.resume_from})")
check(jp.tracker.stage_state["inventory"] == "skipped", "earlier stages shown as skipped")
check(j2.warnings == 1, "warning counted")
j3 = j2.continuation()
jp, ev, tx = run(j3, fake)
check(j3.status == "done" and j3.exit_code == 0, f"finished ({j3.status})")
check(any(p.endswith("finish.jpg") for p in j3.images), "finished image collected")

j4 = jobs.Job(tool="fakeproc", root=str(library), options={"--fail": True})
run(j4, fake)
check(j4.status == "failed" and j4.exit_code == 4 and "blew up" in j4.error, f"failure reported ({j4.error})")

j5 = jobs.Job(tool="fakeproc", command="stack", root=str(library))
jp, ev, tx = run(j5, fake)
check(j5.status == "done" and jp.tracker.stage_state["inventory"] == "skipped", "single stage command")

j6 = jobs.Job(tool="fakeproc", command="plan", options={"--designation": "C2099 Z9", "--days": "3"},
              title_of_command="Plan a night")
a6 = jobs.build_args(j6, fake)
check(a6[:1] == ["plan"] and "--designation" in a6 and "--root" not in a6 and a6[-1] == "--json", f"plan args {a6}")
check(j6.describe() == "fakeproc: Plan a night", f"plan described ({j6.describe()})")
jobs.TOOL_TITLES["fakeproc"] = "Fake processing"
j7 = jobs.Job(tool="fakeproc", command="run", root="/lib/Astrophotography", start_stage="stack", review=True)
check(j7.describe() == "Fake processing, from stack · Astrophotography"
      and j7.describe(long=True) == "Fake processing, from stack (fakeproc) pausing at review points in /lib/Astrophotography",
      f"a run is named by the tool's title, its folder last ({j7.describe()!r} / {j7.describe(long=True)!r})")
check(jobs.review_text('check stack, then resume with: fakeproc run --root "X" --from finish --review') == "Check stack."
      and jobs.review_text("look at catalog.csv; then resume with: x") == "Look at catalog.csv."
      and jobs.review_text("All fine") == "All fine.", "a review message loses its command-line instruction")
jobs.TOOL_TITLES.clear()
j6.root = str(library)
jp, ev, tx = run(j6, fake)
check(j6.status == "done" and (library / "_processed" / "_plans" / "C2099 Z9" / "plan.txt").exists(), "plan ran")

# gear: the setup chosen in the Run tab goes to every run; a gear-check pause continues confirmed
check("--gear-setup" not in jobs.build_args(j6, fake), "no --gear-setup for a command without it")
args = jobs.build_args(jobs.Job(tool="fakeproc", root=str(library)), fake)
check(args[args.index("--gear-setup") + 1] == "auto", f"--gear-setup auto by default ({args})")
j7 = jobs.Job(tool="fakeproc", root=str(library), gear_setup="Wrong")
jp, ev, tx = run(j7, fake)
check(j7.status == "paused" and j7.resume_from == "calibrate" and j7.resume_gear_confirmed,
      f"gear check pauses ({j7.status}, {j7.resume_from}, {j7.resume_gear_confirmed})")
j8 = j7.continuation()
check(j8.gear_setup == "Wrong" and j8.gear_confirmed and "--gear-confirmed" in jobs.build_args(j8, fake),
      "continuing keeps the setup and confirms it")
jp, ev, tx = run(j8, fake)
check(j8.status == "done" and any("gear Wrong confirmed=True" in s for s, e in tx), f"confirmed run finished ({j8.status})")

# site: a picked name goes to --site-name; Auto and blank add nothing; it survives a continuation
a_site = jobs.build_args(jobs.Job(tool="fakeproc", root=str(library), site_name="Camp"), fake)
check(a_site[a_site.index("--site-name") + 1] == "Camp", f"--site-name passed ({a_site})")
check("--site-name" not in jobs.build_args(jobs.Job(tool="fakeproc", root=str(library), site_name="auto"), fake)
      and "--site-name" not in jobs.build_args(jobs.Job(tool="fakeproc", root=str(library)), fake), "auto adds no --site-name")
check(jobs.Job(tool="fakeproc", root=str(library), site_name="Camp").continuation().site_name == "Camp", "continuation keeps the site")

# ---------------------------------------------------------------- Cancel while the tool is starting (#487)
# Cancel that lands after the runner's last check but before the process exists found nothing to stop, and
# the tool ran to the end. Here Popen presses Cancel itself, which is that moment exactly.
j7 = jobs.Job(tool="fakeproc", root=str(library), env={"FAKEPROC_SLOW": "inventory=30"})
jp7 = runner.JobProcess(j7, fake)
_popen = runner.subprocess.Popen


pressed = []


def popen_then_cancel(*a, **k):
    p = _popen(*a, **k)
    if not pressed:                        # the tool's start only, not the taskkill that the Cancel runs
        pressed.append(p)
        jp7.cancel()                       # self.proc isn't set yet: cancel() has no process to stop
    return p


def has_ended(p) -> bool:
    try:
        p.wait(10)                         # Windows may report the end a moment after the job's thread
        return True
    except subprocess.TimeoutExpired:
        return False


runner.subprocess.Popen = popen_then_cancel
try:
    t0 = time.time()
    jp7.start()
    ended = jp7.wait(20)
finally:
    runner.subprocess.Popen = _popen
check(ended and j7.status == "cancelled" and time.time() - t0 < 20,
      f"a Cancel while the tool is starting stops it ({j7.status}, {time.time() - t0:.1f} s)")
check(jp7.proc is not None and has_ended(jp7.proc),
      f"and its process has ended ({'none started' if jp7.proc is None else jp7.proc.poll()})")
log = Path(j7.log_path).read_text(encoding="utf-8") if j7.log_path else ""
check("Finished: cancelled (stopped with Cancel)" in log and "Finished: cancelled (exit" not in log,
      "a cancelled run's last line says Cancel, not the kill's exit code (#486)")

# ---------------------------------------------------------------- queue store
qs = state.QueueStore()
qs.save([j1, j2, j3, j4])
back = qs.load()
check([j.id for j in back] == [j1.id, j2.id, j3.id, j4.id] and back[0].resume_from == "calibrate", "queue saved and loaded")

# ---------------------------------------------------------------- profiles
sett = fake.settings
vals = {"stack.sigma": 2.5, "stack.use_flat": True, "finish.looks": ["natural", "hdr"], "gone.key": 1}
cfg = profiles.build_config(vals, sett, {"": {"_comment": "hi"}})
check(cfg == {"_comment": "hi", "stack": {"sigma": 2.5}, "finish": {"looks": ["natural", "hdr"]}},
      f"config keeps only changed, known keys ({cfg})")
check(profiles.parse_value("", "number|null") is None and profiles.parse_value("12", "number|null") == 12, "nullable")
check(profiles.parse_value("3", "float") == 3.0 and profiles.parse_value("4.0", "int") == 4, "numbers")
try:
    profiles.parse_value("[1,", "list")
    check(False, "bad list rejected")
except ValueError:
    check(True, "bad list rejected")

# a settings file checked before Import… uses it (#226)
spec = {s["key"]: s for s in sett}
check(all(profiles.check_value(v, spec[k]) == "" for k, v in
          [("general.workers", 3), ("general.workers", 3.0), ("stack.sigma", 2), ("stack.use_flat", False),
           ("finish.looks", ["hdr"]), ("finish.path", "anything"), ("finish.path", None), ("stack.method", "mean")]),
      "values that fit their settings pass (a whole float for a whole number, a number for a decimal one)")
why = {k: profiles.check_value(v, spec[k]) for k, v in [("general.workers", 2.5), ("stack.sigma", "three"),
                                                       ("stack.use_flat", 1), ("finish.looks", "hdr"),
                                                       ("stack.method", None)]}
check(all(why.values()) and "whole number" in why["general.workers"] and "true or false" in why["stack.use_flat"]
      and "not null" in why["stack.method"], f"values that don't fit are said in words ({why})")
flat, bad, unknown = profiles.check_config({"_tool": "fakeproc", "stack": {"sigma": "x", "_c": 1}, "gone": {"k": 1}},
                                           sett)
check(list(bad) == ["stack.sigma"] and unknown == ["gone.k"] and "stack._c" not in flat,
      "a file: what doesn't fit, and what the tool doesn't have; comments aren't settings")
exp = profiles.export_config(vals, sett, {"": {"_comment": "hi", "_tool": "old"}}, "fakeproc", "note")
check(exp == {"_tool": "fakeproc", "_exported": "note", "_comment": "hi", "stack": {"sigma": 2.5},
              "finish": {"looks": ["natural", "hdr"]}}, f"an exported file is the profile, marked with its tool ({exp})")

# ---------------------------------------------------------------- example settings files (#486)
# each tool's shipped example settings file isn't a profile; your copy under the real name is (#486)
with tempfile.TemporaryDirectory() as td:
    for t in ("astroplan", "cometproc", "eclipseproc", "lunarproc", "solarproc"):
        example = HERE.parent.parent / t / f"{t}_settings.example.json"
        mine = Path(td) / t
        mine.mkdir()
        shutil.copy(example, mine / example.name)
        tool = dataclasses.replace(fake, name=t, folder=mine)
        check(example.is_file() and tool.settings_files() == [], f"{t}: the example isn't offered as a profile")
        shutil.copy(example, mine / f"{t}_settings.json")
        check([f.name for f in tool.settings_files()] == [f"{t}_settings.json"],
              f"{t}: your copy, {t}_settings.json, is the tool's own profile")


# ---------------------------------------------------------------- the real tools
if real:
    for name in ("deepskyproc", "eclipseproc", "cometproc"):
        t = tools.get(name)
        check(t is not None and t.ok, f"{name} probed ({t.error if t else 'missing'})")
        if t and t.ok:
            o = {x.flag for x in t.options.get("run", [])}
            check({"--review", "--from", "--config", "--json"} <= o, f"{name} run has the shared options")
            print(f"     {name} {t.version}: stages {t.stages}, review {t.review_points}, "
                  f"{len(t.settings)} settings, run options: "
                  f"{[x.flag for x in t.options['run'] if x.flag not in ('--help',)]}")
            a = jobs.build_args(jobs.Job(tool=name, root="E:/Lib", review=True), t)
            print("     " + jobs.quote_cmd(t.argv(a)))
    p = tools.get("planetproc")
    check(p is not None and not p.ok and "info" in (p.error or ""), f"planetproc flagged as needing update: {p.error if p else ''}")
    c = tools.get("cometproc")
    if c and c.ok:
        example = c.folder / "cometproc_settings.example.json"
        lp = profiles.load_profile(example, c.settings)
        check(not lp.unknown, f"cometproc_settings.example.json keys all known (unknown: {lp.unknown})")
        print("     cometproc_settings.example.json ->", json.dumps(profiles.build_config(lp.values, c.settings, lp.comments)))
    for name, t in tools.items():
        for cmd, specs in t.options.items():
            for s in specs:
                if s.flag == "--from":
                    check(bool(s.choices), f"{name} {cmd} --from has choices")

# ---------------------------------------------------------------- positional files (#159)
from astrogui.core.helpparse import parse_help as _ph  # noqa: E402

FILE_HELP = """usage: planetproc file [-h] [--planet NAME] [--out DIR] [--json]
                       [--strength X]
                       FILE [FILE ...]

positional arguments:
  FILE                  a SER/AVI/MP4/MOV file, or image files of one burst

options:
  -h, --help            show this help message and exit
  --planet NAME         the planet
  --strength X          sharpening strength
"""
FIT_HELP = """usage: planetproc fit [-h] --planet NAME [--out FILE] [--name TEXT]
                      STACK RESULT

Measures one pair.

positional arguments:
  STACK                 the unsharpened stack (TIF/PNG)
  RESULT                the picture made from that stack by hand

options:
  -h, --help            show this help message and exit
  --planet NAME         the planet
  --name TEXT           a name for it
"""
fs = _ph(FILE_HELP)
pos = [o for o in fs if o.positional]
check([o.flag for o in fs][-1] == "FILE" and len(pos) == 1, f"file's FILE parsed, after the options ({[o.flag for o in fs]})")
check(pos and pos[0].kind == "file" and pos[0].required and pos[0].repeatable and pos[0].label == "Files",
      f"FILE [FILE ...] is a required file field for several files ({pos[0] if pos else None})")
check(pos and pos[0].hint == "A SER/AVI/MP4/MOV file, or image files of one burst", "the field's hint is the help")
fit = [o for o in _ph(FIT_HELP) if o.positional]
check([(o.flag, o.kind, o.required, o.repeatable, o.label) for o in fit]
      == [("STACK", "file", True, False, "Stack"), ("RESULT", "file", True, False, "Result")],
      f"fit's STACK and RESULT are two single file fields, in order ({fit})")
_opt = next((o for o in _ph(FILE_HELP.replace("FILE [FILE ...]", "[FILE]")) if o.positional), None)
check(_opt is not None and not _opt.required and not _opt.repeatable, "a bracketed positional is optional")


class _Cmd:
    def __init__(self, specs):
        self.options = {"file": specs}

    def supports(self, command, flag):
        return any(flag in o.flags for o in self.options.get(command, []))


_files = jobs.option_args(_Cmd(fs), "file", {"FILE": ["D:/a b/j_0300.ser", "D:/j_0301.ser"], "--planet": "Jupiter",
                                             "--strength": "0.8"})
check(_files == ["--planet", "Jupiter", "--strength", "0.8", "D:/a b/j_0300.ser", "D:/j_0301.ser"],
      f"the files come after the options, one argument each ({_files})")
_fit = jobs.option_args(_Cmd(_ph(FIT_HELP)), "file", {"STACK": "s.tif", "--planet": "Saturn", "RESULT": "r.png"})
check(_fit[-2:] == ["s.tif", "r.png"] and _fit[:2] == ["--planet", "Saturn"], f"STACK then RESULT, last ({_fit})")
check(jobs.option_args(_Cmd(fs), "file", {"NOPE": "x"}) == [], "a positional the command doesn't take is dropped")

# ---------------------------------------------------------------- PySide6 missing (#124)
from astrogui.ui.app import pyside_missing  # noqa: E402

for plat, frozen, want, never in (("win32", False, "setup.bat in the Windows folder", "setup.sh"),
                                  ("darwin", False, "setup.command in the macOS folder", "setup.bat"),
                                  ("linux", False, "./Linux/setup.sh", "setup.bat"),
                                  ("linux", True, "glibc 2.35", "setup"),
                                  ("win32", True, "Download it again", "glibc")):
    m = pyside_missing("No module named 'PySide6'", frozen=frozen, platform=plat)
    check(m.startswith("AstroProc needs PySide6: No module named 'PySide6'") and want in m and never not in m
          and "py -3" not in m and "pip" not in m,
          f"the PySide6 message fits {plat}{' (download)' if frozen else ''}: {want!r}")

# ---------------------------------------------------------------- a dropped folder (#27)
from astrogui.core.dropped import folder_from_drop  # noqa: E402

_dd = Path(tempfile.mkdtemp(prefix="drop_"))
(_dd / "a.fits").write_bytes(b"x")
check(folder_from_drop([str(_dd)]) == (str(_dd), ""), "a dropped folder is taken")
for _paths, _word in (([], "drop a folder"), ([str(_dd), str(_dd)], "one folder at a time"),
                      ([""], "on this computer"), ([str(_dd / "a.fits")], "is a file"),
                      ([str(_dd / "gone")], "can't be found")):
    _f, _why = folder_from_drop(_paths)
    check(_f == "" and _word in _why, f"a drop of {_paths!r} is refused: {_why}")

# ---------------------------------------------------------------- recent and favourite folders, recent targets (#30)
from astrogui.core import recent  # noqa: E402

_rd = Path(tempfile.mkdtemp(prefix="recent_"))
_fs = [str(_rd / f"n{i}") for i in range(12)]
for _f in _fs:
    Path(_f).mkdir()
_lst = []
for _f in _fs:
    _lst = recent.remember(_lst, _f)
check(_lst == list(reversed(_fs))[:recent.KEEP], "recent folders: newest first, ten kept")
_lst = recent.remember(_lst, _fs[5] + os.sep)
check(_lst[0] == _fs[5] + os.sep and len(_lst) == recent.KEEP and sum(recent.folder_key(x) == recent.folder_key(_fs[5])
      for x in _lst) == 1, "a folder used again moves to the top, once, whatever its spelling")
check(len(recent.remember(_fs, "x", keep=0)) == 13, "favourites (keep=0) are all kept")
check(recent.forget(_lst, _fs[5]) == _lst[1:] and recent.has(_lst, _fs[5]) and not recent.has([], _fs[5]),
      "forget and has")
check(recent.remember(_lst, "  ") == _lst, "an empty folder isn't remembered")
shutil.rmtree(_fs[11])
check(_fs[11] not in recent.existing(_lst) and _fs[10] in recent.existing(_lst), "a folder that's gone isn't offered")
_t = recent.remember(["M 42", "Jupiter"], "m  42", key=recent.target_key)
check(_t == ["m  42", "Jupiter"], "a target typed again in another spelling moves to the top, once")

print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
