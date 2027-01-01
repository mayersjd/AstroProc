"""The main window: a menu bar, the tool list, Run / Settings / Queue / Results / Planner / Gear / Site tabs, progress
and log; the help in a window of its own."""
from __future__ import annotations

import os
import threading
from pathlib import Path

from PySide6.QtCore import QByteArray, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QResizeEvent, QShortcut
from PySide6.QtWidgets import (QApplication, QFrame, QInputDialog, QLabel, QLayout, QListWidget, QListWidgetItem, QMainWindow,
                               QMessageBox, QScrollArea, QSplitter, QVBoxLayout,
                               QWidget)

from ..core.discovery import Tool, discover
from ..core.dropped import folder_from_drop
from ..core import jobs as jobs_mod
from ..core.jobs import (SETUP_ALL, STATUS_PAUSED, UPDATE_TITLE, Job, offer_setup_all, update_clone_job,
                         window_setup)
from ..core import (adjusting, bundle, fingerprint, gearlib, guide, linear, releaseupdate, resultslink, runnotice, sitelib, suite, updatecheck,
                    updating, usage)
from ..core import realsample
from ..core import tour as tour_core
from ..core.paths import app_dir, default_tools_dir, is_frozen, processed_dir, sub_dir, translocated
from ..core.state import AppSettings
from .app import restart_command, start_detached
from . import look, taborder
from .common import (ATTENTION, DEFAULT_UI_SCALE, KNOWN_TITLES, NIGHT_SHORTCUT, OPENED, ElidedLabel, EmptyOverlay, ask_choice, ScrollTabs, breakable, clamp_ui_scale, fit_to_screen, muted,
                     open_path, open_url, show_in_folder, tool_list_text, tool_title, use_column_store)
from .addphotos_dialog import AddPhotosDialog
from .dialogs import AboutDialog, AppSettingsDialog, ask_for_library, pictures_dir
from .doctor_dialog import DoctorDialog
from .nightmode import NightKey, NightMode
from .finish_panel import FinishPanel
from .gear_panel import GearPanel
from .help_panel import HelpPanel, HelpWindow
from .planner_panel import PlannerPanel
from .progress_panel import ProgressPanel, result_folder
from .queue import QueueController
from .queue_panel import QueuePanel
from .results_panel import ResultsPanel
from .run_panel import RunPanel
from .sample_dialog import SampleDialog
from .settings_panel import SettingsPanel
from .site_panel import SitePanel
from .tour import TourOverlay
from .update_dialog import UpdateDialog


# The smallest the window can be dragged to. It is set explicitly and the layout is told not to
# raise it (below): before, whatever label had the longest text decided the window's minimum width, so
# the window grew by itself when a run finished (a long message in the progress panel) and could be
# wider than a monitor, spanning two and impossible to shrink (the window-size bugs came back).
MIN_WINDOW = (720, 460)
FIRST_TOOL = "deepskyproc"           # the tool shown at the first start, when it is there
PLANNER_TOOL = "astroplan"           # the tool the Planner tab plans with (#137)
USAGE_EVERY_MS = 3000        # how often the status bar's CPU and memory use is updated during a run (#227)
UPDATE_AFTER_MS = 5000            # the update check waits until the window is up (#1231)



