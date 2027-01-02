"""Guide me in the Run tab (#1543): a few questions in place of the form, for a tool's first run. The answers fill in the form as they are given
(core/guide.py), so Start and Add to queue are the form's own buttons.

The page asks where the photos are and says what the tool finds there, how you want to finish the picture, and whether you want to
check the frames first; below them it says in words what will happen."""
from __future__ import annotations

import html

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (QButtonGroup, QGroupBox, QLineEdit, QPushButton, QRadioButton, QToolButton, QVBoxLayout, QWidget)

from ..core import choose, guide
from . import look
from .common import MUTED, FlowLayout, WrapLabel, muted, set_applies, tool_glyph, tool_title

PHOTOGRAPHED = {"deep-space": "A nebula, galaxy or cluster", "comet": "A comet", "planetary": "A planet", "solar": "The Sun", "lunar": "The Moon",
                "eclipse": "An eclipse"}
LOOK_AFTER_MS = 700                 # a folder being typed: look in it once the typing stops


class _Bridge(QObject):
    progress = Signal(int, str)
    done = Signal(int, object, object)


class GuidePage(QWidget):
    answered = Signal()                     # an answer was given or changed: `answers` and the folder box have it
    tool_wanted = Signal(str)               # a tool was picked under What did you photograph?
    gear_requested = Signal()
    site_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tool = None
        self.config: dict | None = None
        self.answers = guide.Answers()
        self.items: list[dict] | None = None        # what the tool found in the folder; None: not looked yet, or it couldn't
        self.only: list[str] = []                   # what was ticked with Choose…; [] = all of it
        self._run: choose.ListRun | None = None
        self._asked = 0                             # the newest look; an older one's answer is dropped
        self._looked: tuple | None = None
        self._bridge = _Bridge()
        self._bridge.progress.connect(self._progress)
        self._bridge.done.connect(self._listed)
        self._timer = QTimer(self, singleShot=True, interval=LOOK_AFTER_MS)
        self._timer.timeout.connect(self._look)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self._build_what(lay)
        self._build_where(lay)
        self._build_finish(lay)
        self._build_check(lay)
        self._build_summary(lay)

    # ---------------------------------------------------------------- the questions
    def _build_what(self, lay) -> None:
        self.what_box = QGroupBox("What did you photograph?")
        self.what_row = FlowLayout(self.what_box)
        self.what_buttons: dict[str, QToolButton] = {}
        lay.addWidget(self.what_box)
        self.what_box.hide()

    def _build_where(self, lay) -> None:
        box = QGroupBox("1. Where are your photos?")
        v = QVBoxLayout(box)
        row = FlowLayout()
        self.root = QLineEdit()
        self.root.setAccessibleName("Folder")
        self.root.setMinimumWidth(160)
        self.root.setAccessibleName("Folder with your photos")
        self.root.setPlaceholderText("Your photo library, or one folder inside it")
        self.root.setAcceptDrops(False)                 # a folder dropped here goes to the window, as in the form
        row.addWidget(self.root, 1)
        self.browse_btn, self.library_btn, self.choose_btn, self.add_btn = (QPushButton(t) for t in (
            "Browse…", "Whole library", "Choose…", "Add photos…"))
        self.browse_btn.setToolTip("Choose the folder")
        self.library_btn.setToolTip("Let the tool find everything it recognises in the photo library")
        self.choose_btn.setToolTip("Tick what to process, of what was found")
        self.add_btn.setToolTip("Copy photos from a camera card or another folder into the photo library, in the folders the tools look for")
        for b in (self.browse_btn, self.library_btn, self.choose_btn, self.add_btn):
            row.addWidget(b)
        v.addLayout(row)
        self.found_lab = WrapLabel()
        v.addWidget(self.found_lab)
        self.root.textChanged.connect(lambda _t: self._folder_changed())
        lay.addWidget(box)

    def _choices(self, box: QGroupBox, choices, fn) -> dict:
        """Radio buttons, each with a line under it."""
        v = QVBoxLayout(box)
        group = QButtonGroup(self)
        out = {}
        for key, words, what in choices:
            b = QRadioButton(words)
            b.setAccessibleDescription(what)
            line = muted(what)
            line.setIndent(24)
            group.addButton(b)
            v.addWidget(b)
            v.addWidget(line)
            b.toggled.connect(lambda on, k=key: on and fn(k))
            out[key] = b
        out["group"] = group
        return out

    def _build_finish(self, lay) -> None:
        box = QGroupBox("2. How do you want to finish the picture?")
        self.finishes = self._choices(box, guide.FINISHES, self._finish_chosen)
        lay.addWidget(box)

    def _build_check(self, lay) -> None:
        self.check_box = QGroupBox("3. Do you want to check the frames first?")
        self.checks = self._choices(self.check_box, (
            (True, "Yes", "The run pauses once they are sorted, and shows what it left out and why. You can change that, then it goes on."),
            (False, "No", "The tool decides which frames to leave out, and the run doesn't wait for you.")), self._check_chosen)
        lay.addWidget(self.check_box)

    def _build_summary(self, lay) -> None:
        box = QGroupBox("What will happen")
        v = QVBoxLayout(box)
        self.summary_lab = WrapLabel()
        self.summary_lab.setAccessibleName("What will happen")
        v.addWidget(self.summary_lab)
        self.setup_lab = WrapLabel()
        self.setup_lab.setTextFormat(Qt.TextFormat.RichText)
        self.setup_lab.linkActivated.connect(lambda href: (self.gear_requested if href == "gear" else self.site_requested).emit())
        v.addWidget(self.setup_lab)
        self.time_lab = muted()
        v.addWidget(self.time_lab)
        lay.addWidget(box)

    # ---------------------------------------------------------------- filled in by the Run tab
    def set_tools(self, tools: list) -> None:
        """The tools behind What did you photograph?, as picture buttons."""
        names = [t.name for t in tools if guide.has_guide(t)]
        if names == list(self.what_buttons):
            return
        for b in self.what_buttons.values():
            self.what_row.removeWidget(b)
            b.deleteLater()
        self.what_buttons = {}
        for t in tools:
            if not guide.has_guide(t):
                continue
            b = QToolButton()
            words = PHOTOGRAPHED.get(t.category, tool_title(t))
            b.setText(words)
            b.setAccessibleName(f"{words}: {tool_title(t)}")
            b.setToolTip(tool_title(t))
            b.setCheckable(True)
            b.setAutoExclusive(True)
            ic = look.tool_icon(t)
            if ic is not None:
                b.setIcon(ic)
                b.setIconSize(QSize(40, 40))
                b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            else:
                b.setText(f"{tool_glyph(t)}  {words}")
            b.clicked.connect(lambda _c=False, n=t.name: self.tool_wanted.emit(n))
            self.what_row.addWidget(b)
            self.what_buttons[t.name] = b

    def open_for(self, tool, answers: guide.Answers, root: str, only: list[str], config: dict | None, ask_what: bool) -> None:
        """The questions for a tool, with the answers they start from."""
        self.tool, self.config, self.answers, self.only = tool, config, answers, list(only)
        self.what_box.setVisible(ask_what)
        for name, b in self.what_buttons.items():
            b.setChecked(name == tool.name)
        can = guide.offered(tool)
        self._put(self.finishes, answers.finish)
        for key, _words, _what in guide.FINISHES:
            set_applies(self.finishes[key], key in can, f"{tool_title(tool)} can't do this yet: its pictures don't open in the Finish tab."
                        if key == guide.HERE else f"{tool_title(tool)} leaves no linear file.")
        self._put(self.checks, answers.check)
        set_applies(self.check_box, guide.can_check(tool), f"{tool_title(tool)} doesn't pause for a check.")
        set_applies(self.choose_btn, choose.choose_spec(tool, "run") is not None, f"{tool_title(tool)} can't list what it would process.")
        self.set_folder(root)
        self._look()
        self.refresh()

    @staticmethod
    def _put(buttons: dict, chosen) -> None:
        """Show an answer, or none, without saying that it changed."""
        group = buttons["group"]
        group.setExclusive(False)
        for key, b in buttons.items():
            if key != "group":
                b.blockSignals(True)
                b.setChecked(key == chosen)
                b.blockSignals(False)
        group.setExclusive(True)

    def set_folder(self, root: str) -> None:
        if self.root.text() != root:
            self.root.blockSignals(True)
            self.root.setText(root)
            self.root.blockSignals(False)
            self._timer.start()

    def set_only(self, only: list[str]) -> None:
        self.only = list(only)
        self.refresh()

    def set_setup(self, text: str) -> None:
        """The gear and the site as they are found (rich text; its links open their tabs)."""
        self.setup_lab.setText(text)
        self.setup_lab.setVisible(bool(text))

    def set_time(self, words: str) -> None:
        self.time_lab.setText(words)
        self.time_lab.setVisible(bool(words))

    # ---------------------------------------------------------------- answers
    def _finish_chosen(self, key: str) -> None:
        self.answers.finish = key
        self.refresh()
        self.answered.emit()

    def _check_chosen(self, on: bool) -> None:
        self.answers.check = on
        self.refresh()
        self.answered.emit()

    def _folder_changed(self) -> None:
        self.only = []                                  # ticked in another folder
        self._timer.start()
        self.answered.emit()

    def picked(self) -> list[dict] | None:
        """What was found, without what wasn't ticked with Choose…."""
        if not self.only or self.items is None:
            return self.items
        want = choose.expand(self.items, self.only)
        kids = choose.children_of(self.items)

        def any_of(i: str) -> bool:
            return i in want or any(any_of(c) for c in kids.get(i, []))
        return [dict(i, unticked=False) for i in self.items if any_of(i["id"])]

    def refresh(self) -> None:
        if self.tool is None:
            return
        said = guide.summary(self.tool, self.answers, self.picked()) if self.answers.finish else \
            ["Choose how you want to finish the picture, and this says what will happen."]
        self.summary_lab.setText(" ".join(said))

    # ---------------------------------------------------------------- what the tool finds in the folder
    def stop(self) -> None:
        """Left: a list still being made is no longer wanted."""
        self._timer.stop()
        self._asked += 1
        self._looked = None
        if self._run is not None:
            self._run.cancel()
            self._run = None

    def _look(self) -> None:
        self._timer.stop()
        tool, root = self.tool, self.root.text().strip()
        spec = choose.choose_spec(tool, "run")
        if self._looked == (tool, root):
            return
        self.stop()
        self.items = None
        self._looked = (tool, root)
        if not root:
            self.found_lab.setText("Choose the folder that holds your photos.")
            return
        if spec is None:
            self.found_lab.setText("")
            return
        self.found_lab.setText(f"Looking for what {html.escape(tool_title(tool))} can process…")
        n = self._asked
        self._run = choose.ListRun(tool, spec, root, self.config, on_progress=lambda text: self._bridge.progress.emit(n, text),
                                   on_done=lambda items, error: self._bridge.done.emit(n, items, error))
        self._run.start()

    def _progress(self, n: int, text: str) -> None:
        if n == self._asked and text:
            self.found_lab.setText(f"Looking: {html.escape(text)}")

    def _listed(self, n: int, items, error) -> None:
        if n != self._asked:
            return
        self._run = None
        self.items = items if not error else None
        name = html.escape(tool_title(self.tool))
        if error or items is None:
            self.found_lab.setText(f"What's in the folder couldn't be listed ({html.escape(str(error))}). You can start the run all the same.")
        elif not guide.tops(items):
            contains = ((self.tool.info or {}).get("input") or {}).get("contains", "")
            self.found_lab.setText(f"<b>{name} finds nothing to process here.</b>"
                                   + (f"<br><span style='color:{MUTED}'>It looks for: {html.escape(contains)}.</span>" if contains else ""))
        else:
            self.found_lab.setText(f"Found <b>{html.escape(guide.found(items))}</b>")
        self.refresh()
        self.answered.emit()
