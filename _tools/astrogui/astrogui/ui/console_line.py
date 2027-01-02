"""The command line under the run's log (#214): type a tool command, Enter queues it, Shift+Enter runs it now.

The parsing and completion are in core/console.py; this is the line, its history and the answer under it.
It never runs anything itself: a typed run is emitted as the same `Job` the Run tab builds, and the window
queues it (with the duplicate-run guard); `queue`, `continue` and `cancel` are emitted for the window too.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from ..core import console
from ..core.jobs import Job
from .common import scaled_font

HISTORY_KEY = "console_history"
PLACEHOLDER = "Type a tool command, e.g. deepskyproc run --from stack, or help (Enter queues it, Shift+Enter runs it now)"


class ConsoleLine(QWidget):
    job_requested = Signal(object, bool)        # Job, now
    helper_requested = Signal(str, list)        # "queue" | "continue" | "cancel", the words after it

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tools_provider = lambda: {}        # name -> Tool: the window's tools
        self.root_provider = lambda: ""         # the folder chosen on the Run tab
        self.app_settings = None                # where the history is kept between sessions
        self.history = console.History()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.output = QLabel()
        self.output.setObjectName("muted")
        self.output.setWordWrap(True)
        self.output.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.output.setTextFormat(Qt.TextFormat.PlainText)
        self.output.setFont(scaled_font(mono=True, rel=0.9))
        self.output.hide()
        lay.addWidget(self.output)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        prompt = QLabel("›")
        prompt.setFont(scaled_font(mono=True))
        row.addWidget(prompt)
        self.edit = QLineEdit()
        self.edit.setObjectName("console")
        self.edit.setFont(scaled_font(mono=True, rel=0.9))
        self.edit.setPlaceholderText(PLACEHOLDER)
        self.edit.setToolTip("AstroProc's command line: tool commands as on a terminal, checked before they're "
                             "queued.\nEnter adds the run to the queue, Shift+Enter starts it now.\nTab completes "
                             "tools, commands and options; Up and Down go through what you typed.\nType help for more.")
        self.edit.setAccessibleName("Command line")
        self.edit.installEventFilter(self)
        row.addWidget(self.edit, 1)
        lay.addLayout(row)

    # ---------------------------------------------------------------- history kept between sessions
    def set_settings(self, app_settings) -> None:
        self.app_settings = app_settings
        self.history = console.History(app_settings.get(HISTORY_KEY) or [])

    def _save_history(self) -> None:
        if self.app_settings is not None:
            self.app_settings.set(HISTORY_KEY, list(self.history.items))
            self.app_settings.save()

    # ---------------------------------------------------------------- keys
    def eventFilter(self, obj, ev):
        if obj is self.edit and ev.type() == QEvent.Type.KeyPress:
            if self._key(ev):
                return True
        return super().eventFilter(obj, ev)

    def _key(self, ev: QKeyEvent) -> bool:
        k = ev.key()
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.submit(now=bool(ev.modifiers() & Qt.KeyboardModifier.ShiftModifier))
            return True
        if k == Qt.Key.Key_Up:
            self.edit.setText(self.history.up(self.edit.text()))
            return True
        if k == Qt.Key.Key_Down:
            self.edit.setText(self.history.down(self.edit.text()))
            return True
        if k == Qt.Key.Key_Tab and self.edit.text():
            self.complete()
            return True                         # with something typed, Tab never leaves the line
        if k == Qt.Key.Key_Escape and self.output.isVisible():
            self.say("")
            return True
        return False

    # ---------------------------------------------------------------- what the line does
    def complete(self) -> list[str]:
        pos = self.edit.cursorPosition()
        text = self.edit.text()
        filled, matches = console.complete(text[:pos], self.tools_provider())
        if not matches:
            return []
        self.edit.setText(filled + text[pos:])
        self.edit.setCursorPosition(len(filled))
        if len(matches) > 1:
            self.say("  ".join(matches))
        return matches

    def say(self, text: str, error: bool = False) -> None:
        """The answer under the line: an error, a helper's text, or what was queued. Empty hides it."""
        self.output.setObjectName("errortext" if error else "muted")
        self.output.style().unpolish(self.output)
        self.output.style().polish(self.output)
        self.output.setText(text)
        self.output.setVisible(bool(text))

    def submit(self, now: bool = False) -> console.Result | None:
        text = self.edit.text().strip()
        if not text:
            return None
        tools = self.tools_provider()
        res = console.parse(text, tools, self.root_provider() or "")
        self.history.add(text)
        self._save_history()
        if res.kind == "error":
            self.say(res.message, error=True)      # the line stays, to be corrected
            return res
        self.edit.clear()
        if res.kind == "helper":
            if res.helper == "help":
                self.say(console.help_text(res.args, tools))
            elif res.helper == "tools":
                self.say(console.tools_text(tools))
            else:
                self.say("")
                self.helper_requested.emit(res.helper, res.args)
            return res
        job: Job = res.job
        self.say(("Starting: " if now else "Queued: ") + job.describe())
        self.job_requested.emit(job, now)
        return res
