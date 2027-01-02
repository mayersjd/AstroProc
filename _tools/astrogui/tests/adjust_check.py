"""The Finish tab and its page of sliders (#1265), with real Qt (offscreen) and a small made-up tool in place of deepskyproc: it
speaks "adjust/1" and paints a picture whose red is finish.level and whose blue is finish.glow.

* the Finish tab lists the runs whose pictures can be adjusted, and says how many were left out;
* the Results tab's button is greyed, and says why, for a run whose pictures can't be adjusted;
* the page shows the looks and the sliders that the tool names, with the run's own values, and a moved slider's picture;
* many quick moves are few drawings, and the last one is what shows;
* a click on a slider moves its handle there, a drag goes on from it, and the handle stays under the mouse between two steps;
* the picture follows a slider while it moves, smaller when the tool can't keep up, and is drawn in full once it is let go;
* Show before shows the run's own picture, Reset all goes back to it, and what does nothing for a look is greyed;
* a slow setting waits for Apply;
* Undo takes back one move of a slider, one choice or one Reset all; undoing everything gives the run's own values;
* a picture that can't be drawn, and a tool that stops, are said, and Try again keeps the changes;
* Save picture asks for a run that finishes this picture again with the changes, at full size, and says how it ended;
* Presets… puts a named look on the picture and keeps one, and asks before it replaces one of the same name;
* Use on other results… lists the tool's other runs and asks for one run each;
* leaving the page ends the tool's process, and nothing is written in the run's folder.

    python tests/adjust_check.py
"""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QColor
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

from astrogui.core import adjusting  # noqa: E402
from astrogui.core.discovery import Launcher, Tool  # noqa: E402
from astrogui.core.helpparse import OptionSpec  # noqa: E402
from astrogui.core.jobs import build_args  # noqa: E402
from astrogui.core.pace import Pace  # noqa: E402
from astrogui.ui.common import WrapLabel, apply_dark_theme  # noqa: E402
from astrogui.ui.finish_panel import FinishPanel  # noqa: E402
from astrogui.ui.results_panel import ResultsPanel  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


TOOL = r'''
import json, struct, sys, tempfile, time, zlib
from pathlib import Path
tmp, log = Path(tempfile.mkdtemp()), Path(sys.argv[1])
SETTINGS = {"finish.level": 0.4, "finish.glow": 0.125, "finish.way": "b", "finish.method": "a", "finish.slow": False}

def png(path, w, h, rgb):
    def part(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = (b"\0" + bytes(rgb) * w) * h
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + part(b"IDAT", zlib.compress(rows)) + part(b"IEND", b""))

def number(key, label, lo, hi, step, **more):
    return {"key": key, "label": label, "help": "What it does", "type": "float", "min": lo, "max": hi, "step": step,
            "value": SETTINGS[key], **more}

PRESETS = [{"name": "bright", "builtin": True, "set": {"finish.level": 0.8}, "unseen": []}]

def answer(req):
    if req["op"] == "presets":
        return {"presets": PRESETS}
    if req["op"] == "save_preset":
        old = [p for p in PRESETS if p["name"] == req["name"]]
        if old and not req["replace"]:
            return {"exists": True}
        if not req["set"]:
            raise ValueError("nothing to keep")
        PRESETS[:] = [p for p in PRESETS if p not in old] + [{"name": req["name"], "builtin": False, "set": req["set"], "unseen": ["finish.noise_reduction"]}]
        return {"saved": req["name"]}
    if req["op"] == "open":
        way = {"key": "finish.way", "label": "Way", "help": "Which way", "type": "str", "choices": ["a", "b"],
               "words": {"a": "This way", "b": "That way"}, "value": "b"}
        return {"looks": [{"name": "red", "title": "Red", "made": True}, {"name": "blue", "title": "Blue", "made": False}],
                "size": [800, 400], "scale": 0.5, "object": "M 0", "presets": True,
                "settings": {**SETTINGS, "finish.looks": ["red"]},
                "groups": [{"name": "one", "title": "Brightness", "text": "", "looks": [], "recipe": False,
                            "edits": [number("finish.level", "Level", 0, 1, 0.05), way]},
                           {"name": "two", "title": "Glow", "text": "From a guide", "looks": ["blue"], "recipe": True,
                            "edits": [number("finish.glow", "Glow", 0, 0.1, 0.01)]},
                           {"name": "three", "title": "Slow one", "text": "", "looks": [], "recipe": True,
                            "edits": [{"key": "finish.slow", "label": "Slow", "help": "Takes a while", "type": "bool",
                                       "value": False, "slow": True}]}]}
    v = {**SETTINGS, **req["set"]}
    if v["finish.slow"]:
        time.sleep(1.2)
    if v["finish.level"] == 0.95:
        raise ValueError("too bright")
    if v["finish.level"] == 0.9:
        sys.stderr.write("out of memory\n")
        sys.exit(7)
    w = req["width"]
    if (log.parent / "takes_time").exists():
        time.sleep(0.3 * (w / 400) ** 2)
    path = tmp / f"{req['id']}.png"
    png(path, w, w // 2, [round(255 * v["finish.level"]), 90 * v["finish.slow"], round(255 * v["finish.glow"]) if req["look"] == "blue" else 0])
    return {"image": str(path), "width": w, "height": w // 2}

print(json.dumps({"event": "ready", "protocol": "adjust/1", "version": "1"}), flush=True)
for line in sys.stdin:
    req = json.loads(line)
    with log.open("a") as f:
        f.write(json.dumps(req) + "\n")
    if req["op"] == "quit":
        break
    try:
        said = {"id": req["id"], "ok": True, "result": answer(req)}
    except ValueError as e:
        said = {"id": req["id"], "ok": False, "error": str(e)}
    print(json.dumps(said), flush=True)
'''

