"""Results tab: browse _processed, thumbnails of the pictures, open review files."""
from __future__ import annotations

import html
import json
import os
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QDir, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QDialog, QFileSystemModel, QFrame, QHBoxLayout,
                               QInputDialog, QLabel, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton,
                               QSplitter, QStackedWidget, QTabBar, QTreeView, QVBoxLayout, QWidget)

from ..core import adjusting, diagnosis, framebrowser, gallery, gearinfo, linear, outputs, overtime, runs
from . import look
from .file_viewer import FileViewer, PictureView
from .file_list import FileList, OpenList
from .gallery_view import GalleryView
from .overflow_row import OverflowRow
from .thumbs import THUMB, ThumbJob, ThumbSignals
from .common import (MUTED, NIGHT_NOTE, STATUS_COLOUR, SURFACE, ElidedLabel, EmptyOverlay, FlowLayout, WrapLabel, copy_path,
                     copy_picture, muted, open_path, set_applies, show_in_folder)

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"}
OTHER_EXT = {".csv", ".json", ".txt", ".html", ".tif", ".tiff", ".fits", ".fit", ".mp4", ".gif", ".npz",
             ".npy", ".ser", ".md", ".log", ".xisf"}
EVERYTHING = "Everything"
THUMB_H = 150                 # a thumbnail's height: most pictures are wider than tall
MAX_IMAGES = 600
MAX_DEPTH = 4


NO_LIBRARY = ("No photo library chosen yet. Choose it in AstroProc settings… (File menu), or start a run in the "
              "Run tab: AstroProc asks for it. Results then show here.")
NO_LIBRARY_WHY = "Choose your photo library first (AstroProc settings…)."
NO_RESULTS = "No results yet. Pick a tool on the left and start a run in the Run tab: what it makes shows here."


class ImageViewer(QDialog):
    """A picture viewer window of its own (the stages' pictures use it): the file viewer's PictureView, so
    the wheel zooms, a drag pans and Left / Right step through `paths`."""

    def __init__(self, paths: list[str], index: int, parent=None):
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.resize(1200, 850)
        lay = QVBoxLayout(self)
        self.picture = PictureView(paths, index, self)
        lay.addWidget(self.picture)
        self.setWindowTitle(Path(self.picture.path).name)

    def picture_changed(self, view) -> None:
        self.setWindowTitle(Path(view.path).name)

    # the picture view's own, for the stages' window and the checks
    paths = property(lambda self: self.picture.paths)
    index = property(lambda self: self.picture.index)
    view = property(lambda self: self.picture.view)
    lab = property(lambda self: self.picture.lab)
    sheet = property(lambda self: self.picture.sheet)
    item = property(lambda self: self.picture.item)

    def step(self, d: int) -> None:
        self.picture.step(d)

    def fit(self) -> None:
        self.picture.fit()

    def _hover(self, at, global_pos) -> None:
        self.picture._hover(at, global_pos)


def _walk_results(d: Path, depth: int, max_depth: int, imgs: list, others: list, level: int = 0, room: int = 1) -> None:
    """Add a run folder's pictures (up to MAX_IMAGES) to imgs and its other files to others, going max_depth folders
    down; hidden and _tmp folders are skipped. Other files come from the top two levels, where the finished, linear and
    details folders are no level of their own; from any level in finished and linear, and one further down in details."""
    try:
        entries = sorted(os.scandir(d), key=lambda e: e.name.lower())
    except OSError:
        return
    subdirs = []
    for e in entries:
        if e.is_dir(follow_symlinks=False):
            if not e.name.startswith((".", "_tmp")):
                subdirs.append(Path(e.path))
            continue
        if e.name in runs.OWN_FILES and depth <= 1:       # your note and star are shown beside the summary
            continue
        ext = os.path.splitext(e.name)[1].lower()
        if ext in IMAGE_EXT and len(imgs) < MAX_IMAGES:
            imgs.append(e.path)
        elif ext in OTHER_EXT and level <= room:
            others.append(e.path)
    if depth < max_depth:
        for sd in subdirs:
            own = sd.name in outputs.NAMES
            _walk_results(sd, depth + 1, max_depth, imgs, others, level if own else level + 1,
                          room if not own else 2 if sd.name == outputs.DETAILS else MAX_DEPTH)


def _finished_first(p: str):
    """Sort key: pictures in a `finished` folder first, before the ones in its own folders (contacts, phases), then by path."""
    parts = Path(p).parts
    return ("finished" not in parts, parts[-2] != "finished", p.lower())


