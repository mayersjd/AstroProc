"""The Finish tab: change the look of a finished picture with sliders (adjust_page.py). It starts with the runs whose
pictures can be changed; one opens from there, or with Adjust in the Results tab."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from ..core import adjusting, runs
from . import look
from .adjust_page import AdjustPage
from .common import EmptyOverlay, WrapLabel, muted, set_applies
from .look_dialogs import OthersDialog
from .thumbs import ThumbJob, ThumbSignals

COVER = 96                # px: a run's cover in the list
INTRO = ("Choose a deep-sky or comet picture and change its brightness, colour and contrast with sliders. What you save is a "
         "new picture; the ones you have stay as they are.")
NO_LIBRARY = "No photo library chosen yet. Choose it in AstroProc settings… (File menu)."
NONE_YET = "No pictures to adjust yet. Run deep-sky or comet processing: what it finishes shows here."
WITHOUT = ("{} run{} of deep-sky or comet pictures {} left out: they were finished without the copy that the sliders need. Run "
           "the tool again from its finish stage, with its setting “Finish: Adjustable” on.")
PICK_ONE = "Choose a run in the list first."


class FinishPanel(QWidget):
    back_to_results = Signal(str)             # the run that the Results tab opened, when its page is closed
    show_run = Signal(str)                    # Show in results: a saved picture's run
    runs_wanted = Signal(object, bool)        # jobs to queue, and whether to start now

    def __init__(self, parent=None):
        super().__init__(parent)
        self.root: Path | None = None
        self.tools: dict = {}                 # set by the main window, as is tools_dir
        self.tools_dir: Path | None = None
        self.from_results = False
        self.gen = 0
        self.items: dict[str, QListWidgetItem] = {}
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.sig = ThumbSignals()
        self.sig.loaded.connect(self._cover_loaded)

        self.pages = QStackedWidget()
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.addWidget(self.pages)
        self.choose = QWidget()
        lay = QVBoxLayout(self.choose)
        lay.addWidget(QLabel("<b>Finish a picture by hand</b>"))
        lay.addWidget(muted(INTRO))
        self.list = QListWidget()
        self.list.setIconSize(QSize(COVER, COVER))
        self.list.setSpacing(2)
        self.list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setAccessibleName("Runs whose pictures can be adjusted")
        self.list.itemActivated.connect(lambda _it: self.open_chosen())
        self.list.itemSelectionChanged.connect(self._chosen)
        lay.addWidget(self.list, 1)
        self.empty = EmptyOverlay(self.list)
        self.without_lab = WrapLabel()
        self.without_lab.setObjectName("muted")
        self.without_lab.hide()
        lay.addWidget(self.without_lab)
        row = QHBoxLayout()
        self.open_btn = QPushButton("Adjust this picture")
        self.open_btn.setToolTip("Open the chosen run's finished picture with its sliders (or double-click it)")
        ic = look.icon("finish")
        if ic is not None:
            self.open_btn.setIcon(ic)
        self.open_btn.clicked.connect(lambda: self.open_chosen())
        row.addWidget(self.open_btn)
        row.addStretch(1)
        lay.addLayout(row)
        self.pages.addWidget(self.choose)
        self.page = AdjustPage()
        self.page.closed.connect(self.close_page)
        self.page.show_wanted.connect(self.show_run)
        self.page.run_wanted.connect(lambda job: self.runs_wanted.emit([job], True))
        self.page.others_wanted.connect(self.choose_others)
        self.pages.addWidget(self.page)
        self.set_no_library()

    # ------------------------------------------------------------------ the runs
    def set_no_library(self) -> None:
        self.close_page(tell=False)
        self.root = None
        self._fill([], 0)
        self.empty.set_text(NO_LIBRARY)

    def set_root(self, processed: Path) -> None:
        """The library's results. Another library closes the picture that is open."""
        if self.root is not None and Path(self.root) != Path(processed):
            self.close_page(tell=False)
        self.root = Path(processed)

    def refresh(self) -> None:
        """The list again, while it is the page on show."""
        if self.root is None or self.is_open():
            return
        ready, without = adjusting.runs_to_adjust(self.root, self.tools)
        self._fill(ready, without)
        self.empty.set_text("" if ready else NONE_YET)

    def _fill(self, ready: list[runs.Run], without: int) -> None:
        was = self.chosen()
        self.gen += 1
        self.pool.clear()
        self.items = {}
        self.list.clear()
        sample = self.root is not None and runs.is_sample(self.root)
        for r in ready:
            it = QListWidgetItem(r.short_label + (f" · {runs.SAMPLE_MARK}" if sample else ""))
            it.setData(Qt.ItemDataRole.UserRole, str(r.path))
            it.setToolTip(str(r.path))
            cover = runs.cover_of(r.path, self.root)
            blank = QPixmap(COVER, COVER)
            blank.fill(Qt.GlobalColor.transparent)
            it.setIcon(QIcon(blank))                    # (the lines keep their place while the covers load)
            self.list.addItem(it)
            if cover is not None:
                self.items[str(cover)] = it
                self.pool.start(ThumbJob(str(cover), self.gen, self.sig, COVER))
            if str(r.path) == was:
                self.list.setCurrentItem(it)
        self.without_lab.setText(WITHOUT.format(without, "s" if without != 1 else "", "are" if without != 1 else "is"))
        self.without_lab.setVisible(bool(without))
        self._chosen()

    def _cover_loaded(self, path: str, gen: int, img: QImage) -> None:
        if gen == self.gen and path in self.items:
            self.items[path].setIcon(QIcon(QPixmap.fromImage(img)))

    def chosen(self) -> str:
        return next((it.data(Qt.ItemDataRole.UserRole) for it in self.list.selectedItems()), "")

    def _chosen(self) -> None:
        set_applies(self.open_btn, bool(self.chosen()), PICK_ONE)

    # ------------------------------------------------------------------ the picture
    def is_open(self) -> bool:
        return self.pages.currentWidget() is self.page

    def open_chosen(self) -> AdjustPage | None:
        return self.open_run(self.chosen()) if self.chosen() else None

    def open_run(self, folder: str | Path, from_results: bool = False) -> AdjustPage | None:
        """This run's pictures with their sliders; returns the page, or None when they can't be adjusted. A picture that
        is open already stays as it is, with its changes."""
        folder = Path(folder)
        if self.root is None or adjusting.why_not(folder, self.tools):
            return None
        self.from_results = from_results
        self.page.back.setText("Back to results" if from_results else "Back to the list")
        if self.is_open() and self.page.run_folder == folder:
            return self.page
        run = runs.parse_run(folder, self.root)
        self.pages.setCurrentWidget(self.page)
        self.page.open_run(folder, run.label if run else folder.name, self.tools[adjusting.tool_of(folder)],
                           str(self.root.parent), self.tools_dir)
        return self.page

    def close_page(self, tell: bool = True) -> None:
        """Back to the list, or to the Results tab when the picture was opened there."""
        was, self.from_results = self.from_results and self.is_open(), False
        self.page.stop()
        self.pages.setCurrentWidget(self.choose)
        self.refresh()
        if was and tell:
            self.back_to_results.emit(str(self.page.run_folder))

    def choose_others(self) -> OthersDialog:
        """Use on other results…: the tool's other runs to finish again with the page's changes."""
        page = self.page
        ready, _without = adjusting.runs_to_adjust(self.root, {page.tool.name: page.tool})
        can = [r for r in ready if r.path != page.run_folder and not adjusting.why_not_again(r.path, page.tool)]
        left = sum(1 for r in ready if r.path != page.run_folder) - len(can)
        dlg = self.others = OthersDialog(can, left, page.in_words(), self)

        def go() -> None:
            self.runs_wanted.emit([adjusting.again_job(page.tool, p, page.changes(), f"your changes on {p.parent.name}")
                                   for p in dlg.chosen()], False)
        dlg.accepted.connect(go)
        dlg.open()
        return dlg

    def job_done(self, job_id: str, ok: bool, run_folder: str) -> None:
        self.page.job_done(job_id, ok, run_folder)
        self.refresh()

    def set_night(self, on: bool) -> None:
        self.page.night_lab.setVisible(bool(on))

    def shutdown(self) -> None:
        self.gen += 1
        self.page.stop()
        self.pool.clear()
        self.pool.waitForDone(3000)
