"""Run tab: choose folder, stages and options for the selected tool, then run or queue it."""
from __future__ import annotations

import html
import os
import re
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton,
                               QRadioButton, QScrollArea, QSpinBox, QToolButton, QVBoxLayout, QWidget)

from ..core import guide, recent
from ..core.choose import choose_spec
from ..core.discovery import Tool
from ..core.helpparse import MANAGED, OptionSpec
from ..core.jobs import Job, build_args, quote_cmd
from . import look
from .guide_page import GuidePage
from .settings_panel import setting_label
from .common import (BASE_POINT_SIZE, MUTED, STATUS_COLOUR, ElidedLabel, FlowLayout, WrapLabel, breakable, muted, open_path,
                     relax_combo, scaled_font, set_applies, tool_glyph, tool_title, WrapCheckBox)

PICK_TOOL = "Pick a tool on the left first."


def _folder_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def workers_tip(help_text: str) -> str:
    """The Workers box's tooltip from the tool's own --workers help, as a sentence: what a worker is and what it
    costs differ per tool (planetproc: captures processed in parallel; deepskyproc: stacking processes)."""
    t = " ".join((help_text or "").split()) or "parallel processes"
    t = t[:1].upper() + t[1:]
    return t if t.endswith(".") else t + "."


class _OptionField:
    def __init__(self, spec: OptionSpec, widget: QWidget, getter, setter):
        self.spec, self.widget, self.get, self.set = spec, widget, getter, setter