class ResultsPanel(QWidget):
    # Finish again with these… (#1249): {"tool", "root", "changes", "run"}; the window asks, then queues
    rerun_requested = Signal(object)
    adjust_requested = Signal(str)            # Adjust (#1265): the run's folder; the window opens it in the Finish tab

    def __init__(self, parent=None):
        super().__init__(parent)
        self.root: Path | None = None
        self.folder: Path | None = None
        self.tools_dir: Path | None = None      # set by the main window: where astrocore's history.py is
        self.tools: dict = {}                   # set by the main window: the tools found, by name
        self.viewer: FileViewer | None = None   # the file viewer (#81), made when a file is first opened
        self.writing = None                     # set by the main window: fn(path) -> is a run still writing it?
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(2, min(6, (os.cpu_count() or 4) // 2)))
        self.sig = ThumbSignals()
        self.sig.loaded.connect(self._thumb_loaded)
        self.gen = 0
        self._items: dict[str, QListWidgetItem] = {}

        lay = QVBoxLayout(self)
        # Night mode (#1253) shows every picture in red: say so, so no one judges a picture by it
        self.night_lab = muted(NIGHT_NOTE)
        self.night_lab.hide()
        lay.addWidget(self.night_lab)
        top = FlowLayout()
        self.path_lab = ElidedLabel(min_width=80, hint_cap=640)
        top.addWidget(self.path_lab, 1)
        self.sub_cb = QCheckBox("Include sub-folders")
        self.sub_cb.setChecked(True)
        self.sub_cb.toggled.connect(lambda: self.show_folder(self.folder))
        top.addWidget(self.sub_cb)
        self.folder_btns = []
        for text, fn, tip in (("Refresh", lambda: self.refresh(), "Look at the folder again"),
                              ("Open folder", lambda: self.folder and open_path(self.folder, self),
                               "Open the folder shown in your file manager"),
                              ("Copy path", lambda: self.copy_path(),
                               "Copy the folder shown's full path, to paste into a bug report, a file manager or "
                               "another program")):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            top.addWidget(b)
            self.folder_btns.append(b)
        self.history_btn = QPushButton("Optics history")
        self.history_btn.setToolTip("Star size, elongation, sky and the Moon per gear setup across nights, with a "
                                    f"flag when a setup drifts ({os.path.join('_processed', '_calibration', 'optics_history.csv')})")
        self.history_btn.clicked.connect(self.show_history)
        top.addWidget(self.history_btn)
        # Gallery (one tile per session, #80) or Folders (the folder tree and a run's pictures and files)
        self.view_btns = {}
        group = QButtonGroup(self)
        for name, tip in (("Gallery", "One tile per target and night, with its cover picture"),
                          ("Folders", "The _processed folder, a run's summary, pictures and files")):
            b = QPushButton(name)
            b.setCheckable(True)
            b.setToolTip(tip)
            group.addButton(b)
            b.clicked.connect(lambda _c=False, n=name: self.set_view(n))
            top.addWidget(b)
            self.view_btns[name] = b
        lay.addLayout(top)

        self.settings = None                    # AstroProc's settings (the main window's): the view, your covers
        self.pages = QStackedWidget()
        self.gallery = GalleryView()
        self.gallery.run_opened.connect(self.open_run)
        self.gallery.cover_reset.connect(self.reset_cover)
        self.gallery.compare_requested.connect(self.compare_from_gallery)
        self.pages.addWidget(self.gallery)
        split = QSplitter(Qt.Orientation.Horizontal)
        self.model = QFileSystemModel(self)
        self.model.setFilter(QDir.Filter.AllDirs | QDir.Filter.NoDotAndDotDot)
        self.tree = QTreeView()
        self.tree.setAccessibleName("Folders of results")
        self.tree.setModel(self.model)
        for c in (1, 2, 3):
            self.tree.hideColumn(c)
        self.tree.setHeaderHidden(True)
        self.tree.clicked.connect(lambda idx: self.show_folder(Path(self.model.filePath(idx))))
        self.tree.activated.connect(lambda idx: self.show_folder(Path(self.model.filePath(idx))))
        left = QSplitter(Qt.Orientation.Vertical)
        latest = QWidget()
        ll = QVBoxLayout(latest)
        ll.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        self.latest_lab = QLabel("<b>Latest runs</b>")
        head.addWidget(self.latest_lab, 1)
        # the runs you starred as keepers, however old (#220)
        self.starred_cb = QCheckBox("Starred only")
        self.starred_cb.setToolTip("List only the runs you starred, from every night and every tool. Star a run "
                                   "with Star run above its pictures.")
        self.starred_cb.toggled.connect(lambda _on: self.refresh_latest())
        head.addWidget(self.starred_cb)
        ll.addLayout(head)
        self.latest = QListWidget()
        self.latest.setAccessibleName("Latest runs")
        self.latest.setWordWrap(True)            # two short lines each, not one that scrolls sideways
        self.latest.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.latest.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.latest.setToolTip("The newest runs of every tool, newest first. Click one to see what it produced.")
        self.latest.itemClicked.connect(self._latest_clicked)
        ll.addWidget(self.latest, 1)
        left.addWidget(latest)
        left.addWidget(self.tree)
        left.setSizes([230, 520])
        split.addWidget(left)

        right = QSplitter(Qt.Orientation.Vertical)
        top_right = QWidget()
        trl = QVBoxLayout(top_right)
        trl.setContentsMargins(0, 0, 0, 0)
        # what this run produced: counts, size, when (core/runs.py)
        self.sum_lab = WrapLabel()
        self.sum_lab.setTextFormat(Qt.TextFormat.RichText)
        self.sum_lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.sum_lab.setStyleSheet(f"QLabel {{ border: 1px solid {SURFACE['border']}; border-radius: 4px; padding: 4px 8px; }}")
        self.sum_lab.hide()
        trl.addWidget(self.sum_lab)
        # your note on the run (note.txt in its folder, #219)
        self.note_box = QFrame()
        self.note_box.setObjectName("notebox")
        self.note_box.setStyleSheet(f"QFrame#notebox {{ border: 1px solid {SURFACE['border']}; border-radius: 4px; }}")
        nbl = QHBoxLayout(self.note_box)
        nbl.setContentsMargins(8, 4, 8, 4)
        self.note_lab = WrapLabel()
        self.note_lab.setTextFormat(Qt.TextFormat.RichText)
        self.note_lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        nbl.addWidget(self.note_lab, 1)
        self.note_btn = QPushButton("Add note…")
        self.note_btn.setToolTip("A note of your own on this run, such as what you changed or how it came out "
                                 f"(kept in {runs.NOTE_FILE} in the run's folder)")
        self.note_btn.clicked.connect(self.edit_note)
        self.star_btn = QPushButton("Star run")
        self.star_btn.setCheckable(True)
        self.star_btn.setToolTip("Star this run as a keeper, so Starred only in Latest runs finds it later (kept "
                                 f"in {runs.STAR_FILE} in the run's folder)")
        ic = look.icon("star")
        if ic is not None:
            self.star_btn.setIcon(ic)
        self.star_btn.toggled.connect(self.set_star)
        self.compare_btn = QPushButton("Compare…")
        self.compare_btn.setToolTip("This run beside another run of the same target: their pictures with a "
                                    "before/after slider, and the settings that differ (#213)")
        self.compare_btn.clicked.connect(lambda: self.compare_settings())
        self.frames_btn = QPushButton("Frames…")
        self.frames_btn.setToolTip("Step through the run's light frames with their grades and why a frame was "
                                   "rejected, and accept or reject one by hand (kept in the run's manifest.csv)")
        self.frames_btn.clicked.connect(lambda: self.open_frames())
        self.overtime_btn = QPushButton("Over time…")
        self.overtime_btn.setToolTip("This target's results from every night, side by side in date order")
        self.overtime_btn.clicked.connect(lambda: self.open_over_time())
        self.stages_btn = QPushButton("Stages…")
        self.stages_btn.setToolTip("The run stage by stage: the picture after each stage, in order, with what the "
                                   "stage did, and each stage's before and after side by side")
        self.stages_btn.clicked.connect(lambda: self.open_stages())
        self.adjust_btn = QPushButton("Adjust")
        self.adjust_btn.setToolTip("Change the look of this run's finished pictures with sliders, and see it at once. "
                                   "The pictures you have stay as they are.")
        self.adjust_btn.clicked.connect(lambda: self.request_adjust())
        self.linear_dialog = None              # the newest Finish it yourself… dialog
        self.linear_btn = QPushButton("Finish it yourself…")
        self.linear_btn.setToolTip("Where this run's linear pictures are, for Siril, PixInsight, GIMP and the like, and what has been done to "
                                   "each already")
        self.linear_btn.clicked.connect(lambda: self.open_linear())
        # what you can do with the run, the most used first: in a narrow window the last ones go into More (#1754)
        self.run_row = OverflowRow(self.adjust_btn, self.linear_btn, self.compare_btn, self.star_btn, self.note_btn, self.frames_btn,
                                   self.stages_btn, self.overtime_btn)
        self.run_row.hide()
        trl.addWidget(self.run_row)
        self.note_box.hide()
        self._note_run: Path | None = None
        trl.addWidget(self.note_box)
        # the gear the run used (gear.json, or "gear" in session.json), when the folder has a record
        self.gear_box = QFrame()
        self.gear_box.setObjectName("gearbox")
        self.gear_box.setStyleSheet(f"QFrame#gearbox {{ border: 1px solid {SURFACE['border']}; border-radius: 4px; }}")
        gbl = QHBoxLayout(self.gear_box)
        gbl.setContentsMargins(8, 4, 8, 4)
        self.gear_lab = WrapLabel()
        self.gear_lab.setTextFormat(Qt.TextFormat.RichText)
        self.gear_lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        gbl.addWidget(self.gear_lab, 1)
        gbtn = QVBoxLayout()
        self.gear_open = QPushButton("Open record")
        self.gear_open.setToolTip("Open the file the gear details come from")
        self.gear_open.clicked.connect(lambda: self._gear and open_path(self._gear.source, self))
        self.gear_csv = QPushButton("Focal lengths")
        self.gear_csv.setToolTip("The focal length measured in each frame (CSV)")
        self.gear_csv.clicked.connect(lambda: self._gear and self._gear.focal_csv
                                      and open_path(self._gear.focal_csv, self))
        gbtn.addWidget(self.gear_open)
        gbtn.addWidget(self.gear_csv)
        gbtn.addStretch(1)
        gbl.addLayout(gbtn)
        self.gear_box.hide()
        self._gear = None
        trl.addWidget(self.gear_box)
        # why the picture looks like this (#1249): the findings of the run's diagnosis.json files
        self.diag_box = QFrame()
        self.diag_box.setObjectName("diagbox")
        self.diag_box.setStyleSheet(f"QFrame#diagbox {{ border: 1px solid {SURFACE['border']}; border-radius: 4px; }}")
        dbl = QHBoxLayout(self.diag_box)
        dbl.setContentsMargins(8, 4, 8, 4)
        self.diag_lab = WrapLabel()
        self.diag_lab.setTextFormat(Qt.TextFormat.RichText)
        self.diag_lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        dbl.addWidget(self.diag_lab, 1)
        dbtn = QVBoxLayout()
        self.diag_rerun = QPushButton("Finish again with these…")
        self.diag_rerun.setToolTip("A run from the finish stage with the settings the picture check names, on top of "
                                   "the Run tab's settings for this tool. It shows them and asks before it goes in "
                                   "the Queue.")
        self.diag_rerun.clicked.connect(self.request_rerun)
        self.diag_open = QPushButton("Open report")
        self.diag_open.setToolTip("The picture check's report, diagnosis.md")
        self.diag_open.clicked.connect(lambda: self._diag and open_path(self._diag[0].path.with_suffix(".md"), self))
        dbtn.addWidget(self.diag_rerun)
        dbtn.addWidget(self.diag_open)
        dbtn.addStretch(1)
        dbl.addLayout(dbtn)
        self.diag_box.hide()
        self._diag: list = []
        self._diag_run: Path | None = None
        trl.addWidget(self.diag_box)
        # a run's files in their three groups (#1757): one at a time, or everything
        self.group_row = QWidget()
        grl = QHBoxLayout(self.group_row)
        grl.setContentsMargins(0, 0, 0, 0)
        self.groups = QTabBar()
        self.groups.setAccessibleName("Which of the run's files to show")
        self.groups.setDocumentMode(True)
        self.groups.setExpanding(False)
        self.groups.setDrawBase(False)
        self.groups.currentChanged.connect(self._group_chosen)
        grl.addWidget(self.groups)
        self.group_lab = ElidedLabel(min_width=60)
        self.group_lab.setStyleSheet(f"color: {MUTED};")
        grl.addWidget(self.group_lab, 1)
        self.group_row.hide()
        self._group = outputs.FINISHED          # the one you last chose, shown for the next run too when it has any
        self._found: tuple[list[str], list[str], str | None] = ([], [], None)
        self._grouped: dict[str, list[str]] = {}
        trl.addWidget(self.group_row)
        self.images = OpenList()
        self.images.setAccessibleName("Pictures")
        self.images.setViewMode(QListWidget.ViewMode.IconMode)
        self.images.setIconSize(QSize(THUMB, THUMB_H))
        self.images.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.images.setMovement(QListWidget.Movement.Static)
        self.images.setWordWrap(True)
        self.images.setUniformItemSizes(True)
        self.images.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.images.opened.connect(self._open_image)
        trl.addWidget(self.images, 1)
        right.addWidget(top_right)
        self.file_list = FileList()
        self.file_list.open_requested.connect(lambda p: self.open_file(p))
        self.files = self.file_list.list
        right.addWidget(self.file_list)
        right.setSizes([600, 180])
        split.addWidget(right)
        split.setSizes([280, 900])
        self.pages.addWidget(split)
        self.folders_page = split
        lay.addWidget(self.pages, 1)
        self.images.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.images.customContextMenuRequested.connect(self._picture_menu_at)
        self.set_view("Folders")
        # before the first run: say so in the middle, and leave the folder tree out (it would show only "/")
        self.images_empty = EmptyOverlay(self.images)
        self.latest_empty = EmptyOverlay(self.latest)
        self.files_empty = EmptyOverlay(self.files)
        self.note = muted()
        lay.addWidget(self.note)
        self.set_no_library()

    def set_night(self, on: bool) -> None:
        self.night_lab.setVisible(bool(on))

    def _clear_shown(self) -> None:
        """Forget the run on show: its thumbnails (and those still being made), files, summary, gear and note.
        Changing the library left the old run's pictures under the new library's "No results yet" (#460)."""
        self.folder = None
        self.gen += 1
        self.pool.clear()
        self._items = {}
        self._paths = []
        self.path_lab.setText("")
        self.latest.clear()
        self.images.clear()
        self.file_list.clear()
        self._found, self._grouped = ([], [], None), {}
        self.group_row.hide()
        self.sum_lab.hide()
        self.gear_box.hide()
        self.diag_box.hide()
        self._diag = []
        self.note_box.hide()
        self.run_row.hide()
        self._note_run = None
        self.tree.hide()
        self.note.setText("")

    def set_no_library(self) -> None:
        """No photo library chosen (the first start): say so, and grey what needs one. The folder tree showed the
        disk's root ("/") and the buttons did nothing."""
        self._clear_shown()
        self.root = None
        self.images_empty.set_text(NO_LIBRARY)
        self.latest_empty.set_text("Each tool's newest runs appear here.")
        self.files_empty.set_text("")
        self.gallery.set_root(None, None, {})
        for b in (*self.folder_btns, self.history_btn, self.sub_cb):
            set_applies(b, False, NO_LIBRARY_WHY)

    def copy_path(self) -> str:
        """Copy the folder shown's full path to the clipboard (#85) and say so in the status line; returns it
        ("" when no folder is shown)."""
        if not self.folder:
            return ""
        return copy_path(self.folder, self)

    def show_history(self):
        """The optics history dialog for this library (astrocore.history's CSV); returns it."""
        from .history_dialog import HistoryDialog
        if self.root is None or self.tools_dir is None:
            return None
        dlg = HistoryDialog(self.tools_dir, self.root, self)
        dlg.show()
        return dlg

    def shutdown(self) -> None:
        """Drop queued thumbnail jobs and let the running ones finish, before the window goes away."""
        self.gen += 1
        self.pool.clear()
        self.pool.waitForDone(3000)
        self.gallery.shutdown()

    # ---------------------------------------------------------------- folders
    def set_root(self, processed: Path) -> None:
        if self.root is not None and Path(self.root) != Path(processed):
            self._clear_shown()             # another library: nothing of the old one stays on show (#460)
        self.root = processed
        for b in (*self.folder_btns, self.history_btn, self.sub_cb):
            set_applies(b, True)
        if not processed.exists():
            self._clear_shown()
            self.path_lab.setText(f"No results yet: {processed} appears after the first run.")
            self.images_empty.set_text(NO_RESULTS)
            self.files_empty.set_text("")
            self.latest_empty.set_text("No runs yet: each tool's newest runs appear here.")
            self.refresh_gallery()
            return
        self.tree.show()
        self.images_empty.set_text("")
        self.model.setRootPath(str(processed))
        self.tree.setRootIndex(self.model.index(str(processed)))
        self.refresh_latest()
        self.refresh_gallery()
        if self.folder is None or not str(self.folder).startswith(str(processed)):
            self.show_folder(processed)

    def refresh(self) -> None:
        """Refresh: the folder on show again, or the library's _processed when there was none (it may exist now)."""
        if self.root is not None and (self.folder is None or not Path(self.root).exists()):
            self.set_root(self.root)
        else:
            self.show_folder(self.folder)
            self.refresh_gallery()

    # ---------------------------------------------------------------- the gallery (#80)
    def _setting(self, key, default=None):
        return self.settings.get(key, default) if self.settings is not None else default

    def _save_setting(self, key, value) -> None:
        if self.settings is not None:
            self.settings.set(key, value)
            self.settings.save()

    def covers(self) -> dict:
        """Your cover choices (AstroProc's settings): {session: picture}, relative to _processed and the library."""
        c = self._setting(gallery.COVERS_KEY, {})
        return dict(c) if isinstance(c, dict) else {}

    def library(self) -> Path | None:
        return Path(self.root).parent if self.root is not None else None

    def refresh_gallery(self) -> None:
        self.gallery.set_root(self.root, self.library(), self.covers())

    def set_view(self, name: str) -> None:
        """Gallery or Folders, remembered for the next start."""
        name = name if name in self.view_btns else "Folders"
        self.view_btns[name].setChecked(True)
        self.pages.setCurrentWidget(self.gallery if name == "Gallery" else self.folders_page)
        if self._setting("results_view") != name and self.settings is not None:
            self._save_setting("results_view", name)

    def view(self) -> str:
        return "Gallery" if self.pages.currentWidget() is self.gallery else "Folders"

    def restore_view(self) -> None:
        """The view chosen last time (the main window calls this once it has given the settings)."""
        self.set_view(self._setting("results_view", "Folders"))

    def compare_from_gallery(self, folder: str):
        """A tile's Compare with another run…: its newest run in Folders, then the comparison."""
        self.open_run(folder)
        return self.compare_settings()

    def open_run(self, folder: str) -> None:
        """A tile opened: its run in the Folders view."""
        self.set_view("Folders")
        self.select_folder(folder)

    def session_shown(self) -> gallery.Session | None:
        return gallery.session_of(self.gallery.sessions, self.folder) if self.folder else None

    def use_as_cover(self, picture: str) -> bool:
        """Make `picture` the cover of the session of the run on show. True when it was kept."""
        s = self.session_shown()
        lib = self.library()
        if s is None or lib is None:
            return False
        try:
            covers = gallery.choose_cover(self.covers(), s, Path(picture), lib)
        except ValueError:
            return False
        self._save_setting(gallery.COVERS_KEY, covers)
        self.refresh_gallery()
        return True

    def reset_cover(self, key: str) -> None:
        """The session back to the automatic cover."""
        s = self.gallery.session(key)
        if s is not None:
            self._save_setting(gallery.COVERS_KEY, gallery.reset_cover(self.covers(), s))
            self.refresh_gallery()

    def picture_menu(self, item: QListWidgetItem) -> QMenu | None:
        """A picture's menu in the Folders view: Copy picture, Copy path and Show in folder (#221); for a session's
        picture, Use as cover and Reset to automatic cover."""
        if item is None:
            return None
        m = QMenu(self)
        pic = item.data(Qt.ItemDataRole.UserRole)
        for text, fn in (("Copy picture", lambda _c=False, p=pic: copy_picture(p, self)),
                         ("Copy path", lambda _c=False, p=pic: copy_path(p, self)),
                         ("Show in folder", lambda _c=False, p=pic: show_in_folder(p, self))):
            m.addAction(text).triggered.connect(fn)
        from ..core.postexport import can_export
        if can_export(pic):
            from .export_dialog import open_export
            ex = m.addAction("Export for posting…")
            ex.setToolTip("A JPEG sized for sharing, and a caption written from the run (#1230)")
            ex.triggered.connect(lambda _c=False, p=pic: open_export(p, self))
        s = self.session_shown()
        if s is None:
            return m
        m.addSeparator()
        a = m.addAction("Use as cover")
        a.setToolTip("Show this picture on the session's tile in the gallery (kept in AstroProc's settings)")
        a.triggered.connect(lambda _c=False, p=pic: self.use_as_cover(p))
        if gallery.chosen_cover(s, self.library(), self.covers()) is not None:
            r = m.addAction("Reset to automatic cover")
            r.triggered.connect(lambda _c=False, k=s.key: self.reset_cover(k))
        return m

    def _picture_menu_at(self, pos) -> None:
        m = self.picture_menu(self.images.itemAt(pos))
        if m is not None:
            m.exec(self.images.viewport().mapToGlobal(pos))

    def select_folder(self, folder: str | Path) -> None:
        p = Path(folder)
        if self.root and not self.model.rootPath():
            self.set_root(self.root)
        idx = self.model.index(str(p))
        if idx.isValid():
            self.tree.setCurrentIndex(idx)
            self.tree.scrollTo(idx)
            parent = idx.parent()
            for _ in range(64):
                if not parent.isValid():
                    break
                self.tree.expand(parent)
                parent = parent.parent()
        self.show_folder(p)

    def show_folder(self, folder: Path | None) -> None:
        if folder is None:
            return
        self.folder = folder
        self.path_lab.setText(str(folder))
        self._show_summary(folder)
        self._show_note(folder)
        self._show_gear(folder)
        self._show_diagnosis(folder)
        imgs, others = self._scan(folder)
        self._found = imgs, others, self._cover_first(folder, imgs)
        self._grouped = outputs.grouped(imgs + others, folder, self.tools_dir)
        self._fill_groups()
        self._show_files()

    def _fill_groups(self) -> None:
        """A tab for each group that the folder has files of, and one for everything; no tabs when there is nothing to tell apart."""
        self.groups.blockSignals(True)
        while self.groups.count():
            self.groups.removeTab(0)
        if self._grouped:
            for g in outputs.GROUPS:
                if g.name in self._grouped:
                    i = self.groups.addTab(f"{g.title} ({len(self._grouped[g.name])})")
                    self.groups.setTabData(i, g.name)
                    self.groups.setTabToolTip(i, g.about)
            i = self.groups.addTab(f"{EVERYTHING} ({sum(map(len, self._grouped.values()))})")
            self.groups.setTabData(i, "")
            self.groups.setTabToolTip(i, "All of the run's files together")
            self.groups.setCurrentIndex(next((i for i in range(self.groups.count()) if self.groups.tabData(i) == self._group), 0))
        self.groups.blockSignals(False)
        self.group_row.setVisible(bool(self._grouped))

    def _group_chosen(self, index: int) -> None:
        if index >= 0:
            self._group = self.groups.tabData(index)
            self._show_files()

    def group_shown(self) -> str:
        """The group on show, "" for everything."""
        return (self.groups.tabData(self.groups.currentIndex()) or "") if self._grouped else ""

    def _show_files(self) -> None:
        """The pictures and the other files of the group chosen."""
        folder, group = self.folder, self.group_shown()
        self.gen += 1
        self.pool.clear()           # thumbnails still queued for the previous folder are not wanted
        self.images.clear()
        self._items = {}
        imgs, others, cover = self._found
        if group:
            mine = set(self._grouped[group])
            imgs, others = [p for p in imgs if p in mine], [p for p in others if p in mine]
        self.group_lab.setText(next((g.about for g in outputs.GROUPS if g.name == group), ""))
        self._paths = imgs
        self._add_pictures(imgs, cover)
        self.file_list.set_files(others, folder)
        self._show_counts(folder, imgs, others)

    def _cover_first(self, folder: Path, imgs: list[str]) -> str | None:
        """Move the tool's cover picture for the run to the front of imgs (#212); its normalised path, or
        None when it isn't among the pictures shown (a subfolder outside it, say)."""
        cover = runs.cover_of(folder, self.root)
        if not cover:
            return None
        cover = os.path.normcase(os.path.abspath(cover))
        at = [i for i, p in enumerate(imgs) if os.path.normcase(os.path.abspath(p)) == cover]
        if not at:
            return None
        imgs.insert(0, imgs.pop(at[0]))
        return cover

    def _add_pictures(self, imgs: list[str], cover: str | None) -> None:
        """One thumbnail per picture, with what it is, its file name, and which part of the folder it is from (the
        optics, or the run when there are several); the whole path is in the tooltip."""
        parts = {p: self._part_text(outputs.parts_of(p, self.folder)) for p in imgs}
        lines = 4 if any(", run " in t for t in parts.values()) else 3              # what it is, its name, which part
        cell = QSize(THUMB + 20, THUMB_H + 12 + lines * self.images.fontMetrics().lineSpacing())
        self.images.setGridSize(QSize(cell.width() + 4, cell.height() + 4))
        for p in imgs:
            is_cover = cover is not None and os.path.normcase(os.path.abspath(p)) == cover
            base = os.path.basename(p)
            said = [x for x in (outputs.title(p), base, parts[p]) if x]
            if is_cover:
                said[0] += " (cover)"
            it = QListWidgetItem("\n".join(said))
            it.setData(Qt.ItemDataRole.UserRole, p)
            it.setToolTip(f"The run's cover: the picture the tool chose to show what it made.\n{p}" if is_cover else p)
            it.setSizeHint(cell)
            self.images.addItem(it)
            self._items[p] = it
            self.pool.start(ThumbJob(p, self.gen, self.sig))

    @staticmethod
    def _part_text(parts: list[str]) -> str:
        """Which part of the folder shown a picture is from, for its caption: a run's folder is when it was made."""
        out: list[str] = []
        for name in parts:
            run = runs.parse_run(Path(name))
            if run is not None and out and out[-1] == run.base:
                out.pop()                       # a run named after the night's folder that it is in
            out.append(f"{run.base}, run {run.when:%Y-%m-%d %H:%M}" if run else name)
        return " / ".join(out)

    def _show_counts(self, folder: Path, imgs: list[str], others: list[str]) -> None:
        """The empty-list messages and the count line under the pictures."""
        self.files_empty.set_text("" if others else "No other files in this folder.")
        if imgs:
            self.images_empty.set_text("")
        elif self.root is not None and Path(folder) == Path(self.root):
            self.images_empty.set_text(NO_RESULTS)          # _processed is there, but nothing in it yet
        else:
            self.images_empty.set_text("No pictures in this folder. Pick a run on the left, or one of its "
                                       "folders above.")
        more = f" (first {MAX_IMAGES} shown)" if len(imgs) >= MAX_IMAGES else ""
        n, k = len(imgs), len(others)
        self.note.setText(f"{n} picture{'s' if n != 1 else ''}{more}, {k} other file{'s' if k != 1 else ''}. "
                          f"Double-click a picture or a file to open it.")

    def refresh_latest(self) -> None:
        """The newest runs of every tool (the list at the top left)."""
        self.latest.clear()
        if not self.root:
            return
        only = self.starred_cb.isChecked()
        self.latest_lab.setText("<b>Starred runs</b>" if only else "<b>Latest runs</b>")
        found = runs.starred_runs(self.root) if only else runs.find_runs(self.root)
        star = look.icon("star")
        sample = runs.sample_of(self.root)
        for r in found:
            starred = only or runs.is_starred(r.path)
            it = QListWidgetItem(("★ " if starred and star is None else "") + r.short_label
                                 + (f" · {sample.mark}" if sample else ""))
            if starred and star is not None:
                it.setIcon(star)
            it.setData(Qt.ItemDataRole.UserRole, str(r.path))
            note = runs.read_note(r.path)
            it.setToolTip(str(r.path) + (f"\n\n{sample.note}" if sample else "") + ("\n\nStarred" if starred else "") + (f"\n\nYour note: {note}" if note else ""))
            self.latest.addItem(it)
        if found:
            self.latest_empty.set_text("")
        elif only:
            self.latest_empty.set_text("No starred runs yet: show a run and press Star run above its pictures.")
        else:
            self.latest_empty.set_text("No runs yet: each tool's newest runs appear here.")

    def _latest_clicked(self, item: QListWidgetItem) -> None:
        p = item.data(Qt.ItemDataRole.UserRole)
        if p:
            self.select_folder(p)

    def _show_summary(self, folder: Path) -> None:
        """What the run in this folder (or the folder itself) produced."""
        try:
            s = runs.summarize(folder, self.root)
        except Exception:   # noqa: BLE001 - an odd folder must never break browsing
            self.sum_lab.hide()
            return
        if not (s.pictures or s.files):
            self.sum_lab.setText("<b>Nothing produced here yet</b> (no pictures or files in this folder).")
            self.sum_lab.show()
            return
        lines = [html.escape(t, quote=False) for t in runs.summary_lines(s)]
        if s.gear_warnings:
            n = s.gear_warnings
            lines.append(f"<span style='color:{STATUS_COLOUR['paused']}'>{n} gear warning{'s' if n != 1 else ''} (see below)</span>")
        if s.run is not None:
            head = "This run produced"
        elif self.root is not None and Path(folder) == Path(self.root):
            head = "All the results so far"          # the whole _processed folder, not one run
        else:
            head = f"In {html.escape(Path(folder).name)}, all its runs together"
        self.sum_lab.setText(f"<b>{head}</b><br>" + "<br>".join(lines))
        self.sum_lab.show()

    def _show_note(self, folder: Path) -> None:
        """What you can do with the run this folder is (or is in), and your note on it when there is one; both hidden outside a run."""
        run = runs.run_of(Path(folder), self.root)
        self._note_run = run.path if run else None
        self.run_row.setVisible(run is not None)
        if run is None:
            self.note_box.hide()
            return
        why = adjusting.why_not(run.path, self.tools)
        set_applies(self.adjust_btn, not why, why)
        why = linear.why_none(run.path, self.tools)
        set_applies(self.linear_btn, not why, why)
        self.run_row.offer(self.frames_btn, framebrowser.has_frames(run.path))
        self.run_row.offer(self.stages_btn, bool(runs.stages_of(run.path)))
        self.run_row.offer(self.overtime_btn, bool(run.obj) and len(overtime.nights_of(self.root, run.obj)) > 1)
        self.star_btn.blockSignals(True)
        self.star_btn.setChecked(runs.is_starred(run.path))
        self.star_btn.setText("Starred" if self.star_btn.isChecked() else "Star run")
        self.star_btn.blockSignals(False)
        text = runs.read_note(run.path)
        if text:
            self.note_lab.setText("<b>Your note</b><br>" + html.escape(text, quote=False).replace("\n", "<br>"))
            self.note_btn.setText("Edit note…")
        else:
            self.note_lab.setText("")
            self.note_btn.setText("Add note…")
        self.note_box.setVisible(bool(text))
        self.run_row.arrange()

    def set_star(self, on: bool) -> bool:
        """Star the run shown, or take its star off (#220). True when that was saved."""
        if self._note_run is None:
            return False
        try:
            runs.set_starred(self._note_run, on)
        except OSError as e:
            QMessageBox.warning(self, "Star run", f"Couldn't change the star on {self._note_run}:\n{e}\n\n"
                                "Check that you can write to the results folder, then try again.")
            ok = False
        else:
            ok = True
        self._show_note(self.folder or self._note_run)
        self.refresh_latest()
        return ok

    def edit_note(self) -> bool:
        """Add or edit the note on the run shown (an empty note removes it). True when it was saved."""
        if self._note_run is None:
            return False
        run = runs.parse_run(self._note_run, self.root)
        old = runs.read_note(self._note_run)
        text, ok = QInputDialog.getMultiLineText(
            self, "Note on this run", f"Your note on {run.label if run else self._note_run.name}. It is kept in "
                                      f"{runs.NOTE_FILE} in the run's folder; leave it empty to remove it.", old)
        if not ok or text.strip() == old:
            return False
        try:
            runs.write_note(self._note_run, text)
        except OSError as e:
            QMessageBox.warning(self, "Note on this run", f"Couldn't save the note in {self._note_run}:\n{e}\n\n"
                                "Check that you can write to the results folder, then try again.")
            return False
        self._show_note(self.folder or self._note_run)
        self.refresh_latest()
        return True

    def open_frames(self):
        """The frame browser for the run shown (#202); returns the dialog, or None when the run has no frames."""
        from .frames_dialog import FramesDialog
        m = framebrowser.manifest_of(self._note_run) if self._note_run is not None else None
        if m is None:
            return None
        dlg = FramesDialog(m, self)
        dlg.changed.connect(lambda _m: self._show_summary(self.folder) if self.folder else None)
        dlg.show()
        return dlg

    def request_adjust(self) -> str:
        """Adjust: the window opens the run shown in the Finish tab (#1265); "" when its pictures can't be adjusted."""
        if self._note_run is None or adjusting.why_not(self._note_run, self.tools):
            return ""
        self.adjust_requested.emit(str(self._note_run))
        return str(self._note_run)

    def open_linear(self, folders: list | None = None):
        """Finish it yourself…: the linear pictures of the run shown, or of these runs (#1539); returns the dialog, or None when there
        are none."""
        from .linear_dialog import LinearDialog
        found = [r for f in (folders or [self._note_run]) if f is not None and (r := runs.run_of(Path(f), self.root)) is not None]
        pics = [replace(p, where=" / ".join(w for w in (r.obj, p.where) if w)) if len(found) > 1 else p
                for r in found for p in linear.pictures(r.path, self.tools)]
        if not pics:
            return None
        dlg = self.linear_dialog = LinearDialog(found[0].short_label if len(found) == 1 else f"{len(found)} results", pics, self)
        dlg.show()
        return dlg

    def open_stages(self):
        """The run shown, stage by stage (#239); returns the dialog, or None when the run has no stage gallery."""
        from .stages_dialog import StagesDialog
        if self._note_run is None or not runs.stages_of(self._note_run):
            return None
        dlg = StagesDialog(self._note_run, self)
        dlg.show()
        return dlg

    def open_over_time(self, obj: str | None = None):
        """The target's results from every night, in date order (#232); returns the dialog."""
        from .overtime_dialog import OverTimeDialog
        if self.root is None:
            return None
        if obj is None:
            run = runs.parse_run(self._note_run, self.root) if self._note_run is not None else None
            obj = run.obj if run else ""
        dlg = OverTimeDialog(self.root, obj, self)
        dlg.open_run.connect(self.select_folder)
        dlg.show()
        return dlg

    def compare_settings(self, other: Path | None = None):
        """Compare the run shown with another run of the same target (chosen from a list unless `other` is
        given): their pictures and the settings that differ (#199, #213); returns the dialog, or None."""
        from ..core import settingsdiff
        from .compare_dialog import CompareDialog
        if self._note_run is None or self.root is None or self.tools_dir is None:
            return None
        run = runs.parse_run(self._note_run, self.root)
        if run is None:
            return None
        others = settingsdiff.other_runs(self.root, run)
        if other is not None:
            pick = runs.parse_run(Path(other), self.root)
        elif not others:
            QMessageBox.information(self, "Compare runs", f"There is no other run of {run.obj} to compare "
                                    "this one with yet.")
            return None
        else:
            labels = [r.label for r in others]
            text, ok = QInputDialog.getItem(self, "Compare runs", f"Compare {run.label} with:", labels, 0, False)
            if not ok:
                return None
            pick = others[labels.index(text)]
        if pick is None:
            return None
        dlg = CompareDialog(self.tools_dir, run, pick, self, processed=self.root)
        dlg.show()
        return dlg

    def _show_gear(self, folder: Path) -> None:
        """The gear the run in this folder (or the one above it) used, from the tool's own record."""
        try:
            info = gearinfo.find(folder, self.root)
        except Exception:   # noqa: BLE001 - an odd file must never break browsing
            info = None
        self._gear = info
        if not info or not info.lines:
            self.gear_box.hide()
            return
        colour = {"warning": STATUS_COLOUR["paused"], "ok": STATUS_COLOUR["done"]}
        rows = []
        for ln in info.lines:
            t = html.escape(ln.text, quote=False)
            c = colour.get(ln.kind)
            rows.append(f"<span style='color:{c}'>{t}</span>" if c else t)
        head = f"<b>Gear</b> <span style='color:{MUTED}'>({html.escape(info.source.name, quote=False)})</span>"
        self.gear_lab.setText(head + "<br>" + "<br>".join(rows))
        self.gear_csv.setVisible(info.focal_csv is not None)
        self.gear_box.show()

    def _show_diagnosis(self, folder: Path) -> None:
        """What the picture check found in the run's finished pictures, and Finish again with these… when it names
        settings (#1249); hidden when it found nothing or the run has no check."""
        run = runs.run_of(Path(folder), self.root)
        base = run.path if run is not None else Path(folder)
        try:
            found = diagnosis.find(base)
        except Exception:   # noqa: BLE001 - an odd file must never break browsing
            found = []
        found = [d for d in found if d.findings]
        self._diag, self._diag_run = found, (run.path if run is not None else None)
        if not found:
            self.diag_box.hide()
            return
        rows = []
        for d in found:
            head = f"<i>{html.escape(d.picture, quote=False)}</i>: " if len(found) > 1 else ""
            for f in d.findings:
                rows.append("• " + head + html.escape(diagnosis.finding_text(f), quote=False))
        self.diag_lab.setText("<b>Why the picture looks like this</b> "
                              f"<span style='color:{MUTED}'>(the finish's picture check)</span><br>" + "<br>".join(rows))
        ch = diagnosis.all_changes(found)
        can = bool(ch.get("finish")) and self._diag_run is not None and bool(diagnosis.source_of(self._diag_run))
        self.diag_rerun.setVisible(can)
        self.diag_box.show()

    def request_rerun(self) -> dict | None:
        """Finish again with these…: the window gets what to run, and asks before it queues it."""
        if not self._diag or self._diag_run is None:
            return None
        info = {}
        try:
            info = json.loads((self._diag_run / "session.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        req = {"tool": str(info.get("tool") or ""), "root": diagnosis.source_of(self._diag_run),
               "changes": diagnosis.all_changes(self._diag), "run": str(self._diag_run)}
        if not req["tool"] or not req["root"] or not req["changes"].get("finish"):
            return None
        self.rerun_requested.emit(req)
        return req

    def _scan(self, folder: Path):
        imgs, others = [], []
        if not folder.is_dir():
            return imgs, others
        max_depth = MAX_DEPTH if self.sub_cb.isChecked() else 0
        _walk_results(folder, 0, max_depth, imgs, others)
        imgs.sort(key=_finished_first)
        return imgs, others

    def _thumb_loaded(self, path: str, gen: int, img: QImage) -> None:
        if gen != self.gen:
            return
        it = self._items.get(path)
        if it:
            it.setIcon(QIcon(QPixmap.fromImage(img)))

    def _open_image(self, item: QListWidgetItem) -> None:
        p = item.data(Qt.ItemDataRole.UserRole)
        self.open_file(p, getattr(self, "_paths", [p]))

    def open_file(self, path: str, pictures: list[str] | None = None):
        """A file of this folder in the file viewer (#81): one window, a tab for each file."""
        if self.viewer is None:
            self.viewer = FileViewer(self, writing=lambda p: bool(self.writing and self.writing(p)))
        tab = self.viewer.open_file(path, pictures)
        if tab is not None:
            self.viewer.show()
            self.viewer.raise_()
            self.viewer.activateWindow()
        return tab
