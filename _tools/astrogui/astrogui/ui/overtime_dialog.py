"""One target's results from different nights, side by side in date order (#232; core/overtime.py)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QImageReader, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QLabel, QListView, QListWidget,
                               QListWidgetItem, QPushButton, QVBoxLayout)

from ..core import overtime
from .common import WrapLabel

THUMB = 260


def _thumb(path: Path | None) -> QIcon:
    if path is None:
        return QIcon()
    r = QImageReader(str(path))
    r.setAutoTransform(True)
    size = r.size()
    if size.isValid() and (size.width() > THUMB or size.height() > THUMB):
        r.setScaledSize(size.scaled(THUMB, THUMB, Qt.AspectRatioMode.KeepAspectRatio))   # decoded small: fast
    img = r.read()
    return QIcon(QPixmap.fromImage(img)) if not img.isNull() else QIcon()


class OverTimeDialog(QDialog):
    open_run = Signal(str)            # a run's folder, to show in the Results tab

    def __init__(self, processed, obj: str, parent=None):
        super().__init__(parent)
        self.processed = Path(processed)
        self.nights: list[overtime.Night] = []
        self.resize(1100, 460)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Target:"))
        self.target = QComboBox()
        self.target.addItems(overtime.targets(self.processed))
        top.addWidget(self.target, 1)
        lay.addLayout(top)
        self.head = WrapLabel()
        lay.addWidget(self.head)
        self.list = QListWidget()
        self.list.setViewMode(QListView.ViewMode.IconMode)
        self.list.setFlow(QListView.Flow.LeftToRight)
        self.list.setWrapping(False)                  # one row, oldest on the left
        self.list.setMovement(QListView.Movement.Static)
        self.list.setIconSize(QSize(THUMB, THUMB))
        self.list.setGridSize(QSize(THUMB + 24, THUMB + 56))
        self.list.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setWordWrap(True)
        self.list.itemDoubleClicked.connect(self._open)
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.note = QLabel("Double-click a night to show its run in Results.")
        self.note.setObjectName("muted")
        row.addWidget(self.note, 1)
        self.open_btn = QPushButton("Show in Results")
        self.open_btn.clicked.connect(lambda: self._open(self.list.currentItem()))
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        row.addWidget(self.open_btn)
        row.addWidget(close)
        lay.addLayout(row)
        self.target.currentTextChanged.connect(self.show_target)
        if obj and self.target.findText(obj) < 0:
            self.target.addItem(obj)
        if obj:
            self.target.setCurrentText(obj)
        self.show_target(self.target.currentText())

    def show_target(self, obj: str) -> None:
        self.setWindowTitle(f"{obj} over time" if obj else "A target over time")
        self.nights = overtime.nights_of(self.processed, obj)
        self.list.clear()
        for n in self.nights:
            it = QListWidgetItem(_thumb(n.picture), n.caption)
            it.setData(Qt.ItemDataRole.UserRole, str(n.run.path))
            it.setToolTip(f"{n.run.path}" + ("" if n.picture else "\nThis run has no picture yet."))
            it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
            self.list.addItem(it)
        k = len(self.nights)
        if k:
            span = self.nights[0].night if k == 1 else f"{self.nights[0].night} to {self.nights[-1].night}"
            self.head.setText(f"<b>{k} night{'s' if k != 1 else ''}</b> of {obj}, {span}, oldest first. Each night "
                              f"shows its newest run.")
        else:
            self.head.setText(f"No results of {obj} from a single night yet." if obj else "No results yet.")
        self.open_btn.setEnabled(bool(k))
        if k:
            self.list.setCurrentRow(k - 1)
            self.list.scrollToItem(self.list.item(k - 1))

    def _open(self, item) -> None:
        if item is not None:
            self.open_run.emit(item.data(Qt.ItemDataRole.UserRole))
