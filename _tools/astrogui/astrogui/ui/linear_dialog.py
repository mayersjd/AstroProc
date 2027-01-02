"""Finish it yourself…, in the Results tab: a run's linear pictures, what has been done to each and what is left, and each one shown in its
folder, for Siril, PixInsight, GIMP and the like (#1539). Each picture is a card of its own (#1756)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QListWidgetItem, QPushButton, QVBoxLayout

from ..core import linear, runs
from .cards import CARD, Card, CardList
from .common import WrapLabel, copy_path, fit_to_screen, set_applies, show_in_folder

ROLE = Qt.ItemDataRole.UserRole


class LinearDialog(QDialog):
    def __init__(self, title: str, pictures: list[linear.Picture], parent=None, show=show_in_folder):
        super().__init__(parent)
        self.setWindowTitle(f"Finish it yourself: {title}")
        self.show_file = show
        lay = QVBoxLayout(self)
        lay.addWidget(WrapLabel("These pictures are linear, which means not stretched, so they look almost black at first. Open one in Siril, PixInsight, "
                                "GIMP or another program that reads 32-bit pictures. To do every step yourself, take an untouched one. "
                                "Save your work under another name, or in another folder, to keep the original."))
        n = len(pictures)
        more = " Each one further down has more done to it already." if [p.untouched for p in pictures] == [True] + [False] * (n - 1) else ""
        self.head = WrapLabel(f"<b>{n} pictures to choose from.</b>{more}" if n > 1 else "")
        self.head.setVisible(n > 1)
        lay.addWidget(self.head)
        self.list = CardList()
        self.list.setAccessibleName("Linear pictures")
        self.list.itemSelectionChanged.connect(self._chosen)
        self.list.itemActivated.connect(lambda _it: self.show_chosen())
        for i, p in enumerate(pictures, 1):
            kind = "untouched" if p.untouched else "partly done"
            card = Card(p.title, f"{i} of {n}, {kind}" if n > 1 else kind, (("Done", p.done), ("Left to do", p.left), self._files(p)))
            it = QListWidgetItem(card.as_text())
            it.setData(CARD, card)
            it.setData(ROLE, p)
            it.setToolTip(str(p.files[0]))
            self.list.addItem(it)
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.show_btn = QPushButton("Show in folder")
        self.show_btn.setObjectName("primary")
        self.show_btn.setToolTip("Show the file in your file manager")
        self.show_btn.clicked.connect(self.show_chosen)
        self.copy_btn = QPushButton("Copy path")
        self.copy_btn.setToolTip("Copy where the file is, to paste into another program's Open window")
        self.copy_btn.setAutoDefault(False)
        self.copy_btn.clicked.connect(self.copy_chosen)
        close = QPushButton("Close")
        close.setAutoDefault(False)
        close.clicked.connect(self.reject)
        row.addWidget(self.show_btn)
        row.addWidget(self.copy_btn)
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)
        if pictures:
            self.list.setCurrentRow(0)
        self._chosen()
        self.resize(720, 560)
        fit_to_screen(self, 720, 560)

    @staticmethod
    def _files(p: linear.Picture) -> tuple[str, str]:
        """("Files", "combined.fits (FITS, 94.6 MB) or combined_float32.tif (TIFF, 94.7 MB)")."""
        def one(f) -> str:
            kind = linear.FORMATS.get(f.suffix.lower(), f.suffix)
            try:
                return f"{f.name} ({kind}, {runs.human_size(f.stat().st_size)})"
            except OSError:
                return f"{f.name} ({kind})"
        return ("File" if len(p.files) == 1 else "Files", " or ".join(one(f) for f in p.files))

    def chosen(self) -> linear.Picture | None:
        return next((it.data(ROLE) for it in self.list.selectedItems()), None)

    def _chosen(self) -> None:
        for b in (self.show_btn, self.copy_btn):
            set_applies(b, self.chosen() is not None, "Choose a picture first.")

    def show_chosen(self) -> None:
        if (p := self.chosen()) is not None:
            self.show_file(p.files[0], self)

    def copy_chosen(self) -> None:
        if (p := self.chosen()) is not None:
            copy_path(p.files[0], self)