class RunPanel(QWidget):
    run_requested = Signal(object, bool)       # Job, start now
    setup_requested = Signal(object)            # Tool
    edit_settings = Signal()
    readme_requested = Signal(object)           # Tool: show its README in the Help tab
    library_requested = Signal()                # the first run's Choose library… (the main window asks for it)
    add_photos_requested = Signal()             # Add photos…: copy photos into the library (#479)
    tool_wanted = Signal(str)                   # Guide me: another tool was picked under What did you photograph?
    gear_requested = Signal()                   # Guide me: the Gear tab, or the Site tab
    site_requested = Signal()
    options_folded = Signal(bool)               # the form folded away during a run, or shown again (#136)

    def __init__(self, app_settings, config_provider, parent=None):
        super().__init__(parent)
        self.app_settings = app_settings
        self.config_provider = config_provider     # tool -> (label, config, dirty, problems)
        self.summary_provider = None               # tool -> str
        self.tool: Tool | None = None
        self.library: str = ""
        self.library_gate = lambda: True       # the main window's: False while no library is chosen
        self._fields: list[_OptionField] = []
        self._fields_cmd: str | None = None
        self._moved: list[str] = []              # the command's options that are settings (#843): their labels
        self._moved_lost: dict[str, tuple[str, object]] = {}   # flag -> (label, value): once set on this tab,
        #                                                         no longer passed; kept until forgotten
        self._restoring = False
        self._busy = False                     # a run is going (set_busy)
        self.setting_up = lambda: False        # the tools are being set up (the window sets it, #1271)
        self.folded = False                    # the form is folded away to give the log room (#136)
        self.guiding = False                   # Guide me's questions show in place of the form (#1543)
        self.jobs_provider = lambda: []        # the queue's runs: a tool that has run before isn't guided by itself
        self.tools_provider = lambda: []       # the tools, for What did you photograph?
        self.time_provider = lambda job: ""    # how long a run should take, in words
        self.gear_names: list[str] = []
        self.site_names: list[str] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        lay = QVBoxLayout(body)

        self._build_header(lay)
        fl = self._build_source(lay)
        self._build_stages(fl)
        self._build_tool_options(fl)
        self._build_guide(lay)
        lay.addStretch(1)
        # Run now and Add to queue stay in view below the scrolling form: at the bottom of it they were
        # below the fold at the default size, and even maximised on a 4K screen (#472)
        outer.addWidget(self.action_bar)
        self.all_radio.setChecked(True)
        self.set_tool(None)

    def _build_header(self, lay):
        """The header: the tool's title, its buttons and the error box."""
        # -- header
        self.title = WrapLabel("Pick a tool on the left")
        self.title.setObjectName("title")
        self.title_icon = QLabel()            # the tool's icon (look.tool_icon), beside its name
        self.title_icon.hide()
        title_row = QHBoxLayout()
        title_row.addWidget(self.title_icon, 0, Qt.AlignmentFlag.AlignVCenter)
        title_row.addWidget(self.title, 1)
        lay.addLayout(title_row)
        head = FlowLayout()
        self.launcher_lab = ElidedLabel(min_width=60, hint_cap=360)
        self.launcher_lab.setObjectName("muted")
        head.addWidget(self.launcher_lab, 1)
        self.setup_btn = QPushButton("Set up environment…")
        self.setup_btn.setToolTip("Create the tool's .venv and install its requirements.txt "
                                  "(needs internet; takes a few minutes)")
        self.setup_btn.clicked.connect(lambda: self.tool and self.setup_requested.emit(self.tool))
        head.addWidget(self.setup_btn)
        self.folder_btn = QPushButton("Tool folder")
        self.folder_btn.setToolTip("Open the tool's own folder in your file manager")
        self.folder_btn.clicked.connect(lambda: self.tool and open_path(self.tool.folder, self))
        head.addWidget(self.folder_btn)
        self.readme_btn = QPushButton("README")
        self.readme_btn.setToolTip("Read the tool's README in AstroProc's help: what it needs, its stages and settings")
        self.readme_btn.clicked.connect(self._open_readme)
        head.addWidget(self.readme_btn)
        self.guide_btn = QPushButton("Guide me")
        self.guide_btn.setToolTip("A few questions in place of the form: where your photos are, how you want to finish the picture, and "
                                  "whether to check the frames first")
        self.guide_btn.clicked.connect(lambda: self.start_guide(ask_what=True))
        head.addWidget(self.guide_btn)
        lay.addLayout(head)
        self.desc = muted()
        self.desc.setTextFormat(Qt.TextFormat.RichText)
        self.desc.linkActivated.connect(self._desc_link)
        self._desc_full = ""
        lay.addWidget(self.desc)

        self.error_box = QFrame()
        self.error_box.setObjectName("errorbanner")
        eb = QVBoxLayout(self.error_box)
        self.error_lab = WrapLabel()
        self.error_lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        eb.addWidget(self.error_lab)
        lay.addWidget(self.error_box)
        self.error_box.hide()

        # the first start without a photo library: say so where you would run something, with the way to fix it
        self.lib_box = QFrame()
        self.lib_box.setObjectName("banner")
        lb = FlowLayout(self.lib_box)
        lb.setContentsMargins(8, 6, 8, 6)
        lb.addWidget(WrapLabel("<b>No photo library chosen yet.</b> Nothing can run until you choose the folder "
                               "that holds your photos."), 1)
        choose_lib = QPushButton("Choose library…")
        choose_lib.setToolTip("Pick your photo library: results go into one _processed folder inside it")
        choose_lib.clicked.connect(self.library_requested.emit)
        lb.addWidget(choose_lib)
        lay.addWidget(self.lib_box)
        self.lib_box.hide()

    def _build_source(self, lay):
        """What to process: the folder, and the session chooser."""
        # -- what to process
        self.form_box = QWidget()
        fl = QVBoxLayout(self.form_box)
        fl.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.form_box)
        self.guide_lab = WrapLabel()          # what was chosen in Guide me, with Change…
        self.guide_lab.setTextFormat(Qt.TextFormat.RichText)
        self.guide_lab.linkActivated.connect(lambda _href: self.start_guide())
        self.guide_lab.hide()
        fl.addWidget(self.guide_lab)

        g1 = QGroupBox("What to process")
        g1v = QVBoxLayout(g1)
        g1l = QFormLayout()
        g1l.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        g1v.addLayout(g1l)
        row = FlowLayout()
        self.root = QLineEdit()
        self.root.setAccessibleName("Folder")
        self.root.setMinimumWidth(160)
        self.root.setPlaceholderText("Photo library, or one folder inside it")
        self.root.textChanged.connect(self._changed)
        self.root.setAcceptDrops(False)        # a folder dropped here goes to the window (take_folder), not as a file: link
        row.addWidget(self.root, 1)
        b = QPushButton("Browse…")
        b.setToolTip("Choose the folder to process")
        b.clicked.connect(self._browse_root)
        row.addWidget(b)
        self.recent_btn = QToolButton()
        self.recent_btn.setText("Recent")
        self.recent_btn.setToolTip("Folders you ran recently and your favourite folders, and marking this one as a "
                                   "favourite")
        self.recent_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.recent_menu = QMenu(self.recent_btn)
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        self.recent_btn.setMenu(self.recent_menu)
        row.addWidget(self.recent_btn)
        lib = QPushButton("Whole library")
        lib.setToolTip("Let the tool find everything it recognises in the photo library")
        lib.clicked.connect(lambda: self.root.setText(self.library))
        row.addWidget(lib)
        self.choose_btn = QPushButton("Choose…")
        self.choose_btn.setToolTip("List what the tool finds in this folder and tick what to process")
        self.choose_btn.clicked.connect(lambda: self.open_choose())
        row.addWidget(self.choose_btn)
        add = QPushButton("Add photos…")
        add.setToolTip("Copy photos from a camera card or another folder into the photo library, in the folders "
                       "the tools look for")
        add.clicked.connect(self.add_photos_requested.emit)
        row.addWidget(add)
        self.choose_dialog = None
        g1l.addRow("Folder:", row)
        # under the form, not a row of it: as a form row it was given the height of a narrower label and centred
        # in it, which left a blank band under the Folder row
        self.input_hint = muted()
        self.input_hint.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        g1v.addWidget(self.input_hint)
        fl.addWidget(g1)
        return fl

    def _build_stages(self, fl):
        """What to run: the stages, workers, overwrite, gear and site rows."""
        # -- what to run
        g2 = QGroupBox("What to run")
        g2l = QVBoxLayout(g2)
        self.mode = QButtonGroup(self)
        r1 = FlowLayout()
        self.all_radio = QRadioButton("All stages, starting at")
        self.mode.addButton(self.all_radio)
        r1.addWidget(self.all_radio)
        self.start_box = relax_combo(QComboBox(), 14)
        self.start_box.setAccessibleName("The stage to start at")
        self.start_box.currentIndexChanged.connect(self._changed)
        r1.addWidget(self.start_box)
        r1.addStretch(1)
        g2l.addLayout(r1)
        self.review_cb = QCheckBox("Pause at the review points")
        self.review_cb.toggled.connect(self._changed)
        g2l.addWidget(self.review_cb)
        r2 = FlowLayout()
        self.one_radio = QRadioButton("One stage only:")
        self.mode.addButton(self.one_radio)
        r2.addWidget(self.one_radio)
        self.stage_box = relax_combo(QComboBox(), 14)
        self.stage_box.setAccessibleName("The only stage to run")
        self.stage_box.currentIndexChanged.connect(self._command_changed)
        r2.addWidget(self.stage_box)
        r2.addStretch(1)
        g2l.addLayout(r2)
        r2b = FlowLayout()
        self.other_radio = QRadioButton("Other:")
        self.other_radio.setToolTip("Commands outside the processing pipeline (e.g. planning a night)")
        self.mode.addButton(self.other_radio)
        r2b.addWidget(self.other_radio)
        self.other_box = relax_combo(QComboBox(), 14)
        self.other_box.setAccessibleName("Other command")
        self.other_box.currentIndexChanged.connect(self._command_changed)
        r2b.addWidget(self.other_box)
        r2b.addStretch(1)
        self.other_row = QWidget()
        self.other_row.setLayout(r2b)
        g2l.addWidget(self.other_row)
        self.other_desc = muted()
        g2l.addWidget(self.other_desc)
        self.other_radio.toggled.connect(self._command_changed)
        self.all_radio.toggled.connect(self._command_changed)
        self.stages_lab = muted()
        g2l.addWidget(self.stages_lab)
        r3 = FlowLayout()
        r3.addWidget(QLabel("Workers:"))
        self.workers = QSpinBox()
        self.workers.setAccessibleName("Workers")
        self.workers.setRange(0, 64)
        self.workers.setSpecialValueText("Tool default")
        self.workers.setToolTip("Parallel processes.")      # the selected tool's own --workers help, once one is picked
        self.workers.valueChanged.connect(self._changed)
        r3.addWidget(self.workers)
        r3.addSpacing(20)
        self.overwrite_cb = QCheckBox("Overwrite the newest results")
        self.overwrite_cb.setToolTip("Instead of a new stamped folder. Normally every run writes its own "
                                     "<name>_processed-<date-time>_v<version> folder and keeps the earlier results.")
        self.overwrite_cb.toggled.connect(self._changed)
        r3.addWidget(self.overwrite_cb)
        r3.addStretch(1)
        g2l.addLayout(r3)
        r4 = FlowLayout()
        r4.addWidget(QLabel("Gear setup:"))
        self.gear_box = relax_combo(QComboBox(), 22)
        self.gear_box.setAccessibleName("Gear setup")
        self.gear_box.setToolTip("Your gear from the Gear tab. Auto matches each night's frames to a setup by camera, "
                                 "lens focal length and folder. The run pauses for you to confirm when the frames' "
                                 "EXIF or the measured image scale disagree with the setup.")
        self.gear_box.addItem("Auto (match each capture)", "auto")
        self.gear_box.currentIndexChanged.connect(self._changed)
        r4.addWidget(self.gear_box)
        self.gear_note = muted()
        r4.addWidget(self.gear_note, 1)
        self.gear_row = QWidget()
        self.gear_row.setLayout(r4)
        g2l.addWidget(self.gear_row)
        r5 = FlowLayout()
        r5.addWidget(QLabel("Site:"))
        self.site_box = relax_combo(QComboBox(), 22)       # room for its Auto entry
        self.site_box.setAccessibleName("Site")
        self.site_box.setToolTip("Your sites from the Site tab. Auto uses the locked site if there is one; eclipseproc "
                                 "otherwise picks the saved site nearest the frames' GPS, and the other tools the first "
                                 "in the list. A site picked here is used for this run whatever is locked.")
        self.site_box.addItem("Auto (your usual site)", "auto")
        self.site_box.currentIndexChanged.connect(self._changed)
        r5.addWidget(self.site_box)
        self.site_note = muted()
        r5.addWidget(self.site_note, 1)
        self.site_row = QWidget()
        self.site_row.setLayout(r5)
        g2l.addWidget(self.site_row)
        fl.addWidget(g2)

    def _build_tool_options(self, fl):
        """The tool's options (from its --help), the settings line, the command preview and the run buttons."""
        # -- tool options (from --help)
        self.opt_group = QGroupBox("Tool options")
        self.opt_form = QFormLayout(self.opt_group)
        self.opt_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        fl.addWidget(self.opt_group)
        g4 = QGroupBox("Extra arguments")
        g4l = QVBoxLayout(g4)
        self.extra = QLineEdit()
        self.extra.setAccessibleName("Extra arguments")
        self.extra.setPlaceholderText('Anything else, as on the command line, e.g. --set finish.sky_level=0.12')
        self.extra.textChanged.connect(self._changed)
        g4l.addWidget(self.extra)
        fl.addWidget(g4)

        # -- settings
        g5 = QGroupBox("Settings")
        g5l = QHBoxLayout(g5)
        col = QVBoxLayout()
        self.settings_lab = WrapLabel()
        col.addWidget(self.settings_lab)
        # the tool's own settings that its command line also takes as options (#843): edited on the Settings tab,
        # named here so they can be found
        self.moved_lab = WrapLabel()
        self.moved_lab.setObjectName("muted")
        self.moved_lab.hide()
        self.moved_lab.linkActivated.connect(lambda _href: self._forget_moved())
        col.addWidget(self.moved_lab)
        g5l.addLayout(col, 1)
        eb2 = self.edit_btn = QPushButton("Edit settings…")
        eb2.clicked.connect(self.edit_settings.emit)
        g5l.addWidget(eb2)
        fl.addWidget(g5)

        # -- command preview and buttons
        self.cmd = WrapLabel()
        self.cmd.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.cmd.setFont(scaled_font(mono=True, rel=0.9))
        self.cmd.setObjectName("muted")
        fl.addWidget(self.cmd)
        self.action_bar = QFrame()
        self.action_bar.setObjectName("actionBar")
        self.action_bar.setFrameShape(QFrame.Shape.NoFrame)
        # a plain row: a FlowLayout's height-for-width made the whole Run tab as tall as its form, so the
        # tab's page scrolled the bar out of view again at the minimum window
        btns = QHBoxLayout(self.action_bar)
        btns.setContentsMargins(9, 6, 9, 6)
        # during a run the form folds away so the log has the room (#136); this brings it back, so that
        # another run can still be set up and queued
        self.fold_btn = QPushButton("Show options")
        self.fold_btn.setToolTip("Show this tool's run options again, to change them and add another run to "
                                 "the queue")
        self.fold_btn.clicked.connect(lambda: self.fold(not self.folded))
        btns.addWidget(self.fold_btn)
        self.fold_lab = ElidedLabel("Folded while a run goes, to give the log room", min_width=40)
        self.fold_lab.setObjectName("muted")
        btns.addWidget(self.fold_lab, 1)
        self.all_btn = QPushButton("Show all options")
        self.all_btn.setToolTip("Leave the questions, and set up the run in the full form. Your answers stay in it.")
        self.all_btn.clicked.connect(lambda: self.end_guide())
        btns.addWidget(self.all_btn)
        self.all_btn.hide()
        self.fold_btn.hide()
        self.fold_lab.hide()
        btns.addStretch(1)
        self.queue_btn = QPushButton("Add to queue")
        self.queue_btn.setToolTip("Put this run at the end of the queue (Ctrl+Shift+Enter)")
        self.queue_btn.clicked.connect(lambda: self._request(False))
        btns.addWidget(self.queue_btn)
        self.run_btn = QPushButton("Run now")
        self.run_btn.setToolTip("Start this run now (Ctrl+Enter)")
        self.run_btn.setObjectName("primary")
        self.run_btn.clicked.connect(lambda: self._request(True))
        btns.addWidget(self.run_btn)

    # ---------------------------------------------------------------- tool
    def set_gear_setups(self, names: list[str], note: str = "", retired: set[str] | frozenset = frozenset()) -> None:
        """The setups in the shared gear file (Gear tab), offered for runs of tools that take --gear-setup.
        Retired setups are not offered, unless the tool was last run with one."""
        cur = self.gear_box.currentData() or "auto"
        if self.tool and self.tool.ok:
            cur = self.app_settings.tool_state(self.tool.name).get("gear_setup") or cur
        self.gear_box.blockSignals(True)
        self.gear_box.clear()
        self.gear_box.addItem("Auto (match each capture)", "auto")
        for n in names:
            self.gear_box.addItem(n, n)
        if cur not in ("auto", *names):
            self.gear_box.addItem(f"{cur} ({'retired' if cur in retired else 'not in the gear file'})", cur)
        self.gear_box.setCurrentIndex(max(self.gear_box.findData(cur), 0))
        self.gear_box.blockSignals(False)
        self.gear_names = list(names)
        self.gear_note.setText(note or ("" if names else "no setups yet: add your gear in the Gear tab"))
        self._changed()

    def set_sites(self, names: list[str], note: str = "") -> None:
        """The sites in the shared site file (Site tab), offered for runs of tools that take --site-name."""
        cur = self.site_box.currentData() or "auto"
        if self.tool and self.tool.ok:
            cur = self.app_settings.tool_state(self.tool.name).get("site_name") or cur
        self.site_box.blockSignals(True)
        self.site_box.clear()
        self.site_box.addItem("Auto (your usual site)", "auto")
        for n in names:
            self.site_box.addItem(n, n)
        if cur not in ("auto", *names):
            self.site_box.addItem(f"{cur} (not in the site file)", cur)
        self.site_box.setCurrentIndex(max(self.site_box.findData(cur), 0))
        self.site_box.blockSignals(False)
        self.site_names = list(names)
        self.site_note.setText(note)
        self._changed()

    def set_library(self, library: str, astroproc_folder: str = "") -> None:
        """Folders that meant "the whole library" follow the library: the previous one, and the
        AstroProc folder (which AstroProc used to assume). Left as they were, a later run would write
        a second _processed there."""
        stale = {_folder_key(p) for p in (self.library, astroproc_folder) if p}
        if library:
            stale.discard(_folder_key(library))
        else:
            stale = set()
        self.library = library
        self.lib_box.setVisible(not library)
        if stale:
            for st in self.app_settings.data.get("tools", {}).values():
                if st.get("root") and _folder_key(st["root"]) in stale:
                    st["root"] = library
        cur = self.root.text().strip()
        if not cur or _folder_key(cur) in stale:
            self.root.setText(library)

    # the tool's description: two or three lines, with More… for the rest (it used to push the form down)
    DESC_SHORT = 170

    @classmethod
    def short_desc(cls, text: str) -> str:
        """The start of a description shown before More…: the sentences (or clauses ending in ";") that fit in
        about 260 characters, else the whole first sentence when it ends by 400, else up to a clause break (a comma
        or colon outside brackets) with "…". It
        used to stop mid-phrase ("…then per… More…") in five of the six tools."""
        ends = [m.end() for m in re.finditer(r"[.;](?=\s|$)", text)]
        fit = [e for e in ends if 60 <= e <= cls.DESC_SHORT + 90]
        first = next((e for e in ends if e >= 60), None)
        if fit:
            cut = fit[-1]
        elif first is not None and first <= cls.DESC_SHORT + 230:
            cut = first
        else:
            return cls._clause_cut(text)
        return text[:cut].rstrip(";").rstrip() + ("." if text[cut - 1] == ";" else "")

    @classmethod
    def _clause_cut(cls, text: str) -> str:
        """short_desc when no sentence ends soon enough: up to the last clause break (", " or ": " outside
        brackets), else the last space, with "…"."""
        depth, cut = 0, -1
        for i, ch in enumerate(text[:cls.DESC_SHORT + 90]):
            depth += (ch == "(") - (ch == ")")
            if depth == 0 and ch in ",:" and text[i + 1:i + 2] == " " and i >= 60:
                cut = i
        if cut < 0:
            cut = text.rfind(" ", 0, cls.DESC_SHORT)
        return text[:cut if cut > 60 else cls.DESC_SHORT].rstrip(" ,;:(") + "…"

    def _set_desc(self, text: str, open_: bool = False) -> None:
        self._desc_full = text
        short = self.short_desc(text) if text else ""
        if not text or short.rstrip(".…") == text.rstrip(".") or len(text) <= len(short) + 30 or open_:
            more = " <a href='less'>Less</a>" if open_ and short.rstrip(".…") != text.rstrip(".") else ""
            self.desc.setText(html.escape(text) + more)
            return
        self.desc.setText(html.escape(short) + " <a href='more'>More…</a>")

    def _desc_link(self, href: str) -> None:
        self._set_desc(self._desc_full, href == "more")

    def set_tool(self, tool: Tool | None) -> None:
        if self.tool is not None and not self._restoring:
            self._remember()
        if self.folded and tool is not self.tool:
            self.fold(False)              # another tool picked during a run: its options, to queue it (#136)
        self.tool = tool
        for w in (self.folder_btn, self.readme_btn):          # greyed with the reason, not hidden (principle 2)
            set_applies(w, tool is not None, PICK_TOOL)
        asked, self._guide_next = self._guide_next, False
        self.end_guide(remember=False)
        set_applies(self.guide_btn, guide.has_guide(tool), PICK_TOOL if tool is None else
                    f"{tool_title(tool)} can't run yet." if not tool.ok else f"{tool_title(tool)} processes no photos.")
        if tool is None:
            self._no_tool()
            return
        self._show_title(tool)
        self._show_error(tool)
        if not tool.ok:
            self._blank_form(f"{tool_title(tool)} can't run yet: see the message at the top of this tab.")
            self._apply_run_buttons()
            return
        self._form_applies(True)
        self._apply_run_buttons()
        title = tool_title(tool)
        set_applies(self.edit_btn, bool(tool.settings), f"{title} has no settings to edit.")
        self.input_hint.setText(_input_hint(tool))
        self._restoring = True
        self._fill_commands(tool, title)
        self._restore()
        self._restoring = False
        self._command_changed()
        if asked or guide.due(tool, self.app_settings.tool_state(tool.name), self.jobs_provider()):
            self.start_guide(ask_what=asked)

    def _no_tool(self) -> None:
        """The tab with no tool picked."""
        set_applies(self.setup_btn, False, PICK_TOOL)
        self.title.setText("Pick a tool on the left")
        self.title_icon.hide()
        self._set_desc("")
        self.launcher_lab.setText("")
        self._blank_form("Pick a tool on the left.")
        self.error_box.hide()

    def _show_title(self, tool: Tool) -> None:
        """The tool's icon, title and version, description, and the Python it runs with."""
        pm = look.pixmap(look.tool_icon(tool), 32, self)
        if pm is not None:
            self.title_icon.setPixmap(pm)
            prefix = ""
        else:
            prefix = tool_glyph(tool) + "  "
        self.title_icon.setVisible(pm is not None)
        sub = f"{tool.name} {tool.version}".strip()
        sub = "" if sub == tool_title(tool) else sub           # a broken tool's title is its name: once is enough
        self.title.setText(f"{prefix}{html.escape(tool_title(tool))}"
                           + (f"  <span style='font-size:{BASE_POINT_SIZE}pt; color:{MUTED}'>"     # the base size beside the title
                              f"{html.escape(sub)}</span>" if sub else ""))
        self._set_desc(tool.description or "")
        lab = tool.launcher.label if tool.launcher else "no Python found"
        self.launcher_lab.setText(f"runs with: {lab}")
        self.launcher_lab.setToolTip(" ".join(tool.launcher.argv) if tool.launcher else "")

    def show_setup_state(self) -> None:
        """The set-up run started or ended: say so, or what to do, for the tool shown (#1271)."""
        if self.tool is not None:
            self._show_error(self.tool)

    def _box_look(self, name: str) -> None:
        if self.error_box.objectName() != name:
            self.error_box.setObjectName(name)
            self.error_box.style().unpolish(self.error_box)
            self.error_box.style().polish(self.error_box)

    def _show_error(self, tool: Tool) -> None:
        """Why the tool can't run, and what to do about it; hidden when it can. While the tools are being set up,
        a calm line says so instead, with no button to click that is greyed (#1271)."""
        if not tool.error:
            self.error_box.hide()
            return
        if self._needs_setup() and self.setting_up():
            self._box_look("banner")
            self.error_lab.setText(f"<b>The tools are being set up.</b><br>{html.escape(tool_title(tool))} can run "
                                   f"once that's done: the Queue tab shows how it goes, and this tab updates by itself.")
            self.error_box.show()
            return
        self._box_look("errorbanner")
        self.error_lab.setText(f"<b>{html.escape(tool_title(tool))} can't run yet.</b><br>"
                               f"{breakable(tool.error)}<br><br>"
                               + ("<b>What to do:</b> click <b>Set up environment…</b> above (needs internet, "
                                  "a few minutes; the tool is read again when it ends), or run setup in the "
                                  "AstroProc folder for every tool at once and start AstroProc again." if self._needs_setup()
                                  else "<b>What to do:</b> fix the problem above (an old tool: update it to the "
                                  "version that came with this AstroProc), then start AstroProc again. The "
                                  "tool's README (button above) says what it needs."))
        self.error_box.show()

    def _fill_commands(self, tool: Tool, title: str) -> None:
        """The start stage, single stage and other command lists for the tool."""
        self.start_box.clear()
        self.start_box.addItems(tool.stages)
        self.stage_box.clear()
        self.stage_box.addItems(tool.stage_commands)
        for w in (self.one_radio, self.stage_box):
            set_applies(w, bool(tool.stage_commands), f"{title} can't run a single stage on its own.")
        self.other_box.clear()
        for d in tool.extra_commands:
            self.other_box.addItem(d.get("title") or d["name"], d["name"])
        set_applies(self.other_row, bool(tool.extra_commands),
                    f"{title} has nothing to run outside its processing stages.")
        self.other_desc.setVisible(False)

    def _form_applies(self, on: bool, reason: str = "") -> None:
        """The form and the Run now / Add to queue bar below it are greyed (or not) together: the bar is
        outside the form's scroll area so that it stays in view (#472)."""
        set_applies(self.form_box, on, reason)
        set_applies(self.action_bar, on, reason)

    def _blank_form(self, reason: str) -> None:
        """No tool that can run: nothing of the previous tool stays in the form, and all of it is greyed."""
        self._form_applies(True)
        was, self._restoring = self._restoring, True
        for box in (self.start_box, self.stage_box, self.other_box):
            box.clear()
        for lab in (self.input_hint, self.stages_lab, self.other_desc, self.settings_lab, self.cmd):
            lab.setText("")
        self.other_desc.setVisible(False)
        self.extra.setText("")
        self.review_cb.setText("Pause at the review points")
        self._clear_options()
        self._restoring = was
        self._form_applies(False, reason)

    def _needs_setup(self) -> bool:
        t = self.tool
        return bool(t and t.package is not None and (t.launcher is None or t.launcher.kind != "venv" or not t.ok))

    def set_busy(self, busy: bool) -> None:
        """A run is going (or has just finished): what would start another one now is greyed. When a run
        starts the form folds away, to give the log the room; when the last one ends it comes back (#136)."""
        was, self._busy = self._busy, bool(busy)
        self.fold_btn.setVisible(self._busy)
        if self._busy and not was:
            self.fold(True)
        elif not self._busy:
            self.fold(False)
        self._apply_run_buttons()

    def fold(self, on: bool) -> None:
        """Fold the form away (the title, Add to queue and Run now stay), or show it again."""
        on = bool(on) and self._busy
        self.form_box.setVisible(not on and not self.guiding)
        self.guide_page.setVisible(not on and self.guiding)
        self.fold_lab.setVisible(on)
        self.fold_btn.setText("Show options" if on else "Hide options")
        self.fold_btn.setToolTip("Show this tool's run options again, to change them and add another run to the "
                                 "queue" if on else "Fold the run options away to give the log more room")
        if on != self.folded:
            self.folded = on
            self.options_folded.emit(on)

    def _apply_run_buttons(self) -> None:
        t = self.tool
        if t is None:
            return
        why = ""
        if t.package is None:
            why = f"There is nothing to set up: no Python package was found in {tool_title(t)}'s folder."
        elif not self._needs_setup():
            why = f"{tool_title(t)} already runs with its own environment (.venv)."
        elif self._busy:
            why = "A run is going: set up the environment when it has finished."
        set_applies(self.setup_btn, not why, why)
        if t.ok:
            set_applies(self.run_btn, not self._busy,
                        "A run is going: use Add to queue (Run selected next in the Queue tab puts it first).")
            if self.guiding and not self.guide_page.answers.finish:
                for b in (self.run_btn, self.queue_btn):
                    set_applies(b, False, "Choose how you want to finish the picture first.")
            else:
                set_applies(self.queue_btn, True)

    def refresh_settings_summary(self) -> None:
        if self.tool and self.tool.ok and self.summary_provider:
            _, _, _, problems = self.config_provider(self.tool)
            txt = self.summary_provider(self.tool)
            if problems:
                txt += (f"<br><span style='color:{STATUS_COLOUR['failed']}'>Not used, fix in the Settings tab: "
                        + "; ".join(html.escape(p) for p in problems) + "</span>")
            self.settings_lab.setText(txt)
        self._changed()

    # ---------------------------------------------------------------- command and options
    def command(self) -> str:
        if self.other_radio.isChecked() and self.other_box.currentData():
            return self.other_box.currentData()
        if self.one_radio.isChecked() and self.stage_box.currentText():
            return self.stage_box.currentText()
        return "run"

    def _command_changed(self, *_):
        if not self.tool or not self.tool.ok:
            return
        cmd = self.command()
        is_run = cmd == "run"
        name = tool_title(self.tool)
        what_cmd = self._cmd_words(cmd)
        has_from = self.tool.supports("run", "--from")
        set_applies(self.start_box, is_run and has_from,
                    "Choose All stages to pick where to start." if has_from
                    else f"{name} always starts at its first stage.")
        rp = self._review_state(is_run, name)
        self._flag_rows_state(cmd, name, what_cmd)
        self._choose_state(cmd, name, what_cmd)
        self.stages_lab.setText("Stages: " + " → ".join(self.tool.stages)
                                + ("    Review points: " + ", ".join(rp) if rp else ""))
        self._other_desc_state(cmd)
        if not self._restoring:
            self._remember()
        self._build_options(cmd)
        self._changed()

    def _review_state(self, is_run: bool, name: str) -> list[str]:
        """The pause-at-review-points box for this command; returns the tool's review points."""
        rv = self.tool.option("run", "--review")
        rp = self.tool.review_points
        set_applies(self.review_cb, True)
        self.review_cb.setText("Pause at the review points" + (f" (after {', '.join(rp)})" if rv and rp else ""))
        self.review_cb.setToolTip(rv.help if rv is not None else "")
        set_applies(self.review_cb, rv is not None and is_run,
                    f"{name} has no review points to pause at." if rv is None
                    else "Pausing at the review points is for All stages only.")
        return rp

    def _flag_rows_state(self, cmd: str, name: str, what_cmd: str) -> None:
        """The workers, overwrite, gear and site rows: each applies when the command takes its flag."""
        for w, flag, what in ((self.workers, "--workers", "a number of workers"),
                              (self.overwrite_cb, "--overwrite", "an overwrite option"),
                              (self.gear_row, "--gear-setup", "a gear setup"),
                              (self.site_row, "--site-name", "a site")):
            set_applies(w, self.tool.supports(cmd, flag), f"{name} doesn't take {what} for {what_cmd}.")
        wo = self.tool.option(cmd, "--workers")
        if wo is not None:                                # what a worker is differs per tool (#119)
            self.workers.setToolTip(workers_tip(wo.help))

    def _choose_state(self, cmd: str, name: str, what_cmd: str) -> None:
        """The Choose button: on when the tool can list what it would process for this command."""
        spec = choose_spec(self.tool, cmd)
        set_applies(self.choose_btn, True)
        if spec is None:
            set_applies(self.choose_btn, False, f"{name} can't list what it would process for {what_cmd}, so there "
                                                "is nothing to tick.")
            return
        opt = next((f.spec.label for f in self._fields if spec["option"] in f.spec.flags), None)
        self.choose_btn.setToolTip((spec.get("title") or "Choose") + ": list what the tool finds in this folder "
                                   "and tick what to process" + (f" (fills {opt})" if opt else ""))

    def _other_desc_state(self, cmd: str) -> None:
        """The description of a command other than All stages, with its results and whether a folder is needed."""
        ex = self.tool.extra(cmd)
        self.other_desc.setVisible(ex is not None)
        if ex is None:
            return
        txt = ex.get("description") or ""
        if ex.get("outputs"):
            txt += f"  Results: {ex['outputs']}"
        if not self.tool.root_required(cmd):
            txt += "  (The folder is optional for this.)"
        self.other_desc.setText(txt.strip())

    def _cmd_words(self, cmd: str) -> str:
        """A command in words, for a greyed control's reason: "a whole run", "the stack stage on its own", or an
        extra command's title ("Plan a night")."""
        if cmd == "run":
            return "a whole run"
        ex = self.tool.extra(cmd) if self.tool else None
        if ex is not None:
            return f"“{ex.get('title') or cmd}”"
        return f"the {cmd} stage on its own"

    def _clear_options(self) -> None:
        set_applies(self.opt_group, True)
        while self.opt_form.rowCount():
            self.opt_form.removeRow(0)
        self._fields = []
        self._fields_cmd = None
        self._moved, self._moved_lost = [], {}
        self._show_moved()

    def _build_options(self, cmd: str) -> None:
        self._clear_options()
        self._fields_cmd = cmd
        specs = [o for o in self.tool.options.get(cmd, []) if not (set(o.flags) & MANAGED)]
        specs.sort(key=lambda o: not o.positional)      # the files a command works on come first (#159)
        saved = self.app_settings.tool_state(self.tool.name).get("options", {}).get(cmd, {})
        # an option that only sets one of the tool's settings is edited on the Settings tab (#843), where the
        # profiles keep it; the command line still takes it
        setting = self.tool.setting_flags
        moved = [o for o in specs if set(o.flags) & set(setting)]
        specs = [o for o in specs if o not in moved]
        self._moved = list(dict.fromkeys(self._setting_name(setting[next(f for f in o.flags if f in setting)])
                                         for o in moved))
        self._moved_lost = {o.flag: (o.label, saved[o.flag]) for o in moved
                            if saved.get(o.flag) not in (None, "", False, [])}
        self._show_moved()
        for spec in specs:
            f = self._field(spec)
            self._fields.append(f)
            if spec.flag in saved:
                try:
                    f.set(saved[spec.flag])
                except (TypeError, ValueError):
                    pass
            label = QLabel(spec.label + (" *" if spec.required else "") + ":")
            label.setToolTip(spec.help)
            self.opt_form.addRow(label, f.widget)
        if not specs:
            self.opt_form.addRow("", muted("None for this command."))
            set_applies(self.opt_group, False, f"{tool_title(self.tool)} has no options of its own for "
                                               f"{self._cmd_words(cmd)}.")

    def _forget_moved(self) -> None:
        """Drop the values once given on this tab to options that are settings now (#843)."""
        if self.tool and self._fields_cmd:
            saved = self.app_settings.tool_state(self.tool.name).get("options", {}).get(self._fields_cmd, {})
            for flag in self._moved_lost:
                saved.pop(flag, None)
        self._moved_lost = {}
        self._show_moved()

    def _setting_name(self, key: str) -> str:
        """A setting as the Settings tab names it: "Finish > Orientation"."""
        info = next((x for x in self.tool.settings if x.get("key") == key), {}) if self.tool else {}
        sec, _, name = key.rpartition(".")
        label = info.get("title") or setting_label(name or key)
        return f"{setting_label(sec)} > {label}" if sec else label

    def _show_moved(self) -> None:
        """Under the settings line: which of the command's options are settings now (#843), and any value once
        given one of them on this tab, which a run no longer passes."""
        lab = getattr(self, "moved_lab", None)
        if lab is None:
            return
        if not self._moved:
            lab.hide()
            return
        text = "Set on the Settings tab: " + html.escape(", ".join(self._moved)) + "."
        if self._moved_lost:
            given = ", ".join(f"{label} ({'on' if v is True else v})" for label, v in self._moved_lost.values())
            text += (f"<br><span style='color:{STATUS_COLOUR['paused']}'>Earlier set here and no longer passed: "
                     + html.escape(given) + ". Set it on the Settings tab to keep it.</span> "
                     "<a href='forget'>Forget</a>")
        lab.setText(text)
        lab.show()

    def _field(self, spec: OptionSpec) -> _OptionField:
        tip = spec.help + (f"\n({spec.metavar})" if spec.positional
                           else f"\n({spec.flag} {spec.metavar or ''})" if spec.flag else "")
        if spec.kind == "switch":
            return self._switch_field(spec)
        if spec.kind == "choice":
            return self._choice_field(spec, tip)
        return self._text_field(spec, tip)

    def _switch_field(self, spec: OptionSpec) -> _OptionField:
        """A tick box for an option that takes no value."""
        text = spec.help or spec.label
        cb = WrapCheckBox(text[:1].upper() + text[1:])         # the tool's help as a label: sentence case
        cb.setToolTip(spec.flag)
        cb.toggled.connect(self._changed)
        return _OptionField(spec, cb, lambda: True if cb.isChecked() else None,
                            lambda v: cb.setChecked(bool(v)))

    def _choice_field(self, spec: OptionSpec, tip: str) -> _OptionField:
        """A list of the option's choices, with the tool's default first."""
        box = relax_combo(QComboBox(), 12)
        box.setAccessibleName(spec.label)
        box.addItem("(Tool default)", None)
        for c in spec.choices or []:
            box.addItem(c, c)
        box.setToolTip(tip)
        box.currentIndexChanged.connect(self._changed)

        def set_choice(v, b=box):
            i = b.findData(v)
            b.setCurrentIndex(i if i >= 0 else 0)
        return _OptionField(spec, box, lambda: box.currentData(), set_choice)

    def _text_field(self, spec: OptionSpec, tip: str) -> _OptionField:
        """A text box (several values separated with ;), with Browse… for a folder or file."""
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        le = QLineEdit()
        le.setAccessibleName(spec.label)
        ph = spec.hint
        if spec.repeatable:
            ph += "   (several: separate with ;)"
        le.setPlaceholderText(ph.strip())
        le.setToolTip(tip)
        le.textChanged.connect(self._changed)
        h.addWidget(le, 1)
        if spec.kind in ("dir", "file"):
            bb = QPushButton("Browse…")       # its own width: at a fixed 32 px the padding left one dot
            bb.setToolTip("Choose a folder" if spec.kind == "dir" else
                          "Choose files" if spec.repeatable else "Choose a file")
            bb.clicked.connect(lambda _=False, e=le, s=spec: self._browse_for(e, s))
            h.addWidget(bb)

        def get(e=le, s=spec):
            t = e.text().strip()
            if not t:
                return None
            if s.repeatable:
                return [x.strip() for x in t.split(";") if x.strip()]
            return t

        def set_(v, e=le):
            e.setText("; ".join(v) if isinstance(v, list) else ("" if v is None else str(v)))
        return _OptionField(spec, w, get, set_)

    # ---------------------------------------------------------------- choose
    def choose_field(self) -> _OptionField | None:
        spec = choose_spec(self.tool, self.command())
        if spec is None:
            return None
        return next((f for f in self._fields if spec["option"] in f.spec.flags), None)

    def open_choose(self):
        """Open the Choose... dialog (not blocking); its OK fills the tool's --only option."""
        spec = choose_spec(self.tool, self.command())
        field = self.choose_field()
        if spec is None or field is None:
            return None
        root = self.root.text().strip() or self.library
        if not root or not Path(root).exists():
            QMessageBox.warning(self, "Choose what to process", "Choose a folder that exists first: type it, or "
                                "press Browse… or Whole library.")
            return None
        from .choose_dialog import ChooseDialog
        _, cfg, _, _ = self.config_provider(self.tool)
        cur = field.get()
        dlg = ChooseDialog(self.tool, spec, root, cfg, cur if isinstance(cur, list) else ([cur] if cur else []), self)

        def apply():
            if dlg.chosen is not None:
                field.set(dlg.chosen)
                if self.guiding:
                    self.guide_page.set_only(dlg.chosen)
                self._changed()
        dlg.accepted.connect(apply)
        self.choose_dialog = dlg
        dlg.open()
        return dlg

    def _browse_for(self, le: QLineEdit, spec: OptionSpec) -> None:
        start = self.root.text().strip() or self.library
        if spec.kind == "dir":
            d = QFileDialog.getExistingDirectory(self, spec.label, start)
            if d:
                d = str(Path(d))
                le.setText(f"{le.text().strip()}; {d}" if spec.repeatable and le.text().strip() else d)
        elif spec.repeatable:              # a burst: several files at once, added to those already there
            fs, _ = QFileDialog.getOpenFileNames(self, spec.label, start)
            if fs:
                have = [x.strip() for x in le.text().split(";") if x.strip()]
                le.setText("; ".join(have + [str(Path(f)) for f in fs]))
        else:
            f, _ = QFileDialog.getOpenFileName(self, spec.label, start)
            if f:
                le.setText(str(Path(f)))

    def _browse_root(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Folder to process", self.root.text().strip() or self.library)
        if d:
            self.root.setText(str(Path(d)))

    # -- recent and favourite folders (#30)

    def _folders(self, key: str) -> list[str]:
        return [str(f) for f in (self.app_settings.get(key) or []) if isinstance(f, str)]

    def _fill_recent_menu(self) -> None:
        """Favourites first, then recent folders (those still there), then marking the folder in the box."""
        m = self.recent_menu
        m.clear()
        cur = self.root.text().strip()
        favs = recent.existing(self._folders(recent.FAVOURITE_FOLDERS))
        rec = [f for f in recent.existing(self._folders(recent.RECENT_FOLDERS)) if not recent.has(favs, f)]
        for title, folders, empty in (("Favourites", favs, "No favourite folders yet"),
                                      ("Recent", rec, "No recent folders yet")):
            m.addSection(title)
            if not folders:
                m.addAction(empty).setEnabled(False)
            for f in folders:
                a = m.addAction(self._menu_name(f))
                a.setToolTip(f)
                a.setData(f)
                a.triggered.connect(lambda _=False, f=f: self.root.setText(f))
        m.addSeparator()
        fav_now = recent.has(self._folders(recent.FAVOURITE_FOLDERS), cur)
        a = m.addAction("Remove this folder from favourites" if fav_now else "Add this folder to favourites")
        a.setEnabled(bool(cur) and Path(cur).is_dir())
        a.triggered.connect(lambda _=False: self.toggle_favourite(cur))
        a = m.addAction("Clear recent folders")
        a.setEnabled(bool(self._folders(recent.RECENT_FOLDERS)))
        a.triggered.connect(self._clear_recent)

    def _menu_name(self, folder: str) -> str:
        """A folder in the menu: its path under the photo library when it is in it, else the whole path."""
        try:
            rel = Path(folder).relative_to(self.library) if self.library else None
        except ValueError:
            rel = None
        if rel is not None:
            return "Photo library" if str(rel) == "." else str(rel)
        return folder

    def toggle_favourite(self, folder: str) -> bool:
        """Mark the folder a favourite, or take it off the favourites; True when it is one now."""
        favs = self._folders(recent.FAVOURITE_FOLDERS)
        now = not recent.has(favs, folder)
        favs = recent.remember(favs, folder, keep=0) if now else recent.forget(favs, folder)
        self.app_settings.set(recent.FAVOURITE_FOLDERS, favs)
        self.app_settings.save()
        return now

    def _clear_recent(self) -> None:
        self.app_settings.set(recent.RECENT_FOLDERS, [])
        self.app_settings.save()

    def _note_recent(self, folder: str) -> None:
        if folder:
            self.app_settings.set(recent.RECENT_FOLDERS,
                                  recent.remember(self._folders(recent.RECENT_FOLDERS), str(Path(folder))))

    def take_folder(self, folder: str) -> str:
        """A folder dropped onto the window becomes the folder to process, and the options come back into view
        if a run had folded them away (#27). "" when it was taken, else why not."""
        if self.tool is None:
            return "Pick a tool on the left first, then drop the folder again."
        if not self.form_box.isEnabled():
            why = self.form_box.toolTip().strip()
            return f"The folder can't be set now: {why}" if why else "The folder can't be set for this tool now."
        if self.folded:
            self.fold(False)
        self.root.setText(folder)
        return ""

    def _open_readme(self) -> None:
        if self.tool:
            self.readme_requested.emit(self.tool)       # read inside AstroProc (the help window)

    # ---------------------------------------------------------------- Guide me (#1543)
    def _build_guide(self, lay) -> None:
        self._guide_next = False                       # the next tool picked is the answer to What did you photograph?
        self.guide_page = p = GuidePage()
        p.hide()
        lay.addWidget(p)
        p.answered.connect(self._guide_answered)
        p.tool_wanted.connect(self._guide_tool)
        p.gear_requested.connect(self.gear_requested.emit)
        p.site_requested.connect(self.site_requested.emit)
        p.browse_btn.clicked.connect(self._browse_root)
        p.library_btn.clicked.connect(lambda: self.root.setText(self.library))
        p.add_btn.clicked.connect(self.add_photos_requested.emit)
        p.choose_btn.clicked.connect(lambda: self.open_choose())

    def start_guide(self, ask_what: bool = False) -> bool:
        """The questions, in place of the form. ask_what: with What did you photograph? first (the Guide me button)."""
        if not guide.has_guide(self.tool):
            return False
        st = self.app_settings.tool_state(self.tool.name)
        a = guide.start(self.tool, st.get("guide"), self.app_settings.get("guide_last"))
        if self.folded:
            self.fold(False)
        self.guiding = True
        self.all_radio.setChecked(True)                # the questions are about a whole run
        self.start_box.setCurrentIndex(0)
        field = self.choose_field()
        only = field.get() if field is not None else None
        _, cfg, _, _ = self.config_provider(self.tool)
        self.guide_page.set_tools(self.tools_provider())
        self.guide_page.open_for(self.tool, a, self.root.text().strip(), only if isinstance(only, list) else [], cfg, ask_what)
        self._show_guide()
        self._guide_answered()
        return True

    def end_guide(self, remember: bool = True) -> None:
        """Back to the form, which has the answers. remember: the questions don't come back by themselves for this tool."""
        if not self.guiding:
            return
        self.guiding = False
        self.guide_page.stop()
        if remember and self.tool is not None:
            st = self.app_settings.tool_state(self.tool.name)
            a = self.guide_page.answers
            st["guide"] = a.kept() if a.finish else {"left": True}
            if a.finish:
                self.app_settings.set("guide_last", a.kept())
            self.app_settings.save()
        self._show_guide()
        self._changed()

    def _show_guide(self) -> None:
        self.form_box.setVisible(not self.guiding and not self.folded)
        self.guide_page.setVisible(self.guiding and not self.folded)
        self.all_btn.setVisible(self.guiding)
        self.run_btn.setText("Start" if self.guiding else "Run now")
        self._apply_run_buttons()

    def _guide_tool(self, name: str) -> None:
        """What did you photograph? was answered: that tool's questions, if it isn't this one."""
        if self.tool is not None and name != self.tool.name:
            self._guide_next = True
            self.tool_wanted.emit(name)

    def _guide_answered(self) -> None:
        """An answer: into the form, and what follows from it onto the page."""
        if not self.guiding:
            return
        p, field = self.guide_page, self.choose_field()
        if self.root.text() != p.root.text():
            self.root.setText(p.root.text())
            if field is not None:
                field.set([])
        do = guide.sets(self.tool, p.answers)
        self.review_cb.setChecked(do["review"])
        left_out = next((f for f in self._fields if f.spec.flag == guide.NO_FINISH), None)
        if left_out is not None:
            left_out.set(do["no_finish"])
        self.app_settings.tool_state(self.tool.name)["guide"] = p.answers.kept() if p.answers.finish else None
        p.set_setup(self._guide_setup())
        self._apply_run_buttons()
        self._changed()

    def _guide_setup(self) -> str:
        """The gear and the site of the run, as found, for the questions' summary."""
        out = []
        for flag, box, names, word, href in (("--gear-setup", self.gear_box, self.gear_names, "Gear", "gear"),
                                             ("--site-name", self.site_box, self.site_names, "Site", "site")):
            if self.tool.supports("run", flag):
                has = bool(names)
                out.append(f"{word}: {html.escape(box.currentText()) if has else '<b>not set</b>'} "
                           f"(<a href='{href}'>{'change it' if has else 'set it up'} in the {word} tab</a>)")
        return "<br>".join(out)

    def _say_chosen(self) -> None:
        """The line above the form with what was chosen, as the form has it now."""
        a = guide.of_state(self.app_settings.tool_state(self.tool.name).get("guide"))
        if a.finish == guide.HERE and self._field_options().get(guide.NO_FINISH):
            a.finish = guide.ELSEWHERE
        a.check = self.review_cb.isChecked() and self.review_cb.isEnabled()
        words = guide.chosen(a) if self.command() == "run" else ""
        self.guide_lab.setText(f"{html.escape(words)} &nbsp;<a href='change'>Change…</a>" if words else "")
        self.guide_lab.setVisible(bool(words))

    # ---------------------------------------------------------------- job
    def build_job(self) -> Job | None:
        if not self.tool or not self.tool.ok:
            return None
        cmd = self.command()
        options = self._field_options()
        label, cfg, dirty, problems = self.config_provider(self.tool)
        ex = self.tool.extra(cmd)
        return Job(tool=self.tool.name, command=cmd, root=self.root.text().strip(),
                   title_of_command=(ex.get("title") or "") if ex else "",
                   start_stage=(self.start_box.currentText() or None) if cmd == "run" else None,
                   review=self.review_cb.isChecked() and self.review_cb.isEnabled() and cmd == "run",
                   overwrite=self.overwrite_cb.isChecked() and self.overwrite_cb.isEnabled(),
                   workers=self.workers.value() or None, options=options, extra=self.extra.text(),
                   gear_setup=self._choice_for(self.gear_box, cmd, "--gear-setup"),
                   site_name=self._choice_for(self.site_box, cmd, "--site-name"),
                   profile=label, config=cfg, ending=self._ending(cmd, options))

    def _ending(self, cmd: str, options: dict) -> str:
        kept = guide.of_state(self.app_settings.tool_state(self.tool.name).get("guide"))
        return guide.ending(kept.finish, self.tool, Job(tool=self.tool.name, command=cmd, options=options))

    def _field_options(self) -> dict:
        """The options filled in on the form ({flag: value}); empty fields left out."""
        options = {}
        for f in self._fields:
            v = f.get()
            if v not in (None, "", []):
                options[f.spec.flag] = v
        return options

    def _choice_for(self, box, cmd: str, flag: str) -> str:
        """The box's choice ("auto" when none) for an option the command takes; "" when it doesn't take it."""
        return (box.currentData() or "auto") if self.tool.supports(cmd, flag) else ""

    def _changed(self, *_):
        if self._restoring or not self.tool or not self.tool.ok:
            return
        job = self.build_job()
        if job is None:
            return
        if job.start_stage == (self.tool.stages[0] if self.tool.stages else None):
            job.start_stage = None
        self._say_chosen()
        if self.guiding:
            self.guide_page.set_folder(self.root.text())
            self.guide_page.set_time(self.time_provider(job) if job.root else "")
        try:
            argv = self.tool.argv(build_args(job, self.tool, "<settings.json>" if job.config else None))
            self.cmd.setText(quote_cmd(argv))
        except (RuntimeError, ValueError) as e:
            self.cmd.setText(str(e))

    def _request(self, now: bool) -> None:
        if not self.library_gate():
            return
        job = self.build_job()
        if job is None:
            return
        if job.start_stage == (self.tool.stages[0] if self.tool.stages else None):
            job.start_stage = None
        if not self._job_ready(job, f"Run {tool_title(self.tool)}", now):
            return
        self._remember()
        self._note_recent(job.root)
        if self.guiding:
            self.end_guide()
        self.app_settings.save()
        self.run_requested.emit(job, now)

    def _job_ready(self, job: Job, title: str, now: bool) -> bool:
        """Whether the job can go: its folder and required options are there, and the person agreed to any
        settings that can't be used and to an overwrite."""
        problem = self._folder_problem(job) or self._missing_problem(job, now)
        if problem:
            QMessageBox.warning(self, title, problem)
            return False
        return self._settings_ok(title) and self._overwrite_ok(job)

    def _folder_problem(self, job: Job) -> str | None:
        if not job.root and self.tool.root_required(job.command):
            return "Choose the folder to process first: press Browse…, or Whole library."
        if job.root and not Path(job.root).exists():
            return (f"The folder to process doesn't exist:\n{job.root}\n\nChoose another with "
                    "Browse…, or press Whole library.")
        return None

    def _missing_problem(self, job: Job, now: bool) -> str | None:
        # a file typed in Extra arguments, as the guide once said, still counts for a positional one
        missing = [f.spec.label for f in self._fields if f.spec.required and f.get() in (None, "", [])
                   and not (f.spec.positional and job.extra.strip())]
        if not missing:
            return None
        return (f"Fill in {', '.join(missing)} under Tool options, then press "
                f"{'Run now' if now else 'Add to queue'} again.")

    def _settings_ok(self, title: str) -> bool:
        _, _, _, problems = self.config_provider(self.tool)
        if not problems:
            return True
        r = QMessageBox.question(self, title, "Some settings can't be used:\n\n" + "\n".join(problems)
                                 + "\n\nRun anyway (those settings keep their previous value)? To fix them, press "
                                 "No and see the Settings tab.")
        return r == QMessageBox.StandardButton.Yes

    def _overwrite_ok(self, job: Job) -> bool:
        return not job.overwrite or QMessageBox.question(
            self, "Overwrite results",
            "Write into the newest existing results folder, replacing what's there?") == QMessageBox.StandardButton.Yes

    # ---------------------------------------------------------------- remember choices per tool
    def remember(self) -> None:
        self._remember()

    def _remember(self) -> None:
        if not self.tool or not self.tool.ok:
            return
        st = self.app_settings.tool_state(self.tool.name)
        st["root"] = self.root.text().strip()
        st["start"] = self.start_box.currentText()
        st["review"] = self.review_cb.isChecked()
        st["one_stage"] = self.one_radio.isChecked()
        st["other"] = self.other_radio.isChecked()
        st["other_cmd"] = self.other_box.currentData()
        st["stage"] = self.stage_box.currentText()
        st["workers"] = self.workers.value()
        st["gear_setup"] = self.gear_box.currentData() or "auto"
        st["site_name"] = self.site_box.currentData() or "auto"
        st["extra"] = self.extra.text()
        if self._fields:
            opts = st.setdefault("options", {})
            cmd = self._fields_cmd or self.command()
            opts[cmd] = {f.spec.flag: f.get() for f in self._fields if f.get() not in (None, "", [])}
            if cmd == self._fields_cmd:     # a value once set here on what is a setting now: kept until forgotten
                opts[cmd].update({flag: v for flag, (_label, v) in self._moved_lost.items()})

    def _restore(self) -> None:
        st = self.app_settings.tool_state(self.tool.name)
        self.root.setText(st.get("root") or self.library)
        i = self.start_box.findText(st.get("start", ""))
        self.start_box.setCurrentIndex(max(i, 0))
        self.review_cb.setChecked(st.get("review", True))
        j = self.stage_box.findText(st.get("stage", ""))
        self.stage_box.setCurrentIndex(max(j, 0))
        k = self.other_box.findData(st.get("other_cmd"))
        self.other_box.setCurrentIndex(max(k, 0))
        if st.get("other") and self.tool.extra_commands:
            self.other_radio.setChecked(True)
        else:
            (self.one_radio if st.get("one_stage") and self.tool.stage_commands else self.all_radio).setChecked(True)
        self.workers.setValue(int(st.get("workers") or 0))
        g = self.gear_box.findData(st.get("gear_setup") or "auto")
        self.gear_box.setCurrentIndex(max(g, 0))
        s = self.site_box.findData(st.get("site_name") or "auto")
        self.site_box.setCurrentIndex(max(s, 0))
        self.extra.setText(st.get("extra", ""))
        self.overwrite_cb.setChecked(False)


def _input_hint(tool: Tool) -> str:
    """What the tool looks for in the folder, from its info; "" when it doesn't say."""
    contains = ((tool.info or {}).get("input") or {}).get("contains", "")
    if contains.lower().startswith("nothing is read"):
        return contains[:1].upper() + contains[1:]       # astroplan: "Nothing is read: …", not "looks for: nothing"
    return f"{tool_title(tool)} looks for: {contains}" if contains else ""
