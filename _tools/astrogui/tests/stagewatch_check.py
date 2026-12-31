"""A stage that runs far longer than usual is flagged, and stopped when the settings ask (#229).

    python tests/stagewatch_check.py

The core and the runner with a fake tool whose stack stage is made slow; the settings box with real Qt
(offscreen), skipped when PySide6 isn't installed.
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")

from astrogui.core import discovery, jobs, runner, stagewatch  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


# ---------------------------------------------------------------- usual times and the limit
hist = [("deepskyproc", {"stack": [100.0, 120.0], "finish": [10.0]}), ("planetproc", {"stack": [5.0]}),
        ("deepskyproc", {"stack": [110.0], "calibrate": []}), ("deepskyproc", None)]
u = stagewatch.usual_times("deepskyproc", hist)
check(u == {"stack": 110.0, "finish": 10.0}, f"usual times: each stage's median over earlier runs, this tool only ({u})")
many = [("t", {"s": [1.0] * 30 + [50.0] * 20})]
check(stagewatch.usual_times("t", many)["s"] == 50.0, "only the newest times count")
check(stagewatch.usual_times("t", []) == {}, "no earlier runs: nothing to go by")
check(stagewatch.limit(110.0) == 330.0 and stagewatch.limit(10.0) == stagewatch.MIN_SECONDS,
      "flagged past 3 times the usual time, and never before 2 minutes")
check(stagewatch.is_long(331, 110.0) and not stagewatch.is_long(329, 110.0) and not stagewatch.is_long(10 ** 6, None),
      "is it long: only with a usual time to go by")
text = stagewatch.long_text("stack", 400, 110, False)
check("6 min 40 s" in text and "1 min 50 s" in text and "3 times" in text and "Cancel run" in text,
      f"the warning names the time so far and the usual time ({text})")
check("stopping the run" in stagewatch.long_text("stack", 400, 110, True), "and says when AstroProc stops the run")

# ---------------------------------------------------------------- a run with a slow stage
base = Path(tempfile.mkdtemp(prefix="watch_"))
tools_dir = base / "_tools"
tools_dir.mkdir()
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools_dir / "fakeproc")
fake = {t.name: t for t in discovery.discover(tools_dir, force=True)}["fakeproc"]
lib = base / "Library"
lib.mkdir()
stagewatch.MIN_SECONDS = 0.3            # the test's stages take a fraction of a second


def run(slow: str, usual: dict | None, stop: bool):
    job = jobs.Job(tool="fakeproc", root=str(lib), env={"FAKEPROC_SLOW": slow} if slow else {})
    events = []
    jp = runner.JobProcess(job, fake, on_event=events.append, usual=usual, stop_long=stop, watch_every=0.05)
    jp.start()
    jp.wait(60)
    return job, jp, events


def flagged(events):
    return [e for e in events if e.get("event") == "message" and "times its usual" in (e.get("message") or "")]


job, jp, ev = run("", None, False)
check(job.status == "done" and set(job.stage_seconds) == {"inventory", "calibrate", "stack", "finish"}
      and all(len(v) == 1 and v[0] >= 0 for v in job.stage_seconds.values()),       # a quick stage rounds to 0.0 (#1581)
      f"each finished stage's time is kept with the run ({job.stage_seconds})")
check(job.again().stage_seconds == {} and job.again().long_stage == "", "Run again starts with no times")
usual = stagewatch.usual_times("fakeproc", [("fakeproc", job.stage_seconds)])

job, jp, ev = run("stack=1.5", usual, False)
f = flagged(ev)
check(len(f) == 1 and f[0]["stage"] == "stack" and f[0]["level"] == "warning",
      f"a stage far over its usual time is flagged once ({[e.get('message') for e in f]})")
check(job.status == "done" and "times its usual" in job.long_stage and job.warnings >= 2,
      f"and the run carries on to the end, with the warning counted ({job.status}, {job.warnings} warnings)")
check("times its usual" in Path(job.log_path).read_text(encoding="utf-8"), "the warning is in the log")
check(jp.tracker.flag == "", "the flag beside the bar goes when the stage ends")

job, jp, ev = run("stack=5", usual, True)
check(job.status == "cancelled" and "Stopped" in job.error and "stack" in job.error and len(flagged(ev)) == 1
      and "stopping the run" in flagged(ev)[0]["message"],
      f"with the setting on, the run is stopped there ({job.status}, {job.error})")
check("finish" not in job.stage_seconds, "and goes no further")

job, jp, ev = run("stack=1.0", {}, True)
check(job.status == "done" and not flagged(ev), "no earlier runs to go by: never flagged or stopped")

# ---------------------------------------------------------------- the setting (real Qt)
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed (the settings box)")
else:
    from astrogui.ui.dialogs import AppSettingsDialog

    app = QApplication.instance() or QApplication(sys.argv)
    dlg = AppSettingsDialog(str(lib), str(tools_dir), ["fakeproc"], {})
    check(not dlg.stop_long_stages() and "3 times" in dlg.stop_long.toolTip(), "Stop a long stage: off by default")
    dlg.stop_long.setChecked(True)
    check(dlg.stop_long_stages(), "ticked: on")
    check(AppSettingsDialog(str(lib), str(tools_dir), ["fakeproc"], {}, stop_long=True).stop_long_stages(),
          "the box shows the saved setting")

shutil.rmtree(base, ignore_errors=True)
print(("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
