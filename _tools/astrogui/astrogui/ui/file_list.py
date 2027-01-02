"""The files of a folder of results, as a list that shows it can be opened (#1755): a heading that says how, an icon for each kind, a
hand over each file, Open and Show in folder, a menu, and the Enter key."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QListWidget, QListWidgetItem, QMenu, QPushButton, QVBoxLayout, QWidget

from ..core import outputs
from . import look
from .common import ElidedLabel, copy_path, set_applies, show_in_folder

ROLE = Qt.ItemDataRole.UserRole
ICONS = {".csv": "table", ".tif": "results", ".tiff": "results", ".fits": "results", ".fit": "results", ".gif": "results", ".mp4": "run",
         ".ser": "run"}
CHOOSE = "Choose a file in the list first."


class OpenList(QListWidget):
    """A list whose items open: with a double-click or the Enter key (`opened` has the item)."""
    opened = Signal(QListWidgetItem)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.itemDoubleClicked.connect(self.opened)
        self.setMouseTracking(True)
        self.itemEntered.connect(lambda _it: self.viewport().setCursor(Qt.CursorShape.PointingHandCursor))
        self.viewportEntered.connect(lambda: self.viewport().unsetCursor())           # beside the items: the arrow again

    def keyPressEvent(self, ev) -> None:        # noqa: N802 (Qt name)
        if ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.currentItem() is not None:
            self.opened.emit(self.currentItem())
            return
        super().keyPressEvent(ev)


class FileList(QWidget):
    open_requested = Signal(str)                # a file to open in AstroProc's file viewer

    def __init__(self, title: str = "Other files", parent=None):
        super().__init__(parent)
        self.title = title
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        self.head_lab = ElidedLabel(min_width=60)
        head.addWidget(self.head_lab, 1)
        self.open_btn = QPushButton("Open")
        self.open_btn.setToolTip("Open the chosen file in AstroProc's file viewer, as a double-click or Enter does. A CSV list that a tool asks "
                                 "you to check can be changed and saved there.")
        self.open_btn.clicked.connect(lambda: self._open(self.list.currentItem()))
        self.show_btn = QPushButton("Show in folder")
        self.show_btn.setToolTip("Show the chosen file in your file manager")
        self.show_btn.clicked.connect(lambda: self._with_chosen(show_in_folder))
        head.addWidget(self.open_btn)
        head.addWidget(self.show_btn)
        lay.addLayout(head)
        self.list = OpenList()
        self.list.setAccessibleName(title)
        self.list.opened.connect(self._open)
        self.list.itemSelectionChanged.connect(self._chosen)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu_at)
        lay.addWidget(self.list, 1)
        self.set_files([], None)

    def set_files(self, files: list[str], folder: Path | None) -> None:
        """Lists these files, named from `folder`."""
        self.list.clear()
        for p in files:
            what = outputs.title(p)
            name = os.path.relpath(p, folder) if folder else os.path.basename(p)
            it = QListWidgetItem(f"{name}   ({what})" if what else name)
            icon = look.icon(ICONS.get(os.path.splitext(p)[1].lower(), "file"))
            if icon is not None:
                it.setIcon(icon)
            it.setData(ROLE, p)
            it.setToolTip(f"Double-click to open it.\n{p}")
            self.list.addItem(it)
        self.head_lab.setText(f"{self.title} ({len(files)}): double-click one to open it" if files else self.title)
        self._chosen()

    def clear(self) -> None:
        self.set_files([], None)

    def chosen(self) -> str:
        return next((it.data(ROLE) for it in self.list.selectedItems()), "")

    def _chosen(self) -> None:
        for b in (self.open_btn, self.show_btn):
            set_applies(b, bool(self.chosen()), CHOOSE)

    def _open(self, item: QListWidgetItem | None) -> None:
        if item is not None:
            self.open_requested.emit(item.data(ROLE))

    def _with_chosen(self, do) -> None:
        if path := self.chosen():
            do(path, self)

    def menu(self, item: QListWidgetItem | None) -> QMenu | None:
        """A file's right-click menu, None beside the files."""
        if item is None:
            return None
        path = item.data(ROLE)
        m = QMenu(self)
        first = m.addAction("Open")
        first.triggered.connect(lambda: self._open(item))
        m.setDefaultAction(first)
        m.addAction("Show in folder").triggered.connect(lambda: show_in_folder(path, self))
        m.addAction("Copy path").triggered.connect(lambda: copy_path(path, self))
        return m

    def _menu_at(self, pos) -> None:
        if (m := self.menu(self.list.itemAt(pos))) is not None:
            m.exec(self.list.viewport().mapToGlobal(pos))
