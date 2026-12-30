"""The Finish tab's page of sliders: a finished picture and the settings that make its look, as sliders. The tool draws
the picture again from the half-size copy that its finish kept (its `adjust` command, through core/live.py), so a
change shows at once and nothing in the library is written. Which sliders there are comes from the tool."""
from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QEvent, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFrame, QGraphicsScene, QGraphicsView, QGroupBox,
                               QHBoxLayout, QPushButton, QScrollArea, QSlider, QSplitter, QVBoxLayout, QWidget)

from ..core import adjusting, settinglimits
from ..core.live import LiveClient
from . import look
from .common import NIGHT_NOTE, ElidedLabel, FlowLayout, WrapLabel, muted, relax_combo, set_applies
from .file_viewer import ZoomView
from .settings_panel import setting_label

WAIT_MS = 40              # a slider's moves within this time are drawn as one
BUSY_MS = 800             # a drawing that takes longer says that it is under way
STEP_MS = 700             # ... and within this time of each other, one step for Undo
OWN_VALUE = "This is the run's own value."
UNDO_KEYS, REDO_KEYS = ("Ctrl+Z",), ("Ctrl+Shift+Z", "Ctrl+Y")
PREVIEW = ("A preview at half the picture's size: its finest detail and its noise can differ a little from the full "
           "picture's. Your pictures stay as they are.")


class PictureView(ZoomView):
    """The preview, in the full picture's coordinates whatever size it was drawn at: the wheel zooms, a drag pans, and
    until then it fills the room."""
    zoomed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setMinimumSize(200, 150)
        self.item = self.scene().addPixmap(QPixmap())
        self.item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.full = (0, 0)
        self.fitted = True

    def open(self, full: tuple[int, int]) -> None:
        """A new picture, `full` wide and high at its full size: nothing shows until it is drawn."""
        self.full, self.fitted = full, True
        self.item.setPixmap(QPixmap())
        self.scene().setSceneRect(QRectF(0, 0, *full))
        self.fit()

    def show_picture(self, img: QImage) -> None:
        self.item.setPixmap(QPixmap.fromImage(img))
        if not img.isNull():
            self.item.setScale(self.full[0] / img.width())

    def fit(self) -> None:
        self.fitted = True
        self.resetTransform()
        self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
        self.zoomed.emit()

    def pixels(self) -> int:
        """How many screen pixels the whole picture is wide at this zoom."""
        return max(1, round(self.full[0] * self.transform().m11() * self.devicePixelRatioF()))

    def wheelEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        super().wheelEvent(ev)
        self.fitted = False
        self.zoomed.emit()

    def resizeEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        super().resizeEvent(ev)
        if self.fitted and self.full[0]:
            self.fit()


class NumberBox(QDoubleSpinBox):
    """A number box that leaves Undo and Redo to the page: its own would only take back what was typed."""

    def __init__(self, parent=None):
        super().__init__(parent)
        for w in (self.lineEdit(), self):       # (the box hands the key to its line again)
            w.installEventFilter(self)

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802 (Qt name)
        if ev.type() == QEvent.Type.ShortcutOverride and \
                (ev.matches(QKeySequence.StandardKey.Undo) or ev.matches(QKeySequence.StandardKey.Redo)):
            ev.ignore()
            return True
        return super().eventFilter(obj, ev)