app = QApplication.instance() or QApplication([])
apply_dark_theme(app)
TOOLS = Path(__file__).resolve().parents[2]
tmp = Path(tempfile.mkdtemp(prefix="adjustcheck_"))
proc = tmp / "lib" / "_processed"
(tmp / "tool.py").write_text(TOOL, encoding="utf-8")
log = tmp / "asked.jsonl"


def run(obj: str, tool: str, *kept: str, name: str = "combined", made: bool = True) -> Path:
    p = proc / obj / f"{name}_processed-20261205-2100_v1.5.0"
    (p / "finished").mkdir(parents=True)
    (p / "session.json").write_text(json.dumps({"tool": tool}))
    if made:
        (p / "finished" / "stretched.jpg").write_bytes(b"x")
    for k in kept:
        (p / k).mkdir(parents=True, exist_ok=True)
        (p / k / "adjust.npz").write_bytes(b"x")
    return p


nebula = run("M42", "deepskyproc", "300mm/finished", "50mm/finished")
night = run("M42", "deepskyproc", name="2026-12-05", made=False)          # a night's own run holds no finished pictures
planet, old, broken = run("Jupiter", "planetproc"), run("M31", "deepskyproc"), run("M33", "cometproc", "finished")
info = {"title": "Deep-sky processing", "version": "1", "interactive": {"command": "adjust", "protocol": "adjust/1"}}
launcher = Launcher([sys.executable, str(tmp / "tool.py"), str(log)], "python", "")
panel = ResultsPanel()
panel.tools_dir = TOOLS
panel.tools = {"deepskyproc": Tool("deepskyproc", tmp, None, launcher, info),
               "planetproc": Tool("planetproc", tmp, None, launcher, {"title": "Planets"}),
               "cometproc": Tool("cometproc", tmp, None, None)}
panel.tools["deepskyproc"].options = {"refinish": [OptionSpec(f, [f], **more) for f, more in (
    ("--run", {"metavar": "DIR"}), ("--set", {"repeatable": True, "metavar": "S.K=V"}), ("--json", {}))]}
