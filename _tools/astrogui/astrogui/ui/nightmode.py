"""Night mode (#1253): the whole window in red on black, for the telescope, where a normal window undoes
the eyes' adaptation to the dark. View ▸ Night mode (Ctrl+Shift+N) turns it on; it is off at each start.

Every pixel AstroProc draws becomes red only: the grey of its normal colour (Qt's qGray, the same weights as its
grey conversion), taken through common.NIGHT_CURVE, so pictures, icons and charts follow as well as text. Each
pixel is mapped once, in one of two places (#1550: mapping twice made the text all but black):

- the inside of every window (the main window's parts, each dialog's contents, a combo box's list) is drawn
  in its normal colours, then through RedFilter, a graphics effect, since Qt doesn't draw an effect set on a
  window itself;
- what a window draws outside them (its margins, tooltips) comes from a palette of its own, mapped the same way,
  for the classes that are only ever windows (WINDOW_CLASSES), and from the tooltip rule of the stylesheet. A
  menu, and a list that is a window itself (the suggestions under a field), gets such a palette when it shows,
  and no filter inside. Not by class for menus: Qt draws a combo box's list with the menus' palette. Menus show no icons meanwhile. The application's own palette and stylesheet keep normal
  colours, with the few changes the curve needs (NIGHT_FIELD, NIGHT_RING, NIGHT_STYLE).

Turning it off takes away only the effects it set and puts back the palette, stylesheet and menu icons it
found, so the window is exactly as before. The title bar and the system's own file pickers aren't AstroProc's
to draw and stay as they are."""
from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QObject, QPoint, Qt
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPalette, QTransform, qGray, qRgb
from PySide6.QtWidgets import QAbstractItemView, QApplication, QGraphicsEffect, QMenu, QToolTip, QWidget

from .common import MUTED, NIGHT_CURVE, NIGHT_FIELD, NIGHT_RING, NIGHT_SHORTCUT, NIGHT_STYLE

_HEX = re.compile(r"#([0-9a-fA-F]{6})\b")
_NAMED = re.compile(r"(?<=[:\s])(white|black)\b")
_TOOLTIP = re.compile(r"QToolTip\s*\{[^}]*\}")
# Qt's classes that are always a window, never a part of one: a palette set for them reaches nothing inside
WINDOW_CLASSES = ("QMainWindow", "QDialog", "QComboBoxPrivateContainer", "QCalendarPopup")
FIELD_CLASSES = ("QLineEdit", "QAbstractSpinBox")
_MARK = "astroprocNight"                    # the property of one that has the red palette
PAINTED = (QMenu, QAbstractItemView)        # windows that draw their content themselves, from their palette


def _curve(grey: int) -> int:
    """NIGHT_CURVE at a grey, straight between its points."""
    for (x0, y0), (x1, y1) in zip(NIGHT_CURVE, NIGHT_CURVE[1:], strict=False):
        if grey <= x1:
            return round(y0 + (y1 - y0) * (grey - x0) / (x1 - x0))
    return NIGHT_CURVE[-1][1]


RED = tuple(_curve(g) for g in range(256))          # the red of each grey
_RED_TABLE = [qRgb(r, 0, 0) for r in RED]


def red_of(c: QColor) -> QColor:
    """A colour in night mode: red only, from its grey by the curve; the alpha kept."""
    return QColor(RED[qGray(c.red(), c.green(), c.blue())], 0, 0, c.alpha())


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
    """Draws its widget (and everything inside it) in red only: each pixel's grey, looked up in RED."""

    def draw(self, painter: QPainter) -> None:     # noqa: D102  (Qt's method)
        offset = QPoint()
        pm = self.sourcePixmap(Qt.CoordinateSystem.DeviceCoordinates, offset,
                               QGraphicsEffect.PixmapPadMode.NoPad)
        if pm.isNull():
            return
        img = pm.toImage()
        # through ARGB32, so a half-transparent pixel's grey is its colour's, not that times its transparency
        grey = img.convertToFormat(QImage.Format.Format_ARGB32).convertToFormat(QImage.Format.Format_Grayscale8)
        grey.reinterpretAsFormat(QImage.Format.Format_Indexed8)
        grey.setColorTable(_RED_TABLE)
        red = grey.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        q = QPainter(red)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        q.drawImage(0, 0, img)          # keep the widget's own transparency
        q.end()
        red.setDevicePixelRatio(img.devicePixelRatio())
        painter.save()
        painter.setWorldTransform(QTransform())
        painter.drawImage(offset, red)
        painter.restore()


