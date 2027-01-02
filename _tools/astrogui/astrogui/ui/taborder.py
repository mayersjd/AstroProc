"""The order in which Tab goes through the window: as it is read, whenever a control was made (#1700).

Qt goes through controls in the order in which they were made. Many pages make theirs while the window is open (the
settings of a tool, the sliders of a picture), and those came last, after the command line.
"""
from __future__ import annotations

from collections.abc import Iterator

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QAbstractScrollArea, QLayout, QPlainTextEdit, QSplitter, QTableView, QTextEdit, QWidget


def _laid_out(lay: QLayout) -> Iterator[QWidget]:
    """The widgets of a layout and of those inside it, in their order."""
    for i in range(lay.count()):
        item = lay.itemAt(i)
        if item.widget() is not None:
            yield item.widget()
        elif item.layout() is not None:
            yield from _laid_out(item.layout())


def reading_order(w: QWidget) -> Iterator[QWidget]:
    """w and everything in it that is shown: laid-out parts in their layout's order, others from top to bottom."""
    yield w
    parts = [c for c in w.children() if isinstance(c, QWidget) and c.isVisible() and not c.isWindow()]
    if isinstance(w, QSplitter):
        place = {w.widget(i): i for i in range(w.count())}
    elif isinstance(w, QAbstractScrollArea):
        place = {w.viewport(): -1}
    else:
        place = {c: i for i, c in enumerate(_laid_out(w.layout()))} if w.layout() is not None else {}
    for c in sorted(parts, key=lambda c: (place.get(c, len(place)), c.y(), c.x())):
        yield from reading_order(c)


def arrange(window: QWidget) -> None:
    """Puts the controls of `window` that Tab stops at in reading order, and lets Tab leave each of them."""
    stops = [w for w in reading_order(window) if w is not window and w.focusProxy() is None
             and (w.focusPolicy() & Qt.FocusPolicy.TabFocus) == Qt.FocusPolicy.TabFocus]
    for w in stops:
        if isinstance(w, (QPlainTextEdit, QTextEdit)):
            w.setTabChangesFocus(True)                  # (else Tab types a tab)
        elif isinstance(w, QTableView) and w.editTriggers() == QAbstractItemView.EditTrigger.NoEditTriggers:
            w.setTabKeyNavigation(False)                # (else Tab goes round its cells for ever; the arrow keys do that)
    for a, b in zip(stops, stops[1:], strict=False):
        QWidget.setTabOrder(a, b)
