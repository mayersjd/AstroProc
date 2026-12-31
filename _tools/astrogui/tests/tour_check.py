"""The first-run tour: when it shows, its steps and docs links, how it fits the window, and the sample run it
ends with (real Qt, offscreen).

    python tests/tour_check.py [TOOLS_DIR] [SCREENSHOT_DIR]

TOOLS_DIR is the _tools folder to copy deepskyproc, astrocore and the sample library from ("" or none: the one
this AstroProc is in). The sample run needs deepskyproc's requirements in this Python (or its .venv); without
them that part prints SKIP. Prints SKIP and exits 0 when PySide6 isn't installed.
"""
import importlib.util
import json
import os
import re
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
for var in ("ASTRO_GEAR", "ASTRO_SITE"):
    os.environ.pop(var, None)

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


SRC = (Path(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1] else HERE.parents[1]).resolve()   # "" = this one
SHOTS = Path(sys.argv[2]) if len(sys.argv) > 2 else None
REPO = SRC.parent

# ---------------------------------------------------------------- the steps, when they're due, the docs links
from astrogui.core import runs as R  # noqa: E402
from astrogui.core import tour as T  # noqa: E402
from astrogui.core.jobs import Job  # noqa: E402

check(T.due_steps(0) == list(T.STEPS) and T.STEPS[0].key == "welcome" and T.STEPS[-1].key == "finish",
      "the first start: every step, from the welcome to the sample")
check(T.due_steps(T.TOUR_VERSION) == [] and T.due_steps(T.TOUR_VERSION + 3) == [], "taken: not shown again by itself")
check(len({s.key for s in T.STEPS}) == len(T.STEPS), "every step has its own key")


class Settings(dict):
    saved = 0

    def set(self, k, v):
        self[k] = v

    def save(self):
        Settings.saved += 1


st = Settings()
check(T.seen(st) == 0 and T.seen(Settings(tour_seen="x")) == 0, "never taken (or a bad value) counts as 0")
T.mark_seen(st)
check(st["tour_seen"] == T.TOUR_VERSION and Settings.saved == 1, "taking or skipping it is saved")

# an update that adds a step: only the welcome, the new step and the sample
real_version, real_steps = T.TOUR_VERSION, T.STEPS
new = T.Step("new", "tab:Queue", "Something new", "It does a new thing.", added=real_version + 1)
T.TOUR_VERSION, T.STEPS = real_version + 1, (*real_steps[:-1], new, real_steps[-1])
upd = T.due_steps(real_version)
check([s.key for s in upd] == ["welcome", "new", "finish"] and upd[0] is T.WELCOME_UPDATE,
      f"after an update that adds a step: what's new only ({[s.key for s in upd]})")
check(len(T.due_steps(0)) == len(real_steps) + 1, "a first start still gets every step")
T.TOUR_VERSION, T.STEPS = real_version + 1, real_steps      # raised, with no step added at it
check(T.due_steps(real_version) == [], "an update that adds nothing shows nothing")
T.TOUR_VERSION, T.STEPS = real_version, real_steps
check([s.key for s in T.due_steps(2)] == ["welcome", "guide", "by-hand", "finish"],
      "after the update that added them, only the steps on Guide me and the Finish tab are shown (#1265, #1543)")
check([s.key for s in T.due_steps(1)] == ["welcome", "guide", "by-hand", "updates", "finish"],
      "... with the one on the update check, for who skipped that update (#1231)")

check(T.slug("4. Reading a run") == "4-reading-a-run" and T.slug("Using it") == "using-it", "heading anchors")
check(T.site_page("README.md") == "" and T.site_page("_tools/docs/USER-GUIDE.md") == "docs/user-guide/"
      and T.site_page("_tools/astrogui/README.md") == "astrogui/" and T.site_page("CODE_OF_CONDUCT.md") == "code-of-conduct/",
      "page addresses")
check(T.docs_url(T.STEPS[0]).startswith("https://mayersjd.github.io/AstroProc/"), "links go to the docs site")

builder = REPO / "_tools" / "docs" / "build_site.py"
staged_path = None
if builder.is_file():
    spec = importlib.util.spec_from_file_location("build_site_for_tour", builder)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    staged_path = mod.staged_path
else:
    print("SKIP: build_site.py isn't here, so page addresses aren't compared with the site's")