class NightKey(QObject):
    """Night mode's keys in every window (#1551). The shortcut of the View menu's item works in the main window
    only, and not at all while a dialog that has to be answered is open. A key that no shortcut took comes to the
    window in front as a key press, so in the main window this never sees the shortcut, and nothing happens twice."""

    def __init__(self, window: QWidget, toggle):
        super().__init__(window)
        self._toggle = toggle
        self._keys = QKeySequence(NIGHT_SHORTCUT)
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, obj, ev) -> bool:      # noqa: N802 (Qt name)
        if ev.type() != QEvent.Type.KeyPress or not isinstance(obj, QWidget) or \
                QKeySequence(ev.keyCombination()) != self._keys:
            return False
        if not ev.isAutoRepeat():       # held down, it would go on and off
            self._toggle()
        return True


class NightMode(QObject):
    """Turns night mode on and off for the whole application, and covers windows opened while it is on."""

    def __init__(self, app: QApplication):
        super().__init__(app)
        self.app = app
        self.on = False
        self._saved: tuple | None = None
        self._covered: list = []          # (widget, its effect) that this set
        self._red: QPalette | None = None
        self._painted: list = []          # (menu or list or its viewport, the palette of its own it had, or None)

    def set_on(self, on: bool) -> None:
        on = bool(on)
        if on == self.on:
            return
        self.on = on
        app = self.app
        if on:
            self._saved = (QPalette(app.palette()), app.styleSheet(), QPalette(QToolTip.palette()),
                           app.testAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus))
            red, field = red_palette(app.palette()), QPalette(app.palette())
            field.setColor(QPalette.ColorRole.Base, QColor(NIGHT_FIELD))
            field.setColor(QPalette.ColorRole.PlaceholderText, QColor(MUTED))
            slider = QPalette(app.palette())        # its handle is drawn in the button colour: too faint in red
            slider.setColor(QPalette.ColorRole.Button, QColor(MUTED))
            self._red = red
            for names, pal in ((WINDOW_CLASSES, red), (FIELD_CLASSES, field), (("QSlider",), slider)):
                for name in names:
                    app.setPalette(pal, name)
            for name, (usual, greyed) in NIGHT_RING.items():
                ring = QPalette(app.palette())
                ring.setColor(QPalette.ColorRole.Window, QColor(usual))
                ring.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Window, QColor(greyed))
                app.setPalette(ring, name)
            QToolTip.setPalette(red_palette(QToolTip.palette()))
            app.setStyleSheet(_TOOLTIP.sub(lambda m: red_style(m.group(0)), app.styleSheet()) + NIGHT_STYLE)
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
            for w, had in self._painted:
                try:
                    w.setPalette(had or QPalette())
                    w.setProperty(_MARK, None)
                except RuntimeError:
                    pass
            self._painted = []
            pal, sheet, tip, no_icons = self._saved
            # Qt forgets the palettes of single classes when the application's changes, and only then
            app.setPalette(red_palette(pal))
            app.setPalette(pal)
            app.setStyleSheet(sheet)
            QToolTip.setPalette(tip)
            app.setAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus, no_icons)
            self._saved = None

    def toggle(self) -> bool:
        self.set_on(not self.on)
        return self.on

    def cover(self, window: QWidget) -> None:
        """Put the red filter on each part directly inside a window; a menu or a list gets the red palette."""
        if isinstance(window, PAINTED):
            # a list's own palette doesn't reach its viewport, which draws the background
            for part in [window] + ([window.viewport()] if isinstance(window, QAbstractItemView) else []):
                if not part.property(_MARK):    # Python's object for one of Qt's own isn't always the same one
                    own = part.testAttribute(Qt.WidgetAttribute.WA_SetPalette)
                    self._painted.append((part, QPalette(part.palette()) if own else None))
                    part.setProperty(_MARK, True)
                    part.setPalette(self._red)
            return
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
        elif t == QEvent.Type.ChildPolished and isinstance(obj, QWidget) and obj.isWindow() and obj.isVisible() and \
                not isinstance(obj, PAINTED):
            # visible: a part built before it is put into its window (a dialog's OK and Cancel) counts as one until then,
            # and what it holds would be mapped twice
            self._cover_one(ev.child())
        return False
