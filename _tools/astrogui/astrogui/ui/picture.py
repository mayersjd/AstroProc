"""A picture that scales to the room it has (the Planner's views)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QLabel, QSizePolicy

from .common import open_path


class ImageView(QLabel):
    """A picture that scales to the space it has; double-click opens the file."""

    def __init__(self, empty: str = ""):
        super().__init__(empty)
        self._empty = empty
        self.setObjectName("empty")          # the hint in the empty-view colour
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(200, 150)
        # A label with a picture asks for the picture's own size, so it could grow with the window but never shrink
        # (and a drawn framing kept its first size). Ignoring the hint makes the layout hand it whatever room it has.
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.path: str | None = None
        self._pix = None
        self.setToolTip("Double-click to open the picture")

    def show_file(self, path: str | None) -> None:
        self.path = path
        self._pix = QPixmap(path) if path and Path(path).exists() else None
        self._rescale()

    def _rescale(self) -> None:
        if self._pix is None or self._pix.isNull():
            self.setPixmap(QPixmap())
            self.setText(self._empty)            # setPixmap cleared the hint: the pane was left blank
            return
        dpr = self.devicePixelRatioF()
        pm = self._pix.scaled(self.size() * dpr, Qt.AspectRatioMode.KeepAspectRatio,
                              Qt.TransformationMode.SmoothTransformation)
        pm.setDevicePixelRatio(dpr)
        self.setPixmap(pm)

    def sizeHint(self):  # noqa: N802
        return QSize(480, 360)

    def minimumSizeHint(self):  # noqa: N802
        return QSize(200, 150)

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self._rescale()

    def mouseDoubleClickEvent(self, ev):  # noqa: N802
        if self.path:
            open_path(Path(self.path), self)