class EditRow(QWidget):
    """One edit: its name, its value, a button back to the run's value and, for a number, a slider."""
    changed = Signal()

    def __init__(self, edit: dict, parent=None):
        super().__init__(parent)
        self.edit, self.key, self.start = edit, edit["key"], edit["value"]
        self.slow = bool(edit.get("slow"))              # drawn only once Apply is pressed
        self.applied = self.start
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        head = QHBoxLayout()
        self.name = ElidedLabel(edit["label"], min_width=60)
        head.addWidget(self.name, 1)
        lay.addLayout(head)
        self.slider = self.number = self.choice = self.tick = None
        if edit["type"] == "bool":
            self.tick = QCheckBox()
            self.tick.toggled.connect(lambda _on: self._moved())
            field = self.tick
        elif edit.get("choices"):
            self.choice = relax_combo(QComboBox(), 10)
            words = edit.get("words") or {}
            for c in edit["choices"]:
                self.choice.addItem(words.get(str(c), str(c)), c)
            self.choice.currentIndexChanged.connect(lambda _i: self._moved())
            field = self.choice
        else:
            field = self._number(lay)
        head.addWidget(field)
        self.reset = QPushButton()
        look.decorate(self.reset, "reload", "", "↺")
        self.reset.setAccessibleName(f"{edit['label']}: back to this run's value")
        self.reset.setToolTip(f"Back to this run's value ({self.text(self.start)})")
        self.reset.setMaximumWidth(30)
        self.reset.clicked.connect(lambda: self.set_value(self.start))
        head.addWidget(self.reset)
        for w in (self.name, field, self.slider):
            if w is not None:
                w.setToolTip(f"{edit['help']}.\nSetting: {self.key}")
        self.set_value(self.start, quiet=True)

    def _number(self, lay: QVBoxLayout) -> NumberBox:
        self.lo, hi, self.step = adjusting.steps(self.edit)
        n = max(1, math.ceil((hi - self.lo) / self.step - 1e-6))        # (the last step may be a shorter one)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, n)
        self.slider.setPageStep(max(1, n // 10))
        self.slider.valueChanged.connect(lambda i: self.number.setValue(min(hi, self.lo + i * self.step)))
        lay.addWidget(self.slider)
        self.number = NumberBox()
        self.number.setDecimals(0 if self.edit["type"] == "int" else adjusting.decimals(self.step, self.start or 0))
        self.number.setRange(self.lo, hi)
        self.number.setSingleStep(self.step)
        self.number.setKeyboardTracking(False)
        unit = self.edit.get("unit")
        self.number.setSuffix(f" {unit}" if unit else "")
        self.number.valueChanged.connect(lambda _v: self._moved())
        return self.number

    def text(self, value) -> str:
        words = self.edit.get("words") or {}
        return "Yes" if value is True else "No" if value is False else words.get(str(value), str(value))

    def value(self):
        if self.tick is not None:
            return self.tick.isChecked()
        if self.choice is not None:
            return self.choice.currentData()
        v = self.number.value()
        if isinstance(self.start, (int, float)) and abs(v - self.start) < 0.51 * 10 ** -self.number.decimals():
            return self.start                    # as the run had it, with every decimal that the box doesn't show
        return int(round(v)) if self.edit["type"] == "int" else round(v, 6)

    def drawn_value(self):
        """The value that the picture has: a slow one's changes only with Apply."""
        return self.applied if self.slow else self.value()

    def apply(self) -> None:
        self.applied = self.value()

    def set_value(self, value, quiet: bool = False) -> None:
        """Show value; quiet: without saying that it changed."""
        self.blockSignals(quiet)
        if self.tick is not None:
            self.tick.setChecked(bool(value))
        elif self.choice is not None:
            self.choice.setCurrentIndex(max(0, self.choice.findData(value)))
        elif value is not None:
            self.number.setValue(float(value))
        self._moved()
        self.blockSignals(False)

    def _moved(self) -> None:
        if self.slider is not None:
            self.slider.blockSignals(True)
            self.slider.setValue(round((self.number.value() - self.lo) / self.step))
            self.slider.blockSignals(False)
        same = self.value() == self.start
        font = self.name.font()
        font.setBold(not same)
        self.name.setFont(font)
        set_applies(self.reset, not same, OWN_VALUE)
        self.changed.emit()


class AdjustPage(QWidget):
    closed = Signal()                         # Back
    _message = Signal(object)
    _exited = Signal(int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tools_dir: Path | None = None
        self.client: LiveClient | None = None
        self.tool = None
        self.run_folder: Path | None = None
        self.opened: dict = {}                # what the tool said about the picture that is open
        self.rows: list[EditRow] = []
        self.groups: list[tuple[list[str], list[EditRow]]] = []        # (the looks that they change, their rows)
        self.applies: list[tuple[QPushButton, list[EditRow]]] = []      # each Apply and the slow rows that it is for
        self.keep: dict = {}                  # changes to put back once the picture is open (Try again)
        self.opening: int | None = None       # the request that opens a picture
        self.waiting: tuple | None = None     # the drawing not back yet: (id, look, changes, width, only to compare)
        self.shown: tuple | None = None       # the one on show: (look, changes, width)
        self.runs_own: dict[tuple, QImage] = {}       # (look, width) -> as the run made it
        self.picture = QImage()
        self._message.connect(self._on_message)
        self._exited.connect(self._on_exit)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(WAIT_MS)
        self.timer.timeout.connect(self._draw)
        self.busy_timer = QTimer(self)
        self.busy_timer.setSingleShot(True)
        self.busy_timer.setInterval(BUSY_MS)
        self.busy_timer.timeout.connect(lambda: self.status.setText("Drawing the picture…"))
        self.history = adjusting.History()
        self.moving = ""                      # the slider whose moves are one step so far, "" for none
        self.step_timer = QTimer(self)
        self.step_timer.setSingleShot(True)
        self.step_timer.setInterval(STEP_MS)
        self.step_timer.timeout.connect(self._step_ends)

        lay = QVBoxLayout(self)
        self.night_lab = muted(NIGHT_NOTE)
        self.night_lab.hide()
        lay.addWidget(self.night_lab)
        top = FlowLayout()
        self.back = QPushButton("Back to the list")
        ic = look.icon("left")
        if ic is not None:
            self.back.setIcon(ic)
        self.back.setToolTip("Close this page. What you changed here isn't kept.")
        self.back.clicked.connect(self.closed.emit)
        top.addWidget(self.back)
        self.head = ElidedLabel(min_width=80, hint_cap=480)
        top.addWidget(self.head, 1)
        self.folder_box = relax_combo(QComboBox(), 14)
        self.folder_box.setToolTip("Which of the run's pictures: a run can have one for each telescope or lens")
        self.folder_box.currentIndexChanged.connect(lambda _i: self._open())
        top.addWidget(self.folder_box)
        self.look_box = relax_combo(QComboBox(), 14)
        self.look_box.setToolTip("Which look of the picture to see")
        self.look_box.currentIndexChanged.connect(lambda _i: self._look_changed())
        top.addWidget(self.look_box)
        self.before = QPushButton("Show before")
        self.before.setCheckable(True)
        self.before.setToolTip("Show the picture as the run made it; press it again for yours")
        self.before.toggled.connect(self._before_toggled)
        top.addWidget(self.before)
        self.undo_btn, self.redo_btn = QPushButton("Undo"), QPushButton("Redo")
        for b, fn, keys in ((self.undo_btn, self.undo, UNDO_KEYS), (self.redo_btn, self.redo, REDO_KEYS)):
            b.clicked.connect(fn)
            b.setToolTip(f"{'Take back your last change' if b is self.undo_btn else 'Make it again'} ({keys[0]})")
            for k in keys:
                sc = QShortcut(QKeySequence(k), self, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
                sc.activated.connect(b.click)
            top.addWidget(b)
        self.fit_btn = QPushButton("Fit")
        self.fit_btn.setToolTip("The whole picture in the room there is. The wheel zooms, and a drag moves it.")
        self.fit_btn.clicked.connect(lambda: self.view.fit())
        top.addWidget(self.fit_btn)
        self.reset_btn = QPushButton("Reset all")
        self.reset_btn.setToolTip("Put every slider back to what this run used")
        self.reset_btn.clicked.connect(self.reset)
        top.addWidget(self.reset_btn)
        lay.addLayout(top)

        self.failed = QFrame()
        self.failed.setObjectName("errorbanner")
        fl = QHBoxLayout(self.failed)
        self.failed_lab = WrapLabel()
        fl.addWidget(self.failed_lab, 1)
        self.again = QPushButton("Try again")
        self.again.clicked.connect(self.start)
        fl.addWidget(self.again)
        self.failed.hide()
        lay.addWidget(self.failed)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        self.view = PictureView()
        self.view.zoomed.connect(self.timer.start)
        split.addWidget(self.view)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setMinimumWidth(240)
        split.addWidget(self.scroll)
        split.setStretchFactor(0, 1)
        split.setSizes([800, 320])
        lay.addWidget(split, 1)
        self.status = muted(PREVIEW)
        lay.addWidget(self.status)
        self._ready(False)

    # ------------------------------------------------------------------ opening a run
    def open_run(self, run_folder: Path, title: str, tool, library: str, tools_dir) -> None:
        """The run's finished pictures; the tool's process starts, and answers when it is ready."""
        self.run_folder, self.tool, self.library, self.tools_dir = Path(run_folder), tool, library, tools_dir
        self.head.setText(title)
        self.folder_box.blockSignals(True)
        self.folder_box.clear()
        for f in adjusting.kept_folders(self.run_folder):
            self.folder_box.addItem(adjusting.name_of(f, self.run_folder), str(f))
        self.folder_box.blockSignals(False)
        self.rows, self.groups, self.applies, self.opened = [], [], [], {}
        self._new_history()
        self.scroll.setWidget(QWidget())
        self.picture = QImage()
        self.view.show_picture(self.picture)        # (not the last run's while this one opens)
        self.start()

    def _new_history(self) -> None:
        self.history = adjusting.History()
        self._step_over()
        self.before.setChecked(False)

    def start(self) -> None:
        self.stop()
        self.keep = self.changes()
        self.failed.hide()
        self._ready(False)
        self.status.setText("Opening the picture…")
        self.client = LiveClient(self.tool, self.library, None, self._message.emit,
                                 lambda code, err: self._exited.emit(code, err))
        try:
            self.client.start()
        except OSError as e:
            self._fail(f"{self.tool.title} couldn't start: {e}. Check setup (Tools menu) says what is missing.")

    def stop(self) -> None:
        """End the tool's process (leaving the page, or AstroProc closing)."""
        self.timer.stop()
        self._not_busy()
        client, self.client = self.client, None
        self.waiting = None
        if client is not None:
            client.on_exit = None
            client.stop()

    def _not_busy(self) -> None:
        self.busy_timer.stop()
        self.status.setText(PREVIEW)

    def _open(self) -> None:
        folder = self.folder_box.currentData()
        if self.client is None or not folder:
            return
        self.waiting = self.shown = None
        self.runs_own = {}
        self.opened = {}
        if not self.keep:
            self._new_history()
        self._ready(False)
        self.opening = self.client.send("open", folder=folder)

    def _ready(self, on: bool) -> None:
        why = "" if on else "The picture isn't open yet."
        set_applies(self.folder_box, self.folder_box.count() > 1, "This run has pictures of one kind only.")
        for w in (self.look_box, self.before, self.fit_btn, self.reset_btn, self.undo_btn, self.redo_btn, self.scroll):
            set_applies(w, on, why)

    def _fill(self, res: dict) -> None:
        """The looks and the sliders that the tool names."""
        self.opened = res
        keep = self.look_box.currentData()
        self.look_box.blockSignals(True)
        self.look_box.clear()
        for lk in res["looks"]:
            self.look_box.addItem(lk["title"] if lk["made"] else f"{lk['title']} (not made by the run)", lk["name"])
        self.look_box.setCurrentIndex(max(0, self.look_box.findData(keep)))
        self.look_box.blockSignals(False)
        body = QWidget()
        bl = QVBoxLayout(body)
        self.rows, self.groups, self.applies = [], [], []
        for g in res["groups"]:
            box = QGroupBox(g["title"])
            gl = QVBoxLayout(box)
            if g.get("text"):
                gl.addWidget(muted(g["text"]))
            for e in g["edits"]:
                row = EditRow(e)
                row.changed.connect(lambda key=row.key: self._edited(key))
                gl.addWidget(row)
                self.rows.append(row)
            slow = [r for r in self.rows[-len(g["edits"]):] if r.slow]
            if slow:
                b = QPushButton("Apply")
                b.setToolTip("Draw the picture with this. It can take a while.")
                b.clicked.connect(lambda _on=False, rows=slow: self._apply(rows))
                gl.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)
                self.applies.append((b, slow))
            bl.addWidget(box)
            self.groups.append((g["looks"], self.rows[-len(g["edits"]):]))
        bl.addStretch(1)
        for r in self.rows:
            if r.key in self.keep:
                r.set_value(self.keep[r.key], quiet=True)
                r.apply()
        self.keep = {}
        self.scroll.setWidget(body)
        self._ready(True)
        self._grey()
        self.status.setText(PREVIEW)
        self.view.open(tuple(res["size"]))

    # ------------------------------------------------------------------ editing
    def values(self) -> dict:
        return {r.key: r.drawn_value() for r in self.rows}

    def changes(self) -> dict:
        """The settings that differ from the run's."""
        return adjusting.changes(self.values(), {r.key: r.start for r in self.rows})

    def look(self) -> str:
        return self.look_box.currentData() or ""

    def _set_changes(self, changes: dict) -> None:
        """The run's own values, but for these."""
        for r in self.rows:
            r.set_value(changes.get(r.key, r.start), quiet=True)
            r.apply()

    def reset(self) -> None:
        self._set_changes({})
        self._edited()

    def _apply(self, rows: list[EditRow]) -> None:
        """Draw what the slow settings of a group say now."""
        for r in rows:
            r.apply()
        self._edited()

    def undo(self) -> None:
        self._go(self.history.undo)

    def redo(self) -> None:
        self._go(self.history.redo)

    def _go(self, where) -> None:
        self._step_over()
        self._set_changes(where())
        self._show_change()

    def _step_ends(self) -> None:
        """No move for a while: the next one is a new step, unless the slider is still held."""
        if any(r.key == self.moving and r.slider is not None and r.slider.isSliderDown() for r in self.rows):
            self.step_timer.start()
        else:
            self._step_over()

    def _step_over(self) -> None:
        self.step_timer.stop()
        self.moving = ""

    def _edited(self, key: str = "") -> None:
        """Something moved: a step of its own for Undo, or more of the last one when its slider is still moving."""
        if any(r.key == key and r.slow for r in self.rows):
            self._grey()                            # (it waits for Apply)
            return
        self.history.record(self.changes(), join=bool(key) and key == self.moving)
        self.moving = key
        self._show_change()
        self.step_timer.start()

    def _show_change(self) -> None:
        self.before.setChecked(False)               # (a change shows, also while the run's own was on show)
        self._grey()
        self.timer.start()

    def _look_changed(self) -> None:
        self._grey()
        self.timer.start()

    def _grey(self) -> None:
        """Grey what does nothing for this look or with the other sliders as they are, and say why."""
        names = {lk["name"]: lk["title"] for lk in self.opened.get("looks", [])}
        labels = {r.key: r.edit["label"] for r in self.rows}
        now = {**self.opened.get("settings", {}), **self.values()}
        idle = {}
        if self.tools_dir is not None:
            idle, _odd = settinglimits.notes(self.tools_dir, [r.edit for r in self.rows], now, 
                                             lambda k: labels.get(k) or setting_label(k.partition(".")[2]))
        for looks, rows in self.groups:
            other = "" if not looks or self.look() in looks else \
                f"Only for the look {' or '.join(names.get(k, k) for k in looks)}."
            for r in rows:
                why = other or idle.get(r.key, "")
                set_applies(r, not why, why)
                if not why:                         # (that gave the row's own button its first tooltip back)
                    set_applies(r.reset, r.value() != r.start, OWN_VALUE)
        set_applies(self.reset_btn, bool(self.changes()), "Every slider is where the run had it.")
        for b, rows in self.applies:
            set_applies(b, any(r.isEnabled() and r.value() != r.applied for r in rows), "Nothing here has changed since it was drawn.")
        set_applies(self.undo_btn, self.history.can_undo(), "Nothing to take back.")
        set_applies(self.redo_btn, self.history.can_redo(), "Nothing to make again.")

    # ------------------------------------------------------------------ drawing
    def _width(self) -> int:
        """How wide to draw: as wide as it shows, at most the half size that the tool has."""
        return min(self.view.pixels(), round(self.opened["size"][0] * self.opened["scale"]))

    def _draw(self) -> None:
        """Ask for the picture as the sliders say, unless it is on show; one at a time, the newest next."""
        if self.client is None or not self.opened or self.waiting is not None:
            return
        want = (self.look(), self.changes(), self._width())
        if want != self.shown:
            self._send(*want)

    def _send(self, lk: str, changes: dict, width: int, compare: bool = False) -> None:
        self.busy_timer.start()
        self.waiting = (self.client.send("draw", look=lk, set=changes, width=width), lk, changes, width, compare)

    def _before_toggled(self, on: bool) -> None:
        if on:
            self._show_before()
        else:
            self._show_now()

    def _show_before(self) -> None:
        if not self.opened:
            return
        key = (self.look(), self._width())
        if key in self.runs_own:
            self.view.show_picture(self.runs_own[key])
        elif self.waiting is None and self.client is not None:
            self._send(self.look(), {}, key[1], compare=True)

    def _show_now(self) -> None:
        self.view.show_picture(self.picture)
        self._draw()

    # ------------------------------------------------------------------ answers
    def _on_message(self, msg: dict) -> None:
        if self.client is None:
            return                                  # an answer that came after the page closed
        if msg.get("event") == "ready":
            self._open()
        elif msg.get("event") == "error":
            self._fail(f"The preview couldn't start: {msg.get('message')}")
        elif self.opening is not None and msg.get("id") == self.opening:
            self.opening = None
            if msg.get("ok"):
                self._fill(msg["result"])
            else:
                self._fail(f"The picture couldn't be opened: {msg.get('error')}")
        elif self.waiting is not None and msg.get("id") == self.waiting[0]:
            self._drawn(msg)

    def _drawn(self, msg: dict) -> None:
        _id, lk, changes, width, compare = self.waiting
        self.waiting = None
        self._not_busy()
        img = QImage(msg["result"]["image"]) if msg.get("ok") else QImage()
        if not compare:
            self.shown = (lk, changes, width)       # (one that failed isn't asked for again until something changes)
        if img.isNull():
            self._fail(f"The picture couldn't be drawn: {msg.get('error') or 'its file could not be read'}")
            return
        self.failed.hide()
        if not changes:                             # as the run made it: kept for the comparison, at this size only
            self.runs_own = {**{k: v for k, v in self.runs_own.items() if k[1] == width}, (lk, width): img}
        if not compare:
            self.picture = img
        held = self.before.isChecked()
        if held == compare or (held and not changes):
            self.view.show_picture(img)
        if held:
            self._show_before()
        else:
            self._draw()

    def _fail(self, text: str) -> None:
        self.failed_lab.setText(text)
        self.failed.show()
        self.status.setText(PREVIEW)

    def _on_exit(self, code: int, err: str) -> None:
        if self.client is None:
            return
        self.client = None
        self.waiting = None
        self._not_busy()
        self._ready(False)
        tail = err.strip().splitlines()[-1] if err.strip() else ""
        self._fail(f"The preview stopped (exit {code}){': ' + tail if tail else ''}. Your pictures are untouched; press "
                   "Try again.")