for s in [*T.STEPS, T.WELCOME_UPDATE]:
    src, heading = s.docs or ("", "")
    check(bool(src) and bool(s.docs_label), f"{s.key}: links to the docs, with words for the link")
    md = REPO / src
    if not md.is_file():
        print(f"SKIP: {src} isn't here (an installed copy without the docs)")
        continue
    if heading:
        heads = [h.strip() for h in re.findall(r"^#{1,6}\s+(.+?)\s*#*\s*$", md.read_text(encoding="utf-8"), re.M)]
        check(heading in heads, f"{s.key}: the heading “{heading}” is in {src}")
    if staged_path is not None:
        staged = staged_path(src)
        want = "" if staged == "index.md" else (staged[:-len("index.md")] if staged.endswith("/index.md")
                                                else staged[:-len(".md")] + "/")
        check(T.site_page(src) == want, f"{s.key}: {src} is {want or '/'} on the site, as build_site.py names it")
check(all("{" not in s.text for s in T.STEPS), "nothing is left to fill in")

# ---------------------------------------------------------------- the sample: made on first use (#336)
tmp = Path(tempfile.mkdtemp(prefix="tourcheck_"))
fake_tools = tmp / "fake" / "_tools"
(fake_tools / "sample_data").mkdir(parents=True)
(fake_tools / "sample_data" / T.MAKER).write_text("")
check("sample_gear.json" in T.sample_problem(fake_tools), "a tools folder without the sample's gear file says so")
for f in ("sample_gear.json", "sample_site.json"):
    (fake_tools / "sample_data" / f).write_text("{}")
check(T.sample_problem(fake_tools) == "", "a complete sample is ready, with no library made yet")
(fake_tools / "sample_data" / T.MAKER).unlink()
check(T.MAKER in T.sample_problem(fake_tools), "without the maker it says so")


class _L:
    python = ["/venv/python"]


class _T:
    name, launcher = "deepskyproc", _L()


dest = tmp / "home" / "sample" / T.SAMPLE_LIBRARY
argv = T.sample_make_argv(fake_tools, _T(), dest)
check(argv is not None and argv[0] == "/venv/python" and argv[1].endswith(T.MAKER)
      and argv[2:] == ["--out", str(dest), "--for", "deepskyproc", "--if-missing"],
      f"the frames are made with the tool's own Python, only what it uses, if missing ({argv})")
_T.launcher = None
check(T.sample_make_argv(fake_tools, _T(), dest) is None, "a tool with no Python of its own can't make them")
env = T.sample_env(fake_tools)
check(env["ASTRO_GEAR"].endswith("sample_gear.json") and env["ASTRO_SITE"].endswith("sample_site.json"),
      "the sample run reads the sample's gear and site files")


class FakeTool:
    def __init__(self, name, ok):
        self.name, self.ok = name, ok


check(T.sample_tool({"planetproc": FakeTool("planetproc", True), "deepskyproc": FakeTool("deepskyproc", False)}).name
      == "planetproc", "the sample uses the first tool that is ready")
check(T.sample_tool({"cometproc": FakeTool("cometproc", True)}) is None, "and none when none of its tools is ready")
j = Job(tool="deepskyproc", root="x", env=dict(env))
check(Job.from_dict(json.loads(json.dumps(j.to_dict()))).env == env and j.again().env == env
      and j.continuation().env == env, "a job's environment is saved, run again and continued with it")
check(Job.from_dict({"tool": "x"}).env == {}, "a job saved before this has none")

# ---------------------------------------------------------------- the tour in the window (real Qt)
try:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication, QMessageBox
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(1 if fails else 0)

app = QApplication.instance() or QApplication(sys.argv[:1])
import realfonts  # noqa: E402,F401  (offscreen Qt on Windows finds no fonts by itself)


def wait(pred, timeout=60.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.02)
    return False


tools_dir = tmp / "AstroProc" / "_tools"
tools_dir.mkdir(parents=True)
for d in ("astrocore", "deepskyproc", "sample_data"):
    shutil.copytree(SRC / d, tools_dir / d, ignore=shutil.ignore_patterns("__pycache__", "tests", "_processed", "real"),
                    symlinks=True)
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools_dir / "fakeproc")
lib = tmp / "Photos"
lib.mkdir()
settings = Path(os.environ["ASTROGUI_HOME"]) / "settings.json"
settings.write_text(json.dumps({"tools_dir": str(tools_dir), "library": str(lib)}))

QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
told = []
QMessageBox.information = staticmethod(lambda *a, **k: told.append(a[2]) or QMessageBox.StandardButton.Ok)
hook_errors = []
sys.excepthook = lambda t, v, tb: hook_errors.append(f"{t.__name__}: {v}")

from astrogui.ui.common import apply_dark_theme  # noqa: E402
from astrogui.ui.main_window import MIN_WINDOW, MainWindow  # noqa: E402

apply_dark_theme(app)
w = MainWindow()
w.resize(*MIN_WINDOW)
w.show()
check(wait(lambda: bool(w.tools) and not w._loading, 120), "the window opens and finds the tools")
check(w.tour is None, "building the window shows no tour (only the start asks for it)")

w.request_tour_on_start()
check(wait(lambda: w.tour is not None, 5), "the first start shows the tour by itself")
t = w.tour


def shot(name, widget=None):
    if SHOTS:
        SHOTS.mkdir(parents=True, exist_ok=True)
        (widget or w).grab().save(str(SHOTS / f"tour_{name}.png"))


check(t is not None and t.geometry() == w.rect() and t.isVisible(), "it covers the whole window")


def step_problems(size_name: str, shots: bool) -> list[str]:
    """Every step's card on the window, beside (not over) what it points at, with its tab and docs link."""
    problems = []
    for i, step in enumerate(t.steps):
        t.show_step(i)
        app.processEvents()
        card, hole = t.card.geometry(), t.hole
        if not t.rect().contains(card):
            problems.append(f"{step.key}: the card goes off the window {card.getRect()}")
        if step.target and hole.isNull():
            problems.append(f"{step.key}: its target {step.target} wasn't found")
        if step.target and not hole.isNull() and card.intersects(hole) and step.target != "tools":
            problems.append(f"{step.key}: the card covers what it points at")
        if step.target and step.target.startswith("tab:") and w.tabs.tabText(w.tabs.currentIndex()) != step.target[4:]:
            problems.append(f"{step.key}: the {step.target[4:]} tab isn't shown")
        if t.docs_lab.isVisible() and T.DOCS_SITE not in t.docs_lab.text():
            problems.append(f"{step.key}: no docs link")
        if shots:
            shot(f"{i:02d}_{step.key}")
    return [f"{size_name}: {p}" for p in problems]


problems = step_problems("minimum window", True)
check(not problems, f"every step at the minimum window: target lit, tab shown, card beside it, docs linked {problems[:3]}")
w.resize(1400, 900)                  # the window's size at its first start (#484)
app.processEvents()
problems = step_problems(f"default size {w.width()}x{w.height()}", False)
check(not problems, f"every step at the default size: target lit, tab shown, card beside it, docs linked {problems[:3]}")
w.resize(*MIN_WINDOW)
app.processEvents()
t.show_step(0)
check(not t.back_btn.isEnabled() and t.back_btn.toolTip(), "Back is greyed on the first step, saying why")
check(t.next_btn.objectName() == "primary" and not t.sample_btn.isVisible(), "Next is the main button until the end")
QApplication.sendEvent(t, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier))
QApplication.sendEvent(t, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier))
QApplication.sendEvent(t, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Left, Qt.KeyboardModifier.NoModifier))
check(t.index == 1, "the arrow keys step forward and back")
# as a keyboard sends them: to the widget with the focus, the card's Next button (#1257)
from PySide6.QtTest import QTest  # noqa: E402
w.activateWindow()
t.show_step(0)
app.processEvents()
QTest.keyClick(QApplication.focusWidget() or t, Qt.Key.Key_Right)
QTest.keyClick(QApplication.focusWidget() or t, Qt.Key.Key_Right)
QTest.keyClick(QApplication.focusWidget() or t, Qt.Key.Key_Left)
check(t.index == 1, f"the arrow keys reach the tour with a button focused ({t.index})")
card_buttons = (t.skip_btn, t.back_btn, t.next_btn, t.sample_btn)
seen = []
for _ in range(8):
    QTest.keyClick(QApplication.focusWidget() or t, Qt.Key.Key_Tab)
    seen.append(QApplication.focusWidget())
check(all(f in card_buttons for f in seen) and len(set(seen)) >= 2,
      f"Tab goes round the card's buttons only ({[w.text() if hasattr(w, 'text') else w for w in seen][:4]})")
