"""The Planner's Moon view: when a named crater, valley or range is well lit, or with no name what is on the Moon's
day-night line on the night chosen above, with a picture of the Moon that marks them (#1302).

The view only shows and asks. The Planner tab (planner_panel.py) owns the planner's process, the night and the site,
and sends what `request` returns.
"""
from __future__ import annotations

from PySide6.QtCore import QStringListModel, Qt, Signal
from PySide6.QtWidgets import (QCompleter, QFormLayout, QHBoxLayout, QLineEdit, QPlainTextEdit, QPushButton, QSpinBox,
                               QSplitter, QVBoxLayout, QWidget)

from .common import muted, scaled_font, set_applies
from .picture import ImageView

NO_NAME = "For one feature only: type its name first."


class MoonView(QWidget):
    changed = Signal()                  # ask the planner again
    names_wanted = Signal(str)          # the names of features with this text in them
    save_wanted = Signal()

    def __init__(self):
        super().__init__()
        left = QWidget()
        lv = QVBoxLayout(left)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        lv.addLayout(form)
        self.feature = QLineEdit()
        self.feature.setPlaceholderText("Copernicus, Rupes Recta…")
        self.feature.setToolTip("A crater, valley, range or sea of the Moon. Leave it empty for what is on the "
                                "day-night line on the night chosen above")
        self.feature.setClearButtonEnabled(True)
        self.names = QStringListModel(self)
        comp = QCompleter(self.names, self)
        comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        comp.setFilterMode(Qt.MatchFlag.MatchContains)
        comp.activated.connect(lambda _t: self.changed.emit())
        self.feature.setCompleter(comp)
        self.feature.textEdited.connect(self._typed)
        self.feature.textChanged.connect(lambda _t: self._apply())
        self.feature.returnPressed.connect(self.changed.emit)
        form.addRow("Feature:", self.feature)
        self.nights = QSpinBox()
        self.nights.setRange(1, 400)
        self.nights.setValue(60)
        self.nights.setToolTip("How many nights to look through for the feature")
        self.nights.valueChanged.connect(lambda _=0: self.changed.emit() if self._name() else None)
        form.addRow("Nights ahead:", self.nights)
        self.show_btn = QPushButton("Show")
        self.show_btn.clicked.connect(self.changed.emit)
        form.addRow(self.show_btn)
        save_b = QPushButton("Save to library")
        save_b.setToolTip("Keep these times and the picture in the photo library (its _processed folder, under "
                          "_plans), as a run of its own")
        save_b.clicked.connect(self.save_wanted.emit)
        form.addRow(save_b)
        lv.addWidget(muted("A feature stands out while the Sun is low over it, for a night or two after its sunrise "
                           "and before its sunset. With no name, the features on the day-night line on the night "
                           "chosen above. The picture is north up: a star diagonal mirrors it."))
        lv.addStretch(1)
        left.setMaximumWidth(330)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setPlaceholderText("The times to look appear here.")
        self.text.setFont(scaled_font(mono=True, rel=0.9))
        self.image = ImageView("The Moon with the features marked appears here")
        right = QSplitter(Qt.Orientation.Vertical)
        right.addWidget(self.text)
        right.addWidget(self.image)
        right.setSizes([260, 490])
        right.setChildrenCollapsible(False)
        h = QHBoxLayout(self)
        h.addWidget(left)
        h.addWidget(right, 1)
        self._apply()

    def _name(self) -> str:
        return self.feature.text().strip()

    def _typed(self, text: str) -> None:
        if text.strip():
            self.names_wanted.emit(text.strip())
        else:
            self.changed.emit()          # emptied: back to the night's line

    def _apply(self) -> None:
        set_applies(self.nights, bool(self._name()), NO_NAME)

    def fill(self, settings: dict) -> None:
        """The nights ahead from the planner's settings, without asking again."""
        self.nights.blockSignals(True)
        self.nights.setValue(int(settings.get("nights", self.nights.value())))
        self.nights.blockSignals(False)

    def request(self) -> dict:
        return {"feature": self._name(), "nights": self.nights.value()}

    def save_request(self, night: str) -> tuple[dict, str]:
        """The options and title of a saved run of `moon`."""
        name = self._name()
        if not name:
            return {"--start": night}, f"The Moon on {night}"
        return {"--feature": name, "--start": night, "--nights": str(self.nights.value())}, f"{name} on the Moon"

    def show_names(self, names: list[str]) -> None:
        self.names.setStringList(names)
        if self.feature.hasFocus():
            self.feature.completer().complete()

    def show_result(self, res: dict) -> None:
        self.text.setPlainText(res.get("text", ""))
        self.image.show_file((res.get("images") or {}).get("moon"))
