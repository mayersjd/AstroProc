"""The Results tab's gallery (#80): one tile per session (a target on a night, or a capture), with its cover
picture and a caption of its target, date and tool. Filters by tool, target and date. Opening a tile shows its
newest run in the Folders view; its earlier runs are in the tile's menu. The grouping and the cover's choice are
in core/gallery.py."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMenu, QVBoxLayout, QWidget)

from ..core import gallery, runs
from .common import EmptyOverlay
from .thumbs import THUMB, ThumbJob, ThumbSignals

ALL_TOOLS = "Every tool"


class GalleryView(QWidget):
    run_opened = Signal(str)                 # a run's folder, to show in the Folders view
    cover_reset = Signal(str)                # a session's key: back to the automatic cover
    compare_requested = Signal(str)          # a run's folder, to compare with another run of its target (#213)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.processed: Path | None = None
        self.library: Path | None = None
        self.covers: dict = {}               # your choices (AstroProc's settings), set by the Results tab
        self.sessions: list[gallery.Session] = []
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(2, min(6, (os.cpu_count() or 4) // 2)))
        self.sig = ThumbSignals()
        self.sig.loaded.connect(self._thumb_loaded)
        self.gen = 0
        self._items: dict[str, list[QListWidgetItem]] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(QLabel("Show"))
        self.tool_box = QComboBox()
        self.tool_box.setToolTip("Only the sessions of one tool")
        self.tool_box.currentIndexChanged.connect(lambda _i: self.fill())
        row.addWidget(self.tool_box)
        self.target_edit = QLineEdit()
        self.target_edit.setPlaceholderText("Target, such as M31 or Jupiter")
        self.target_edit.setClearButtonEnabled(True)
        self.target_edit.setToolTip("Only the targets whose name has this in it")
        self.target_edit.textChanged.connect(lambda _t: self.fill())
        row.addWidget(self.target_edit, 2)
        self.date_edit = QLineEdit()
        self.date_edit.setPlaceholderText("Date: 2026, 2026-11 or 2026-11-12")
        self.date_edit.setClearButtonEnabled(True)
        self.date_edit.setToolTip("Only the nights in this year, month or day")
        self.date_edit.textChanged.connect(lambda _t: self.fill())
        row.addWidget(self.date_edit, 1)
        lay.addLayout(row)

        self.tiles = QListWidget()
        self.tiles.setViewMode(QListWidget.ViewMode.IconMode)
        self.tiles.setIconSize(QSize(THUMB, THUMB))
        self.tiles.setGridSize(QSize(THUMB + 24, THUMB + 60))
        self.tiles.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.tiles.setMovement(QListWidget.Movement.Static)
        self.tiles.setWordWrap(True)
        self.tiles.setUniformItemSizes(True)
        self.tiles.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tiles.setToolTip("Double-click a tile (or press Enter) to see its newest run; right-click for its "
                              "earlier runs")
        self.tiles.itemActivated.connect(self._open)
        self.tiles.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tiles.customContextMenuRequested.connect(self._menu_at)
        lay.addWidget(self.tiles, 1)
        self.empty = EmptyOverlay(self.tiles)

    # ---------------------------------------------------------------- filling
    def set_root(self, processed: Path | None, library: Path | None, covers: dict) -> None:
        """Read the sessions under `processed` again, and show them."""
        self.processed, self.library, self.covers = processed, library, dict(covers or {})
        self.sessions = gallery.sessions(processed) if processed and processed.is_dir() else []
        tools = sorted({s.tool for s in self.sessions if s.tool})
        was = self.tool_box.currentData()
        self.tool_box.blockSignals(True)
        self.tool_box.clear()
        self.tool_box.addItem(ALL_TOOLS, "")
        for t in tools:
            self.tool_box.addItem(gallery.TOOL_NAMES.get(t, t), t)
        i = self.tool_box.findData(was)
        self.tool_box.setCurrentIndex(i if i >= 0 else 0)
        self.tool_box.blockSignals(False)
        self.fill()

    def shown(self) -> list[gallery.Session]:
        """The sessions the filters let through, newest first."""
        tool = self.tool_box.currentData() or ""
        return [s for s in self.sessions
                if gallery.matches(s, tool, self.target_edit.text().strip(), self.date_edit.text())]

    def fill(self) -> None:
        self.gen += 1
        self.pool.clear()
        self.tiles.clear()
        self._items = {}
        shown = self.shown()
        for s in shown:
            it = QListWidgetItem(s.label)
            it.setData(Qt.ItemDataRole.UserRole, s.key)
            it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            it.setToolTip(self._tip(s))
            self.tiles.addItem(it)
            pic = gallery.cover(s, self.processed, self.library, self.covers)
            if pic is not None:
                self._items.setdefault(str(pic), []).append(it)
                self.pool.start(ThumbJob(str(pic), self.gen, self.sig))
        if not self.sessions:
            self.empty.set_text("No results yet: each target's nights show here as a tile once a tool has run.")
        elif not shown:
            self.empty.set_text("Nothing matches the filters above.")
        else:
            self.empty.set_text("")

    @staticmethod
    def _tip(s: gallery.Session) -> str:
        tool = gallery.TOOL_NAMES.get(s.tool, s.tool) or "an unknown tool"
        runs_ = "\n".join(f"  {r.when:%Y-%m-%d %H:%M} · v{r.version}" for r in s.runs[:8])
        more = f"\n  and {len(s.runs) - 8} more" if len(s.runs) > 8 else ""
        n = len(s.runs)
        return (f"{s.obj}, {s.date}, by {tool}\n{n} run{'s' if n != 1 else ''}, newest first:\n{runs_}{more}"
                + (f"\n\n{runs.SAMPLE_NOTE}" if s.sample else ""))

    def _thumb_loaded(self, path: str, gen: int, img: QImage) -> None:
        if gen != self.gen:
            return
        for it in self._items.get(path, []):
            it.setIcon(QIcon(QPixmap.fromImage(img)))

    def shutdown(self) -> None:
        self.gen += 1
        self.pool.clear()
        self.pool.waitForDone(3000)

    # ---------------------------------------------------------------- opening
    def session(self, key: str) -> gallery.Session | None:
        return next((s for s in self.sessions if s.key == key), None)

    def _open(self, item: QListWidgetItem) -> None:
        s = self.session(item.data(Qt.ItemDataRole.UserRole))
        if s is not None:
            self.run_opened.emit(str(s.newest.path))

    def menu_for(self, item: QListWidgetItem) -> QMenu | None:
        """A tile's menu: its runs, newest first, and Reset to automatic cover when you chose one."""
        s = self.session(item.data(Qt.ItemDataRole.UserRole))
        if s is None:
            return None
        m = QMenu(self)
        for i, r in enumerate(s.runs):
            text = f"Open the {'newest ' if i == 0 and len(s.runs) > 1 else ''}run of {r.when:%Y-%m-%d %H:%M} (v{r.version})"
            a = m.addAction(text)
            a.triggered.connect(lambda _c=False, p=str(r.path): self.run_opened.emit(p))
        m.addSeparator()
        a = m.addAction("Compare with another run…")
        a.setToolTip("The newest run beside another run of this target: pictures with a slider, and the settings "
                     "that differ")
        a.triggered.connect(lambda _c=False, p=str(s.newest.path): self.compare_requested.emit(p))
        if gallery.chosen_cover(s, self.library, self.covers) is not None:
            a = m.addAction("Reset to automatic cover")
            a.setToolTip("Show the picture the tool chose, instead of the one you chose")
            a.triggered.connect(lambda _c=False, k=s.key: self.cover_reset.emit(k))
        return m

    def _menu_at(self, pos) -> None:
        item = self.tiles.itemAt(pos)
        m = self.menu_for(item) if item is not None else None
        if m is not None:
            m.exec(self.tiles.viewport().mapToGlobal(pos))