for _ in range(5):
    QTest.keyClick(QApplication.focusWidget() or t, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
check(QApplication.focusWidget() in card_buttons, "and so does Shift+Tab")
check(t.index == 1, "Tab doesn't change the step")
t.show_step(len(t.steps) - 1)
check(t.sample_btn.isVisible() and t.sample_btn.objectName() == "primary" and t.next_btn.text() == "Finish"
      and not t.skip_btn.isVisible(), "the last step: Try the sample is the main button, then Finish")
check("real photos" in t.text_lab.text() and "synthetic sample" in t.text_lab.text(), "it says which samples are real and which aren't")
w.resize(1100, 800)
app.processEvents()
check(t.geometry() == w.rect() and t.rect().contains(t.card.geometry()), "it follows the window when resized")
w.resize(*MIN_WINDOW)
app.processEvents()

QApplication.sendEvent(t, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
check(wait(lambda: w.tour is None, 5), "Esc skips the tour")
check(json.loads(settings.read_text()).get("tour_seen") == T.TOUR_VERSION, "and it isn't shown by itself again")
check(w.tabs.currentWidget() is w.run_panel, "the tour ends on the Run tab")
w.request_tour_on_start()
wait(lambda: False, 1)
check(w.tour is None, "the next start shows no tour")

# Take the tour: in the Help menu and the Help tab, every step
check(w.tour_action.text() == "Take the tour", "Help menu: Take the tour")
w.tour_action.trigger()
check(w.tour is not None and len(w.tour.steps) == len(T.STEPS), "the Help menu shows the whole tour")
check(w.start_tour() is None, "only one tour at a time")
w.tour.finish("done")
check(wait(lambda: w.tour is None, 5), "Finish closes it")
w.help_panel.tour_btn.click()
check(w.tour is not None, "the Help tab's Take the tour shows it too")

# a big font (as at 200 %): the card fits, its text scrolls, the buttons show
big = app.font()
big.setPointSizeF(big.pointSizeF() * 2)
app.setFont(big)
w.tour.show_step(len(w.tour.steps) - 1)
app.processEvents()
c = w.tour.card.geometry()
check(w.tour.rect().contains(c) and w.tour.sample_btn.isVisible()
      and w.tour.sample_btn.mapTo(w.tour, w.tour.sample_btn.rect().bottomRight()).y() <= c.bottom(),
      f"with twice the text size the card still fits, buttons included ({c.getRect()})")
shot("big_text")
small = app.font()
small.setPointSizeF(small.pointSizeF() / 2)
app.setFont(small)

# no tool that can run the sample: greyed, saying why
saved_tools = w.tools
w.tools = {}
check(w._sample_ready()[0] is False and "Set up environment" in w._sample_ready()[1], "no tool ready: the sample says how to fix it")
from astrogui.core.jobs import SETUP_ALL  # noqa: E402
setting_up = Job(tool=SETUP_ALL, command=SETUP_ALL, root=str(tools_dir))
w.queue.jobs.append(setting_up)
check("being set up" in w._sample_ready()[1], "while the tools are being set up, it says to come back when that's done")
w.queue.jobs.remove(setting_up)
w.tour.finish("skipped")
wait(lambda: w.tour is None, 5)
t2 = w.start_tour()
t2.show_step(len(t2.steps) - 1)
check(not t2.sample_btn.isEnabled() and "Set up environment" in t2.sample_btn.toolTip(),
      "Try the sample is greyed with the reason")
t2.finish("skipped")
wait(lambda: w.tour is None, 5)

# the tools are set up while the tour is open (#1256): the last step offers the sample once they are ready
w.queue.jobs.append(setting_up)
t4 = w.start_tour()
t4.show_step(len(t4.steps) - 1)
check(not t4.sample_btn.isEnabled() and "being set up" in t4.sample_btn.toolTip()
      and "Take the tour in Take the tour" not in t4.sample_btn.toolTip(),
      "set-up running: Try the sample greyed, saying so once")
w.queue.jobs.remove(setting_up)
w._fill_tools(list(saved_tools.values()), False)          # what the end of a set-up run does (load_tools)
check(w._sample_ready()[0] is (T.sample_tool(saved_tools) is not None), "a ready tool makes the sample ready")
check(t4.sample_btn.isEnabled() == w._sample_ready()[0],
      "set-up ended on the last step: Try the sample can be pressed")
w.tools = {}
t4.show_step(0)
w.tools = saved_tools
t4.show_step(len(t4.steps) - 1)
check(t4.sample_btn.isEnabled() == w._sample_ready()[0],
      "set-up ended earlier in the tour: the last step asks again")
t4.finish("skipped")
wait(lambda: w.tour is None, 5)
w.tools = saved_tools

# ---------------------------------------------------------------- the sample run
ready = w.tools.get("deepskyproc") is not None and w.tools["deepskyproc"].ok
if not ready:
    print(f"SKIP: deepskyproc can't run here, so the sample run isn't tried ({w.tools.get('deepskyproc') and w.tools['deepskyproc'].error})")
else:
    w.resize(1100, 800)
    t3 = w.start_tour()
    t3.show_step(len(t3.steps) - 1)
    t3.sample_btn.click()
    check(wait(lambda: w.tour is None, 5), "Try the sample closes the tour")
    from astrogui.core import realsample as S
    sets, d = S.read_sets(tools_dir), w.sample_dialog
    check(d is not None and d.isVisible() and [s for _b, s in d.choices] == [*sets, None],
          "and asks which photos: the real sets, then the synthetic sample")
    check(all(b.isEnabled() == (s is None or s.tool == "deepskyproc") for b, s in d.choices), "a set whose tool isn't set up here is greyed")
    shot("sample_choice", d)
    # a real set: its own tool, folder, gear and site (the download itself is realsample_check.py's)
    first = next(s for s in sets if s.tool == "deepskyproc")
    d._get = lambda s, base, *a: S.library(base, s)
    kept, w.queue.add = w.queue.add, lambda job, **kw: queued.append((job, kw))
    queued = []
    d.go()
    check(wait(lambda: queued, 5), "a real set chosen: a run is queued")
    job, kw = queued[0]
    check(job.tool == first.tool and Path(job.root).name == first.folder and job.env == S.env(Path(job.root)) and not job.before
          and first.title in job.title and kw.get("front") and job.id in w._sample_jobs, f"on its own photos, gear and site ({job.title})")
    w.queue.add = kept
    check(w.sample_action.text() == "Try the sample…", "Help menu: Try the sample…, without the tour")
    d = w.try_sample()
    check(d.pick(None), "the synthetic sample can be chosen")
    d.go()
    job = next((j for j in reversed(w.queue.jobs) if j.title.endswith("on the sample library")), None)
    check(job is not None and job.tool == "deepskyproc", "and queues the sample run")
    sample_lib = Path(os.environ["ASTROGUI_HOME"]) / "sample" / T.SAMPLE_LIBRARY
    check(job is not None and Path(job.root) == sample_lib and job.before and job.before[0][-3:] ==
          ["--for", "deepskyproc", "--if-missing"], "on the sample library in AstroProc's own folder, made first")
    check(job is not None and job.env.get("ASTRO_GEAR", "").endswith("sample_gear.json"), "with the sample's gear file")
    check(job is not None and not job.config, "and the tool's own settings: with ASTAP it is plate-solved (#1425)")
    check(wait(lambda: job is not None and job.status not in ("queued", "running"), 300), "the sample run finishes")
    check(job is not None and job.status == "done", f"and is done ({job and job.status}: {job and job.error})")
    check((sample_lib / "NGC 9999 - Sample Nebula" / "2026-01-15" / "Light_007.fits").is_file()
          and not (sample_lib / "Jupiter").exists(), "its frames were made, only the ones it uses")
    check(wait(lambda: w.tabs.currentWidget() is w.results_panel, 10), "the Results tab opens when it's done")
    check(w.results_panel.root == sample_lib / "_processed" and str(w.results_panel.folder).startswith(str(sample_lib)),
          "showing the sample's results")
    shot("sample_results")
    check(not (lib / "_processed").exists() and json.loads(settings.read_text()).get("library") == str(lib),
          "the user's photo library is untouched and still the library")
    check(not (tools_dir / "sample_data" / T.SAMPLE_LIBRARY / "_processed").exists(), "nothing is written in the tools folder")
    said = w.results_panel.sum_lab.text() + w.results_panel.latest.item(0).text()
    check(R.SAMPLE_NOTE in said and said.endswith(R.SAMPLE_MARK), f"its results are marked as synthetic ({said[-60:]!r})")
    w.tabs.setCurrentWidget(w.run_panel)
    w.tabs.setCurrentWidget(w.results_panel)
    check(w.results_panel.root == lib / "_processed", "the Results tab goes back to the library afterwards")

check(not hook_errors, f"no errors {hook_errors[:3]}")
w.close()
print(f"\n{'ALL PASSED' if not fails else f'{len(fails)} FAILED'}")
sys.exit(1 if fails else 0)
