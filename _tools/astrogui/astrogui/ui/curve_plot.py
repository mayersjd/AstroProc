"""A filter's light curve in the Gear tab (#1284): the share it passes at each wavelength, with the lines of
nebulae and of street lamps, which is what the curve is looked at for."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from .common import CHART, CHART_SERIES, STATUS_COLOUR

FROM_NM, TO_NM = 380, 720                   # what the eye and an ordinary camera see
GRID, TEXT, LINE = CHART["grid"], CHART["axis"], CHART_SERIES[0]


class CurvePlot(QWidget):
    """The curve, 0 to 100 % against nm. Nebula lines are solid with their name; lamp lines are dashed."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.curve = None
        self.nebula: dict[str, float] = {}
        self.lamps: dict[str, tuple[float, ...]] = {}
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)       # never widens the window
        self.hide()

    def sizeHint(self) -> QSize:            # noqa: N802 (Qt name)
        return QSize(320, 170)

    def show_curve(self, mod, curve) -> None:
        """Show a curve from astrocore.curves; nothing (hidden) for None."""
        self.curve = curve
        self.setVisible(curve is not None)
        if curve is None:
            return
        self.nebula, self.lamps = dict(mod.NEBULA_LINES), dict(mod.LAMP_LINES)
        text = self.in_words()
        self.setAccessibleName("The filter's light curve")
        self.setAccessibleDescription(text)
        self.setToolTip(text)
        self.update()

    def in_words(self) -> str:
        """The curve at the lines, for a screen reader and on hover."""
        def at(nm: float) -> str:
            v = self.curve.at(nm)
            return "not known" if v is None else f"{v:.0%}"
        lines = [f"{name} ({nm:.0f} nm): {at(nm)}" for name, nm in self.nebula.items()]
        lamps = [f"{name} lamps ({nm[0]:.0f} nm): {at(nm[0])}" for name, nm in self.lamps.items()]
        return "Passes\n" + "\n".join(lines + lamps)

    def paintEvent(self, _ev) -> None:      # noqa: N802 (Qt name)
        if self.curve is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fm = p.fontMetrics()
        left, bottom, top = fm.horizontalAdvance("100 %") + 6, fm.height() + 4, 2 * fm.height() + 2
        box = QRectF(left, top, max(10, self.width() - left - 8), max(10, self.height() - top - bottom))

        def x(nm: float) -> float:
            return box.left() + (nm - FROM_NM) / (TO_NM - FROM_NM) * box.width()

        def y(share: float) -> float:
            return box.bottom() - share * box.height()
        for share in (0, 0.5, 1):
            p.setPen(QColor(GRID))
            p.drawLine(QPointF(box.left(), y(share)), QPointF(box.right(), y(share)))
            p.setPen(QColor(TEXT))
            p.drawText(QRectF(0, y(share) - fm.height() / 2, left - 4, fm.height()),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{share:.0%}")
        for nm in range(400, TO_NM, 100):
            p.setPen(QColor(TEXT))
            p.drawText(QRectF(x(nm) - 40, box.bottom() + 2, 80, fm.height()), Qt.AlignmentFlag.AlignHCenter, f"{nm} nm")
        self._lines(p, fm, box, x)
        pen = QPen(QColor(LINE))
        pen.setWidthF(2)
        p.setPen(pen)
        run = QPolygonF()
        for nm in range(FROM_NM, TO_NM + 1):
            v = self.curve.at(nm)
            if v is not None:
                run.append(QPointF(x(nm), y(v)))
        p.drawPolyline(run)
        p.end()

    def _lines(self, p: QPainter, fm, box: QRectF, x) -> None:
        """The lamps' lines (dashed) and the nebulae's (solid), their names above on two rows so that they don't touch."""
        pen = QPen(QColor(STATUS_COLOUR["paused"]))
        pen.setStyle(Qt.PenStyle.DashLine)
        for nms in self.lamps.values():
            for nm in nms:
                p.setPen(pen)
                p.drawLine(QPointF(x(nm), box.top()), QPointF(x(nm), box.bottom()))
        ends = [-1.0, -1.0]                 # where the last name on each row ends
        marks = [(nm, name, STATUS_COLOUR["done"]) for name, nm in self.nebula.items()
                 if name != "N II"]                              # 2 nm from H-alpha: its name would hide S II's
        marks += [(sum(nms) / len(nms) if name == "sodium" else nms[1], name, STATUS_COLOUR["paused"])
                  for name, nms in self.lamps.items()]
        p.setPen(QColor(STATUS_COLOUR["done"]))
        for nm in self.nebula.values():
            p.drawLine(QPointF(x(nm), box.top()), QPointF(x(nm), box.bottom()))
        for nm, name, colour in sorted(marks):
            p.setPen(QColor(colour))
            w = fm.horizontalAdvance(name)
            at = min(max(0.0, x(nm) - w / 2), self.width() - w)
            for row in (1, 0):
                if at > ends[row] + 4:
                    p.drawText(QPointF(at, fm.ascent() + row * fm.height()), name)
                    ends[row] = at + w
                    break
