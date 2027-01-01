"""The frame browser (#202): step through a night's lights with their grades and why a frame was rejected, and
accept or reject one by hand. The class is written to the run's manifest.csv straight away, where the rest of
the run and a new run of the night keep it (core/framebrowser.py)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
                               QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..core import framebrowser as fb, outputs
from .common import MUTED, WrapLabel

PICTURE = QSize(480, 424)            # twice a contact sheet's thumbnail
COLS = ("#", "Frame", "Class", "Grade", "Why")


class FramesDialog(QDialog):
    changed = Signal(str)            # the manifest, after a class was changed

    def __init__(self, manifest, parent=None):
        super().__init__(parent)
        self.manifest = Path(manifest)
        self.run = outputs.result_of(self.manifest.parent)
        self.setWindowTitle(f"Frames of {self.run.name}")
        self.resize(1000, 620)
        self.frames: list[fb.Frame] = []
        self._shown: list[fb.Frame] = []
        self._sheets: dict[str, QPixmap] = {}

        lay = QVBoxLayout(self)
        self.head = QLabel()
        lay.addWidget(self.head)
        hint = WrapLabel("Step through the frames with the arrow keys. Accept (A) puts a frame in the stack, Reject (R) "
                         "leaves it out, and Tool's choice (T) puts back what the tool decided. Each choice is saved in "
                         "the run's manifest.csv at once: press Continue on a paused run, or run the night again, and "
                         "it is used.")
        hint.setObjectName("muted")
        lay.addWidget(hint)

        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.only_rejected = QCheckBox("Only rejected frames and those set by hand")
        self.only_rejected.toggled.connect(lambda _on: self._fill(keep=True))
        ll.addWidget(self.only_rejected)
        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        hh = self.table.horizontalHeader()
        for i in range(len(COLS) - 1):
            hh.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        hh.setStretchLastSection(True)
        self.table.currentCellChanged.connect(lambda *_: self._show_current())
        ll.addWidget(self.table, 1)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self.picture = QLabel()
        self.picture.setFixedSize(PICTURE)          # the same place for every frame, so a step blinks
        self.picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.picture.setStyleSheet("background: black;")
        rl.addWidget(self.picture, 0, Qt.AlignmentFlag.AlignHCenter)
        self.details = WrapLabel()
        self.details.setTextFormat(Qt.TextFormat.PlainText)
        self.details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        rl.addWidget(self.details)
        rl.addStretch(1)
        split.addWidget(right)
        split.setSizes([480, 520])
        lay.addWidget(split, 1)

        row = QHBoxLayout()
        self.prev_btn = QPushButton("Previous")
        self.prev_btn.clicked.connect(lambda: self.step(-1))
        self.next_btn = QPushButton("Next")
        self.next_btn.clicked.connect(lambda: self.step(1))
        self.accept_btn = QPushButton("Accept")
        self.accept_btn.setToolTip("Put this frame in the stack (A)")
        self.accept_btn.clicked.connect(lambda: self.set_current("light"))
        self.reject_btn = QPushButton("Reject")
        self.reject_btn.setToolTip("Leave this frame out of the stack (R)")
        self.reject_btn.clicked.connect(lambda: self.set_current("reject"))
        self.auto_btn = QPushButton("Tool's choice")
        self.auto_btn.setToolTip("Put back the class the tool decided for this frame (T)")
        self.auto_btn.clicked.connect(lambda: self.set_current("auto"))
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        for b in (self.prev_btn, self.next_btn):
            row.addWidget(b)
        row.addStretch(1)
        for b in (self.accept_btn, self.reject_btn, self.auto_btn):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)
        for key, fn in (("A", lambda: self.set_current("light")), ("R", lambda: self.set_current("reject")),
                        ("T", lambda: self.set_current("auto")), ("Right", lambda: self.step(1)),
                        ("Left", lambda: self.step(-1))):
            QShortcut(QKeySequence(key), self, activated=fn)
        self.reload()

    # ---------------------------------------------------------------- the list
    def reload(self) -> None:
        try:
            self.frames = fb.load(self.manifest)
        except (OSError, ValueError) as e:
            self.frames = []
            self.head.setText(f"<b>Can't read {self.manifest}</b>: {e}")
        self._fill(keep=True)

    def _fill(self, keep: bool = False) -> None:
        cur = self.current()
        want = cur.path if (keep and cur) else None
        only = self.only_rejected.isChecked()
        self._shown = [f for f in self.frames if not only or not f.accepted or f.by_hand]
        self._fill_rows()
        at = next((i for i, f in enumerate(self._shown) if f.path == want), 0)
        if self._shown:
            self.table.setCurrentCell(at, 1)
        self._show_current()
        self._show_counts()

    def _fill_rows(self) -> None:
        """A row for each frame shown: its number, name, class, grade and the reasons (in full as a tooltip)."""
        self.table.blockSignals(True)
        self.table.setRowCount(len(self._shown))
        for i, f in enumerate(self._shown):
            cls = ("Accepted" if f.accepted else "Rejected") + (" (by hand)" if f.by_hand else "")
            cells = (str(self.frames.index(f) + 1), f.name, cls, f.grade(), "; ".join(f.reasons))
            for c, text in enumerate(cells):
                it = QTableWidgetItem(text)
                if c == 4:
                    it.setToolTip("\n".join(f.reasons))
                self.table.setItem(i, c, it)
        self.table.blockSignals(False)

    def _show_counts(self) -> None:
        """The heading: how many frames, accepted, rejected and set by hand, and the run."""
        a, r, h = fb.counts(self.frames)
        if self.frames:
            self.head.setText(f"<b>{len(self.frames)} frames</b>: {a} accepted, {r} rejected"
                              + (f", {h} set by hand" if h else "") + f". In {self.run}")

    def current(self) -> fb.Frame | None:
        i = self.table.currentRow()
        return self._shown[i] if 0 <= i < len(self._shown) else None

    def step(self, d: int) -> None:
        i = self.table.currentRow() + d
        if 0 <= i < len(self._shown):
            self.table.setCurrentCell(i, 1)

    # ---------------------------------------------------------------- one frame
    def _pixmap(self, f: fb.Frame) -> QPixmap | None:
        if not f.tile:
            return None
        sheet, x, y, w, h = f.tile
        pm = self._sheets.get(sheet)
        if pm is None:
            pm = QPixmap(sheet)
            self._sheets[sheet] = pm
        if pm.isNull():
            return None
        return pm.copy(QRect(int(x), int(y), int(w), int(h))).scaled(
            PICTURE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)

    def _show_current(self) -> None:
        f = self.current()
        for b in (self.accept_btn, self.reject_btn, self.auto_btn):
            b.setEnabled(f is not None)
        if f is None:
            self.picture.clear()
            self.picture.setText("")
            self.details.setText("No frames to show." if self.frames else "This run has no light frames.")
            return
        self.accept_btn.setEnabled(not f.accepted)
        self.reject_btn.setEnabled(f.accepted)
        self.auto_btn.setEnabled(f.by_hand)
        i = self.table.currentRow()
        self.prev_btn.setEnabled(i > 0)
        self.next_btn.setEnabled(i < len(self._shown) - 1)
        pm = self._pixmap(f)
        if pm is None:
            self.picture.clear()
            self.picture.setText("No thumbnail: this run wrote no contact sheets")
            self.picture.setStyleSheet(f"background: black; color: {MUTED};")
        else:
            self.picture.setPixmap(pm)
        self.details.setText(f.text())

    def set_current(self, cls: str) -> bool:
        """Accept ("light"), reject, or put back the tool's choice ("auto") for the frame shown; saved at once."""
        f = self.current()
        if f is None:
            return False
        want = f.auto if cls == "auto" else cls
        if not want or want == f.cls:
            return False
        try:
            fb.set_classes(self.manifest, {f.path: cls})
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Frames", f"Couldn't save the change in {self.manifest}:\n{e}\n\nCheck that the "
                                "file isn't open in another program, then try again.")
            return False
        self.reload()
        self.changed.emit(str(self.manifest))
        return True
