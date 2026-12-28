"""Print… in the Planner: a target's best night or an eclipse's shooting plan as a PDF, made by the planner and opened in
the system's PDF viewer, which prints it (#1299)."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QFormLayout, QVBoxLayout

from ..core.paths import app_dir
from .common import WrapCheckBox, fit_to_screen, muted, open_path

PAPER = "planner_paper"                          # the paper and the coordinates chosen last (AstroProc's settings)
COORDINATES = "planner_print_coordinates"
PAPERS = [("A4", "a4"), ("US Letter", "letter")]


class PrintDialog(QDialog):
    """The paper, and whether the page gives the site's coordinates."""

    def __init__(self, title: str, app_settings, parent=None):
        super().__init__(parent)
        self.app_settings = app_settings
        self.setWindowTitle("Print")
        self.paper = QComboBox()
        for label, key in PAPERS:
            self.paper.addItem(label, key)
        self.paper.setCurrentIndex(max(0, self.paper.findData(app_settings.get(PAPER))))
        self.coordinates = WrapCheckBox("Put the site's coordinates on the page")
        self.coordinates.setToolTip("Leave this off for a page you will pass on: it then has the site's name only")
        self.coordinates.setChecked(bool(app_settings.get(COORDINATES)))
        form = QFormLayout()
        form.addRow("Paper:", self.paper)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Make the PDF")
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(muted(f"{title}: made as a PDF in black on white, which opens in your PDF viewer. Print it from there."))
        lay.addLayout(form)
        lay.addWidget(self.coordinates)
        lay.addStretch(1)
        lay.addWidget(buttons)
        self.resize(420, max(200, int(self.sizeHint().height())))
        fit_to_screen(self)

    def choice(self) -> dict:
        return {"paper": self.paper.currentData(), "coordinates": self.coordinates.isChecked()}

    def _ok(self) -> None:
        self.app_settings.set(PAPER, self.choice()["paper"])
        self.app_settings.set(COORDINATES, self.choice()["coordinates"])
        self.app_settings.save()
        self.accept()


def keep_and_open(pdf: str, title: str, parent=None) -> Path:
    """The planner clears its own folder, so the page is copied to AstroProc's before it opens."""
    folder = app_dir() / "print"
    folder.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^\w .,()+-]+", "_", title).strip(" .") or "Plan"
    out = folder / f"{name}.pdf"
    n = 2
    while True:
        try:
            shutil.copyfile(pdf, out)
            break
        except PermissionError:                  # still open in a viewer, on Windows: beside it
            out = folder / f"{name} ({n}).pdf"
            n += 1
            if n > 20:
                raise
    open_path(out, parent)
    return out
