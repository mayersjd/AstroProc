"""A run stage by stage: the picture after each stage, in order, with the line on what it did, and the chosen
stage's before and after side by side (#239; the run's stages.json, core/runs.stages_of)."""
from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QImageReader, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QHBoxLayout, QLabel, QListView, QListWidget,
                               QListWidgetItem, QPushButton, QVBoxLayout)

from ..core import runs
from .common import WrapLabel, muted

THUMB = 180
BIG = 420


def _image(path: Path | None, size: int):
    if path is None:
        return None
    r = QImageReader(str(path))
    r.setAutoTransform(True)
    s = r.size()
    if s.isValid() and (s.width() > size or s.height() > size):
        r.setScaledSize(s.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio))
    img = r.read()
    return None if img.isNull() else QPixmap.fromImage(img)


class StagesDialog(QDialog):
    def __init__(self, run_folder, parent=None):
        super().__init__(parent)
        self.run_folder = Path(run_folder)
        self.stages = runs.stages_of(self.run_folder)
        self.setWindowTitle(f"Stages of {self.run_folder.name}")
        self.resize(1100, 720)
        lay = QVBoxLayout(self)
        n = len(self.stages)
        self.head = WrapLabel(f"<b>{n} stage{'s' if n != 1 else ''}</b>, in the order they ran. Pick one to see "
                              "the picture before it and after it." if n else "This run has no stage pictures.")
        lay.addWidget(self.head)
        self.list = QListWidget()
        self.list.setViewMode(QListView.ViewMode.IconMode)
        self.list.setFlow(QListView.Flow.LeftToRight)
        self.list.setWrapping(False)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setIconSize(QSize(THUMB, THUMB))
        self.list.setGridSize(QSize(THUMB + 24, THUMB + 64))
        self.list.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setWordWrap(True)
        self.list.setMaximumHeight(THUMB + 96)
        for st in self.stages:
            pm = _image(st.picture, THUMB)
            it = QListWidgetItem(QIcon(pm) if pm else QIcon(), st.caption)
            it.setToolTip(str(st.picture) if st.picture else "This stage made no picture.")
            it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
            self.list.addItem(it)
        self.list.currentRowChanged.connect(self.show_stage)
        self.list.itemDoubleClicked.connect(lambda _it: self.open_after())
        lay.addWidget(self.list)
        pair = QHBoxLayout()
        self.before_lab, self.before_pic = muted("Before"), QLabel()
        self.after_lab, self.after_pic = muted("After"), QLabel()
        for lab, pic in ((self.before_lab, self.before_pic), (self.after_lab, self.after_pic)):
            col = QVBoxLayout()
            col.addWidget(lab)
            pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pic.setMinimumSize(QSize(BIG // 2, BIG // 2))
            col.addWidget(pic, 1)
            pair.addLayout(col, 1)
        lay.addLayout(pair, 1)
        self.text = WrapLabel("")
        lay.addWidget(self.text)
        row = QHBoxLayout()
        row.addWidget(muted("Double-click a stage to open its picture."), 1)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        row.addWidget(close)
        lay.addLayout(row)
        last = max((i for i, st in enumerate(self.stages) if st.picture), default=n - 1)
        if n:
            self.list.setCurrentRow(last)

    def show_stage(self, row: int) -> None:
        if not 0 <= row < len(self.stages):
            return
        st = self.stages[row]
        for lab, pic, path, what in ((self.before_lab, self.before_pic, st.before, "Before"),
                                     (self.after_lab, self.after_pic, st.picture, "After")):
            pm = _image(path, BIG)
            pic.setPixmap(pm if pm else QPixmap())
            if pm is None:
                pic.setText("No picture before this stage." if what == "Before" else "This stage made no picture.")
            lab.setText(f"{what}: {path.name}" if pm is not None else what)
        esc = lambda t: html.escape(t, quote=False)  # noqa: E731
        self.text.setText(f"<b>{st.number}. {esc(st.stage)}</b>" + (f": {esc(st.text)}" if st.text else ""))

    def open_after(self) -> None:
        """The chosen stage's picture in the picture viewer."""
        row = self.list.currentRow()
        if not 0 <= row < len(self.stages) or self.stages[row].picture is None:
            return None
        from .results_panel import ImageViewer
        paths = [str(st.picture) for st in self.stages if st.picture]
        dlg = ImageViewer(paths, paths.index(str(self.stages[row].picture)), self)
        dlg.show()
        return dlg