class MainWindow(QMainWindow):
    tools_loaded = Signal(object, bool)
    discovery_note = Signal(str)
    update_found = Signal(object)          # the newest release (a dict), or None: the update check (#1231)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)          # a folder dropped from the file manager sets the Run tab's folder (#27)
        app_icon = look.app_icon()
        if app_icon is not None:
            self.setWindowIcon(app_icon)         # title bar, taskbar, Alt-Tab (app.py sets it for every window)
        self.resize(1400, 900)          # cut down to the screen below (fit_to_screen)
        self.setMinimumSize(*MIN_WINDOW)
        if self.layout() is not None:
            self.layout().setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self._fitted_when_shown = False
        self.app_settings = AppSettings()
        use_column_store(self.app_settings)          # column widths are remembered here
        td = self.app_settings.get("tools_dir")
        self.tools_dir = Path(td) if td else default_tools_dir()
        self.setWindowTitle(suite.name(self.tools_dir))
        gearlib.use_tools_dir(self.tools_dir)          # every tool run reads this gear file
        sitelib.use_tools_dir(self.tools_dir)          # ... and this site file
        # never assumed: results go to <library>\\_processed, so a guess would make a second _processed
        self.library = self.app_settings.get("library") or ""
        self.tools: dict[str, Tool] = {}
        self._loading = False
        self._setup_all_offered = False     # asked once per start (a release's first start)
        self._resume_offered = False        # picking up after quitting mid-run: asked once per start (#217)
        self.queue = QueueController(self)
        self.queue.stop_long_stages = bool(self.app_settings.get("stop_long_stages", False))
        self.run_notices = bool(self.app_settings.get("run_notices", True))   # a desktop notice when a run ends (#1228)
        self._tray = None                   # its icon in the notification area, made the first time it's needed
        self._queue_ended = 0               # runs the queue finished since it was started, for the notice at its end
        self.doctor_dialog: DoctorDialog | None = None
        self.tour: TourOverlay | None = None
        self.sample_dialog: SampleDialog | None = None
        self._tour_pending = False          # the start asked for the tour when it's due (app.py)
        self._sample_jobs: set[str] = set()     # the tour's sample runs: their results open when they're done

        self._build_widgets()
        self._build_menus()
        self._connect_signals()
        # after a run: one click from the status bar to what it wrote
        self._last_results = ""
        self.results_link = QLabel()
        self.results_link.setTextFormat(Qt.TextFormat.RichText)
        self.results_link.linkActivated.connect(lambda _href: self._show_results(self._last_results))
        self.results_link.hide()
        self.statusBar().addPermanentWidget(self.results_link)
        # a new AstroProc is out: a quiet line with what's new, Update… and Skip this version (#1231)
        self.update_line = QLabel()
        self.update_line.setTextFormat(Qt.TextFormat.RichText)
        self.update_line.linkActivated.connect(self._update_link)
        self.update_line.hide()
        self.statusBar().addPermanentWidget(self.update_line)
        self.update_found.connect(self._update_checked)
        # during a run: the CPU and memory the tool and its workers use (#227)
        self.usage_meter = usage.UsageMeter()
        self.usage_label = QLabel()
        self.usage_label.hide()
        self.statusBar().addPermanentWidget(self.usage_label)
        self.usage_timer = QTimer(self)
        self.usage_timer.setInterval(USAGE_EVERY_MS)
        self.usage_timer.timeout.connect(self._show_usage)
        self.statusBar().showMessage("Looking for tools…")
        last = next((j for j in reversed(self.queue.jobs) if j.started), None)
        if last:
            self.progress.show_job(last)
        self.load_tools(force=False)
        self._show_update()
        QTimer.singleShot(UPDATE_AFTER_MS, self._check_for_update)

    def _build_widgets(self):
        """The tabs and panels."""
        # -- widgets
        self.tool_list = QListWidget()
        self.tool_list.setAccessibleName("Processing tools")
        self.tool_list.setIconSize(QSize(32, 32))          # the tool icons span both lines of an entry
        self.tool_list.setSpacing(2)
        self.tool_list.setMinimumWidth(200)
        # a long title is shortened with "…" (full name in the tooltip), not scrolled sideways
        self.tool_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.tool_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tool_list.setWordWrap(False)
        self.tool_list.currentItemChanged.connect(self._tool_selected)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(4, 4, 4, 4)
        ll.addWidget(QLabel("<b>Processing tools</b>"))
        ll.addWidget(self.tool_list, 1)
        self.tool_empty = EmptyOverlay(self.tool_list, "Finding tools…")      # until the tools have answered
        self.tools_note = muted()
        ll.addWidget(self.tools_note)

        self.settings_panel = SettingsPanel(self.app_settings)
        self.run_panel = RunPanel(self.app_settings, self.settings_panel.config_for)
        self.run_panel.setting_up = self._setting_up
        self.run_panel.summary_provider = self.settings_panel.summary
        self.run_panel.tools_provider = lambda: list(self.tools.values())
        self.run_panel.tool_wanted.connect(self._pick_tool)
        self.run_panel.jobs_provider = lambda: self.queue.jobs
        self.run_panel.time_provider = self._run_time
        self.queue_panel = QueuePanel(self.queue)
        self.results_panel = ResultsPanel()
        self.results_panel.tools_dir = self.tools_dir
        self.results_panel.writing = self._being_written
        self.results_panel.settings = self.app_settings      # the Gallery or Folders view, your covers (#80)
        self.results_panel.restore_view()
        self.results_panel.rerun_requested.connect(self.finish_again)
        self.finish_panel = FinishPanel()
        self.finish_panel.tools_dir = self.tools_dir
        self.finish_panel.back_to_results.connect(lambda run: self._show_results(run))
        self.finish_panel.show_run.connect(lambda run: self._show_results(run))
        self.finish_panel.runs_wanted.connect(self._queue_looks)
        self.results_panel.adjust_requested.connect(self.adjust_run)
        self.planner_panel = PlannerPanel(self.app_settings, self.settings_panel.config_for)
        self.gear_panel = GearPanel()
        self.site_panel = SitePanel()
        self.help_panel = HelpPanel()           # in a window of its own (Help ▸ User guide, F1: #137)
        self.help_panel.set_tools(self.tools_dir, {})      # the suite's guides don't wait for the tools
        self.help_window: HelpWindow | None = None
        self.progress = ProgressPanel()
        self.progress.settings = self.app_settings      # the full log open or folded, as last time (#842)
        self.progress.restore_log_shown()

        self.tabs = ScrollTabs()
        for panel, title, art in ((self.run_panel, "Run", "run"), (self.settings_panel, "Settings", "sliders"),
                                  (self.queue_panel, "Queue", "queue"), (self.results_panel, "Results", "results"),
                                  (self.finish_panel, "Finish", "finish"),
                                  (self.planner_panel, "Planner", "frame"), (self.gear_panel, "Gear", "camera"),
                                  (self.site_panel, "Site", "site")):
            i = self.tabs.addPanel(panel, title)
            ic = look.icon(art)
            if ic is not None:
                self.tabs.setTabIcon(i, ic)
        self.tabs.currentChanged.connect(self._tab_changed)
        self._shortcuts()

        right = QSplitter(Qt.Orientation.Vertical)
        right.addWidget(self.tabs)
        # The run panel scrolls when the window is short, instead of taking the room from the tabs: at the
        # minimum window a paused run left the tabs about 70 px (its banner, chips and log need more).
        self.progress_scroll = QScrollArea()
        self.progress_scroll.setWidgetResizable(True)
        self.progress_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.progress_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.progress_scroll.setWidget(self.progress)
        right.addWidget(self.progress_scroll)
        right.setSizes([560, 340])
        right.setCollapsible(0, False)
        right.setCollapsible(1, False)          # idle, the run panel is one line; never hidden entirely
        self._right = right
        self.progress.idle_changed.connect(self._progress_idle)
        self.progress.log_shown_changed.connect(self._log_shown_changed)
        self._progress_idle(self.progress.is_idle())
        main = QSplitter(Qt.Orientation.Horizontal)
        main.addWidget(left)
        main.addWidget(right)
        main.setSizes([260, 1140])
        self.setCentralWidget(main)
        self._left = left               # hidden in the focus view (View ▸ Focus on the run: #136)
        self.focused = False
        self.night = None               # NightMode, made when it is first turned on (#1253)

    def _build_menus(self):
        """The menu bar (#137): File, Tools and Help, with the photo library in use at its right end."""
        bar = self.menuBar()

        def item(menu, text, art, fn, tip="", key=""):
            a = menu.addAction(text)
            ic = look.icon(art) if art else None
            if ic is not None:
                a.setIcon(ic)
            if key:
                a.setShortcut(QKeySequence(key))
            a.setToolTip(tip)
            a.setStatusTip(tip)
            a.triggered.connect(lambda *_: fn())
            return a
        file_menu = bar.addMenu("&File")
        file_menu.setToolTipsVisible(True)
        item(file_menu, "Add photos…", "", self.add_photos, "Copy photos from a card or folder into your photo library")
        item(file_menu, "Library overview…", "", self.show_overview,
             "Which folders of your photo library were never processed, and which results an older version made")
        item(file_menu, "AstroProc settings…", "settings", self.open_settings,
             "The photo library, the tools folder, Python per tool and the UI scale (Ctrl+,)", "Ctrl+,")
        file_menu.addSeparator()
        item(file_menu, "Quit", "", self.close, "Close AstroProc (Ctrl+Q)", "Ctrl+Q")
        view_menu = bar.addMenu("&View")
        view_menu.setToolTipsVisible(True)
        self.focus_action = view_menu.addAction("Focus on the run")
        self.focus_action.setCheckable(True)
        self.focus_action.setShortcut(QKeySequence("Ctrl+Shift+F"))
        tip = ("Hide the tool list and give the run's log most of the window; the tabs, the Queue and Add to "
               "queue stay (Ctrl+Shift+F). It ends by itself when the queue has finished, but not at a pause for "
               "review.")
        self.focus_action.setToolTip(tip)
        self.focus_action.setStatusTip(tip)
        self.focus_action.toggled.connect(self.set_focus)
        self.night_action = view_menu.addAction("Night mode")
        self.night_action.setCheckable(True)
        self.night_action.setShortcut(QKeySequence(NIGHT_SHORTCUT))
        tip = (f"The whole window in red on black, to keep your eyes used to the dark at the telescope "
               f"({NIGHT_SHORTCUT} again to turn it off). Off at each start; judge finished pictures with it off.")
        self.night_action.setToolTip(tip)
        self.night_action.setStatusTip(tip)
        self.night_action.toggled.connect(self.set_night)
        self._night_key = NightKey(self, self.night_action.toggle)      # its keys in every other window
        tools_menu = bar.addMenu("&Tools")
        tools_menu.setToolTipsVisible(True)
        self.check_action = item(tools_menu, "Check setup", "doctor", self.check_setup,
                                 "Check what runs depend on (environments, ASTAP, disk space, gear and site files, "
                                 "online services) and see how to fix any problem")
        item(tools_menu, "Disk use…", "", self.show_disk_use,
             "How much space each target, run and tool takes in _processed, and the free space on its disk")
        help_menu = bar.addMenu("&Help")
        help_menu.setToolTipsVisible(True)
        item(help_menu, "User guide", "book", self.show_help, "The user guide and every README, inside AstroProc (F1)",
             "F1")
        self.tour_action = item(help_menu, "Take the tour", "star", self.start_tour,
                                "A short walk around the window, ending with a run on sample photos")
        self.sample_action = item(help_menu, "Try the sample…", "", self.try_sample,
                                  "Choose sample photos, real or synthetic, and see what a tool makes of them")
        item(help_menu, "Update AstroProc…", "", self.update_astroproc,
             "Look for a new version, see what an update would do, and go back to the one before")
        item(help_menu, "About AstroProc", "info", self.show_about)
        # elided in the middle, so a long path never pushes the menus aside (#461)
        self.lib_lab = ElidedLabel(min_width=80, mode=Qt.TextElideMode.ElideMiddle)
        self.lib_lab.setObjectName("muted")
        self.lib_lab.setContentsMargins(0, 0, 8, 0)
        bar.setCornerWidget(self.lib_lab, Qt.Corner.TopRightCorner)
        self._show_library()

    def _connect_signals(self):
        """The panels' signals connected."""
        # -- connections
        self.tools_loaded.connect(self._on_tools)
        self.discovery_note.connect(self.statusBar().showMessage)
        self.run_panel.library_gate = self.ensure_library
        self.planner_panel.library_gate = self.ensure_library
        self.run_panel.run_requested.connect(self._run_requested)
        self.run_panel.setup_requested.connect(self._setup_requested)
        self.run_panel.readme_requested.connect(self.show_tool_readme)
        self.run_panel.library_requested.connect(self.ensure_library)
        self.run_panel.add_photos_requested.connect(self.add_photos)
        self.run_panel.gear_requested.connect(lambda: self.tabs.setCurrentWidget(self.gear_panel))
        self.run_panel.site_requested.connect(lambda: self.tabs.setCurrentWidget(self.site_panel))
        self.run_panel.options_folded.connect(lambda _on: self._give_log_room())
        self.help_panel.tour_requested.connect(lambda: self.start_tour())
        self.run_panel.edit_settings.connect(lambda: self.tabs.setCurrentWidget(self.settings_panel))
        self.settings_panel.changed.connect(lambda name: self.run_panel.refresh_settings_summary())
        self.settings_panel.changed.connect(self.planner_panel.settings_changed)
        self.planner_panel.run_requested.connect(self._run_requested)
        self.planner_panel.site_requested.connect(lambda: self.tabs.setCurrentWidget(self.site_panel))
        self.gear_panel.saved.connect(lambda _p: self.planner_panel.gear_changed())
        self.gear_panel.saved.connect(lambda _p: self._refresh_gear_choices())
        self.site_panel.saved.connect(lambda _p: self._refresh_site_choices())
        self.site_panel.saved.connect(lambda _p: self.planner_panel.gear_changed())   # the planner reads it again
        self.queue.job_started.connect(self._job_started)
        self.queue.job_event.connect(self._job_event)
        self.queue.job_text.connect(self._job_text)
        self.queue.job_finished.connect(self._job_finished)
        self.queue_panel.job_selected.connect(self._job_selected)
        self.progress.continue_requested.connect(self._continue)
        self.progress.frames_requested.connect(self.open_frames)
        con = self.progress.console
        con.set_settings(self.app_settings)
        con.tools_provider = lambda: self.tools
        con.root_provider = lambda: self.run_panel.root.text().strip() or self.library
        con.job_requested.connect(self._console_job)
        con.helper_requested.connect(self._console_helper)
        self.progress.cancel_requested.connect(self._cancel)
        self.progress.hold_requested.connect(self._hold)
        self.queue.job_held.connect(lambda j, held: self.progress.set_held(held) if self.progress.job is j else None)
        self.progress.show_results.connect(self._show_results)
        self.progress.finish_requested.connect(self.open_ending)
        self.progress.help_requested.connect(self.show_help)
        self.site_panel.help_requested.connect(self.show_help)
        self.progress.report_requested.connect(self.bug_report)
        self.progress.copy_error_requested.connect(self.copy_error)
        self.progress.retry_requested.connect(lambda j: self.queue.retry(j, start=True))
        self.queue_panel.report_requested.connect(self.bug_report)

        geo = self.app_settings.get("geometry")
        if geo:
            try:
                self.restoreGeometry(QByteArray.fromBase64(geo.encode()))
            except (TypeError, ValueError):
                pass
        fit_to_screen(self)             # never larger than the screen, never off every screen
        self._refresh_gear_choices()
        self._refresh_site_choices()


    def _run_pane_peeks(self) -> bool:
        """True when the run pane shows only its top (title, chips, progress, a pause or failure banner) and
        leaves the rest of the height to the tab: a run is shown, and the tab is neither Run nor Queue. It
        took half of every tab, cutting the Results tab's thumbnails off (#477). On every tab while the full
        log is folded away (#842)."""
        tabs = getattr(self, "tabs", None)
        if tabs is None or self.progress.is_idle():
            return False
        if not self.progress.log_shown():     # the full log folded away: the pane is as tall as what it shows
            return True
        if getattr(self, "_log_opened_here", False):   # Full log pressed on this tab: show it, until the tab changes
            return False
        return tabs.currentWidget() not in (getattr(self, "run_panel", None), getattr(self, "queue_panel", None))

    def _log_shown_changed(self, shown: bool) -> None:
        """Full log pressed (#842): opened, the log gets its room on whatever tab is showing; folded, the pane
        shrinks to what it shows."""
        self._log_opened_here = bool(shown)
        self._progress_idle(self.progress.is_idle())

    def _fit_run_pane(self) -> None:
        """The run pane's height for the tab on show: see _run_pane_peeks."""
        if not self._run_pane_peeks():
            self._progress_idle(self.progress.is_idle())
            return
        try:
            sizes = [int(x) for x in self._right.sizes()]
        except TypeError:
            return
        total = max(sum(sizes), 1)
        self.progress.adjustSize()
        log = self.progress.log
        # everything above the log: the title, chips and progress, a pause (Continue) or failure banner, and the
        # row with Full log and the latest line; with the log folded away (#842), all of the panel
        try:
            if self.progress.log_shown():
                peek = int(log.mapTo(self.progress, log.rect().topLeft()).y()) + 2
            else:
                peek = int(self.progress.sizeHint().height()) + 2
        except TypeError:       # the stand-in Qt of the window checks has no geometry
            return
        peek = max(min(peek, int(total * 0.45)), 60)
        self.progress_scroll.setMinimumHeight(peek)
        self._right.setSizes([total - peek, peek])
        self._peeking = True

    def _progress_idle(self, idle: bool) -> None:
        """Give the tabs the room while no run is shown; when the first run shows, the panel gets 40 %."""
        if not idle and self._run_pane_peeks():
            self._fit_run_pane()
            return
        was_peeking, self._peeking = getattr(self, "_peeking", False), False
        try:
            sizes = [int(x) for x in self._right.sizes()]
        except TypeError:
            return
        if len(sizes) < 2:
            return
        total = max(sum(sizes), 1)
        # idle, the panel is one line and must show whole; with a run it may scroll down to a few lines
        one_line = int(self.progress.sizeHint().height()) if idle else 0
        self.progress_scroll.setMinimumHeight(max(one_line, 0) if idle else min(140, int(total * 0.3)))
        if idle:
            self._right.setSizes([total, 0])           # the panel keeps its one line (its minimum)
        elif sizes[1] < total * 0.25 or was_peeking:
            self._right.setSizes([int(total * self._tab_share()), total - int(total * self._tab_share())])

    def _tab_share(self) -> float:
        """The tabs' share of the height above the run pane while a run is shown on the Run or Queue tab:
        less when the Run tab's options are folded away or in the focus view, so the log has the room (#136)."""
        if getattr(self, "focused", False):
            return 0.3
        if self.run_panel.folded and self.tabs.currentWidget() is self.run_panel:
            return 0.4
        return 0.6

    def _give_log_room(self) -> None:
        """The run pane's height again after the options fold or unfold, or the focus view starts or ends."""
        if self.progress.is_idle() or self._run_pane_peeks():
            return
        try:
            total = max(sum(int(x) for x in self._right.sizes()), 1)
        except TypeError:       # the stand-in Qt of the window checks has no geometry
            return
        self._right.setSizes([int(total * self._tab_share()), total - int(total * self._tab_share())])

    def set_night(self, on: bool) -> None:
        """Night mode (View ▸ Night mode, Ctrl+Shift+N: #1253): everything in red on black. Off at each start,
        so never saved."""
        on = bool(on)
        if self.night_action.isChecked() != on:
            self.night_action.setChecked(on)          # toggled calls this again
            return
        if self.night is None:
            if not on:
                return
            self.night = NightMode(QApplication.instance())
        self.night.set_on(on)
        self.progress.recolour_bar()
        self.results_panel.set_night(on)
        self.finish_panel.set_night(on)
        self.statusBar().showMessage(f"Night mode: {NIGHT_SHORTCUT} turns it off." if on else
                                     "Night mode is off.", 8000)

    def set_focus(self, on: bool) -> None:
        """The focus view (View ▸ Focus on the run, Ctrl+Shift+F: #136): the tool list hidden and the log given
        most of the height. The tabs stay, so the Queue and the Run tab's Add to queue are a click away."""
        on = bool(on)
        if self.focus_action.isChecked() != on:
            self.focus_action.setChecked(on)          # toggled calls this again
            return
        if on == self.focused:
            return
        self.focused = on
        self._left.setVisible(not on)
        if on and not self.progress.is_idle() and not self.progress.log_shown():
            self.progress.log_toggle.setChecked(True)     # the focus view is for the log: open it (#842)
        self._give_log_room()
        self.statusBar().showMessage("Focus on the run: the tool list is hidden. Ctrl+Shift+F brings it back."
                                     if on else "The tool list is back.", 8000)

    def showEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        super().showEvent(ev)
        if not self._fitted_when_shown:
            # before the first show Qt does not know the frame (title bar, borders) or where Windows
            # will put the window; fit again now that it does, so it never opens across two monitors
            self._fitted_when_shown = True
            QTimer.singleShot(0, lambda: fit_to_screen(self))

    # ---------------------------------------------------------------- tools
    def _show_library(self) -> None:
        self.lib_lab.setText(f"Library: {self.library or '(not set)'}")
        self.lib_lab.setToolTip(f"Photo library: {self.library or '(not set)'}\nTools: {self.tools_dir}")
        # the menu bar lays its corner widget out only when the bar itself is resized: a longer name kept the old
        # text's width, cut short, until the window was resized (#1261)
        bar = self.menuBar()
        QApplication.sendEvent(bar, QResizeEvent(bar.size(), bar.size()))
        top = resultslink.top_folder(self.tools_dir)
        self.run_panel.set_library(self.library, str(top) if top else "")
        self.planner_panel.set_library(self.library)
        if self.library:
            self.results_panel.set_root(processed_dir(Path(self.library)))
            self.finish_panel.set_root(processed_dir(Path(self.library)))
            self._update_results_link()
        else:
            self.results_panel.set_no_library()
            self.finish_panel.set_no_library()

    def ensure_library(self) -> bool:
        """True once a photo library is chosen. With none, ask for it (first start, and before a run)."""
        if self.library:
            return True
        folder = ask_for_library(self, pictures_dir(), self.show_help)    # not the AstroProc folder (#473)
        if not folder:
            self.statusBar().showMessage("No photo library chosen: nothing can run until you choose one "
                                         "(AstroProc settings…).", 15000)
            return False
        self.library = str(Path(folder))
        self.app_settings.set("library", self.library)
        self.app_settings.save()
        self._show_library()
        return True

    def _update_results_link(self) -> None:
        """Keep the `Results` link at the top of the AstroProc folder pointing at this library's _processed."""
        top = resultslink.top_folder(self.tools_dir)
        if top and self.library:
            note = resultslink.ensure(top, processed_dir(Path(self.library)))
            if note:
                self.discovery_note.emit(note)

    def load_tools(self, force: bool = False) -> None:
        if self._loading:
            return
        self._loading = True
        self.statusBar().showMessage("Asking the tools what they can do…")
        overrides = dict(self.app_settings.get("python", {}) or {})
        tools_dir = self.tools_dir

        def work():
            try:
                tools = discover(tools_dir, overrides, force=force, progress=self.discovery_note.emit)
            except Exception as e:   # noqa: BLE001
                self.discovery_note.emit(f"Couldn't read the tools: {e}")
                tools = []
            self.tools_loaded.emit(tools, force)
        threading.Thread(target=work, daemon=True).start()

    def _on_tools(self, tools: list[Tool], forced: bool) -> None:
        try:
            self._fill_tools(tools, forced)
        finally:
            # only now: the list is filled and a tool is shown (ui_smoke.py waits on this flag);
            # cleared even after an error so that Reload tools keeps working
            self._loading = False

    def _fill_tools(self, tools: list[Tool], forced: bool) -> None:
        self.tools = {t.name: t for t in tools}
        self.results_panel.tools = self.finish_panel.tools = self.tools
        jobs_mod.TOOL_TITLES.clear()
        jobs_mod.TOOL_TITLES.update({t.name: tool_title(t) for t in tools})     # runs named as listed (set-up runs too)
        self.progress.input_hints = {t.name: (tool_title(t), ((t.info or {}).get("input") or {}).get("contains", ""))
                                       for t in tools}
        self.queue.set_tools(self.tools)
        shown = self.progress.job
        if shown is not None and self.queue.running_job is not shown:
            # the last run, put back at the start before the tools were known: show it again now, named by
            # its tool's title and with its stage chips (it read "deepskyproc, from calibrate", no chips: #464)
            self._job_selected(shown)
        self.planner_panel.set_tools(self.tools, self.library)
        self.help_panel.set_tools(self.tools_dir, self.tools)
        if self.tour is not None:            # a tool set up while the tour is open: offer the sample (#1256)
            self.tour.refresh()
        sel_row = self._fill_tool_list(tools)
        self._tools_note(tools)
        self.tools_note.setToolTip(f"Tools are read from {self.tools_dir}. After updating AstroProc, start it again.")
        self.statusBar().showMessage("Tools reloaded" if forced else "Ready", 6000)
        if tools:
            self.tool_list.setCurrentRow(sel_row)
        self._offer_at_start(tools)

    def _fill_tool_list(self, tools: list[Tool]) -> int:
        """List the tools, each with its icon, tip and colour; returns the row to select: the tool picked
        before, else the last one used."""
        # at the first start, a processing tool rather than the planner, which comes first in the list (#484)
        want = self.app_settings.get("last_tool") or FIRST_TOOL
        cur = self.tool_list.currentItem()
        if cur is not None:
            want = cur.data(Qt.ItemDataRole.UserRole)
        self.tool_list.blockSignals(True)
        self.tool_list.clear()
        sel_row = 0
        for i, t in enumerate(tools):
            ic = look.tool_icon(t)
            it = QListWidgetItem(tool_list_text(t, glyph=ic is None))
            if ic is not None:
                it.setIcon(ic)
            it.setData(Qt.ItemDataRole.UserRole, t.name)
            it.setToolTip(f"{tool_title(t)} ({t.name})\n\n{t.error or t.description}".strip())
            if not t.ok:
                it.setForeground(QColor(ATTENTION))
            self.tool_list.addItem(it)
            if t.name == want:
                sel_row = i
        self.tool_list.blockSignals(False)
        return sel_row

    def _tools_note(self, tools: list[Tool]) -> None:
        """The line under the list: how many tools are ready, or why none were found."""
        self.tool_empty.set_text("" if tools else "No tools found")
        if not tools:
            self.tools_note.setText(f"No tools found in {breakable(str(self.tools_dir))}. Set the tools folder "
                                    f"in AstroProc settings (File menu).")
            if translocated():
                self.tools_note.setText(
                    "macOS is running AstroProc from a protected copy, so it can't see the _tools folder beside it. "
                    "Quit AstroProc, run  xattr -dr com.apple.quarantine  on the AstroProc folder in Terminal "
                    "(see the README), then open AstroProc.app again.")
        else:
            ok = sum(t.ok for t in tools)
            bad = len(tools) - ok
            self.tools_note.setText(f"{ok} of {len(tools)} tools ready"
                                    + (f"; {bad} need{'s' if bad == 1 else ''} attention (pick one to see why)"
                                       if bad else "") + ".")

    def _offer_at_start(self, tools: list[Tool]) -> None:
        """Once per start: offer to set up every tool, offer to resume an unfinished run, and start a due tour."""
        if not self._setup_all_offered:
            self._setup_all_offered = True
            if offer_setup_all(tools, self.tools_dir):
                QTimer.singleShot(0, self.offer_setup_all)
        if not self._resume_offered:
            self._resume_offered = True
            QTimer.singleShot(0, self._offer_resume_when_free)
        if self._tour_pending:
            QTimer.singleShot(300, self._start_due_tour)        # after the set-up question, if there is one

    def offer_setup_all(self, ask: bool = True) -> bool:
        """A downloaded release starts with no tool set up: offer to set them all up at once, with the one-click
        setup (it installs uv and lets it download Python, so nothing has to be installed first). True when the
        set-up run was queued."""
        need = offer_setup_all(self.tools.values(), self.tools_dir)
        busy = any(j.command == SETUP_ALL and j.status in ("queued", "running") for j in self.queue.jobs)
        if not need or busy:
            return False
        if ask:
            names = ", ".join(tool_title(t) for t in need)
            box = QMessageBox(QMessageBox.Icon.Question, "Set up the tools",
                f"{len(need)} of {len(self.tools)} tools aren't set up yet ({names}).\n\nSet them all up now? Each "
                f"gets its own Python environment. This needs internet and takes a while: it downloads Python 3.13 "
                f"and the tools' packages, and the log shows how it goes. Nothing else on your "
                f"computer is changed, apart from a desktop shortcut to AstroProc.\n\nNot now: set up a tool later "
                f"with Set up environment… in its Run tab.", parent=self)
            now = box.addButton("Set up now", QMessageBox.ButtonRole.AcceptRole)     # the buttons say what the text does (#1271)
            box.addButton("Not now", QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(now)
            box.exec()
            if box.clickedButton() is not now:
                return False
        job = Job(tool=SETUP_ALL, command=SETUP_ALL, root=str(self.tools_dir))
        self.queue.add(job, front=True, start=True)
        return True

    def _offer_resume_when_free(self) -> None:
        if QApplication.activeModalWidget() is not None:       # the set-up question is still open
            QTimer.singleShot(500, self._offer_resume_when_free)
            return
        self.offer_resume()

    def offer_resume(self, ask: bool = True) -> bool:
        """At start, after quitting mid-run (or AstroProc stopping without quitting): offer to run the stopped run
        again and carry on with the queue. Asked once; nothing runs without a yes. True when it picked up."""
        point = self.app_settings.get("resume_queue") or self.queue.crash_point()
        if self.app_settings.get("resume_queue") is not None:
            self.app_settings.set("resume_queue", None)        # offered once, whatever the answer
            self.app_settings.save()
        text = self.queue.resume_text(point)
        if not text:
            return False
        if ask:
            # buttons named for what they do: the text says "Not now: nothing starts" (#486)
            if not ask_choice(self, "Pick up where you left off", text, "Run again", "Not now"):
                return False
        self.queue.resume(point)
        return True

    def _tool_selected(self, item, _prev) -> None:
        if item is None:
            return
        tool = self.tools.get(item.data(Qt.ItemDataRole.UserRole))
        self.app_settings.set("last_tool", tool.name if tool else None)
        self.settings_panel.set_tool(tool)
        self.run_panel.set_tool(tool)
        self.run_panel.refresh_settings_summary()
        self._apply_settings_tab()
        self._apply_planner_tab()

    def _pick_tool(self, name: str) -> None:
        """Another tool, picked under Guide me's What did you photograph?"""
        for i in range(self.tool_list.count()):
            if self.tool_list.item(i).data(Qt.ItemDataRole.UserRole) == name:
                self.tool_list.setCurrentRow(i)

    def _run_time(self, job: Job) -> str:
        """How long a run should take, from the earlier runs in the list; "" with none to go by."""
        s = runnotice.estimate(job, self.queue.jobs)
        return f"Earlier runs say it takes {runnotice.about(s)}." if s else ""

    def _apply_planner_tab(self) -> None:
        """Grey the Planner tab unless the planner is the selected tool (#137): it plans with astroplan, so
        another tool picked beside it made no sense. Never while it is showing, as with Settings."""
        item = self.tool_list.currentItem()
        name = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        i = self.tabs.indexOf(self.planner_panel)
        on = name == PLANNER_TOOL or self.tabs.currentWidget() is self.planner_panel
        self.tabs.setTabEnabled(i, on)
        why = "" if name == PLANNER_TOOL else "The Planner plans with astroplan: pick it in the tool list first."
        self.tabs.setTabToolTip(i, why or f"Planner (Ctrl+{i + 1})")

    def _apply_settings_tab(self) -> None:
        """Grey the Settings tab when the selected tool has none to edit. Never while it is showing: the tab
        then says why itself, and stays where you are."""
        item = self.tool_list.currentItem()
        tool = self.tools.get(item.data(Qt.ItemDataRole.UserRole)) if item is not None else None
        why = ""
        if tool is not None and not tool.ok:
            why = f"{tool_title(tool)} can't run yet, so its settings can't be read: see the Run tab."
        elif tool is not None and not tool.settings:
            why = f"{tool_title(tool)} has no settings to edit: its options are in the Run tab."
        i = self.tabs.indexOf(self.settings_panel)
        on = not why or self.tabs.currentWidget() is self.settings_panel
        self.tabs.setTabEnabled(i, on)
        self.tabs.setTabToolTip(i, why)

    def _refresh_site_choices(self) -> None:
        """The saved sites (Site tab) offered in the Run and Planner tabs."""
        try:
            mod = sitelib.load_module(self.tools_dir)
            data = mod.load_all(sitelib.site_file(self.tools_dir))
            names = [s["name"] for s in data["sites"] if s.get("name") and s.get("latitude") is not None]
            note = f"locked: {data['locked']}" if data.get("locked") else ""
        except sitelib.SiteUnavailable:
            names, note = [], "needs astrocore 0.39 in the tools folder"
        except ValueError as e:
            names, note = [], f"the site file can't be read: {e}"
        self.run_panel.set_sites(names, note)
        self.planner_panel.set_sites(names)

    def _refresh_gear_choices(self) -> None:
        """The gear setups (Gear tab) offered in the Run tab."""
        try:
            mod = gearlib.load_module(self.tools_dir)
            g = mod.load(gearlib.gear_file(self.tools_dir))
            gone = gearlib.retired_setups(g)
            names, note = [s["name"] for s in g.get("setups", []) if s["name"] not in gone], ""
        except gearlib.GearUnavailable:
            names, note, gone = [], "needs astrocore 0.7 in the tools folder", set()
        except ValueError as e:
            names, note, gone = [], f"the gear file can't be read: {e}", set()
        self.run_panel.set_gear_setups(names, note, retired=gone)

    def _tab_changed(self, idx: int) -> None:
        self._log_opened_here = False
        self._apply_settings_tab()
        self._apply_planner_tab()
        self._fit_run_pane()
        if self.tabs.widget(idx) is self.results_panel and self.library:
            self.results_panel.set_root(processed_dir(Path(self.library)))
        if self.tabs.widget(idx) is self.finish_panel:
            if self.library and not self.finish_panel.is_open():     # (one that is open may be another library's: the sample's)
                self.finish_panel.set_root(processed_dir(Path(self.library)))
            self.finish_panel.refresh()
        if self.tabs.widget(idx) is self.run_panel:
            self.run_panel.refresh_settings_summary()
        if self.tabs.widget(idx) is self.planner_panel:
            self.planner_panel.activate()
        if self.tabs.widget(idx) is self.gear_panel:
            self.gear_panel.set_tools_dir(str(self.tools_dir), self.library)
        if self.tabs.widget(idx) is self.site_panel:
            self.site_panel.set_tools_dir(str(self.tools_dir))

    def add_photos(self) -> AddPhotosDialog | None:
        """Add photos…: copy photos into the library (a library first, if none is chosen yet: #479)."""
        if not self.ensure_library():
            return None
        dlg = AddPhotosDialog(self.library, self, self.app_settings.get("add_photos_from") or "")
        dlg.help_requested.connect(lambda rel: (dlg.reject(), self.show_help(rel)))

        def added(folder: str) -> None:
            self.app_settings.set("add_photos_from", dlg.start)
            self.app_settings.save()
            self.run_panel.root.setText(folder)            # the Run tab's folder: the target just filled
            self.statusBar().showMessage(f"Photos added to {folder}. The Run tab's folder is now that target.", 15000)
        dlg.added.connect(added)
        self._add_photos_dialog = dlg
        dlg.open()
        return dlg

    def finish_again(self, req: dict, ask=None):
        """Finish again with these… in the Results tab (#1249): a run from finish with the picture check's settings on
        top of the Run tab's for the tool, after asking. The Job queued, or None."""
        from ..core import diagnosis
        tool = self.tools.get(req.get("tool") or "")
        if tool is None or not tool.ok:
            self.statusBar().showMessage(f"{req.get('tool') or 'The tool'} isn't set up here, so it can't finish "
                                         "again.", 15000)
            return None
        if not tool.supports("run", "--from"):
            self.statusBar().showMessage(f"{tool.name} can't start a run from its finish stage.", 15000)
            return None
        label, cfg, _dirty, _problems = self.settings_panel.config_for(tool)
        job = diagnosis.rerun_job(tool.name, req["root"], cfg, req["changes"], label)
        lines = "\n".join(diagnosis.change_lines(req["changes"]))
        differ = req["changes"].get("_differ") or []
        note = (f"\n\nLeft out, since the pictures want them set differently: {', '.join(differ)}." if differ else "")
        text = (f"Add a run of {tool.name} to the queue, from its finish stage, on\n{req['root']}\n\nwith the Run "
                f"tab's settings ({label}) and these changes:\n{lines}{note}\n\nIt makes a new run folder; the "
                "pictures you have stay as they are. It starts when you start the queue.")
        asker = ask or (lambda t: ask_choice(self, "Finish again", t, "Add to the queue", "Not now"))
        if not asker(text):
            return None
        self.queue.add(job, front=False, start=False)
        self.statusBar().showMessage(f"Queued {tool.name}'s finish with the picture check's changes. Start the "
                                     "queue in the Queue tab.", 15000)
        return job

    def show_disk_use(self):
        """Tools ▸ Disk use… (#1252): where the space in _processed went, largest first; it removes nothing."""
        if not self.ensure_library():
            return None
        from .diskuse_dialog import DiskUseDialog
        dlg = DiskUseDialog(processed_dir(Path(self.library)), self)
        self._disk_use_dialog = dlg
        dlg.open()
        dlg.start()
        return dlg

    def show_overview(self):
        """File ▸ Library overview… (#1248): what the tools have made of the library, and Process what is new."""
        if not self.ensure_library():
            return None
        from .overview_dialog import OverviewDialog
        dlg = OverviewDialog(self.library, [t for t in self.tools.values() if t.ok], self.tools_dir, self)

        def queue(jobs) -> None:
            for job in jobs:
                self.queue.add(job, front=False, start=False)
            n = sum(len(j.options.get("--only") or []) for j in jobs)
            self.statusBar().showMessage(f"Queued {n} folder{'s' if n != 1 else ''} from the library overview. "
                                         "Start the queue in the Queue tab.", 15000)
        dlg.queued.connect(queue)
        self._overview_dialog = dlg
        dlg.open()
        dlg.start()
        return dlg

    def _help(self) -> HelpWindow:
        """The help window, shown and in front."""
        if self.help_window is None:
            self.help_window = HelpWindow(self.help_panel, self)
        self.help_window.show()
        self.help_window.raise_()
        self.help_window.activateWindow()
        return self.help_window

    def show_help(self, rel: str | None = None) -> None:
        """The help window (Help ▸ User guide, F1), at a document if given ("docs/USER-GUIDE.md#heading" at
        that heading)."""
        self._help()
        if rel:
            path, _, frag = rel.partition("#")
            if self.help_panel.show_rel(path) and frag:
                self.help_panel.go_to_anchor(frag)

    def show_tool_readme(self, tool: Tool) -> None:
        self._help()
        self.help_panel.show_tool_readme(tool, self)

    def _shortcuts(self) -> None:
        """Keyboard: run or queue the Run tab's run from anywhere, continue a paused run, and go to a tab (UI
        style guide: Keyboard)."""
        def key(seq, fn):
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(fn)

        def press(btn):
            if btn.isEnabled() and btn.isVisible():
                btn.click()
        for seq in ("Ctrl+Return", "Ctrl+Enter"):
            key(seq, lambda: press(self.run_panel.run_btn))
        for seq in ("Ctrl+Shift+Return", "Ctrl+Shift+Enter"):
            key(seq, lambda: press(self.run_panel.queue_btn))
        # Continue a paused run from any tab, such as Results while looking over what it made (#216)
        def resume(btn):
            if not self.progress.banner.isHidden() and not btn.isHidden() and btn.isEnabled():
                btn.click()
        key("F8", lambda: resume(self.progress.cont))
        key("Ctrl+L", lambda: self.progress.log_toggle.toggle() if not self.progress.is_idle() else None)
        key("Shift+F8", lambda: resume(self.progress.cont_nopause))
        for i in range(min(self.tabs.count(), 9)):
            key(f"Ctrl+{i + 1}", lambda i=i: self.tabs.setCurrentIndex(i))
            self.tabs.setTabToolTip(i, f"{self.tabs.tabText(i)} (Ctrl+{i + 1})")

    def open_results_folder(self) -> None:
        """Open the library's results folder: says why when there is nothing to open (it did nothing)."""
        if not self.library:
            QMessageBox.information(self, "Open results folder",
                                    "No photo library is chosen yet. Choose it in AstroProc settings…, then this "
                                    "opens its results folder.")
            return
        folder = processed_dir(Path(self.library))
        if not folder.exists():
            QMessageBox.information(self, "Open results folder",
                                    f"No results yet: {folder} appears after the first run.")
            return
        open_path(folder, self)

    def show_about(self):
        """The About box: the icon, the suite's version, each part's version, the licence and the data credits."""
        dlg = AboutDialog(self.tools, self.tools_dir, self)
        dlg.help_requested.connect(self.show_help)
        dlg.show()
        return dlg

    def check_setup(self) -> None:
        """Open the setup check (one window; opening it again checks again)."""
        if self.doctor_dialog is None:
            self.doctor_dialog = DoctorDialog(
                lambda: (self.tools_dir, self.library, dict(self.app_settings.get("python", {}) or {})), self)
        d = self.doctor_dialog
        d.show()
        d.raise_()
        d.activateWindow()
        if not d.running:
            d.start()

    def bug_report(self, job: Job):
        """Zip this run for a bug report, show where it is and say what to check. Returns the bundle."""
        try:
            made = bundle.make_bundle(job, self.tools, self.tools_dir, self.library)
        except Exception as e:   # noqa: BLE001 - say why; a half-written zip is never left behind
            self.statusBar().showMessage(f"No bug report made: {e}", 0)
            self._tell("Make a bug report", f"The bug report could not be made: {e}\n\nCheck that there is room on "
                       f"the disk and that you can write to AstroProc's data folder (AstroProc settings… > Open "
                       f"AstroProc's data folder), then try again.", QMessageBox.Icon.Warning)
            return None
        self.statusBar().showMessage(f"Bug report saved: {made.path}", 0)
        show_in_folder(made.path, self)
        notes = "".join(f"\n\nNote: {n}" for n in made.notes)
        self._tell("Make a bug report", f"Saved {made.path.name}\nin {made.path.parent}\n\nPaths, your name and your "
                   f"site were taken out. Look through it before you attach it to a GitHub issue: folder and file "
                   f"names inside your library are kept.{notes}", QMessageBox.Icon.Information)
        return made

    # ------------------------------------------------------------------ the update notice (#1231)
    def _check_for_update(self) -> None:
        """Ask GitHub for the newest release, at most once a day and off the window's thread. Nothing when the
        setting is off (or in the test suite); no message and no delay when it fails."""
        if not updatecheck.on(self.app_settings) or not updatecheck.due(self.app_settings.get(updatecheck.LAST_KEY)):
            return
        threading.Thread(target=lambda: self.update_found.emit(updatecheck.fetch()), daemon=True).start()

    def _update_checked(self, release) -> None:
        updatecheck.remember(self.app_settings, release)
        self.app_settings.save()
        self._show_update()

    def _show_update(self) -> None:
        """The quiet line in the status bar, when a newer release than this one is out and not skipped."""
        n = updatecheck.shown(self.app_settings, suite.version(self.tools_dir))
        self._update = n
        if not n:
            self.update_line.hide()
            return
        self.update_line.setText(f"{n['text']} <a href=\"new\">What's new</a> · <a href=\"update\">Update…</a>"
                                 f" · <a href=\"skip\">Skip this version</a>")
        self.update_line.setToolTip("AstroProc looks for a new version once a day. Settings… turns it off.")
        self.update_line.show()

    def _update_link(self, href: str) -> None:
        n = self._update
        if not n:
            return
        if href == "new":
            open_url(n["whats_new"])
        elif href == "update":
            self.update_astroproc()
        elif href == "skip":
            updatecheck.skip(self.app_settings, n["version"])
            self.app_settings.save()
            self._show_update()

    def update_astroproc(self, dialog=UpdateDialog) -> None:
        """Update AstroProc… (#1280): the dialog says what it would do and asks first."""
        self.update_dialog = dialog(self.tools_dir, busy=self._queue_busy, clone_job=self._update_clone,
                                    restart=self._finish_update, parent=self)
        self.update_dialog.exec()

    def _queue_busy(self) -> bool:
        return self.queue.running_job is not None or bool(self.queue.queued())

    def _update_clone(self) -> Job:
        """Queue a git clone's update. The commit it started from tells afterwards whether the window changed."""
        self._clone_was_at = updating.head(self.tools_dir.parent)
        job = update_clone_job(self.tools_dir, window_too=updating.this_system() == "linux")
        self.queue.add(job, front=True, start=True)
        return job

    def _clone_updated(self, job: Job) -> None:
        """After a clone's update: the new window, when it changed. On Windows and macOS its program can only be built
        with this one closed: a terminal does it, and starts it."""
        if job.status != "done" or not updating.window_changed(self.tools_dir.parent, getattr(self, "_clone_was_at", "")):
            self.setWindowTitle(suite.name(self.tools_dir))
            self._show_update()
            return
        argv = window_setup(self.tools_dir, updating.our_pids(is_frozen()))
        term = updating.terminal_command(argv, self.tools_dir, app_dir())
        text = ("The new code is here and the tools are set up. AstroProc's own window changed too." +
                (" A terminal window finishes that with AstroProc closed, which can take a few minutes, and starts it again."
                 if term else " It is ready, and shows when AstroProc starts again."))
        if not ask_choice(self, "Update AstroProc", text, "Close and finish" if term else "Restart now", "Later"):
            self.statusBar().showMessage("To finish the update, close AstroProc and run setup." if term else
                                         "The update shows when AstroProc starts again.")
            return
        if term:
            self._quit_and_start(term[0], **term[1])
        else:
            prog, args, cwd = restart_command()
            self._quit_and_start([prog, *args], cwd=cwd)

    def _finish_update(self) -> None:
        """Close, and let the new version's own program put itself in place and start."""
        argv, cwd = releaseupdate.finish_command(self.tools_dir, updating.our_pids(is_frozen()))
        self._quit_and_start(argv, cwd=str(cwd))

    def _quit_and_start(self, argv: list[str], **kw) -> bool:
        """Close AstroProc and leave this command running. False when the window stays open (unsaved changes)."""
        if not self.close():
            return False
        if os.environ.get("ASTROGUI_NO_OPEN"):         # tests: record, don't start anything
            OPENED.append(" ".join(argv))
        else:
            start_detached(argv, **kw)
        QApplication.quit()
        return True

    def show_update_result(self) -> None:
        """At the first start after an update of a download: how it went, once; then the tools whose libraries changed."""
        state = releaseupdate.read_state(self.tools_dir)
        phase = state.get("phase")
        if phase == releaseupdate.DONE:
            kept = releaseupdate.work_dir(self.tools_dir) / "old"
            text = f"This is AstroProc {state['to']} now. {state['from']} is kept, in case you want to go back (Update " \
                   f"AstroProc… in the Help menu)."
            changed = state.get("changed") or []
            if changed:
                text += ("\n\nThese files of AstroProc had been changed. Your versions are in " + str(kept) + ":\n"
                         + "\n".join(changed[:10]) + (f"\nand {len(changed) - 10} more" if len(changed) > 10 else ""))
            tools = [t for t in state.get("set_up") or [] if t in self.tools or not self.tools]
            if tools:
                text += "\n\nThe tools are being set up for it now. The Queue tab shows how that goes."
            self._tell("Update AstroProc", text, QMessageBox.Icon.Information)
            if tools:
                self.queue.add(Job(tool=SETUP_ALL, command=SETUP_ALL, root=str(self.tools_dir)), front=True, start=True)
        elif phase == releaseupdate.FAILED:
            self._tell("Update AstroProc", f"AstroProc {state['to']} isn't in place, and this is still {state['from']}.\n\n"
                       f"{state.get('why') or 'It is not known why.'}", QMessageBox.Icon.Warning)
        if state:
            releaseupdate.tidy(self.tools_dir)

    def copy_error(self, job: Job) -> str:
        """Copy a crashed run's error and stack trace, scrubbed, for a bug report (#241). Returns the text."""
        text = bundle.crash_text(job, self.tools_dir, self.library)
        if text:
            QApplication.clipboard().setText(text)
            self.statusBar().showMessage("Error and stack trace copied, with paths and your name taken out", 8000)
        return text

    def _tell(self, title: str, text: str, icon) -> None:
        """A message that doesn't hold up the window (or a run's progress)."""
        box = QMessageBox(icon, title, text, QMessageBox.StandardButton.Ok, self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.open()
        self.message_box = box

    def open_settings(self) -> None:
        old_scale = clamp_ui_scale(self.app_settings.get("ui_scale", DEFAULT_UI_SCALE))
        dlg = AppSettingsDialog(self.library, str(self.tools_dir), sorted(self.tools),
                                dict(self.app_settings.get("python", {}) or {}), self, ui_scale=old_scale,
                                titles={n: tool_title(t) for n, t in self.tools.items()},
                                stop_long=self.queue.stop_long_stages, notices=self.run_notices,
                                updates=bool(self.app_settings.get(updatecheck.ON_KEY, True)))
        dlg.help_requested.connect(self.show_help)
        if not dlg.exec():
            return
        self.queue.stop_long_stages = dlg.stop_long_stages()
        self.app_settings.set("stop_long_stages", self.queue.stop_long_stages)
        self.run_notices = dlg.notices_on()
        self.app_settings.set("run_notices", self.run_notices)
        was_on = bool(self.app_settings.get(updatecheck.ON_KEY, True))
        self.app_settings.set(updatecheck.ON_KEY, dlg.updates_on())
        self._show_update()
        if dlg.updates_on() and not was_on:
            self._check_for_update()
        new_scale = dlg.ui_scale()
        if new_scale != old_scale:
            self.app_settings.set("ui_scale", new_scale)
            self.app_settings.save()
            QTimer.singleShot(0, lambda: self._offer_restart(new_scale))
        lib, td, overrides = dlg.values()
        changed_tools = td != str(self.tools_dir) or overrides != (self.app_settings.get("python") or {})
        self.library = lib
        self.tools_dir = Path(td) if td else default_tools_dir()
        self.setWindowTitle(suite.name(self.tools_dir))
        self.results_panel.tools_dir = self.finish_panel.tools_dir = self.tools_dir
        self.app_settings.set("library", lib)
        self.app_settings.set("tools_dir", td)
        self.app_settings.set("python", overrides)
        self.app_settings.save()
        self._show_library()
        gearlib.use_tools_dir(self.tools_dir)
        sitelib.use_tools_dir(self.tools_dir)
        self._refresh_gear_choices()
        self._refresh_site_choices()
        if self.tabs.currentWidget() is self.gear_panel:
            self.gear_panel.set_tools_dir(str(self.tools_dir), self.library)
        if self.tabs.currentWidget() is self.site_panel:
            self.site_panel.set_tools_dir(str(self.tools_dir))
        if changed_tools:
            self.load_tools(force=True)

    def _offer_restart(self, scale: int) -> None:
        """A new UI scale applies at the next start: offer to restart now (not while a run is going)."""
        if self.queue.running_job is not None:
            QMessageBox.information(self, "Change the UI scale", f"The UI scale ({scale} %) applies the next time AstroProc "
                                    f"starts. A run is going, so AstroProc is not restarted now.")
            return
        r = QMessageBox.question(self, "Change the UI scale", f"The UI scale ({scale} %) applies when AstroProc starts again."
                                 f"\n\nRestart AstroProc now?")
        if r != QMessageBox.StandardButton.Yes:
            return
        prog, args, cwd = restart_command()
        self._quit_and_start([prog, *args], cwd=cwd)     # the window stays when a tab has unsaved changes and they are kept

    # ---------------------------------------------------------------- runs
    def _run_requested(self, job: Job, now: bool) -> bool:
        if not self._new_enough(job):
            return False
        busy = self.queue.running_job is not None
        self.queue.add(job, front=now, start=now)
        if now and busy:
            self.statusBar().showMessage("Another run is going: this one starts when it's done "
                                         "(see the Queue tab).", 10000)
        elif not now:
            self.statusBar().showMessage(f"Queued: {job.describe()}. Start the queue in the Queue tab.", 10000)
        return True

    def _new_enough(self, job: Job) -> bool:
        """The duplicate-run guard (#224): when an earlier finished run had the same inputs, settings and
        versions, and its results are still there, ask first. No shows its results. True to go ahead."""
        tool = self.tools.get(job.tool)
        if tool is None or job.overwrite:            # Overwrite already asked, and means to run again
            return True
        try:
            hit = fingerprint.earlier_match(job, self.queue.jobs, tool.version,
                                            bundle.astrocore_version(Path(tool.folder).parent))
        except Exception:   # noqa: BLE001 - a guard that can't check never stops a run
            return True
        if not hit:
            return True
        old, folder = hit
        when = (old.finished or "").replace("T", " ")[:16]
        r = QMessageBox.question(
            self, "Same run again?",
            f"“{job.describe()}” already ran with the same inputs, settings and versions"
            + (f" (finished {when})" if when else "") + f". Its results are in\n{folder}\n\nA new run would "
            f"most likely make the same results again. Run it anyway?\n\nNo: nothing is queued, and the Results "
            f"tab shows the earlier run.")
        if r == QMessageBox.StandardButton.Yes:
            return True
        self._show_results(folder)
        return False

    def _setup_requested(self, tool: Tool) -> None:
        if self.queue.running_job is not None:
            QMessageBox.information(self, "Set up environment", "A run is going. Set up the environment when it has "
                                    "finished.")
            return
        r = QMessageBox.question(
            self, "Set up environment",
            f"Give {tool_title(tool)} its own Python environment and install what it needs?\n\nThis makes "
            f"{Path(tool.folder) / '.venv'}. It needs internet and takes a few minutes. Afterwards the tool always runs "
            f"with it.")
        if r != QMessageBox.StandardButton.Yes:
            return
        job = Job(tool=tool.name, command="setup", root=str(tool.folder))       # named by describe(): the title
        self.queue.add(job, front=True, start=True)

    def _setting_up(self) -> bool:
        """A set-up run (one tool's or all of them) is queued or running."""
        return any(j.command in ("setup", SETUP_ALL) and j.status in ("queued", "running") for j in self.queue.jobs)

    def _job_started(self, job: Job) -> None:
        self.run_panel.set_busy(True)
        if job.command in ("setup", SETUP_ALL):
            self.run_panel.show_setup_state()        # a calm line, not "click Set up environment" (#1271)
        tool = self.tools.get(job.tool)
        self.progress.show_job(job, self.queue.tracker(), tool.stages if tool else [])
        self.statusBar().showMessage(f"Running {job.describe()}")
        if usage.available():
            self.usage_timer.start()
            QTimer.singleShot(500, self._show_usage)        # the first figures soon after the start

    def _running_pid(self) -> int | None:
        """The process id of the running tool's current command, or None."""
        cur = self.queue.current
        if cur is None or self.queue.running_job is None:
            return None
        proc = getattr(cur, "proc", None)
        return proc.pid if proc is not None else None

    def _show_usage(self) -> None:
        u = self.usage_meter.sample(self._running_pid())
        if u is None:
            self.usage_label.hide()
            if self.queue.running_job is None:
                self._stop_usage()
            return
        self.usage_label.setText(u.text())
        self.usage_label.setToolTip(u.tooltip())
        self.usage_label.show()

    def _stop_usage(self) -> None:
        self.usage_timer.stop()
        self.usage_label.hide()
        self.usage_meter.reset()

    def _job_event(self, job: Job, ev: dict) -> None:
        if self.progress.job is job:
            self.progress.update_job()

    def _job_text(self, job: Job, text: str, err: bool, n: int = 0) -> None:
        if self.progress.job is job:
            self.progress.append_live(text, err, n)

    def _job_finished(self, job: Job) -> None:
        QTimer.singleShot(0, self._fit_run_pane)        # a pause or failure banner may have appeared
        self.run_panel.set_busy(self.queue.running_job is not None)
        if self.queue.running_job is None:
            self._stop_usage()          # the next run in the queue starts it again
            if self.focused and job.status != STATUS_PAUSED and not (self.queue.auto and self.queue.queued()):
                self.set_focus(False)   # the queue has finished: the tool list comes back (#136)
        if self.progress.job is job:
            self.progress.update_job()
        if job.command in ("setup", SETUP_ALL):
            self.run_panel.show_setup_state()
            self.load_tools(force=True)
        if job.title == UPDATE_TITLE:
            QTimer.singleShot(0, lambda: self._clone_updated(job))
        msg = {"done": "finished", STATUS_PAUSED: "paused for review", "failed": "failed",
               "nothing": "found nothing to process", "cancelled": "was cancelled"}.get(job.status, job.status)
        self.statusBar().showMessage(f"{job.describe()} {msg}", 0)
        QApplication.alert(self, 0)
        self._notify(job)
        self._show_job_results(job)
        if guide.waits(job):
            QTimer.singleShot(0, lambda: self._offer_ending(job))

    def _offer_ending(self, job: Job) -> None:
        """A run that you finish yourself has ended (#1543): its picture opens by itself, but never over another run, a queue that
        goes on, a dialog, or a picture that is open in the Finish tab. Then the run says Ready to finish."""
        busy = self.queue.running_job is not None or (self.queue.auto and bool(self.queue.queued()))
        if busy or self.finish_panel.is_open() or QApplication.activeModalWidget() is not None or not self.open_ending(job):
            self.statusBar().showMessage(f"{job.describe()}: {guide.READY.lower()}. Click the run in the Queue tab when you want to.", 0)
            self.queue_panel.refresh()

    def open_ending(self, job: Job) -> bool:
        """The run's picture, opened for you to finish: in the Finish tab, or its linear files. Several targets: a list to choose
        from. False when there is nothing to open."""
        folders = guide.to_finish(job)
        ok = self._finish_here(folders) if job.ending == guide.HERE else self._finish_elsewhere(folders)
        if ok:
            job.ending_shown = True
            self.queue.job_changed()
        return ok

    def _finish_here(self, folders: list) -> bool:
        can = [f for f in folders if adjusting.kept_folders(f)]
        if not can:
            return False
        self._show_results(str(can[-1]))
        if len(can) == 1:
            self.adjust_run(str(can[0]))
        else:
            self.finish_panel.set_root(self.results_panel.root)
            self.tabs.setCurrentWidget(self.finish_panel)
        return True

    def _finish_elsewhere(self, folders: list) -> bool:
        can = [f for f in folders if linear.pictures(f, self.tools)]
        if not can:
            return False
        self._show_results(str(can[-1]))
        return self.results_panel.open_linear(can) is not None

    def _notify(self, job: Job) -> None:
        """A desktop notice for a run that ended while AstroProc wasn't in front (#1228): at the end of a queue
        that runs by itself, and for every pause or failure. Where the desktop has no notification area, the
        taskbar flag above is all there is."""
        if job.status in ("done", "nothing"):
            self._queue_ended += 1
        goes_on = bool(self.queue.auto and self.queue.queued())
        n = runnotice.notice(job, enabled=self.run_notices, queue_goes_on=goes_on,
                             in_front=self.isActiveWindow() and not self.isMinimized(),
                             finished_in_queue=self._queue_ended)
        if not goes_on:
            self._queue_ended = 0
        tray = self._notice_icon() if n else None
        if tray is not None:
            tray.show()
            tray.showMessage(n["title"], n["text"], tray.icon(), 15_000)

    def _notice_icon(self):
        """The icon in the notification area that notices come from; None where the desktop has none."""
        from PySide6.QtWidgets import QSystemTrayIcon
        if self._tray is None:
            if not (QSystemTrayIcon.isSystemTrayAvailable() and QSystemTrayIcon.supportsMessages()):
                return None
            self._tray = QSystemTrayIcon(self.windowIcon(), self)
            self._tray.setToolTip(self.windowTitle())
            self._tray.messageClicked.connect(self._bring_forward)
            self._tray.activated.connect(lambda *_: self._bring_forward())
        return self._tray

    def _bring_forward(self) -> None:
        """A notice clicked: the window in front, on the Queue's run."""
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()
        if self._tray is not None:
            self._tray.hide()

    def _show_job_results(self, job: Job) -> None:
        """After a run: the Show results link, the paused run's progress, the Results tab and the tour's results."""
        folder = result_folder(job) if job.status in ("done", STATUS_PAUSED) else None
        if folder:
            self._last_results = folder
            self.results_link.setText("<a href='results'>Show results</a>")
            self.results_link.setToolTip(folder)
            self.results_link.show()
        if self.library:
            self._update_results_link()      # the first run makes _processed
        if job.status == STATUS_PAUSED and self.progress.job is not job and self.queue.running_job is None:
            self.progress.show_job(job, None, self.tools[job.tool].stages if job.tool in self.tools else [])
        if self.tabs.currentWidget() is self.results_panel:
            self.results_panel.show_folder(self.results_panel.folder)
        self.finish_panel.job_done(job.id, job.status == "done", folder or "")
        if (job.id in self._sample_jobs or job.parent in self._sample_jobs) and folder and job.status == "done":
            self._sample_jobs.add(job.id)
            self._show_results(folder)          # the tour said the Results tab opens when it's done

    def _job_selected(self, job: Job) -> None:
        live = self.queue.running_job is job
        tool = self.tools.get(job.tool)
        self.progress.show_job(job, self.queue.tracker() if live else None, tool.stages if tool else [])
        if live:
            self.progress.set_held(self.queue.held(job))

    def _continue(self, job: Job, review) -> None:
        nxt = self.queue.continue_job(job, review=review, start=True)
        if nxt is None:
            QMessageBox.warning(self, "Continue run", "This run can't be continued: it didn't say which stage comes next. Run it again from the Run tab instead.")
            return
        if self.queue.running_job is not None and self.queue.running_job is not nxt:
            self.statusBar().showMessage("Queued to continue after the current run.", 10000)

    def open_frames(self, folders: list):
        """The frame browser for a paused run's night (#202): the one night, or the night picked from a list."""
        from ..core import framebrowser
        from .frames_dialog import FramesDialog
        found = [(f, framebrowser.manifest_of(f)) for f in folders]
        found = [(f, m) for f, m in found if m is not None]
        if not found:
            return None
        if len(found) > 1:
            labels = [Path(f).name for f, _ in found]
            text, ok = QInputDialog.getItem(self, "Check frames", "Which night's frames?", labels, 0, False)
            if not ok:
                return None
            found = [found[labels.index(text)]]
        dlg = FramesDialog(found[0][1], self)
        dlg.show()
        return dlg

    # ---------------------------------------------------------------- the command line (#214)
    def _console_job(self, job: Job, now: bool) -> None:
        """A typed run: with the tool's settings from the Settings tab, as the Run tab's would have, then queued
        through the same guard."""
        tool = self.tools.get(job.tool)
        if tool is not None:
            label, cfg, _dirty, problems = self.settings_panel.config_for(tool)
            if problems:
                self.progress.console.say(f"{tool_title(tool)}'s settings need fixing first (Settings tab): "
                                          + "; ".join(problems[:3]), error=True)
                return
            job.profile, job.config = label, cfg
        if job.overwrite and QMessageBox.question(
                self, "Overwrite results", "Write into the newest existing results folder, replacing what's there?") \
                != QMessageBox.StandardButton.Yes:
            self.progress.console.say("Nothing was queued.")
            return
        if not self._run_requested(job, now):
            self.progress.console.say("Nothing was queued.")

    def _console_helper(self, name: str, args: list) -> None:
        self.progress.frames_requested.connect(self.open_frames)
        con = self.progress.console
        if name == "queue":
            lines = []
            running = self.queue.running_job
            if running is not None:
                lines.append(f"Running: {running.describe()}")
            lines += [f"{i}. {j.describe()}" for i, j in enumerate(self.queue.queued(), 1)]
            paused = self._last_paused()
            if paused is not None:
                lines.append(f"Paused for review: {paused.describe()} (type continue)")
            con.say("\n".join(lines) or "The queue is empty.")
        elif name == "continue":
            paused = self._last_paused()
            if paused is None:
                con.say("No run is waiting for review.", error=True)
                return
            con.say(f"Continuing: {paused.describe()}")
            self._continue(paused, None)
        elif name == "cancel":
            if self.queue.running_job is None:
                con.say("No run is going.", error=True)
                return
            self._cancel()

    def _hold(self) -> None:
        """Pause the running run, or carry on with it (#235)."""
        if self.queue.held():
            self.queue.resume_current()
        elif self.queue.running_job is not None and not self.queue.pause_current():
            QMessageBox.information(self, "Pause run", "This run can't be paused just now (it is between two "
                                    "steps, or this computer doesn't allow it). Try again in a moment.")

    def _last_paused(self) -> Job | None:
        return next((j for j in reversed(self.queue.jobs) if j.status == STATUS_PAUSED and j.resume_from), None)

    def _cancel(self) -> None:
        j = self.queue.running_job
        if j and QMessageBox.question(self, "Cancel run", f"Stop “{j.describe()}” now?\n\nResults of the stage that "
                                      f"was running are incomplete.") == QMessageBox.StandardButton.Yes:
            self.queue.cancel_current()
            return
        p = self.progress.job
        if j is None and p is not None and p.status == STATUS_PAUSED and QMessageBox.question(
                self, "Cancel run", f"End “{p.describe()}” here, without going on?\n\nWhat it wrote so far stays "
                "in its results folder.") == QMessageBox.StandardButton.Yes:
            self.queue.end_paused(p)
            self.progress.update_job()
            self._fit_run_pane()

    def _being_written(self, path) -> bool:
        """Whether a run is still writing where `path` is (the file viewer opens it read-only, #81): inside
        the running run's results folder, or, before that folder is known, anywhere in the library's
        results. A run paused for review isn't running."""
        job = self.queue.running_job
        if job is None:
            return False
        folder = result_folder(job) or (str(processed_dir(Path(self.library))) if self.library else None)
        if not folder:
            return False
        try:
            return Path(path).resolve().is_relative_to(Path(folder).resolve())
        except OSError:
            return False

    def _queue_looks(self, jobs: list, now: bool) -> None:
        """The Finish tab's runs: a picture to save, which starts next, or its changes for other results."""
        busy = self.queue.running_job is not None
        for job in jobs:
            self.queue.add(job, front=now, start=now)
        if now:
            self.statusBar().showMessage("Another run is going: your picture is saved when it's done (see the Queue tab)." if busy
                                         else f"Running {jobs[0].describe()}", 10000)
        else:
            self.statusBar().showMessage(f"Queued {len(jobs)} run{'s' if len(jobs) != 1 else ''} with your changes. Start the queue in the "
                                         "Queue tab.", 15000)

    def _show_results(self, folder: str) -> None:
        self.tabs.setCurrentWidget(self.results_panel)
        own = next((p for p in Path(folder).parents if p.name == "_processed"), None)
        if own is not None and own != self.results_panel.root:      # another library's results (the sample's)
            self.results_panel.set_root(own)
        self.results_panel.select_folder(folder)

    def adjust_run(self, folder: str) -> None:
        """Adjust in the Results tab: the run's finished picture and its sliders, in the Finish tab (#1265)."""
        if self.results_panel.root is not None:
            self.finish_panel.set_root(self.results_panel.root)
        if self.finish_panel.open_run(folder, from_results=True) is not None:
            self.tabs.setCurrentWidget(self.finish_panel)

    # ---------------------------------------------------------------- the tour
    def request_tour_on_start(self) -> None:
        """At start (app.py): show the tour once the tools are known, if it is due (the first start, or new steps)."""
        self._tour_pending = True
        if self.tools and not self._loading:
            QTimer.singleShot(300, self._start_due_tour)

    def _start_due_tour(self) -> None:
        if not self._tour_pending:
            return
        if QApplication.activeModalWidget() is not None:       # the library or set-up question is still open
            QTimer.singleShot(500, self._start_due_tour)
            return
        self._tour_pending = False
        steps = tour_core.due_steps(tour_core.seen(self.app_settings))
        if steps:
            self.start_tour(steps)

    def start_tour(self, steps: list | None = None) -> TourOverlay | None:
        """The tour over the window (Take the tour, in the Help menu and the help window: every step). Returns it, or None if one is showing."""
        if self.tour is not None:
            return None
        # asked again at the last step: the tools may be set up while the tour is open (#1256)
        self.tour = TourOverlay(self, steps or list(tour_core.STEPS), self._tour_target, self._tour_enter,
                                sample_ok=self._sample_ready)
        self.tour.finished.connect(self._tour_finished)
        self.tour.start()
        return self.tour

    def _tour_target(self, target: str):
        """Where a tour step points: (widget, rect in it or None for all of it), or None."""
        if target == "tools":
            return self.tool_list.parentWidget(), None
        if target == "progress":
            return self.progress_scroll, None
        if target == "run-buttons":                 # Run now and Add to queue, which the step names (#484)
            return self.run_panel.action_bar, None
        if target == "guide-button":
            return self.run_panel.guide_btn, None
        if target.startswith("tab:"):
            bar = self.tabs.tabBar()
            for i in range(self.tabs.count()):
                if self.tabs.tabText(i) == target[4:]:
                    return bar, bar.tabRect(i)
        if target.startswith("menu:"):               # a menu of the menu bar (#137)
            bar = self.menuBar()
            for a in bar.actions():
                if a.text().replace("&", "") == target[5:]:
                    return bar, bar.actionGeometry(a)
        return None

    def _tour_enter(self, step) -> None:
        """Show the tab a step talks about (the Run tab for the run panel and the tool list)."""
        title = step.target[4:] if step.target and step.target.startswith("tab:") else "Run"
        for i in range(self.tabs.count()):
            if self.tabs.tabText(i) == title:
                self.tabs.setTabEnabled(i, True)        # the Planner, greyed for another tool, is shown all the same
                self.tabs.setCurrentIndex(i)

    def _tour_finished(self, how: str) -> None:
        self.tour = None
        tour_core.mark_seen(self.app_settings)
        self.tabs.setCurrentWidget(self.run_panel)
        if how == "sample":
            self.try_sample()

    def try_sample(self) -> SampleDialog | None:
        """Try the sample: which photos, real or synthetic (#1540), then a run on them. Returns the dialog, None when
        no sample can be run here."""
        ok, why = self._synthetic_ready()
        sets = [(s, self._set_problem(s)) for s in realsample.read_sets(self.tools_dir)]
        if not self._sample_ready()[0]:
            QMessageBox.information(self, "Try the sample", why)
            return None
        tool = tour_core.sample_tool(self.tools)
        self.sample_dialog = SampleDialog(sets, (tool_title(tool) if tool else "", "" if ok else why), sub_dir("sample"), self)
        self.sample_dialog.chosen.connect(self._sample_chosen)
        self.sample_dialog.open()
        return self.sample_dialog

    def _set_problem(self, s: realsample.RealSet) -> str:
        """Why a set of real photos can't be run here, or ""."""
        if getattr(self.tools.get(s.tool), "ok", False):
            return ""
        return f"{KNOWN_TITLES.get(s.tool, s.tool)} isn't set up yet: use Set up environment… in its Run tab first."

    def _sample_chosen(self, s: realsample.RealSet | None, lib: Path | None) -> None:
        if s is None:
            self.run_sample()
        else:
            self._run_on_sample(Job(tool=s.tool, command="run", root=str(lib), env=realsample.env(lib),
                                    title=f"{tool_title(self.tools[s.tool])} on sample photos: {s.title}"))

    def _sample_ready(self) -> tuple[bool, str]:
        """Whether any sample can be run, real or synthetic, and if not, why and what to do."""
        if any(not self._set_problem(s) for s in realsample.read_sets(self.tools_dir)):
            return True, ""
        return self._synthetic_ready()

    def _synthetic_ready(self) -> tuple[bool, str]:
        """Whether the synthetic sample's run can start, and if not, why and what to do."""
        why = tour_core.sample_problem(self.tools_dir)
        if why:
            return False, why
        if tour_core.sample_tool(self.tools) is None:
            if any(j.command in ("setup", SETUP_ALL) and j.status in ("queued", "running") for j in self.queue.jobs):
                return False, ("The tools are being set up (see the Queue tab). This button can be pressed once "
                               "that's done.")
            names = ", ".join(tool_title(t) for n in tour_core.SAMPLE_TOOLS if (t := self.tools.get(n)) is not None)
            return False, (f"None of the tools that can run the sample is set up yet ({names or 'none found'}). "
                           f"Set one up with Set up environment… in its Run tab, then take the tour again from "
                           f"Take the tour in the Help menu.")
        return True, ""

    def run_sample(self) -> Job | None:
        """A run on the synthetic sample: its library made in AstroProc's own folder, and a tool run on it with the sample's gear and site files. The user's library, gear and site are not touched. Returns the job."""
        ok, why = self._synthetic_ready()
        if not ok:
            QMessageBox.information(self, "Try the sample library", why)
            return None
        tool = tour_core.sample_tool(self.tools)
        lib = sub_dir("sample") / tour_core.SAMPLE_LIBRARY
        # the frames are made in AstroProc's own folder the first time (#336), before the run, as its first step
        make = tour_core.sample_make_argv(self.tools_dir, tool, lib)
        if make is None:
            QMessageBox.information(self, "Try the sample library", f"{tool_title(tool)} has no Python of its own "
                                    f"here, so the sample's frames can't be made. Set it up with Set up environment… "
                                    f"in its Run tab, then try again from Take the tour in the Help menu.")
            return None
        job = Job(tool=tool.name, command="run", root=str(lib), env=tour_core.sample_env(self.tools_dir),
                  title=f"{tool_title(tool)} on the sample library", before=[make])
        return self._run_on_sample(job)

    def _run_on_sample(self, job: Job) -> Job:
        """Queue a sample's run, first in line; its results open when it's done."""
        self._sample_jobs.add(job.id)
        busy = self.queue.running_job is not None
        self.queue.add(job, front=True, start=True)
        self.statusBar().showMessage("Another run is going: the sample starts when it's done (see the Queue tab)."
                                     if busy else f"Running {job.describe()}", 10000)
        return job

    # ---------------------------------------------------------------- closing
    # -- a folder dropped from the file manager (#27)

    @staticmethod
    def _dropped_paths(mime) -> list[str]:
        return [u.toLocalFile() if u.isLocalFile() else "" for u in mime.urls()] if mime.hasUrls() else []

    def dragEnterEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        if ev.mimeData().hasUrls():          # anything with a path or link: a wrong one is refused at the drop, with why
            ev.acceptProposedAction()
        else:
            ev.ignore()

    def dragMoveEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        self.dragEnterEvent(ev)

    def dropEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        ev.acceptProposedAction()
        self.drop_paths(self._dropped_paths(ev.mimeData()))

    def drop_paths(self, paths: list[str]) -> bool:
        """A drop onto the window: one folder becomes the Run tab's folder, ready for Run now or Add to queue.
        Anything else is refused with one line in the status line saying why. True when the folder was taken."""
        folder, why = folder_from_drop(paths)
        if not why:
            why = self.run_panel.take_folder(folder)
        if why:
            self.statusBar().showMessage(why, 15000)
            return False
        self.tabs.setCurrentWidget(self.run_panel)
        self.statusBar().showMessage(f"Folder to process: {folder}. Press {self.run_panel.run_btn.text()}, or Add to queue.", 15000)
        return True

    def focusNextPrevChild(self, forward: bool) -> bool:  # noqa: N802 (Qt name)
        """Tab and Shift+Tab go through the window as it is read, also through what was made since it opened."""
        taborder.arrange(self)
        return super().focusNextPrevChild(forward)

    def closeEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        if not self.gear_panel.confirm_close() or not self.site_panel.confirm_close():
            ev.ignore()
            return
        j = self.queue.running_job
        if j:
            r = QMessageBox.question(self, "Quit AstroProc", f"“{j.describe()}” is still running. Stop it and quit?\n\n"
                                     f"At the next start, AstroProc offers to run it again.")
            if r != QMessageBox.StandardButton.Yes:
                ev.ignore()
                return
        if self.doctor_dialog is not None:
            self.doctor_dialog.stop()
        self.run_panel.remember()
        self.app_settings.set("resume_queue", self.queue.resume_point())     # offered at the next start (#217)
        self.app_settings.set("geometry", self.saveGeometry().toBase64().data().decode())
        self.app_settings.save()
        self.queue.shutdown()
        self.planner_panel.shutdown()
        self.results_panel.shutdown()
        self.finish_panel.shutdown()
        ev.accept()