panel.resize(1100, 700)
panel.show()
panel.set_root(proc)
finish = FinishPanel()                      # (as the main window joins them)
finish.tools, finish.tools_dir = panel.tools, TOOLS
panel.adjust_requested.connect(lambda run: finish.open_run(run, from_results=True))
finish.resize(1100, 700)
finish.show()
page = finish.page


def wait(cond, seconds=30) -> bool:
    end = time.time() + seconds
    while time.time() < end and not cond():
        app.processEvents()
        time.sleep(0.005)
    return bool(cond())


def settled() -> bool:
    return bool(page.opened) and page.client is not None and page.waiting is None and not page.timer.isActive() \
        and page.shown == (page.look(), page.changes(), page._width())


def colour() -> tuple:
    v = page.view
    c = QColor(v.grab().toImage().pixel(v.mapFromScene(QPointF(400, 200))))
    return c.red(), c.green(), c.blue()


def near(got: tuple, want: tuple) -> bool:
    return all(abs(a - b) <= 3 for a, b in zip(got, want, strict=True))


def asked(op: str) -> list[dict]:
    return [r for r in map(json.loads, log.read_text().splitlines()) if r["op"] == op]


# ---- when it can't be used
for folder, why in ((planet, "deep-sky and comet"), (old, "finish stage"), (night, "combined run"), (broken, "Check setup")):
    panel.select_folder(folder)
    b = panel.adjust_btn
    check(not b.isEnabled() and why in b.toolTip(), f"greyed, and says why: {b.toolTip()}")
    check(panel.request_adjust() == "" and finish.open_run(folder) is None, "... and it opens nothing")

# ---- the tab's own list
check(not finish.open_btn.isEnabled() and finish.list.count() == 0 and "photo library" in finish.empty.lab.text(), "no library yet")
finish.set_root(proc)
finish.refresh()
check([finish.list.item(i).data(256) for i in range(finish.list.count())] == [str(nebula)], "only the run with its copy is listed")
check(finish.without_lab.isVisible() and finish.without_lab.text().startswith("A run was finished without"), f"said: {finish.without_lab.text()}")
check(not finish.open_btn.isEnabled() and "Choose a run" in finish.open_btn.toolTip(), "nothing chosen yet")
finish.list.setCurrentRow(0)
finish.open_btn.click()
check(finish.is_open() and page.back.text() == "Back to the list" and wait(settled), "a listed run opens")
page.back.click()
check(not finish.is_open() and page.client is None and finish.chosen() == str(nebula), "Back to the list, with the run still chosen")

# ---- opening
before = sorted(p for p in proc.rglob("*"))
panel.select_folder(nebula)
check(panel.adjust_btn.isEnabled() and "sliders" in panel.adjust_btn.toolTip(), "a run with its copy can be adjusted")
panel.adjust_btn.click()
check(finish.is_open() and page.back.text() == "Back to results" and not page.look_box.isEnabled(), "the page shows at once, greyed until it is open")
check(wait(settled), "the tool opens the run and draws it")
level, way, glow, slow = page.rows
check([page.folder_box.itemText(i) for i in range(page.folder_box.count())] == ["300mm", "50mm"], "each of its picture folders")
check([page.look_box.itemText(i) for i in range(2)] == ["Red", "Blue (not made by the run)"], "the looks by their titles")
check(level.value() == 0.4 and way.choice.currentText() == "That way" and page.changes() == {}, "the run's own values")
check(near(colour(), (102, 0, 0)), f"the run's own picture {colour()}")
check(glow.value() == 0.125 and glow.slider.maximum() == 13, "a value outside the usual range widens its slider")
check((adjusting.decimals(0.05, 0.25), adjusting.decimals(1.0, 12), adjusting.decimals(0.01, 1 / 3)) == (2, 0, 4),
      "numbers show every decimal that they need, 4 at most")
check(not page.reset_btn.isEnabled() and not level.reset.isEnabled(), "nothing to put back yet")
check(not glow.isEnabled() and "Only for the look Blue" in glow.toolTip(), f"greyed for this look: {glow.toolTip()}")
check(page.view.pixels() >= 400 and asked("draw")[-1]["width"] == 400, "drawn at half size at most")

