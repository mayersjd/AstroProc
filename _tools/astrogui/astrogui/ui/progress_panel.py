"""The current (or chosen) job: stages, progress, review checkpoint, log."""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QPalette, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextOption
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QSizePolicy, QTextEdit,
                               QToolButton, QVBoxLayout, QWidget)

from ..core.jobs import (EXIT_TEXT, STATUS_FAILED, STATUS_NOTHING, STATUS_PAUSED, STATUS_RUNNING, WARN_ITEM, EventTracker, Job,
                         review_text)
from ..core import framebrowser, guide
from .console_line import ConsoleLine
from .common import (BUG_REPORT_TIP, DISABLED_TEXT, LOG_COLOUR, MUTED, NAVY, STATUS_COLOUR, SURFACE, STATUS_TEXT, ChipStrip, ElidedLabel,
                     FlowLayout, WrapLabel, open_path, scaled_font, set_applies, show_in_folder, status_html)

# a stage chip's background and text, in the status colours (UI style guide: Progress and stages)
CHIP = {"pending": (SURFACE["hover"], MUTED), "running": (STATUS_COLOUR["running"], NAVY),
        "done": (STATUS_COLOUR["done"], NAVY), "skipped": (SURFACE["window"], DISABLED_TEXT),
        "failed": (STATUS_COLOUR["failed"], NAVY), "cancelled": (STATUS_COLOUR["cancelled"], NAVY)}
CHIP_TIP = {"pending": "Not run (yet)", "running": "Running", "done": "Done", "skipped": "Skipped",
            "failed": "Failed here", "cancelled": "Cancelled here"}
LOG_MAX_LINES = 20000
IDLE_TITLE = "No run yet"
IDLE_HINT = "Pick a tool and start a run in the Run tab: its stages, progress and log show here (earlier runs: Queue tab)."

WARN_COLOUR = STATUS_COLOUR["paused"]
WARN_PREFIX = re.compile(r"^WARNING:?\s*")
WARN_BULLET = "\u2022 "                 # the bullet and its space: the width the wrapped lines are indented by
ITEM_BULLET = "\u25e6 "                 # a warning's items, one level in under it


def _breakable(text: str) -> str:
    """Escaped for the rich-text banner, with a line break allowed after every slash. Without it a long
    path with no spaces is one unbreakable word, and sets the banner's (and so the window's) minimum width."""
    return html.escape(text).replace("\\", "\\\u200b").replace("/", "/\u200b")


def result_folder(j: Job | None) -> str | None:
    """The folder a run wrote (what "Show results" opens), or None when it has written nothing yet."""
    if not j:
        return None
    for out in reversed(list(j.sessions.values())):
        if out and Path(out).exists():
            return out
    for p in reversed(j.outputs):
        q = Path(p)
        if q.exists():
            return str(q if q.is_dir() else q.parent)
    return None


LIBRARY_DOC = "docs/LIBRARY.md"          # how to arrange a photo library (#479)


