"""Export for posting… (#1230): a finished picture as a JPEG sized for sharing, with a caption to copy.

The rules (which pictures, the caption, the size, the metadata) are in core/postexport.py; this draws the
box and writes the file.
"""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QPointF, Qt
from PySide6.QtGui import QColorSpace, QImage
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout,
                               QWidget)

from ..core import postexport as PE
from ..core.state import AppSettings
from .common import muted, show_in_folder
from .dialogs import pictures_dir

FOLDER_KEY = "export_folder"          # where exports went last time (AstroProc's settings)
SIZE_KEY = "export_longest"


def _levels(img: QImage):
    """The picture as numpy, levels of 0 to 255 with their fractions (H x W for grey, H x W x 3), from an 8- or
    16-bit JPEG, PNG or TIFF."""
    import numpy as np
    F = QImage.Format
    grey = img.format() in (F.Format_Grayscale8, F.Format_Grayscale16) or img.isGrayscale()
    if grey:
        g = img.convertToFormat(F.Format_Grayscale16)
        h, w, bpl = g.height(), g.width(), g.bytesPerLine()
        a = np.frombuffer(g.constBits(), np.uint16).reshape(h, bpl // 2)[:, :w]
    else:
        c = img.convertToFormat(F.Format_RGBX64)
        h, w, bpl = c.height(), c.width(), c.bytesPerLine()
        a = np.frombuffer(c.constBits(), np.uint16).reshape(h, bpl // 2)[:, :4 * w].reshape(h, w, 4)[..., :3]
    return a.astype(np.float32) / 257.0


def _qimage(a) -> QImage:
    import numpy as np
    a = np.ascontiguousarray(a)
    h, w = a.shape[:2]
    if a.ndim == 2:
        return QImage(a.data, w, h, w, QImage.Format.Format_Grayscale8).copy()
    return QImage(a.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()


def _profile(grey: bool) -> bytes:
    """sRGB as an ICC profile, from Qt; for a grey picture, a grey one with sRGB's tone curve and white (a
    one-channel JPEG can't carry an RGB profile, and Qt's JPEG writer adds none to a grey picture)."""
    cs = (QColorSpace(QPointF(0.3127, 0.3290), QColorSpace.TransferFunction.SRgb) if grey
          else QColorSpace(QColorSpace.NamedColorSpace.SRgb))
    return bytes(cs.iccProfile())


def export_picture(src, folder, longest: int, facts: dict) -> Path:
    """Writes the exported JPEG into `folder` (never inside _processed) and returns its path. Raises ValueError
    with the reason when it can't."""
    if PE.inside_processed(folder):
        raise ValueError("Pick a folder outside _processed: it keeps the results as the tools wrote them.")
    img = QImage(str(src))
    if img.isNull():
        raise ValueError(f"{Path(src).name} can't be read as a picture.")
    w, h = PE.size_for(img.width(), img.height(), longest)
    if (w, h) != (img.width(), img.height()):
        # in 16 bits: an 8-bit picture shrunk in 8 bits gets its steps back
        img = img.convertToFormat(QImage.Format.Format_RGBX64)
        img = img.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        a = PE.eight_bit(PE.sharpen(_levels(img)))
    else:
        a = PE.eight_bit(_levels(img))
    out = _qimage(a)                                          # a new image: nothing of the source's metadata
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    if not out.save(buf, "JPEG", PE.JPEG_QUALITY):
        raise ValueError("the JPEG couldn't be written")
    data = PE.only_ours(bytes(buf.data()), facts, _profile(a.ndim == 2))
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    name = PE.file_name(facts, src, longest if max(img.width(), img.height()) >= longest else 0)
    dest = folder / name
    k = 2
    while dest.exists():
        dest = folder / f"{Path(name).stem} ({k}).jpg"
        k += 1
    part = dest.with_name(dest.name + ".part")
    part.write_bytes(data)
    os.replace(part, dest)
    return dest


class ExportDialog(QDialog):
    """Export for posting: the size, the caption to edit and copy, and where to save it."""

    def __init__(self, picture, parent: QWidget | None = None, settings: AppSettings | None = None):
        super().__init__(parent)
        self.setWindowTitle("Export for posting")
        self.picture = Path(picture)
        self.settings = settings or AppSettings()
        self.facts = PE.facts(self.picture)
        self.saved: Path | None = None
        img = QImage(str(self.picture))
        self.src_size = (img.width(), img.height())
        lay = QVBoxLayout(self)
        lay.addWidget(muted(f"{self.picture.name}, {self.src_size[0]} × {self.src_size[1]}. A JPEG with an sRGB "
                            "colour profile, sharpened lightly after shrinking, never enlarged."))
        form = QFormLayout()
        row = QHBoxLayout()
        self.size = QComboBox()
        for n in PE.PRESETS:
            self.size.addItem(f"{n} px", n)
        self.size.addItem("Other…", 0)
        self.other = QSpinBox()
        self.other.setRange(200, 16000)
        self.other.setSingleStep(100)
        self.other.setSuffix(" px")
        want = int(self.settings.get(SIZE_KEY, PE.DEFAULT) or PE.DEFAULT)
        i = self.size.findData(want)
        self.size.setCurrentIndex(i if i >= 0 else self.size.count() - 1)
        self.other.setValue(want)
        self.size.currentIndexChanged.connect(self._size_changed)
        self.other.valueChanged.connect(self._say_size)
        row.addWidget(self.size)
        row.addWidget(self.other)
        self.size_note = QLabel()
        self.size_note.setObjectName("muted")
        row.addWidget(self.size_note, 1)
        form.addRow("Longest side:", row)
        frow = QHBoxLayout()
        self.folder = QLineEdit(str(self.settings.get(FOLDER_KEY) or pictures_dir()))
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        frow.addWidget(self.folder, 1)
        frow.addWidget(browse)
        form.addRow("Save in:", frow)
        lay.addLayout(form)
        lay.addWidget(QLabel("Caption:"))
        self.caption = QPlainTextEdit(PE.caption(self.facts))
        self.caption.setTabChangesFocus(True)
        self.caption.setToolTip("Written from the run's reports. The site and every file and folder name are "
                                "left out. Edit it as you like before copying.")
        lay.addWidget(self.caption, 1)
        crow = QHBoxLayout()
        copy = QPushButton("Copy caption")
        copy.clicked.connect(self.copy_caption)
        crow.addWidget(copy)
        crow.addStretch(1)
        lay.addLayout(crow)
        self.result = QLabel()
        self.result.setWordWrap(True)
        self.result.setTextFormat(Qt.TextFormat.RichText)
        self.result.linkActivated.connect(lambda _l: self.saved and show_in_folder(str(self.saved), self))
        lay.addWidget(self.result)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.export_btn = bb.addButton("Export", QDialogButtonBox.ButtonRole.AcceptRole)
        self.export_btn.setObjectName("primary")
        bb.accepted.connect(self.export)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._size_changed()
        self.resize(620, 460)

    def longest(self) -> int:
        n = int(self.size.currentData() or 0)
        return n or int(self.other.value())

    def _size_changed(self) -> None:
        self.other.setVisible(not self.size.currentData())
        self._say_size()

    def _say_size(self) -> None:
        w, h = PE.size_for(*self.src_size, self.longest())
        same = (w, h) == self.src_size
        self.size_note.setText(f"{w} × {h}" + (" (as it is: it's never enlarged)" if same else ""))

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Save exports in", self.folder.text() or pictures_dir())
        if d:
            self.folder.setText(d)

    def copy_caption(self) -> None:
        QApplication.clipboard().setText(self.caption.toPlainText())
        self.result.setText("Caption copied.")

    def export(self) -> Path | None:
        folder = self.folder.text().strip()
        if not folder:
            self.result.setText("Pick a folder to save it in.")
            return None
        try:
            self.saved = export_picture(self.picture, folder, self.longest(), self.facts)
        except (ValueError, OSError) as e:
            self.result.setText(f"⚠ {e}")
            return None
        self.settings.set(FOLDER_KEY, folder)
        self.settings.set(SIZE_KEY, self.longest())
        self.settings.save()
        self.result.setText(f"Saved {self.saved.name}. <a href='show'>Show in folder</a>")
        return self.saved


def open_export(picture, parent: QWidget | None = None) -> ExportDialog | None:
    """Opens Export for posting for a picture that can be exported; None for any other file."""
    if not PE.can_export(picture):
        return None
    dlg = ExportDialog(picture, parent)
    dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dlg.open()
    return dlg

