"""A list whose items are cards: each with a border, a gap to the next and a mark on the chosen one (#1756). It stays a QListWidget, so the mouse,
the arrow keys and a screen reader work as in any list: an item's text says all of it, and `CARD` holds what is drawn."""
from __future__ import annotations

import html
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QTextDocument
from PySide6.QtWidgets import QAbstractItemView, QListView, QListWidget, QStyle, QStyledItemDelegate

from .common import DISABLED_TEXT, LOG_COLOUR, MUTED, PERIWINKLE, SURFACE

CARD = Qt.ItemDataRole.UserRole + 1
GAP, PAD, MARK = 10, 12, 26         # between two cards, inside one, and the room for the mark of the chosen one


@dataclass(frozen=True)
class Card:
    title: str
    note: str                       # beside the title: which one it is
    rows: tuple[tuple[str, str], ...]    # (name, text)

    def as_text(self) -> str:
        return "\n".join([f"{self.title} ({self.note})", *(f"{k}: {v}" for k, v in self.rows)])

    def as_html(self) -> str:
        def esc(t: str) -> str:
            return html.escape(t, quote=False)
        rows = "".join(f"<tr><td style='color:{MUTED}; padding-right:12px; white-space:nowrap'>{esc(k)}</td><td>{esc(v)}</td></tr>"
                       for k, v in self.rows)
        return (f"<table width='100%'><tr><td><b>{esc(self.title)}</b></td><td align='right' style='color:{MUTED}'>{esc(self.note)}</td></tr></table>"
                f"<table cellpadding='2'>{rows}</table>")


class _Painter(QStyledItemDelegate):
    def _doc(self, index, width: float, font) -> QTextDocument:
        doc = QTextDocument()
        doc.setDocumentMargin(0)
        doc.setDefaultFont(font)
        doc.setDefaultStyleSheet(f"body {{ color: {LOG_COLOUR['heading']}; }}")
        doc.setHtml(f"<body>{index.data(CARD).as_html()}</body>")
        doc.setTextWidth(max(width - 2 * PAD - MARK, 80))
        return doc

    def sizeHint(self, option, index) -> QSize:         # noqa: N802 (Qt name)
        w = self.parent().viewport().width()
        return QSize(w, int(self._doc(index, w, option.font).size().height()) + 2 * PAD + GAP)

    def paint(self, p: QPainter, option, index) -> None:
        chosen = bool(option.state & QStyle.StateFlag.State_Selected)
        over = bool(option.state & QStyle.StateFlag.State_MouseOver)
        box = QRectF(option.rect).adjusted(1, 1, -1, -GAP)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(PERIWINKLE if chosen else SURFACE["border"]), 2 if chosen else 1))
        p.setBrush(QColor(SURFACE["hover"] if chosen or over else SURFACE["button"]))
        p.drawRoundedRect(box, 6, 6)
        # the mark: a ring, with a dot in the chosen card, so that it doesn't rest on the colour
        at = QPointF(box.left() + PAD + 6, box.top() + PAD + 8)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(PERIWINKLE if chosen else DISABLED_TEXT), 2))
        p.drawEllipse(at, 7, 7)
        if chosen:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(PERIWINKLE))
            p.drawEllipse(at, 3.5, 3.5)
        p.translate(box.left() + PAD + MARK, box.top() + PAD)
        self._doc(index, option.rect.width(), option.font).drawContents(p)
        p.restore()


class CardList(QListWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setItemDelegate(_Painter(self))
        self.setResizeMode(QListView.ResizeMode.Adjust)             # a card's height follows the window's width
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMouseTracking(True)
