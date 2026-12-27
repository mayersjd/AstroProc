"""Night mode (#1253): the whole window in dim red on black, for the telescope, where a normal window undoes
the eyes' adaptation to the dark. View ▸ Night mode (Ctrl+Shift+N) turns it on; it is off at each start.

Every pixel AstroProc draws becomes red only, as bright as the grey of its normal colour (Qt's qGray, the same
weights as its grey conversion) times NIGHT_RED / 255, so pictures, icons and charts follow as well as text:

- the inside of every window (the main window's parts, each dialog's contents, a combo box's list) is drawn
  through RedFilter, a graphics effect, since Qt doesn't draw an effect set on a window itself;
- what a window draws outside them (its margins, menus, tooltips) comes from the palette and the stylesheet,
  each colour mapped the same way, and menus show no icons meanwhile.

Turning it off takes away only the effects it set and puts back the palette, stylesheet and menu icons it
found, so the window is exactly as before. The title bar and the system's own file pickers aren't AstroProc's
to draw and stay as they are."""
from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QObject, QPoint, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPalette, QTransform, qGray
from PySide6.QtWidgets import QApplication, QGraphicsEffect, QToolTip, QWidget

from .common import NIGHT_RED

_HEX = re.compile(r"#([0-9a-fA-F]{6})\b")
_NAMED = re.compile(r"(?<=[:\s])(white|black)\b")


def red_of(c: QColor) -> QColor:
    """A colour in night mode: red only, from its grey; the alpha kept."""
    r = round(qGray(c.red(), c.green(), c.blue()) * NIGHT_RED / 255)
    return QColor(r, 0, 0, c.alpha())


def red_palette(p: QPalette) -> QPalette:
    out = QPalette(p)
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive, QPalette.ColorGroup.Disabled):
        for role in QPalette.ColorRole:
            if role == QPalette.ColorRole.NColorRoles:
                continue
            out.setColor(group, role, red_of(p.color(group, role)))
    return out


def red_style(sheet: str) -> str:
    """A stylesheet with each hex colour (#rrggbb) and white or black mapped by red_of."""
    def hexed(m):
        return red_of(QColor("#" + m.group(1))).name()
    return _NAMED.sub(lambda m: red_of(QColor(m.group(1))).name(), _HEX.sub(hexed, sheet))


class RedFilter(QGraphicsEffect):
    """Draws its widget (and everything inside it) in red only: grey, then multiplied by (NIGHT_RED, 0, 0)."""

    def draw(self, painter: QPainter) -> None:     # noqa: D102  (Qt's method)
        offset = QPoint()
        pm = self.sourcePixmap(Qt.CoordinateSystem.DeviceCoordinates, offset,
                               QGraphicsEffect.PixmapPadMode.NoPad)
        if pm.isNull():
            return
        img = pm.toImage()
        red = img.convertToFormat(QImage.Format.Format_Grayscale8).convertToFormat(
            QImage.Format.Format_ARGB32_Premultiplied)
        q = QPainter(red)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
        q.fillRect(red.rect(), QColor(NIGHT_RED, 0, 0))
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        q.drawImage(0, 0, img)          # keep the widget's own transparency
        q.end()
        red.setDevicePixelRatio(img.devicePixelRatio())
        painter.save()
        painter.setWorldTransform(QTransform())
        painter.drawImage(offset, red)
        painter.restore()


class NightMode(QObject):
    """Turns night mode on and off for the whole application, and covers windows opened while it is on."""

    def __init__(self, app: QApplication):
        super().__init__(app)
        self.app = app
        self.on = False
        self._saved: tuple | None = None
        self._covered: list = []          # (widget, its effect) that this set

    def set_on(self, on: bool) -> None:
        on = bool(on)
        if on == self.on:
            return
        self.on = on
        app = self.app
        if on:
            self._saved = (QPalette(app.palette()), app.styleSheet(), QPalette(QToolTip.palette()),
                           app.testAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus))
            app.setPalette(red_palette(app.palette()))
            QToolTip.setPalette(red_palette(QToolTip.palette()))
            app.setStyleSheet(red_style(app.styleSheet()))
            app.setAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus, True)
            app.installEventFilter(self)
            for w in app.topLevelWidgets():
                if w.isVisible():
                    self.cover(w)
        else:
            app.removeEventFilter(self)
            for w, eff in self._covered:
                try:
                    if w.graphicsEffect() is eff:
                        w.setGraphicsEffect(None)
                except RuntimeError:        # the widget has gone
                    pass
            self._covered = []
            pal, sheet, tip, no_icons = self._saved
            app.setPalette(pal)
            app.setStyleSheet(sheet)
            QToolTip.setPalette(tip)
            app.setAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus, no_icons)
            self._saved = None

    def toggle(self) -> bool:
        self.set_on(not self.on)
        return self.on

    def cover(self, window: QWidget) -> None:
        """Put the red filter on each part directly inside a window."""
        for child in window.children():
            self._cover_one(child)

    def _cover_one(self, child) -> None:
        if not isinstance(child, QWidget) or child.isWindow() or child.graphicsEffect() is not None:
            return          # a window is covered on its own; an effect of the window's own is left alone
        eff = RedFilter(child)
        child.setGraphicsEffect(eff)
        self._covered.append((child, eff))

    def eventFilter(self, obj, ev) -> bool:      # noqa: N802 (Qt name)
        t = ev.type()
        if t == QEvent.Type.Show and isinstance(obj, QWidget) and obj.isWindow():
            self.cover(obj)
        elif t == QEvent.Type.ChildPolished and isinstance(obj, QWidget) and obj.isWindow():
            self._cover_one(ev.child())
        return False