# ---- moving sliders
n = len(asked("draw"))
for i in range(9, 17):
    level.slider.setValue(i)
    app.processEvents()
check(wait(settled) and page.changes() == {"finish.level": 0.8}, f"a slider moves its number {page.changes()}")
check(near(colour(), (204, 0, 0)), f"... and the picture {colour()}")
check(len(asked("draw")) - n <= 4, f"8 quick moves are {len(asked('draw')) - n} drawings")
check(level.name.font().bold() and level.reset.isEnabled() and page.reset_btn.isEnabled(), "what changed stands out")
page.before.click()
wait(lambda: page.waiting is None)
check(near(colour(), (102, 0, 0)), f"Show before shows the run's own {colour()}")
page.before.click()
check(wait(settled) and near(colour(), (204, 0, 0)), f"... and pressed again, yours {colour()}")
page.look_box.setCurrentIndex(1)
check(wait(settled) and near(colour(), (204, 0, 32)) and glow.isEnabled(), f"another look keeps the changes {colour()}")
way.choice.setCurrentIndex(0)
check(page.changes() == {"finish.level": 0.8, "finish.way": "a"}, "a choice is the setting's own value, not its words")
page.reset_btn.click()
check(wait(settled) and page.changes() == {} and near(colour(), (102, 0, 32)), f"Reset all {colour()}")

# ---- Undo and Redo
check(page.history.states == [{}, {"finish.level": 0.8}, {"finish.level": 0.8, "finish.way": "a"}, {}],
      f"8 quick moves are one step, as are a choice and Reset all: {page.history.states}")
