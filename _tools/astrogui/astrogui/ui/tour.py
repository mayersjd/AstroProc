"""The first-run tour, drawn over the window: everything dimmed but what a step points at, and a card beside it.

The steps, when the tour is due and its docs links are in core/tour.py. The window says where each target is
(`resolve(target) -> (widget, rect in it) or None`); a target it can't find makes a centred step.
"""
from __future__ import annotations

import html
import re

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from ..core import tour as tour_core
from .common import PERIWINKLE, TOUR_DIM_ALPHA, FlowLayout, WrapLabel, muted, open_url, scaled_font, set_applies

CARD_CHARS = 48           # the card's width in average characters (about 400 px at 10 pt), never wider than the window
MARGIN = 12               # between the card, the spotlight and the window's edge
PAD = 6                   # the spotlight's room around its target


def rich(text: str) -> str:
    """A step's text for a label: escaped, **bold** for a control's name, a blank line between paragraphs."""
    out = html.escape(text)
    out = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", out)
    return "<br><br>".join(p.replace("\n", "<br>") for p in out.split("\n\n"))


class TourOverlay(QWidget):
    """The tour over `host` (the main window). `steps` from core.tour; `resolve` finds a step's target;
    `on_enter(step)` lets the window get ready for a step (switch tab). `sample_ok` ((ok, why)) and `tool_title`
    may be functions: they are then asked again each time the last step is shown, so a tool set up while the tour
    is open is offered for the sample (#1256). Emits `finished(how)` with "done",
    "skipped" or "sample" (the last step's Try the sample) once, and removes itself."""

    finished = Signal(str)

    def __init__(self, host: QWidget, steps: list, resolve, on_enter=None, sample_ok=(True, ""), tool_title=""):
        super().__init__(host)
        self.host = host
        self.steps = list(steps)
        self.resolve = resolve
        self.on_enter = on_enter
        self.sample_ok = sample_ok
        self.tool_title = tool_title
        self.index = 0
        self.hole = QRect()
        self._done = False
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("AstroProc tour")
        self._build_card()
        host.installEventFilter(self)

    # ------------------------------------------------------------------ the card
    def _build_card(self) -> None:
        self.card = QFrame(self)
        self.card.setObjectName("tourcard")
        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(8)
        self.count_lab = muted()
        self.title_lab = QLabel()
        self.title_lab.setWordWrap(True)
        self.text_lab = WrapLabel()
        self.text_lab.setTextFormat(Qt.TextFormat.RichText)
        # the text scrolls when the window is too small for all of it (the buttons always show)
        self.text_scroll = QScrollArea()
        self.text_scroll.setWidgetResizable(True)
        self.text_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.text_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.text_scroll.setWidget(self.text_lab)
        self.text_scroll.viewport().setAutoFillBackground(False)
        self.text_lab.setAutoFillBackground(False)
        self.docs_lab = WrapLabel()
        self.docs_lab.setTextFormat(Qt.TextFormat.RichText)
        self.docs_lab.setOpenExternalLinks(False)
        self.docs_lab.linkActivated.connect(open_url)
        self.skip_btn = QPushButton("Skip tour")
        self.skip_btn.setToolTip("Close the tour. Take the tour in the Help menu brings it back (Esc)")
        self.skip_btn.clicked.connect(lambda: self.finish("skipped"))
        self.back_btn = QPushButton("Back")
        self.back_btn.setToolTip("The step before (Left arrow)")
        self.back_btn.clicked.connect(self.back)
        self.next_btn = QPushButton("Next")
        self.next_btn.setToolTip("The next step (Right arrow)")
        self.next_btn.clicked.connect(self.next)
        self.sample_btn = QPushButton("Try the sample")
        self.sample_btn.clicked.connect(lambda: self.finish("sample"))
        for b in (self.skip_btn, self.back_btn, self.next_btn, self.sample_btn):
            b.setAutoDefault(False)
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            b.installEventFilter(self)      # a button keeps the arrow keys for itself; the tour takes them (#1257)
        for w in (self.count_lab, self.title_lab, self.text_scroll, self.docs_lab):
            lay.addWidget(w, 1 if w is self.text_scroll else 0)
        row = FlowLayout(right=True)
        for b in (self.skip_btn, self.back_btn, self.next_btn, self.sample_btn):
            row.addWidget(b)
        lay.addLayout(row)

    def start(self) -> None:
        """Cover the window and show the first step."""
        self.setGeometry(self.host.rect())
        self.show()
        self.raise_()
        self.setFocus()
        self.show_step(0)

    def show_step(self, i: int) -> None:
        self.index = max(0, min(i, len(self.steps) - 1))
        step = self.steps[self.index]
        if self.on_enter:
            self.on_enter(step)
        last = self.index == len(self.steps) - 1
        self.count_lab.setText(f"Step {self.index + 1} of {len(self.steps)}")
        self.title_lab.setFont(scaled_font(rel=1.25, bold=True))
        self.title_lab.setText(step.title)
        self.text_lab.setText(rich(step.text.replace("{tool}", self._tool_title() or "a tool")))
        self._show_docs_link(step)
        ok = self._set_buttons(step, last)
        self.place()
        (self.sample_btn if self.sample_btn.isVisible() and ok else self.next_btn).setFocus()

    def _show_docs_link(self, step) -> None:
        """The step's link to its page in the docs, hidden when it has none."""
        url = tour_core.docs_url(step)
        self.docs_lab.setText(f"More in the docs: <a href='{html.escape(url)}'>{html.escape(step.docs_label)}</a>"
                              if url else "")
        self.docs_lab.setToolTip(f"{url}\n\nThe same page is in AstroProc's help (F1), without the internet." if url else "")
        self.docs_lab.setVisible(bool(url))

    def _set_buttons(self, step, last: bool) -> bool:
        """Back, Skip, Next or Finish, and the sample library's button (on the last step) for this step;
        whether the sample library can be used."""
        set_applies(self.back_btn, self.index > 0, "This is the first step.")
        self.skip_btn.setVisible(not last)                    # the last step's Finish closes it
        self.next_btn.setText("Finish" if last else "Next")
        self.next_btn.setObjectName("" if last else "primary")
        self.sample_btn.setVisible(last and step.key == "finish")
        self.sample_btn.setObjectName("primary" if self.sample_btn.isVisible() else "")
        ok, why = self.sample_ok() if callable(self.sample_ok) else self.sample_ok
        set_applies(self.sample_btn, ok, why)
        if ok:
            self.sample_btn.setToolTip("Copy the sample library into AstroProc's own folder and run "
                                       f"{self._tool_title() or 'a tool'} on it")
        for b in (self.next_btn, self.sample_btn):         # the object name decides its look
            b.style().unpolish(b)
            b.style().polish(b)
        return ok

    def _tool_title(self) -> str:
        return self.tool_title() if callable(self.tool_title) else self.tool_title

    def refresh(self) -> None:
        """Show the current step again: the tools changed (a set-up run ended) while the tour is open (#1256)."""
        if not self._done:
            self.show_step(self.index)

    def next(self) -> None:
        if self.index >= len(self.steps) - 1:
            self.finish("done")
        else:
            self.show_step(self.index + 1)

    def back(self) -> None:
        if self.index > 0:
            self.show_step(self.index - 1)

    def finish(self, how: str) -> None:
        if self._done:
            return
        self._done = True
        self.host.removeEventFilter(self)
        self.hide()
        self.finished.emit(how)
        self.deleteLater()

    # ------------------------------------------------------------------ where things go
    def target_rect(self) -> QRect:
        """The current step's target in this overlay's coordinates (empty: none)."""
        step = self.steps[self.index]
        found = self.resolve(step.target) if step.target else None
        if not found:
            return QRect()
        w, r = found
        if w is None or not w.isVisible():
            return QRect()
        r = r if r is not None and not r.isNull() else w.rect()
        top_left = w.mapTo(self.host, r.topLeft())
        rect = QRect(top_left, r.size()).adjusted(-PAD, -PAD, PAD, PAD)
        return rect.intersected(self.rect().adjusted(2, 2, -2, -2))

    def place(self) -> None:
        """Put the spotlight on the target and the card beside it: below, else above, else right, else left, else
        shrunk into the bigger space above or below; over it only when the target fills the window."""
        self.setGeometry(self.host.rect())
        self.hole = self.target_rect()
        area = self.rect().adjusted(MARGIN, MARGIN, -MARGIN, -MARGIN)
        width = max(200, min(self.fontMetrics().averageCharWidth() * CARD_CHARS, area.width()))
        self.card.setFixedWidth(width)
        lay = self.card.layout()
        m = lay.contentsMargins()
        bar = self.text_scroll.verticalScrollBar().sizeHint().width()
        text_h = int(self.text_lab.heightForWidth(width - m.left() - m.right() - bar))
        self.text_scroll.setMinimumHeight(text_h)
        lay.activate()
        want = int(lay.totalHeightForWidth(width))
        if want > area.height():                     # too tall: the text scrolls, everything else shows
            self.text_scroll.setMinimumHeight(max(40, text_h - (want - area.height())))
        height = min(want, area.height())
        self.card.setFixedHeight(height)
        h = self.hole
        if h.isNull():
            pos = QPoint(area.center().x() - width // 2, area.center().y() - height // 2)
        else:
            x = min(max(h.center().x() - width // 2, area.left()), area.right() - width + 1)
            y = min(max(h.center().y() - height // 2, area.top()), area.bottom() - height + 1)
            step = self.steps[self.index]
            if (step.target or "").startswith("tab:") and h.bottom() + MARGIN + height <= area.bottom():
                # a tab: the card at the bottom of the window, so the tab's own buttons and first lines, which
                # the step talks about, show under the spotlit tab instead of under the card (#484)
                pos = QPoint(x, area.bottom() - height + 1)
            elif h.bottom() + MARGIN + height <= area.bottom():
                pos = QPoint(x, h.bottom() + MARGIN)
            elif h.top() - MARGIN - height >= area.top():
                pos = QPoint(x, h.top() - MARGIN - height)
            elif h.right() + MARGIN + width <= area.right():
                pos = QPoint(h.right() + MARGIN, y)
            elif h.left() - MARGIN - width >= area.left():
                pos = QPoint(h.left() - MARGIN - width, y)
            else:
                # nothing fits whole beside it (a wide bar on a small window): shrink the card into the bigger
                # space above or below, its text scrolling, as long as a few lines of text still show
                above = h.top() - MARGIN - area.top()
                below = area.bottom() - h.bottom() - MARGIN
                fixed = height - self.text_scroll.minimumHeight()     # everything but the text
                room = max(above, below)
                if room >= fixed + 40:
                    self.text_scroll.setMinimumHeight(room - fixed)
                    height = room
                    self.card.setFixedHeight(height)
                    top = area.top() if above >= below else h.bottom() + MARGIN
                    pos = QPoint(x, top)
                else:                      # the target fills the window: over it, at the bottom
                    pos = QPoint(x, area.bottom() - height + 1)
        self.card.move(pos)
        self.card.raise_()
        self.update()

    # ------------------------------------------------------------------ drawing and keys
    def paintEvent(self, _ev) -> None:  # noqa: N802 (Qt name)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRect(self.rect())
        if not self.hole.isNull():
            hole = QPainterPath()
            hole.addRoundedRect(self.hole, 6, 6)
            path = path.subtracted(hole)
        p.fillPath(path, QColor(0, 0, 0, TOUR_DIM_ALPHA))
        if not self.hole.isNull():
            p.setPen(QPen(QColor(PERIWINKLE), 2))
            p.drawRoundedRect(self.hole, 6, 6)
        p.end()

    STEP_KEYS = (Qt.Key.Key_Escape, Qt.Key.Key_Right, Qt.Key.Key_PageDown, Qt.Key.Key_Left, Qt.Key.Key_PageUp)

    def _step_key(self, k) -> bool:
        """Esc, the arrow keys and Page Up/Down: close, or the next or the step before. Whether `k` was one."""
        if k == Qt.Key.Key_Escape:
            self.finish("skipped")
        elif k in (Qt.Key.Key_Right, Qt.Key.Key_PageDown):
            self.next()
        elif k in (Qt.Key.Key_Left, Qt.Key.Key_PageUp):
            self.back()
        else:
            return False
        return True

    def keyPressEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        if not self._step_key(ev.key()):
            super().keyPressEvent(ev)

    def _buttons(self) -> list:
        """The card's buttons that Tab can reach, in their order."""
        return [b for b in (self.skip_btn, self.back_btn, self.next_btn, self.sample_btn)
                if b.isVisible() and b.isEnabled()]

    def focusNextPrevChild(self, forward: bool) -> bool:  # noqa: N802 (Qt name)
        """Tab and Shift+Tab go round the card's buttons and never reach the window behind the tour (#1257)."""
        buttons = self._buttons()
        if not buttons:
            self.setFocus(Qt.FocusReason.TabFocusReason)
            return True
        now = QApplication.focusWidget()
        i = buttons.index(now) if now in buttons else (-1 if forward else 0)
        buttons[(i + (1 if forward else -1)) % len(buttons)].setFocus(
            Qt.FocusReason.TabFocusReason if forward else Qt.FocusReason.BacktabFocusReason)
        return True

    def mousePressEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        ev.accept()                       # the window under the tour waits until it's over

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802 (Qt name)
        if obj is self.host and ev.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest):
            self.place()
        elif (obj is not self.host and ev.type() == QEvent.Type.KeyPress
              and ev.modifiers() == Qt.KeyboardModifier.NoModifier and ev.key() in self.STEP_KEYS):
            return self._step_key(ev.key())      # before the button uses the arrow keys to move the focus
        return False
