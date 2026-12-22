"""Compare two runs of one target (#199, #213): a picture of each, over each other with a before/after slider
or side by side, and the settings that differ, from what each run's report.json recorded
(astrocore.runsettings). Opened from the Results tab and the gallery; changes nothing."""
from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout,
                               QHeaderView, QLabel, QPushButton, QSlider, QSplitter, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from ..core import gallery, runs, settingsdiff
from .common import MUTED, WrapLabel, muted

MAX_SIDE = 2400          # pictures are read at most this many pixels on their long side


def read_picture(path: str | Path | None) -> QImage:
    """A picture for the comparison, at most MAX_SIDE px on its long side (a null image when it can't be read)."""
    if not path:
        return QImage()
    r = QImageReader(str(path))
    r.setAutoTransform(True)
    sz = r.size()
    if sz.isValid() and max(sz.width(), sz.height()) > MAX_SIDE:
        s = MAX_SIDE / max(sz.width(), sz.height())
        r.setScaledSize(QSize(max(1, int(sz.width() * s)), max(1, int(sz.height() * s))))
    return r.read()


def fit(size: QSize, box: QRectF) -> QRectF:
    """`size` scaled to fit in `box`, keeping its shape, centred."""
    if size.width() <= 0 or size.height() <= 0 or box.width() <= 0 or box.height() <= 0:
        return QRectF()
    s = min(box.width() / size.width(), box.height() / size.height())
    w, h = size.width() * s, size.height() * s
    return QRectF(box.x() + (box.width() - w) / 2, box.y() + (box.height() - h) / 2, w, h)


class CompareView(QWidget):
    """Two pictures: over each other with a line you drag (the first left of it, the second right of it), or
    side by side. Over each other, both fill the same place, so the line compares the same part of the sky."""
    split_changed = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.a, self.b = QImage(), QImage()
        self.split = 0.5                  # where the line is: 0 shows all of the second, 1 all of the first
        self.side_by_side = False
        self.setMinimumSize(320, 200)

    def set_pictures(self, a: QImage, b: QImage) -> None:
        self.a, self.b = a, b
        self.update()

    def set_split(self, f: float) -> None:
        f = min(1.0, max(0.0, float(f)))
        if f != self.split:
            self.split = f
            self.split_changed.emit(f)
            self.update()

    def set_side_by_side(self, on: bool) -> None:
        self.side_by_side = bool(on)
        self.update()

    def frame(self) -> QRectF:
        """Where the pictures are drawn over each other: the first one's shape (else the second's), fitted."""
        ref = self.a if not self.a.isNull() else self.b
        return fit(ref.size(), QRectF(self.rect()).adjusted(4, 4, -4, -4))

    def split_x(self) -> float:
        r = self.frame()
        return r.x() + r.width() * self.split

    @staticmethod
    def _draw(p: QPainter, img: QImage, box: QRectF, missing: str) -> None:
        if img.isNull():
            p.setPen(QColor(MUTED))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, missing)
            return
        p.drawImage(box, img)

    def _paint_side_by_side(self, p: QPainter, full: QRectF) -> None:
        half = full.width() / 2 - 4
        for img, box, miss in ((self.a, QRectF(full.x(), full.y(), half, full.height()), "No picture in this run"),
                               (self.b, QRectF(full.x() + half + 8, full.y(), half, full.height()),
                                "No picture in the other run")):
            self._draw(p, img, box if img.isNull() else fit(img.size(), box), miss)

    def paintEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        full = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        if self.side_by_side:
            self._paint_side_by_side(p, full)
            return
        r = self.frame()
        if r.isEmpty():
            p.setPen(QColor(MUTED))
            p.drawText(full, Qt.AlignmentFlag.AlignCenter, "Neither run has a picture to compare")
            return
        x = self.split_x()
        for img, clip, miss in ((self.a, QRectF(r.x(), r.y(), x - r.x(), r.height()), "No picture in this run"),
                                (self.b, QRectF(x, r.y(), r.right() - x, r.height()), "No picture in the other run")):
            p.save()
            p.setClipRect(clip)
            self._draw(p, img, r, miss)
            p.restore()
        p.setPen(QPen(QColor(255, 255, 255, 220), 2))
        p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))

    def _drag(self, ev) -> None:
        r = self.frame()
        if not self.side_by_side and r.width() > 0:
            self.set_split((ev.position().x() - r.x()) / r.width())

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        self._drag(ev)

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        if ev.buttons() & Qt.MouseButton.LeftButton:
            self._drag(ev)