class ProgressPanel(QWidget):
    continue_requested = Signal(object, object)     # Job, review (True/False/None = as the tool says)
    cancel_requested = Signal()
    hold_requested = Signal()                        # pause the running run, or resume it (#235)
    show_results = Signal(str)                       # folder
    report_requested = Signal(object)                # Job: make its bug-report bundle
    retry_requested = Signal(object)                 # Job: run it again (the failed run's banner)
    copy_error_requested = Signal(object)            # Job: copy its crash's error and stack trace (#241)
    frames_requested = Signal(list)                  # the run folders with frames to check (#202)
    finish_requested = Signal(object)                # Job: open its picture for you to finish (#1543)
    idle_changed = Signal(bool)                      # True: no run shown, the panel is one line
    log_shown_changed = Signal(bool)                 # the full log opened or folded away (#842)
    help_requested = Signal(str)                     # a guide to show in the Help tab (docs/LIBRARY.md)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.job: Job | None = None
        self.tracker = None
        self.settings = None             # AstroProc's settings (the main window sets them): the log open or not
        self._warnings = 0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)

        top = FlowLayout()
        # Nothing here may set the window's minimum width: a long title, message or path, or many stage
        # chips, once pushed the whole window wider after a run (the window-size bugs came back). Long text is
        # shortened with "…" (full text in the tooltip), the chips scroll, and the row of buttons wraps
        # under the title when there is no room beside it.
        self.title = ElidedLabel(IDLE_TITLE, min_width=60, hint_cap=520)
        f = self.title.font()
        f.setBold(True)
        self.title.setFont(f)
        top.addWidget(self.title, 1)
        self.status = QLabel()
        self.status.setMinimumWidth(0)
        top.addWidget(self.status)
        self.status_more = ElidedLabel(min_width=0, hint_cap=300)
        self.status_more.setObjectName("muted")
        top.addWidget(self.status_more)
        self.results_btn = QPushButton("Show results")
        self.results_btn.setToolTip("What this run wrote, in the Results tab")
        self.results_btn.clicked.connect(self._show_results)
        self.log_btn = QPushButton("Open log file")
        self.log_btn.setToolTip("The whole log of this run, in your text editor")
        self.log_btn.clicked.connect(lambda: self.job and self.job.log_path and open_path(self.job.log_path, self))
        self.report_btn = QPushButton("Bug report")
        self.report_btn.setToolTip(BUG_REPORT_TIP)
        self.report_btn.clicked.connect(lambda: self.job and self.report_requested.emit(self.job))
        self.held = False
        self.hold_btn = QPushButton("Pause run")
        self.hold_btn.setToolTip("Stop this run where it is, to free the computer for a while, and carry on later "
                                 "from the same point")
        self.hold_btn.clicked.connect(self.hold_requested.emit)
        self.cancel_btn = QPushButton("Cancel run")
        self.cancel_btn.setToolTip("Stop this run now (you are asked first)")
        self.cancel_btn.clicked.connect(self.cancel_requested.emit)
        for b in (self.results_btn, self.hold_btn, self.cancel_btn):
            top.addWidget(b)
        lay.addLayout(top)

        self.chip_strip = ChipStrip()
        self.chips_row = self.chip_strip.row
        lay.addWidget(self.chip_strip)
        self._chips: dict[str, QLabel] = {}

        pr = QHBoxLayout()
        self.bar = QProgressBar()
        self.bar.setTextVisible(True)
        self._bar_status = ""
        pr.addWidget(self.bar, 1)
        self.msg = ElidedLabel(min_width=120, hint_cap=420)
        pr.addWidget(self.msg)
        lay.addLayout(pr)
        self.session_lab = ElidedLabel()
        self.session_lab.setObjectName("muted")
        lay.addWidget(self.session_lab)

        self.banner = QFrame()
        self.banner.setObjectName("banner")
        bl = QVBoxLayout(self.banner)
        self.banner_lab = WrapLabel()
        self.banner_lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        bl.addWidget(self.banner_lab)
        bb = FlowLayout()
        self.review_open = QPushButton("Open review folder")
        self.review_open.setToolTip("The folder with what to check, in your file manager")
        self.review_open.clicked.connect(self._open_review)
        self.review_show = QPushButton("Look at it in Results")
        self.review_show.setToolTip("The pictures and files so far, in the Results tab")
        self.review_show.clicked.connect(self._show_results)
        self.review_frames = QPushButton("Check frames…")
        self.review_frames.setToolTip("Step through the night's light frames with their grades, and accept or reject "
                                      "one by hand before the run goes on")
        self.review_frames.clicked.connect(lambda: self.job and self.frames_requested.emit(self.frame_runs(self.job)))
        bb.addWidget(self.review_open)
        bb.addWidget(self.review_show)
        bb.addWidget(self.review_frames)
        bb.addStretch(1)
        self.cont_nopause = QPushButton("Continue to the end")
        self.cont_nopause.setToolTip("Continue and don't pause at later review points (Shift+F8)")
        self.cont_nopause.clicked.connect(lambda: self.job and self.continue_requested.emit(self.job, False))
        self.cont = QPushButton("Continue")
        self.cont.setObjectName("primary")
        self.cont.setToolTip("Continue the run from where it paused (F8, from any tab)")
        self.cont.clicked.connect(lambda: self.job and self.continue_requested.emit(self.job, None))
        bb.addWidget(self.cont_nopause)
        bb.addWidget(self.cont)
        bl.addLayout(bb)
        lay.addWidget(self.banner)
        self.banner.hide()

        # a failed run says what to do next (UI style guide, principle 4), with Run again beside it
        self.fail_banner = QFrame()
        self.fail_banner.setObjectName("errorbanner")
        fbl = QVBoxLayout(self.fail_banner)
        self.fail_lab = WrapLabel()
        self.fail_lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        fbl.addWidget(self.fail_lab)
        fb = FlowLayout()
        self.retry_btn = QPushButton("Run again")
        self.retry_btn.setToolTip("Queue this run again, with the same folder and settings, and start it")
        self.retry_btn.clicked.connect(lambda: self.job and self.retry_requested.emit(self.job))
        fb.addWidget(self.retry_btn)
        self.copy_err_btn = QPushButton("Copy error")
        self.copy_err_btn.setToolTip("Copy the error and its stack trace, with paths and your name taken out, "
                                     "to paste into a GitHub issue")
        self.copy_err_btn.clicked.connect(lambda: self.job and self.copy_error_requested.emit(self.job))
        fb.addWidget(self.copy_err_btn)
        fb.addStretch(1)
        fbl.addLayout(fb)
        lay.addWidget(self.fail_banner)
        self.fail_banner.hide()

        # a run that found nothing to process says where it looked and what to do (principle 4)
        self.nothing_banner = QFrame()
        self.nothing_banner.setObjectName("banner")
        nbl = QVBoxLayout(self.nothing_banner)
        self.nothing_lab = WrapLabel()
        self.nothing_lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                                 | Qt.TextInteractionFlag.LinksAccessibleByMouse
                                                 | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        self.nothing_lab.setOpenExternalLinks(False)
        self.nothing_lab.linkActivated.connect(lambda href: self.help_requested.emit(href.removeprefix("help:")))
        nbl.addWidget(self.nothing_lab)
        lay.addWidget(self.nothing_banner)
        self.nothing_banner.hide()
        self.input_hints: dict[str, tuple[str, str]] = {}      # tool -> (title, what it looks for): the main window

        # a run that you finish yourself (Guide me, #1543) says that its picture is ready
        self.ready_banner = QFrame()
        self.ready_banner.setObjectName("banner")
        rbl = FlowLayout(self.ready_banner)
        rbl.setContentsMargins(8, 6, 8, 6)
        self.ready_lab = WrapLabel()
        rbl.addWidget(self.ready_lab, 1)
        self.finish_btn = QPushButton()
        self.finish_btn.setObjectName("primary")
        self.finish_btn.clicked.connect(lambda: self.job and self.finish_requested.emit(self.job))
        rbl.addWidget(self.finish_btn)
        lay.addWidget(self.ready_banner)
        self.ready_banner.hide()

        # At a glance (#842): what runs, how far it has got and whether anything needs you. The tool's own lines
        # are a click away: the latest one shows beside Full log, with how many warnings there were, and every
        # line stays in the log file (Open log file, the bug report).
        self.details = QWidget()
        dl = QHBoxLayout(self.details)
        dl.setContentsMargins(0, 0, 0, 0)
        self.log_toggle = QToolButton()
        self.log_toggle.setCheckable(True)
        self.log_toggle.setText("Full log")
        self.log_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.log_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.log_toggle.setToolTip("Every line the tool writes during the run (Ctrl+L)")
        self.log_toggle.toggled.connect(self._log_toggled)
        dl.addWidget(self.log_toggle)
        self.warn_lab = QLabel()
        self.warn_lab.setStyleSheet(f"color: {WARN_COLOUR};")
        self.warn_lab.setToolTip("The warnings are in the full log")
        self.warn_lab.hide()
        dl.addWidget(self.warn_lab)
        self.last_line = ElidedLabel(min_width=40, hint_cap=600)
        self.last_line.setObjectName("muted")
        dl.addWidget(self.last_line, 1)
        dl.addWidget(self.log_btn)
        dl.addWidget(self.report_btn)
        lay.addWidget(self.details)

        # A rich-text box, not a plain-text one: a warning is a bullet with a hanging indent and a little space
        # around it, and a plain-text box ignores both. Lines wrap at the window's edge (anywhere inside a long
        # path with no spaces), so nothing needs the horizontal scroll bar.
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.document().setMaximumBlockCount(LOG_MAX_LINES)
        self.log.setFont(scaled_font(mono=True, rel=0.9))
        self.log.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self.log.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.log.setMinimumHeight(self.log.fontMetrics().height() * 3 + 8)     # three lines; the panel scrolls
        lay.addWidget(self.log, 1)
        self._loaded_lines = 0           # lines of the shown run's log file read when it was shown
        self._log_states: dict[str, str] = {}      # its stages as the log tells them (no live tracker)
        self.idle_hint = ElidedLabel(IDLE_HINT, min_width=40)      # one line, so the idle panel stays one line
        self.idle_hint.setObjectName("muted")
        lay.addWidget(self.idle_hint)
        # the command line (#214): always there, idle or not, so a run can be typed at any time
        self.console = ConsoleLine()
        lay.addWidget(self.console)
        self._busy_parts = (self.chip_strip, self.bar, self.msg, self.session_lab, self.details, self.results_btn,
                            self.cancel_btn)
        self._refresh_buttons()
        self._set_idle(True)

    # ---------------------------------------------------------------- idle (no run shown)

    def is_idle(self) -> bool:
        return self.job is None

    @staticmethod
    def frame_runs(job: Job) -> list[str]:
        """The run's folders (one a night) whose frames can be checked: those with a manifest.csv of lights."""
        return [str(v) for v in dict.fromkeys(job.sessions.values()) if v and framebrowser.has_frames(v)]

    def _set_idle(self, idle: bool) -> None:
        """With no run to show, the panel is one line and a hint, not an empty progress bar and log box that
        took 40 % of the window."""
        for w in self._busy_parts:
            w.setVisible(not idle)
        self.log.setVisible(not idle and self.log_toggle.isChecked())
        self.idle_hint.setVisible(idle)
        if idle:
            self.title.setText(IDLE_TITLE)
            self.status.setText("")
            self.status_more.setText("")
            self.banner.hide()
            self.fail_banner.hide()
            self.nothing_banner.hide()
        self._fit_policy()
        self.idle_changed.emit(idle)

    # ---------------------------------------------------------------- the full log, folded or open (#842)

    def log_shown(self) -> bool:
        return self.log_toggle.isChecked()

    def restore_log_shown(self) -> None:
        """Open the full log if it was open when AstroProc last closed (folded at first)."""
        if self.settings is not None:
            self.log_toggle.setChecked(bool(self.settings.get("full_log", False)))

    def _log_toggled(self, shown: bool) -> None:
        self.log_toggle.setArrowType(Qt.ArrowType.DownArrow if shown else Qt.ArrowType.RightArrow)
        self.log.setVisible(shown and not self.is_idle())
        if shown:
            bar = self.log.verticalScrollBar()
            bar.setValue(bar.maximum())
        if self.settings is not None:
            self.settings.set("full_log", bool(shown))
        self._fit_policy()
        self.log_shown_changed.emit(shown)

    def _fit_policy(self) -> None:
        """Only an open log asks for room; otherwise the panel is as tall as what it shows."""
        grow = not self.is_idle() and self.log_toggle.isChecked()
        self.setSizePolicy(QSizePolicy.Policy.Preferred,
                           QSizePolicy.Policy.Expanding if grow else QSizePolicy.Policy.Maximum)
        self.updateGeometry()

    def _note_line(self, text: str) -> None:
        """The latest line beside Full log, and the warnings counted."""
        if text.startswith(WARN_ITEM) or not text.strip():    # a warning's items stay with it in the full log
            return
        if text.startswith("WARNING"):
            self._warnings += 1
            n = self._warnings
            self.warn_lab.setText(f"{n} warning{'s' if n != 1 else ''}")
            self.warn_lab.show()
        self.last_line.setText(WARN_PREFIX.sub("", text.strip()))

    # ---------------------------------------------------------------- showing a job
    def show_job(self, job: Job, tracker=None, stages: list[str] | None = None) -> None:
        """Show a job: live (tracker given) or from its log file."""
        was_idle = self.job is None
        self.job = job
        self.tracker = tracker
        self.held = False
        if was_idle:
            self._set_idle(False)
        self.title.setText(job.describe())
        self.title.setToolTip(job.describe(long=True))
        chip_stages = tracker.stages if tracker else (stages or [])
        self.log.clear()
        self._warnings = 0
        self.warn_lab.hide()
        self.last_line.setText("")
        self._loaded_lines, self._log_states = 0, {}
        # A live job is reloaded from its log file too: clearing without it left a running job's log blank
        # whenever the job was shown again (clicked in the Queue tab), with only new lines appearing.
        if job.log_path and Path(job.log_path).exists():
            self._load_log(Path(job.log_path), chip_stages)
        self._build_chips(chip_stages)
        self.update_job()

    def append_live(self, text: str, err: bool, n: int = 0) -> None:
        """A line from the running job. `n` is the log file's line count with it: a line the file already
        had when the run was shown was loaded from it, and isn't added twice (the command line was, when the
        run's thread wrote it just before the window read the file)."""
        if n and n <= self._loaded_lines:
            return
        self.append(text, err)

    def _load_log(self, path: Path, stages: list[str] | None = None) -> None:
        try:
            all_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return
        self._loaded_lines = len(all_lines)
        lines = all_lines[-LOG_MAX_LINES:]
        # The log file keeps the tools' events as raw "@ {json}" lines and nothing else of them, so their
        # readable lines (stages, warnings and their items, the pause) are made again here, by a tracker of
        # its own: the job's counts and state are left alone. Its stage states colour the chips of a run that
        # isn't live (one clicked in the Queue tab), which otherwise all looked as if nothing had run.
        scratch = EventTracker(Job(tool=self.job.tool, command=self.job.command, start_stage=self.job.start_stage),
                               list(stages or []), [])
        self._log_states = scratch.stage_state
        for ln in lines:
            if ln.startswith("@ "):
                try:
                    ev = json.loads(ln[2:])
                except ValueError:
                    continue
                if not isinstance(ev, dict) or "event" not in ev:
                    continue
                try:
                    text = scratch.handle(ev)
                except Exception:   # noqa: BLE001  (an odd event must not stop the log from showing)
                    continue
                if text:
                    self.append(text, ev.get("event") == "error")
                continue
            self.append(ln[2:] if ln.startswith("! ") else ln, ln.startswith("! "))

    def _build_chips(self, stages: list[str]) -> None:
        while self.chips_row.count():
            it = self.chips_row.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self._chips = {}
        for s in stages:
            lab = QLabel(s)
            lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lab.setMinimumWidth(80)
            self.chips_row.addWidget(lab)
            self._chips[s] = lab
        self.chips_row.addStretch(1)
        self.chip_strip.reserve(self.fontMetrics().height() + 6)     # the chip's text plus its 2 px padding
        self._paint_chips()

    def _paint_chips(self) -> None:
        states = self.tracker.stage_state if self.tracker else self._log_states
        for s, lab in self._chips.items():
            st = states.get(s, "done" if self.job and self.job.status == "done" else "pending")
            if self.job and self.job.status in ("failed", "cancelled") and st == "running":
                st = self.job.status           # the stage it stopped in, not still "running"
            bg, fg = CHIP.get(st, CHIP["pending"])
            lab.setStyleSheet(f"background:{bg}; color:{fg}; border-radius:9px; padding:2px 10px;")
            lab.setToolTip(CHIP_TIP.get(st, st))

    def update_job(self) -> None:
        job = self.job
        if not job:
            return
        self._show_status(job)
        self._show_progress(job)
        self._colour_bar(job.status)
        self._paint_chips()
        self._show_review(job)
        self._show_failure(job)
        self._show_nothing(job)
        self._show_ready(job)
        self._refresh_buttons()

    def _show_status(self, job) -> None:
        """The run's status, its warning count and (where the window has no word for it) its exit code."""
        txt = status_html(job.status)
        if job.warnings:
            txt += (f"&nbsp;&nbsp;·&nbsp;&nbsp;<span style='color:{WARN_COLOUR}'>"
                    f"{job.warnings} warning{'s' if job.warnings != 1 else ''}</span>")
        self.status.setText(txt)
        # the exit code is the command line's word for the status beside it: a tooltip, and on screen only when
        # it is one the window has no word for
        code = job.exit_code
        if job.status == "cancelled":       # the code is the kill's, not the tool's (#486)
            self.status.setToolTip("Stopped with Cancel")
        else:
            self.status.setToolTip(f"Exit code {code}: {EXIT_TEXT.get(code, 'error')}" if code not in (None, 0) else "")
        self.status_more.setText(f"(exit {code})" if code is not None and code not in EXIT_TEXT
                                 and job.status != "cancelled" else "")

    def _show_progress(self, job) -> None:
        """The bar, the latest message and the session beside it."""
        t = self.tracker
        if t and job.status == STATUS_RUNNING:
            frac = t.fraction
            if frac is None:
                self.bar.setRange(0, 0)          # busy
            else:
                self.bar.setRange(0, 1000)
                self.bar.setValue(int(frac * 1000))
                self.bar.setFormat(f"{t.stage or ''}  {t.done}/{t.total}")
            self.msg.setText(f"⚠ {t.flag}" if getattr(t, "flag", "") else t.message[:120])
            self.session_lab.setText(t.session or "")
        else:
            self.bar.setRange(0, 1000)
            self.bar.setValue(1000 if job.status in ("done", "paused", "resumed", "failed") else 0)
            self.bar.setFormat(STATUS_TEXT.get(job.status, job.status))
            # a failed run's reason is in its banner; beside the bar it said the same again
            self.msg.setText(job.error[:200] if job.error and job.status != STATUS_FAILED else "")
            self.session_lab.setText("  ".join(f"{k} → {v}" for k, v in list(job.sessions.items())[:3]))

    def _show_review(self, job) -> None:
        """The paused-for-review banner, shown only while the run waits at a review point."""
        if job.status != STATUS_PAUSED:
            self.banner.hide()
            return
        nxt = job.resume_from or "the next stage"
        again = ", and pauses again at the next review point" if job.resume_review else ""
        if "gear check" in (job.review_message or "").lower():
            # the frames don't match the gear setup: nothing to edit in a list, a choice to make
            what = (f"Press <b>Continue</b> to use this gear anyway (the run goes on from <b>{_breakable(nxt)}"
                    f"</b>{again}), or fix the setup in the Gear tab, or pick another one in the Run tab, and run "
                    f"it again.")
        else:
            # the plain next step first: the tool's own words (lists to edit, columns) read as a task that had
            # to be done before going on (#474)
            what = (f"Look at what it found (<b>Look at it in Results</b>, or <b>Open review folder</b>). If it "
                    f"looks right, press <b>Continue</b>: the run goes on from <b>{_breakable(nxt)}</b>{again}. "
                    f"Nothing needs editing unless you want to change what it uses.")
        tool_says = _breakable(review_text(job.review_message))
        more = ""
        if tool_says:
            more = ("<br><br><b>To change what it uses</b> (optional): " if "gear check" not in
                    (job.review_message or "").lower() else "<br><br>") + tool_says
        self.banner_lab.setText(f"<b>Paused for review.</b> {what}{more}")
        self.review_frames.setVisible(bool(self.frame_runs(job)))
        set_applies(self.cont_nopause, job.resume_review,
                    "There are no later review points: Continue already runs to the end.")
        self.banner.show()

    def _show_failure(self, job) -> None:
        """The failed-run banner: where it failed, why, and what to do about it."""
        if job.status != STATUS_FAILED:
            self.fail_banner.hide()
            return
        where = next((s for s, st in self._stage_states().items() if st in ("failed", "running")), "")
        why = html.escape(job.error.strip()) if job.error else ""
        self.fail_lab.setText(
            f"<b>The run failed{' in ' + html.escape(where) if where else ''}.</b>"
            f"{' ' + _breakable(why) if why else ''}<br><br>"
            + ("The tool stopped on an unexpected error. If the message doesn't point to something you can "
               "fix, such as a full disk or a damaged file, it is most likely a fault in the tool: <b>Copy "
               "error</b> copies the error and its stack trace for a GitHub issue, and <b>Bug report</b> "
               "collects everything else that is needed to report it."
               + (f" The trace is also saved as {html.escape(Path(job.crash_file).name)} in the details folder of the run's folder."
                  if job.crash_file else "")
               if job.traceback else
               "The log below says what went wrong (<b>Open log file</b> has all of it). Fix what it points to, "
               "such as a missing file or a setting, then press <b>Run again</b>. If it looks like a fault in "
               "the tool, <b>Bug report</b> collects what is needed to report it."))
        self.copy_err_btn.setVisible(bool(job.traceback))
        self.fail_banner.show()

    def _show_nothing(self, job) -> None:
        """The found-nothing banner: what the tool looks for and where."""
        if job.status != STATUS_NOTHING:
            self.nothing_banner.hide()
            return
        title, looks = self.input_hints.get(job.tool, (job.tool, ""))
        where = f" in <b>{_breakable(job.root)}</b>" if job.root else ""
        self.nothing_lab.setText(
            f"<b>{html.escape(title)} found nothing to process</b>{where}."
            + (f" It looks for: {_breakable(looks)}." if looks else "")
            + "<br><br>Check the folder in the Run tab (<b>Browse…</b>, or <b>Whole library</b>) and that the "
            "files are where the tool's README says, then run it again. How to arrange your photos: "
            f"<a href=\"help:{LIBRARY_DOC}\">Library folders</a>.")
        self.nothing_banner.show()

    def _show_ready(self, job) -> None:
        """A finished run whose picture is yours to finish: what to press for it."""
        on = guide.ready(job)
        self.ready_banner.setVisible(on)
        if on:
            here = job.ending == guide.HERE
            self.ready_lab.setText(f"<b>{guide.READY}.</b> " + ("The picture opens in the Finish tab, with sliders for its look." if here else
                                                              "The linear file is there for the program you finish it in."))
            self.finish_btn.setText("Open the Finish tab" if here else "Show the linear file")

    def _stage_states(self) -> dict:
        return dict(self.tracker.stage_state) if self.tracker else dict(self._log_states)

    def _colour_bar(self, status: str) -> None:
        """The bar in its run's status colour (running blue, paused amber, done green, failed red), not the
        selection's indigo: the colour means the same as the status beside it."""
        self._bar_status = status
        pal = self.bar.palette()
        col = STATUS_COLOUR.get(status, STATUS_COLOUR["running"])
        pal.setColor(QPalette.ColorRole.Highlight, QColor(col))
        pal.setColor(QPalette.ColorRole.HighlightedText, QColor(NAVY))
        self.bar.setPalette(pal)

    def recolour_bar(self) -> None:
        """The bar's status colour again: Qt drops it when the application's stylesheet changes (#1576)."""
        if self._bar_status:
            self._colour_bar(self._bar_status)

    def set_held(self, held: bool) -> None:
        """The shown run has been paused by the user, or carries on (#235)."""
        self.held = held
        self._refresh_buttons()

    def _refresh_buttons(self) -> None:
        j = self.job
        self.hold_btn.setText("Resume run" if self.held else "Pause run")
        # a run paused for review can be ended too: Continue was the only way on (#474)
        for b, ok, why in ((self.cancel_btn, bool(j and j.status in (STATUS_RUNNING, STATUS_PAUSED)),
                            "This run isn't going."),
                           (self.hold_btn, bool(j and j.status == STATUS_RUNNING), "This run isn't going."),
                           (self.results_btn, bool(j and self._result_folder()), "This run has written no results yet."),
                           (self.log_btn, bool(j and j.log_path), "This run has no log yet."),
                           (self.report_btn, bool(j and j.log_path), "This run has no log yet.")):
            set_applies(b, True)
            if not ok:
                set_applies(b, False, why)

    def append(self, text: str, err: bool = False) -> None:
        """Add lines to the log. A warning is a bullet in the warning colour, on a line of its own with a
        hanging indent and a little space above and below, so one warning is easy to tell from the next; its
        items (lines starting WARN_ITEM) are sub-bullets under it, one level in. The log file keeps the tools'
        own lines and events as they are."""
        lines = text.split("\n")
        bar = self.log.verticalScrollBar()
        at_end = bar.value() >= bar.maximum() - 4
        for i, ln in enumerate(lines):
            nxt_item = i + 1 < len(lines) and lines[i + 1].startswith(WARN_ITEM)
            self._append_line(ln, err, nxt_item)
            self._note_line(ln)
        if at_end:
            self.log.moveCursor(QTextCursor.MoveOperation.End)
            bar.setValue(bar.maximum())

    def _append_line(self, text: str, err: bool, items_follow: bool) -> None:
        block = QTextBlockFormat()
        chars = QTextCharFormat()
        fm = self.log.fontMetrics()
        if text.startswith(WARN_ITEM):
            outer = fm.horizontalAdvance(WARN_BULLET)
            inner = fm.horizontalAdvance(ITEM_BULLET)
            block.setLeftMargin(outer + inner)
            block.setTextIndent(-inner)
            block.setBottomMargin(0 if items_follow else 3)
            chars.setForeground(QColor(WARN_COLOUR))
            parts = [(ITEM_BULLET, True), (text[len(WARN_ITEM):], False)]
        elif text.startswith("WARNING"):
            em = fm.horizontalAdvance(WARN_BULLET)
            block.setLeftMargin(em)
            block.setTextIndent(-em)
            block.setTopMargin(3)
            block.setBottomMargin(0 if items_follow else 3)
            chars.setForeground(QColor(WARN_COLOUR))
            parts = [(WARN_BULLET, True), (WARN_PREFIX.sub("", text), False)]
        else:
            if err or text.startswith("ERROR"):
                chars.setForeground(QColor(LOG_COLOUR["error"]))
            elif text.startswith(("PAUSED", "Run finished", "Finished:")):
                chars.setForeground(QColor(LOG_COLOUR["milestone"]))
                chars.setFontWeight(QFont.Weight.Bold)
            elif text.startswith(("###", "==")):
                chars.setForeground(QColor(LOG_COLOUR["heading"]))
                chars.setFontWeight(QFont.Weight.Bold)
            elif text.startswith("> "):
                chars.setForeground(QColor(LOG_COLOUR["command"]))
            parts = [(text, False)]
        doc = self.log.document()
        cur = QTextCursor(doc)
        cur.movePosition(QTextCursor.MoveOperation.End)
        if doc.isEmpty():
            cur.setBlockFormat(block)
        else:
            cur.insertBlock(block)          # exactly this block format: a new line never inherits the last one's
        for piece, bold in parts:
            fmt = QTextCharFormat(chars)
            if bold:
                fmt.setFontWeight(QFont.Weight.Bold)
            cur.insertText(piece, fmt)

    # ---------------------------------------------------------------- actions
    def _result_folder(self) -> str | None:
        return result_folder(self.job)

    def _show_results(self) -> None:
        f = self._result_folder()
        if f:
            self.show_results.emit(f)

    def _open_review(self) -> None:
        f = self._result_folder()
        if f:
            show_in_folder(f, self)
