"""`AstroProc --first-run-check OUT_DIR`: what a new user does first, done by the program itself (#1274).

For the release audit's automatic check of a download (the *First run* workflow, on a GitHub-hosted Windows
runner): with the program as it was downloaded, nothing set up and an empty settings folder, it

1. presses *Set up all tools*, as a new user answers the question at the first start, and waits for it;
2. checks that every tool is then ready (`EXPECTED_TOOLS`, all seven);
3. takes the tour, a screenshot of each step, and ends it with *Try the sample*, as the tour's last step offers;
4. downloads the first set of real photos that it offers and runs it, then the synthetic sample, and fails on any warning in a
   run's log that isn't known to be expected
   (`dev/first_run_expected.txt`: one regular expression a line, matched against the warning's text);
5. answers *Guide me*'s questions on the synthetic sample, once for each way of finishing that its tool offers, and checks that each run ends
   as chosen: the Finish tab, the linear files, or a finished picture;
6. saves a screenshot of each tab, the runs' logs, and `report.txt`, in OUT_DIR.

The exit code is 0 when everything worked, 1 when not; `report.txt` says what failed. It uses the settings
folder in ASTROPROC_HOME (the workflow gives it an empty one) and the real screen, so the screenshots are what a
user would see. What it can't judge is in `_tools/docs/RELEASE-AUDIT.md`, *Windows and other systems*.

Run from source (`python astrogui_main.py --first-run-check OUT`) it does the same with that copy's tools; the
set-up then uses `setup_uv.sh` or `Windows\\setup.bat`, as *Set up environment…* does.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import traceback
from pathlib import Path

# every tool a download carries, which Set up all tools must leave ready
EXPECTED_TOOLS = ("astroplan", "cometproc", "deepskyproc", "eclipseproc", "lunarproc", "planetproc", "solarproc")
SETUP_MINUTES = 60          # the set-up downloads Python and every tool's packages
SAMPLE_MINUTES = 30
DOWNLOAD_MINUTES = 15
READY_MINUTES = 2           # for the tools to be read again after the set-up
SETTLE_S = 0.3              # for the window to draw before a screenshot
EXPECTED_FILE = Path("dev") / "first_run_expected.txt"
# a Python warning on the tool's stderr ("...: RuntimeWarning: ..."), or a line that says it is one
_PY_WARNING = re.compile(r"\b\w*Warning\b:|^\s*warning\b", re.IGNORECASE)


# ----------------------------------------------------------------------------- the log's warnings (Qt-free)
def log_warnings(text: str) -> list[str]:
    """The warnings in a run's log (log.txt): the tools' warning events ("@ {json}" lines with level warning),
    each with its items, and Python's warnings on the tool's stderr ("! " lines)."""
    out = []
    for ln in text.splitlines():
        if ln.startswith("@ "):
            try:
                ev = json.loads(ln[2:])
            except ValueError:
                continue
            if isinstance(ev, dict) and ev.get("event") == "message" and ev.get("level") == "warning":
                items = ev.get("items") if isinstance(ev.get("items"), list) else []
                out.append(" ".join([str(ev.get("message", ""))] + [f"- {i}" for i in items]).strip())
        elif ln.startswith("! ") and _PY_WARNING.search(ln[2:]):
            out.append(ln[2:].strip())
    return out


def read_expected(path: Path) -> list[re.Pattern]:
    """The warnings known to be expected: one regular expression a line; blank lines and # comments left out."""
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [re.compile(s) for s in (ln.strip() for ln in lines) if s and not s.startswith("#")]


def unexpected(warnings: list[str], expected: list[re.Pattern]) -> list[str]:
    return [w for w in warnings if not any(p.search(w) for p in expected)]


def missing_tools(tools: dict) -> list[str]:
    """The expected tools that aren't found, or have no Python environment of their own."""
    out = []
    for name in EXPECTED_TOOLS:
        t = tools.get(name)
        if t is None or not t.ok or t.launcher is None or t.launcher.kind != "venv":
            out.append(name)
    return out


