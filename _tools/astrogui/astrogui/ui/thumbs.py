"""Thumbnails loaded off the window's thread: the Results tab's pictures and the gallery's covers."""
from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, QSize, Signal
from PySide6.QtGui import QImage, QImageReader

THUMB = 200


class ThumbSignals(QObject):
    loaded = Signal(str, int, QImage)       # path, generation, picture


class ThumbJob(QRunnable):
    """Read one picture at most `size` px on its long side, and send it with the generation it was asked for."""

    def __init__(self, path: str, gen: int, signals: ThumbSignals, size: int = THUMB):
        super().__init__()
        self.path, self.gen, self.signals, self.size = path, gen, signals, size

    def run(self) -> None:
        r = QImageReader(self.path)
        r.setAutoTransform(True)
        sz = r.size()
        if sz.isValid() and sz.width() > 0 and sz.height() > 0:
            s = min(1.0, self.size / max(sz.width(), sz.height()))
            r.setScaledSize(QSize(max(1, int(sz.width() * s)), max(1, int(sz.height() * s))))
        img = r.read()
        if not img.isNull():
            try:
                self.signals.loaded.emit(self.path, self.gen, img)
            except RuntimeError:
                pass    # the panel (and its signals) was closed while this picture loaded: nobody wants it now