class CompareDialog(QDialog):
    def __init__(self, tools_dir: str | Path, run_a: runs.Run, run_b: runs.Run, parent=None,
                 processed: Path | None = None):
        super().__init__(parent)
        self.setWindowTitle("Compare runs")
        self.resize(980, 720)
        self.processed = processed
        lay = QVBoxLayout(self)
        self.head = WrapLabel()
        lay.addWidget(self.head)
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self._build_pictures())
        split.addWidget(self._build_settings())
        split.setSizes([520, 200])
        lay.addWidget(split, 1)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.result_data: dict | None = None
        self.set_mode("Slider")
        self.show_runs(tools_dir, run_a, run_b)

    def _build_pictures(self) -> QWidget:
        """The pictures (#213): which picture of each run, Slider or Side by side, the view and its slider."""
        pics = QWidget()
        pl = QVBoxLayout(pics)
        pl.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(QLabel("This run:"))
        self.pick_a = QComboBox()
        self.pick_a.setToolTip("The picture of this run to compare: its cover first")
        row.addWidget(self.pick_a, 1)
        row.addWidget(QLabel("The other run:"))
        self.pick_b = QComboBox()
        self.pick_b.setToolTip("The picture of the other run: the one with the same name first, else its cover")
        row.addWidget(self.pick_b, 1)
        self.mode_btns = {}
        group = QButtonGroup(self)
        for name, tip in (("Slider", "Over each other: drag the line, or the slider, to see one or the other"),
                          ("Side by side", "The two pictures next to each other")):
            b = QPushButton(name)
            b.setCheckable(True)
            b.setToolTip(tip)
            group.addButton(b)
            b.clicked.connect(lambda _c=False, n=name: self.set_mode(n))
            row.addWidget(b)
            self.mode_btns[name] = b
        pl.addLayout(row)
        self.view = CompareView()
        pl.addWidget(self.view, 1)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.setValue(500)
        self.slider.setToolTip("Right shows more of this run, left more of the other run")
        self.slider.valueChanged.connect(lambda v: self.view.set_split(v / 1000))
        self.view.split_changed.connect(self._sync_slider)
        pl.addWidget(self.slider)
        self.pick_a.currentIndexChanged.connect(lambda _i: self._load())
        self.pick_b.currentIndexChanged.connect(lambda _i: self._load())
        return pics

    def _build_settings(self) -> QWidget:
        """The settings that differ (#199)."""
        sets = QWidget()
        sl = QVBoxLayout(sets)
        sl.setContentsMargins(0, 0, 0, 0)
        self.settings_head = WrapLabel()
        sl.addWidget(self.settings_head)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Setting", "This run", "The other run"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().hide()
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        for c in (1, 2):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.Stretch)
        sl.addWidget(self.table, 1)
        self.note = muted()
        self.note.setWordWrap(True)
        sl.addWidget(self.note)
        return sets

    # ---------------------------------------------------------------- pictures
    def set_mode(self, name: str) -> None:
        self.mode_btns[name].setChecked(True)
        self.view.set_side_by_side(name == "Side by side")
        self.slider.setEnabled(name == "Slider")

    def _sync_slider(self, f: float) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(round(f * 1000))
        self.slider.blockSignals(False)

    @staticmethod
    def _fill(box: QComboBox, folder: Path, first: Path | None) -> None:
        """The run's pictures in the chooser, `first` (its cover) at the top."""
        box.blockSignals(True)
        box.clear()
        pics = [p for p, _size, _finished in gallery.pictures(folder)]
        if first is not None and first in pics:
            pics.remove(first)
            pics.insert(0, first)
        for p in pics:
            try:
                text = p.relative_to(folder).as_posix()
            except ValueError:
                text = p.name
            box.addItem(text, str(p))
        box.blockSignals(False)

    def show_pictures(self, run_a: runs.Run, run_b: runs.Run) -> None:
        """Each run's cover; the other run's picture of the same name as this run's cover, when it has one, so the
        same look of the two runs is compared."""
        cover_a = gallery.run_cover(run_a.path, self.processed)
        self._fill(self.pick_a, run_a.path, cover_a)
        self._fill(self.pick_b, run_b.path, gallery.run_cover(run_b.path, self.processed))
        if cover_a is not None:
            same = next((i for i in range(self.pick_b.count())
                         if Path(self.pick_b.itemData(i)).name == cover_a.name), -1)
            if same > 0:
                self.pick_b.blockSignals(True)
                self.pick_b.setCurrentIndex(same)
                self.pick_b.blockSignals(False)
        self._load()

    def _load(self) -> None:
        self.view.set_pictures(read_picture(self.pick_a.currentData()), read_picture(self.pick_b.currentData()))

    # ---------------------------------------------------------------- settings
    def show_runs(self, tools_dir, run_a: runs.Run, run_b: runs.Run) -> None:
        self.head.setText(f"<b>{html.escape(run_a.obj)}</b><br>This run: {html.escape(run_a.label)}<br>"
                          f"The other run: {html.escape(run_b.label)}")
        self.show_pictures(run_a, run_b)
        self.table.setRowCount(0)
        try:
            res = settingsdiff.compare(tools_dir, run_a.path, run_b.path)
        except settingsdiff.SettingsDiffUnavailable as e:
            self.settings_head.setText("")
            self.note.setText(f"Can't compare settings here: {e}. Update the tools, then try again.")
            self.table.hide()
            return
        self.result_data = res
        diff = res["differences"]
        if not res["a"] and not res["b"]:
            self.settings_head.setText("")
            self.note.setText("Neither run recorded its settings in a report, so they can't be compared. Runs of "
                              "this kind (or from an older version) don't record them.")
            self.table.hide()
            return
        self.table.show()
        for d in diff:
            r = self.table.rowCount()
            self.table.insertRow(r)
            for c, text in enumerate((d["key"], d["a_text"], d["b_text"])):
                self.table.setItem(r, c, QTableWidgetItem(text))
        if not diff:
            self.table.hide()
        self.settings_head.setText(_count_text(res))
        self.note.setText(_source_note(res))


def _count_text(res: dict) -> str:
    """How many settings differ (and how many are alike), or that none do, above the table."""
    n = len(res["differences"])
    if n:
        return f"<b>{n} setting{'s' if n != 1 else ''} differ</b>" + \
               (f"; {res['same']} recorded alike." if res["same"] else ".")
    return "<b>The two runs used the same recorded settings.</b>"


def _source_note(res: dict) -> str:
    """Where the settings come from, and which run's are shown as defaults when only one recorded them."""
    missing = [w for w, rep in (("this run", res["a"]), ("the other run", res["b"])) if not rep]
    return (("Only " + " and ".join(w for w in ("this run", "the other run") if w not in missing)
             + f" recorded its settings, so {missing[0]}'s are shown as defaults. ") if missing else
            "From the settings each run's report.json recorded: a finish's look options, and the "
            "settings a run changed from the tool's defaults.")