# ----------------------------------------------------------------------------- the check, with the window
class _Check:
    def __init__(self, out: Path):
        self.out = out
        self.lines: list[str] = []
        self.ok = True
        self.app = None
        self.win = None

    def watch_questions(self) -> None:
        """Any other question the window asks (a modal message box) is noted in the report and answered with its
        default button, as a new user pressing Enter would; without this the check would wait for a click."""
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication, QMessageBox

        def look() -> None:
            box = QApplication.activeModalWidget()
            if isinstance(box, QMessageBox):
                btn = box.defaultButton() or (box.buttons()[0] if box.buttons() else None)
                self.say(f"a question: {box.windowTitle()}: {box.text()[:200]!r}, answered "
                         f"{btn.text().replace('&', '') if btn else 'by closing it'}")
                if btn is not None:
                    btn.click()
                else:
                    box.reject()
        self._watch = QTimer()
        self._watch.timeout.connect(look)
        self._watch.start(1000)

    def say(self, text: str) -> None:
        self.lines.append(text)
        try:
            print(text, flush=True)
        except (AttributeError, OSError):        # no console (windowed program)
            pass

    def fail(self, text: str) -> None:
        self.ok = False
        self.say("FAIL: " + text)

    def pump(self, seconds: float = 0.2) -> None:
        end = time.monotonic() + seconds
        while True:
            self.app.processEvents()
            if time.monotonic() >= end:
                return
            time.sleep(0.02)

    def wait(self, pred, minutes: float, every: float = 60.0, what: str = "") -> bool:
        """Wait for pred(), saying every so often that it is still waiting (the workflow's log shows it)."""
        t0 = time.monotonic()
        last = t0
        while time.monotonic() - t0 < minutes * 60:
            self.pump(0.2)
            if pred():
                return True
            if what and time.monotonic() - last > every:
                last = time.monotonic()
                self.say(f"     ... {what}, {int((last - t0) / 60)} min")
        return pred()

    def shot(self, name: str, widget=None) -> None:
        """A screenshot of the window (or a widget of it), as drawn now."""
        self.pump(SETTLE_S)
        w = widget or self.win
        path = self.out / "screenshots" / f"{name}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        if not w.grab().save(str(path)):
            self.say(f"     (screenshot {name} not saved)")

    def keep_log(self, job, name: str) -> str:
        """Copy a run's log into OUT_DIR; its text ("" when there is none)."""
        if job is None or not job.log_path:
            return ""
        try:
            text = Path(job.log_path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        (self.out / "logs").mkdir(parents=True, exist_ok=True)
        (self.out / "logs" / f"{name}.txt").write_text(text, encoding="utf-8")
        return text

    # -- the steps
    def setup(self) -> bool:
        from .core.jobs import SETUP_ALL, Job
        win = self.win
        if not self.wait(lambda: win.tools and not win._loading, 2):
            self.fail("the tools weren't found")
            return False
        self.say(f"tools found: {', '.join(sorted(win.tools))}")
        self.shot("01-first-start")
        if not win.offer_setup_all(ask=False):           # not offered (from source, or nothing to set up)
            if not missing_tools(win.tools):
                self.say("set up: every tool was set up already")
                return True
            win.queue.add(Job(tool=SETUP_ALL, command=SETUP_ALL, root=str(win.tools_dir)), front=True, start=True)
        job = next((j for j in win.queue.jobs if j.command == SETUP_ALL), None)
        t0 = time.monotonic()
        done = self.wait(lambda: job.status not in ("queued", "running"), SETUP_MINUTES, what="setting up the tools")
        self.say(f"set up: {job.status} in {(time.monotonic() - t0) / 60:.1f} min (exit code {job.exit_code})")
        self.keep_log(job, "setup-all")
        self.shot("02-after-setup")
        if not done or job.status != "done":
            self.fail("Set up all tools didn't finish" if not done else f"Set up all tools {job.status}")
        self.wait(lambda: not win._loading and not missing_tools(win.tools), READY_MINUTES)
        miss = missing_tools(win.tools)
        if miss:
            self.fail(f"not ready after Set up all tools: {', '.join(miss)}")
            return False
        self.say(f"ready: all {len(EXPECTED_TOOLS)} tools")
        return True

    def tour_and_sample(self, expected: list[re.Pattern]) -> None:
        win = self.win
        tour = win.start_tour()
        if tour is None:
            self.fail("the tour didn't start")
            return
        for i in range(len(tour.steps)):
            self.pump(SETTLE_S)
            self.shot(f"tour-{i + 1:02d}")
            if i < len(tour.steps) - 1:
                tour.next()
        ok, why = win._sample_ready()
        if not ok:
            self.fail(f"Try the sample can't be pressed: {why}")
            return
        tour.finish("sample")           # the last step's Try the sample
        self.pump(SETTLE_S)
        dialog = win.sample_dialog
        real = next((s for b, s in dialog.choices if s is not None and b.isEnabled()), None)
        if real is not None:
            self._one_sample(dialog, real.id, "real", expected)
            dialog = win.try_sample()
        self._one_sample(dialog, None, "sample", expected)

    def _one_sample(self, dialog, set_id: str | None, name: str, expected: list[re.Pattern]) -> None:
        """Try the sample with this choice (None: the synthetic one): the dialog, the download, the run and its warnings."""
        win = self.win
        if not dialog.pick(set_id):
            self.fail(f"Try the sample doesn't offer {set_id or 'the synthetic sample'}")
            dialog.reject()
            return
        self.shot(f"try-{name}", dialog)
        known = {j.id for j in win.queue.jobs}
        dialog.go()
        self.wait(lambda: not dialog.isVisible() or not dialog._working, DOWNLOAD_MINUTES, what="downloading the photos")
        job = None
        for _ in range(50):
            self.pump(0.1)
            job = next((j for j in win.queue.jobs if j.id not in known and j.command == "run"), None)
            if job is not None:
                break
        if job is None:
            self.fail(f"Try the sample started no run: {dialog.step.text()}")
            dialog.reject()
            return
        self.say(f"{name}: {job.describe()}")
        t0 = time.monotonic()
        done = self.wait(lambda: job.status not in ("queued", "running"), SAMPLE_MINUTES, what="running the sample")
        self.say(f"{name}: {job.status} in {(time.monotonic() - t0) / 60:.1f} min (exit code {job.exit_code})")
        text = self.keep_log(job, name)
        self.shot(f"03-after-{name}")
        if not done or job.status != "done":
            self.fail("the sample run didn't finish" if not done else f"the sample run {job.status}")
        warns = log_warnings(text)
        bad = unexpected(warns, expected)
        self.say(f"{name} warnings: {len(warns)}, not expected: {len(bad)}")
        for w in bad:
            self.fail(f"a warning not known to be expected: {w}")

    def guided(self) -> None:
        """Guide me on the sample's frames, once for each way of finishing that the tool offers (#1543): the questions answered, the run
        started from them, and what opens when it's done."""
        from .core import guide
        from .core import tour as tour_core
        win = self.win
        tool = tour_core.sample_tool(win.tools)
        lib = next((j.root for j in reversed(win.queue.jobs) if j.id in win._sample_jobs and j.before), "")     # (the synthetic one)
        if tool is None or not lib:
            self.fail("Guide me: there is no sample run to go on from")
            return
        was, gate = dict(os.environ), win.run_panel.library_gate
        win.run_panel.library_gate = lambda: True                   # a new user's first library question isn't what this is about
        os.environ.update(tour_core.sample_env(win.tools_dir))      # the sample's gear and site, as its own run has
        try:
            for finish in guide.offered(tool):
                self._one_guided(tool, finish, lib)
        finally:
            win.run_panel.library_gate = gate
            os.environ.clear()
            os.environ.update(was)

    def _one_guided(self, tool, finish: str, lib: str) -> None:
        from .core import guide
        win, rp = self.win, self.win.run_panel
        win.tabs.setCurrentWidget(rp)
        win._pick_tool(tool.name)
        if not rp.start_guide(ask_what=True):
            self.fail(f"Guide me didn't open for {tool.name}")
            return
        page = rp.guide_page
        page.root.setText(lib)
        self.wait(lambda: page.items is not None or "couldn't be listed" in page.found_lab.text(), 2)
        page.finishes[finish].setChecked(True)
        page.checks[False].setChecked(True)
        self.shot(f"guide-{finish}-1-questions")
        self.say(f"Guide me, {finish}: {page.found_lab.text()} {page.summary_lab.text()}")
        if not page.items:
            self.fail(f"Guide me, {finish}: it didn't say what is in the sample's folder")
        known = {j.id for j in win.queue.jobs}
        rp.run_btn.click()
        job = next((j for j in win.queue.jobs if j.id not in known), None)
        if job is None:
            self.fail(f"Guide me, {finish}: Start added no run")
            return
        t0 = time.monotonic()
        self.wait(lambda: job.status not in ("queued", "running"), SAMPLE_MINUTES, what="running the sample")
        self.pump(1.0)
        self.keep_log(job, f"guide-{finish}")
        dialog = win.results_panel.linear_dialog
        opened = {guide.HERE: win.finish_panel.is_open(), guide.ELSEWHERE: dialog is not None and dialog.isVisible(),
                  guide.AUTO: not job.ending}[finish]
        self.wait(lambda: finish != guide.HERE or not win.finish_panel.page.picture.isNull(), 1)
        self.shot(f"guide-{finish}-2-ending", dialog if finish == guide.ELSEWHERE and opened else None)
        self.say(f"Guide me, {finish}: {job.status} in {(time.monotonic() - t0) / 60:.1f} min, {'opened' if opened else 'nothing opened'}")
        if job.status != "done" or not opened:
            self.fail(f"Guide me, {finish}: the run {job.status}" + ("" if opened else ", and its ending didn't open"))
        if dialog is not None:
            dialog.close()
        win.finish_panel.close_page(tell=False)

    def tabs(self) -> None:
        win = self.win
        for i in range(win.tabs.count()):
            win.tabs.setCurrentIndex(i)
            name = re.sub(r"[^A-Za-z0-9]+", "-", win.tabs.tabText(i)).strip("-").lower()
            self.shot(f"tab-{i + 1}-{name}")


def run(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    out = Path(args[1] if len(args) > 1 and args[0] == "--first-run-check" else "first-run-check").resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ["ASTROGUI_NO_OPEN"] = "1"            # no file manager or browser opens on the runner
    check = _Check(out)
    try:
        from PySide6.QtWidgets import QApplication
        from .core.paths import is_frozen
        check.say(f"frozen: {is_frozen()}")
        check.say(f"settings folder: {os.environ.get('ASTROPROC_HOME', '(default)')}")
        app = QApplication.instance() or QApplication(["AstroProc"])
        from .ui.common import apply_dark_theme
        apply_dark_theme(app)
        check.app = app
        from .ui.main_window import MainWindow
        win = MainWindow()
        # the check answers the start's questions itself: it presses Set up all tools and takes the tour at its own
        # pace, and a new user has no unfinished run to resume. Asked anyway, a question would wait for a click.
        win._tour_pending = False
        win._setup_all_offered = True
        win._resume_offered = True
        check.watch_questions()
        win.resize(1280, 860)
        win.show()
        check.win = win
        tools_dir = Path(win.tools_dir)        # the one beside the program, unless the settings name another
        check.say(f"tools folder: {tools_dir}")
        expected = read_expected(tools_dir / EXPECTED_FILE)
        check.say(f"expected warnings: {len(expected)} patterns from {EXPECTED_FILE.as_posix()}")
        if check.setup():
            check.tour_and_sample(expected)
            check.guided()
        check.tabs()
        win.close()
    except Exception:       # noqa: BLE001 (whatever went wrong is the report)
        check.fail("\n" + traceback.format_exc())
    finally:
        if getattr(check, "_watch", None) is not None:
            check._watch.stop()         # a later question in this program is not this check's to answer
    check.say("first-run check ok" if check.ok else "first-run check FAILED")
    (out / "report.txt").write_text("\n".join(check.lines) + "\n", encoding="utf-8")
    return 0 if check.ok else 1
