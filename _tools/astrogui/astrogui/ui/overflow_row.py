"""A row of buttons that keeps to one line: those that don't fit go into a More button's menu, which is there only then (#1754)."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtWidgets import QMenu, QPushButton, QSizePolicy, QWidget

GAP = 6


class OverflowRow(QWidget):
    """Buttons side by side, in the order given; from the right, those that there is no room for are in **More** instead.

    Which buttons the row offers at all is `offer(button, on)`: whether one is hidden says only that it doesn't fit just now."""

    def __init__(self, *buttons: QPushButton, parent=None):
        super().__init__(parent)
        self.buttons = list(buttons)
        self._offered = set(buttons)
        for b in self.buttons:
            b.setParent(self)
        self.more = QPushButton("More", self)
        self.more.setToolTip("More to do with this run")
        self.menu = QMenu(self.more)
        self.menu.setToolTipsVisible(True)
        self.menu.aboutToShow.connect(self._fill)
        self.more.setMenu(self.menu)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)     # never makes the window wider
        self.arrange()

    def offer(self, button: QPushButton, on: bool) -> None:
        (self._offered.add if on else self._offered.discard)(button)
        self.arrange()

    def offers(self, button: QPushButton) -> bool:
        return button in self._offered

    def in_more(self) -> list[QPushButton]:
        """The buttons that are in the More menu now."""
        return [b for b in self.buttons if b in self._offered and b.isHidden()]

    def arrange(self) -> None:
        """Places what fits on the line, and hides the rest."""
        offered = [b for b in self.buttons if b in self._offered]
        widths = [b.sizeHint().width() for b in offered]
        fit = len(offered)
        if sum(widths) + GAP * (len(widths) - 1) > self.width():
            room = self.width() - self.more.sizeHint().width()
            fit = 0
            while fit < len(offered) and (room := room - widths[fit] - GAP) >= 0:
                fit += 1
        # a button that had the keyboard's focus and goes gives it to More, not to whatever comes next on the page
        had_focus = any(b.hasFocus() for b in offered[fit:])
        x, h = 0, self.sizeHint().height()
        for b in self.buttons:
            b.setVisible(b in offered[:fit])
        self.more.setVisible(fit < len(offered))
        for b in [*offered[:fit], *([self.more] if fit < len(offered) else [])]:
            b.setGeometry(x, 0, min(b.sizeHint().width(), max(self.width() - x, 1)), h)
            x += b.width() + GAP
        if had_focus:
            self.more.setFocus(Qt.FocusReason.OtherFocusReason)

    def _fill(self) -> None:
        self.menu.clear()
        for b in self.in_more():
            a = self.menu.addAction(b.icon(), b.text())
            a.setToolTip(b.toolTip())
            a.setEnabled(b.isEnabled())
            a.setCheckable(b.isCheckable())
            a.setChecked(b.isChecked())
            a.triggered.connect(lambda _on=False, b=b: b.click())

    def sizeHint(self) -> QSize:            # noqa: N802 (Qt name)
        offered = [b.sizeHint() for b in self.buttons if b in self._offered]
        return QSize(sum(s.width() for s in offered) + GAP * max(len(offered) - 1, 0),
                     max(s.height() for s in [self.more.sizeHint(), *offered]))

    def minimumSizeHint(self) -> QSize:     # noqa: N802
        return QSize(self.more.sizeHint().width(), self.sizeHint().height())

    def resizeEvent(self, ev) -> None:      # noqa: N802
        super().resizeEvent(ev)
        self.arrange()

    def event(self, ev) -> bool:
        # a button's words or the font changed, so its width may have
        if ev.type() in (QEvent.Type.LayoutRequest, QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self.arrange()
        return super().event(ev)
