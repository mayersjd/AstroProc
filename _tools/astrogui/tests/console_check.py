#!/usr/bin/env python3
"""The command line under the log (#214): a typed tool command becomes the Run tab's Job, and goes through the queue.

    python tests/console_check.py

With real Qt (offscreen) and the fake tool: what a line parses into (a job, AstroProc's own commands, or the
reason it can't run), tab completion, the history (Up and Down, kept between sessions), and the line in the
window: Enter queues, Shift+Enter starts it now, queue / continue / cancel / tools / help. Prints SKIP and
exits 0 when PySide6 isn't installed.
"""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ["ASTROGUI_NO_OPEN"] = "1"
os.environ.pop("ASTRO_GEAR", None)

try:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication, QMessageBox
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


app = QApplication.instance() or QApplication(sys.argv)


def wait(pred, timeout=60.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.02)
    return False


from astrogui.core import console, jobs  # noqa: E402

home = Path(os.environ["ASTROGUI_HOME"])
base = Path(tempfile.mkdtemp(prefix="console_"))
tools_dir = base / "_tools"
tools_dir.mkdir()
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools_dir / "fakeproc")
lib = base / "Library"
(lib / "night1").mkdir(parents=True)
(lib / "night1" / "a.raw").write_bytes(b"x" * 100)
(home / "settings.json").write_text(json.dumps({"tools_dir": str(tools_dir), "library": str(lib)}))

ASKED = []
QMessageBox.question = staticmethod(lambda *a, **k: ASKED.append(a[1]) or QMessageBox.StandardButton.Yes)
for n in ("critical", "warning", "information"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))

from astrogui.ui.main_window import MainWindow  # noqa: E402

w = MainWindow()
w.show()
check(wait(lambda: "fakeproc" in w.tools and not w._loading, 120), "the fake tool is found")
tools = w.tools
L = str(lib)


def typed(path):
    """A path as someone types it: in quotes when it has a space, where it would end otherwise. The temporary folder's
    path can have one (#1614)."""
    return f'"{path}"' if " " in str(path) else str(path)


Q = typed(L)


def p(text, root=""):
    return console.parse(text, tools, root)


# ---------------------------------------------------------------- parsing (no Qt)
r = p(f'fakeproc run --root "{L}" --target M31 --target M33 --mode fast --from stack --review --workers 2 --fail')
j = r.job
check(r.kind == "job", f"a full run command is a job ({r.message})")
if j:
    check((j.tool, j.command, j.root) == ("fakeproc", "run", L), "its tool, command and folder")
    check(j.options.get("--target") == ["M31", "M33"] and j.options.get("--mode") == "fast"
          and j.options.get("--fail") is True, "repeatable, choice and switch options as the Run tab keeps them")
    check(j.start_stage == "stack" and j.review and j.workers == 2,
          "--from, --review and --workers go on the job's own fields")
    check(j.gear_setup == "auto", "the gear setup is matched to each capture, as the Run tab's default")
    args = jobs.build_args(j, tools["fakeproc"])
    check(args[:5] == ["run", "--root", L, "--from", "stack"] and "--review" in args and args[-1] == "--json"
          and args.count("--target") == 2, f"it builds the same arguments as a Run tab job ({args})")
r = p(f"fakeproc --root {Q}")
check(r.kind == "job" and r.job.command == "run", "the command defaults to run")
spaced = base / "My Photos"
spaced.mkdir()
for line in (f'--root "{spaced}"', f'--root="{spaced}"', f"--root='{spaced}'", f'"--root={spaced}"'):      # (#1621)
    r = p(f"fakeproc run {line} --target=M31")
    check(r.kind == "job" and r.job.root == str(spaced), f"a path in quotes: {line} ({r.message})")
r = p("fakeproc run --target M31", root=L)
check(r.kind == "job" and r.job.root == L, "no --root takes the Run tab's folder")
r = p(f"fakeproc run --root {Q} --from inventory")
check(r.kind == "job" and r.job.start_stage is None, "--from the first stage is a whole run")
r = p(f"fakeproc stack --root={Q} --night=2024-01-02")
check(r.kind == "job" and r.job.command == "stack" and r.job.options.get("--night") == "2024-01-02",
      "a stage's command, and --flag=value")
r = p("fakeproc plan --designation C/2020F3 --days 3")
check(r.kind == "job" and r.job.command == "plan" and r.job.root == "" and r.job.title_of_command == "Plan a night",
      "an extra command with no folder")
