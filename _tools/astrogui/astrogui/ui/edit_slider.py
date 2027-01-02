"""The Finish tab's slider: larger than the system's, it goes where you click, and its handle stays under the mouse
while the value takes the setting's steps."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import QSizePolicy, QSlider

from .common import DISABLED_TEXT, MUTED, PERIWINKLE, SURFACE

HEIGHT, HANDLE, GROOVE, MARK = 28, 20, 6, 14         # px: the slider, its round handle, the line that it runs on, the mark


class EditSlider(QSlider):
    """Horizontal, with a small mark at the value it began with."""

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.mark: int | None = None
        self._held: float | None = None     # where the mouse holds the handle (0..1), None when it doesn't
        self._grip = 0.0                    # how far from the handle's middle it was caught, px
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)          # (drawn again when the mouse comes and goes)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt name)
        return QSize(160, HEIGHT)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt name)
        return QSize(80, HEIGHT)

    def set_mark(self, value: int) -> None:
        self.mark = value
        self.update()

    # ------------------------------------------------------------------ places
    def _share(self, value: int) -> float:
        return (value - self.minimum()) / max(1, self.maximum() - self.minimum())

    def _x(self, share: float) -> float:
        """The handle's middle for a share (0..1) of the way."""
        return HANDLE / 2 + 1 + share * (self.width() - HANDLE - 2)

    def handle_x(self) -> float:
        return self._x(self._share(self.value()) if self._held is None else self._held)

    def _hold(self, x: float) -> None:
        """The handle's middle goes to x, and the value to the step nearest to it."""
        self._held = min(1.0, max(0.0, (x - self._x(0)) / max(1.0, self._x(1) - self._x(0))))
        self.setValue(self.minimum() + round(self._held * (self.maximum() - self.minimum())))
        self.update()

    # ------------------------------------------------------------------ the mouse
    def mousePressEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        if ev.button() != Qt.MouseButton.LeftButton:
            ev.ignore()
            return
        x = ev.position().x()
        off = x - self.handle_x()
        self._grip = off if abs(off) <= HANDLE / 2 else 0.0     # caught by the handle: it doesn't jump
        self.setSliderDown(True)
        self._hold(x - self._grip)
        ev.accept()

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        if self._held is not None:
            self._hold(ev.position().x() - self._grip)
            ev.accept()

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        if self._held is not None and ev.button() == Qt.MouseButton.LeftButton:
            self._let_go()
            ev.accept()

    def _let_go(self) -> None:
        self._held = None
        self.setSliderDown(False)
        self.update()                       # (the handle goes to its step)

    def hideEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        if self._held is not None:          # hidden while it is held: no release will come
            self._let_go()
        super().hideEvent(ev)

    # ------------------------------------------------------------------ drawing
    def paintEvent(self, _ev) -> None:  # noqa: N802 (Qt name)
        on, mid, x = self.isEnabled(), self.height() / 2, self.handle_x()
        fill = self.palette().color(QPalette.ColorGroup.Normal if on else QPalette.ColorGroup.Disabled, QPalette.ColorRole.Highlight)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        line = QRectF(self._x(0) - GROOVE / 2, mid - GROOVE / 2, self._x(1) - self._x(0) + GROOVE, GROOVE)
        p.setBrush(QColor(SURFACE["border" if on else "button"]))
        p.drawRoundedRect(line, GROOVE / 2, GROOVE / 2)
        p.setBrush(fill)
        p.drawRoundedRect(QRectF(line.left(), line.top(), x - line.left(), GROOVE), GROOVE / 2, GROOVE / 2)
        if self.mark is not None:
            at = self._x(self._share(self.mark))
            p.setPen(QPen(QColor(MUTED if on else SURFACE["border"]), 2))
            p.drawLine(QPointF(at, mid - MARK / 2), QPointF(at, mid + MARK / 2))         # (the handle covers it)
        lit = on and (self.isSliderDown() or self.underMouse())
        p.setPen(QPen(self.palette().color(QPalette.ColorRole.Text if lit else QPalette.ColorRole.Window), 2))
        p.setBrush(QColor(PERIWINKLE if on else DISABLED_TEXT))
        p.drawEllipse(QPointF(x, mid), HANDLE / 2 - 1, HANDLE / 2 - 1)
