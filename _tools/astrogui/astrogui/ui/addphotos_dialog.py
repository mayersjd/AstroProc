"""Add photos…: copy photos from a camera card or a download folder into the photo library, where the tools find
them (#479). The plan and the copying are astrogui/core/addphotos.py; this is the form around them."""
from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QDateEdit, QDialog, QFileDialog, QFormLayout,
                               QHBoxLayout, QMessageBox, QProgressDialog, QPushButton, QRadioButton,
                               QVBoxLayout)

from ..core import addphotos as A
from .common import STATUS_COLOUR, WrapLabel, fit_to_screen, help_link, muted, set_applies

KIND_LABELS = {"lights": "Lights: photos of the target", "darks": "Darks", "flats": "Flats", "bias": "Bias",
               "dark flats": "Dark flats"}
LIBRARY_DOC = "docs/LIBRARY.md"
ERROR = STATUS_COLOUR["failed"]


class AddPhotosDialog(QDialog):
    added = Signal(str)                 # the target's folder, once something was copied
    help_requested = Signal(str)        # a guide to show in the Help tab

    def __init__(self, library: str, parent=None, start: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Add photos to the library")
        self.library = Path(library)
        self.start = start
        self.files: list[Path] = []
        self.plan: A.Plan | None = None
        lay = QVBoxLayout(self)
        lay.addWidget(WrapLabel(
            "Copy photos from a camera card or another folder into your photo library, into the folders the tools "
            "look for. Your files are copied, never moved or changed."))

        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        row = QHBoxLayout()
        pick = QPushButton("Choose files…")
        pick.clicked.connect(self._pick_files)
        folder = QPushButton("Choose a folder…")
        folder.setToolTip("Every file in the folder (not its subfolders)")
        folder.clicked.connect(self._pick_folder)
        row.addWidget(pick)
        row.addWidget(folder)
        row.addStretch(1)
        form.addRow("Files:", row)
        self.files_lab = muted("No files chosen yet.")
        form.addRow("", self.files_lab)

        self.kind = QComboBox()
        for key, label in KIND_LABELS.items():
            self.kind.addItem(label, key)
        self.kind.currentIndexChanged.connect(self._update)
        form.addRow("They are:", self.kind)

        self.target = QComboBox()
        self.target.setEditable(True)
        self.target.addItems(A.existing_targets(self.library))
        self.target.setCurrentText("")
        self.target.lineEdit().setPlaceholderText("e.g. M42 - Orion Nebula, NGC 7000, Jupiter, Moon, C2020 F3 NEOWISE")
        self.target.currentTextChanged.connect(self._update)
        form.addRow("Target:", self.target)
        form.addRow("", help_link(
            "A deep-sky object's folder starts with its catalogue name (M42, NGC 7000); a planet's, the Sun's or the "
            "Moon's holds its name; a comet's starts with its designation. More: "
            f'<a href="help:{LIBRARY_DOC}">Library folders</a>.', self._help))

        self.by_file = QRadioButton("From each file's time (noon to noon, as the tools count nights)")
        self.one_night = QRadioButton("All in one night:")
        self.by_file.setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.by_file)
        group.addButton(self.one_night)
        self.night = QDateEdit(QDate.currentDate().addDays(-1))
        self.night.setCalendarPopup(True)
        self.night.setDisplayFormat("yyyy-MM-dd")
        for w in (self.by_file, self.one_night):
            w.toggled.connect(self._update)
        self.night.dateChanged.connect(self._update)
        nrow = QHBoxLayout()
        nrow.addWidget(self.one_night)
        nrow.addWidget(self.night)
        nrow.addStretch(1)
        nbox = QVBoxLayout()
        nbox.addWidget(self.by_file)
        nbox.addLayout(nrow)
        form.addRow("Night:", nbox)
        lay.addLayout(form)

        self.preview = WrapLabel("")
        self.preview.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.preview)
        lay.addStretch(1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.copy_btn = QPushButton("Copy")
        self.copy_btn.setObjectName("primary")
        self.copy_btn.setDefault(True)
        self.copy_btn.clicked.connect(self._copy)
        buttons.addWidget(cancel)
        buttons.addWidget(self.copy_btn)
        lay.addLayout(buttons)
        self.resize(640, 460)
        fit_to_screen(self, 640, 460)
        self._update()

    # ---------------------------------------------------------------- choosing
    def _help(self, rel: str) -> None:
        self.help_requested.emit(rel)

    def _pick_files(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(self, "Photos to add", self.start or str(Path.home()))
        if names:
            self.set_files([Path(n) for n in names])

    def _pick_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Folder of photos to add", self.start or str(Path.home()))
        if d:
            self.set_files(sorted(p for p in Path(d).iterdir() if p.is_file() and not p.name.startswith(".")))

    def set_files(self, files: list[Path]) -> None:
        self.files = list(files)
        if self.files:
            self.start = str(self.files[0].parent)
            try:                                       # "All in one night" starts at the first file's night
                first = min(A.file_time(f) for f in self.files)
                self.night.setDate(A.night_of(first))
            except OSError:
                pass
        self._update()

    # ---------------------------------------------------------------- the plan
    def _update(self, *_a) -> None:
        self.night.setEnabled(self.one_night.isChecked())
        n = len(self.files)
        self.files_lab.setText(f"{n} file{'s' if n != 1 else ''} chosen, {human(sum(_size(f) for f in self.files))}"
                               if n else "No files chosen yet.")
        target = self.target.currentText().strip()
        self.plan, why = self._make_plan(n, target)
        self.preview.setText(self._describe(target) if self.plan else
                             (f"<span style='color:{ERROR}'>{why}</span>" if n and target else ""))
        set_applies(self.copy_btn, self.plan is not None and not why and bool(self.plan.to_copy),
                    why or "Every file is already in the library.")

    def _make_plan(self, n: int, target: str):
        """The copy plan for the chosen files and target, and why it can't go ahead ("" when it can)."""
        if not n:
            return None, "Choose the files to copy first."
        if not target:
            return None, "Type or pick the target first."
        why = A.target_problem(target)
        if why:
            return None, why
        try:
            night = self.night.date().toPython() if self.one_night.isChecked() else None
            plan = A.plan(self.files, self.library, target, self.kind.currentData(), night)
        except (OSError, ValueError) as e:
            return None, str(e)
        return plan, (A.space_problem(plan, self.library) if plan else why)

    def _describe(self, target: str) -> str:
        p = self.plan
        sub = A.KINDS[self.kind.currentData()]
        lines = [f"<b>{_esc(target)}/{_esc(n.isoformat())}/{_esc(sub) + '/' if sub else ''}</b>: {k} file{'s' if k != 1 else ''}"
                 for n, k in sorted(p.nights.items())]
        skipped = len(p.copies) - len(p.to_copy)
        renamed = sum(1 for c in p.to_copy if c.dest.name != c.src.name)
        more = []
        if skipped:
            more.append(f"{skipped} already there, skipped")
        if renamed:
            more.append(f"{renamed} renamed, because a different file has the name")
        return (f"Copies {len(p.to_copy)} file{'s' if len(p.to_copy) != 1 else ''} "
                f"({human(p.bytes)}) into {_esc(str(self.library))}:<br>" + "<br>".join(lines)
                + (f"<br>{'; '.join(more)}." if more else ""))

    # ---------------------------------------------------------------- copying
    def _copy(self) -> None:
        if not self.plan or not self.plan.to_copy:
            return
        todo = self.plan.to_copy
        bar = QProgressDialog("Copying…", "Stop", 0, len(todo), self)
        bar.setWindowTitle("Add photos")
        bar.setWindowModality(Qt.WindowModality.WindowModal)
        bar.setMinimumDuration(300)

        def progress(done, total, _bytes):
            bar.setValue(done)
            bar.setLabelText(f"Copying… {done} of {total}")
            QApplication.processEvents()

        res = A.copy_plan(self.plan, progress, bar.wasCanceled)
        bar.close()
        target = self.library / self.target.currentText().strip()
        text = f"Copied {res['copied']} file{'s' if res['copied'] != 1 else ''} into {target}."
        if res["skipped"]:
            text += f" {res['skipped']} were already there."
        if res["cancelled"]:
            text += " Stopped before the rest: press Copy again to copy them (the ones copied are skipped)."
        if res["failed"]:
            text += "\n\nNot copied:\n" + "\n".join(f"{n}: {why}" for n, why in res["failed"][:10])
        (QMessageBox.warning if res["failed"] else QMessageBox.information)(self, "Add photos", text)
        if res["copied"]:
            self.added.emit(str(target))
        if res["copied"] and not res["failed"] and not res["cancelled"]:
            self.accept()
        else:
            self._update()


def human(n: int) -> str:
    """A size in the unit that reads best: 512 KB, 37 MB, 1.4 GB."""
    for unit, k in (("GB", 1024 ** 3), ("MB", 1024 ** 2)):
        if n >= k:
            return f"{n / k:,.1f} {unit}" if unit == "GB" else f"{n / k:,.0f} {unit}"
    return f"{max(n, 0) / 1024:,.0f} KB"


def _size(p: Path) -> int:
    try:
        return p.stat().st_size
    except OSError:
        return 0


def _esc(text: str) -> str:
    return html.escape(text)