page.before.click()
page.undo_btn.click()
check(page.changes() == {"finish.level": 0.8, "finish.way": "a"} and not page.before.isChecked(), "Undo takes back Reset all, and shows it")
check(wait(settled) and near(colour(), (204, 0, 32)), f"... in the picture too {colour()}")
finish.activateWindow()
level.number.setFocus()
wait(lambda: level.number.hasFocus(), 5)
QTest.keyClick(level.number.lineEdit(), Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
check(page.changes() == {"finish.level": 0.8}, f"Ctrl+Z in a number box is the page's Undo {page.changes()}")
page.undo_btn.click()
check(page.changes() == {} and not page.undo_btn.isEnabled() and page.redo_btn.isEnabled(), "undoing everything gives the run's own")
page.redo_btn.click()
check(page.changes() == {"finish.level": 0.8}, "Redo")
level.slider.setValue(3)
check(not page.redo_btn.isEnabled() and page.history.now == {"finish.level": 0.15}, "a new change ends what could be made again")
page.step_timer.timeout.emit()
level.slider.setValue(5)
check(len(page.history.states) == 4, "a move after a pause is a step of its own")
level.slider.setValue(3)
check(len(page.history.states) == 3, "a slider moved back to where it began is no step")
page.reset_btn.click()
wait(settled)

# ---- the slider itself
s = level.slider
s.ensurePolished()
LEFT, NO = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier


def at(share: float) -> QPoint:
    return QPoint(round(s._x(share)), s.height() // 2)


check(s.height() >= 28 and s.mark == 8 and s.value() == 8, f"large enough to catch ({s.height()} px), with a mark at the run's own value")
steps = len(page.history.states)
QTest.mousePress(s, LEFT, NO, at(0.75))
check(level.value() == 0.75 and s.isSliderDown(), f"a click beside the handle moves it there: {level.value()}")
step = (s._x(1) - s._x(0)) / s.maximum()
QTest.mouseMove(s, at(0.5) + QPoint(round(0.3 * step), 0))
check(level.value() == 0.5 and abs(s.handle_x() - at(0.5).x() - round(0.3 * step)) <= 1, "the handle stays under the mouse, the value takes the setting's steps")
QTest.mouseMove(s, QPoint(-40, 5))
check(level.value() == 0.0 and s.handle_x() == s._x(0), "it ends where the range ends")
QTest.mouseMove(s, at(0.6))
QTest.mouseRelease(s, LEFT, NO, at(0.6))
check(level.value() == 0.6 and not s.isSliderDown() and abs(s.handle_x() - s._x(0.6)) < 1, "let go, it stands at its step")
check(len(page.history.states) == steps + 1, "a press and a drag are one step for Undo")
QTest.mouseClick(s, LEFT, NO, at(0.6) + QPoint(6, 0))
check(level.value() == 0.6, "caught beside its middle, the handle doesn't jump")
QTest.mouseClick(s, Qt.MouseButton.RightButton, NO, at(0.1))
check(level.value() == 0.6, "only the left button moves it")
s.setFocus()
QTest.keyClick(s, Qt.Key.Key_Right)
check(level.value() == 0.65, "an arrow key moves it by one step")
QTest.mousePress(s, LEFT, NO, at(0.2))
page.back.setFocus()
s.hide()
check(not s.isSliderDown(), "hidden while it is held, it is let go")
s.show()
page.reset_btn.click()
wait(settled)

# ---- while a slider moves
pace = Pace()
check(pace.width(1000) == 1000, "before anything is known, the full preview")
pace.drawn(1000, 0.3)
check(pace.width(1000) == 500, "a size that takes too long gives way to half of it, by its area")
pace.drawn(500, 0.3)
check(pace.width(1000) == 250, "... or a quarter")
pace.drawn(500, 0.03)
pace.drawn(500, 0.03)
check(pace.width(1000) == 500, "a single slow one doesn't count for long")
(tmp / "takes_time").touch()
page.view.zoomed.emit()
level.number.setValue(0.5)
wait(settled)
n, shown, show = len(asked("draw")), [], page.view.show_picture
page.view.show_picture = lambda img: shown.append(img.width()) or show(img)
level.slider.setSliderDown(True)
for i in range(100):
    level.slider.setValue(1 + i % 15)
    wait(lambda: False, 0.01)
check(len(shown) >= 4 and set(shown[-3:]) <= {200, 100}, f"the picture follows while the slider moves: {len(shown)} drawn, the last {shown[-3:]} px wide")
level.slider.setValue(16)
level.slider.setSliderDown(False)
check(wait(settled) and shown[-1] == 400 and near(colour(), (204, 0, 32)), f"let go, it is drawn in full {colour()}")
said = asked("draw")[n:]
check([r["draft"] for r in said] == [True] * (len(said) - 1) + [False], "only that one isn't a draft")
level.slider.setSliderDown(True)
level.slider.setValue(10)
check(wait(settled) and shown[-1] == 400, "held still, it is drawn in full too")
level.slider.setSliderDown(False)
page.view.show_picture = show
(tmp / "takes_time").unlink()
page.reset_btn.click()
wait(settled)

# ---- a slow one waits for Apply
apply_btn = page.applies[0][0]
wait(settled)
n, steps = len(asked("draw")), len(page.history.states)
check(len(page.applies) == 1 and not apply_btn.isEnabled(), "Apply is greyed until something waits for it")
slow.tick.setChecked(True)
wait(lambda: False, 0.3)
check(apply_btn.isEnabled() and page.changes() == {} and len(asked("draw")) == n and len(page.history.states) == steps,
      "a slow setting draws nothing by itself, and isn't a step yet")
apply_btn.click()
check(wait(lambda: "Drawing" in page.status.text(), 5), "a drawing that takes long says that it is under way")
check(wait(settled) and page.changes() == {"finish.slow": True} and near(colour(), (102, 90, 32)) and "preview" in page.status.text(),
      f"Apply draws it {colour()}")
check(not apply_btn.isEnabled() and len(page.history.states) == steps + 1, "... as one step, with nothing left to apply")
page.undo_btn.click()
check(wait(settled) and page.changes() == {} and not slow.tick.isChecked() and not apply_btn.isEnabled(), "Undo takes it back")

# ---- Save picture
check(not page.save_btn.isEnabled() and "why" not in page.save_btn.toolTip() and "which settings" in page.save_btn.toolTip(),
      f"a run that doesn't say its settings can't be finished again: {page.save_btn.toolTip()}")
(nebula / "session.json").write_text(json.dumps({"tool": "deepskyproc", "settings": {"finish": {"level": 0.4}}}))
page._grey()
check(page.look() == "blue" and page.save_btn.isEnabled(), "a look that the run didn't make can be saved as it is")
page.look_box.setCurrentIndex(0)
check(not page.save_btn.isEnabled() and "Nothing has changed" in page.save_btn.toolTip(), f"greyed: {page.save_btn.toolTip()}")
page.look_box.setCurrentIndex(1)
level.number.setValue(0.75)
wait(settled)
wanted = []
finish.runs_wanted.connect(lambda jobs, now: wanted.append((jobs, now)))
page.save_btn.click()
(job,), now = wanted.pop()
check(now and job.command == "refinish" and job.options == {"--run": str(nebula / "300mm" / "finished"),
                                                            "--set": ["finish.level=0.75", 'finish.looks=["red", "blue"]']},
      f"this picture alone, with the change and the look on show: {job.options}")
check(build_args(job, page.tool) == ["refinish", "--run", job.options["--run"], "--set", "finish.level=0.75", "--set",
                                     'finish.looks=["red", "blue"]', "--json"], "the tool's command")
check("M 0" in job.describe() and "Saving" in page.saved_lab.text() and not page.save_btn.isEnabled(), f"said: {page.saved_lab.text()}")
finish.job_done("another", True, "x")
check("Saving" in page.saved_lab.text(), "another run's end isn't this one's")
finish.job_done(job.id, True, str(nebula))
shown = []
finish.show_run.connect(shown.append)
page.show_btn.click()
check("Saved" in page.saved_lab.text() and shown == [str(nebula)] and page.save_btn.isEnabled(), f"said: {page.saved_lab.text()}")
page.save_btn.click()
finish.job_done(wanted.pop()[0][0].id, False, "")
check("wasn't saved" in page.saved_lab.text() and not page.show_btn.isVisible(), f"said: {page.saved_lab.text()}")
check(page.changes() == {"finish.level": 0.75}, "the changes stay")

# ---- Presets…
page.presets_btn.click()
check(wait(lambda: page.dialog is not None and page.dialog.isVisible()), "the presets open")
dlg = page.dialog
check([dlg.list.item(i).text() for i in range(dlg.list.count())] == ["bright (built in)\nLevel 0.8"], "the tool's presets, in the page's words")
check("Level 0.75" in dlg.look_lab.text() and not dlg.use_btn.isEnabled() and not dlg.save_btn.isEnabled(), f"said: {dlg.look_lab.text()}")
dlg.name.setText("Mine")
if os.environ.get("SHOTS"):
    wait(lambda: False, 0.3)
    dlg.grab().save(os.environ["SHOTS"] + "/presets.png")
    finish.grab().save(os.environ["SHOTS"] + "/page.png")
dlg.save_btn.click()
check(wait(lambda: dlg.list.count() == 2) and dlg.chosen().get("name") == "Mine" and "Mine" in dlg.said.text(), f"said: {dlg.said.text()}")
check(asked("save_preset")[-1]["set"] == {"finish.level": 0.75}, "the look's changes are kept")
questions = []
for answer, sets in ((False, 1), (True, 2)):
    dlg.ask = lambda _p, _t, text, _y, _n, a=answer: questions.append(text) or a
    dlg.name.setText("Mine")
    n, seen = len(asked("save_preset")), len(questions)
    dlg.save_btn.click()
    wait(lambda a=n + sets, b=seen: len(questions) > b and len(asked("save_preset")) == a)
    check(len(asked("save_preset")) == n + sets, "one of that name is replaced only on your word")
check("Mine" in questions[0], f"asked: {questions[0]}")
page.reset_btn.click()
wait(lambda: dlg.chosen().get("name") == "Mine", 5)
dlg.use_btn.click()
check(wait(settled) and page.changes() == {"finish.level": 0.75} and page.dialog is None, "a preset moves the sliders")
check("noise reduction" in page.saved_lab.text(), f"what the page can't show is said: {page.saved_lab.text()}")
page.undo_btn.click()
check(page.changes() == {} and not page.others_btn.isEnabled(), "... as one step")
page.redo_btn.click()

# ---- Use on other results…
second, silent = run("M81", "deepskyproc", "300mm/finished"), run("M82", "deepskyproc", "300mm/finished")
(second / "session.json").write_text(json.dumps({"tool": "deepskyproc", "settings": {"finish": {}}}))
others = finish.choose_others()
check([others.list.item(i).data(256) for i in range(others.list.count())] == [str(second)], "the tool's other runs that can be finished again")
check(any(w.text().startswith("1 more run is left out") and w.isVisible() for w in others.findChildren(WrapLabel)), "and how many can't be")
check(not others.go.isEnabled(), "nothing ticked yet")
others.list.item(0).setCheckState(Qt.CheckState.Checked)
if os.environ.get("SHOTS"):
    others.grab().save(os.environ["SHOTS"] + "/others.png")
others.go.click()
(job,), now = wanted.pop()
check(not now and job.options == {"--run": str(second), "--set": ["finish.level=0.75"]} and "M81" in job.describe(),
      f"one run each, with the changes, for the queue: {job.describe()}")
for p in (second, silent):
    shutil.rmtree(p.parent)
page.reset_btn.click()
wait(settled)

# ---- a smaller window, and zoom
finish.resize(480, 460)
check(wait(lambda: settled() and page.shown[2] < 400), f"a small view gets a smaller drawing ({page.shown[2]} px)")
check(finish.minimumSizeHint().width() <= 700, f"it fits the smallest window ({page.minimumSizeHint().width()} px)")
finish.resize(1100, 700)
wait(settled)
page.view.scale(3, 3)
page.view.zoomed.emit()
check(wait(settled) and page.shown[2] == 400, "zoomed in: never more than half size")
page.fit_btn.click()

# ---- when it goes wrong
level.number.setValue(0.95)
check(wait(lambda: page.failed.isVisible()) and "too bright" in page.failed_lab.text(), f"said: {page.failed_lab.text()}")
level.number.setValue(0.6)
check(wait(settled) and not page.failed.isVisible() and near(colour(), (153, 0, 32)), "the next one is drawn again")
level.number.setValue(0.9)
check(wait(lambda: page.client is None) and "out of memory" in page.failed_lab.text() and "Try again" in page.failed_lab.text(),
      f"a tool that stops: {page.failed_lab.text()}")
check(not page.scroll.isEnabled() and page.again.isEnabled(), "... greys the sliders")
level.number.setValue(0.7)
states = list(page.history.states)
page.again.click()
check(wait(settled) and page.history.states == states and page.changes() == {"finish.level": 0.7} and not page.failed.isVisible(), "Try again keeps the changes")
check(near(colour(), (178, 0, 32)) or page.look() == "blue", f"... and draws them {colour()}")

# ---- leaving
p = page.client.proc
told = []
finish.back_to_results.connect(told.append)
check(finish.open_run(nebula, from_results=True) is page and page.changes() == {"finish.level": 0.7},
      "the run that is open already keeps its changes")
page.back.click()
check(not finish.is_open() and p.poll() is not None, "leaving the page ends the tool's process")
check(told == [str(nebula)], "... and goes back to the Results tab, where it was opened")
check(sorted(proc.rglob("*")) == before, "nothing was written in the results")
finish.open_run(nebula)
finish.set_root(tmp / "other" / "_processed")
check(not finish.is_open() and page.client is None and page.history.states == [{}], "another library closes it")
panel.shutdown()
finish.shutdown()
check(not page.timer.isActive(), "closed")

print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED: " + "; ".join(fails))
sys.exit(1 if fails else 0)