r = p(f"fakeproc run --root {Q} --set stack.sigma=3")
check(r.kind == "job" and r.job.extra == "--set stack.sigma=3", "--set passes through")


def refused(text, *words, root=""):
    r = p(text, root)
    ok = r.kind == "error" and all(x in r.message for x in words)
    check(ok, f"refused: {text!r} -> {r.message!r}")


refused("dekpro run", "not a tool", "fakeproc")
refused("fakeprc run", "Did you mean fakeproc?")
refused(f"fakeproc stak --root {Q}", "no command stak", "Did you mean stack?")
refused(f"fakeproc run --root {Q} --tagret M31", "no option --tagret", "Did you mean --target?")
refused(f"fakeproc run --root {Q} --mode medium", "--mode takes one of fast, slow")
refused(f"fakeproc run --root {Q} --from nowhere", "--from")
refused(f"fakeproc stack --root {Q} --review", "no option --review")
refused(f"fakeproc run --root {Q} --config x.json", "Leave out --config")
refused(f"fakeproc run --root {Q} --json", "Leave out --json")
refused("fakeproc run --target M31", "needs the folder", "--root")
refused(f"fakeproc run --root {typed(base / 'nope')}", "doesn't exist")
refused("fakeproc plan --days 2", "needs --designation")
refused(f"fakeproc run --root {Q} --night", "--night needs a value")
refused(f"fakeproc run --root {Q} --fail=yes", "is a switch")
refused(f"fakeproc run --root {Q} --workers many", "whole number")
refused(f"fakeproc run --root {Q} --night 2024-01-01 --night 2024-01-02", "given twice")
refused(f"fakeproc run --root {Q} M31", "takes no value without an option")
refused('fakeproc run --root "unclosed', "close the quotes")
check(p("  ").kind == "error", "an empty line is no job")
for h in ("queue", "continue", "cancel", "tools", "help", "HELP"):
    r = p(h)
    check(r.kind == "helper" and r.helper == h.lower(), f"{h} is AstroProc's own command")
check(p("help fakeproc run").args == ["fakeproc", "run"], "help takes a tool and a command")

# ---------------------------------------------------------------- completion (no Qt)
check(console.complete("fak", tools) == ("fakeproc ", ["fakeproc"]), "Tab completes a tool")
check(console.complete("q", tools)[0] == "queue ", "... and AstroProc's own commands")
check(console.complete("fakeproc ", tools)[1][:1] and "stack" in console.complete("fakeproc ", tools)[1],
      "... the tool's commands after its name")
check(console.complete("fakeproc pl", tools)[0] == "fakeproc plan ", "... a command")
check(console.complete("fakeproc run --ta", tools)[0] == "fakeproc run --target ", "... an option")
check(console.complete("fakeproc --ta", tools)[0] == "fakeproc --target ", "... an option of run when no command")
check(console.complete("fakeproc run --mode ", tools)[1] == ["fast", "slow"], "... a choice's values")
check(console.complete("fakeproc run --from c", tools)[0] == "fakeproc run --from calibrate ", "... a stage")
check("--config" not in console.complete("fakeproc run --", tools)[1]
      and "--json" not in console.complete("fakeproc run --", tools)[1], "... never the options AstroProc sets itself")
check("--night" not in console.complete("fakeproc run --night x --n", tools)[1],
      "... and not an option already given (a repeatable one is offered again)")
check(console.complete("help fa", tools)[0] == "help fakeproc ", "help completes tools")
check(console.complete("zzz", tools) == ("zzz", []), "no match leaves the line as it is")

# ---------------------------------------------------------------- history (no Qt)
h = console.History(["a", "b"])
check(h.up("draft") == "b" and h.up("b") == "a" and h.up("a") == "a", "Up goes back through the history")
check(h.down("a") == "b" and h.down("b") == "draft", "Down comes forward, to what was being typed")
h.add("b")
h.add("c")
check(h.items == ["a", "b", "c"], "a line is kept once when typed twice in a row")
h = console.History([str(i) for i in range(150)])
check(len(h.items) == console.HISTORY_MAX and h.items[-1] == "149", "the history keeps the newest 100")

# ---------------------------------------------------------------- the line in the window
con = w.progress.console
check(con.isVisible() and con.edit.isVisible(), "the command line shows under the log, even with no run shown")


