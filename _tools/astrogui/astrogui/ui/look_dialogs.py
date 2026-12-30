"""The Finish tab's dialogs: Presets… (a look kept under a name, and put on the open picture) and Use on other results… (the
changes put on other runs of the same tool)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout)

from ..core import adjusting, runs
from .common import WrapLabel, ask_choice, fit_to_screen, muted, set_applies

BUILT_IN = "built in"
ROLE = Qt.ItemDataRole.UserRole


class PresetDialog(QDialog):
    """The tool's presets. `use` names the one to put on the picture; `save` asks to keep the look (name, replace)."""
    use = Signal(dict)
    save = Signal(str, bool)

    def __init__(self, presets: list[dict], edits: list[dict], look: dict, parent=None, ask=ask_choice):
        """presets: the tool's (adjust/1's `presets`). edits: the page's, for their names. look: the changes to keep."""
        super().__init__(parent)
        self.setWindowTitle("Presets")
        self.edits, self.ask = edits, ask
        lay = QVBoxLayout(self)
        lay.addWidget(WrapLabel("A preset is a look with a name. Put one on this picture, or keep the picture's look as a new one. "
                                "In the Run tab, the tool's Preset option gives it to a whole run."))
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setAccessibleName("Presets")
        self.list.itemSelectionChanged.connect(self._chosen)
        self.list.itemActivated.connect(lambda _it: self._use())
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.use_btn = QPushButton("Use this preset")
        self.use_btn.setToolTip("Move the sliders to what this preset says. Undo takes it back.")
        self.use_btn.setAutoDefault(False)
        self.use_btn.clicked.connect(self._use)
        row.addWidget(self.use_btn)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(QLabel("<b>Keep this look</b>"))
        words = adjusting.in_words(look, edits)
        self.look_lab = muted("Your changes: " + ", ".join(words) + "." if words else "You haven't changed anything yet. "
                              "The run's own look is kept, if it differs from the tool's usual one.")
        lay.addWidget(self.look_lab)
        row = QHBoxLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("A name, such as Soft stars")
        self.name.setAccessibleName("Name of the new preset")
        self.name.textChanged.connect(lambda _t: self._named())
        self.name.returnPressed.connect(self._save)
        self.save_btn = QPushButton("Save as a preset")
        self.save_btn.setAutoDefault(False)
        self.save_btn.clicked.connect(self._save)
        row.addWidget(self.name, 1)
        row.addWidget(self.save_btn)
        lay.addLayout(row)
        self.said = WrapLabel()
        lay.addWidget(self.said)
        row = QHBoxLayout()
        row.addStretch(1)
        close = QPushButton("Close")
        close.setAutoDefault(False)
        close.clicked.connect(self.reject)
        row.addWidget(close)
        lay.addLayout(row)
        self.fill(presets)
        self._named()
        self.resize(560, 560)
        fit_to_screen(self, 560, 560)

    def fill(self, presets: list[dict], choose: str = "") -> None:
        self.list.clear()
        for p in sorted(presets, key=lambda p: p["builtin"]):               # yours first
            does = ", ".join(adjusting.in_words(p["set"], self.edits)) or "Sets only what this page doesn't show"
            it = QListWidgetItem(f"{p['name']}{f' ({BUILT_IN})' if p['builtin'] else ''}\n{does}")
            it.setData(ROLE, p)
            self.list.addItem(it)
            if p["name"] == choose:
                self.list.setCurrentItem(it)
        self._chosen()

    def chosen(self) -> dict:
        return next((it.data(ROLE) for it in self.list.selectedItems()), {})

    def _chosen(self) -> None:
        p = self.chosen()
        set_applies(self.use_btn, bool(p.get("set")), "It changes nothing that this page shows." if p else "Choose a preset first.")

    def _use(self) -> None:
        if self.use_btn.isEnabled() and self.chosen():
            self.use.emit(self.chosen())
            self.accept()

    def _named(self) -> None:
        set_applies(self.save_btn, bool(self.name.text().strip()), "Give it a name first.")

    def _save(self) -> None:
        if self.name.text().strip():
            self.save.emit(self.name.text().strip(), False)

    def answered(self, msg: dict, presets: list[dict] | None = None) -> None:
        """What the tool said of the save: kept, the name is taken, or why not."""
        res = msg.get("result") or {}
        if res.get("exists"):
            name = self.name.text().strip()
            if self.ask(self, "Presets", f"There is a preset called “{name}” already. Put this look in its place?", "Replace it", "Keep it"):
                self.save.emit(name, True)
        elif msg.get("ok"):
            self.said.setText(f"Kept as “{res['saved']}”.")
            self.name.clear()
        else:
            self.said.setText(f"It couldn't be kept: {msg.get('error')}.")


class OthersDialog(QDialog):
    """Which other runs get the changes too. `chosen()` names their folders."""

    def __init__(self, others: list[runs.Run], left_out: int, words: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Use on other results")
        lay = QVBoxLayout(self)
        lay.addWidget(WrapLabel("Tick the results that get your changes too. Each keeps its other settings and is finished again "
                                "in a new run folder; the pictures you have stay as they are."))
        lay.addWidget(muted("Your changes: " + ", ".join(words) + "."))
        self.list = QListWidget()
        self.list.setAccessibleName("Results to finish again with your changes")
        for r in others:
            it = QListWidgetItem(r.short_label)
            it.setData(ROLE, str(r.path))
            it.setToolTip(str(r.path))
            it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsSelectable)
            it.setCheckState(Qt.CheckState.Unchecked)
            self.list.addItem(it)
        self.list.itemChanged.connect(lambda _it: self._ticked())
        lay.addWidget(self.list, 1)
        many = left_out != 1
        left = WrapLabel(f"{left_out} more run{'s are' if many else ' is'} left out: {'they don' if many else 'it doesn'}'t say which settings "
                         f"{'they were' if many else 'it was'} finished with. Run the tool once more from its finish stage for "
                         f"{'those' if many else 'that'}.")
        left.setObjectName("muted")
        left.setVisible(bool(left_out))
        lay.addWidget(left)
        row = QHBoxLayout()
        row.addStretch(1)
        self.go = QPushButton("Add to the queue")
        self.go.setObjectName("primary")
        self.go.clicked.connect(self.accept)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        row.addWidget(self.go)
        row.addWidget(cancel)
        lay.addLayout(row)
        self._ticked()
        self.resize(560, 480)
        fit_to_screen(self, 560, 480)

    def chosen(self) -> list[Path]:
        items = [self.list.item(i) for i in range(self.list.count())]
        return [Path(it.data(ROLE)) for it in items if it.checkState() == Qt.CheckState.Checked]

    def _ticked(self) -> None:
        set_applies(self.go, bool(self.chosen()), "Tick a result first.")
