"""Tools ▸ Disk use… (#1252): the space `_processed` takes, by target and run, largest first, by tool, and the free
space on its disk, with Show in folder. It only shows: AstroProc removes nothing, so clearing up is yours, in your
file manager. The sums are in core/diskuse.py; measuring runs off the window's thread, with Cancel."""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QPushButton, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout)

from ..core import diskuse as D
from ..core.runs import human_size
from .common import show_in_folder

COLUMNS = ("Target or run", "Size", "Tool", "Note")
SIZE_ROLE = Qt.ItemDataRole.UserRole + 1


class DiskUseDialog(QDialog):
    ready = Signal(object)            # the Usage, from the measuring thread
    progressed = Signal(int, int, str)

    def __init__(self, processed: Path, parent=None, reveal=None):
        super().__init__(parent)
        self.setWindowTitle("Disk use")
        self.processed = Path(processed)
        self.reveal = reveal or (lambda p: show_in_folder(p, self))
        self.usage: D.Usage | None = None
        self._cancel = threading.Event()
        lay = QVBoxLayout(self)
        self.status = QLabel("Measuring _processed…")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(list(COLUMNS))
        self.tree.setAlternatingRowColors(True)       # rows come largest first (the sums are sorted)
        self.tree.currentItemChanged.connect(self._selected)
        self.tree.itemDoubleClicked.connect(lambda *_: self.show_selected())
        lay.addWidget(self.tree, 1)
        self.tools_lab = QLabel("")
        self.tools_lab.setObjectName("muted")
        self.tools_lab.setWordWrap(True)
        lay.addWidget(self.tools_lab)
        note = QLabel("AstroProc never removes a run. To make room, look in the folder and delete or move what you "
                      "no longer need in your file manager; starred runs and each night's newest run are marked.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        row = QHBoxLayout()
        self.show_btn = QPushButton("Show in folder")
        self.show_btn.setToolTip("Open the selected target's or run's folder in your file manager")
        self.show_btn.setEnabled(False)
        self.show_btn.clicked.connect(self.show_selected)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setToolTip("Stop measuring; what was measured so far is shown, marked as short")
        self.cancel_btn.clicked.connect(self.cancel)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        row.addWidget(self.show_btn)
        row.addStretch(1)
        row.addWidget(self.cancel_btn)
        row.addWidget(close)
        lay.addLayout(row)
        self.resize(820, 560)
        self.ready.connect(self._show)
        self.progressed.connect(self._progress)      # a method, not a lambda: then it runs on the window's thread

    def _progress(self, k: int, n: int, name: str) -> None:
        self.status.setText(f"Measuring _processed… {k} of {n}: {name}")

    def start(self) -> None:
        def work():
            use = D.measure(self.processed, cancel=self._cancel.is_set,
                            progress=lambda k, n, name: self.progressed.emit(k, n, name))
            self.ready.emit(use)
        threading.Thread(target=work, daemon=True).start()

    def cancel(self) -> None:
        self._cancel.set()
        self.cancel_btn.setEnabled(False)

    def reject(self) -> None:
        self._cancel.set()
        super().reject()

    def _show(self, use: D.Usage) -> None:
        self.usage = use
        self.cancel_btn.setEnabled(False)
        self.tree.clear()
        rows = [(t.bytes, t) for t in use.targets] + [(b, (label, path)) for label, path, b in use.other]
        for b, x in sorted(rows, key=lambda r: -r[0]):
            if isinstance(x, D.TargetUse):
                top = self._row(None, x.name, x.bytes, ", ".join(x.tools),
                                f"{len(x.runs)} run{'s' if len(x.runs) != 1 else ''}", x.path)
                for r in x.runs:
                    self._row(top, r.label, r.bytes, r.tool, D.note(r), r.path)
            else:
                self._row(None, x[0], b, "", "", x[1])
        for c in range(len(COLUMNS)):
            self.tree.resizeColumnToContents(c)
        free = f", and {human_size(use.free)} is free on its disk" if use.free is not None else ""
        text = f"_processed takes {human_size(use.total)}{free}."
        if use.short:
            text += " The figures may be short: " + "; ".join(use.short) + "."
        self.status.setText(text)
        self.tools_lab.setText("By tool: " + ", ".join(f"{k} {human_size(v)}" for k, v in use.by_tool.items())
                               if use.by_tool else "")

    def _row(self, parent, name: str, size: int, tool: str, note: str, path: Path) -> QTreeWidgetItem:
        it = QTreeWidgetItem([name, human_size(size), tool, note])
        it.setData(0, Qt.ItemDataRole.UserRole, str(path))
        it.setData(1, SIZE_ROLE, int(size))
        it.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        it.setToolTip(0, str(path))
        if parent is None:
            self.tree.addTopLevelItem(it)
        else:
            parent.addChild(it)
        return it

    def _selected(self, cur, _prev=None) -> None:
        self.show_btn.setEnabled(cur is not None)

    def show_selected(self) -> str | None:
        it = self.tree.currentItem()
        p = it.data(0, Qt.ItemDataRole.UserRole) if it else None
        if p:
            self.reveal(Path(p))
        return p