def key(k, mod=Qt.KeyboardModifier.NoModifier):
    app.sendEvent(con.edit, QKeyEvent(QEvent.Type.KeyPress, k, mod))
    app.processEvents()


def type_line(text, now=False):
    con.edit.setText(text)
    key(Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier if now else Qt.KeyboardModifier.NoModifier)


n0 = len(w.queue.jobs)
type_line(f'fakeproc run --root "{L}" --target M31 --mode slow')
queued = [x for x in w.queue.jobs[n0:]]
check(len(queued) == 1 and queued[0].status == "queued" and w.queue.running_job is None,
      "Enter adds the typed run to the queue, without starting it")
want_label, want_cfg, _, _ = w.settings_panel.config_for(tools["fakeproc"])
check(queued and queued[0].options.get("--target") == ["M31"] and queued[0].profile == want_label
      and queued[0].config == want_cfg,
      "the queued job carries the tool's settings from the Settings tab, as a Run tab job does")
check(con.edit.text() == "" and "Queued" in con.output.text(), "the line clears and says what was queued")
w.queue.remove(queued[0]) if queued else None

type_line(f"fakeproc run --root {Q} --tagret M31")
check(con.edit.text().endswith("--tagret M31") and "--tagret" in con.output.text()
      and con.output.objectName() == "errortext", "a refused line stays to be corrected, with the reason under it")
check(len(w.queue.jobs) == n0, "... and nothing is queued")

ended = []             # a run's status changes a moment before the window hears that the run is over (#881)
w.queue.job_finished.connect(ended.append)
type_line(f"fakeproc run --root {Q}", now=True)
started = w.queue.jobs[-1] if len(w.queue.jobs) > n0 else None
check(started is not None and wait(lambda: started.status not in ("queued",), 30),
      "Shift+Enter starts the typed run now")
check(started is not None and wait(lambda: started in ended, 60) and started.status == "done", "... and it runs to the end")

type_line("queue")
check(con.output.isVisible() and ("empty" in con.output.text() or "Running" in con.output.text()), "queue answers")
type_line("cancel")
check("No run is going" in con.output.text(), "cancel with nothing going says so")
type_line("continue")
check("No run is waiting" in con.output.text(), "continue with nothing paused says so")
type_line(f"fakeproc run --root {Q} --review --overwrite", now=True)
paused = w.queue.jobs[-1]
check("Overwrite results" in ASKED, "--overwrite asks first, as the Run tab does")
check(wait(lambda: paused in ended, 60) and paused.status == "paused", "a typed --review run pauses for review")
type_line("queue")
check("Paused for review" in con.output.text(), "queue shows the paused run")
type_line("continue")
check(wait(lambda: paused.status == "resumed", 30), "continue continues the paused run")
wait(lambda: w.queue.running_job is None, 60)
type_line("tools")
check("fakeproc" in con.output.text() and "plan" in con.output.text(), "tools lists the tools and their commands")
type_line("help")
check("Shift+Enter" in con.output.text(), "help explains the line")
type_line("help fakeproc run")
check("--target" in con.output.text(), "help TOOL COMMAND shows the tool's own help")
key(Qt.Key.Key_Escape)
check(not con.output.isVisible(), "Escape hides the answer")

con.edit.setText("fakeproc run --mo")
con.edit.setCursorPosition(len(con.edit.text()))
key(Qt.Key.Key_Tab)
check(con.edit.text() == "fakeproc run --mode ", "Tab completes in the line (and never moves to the next field)")
con.edit.setText("fakeproc run --")
con.edit.setCursorPosition(len(con.edit.text()))
key(Qt.Key.Key_Tab)
check("--target" in con.output.text() and "--mode" in con.output.text(), "several matches are listed under it")
con.edit.setText("")
key(Qt.Key.Key_Up)
check(con.edit.text() == "help fakeproc run", "Up brings back the last line typed")
key(Qt.Key.Key_Up)
check(con.edit.text() == "help", "... and the one before")
key(Qt.Key.Key_Down)
key(Qt.Key.Key_Down)
check(con.edit.text() == "", "Down comes back to the empty line")
saved = json.loads((home / "settings.json").read_text()).get("console_history") or []
check(saved[-1:] == ["help fakeproc run"] and any("--tagret" in s for s in saved),
      "the history is kept between sessions (refused lines too, to fix)")

w.close()
print()
print("FAILED: " + "; ".join(fails) if fails else "All console checks passed.")
sys.exit(1 if fails else 0)
