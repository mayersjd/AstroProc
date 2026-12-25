"""The file viewer (#81): one reusable window with a tab for each open file of a result.

Pictures keep the picture viewer's zoom (wheel), pan (drag) and Left / Right for the folder's previous and
next picture; a 16-bit or 32-bit TIFF and a FITS picture are stretched for display, a FITS file's header
and parts show beside it. GIFs play; MP4s play through Qt Multimedia when it is there. JSON shows as a tree
(and as raw text), CSV as a table that sorts and can be edited and saved (core/fileview.py keeps every
other byte), Markdown and HTML rendered, text and logs with Find (a log opens at its end), and SER, NPY
and NPZ as a short summary. Every tab keeps Open externally and Show in folder.

A CSV in a run that is still being written opens read-only and says why: `writing(path)` (from the main
window) tells. A file bigger than core.fileview.LARGE_BYTES asks before it loads.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QSortFilterProxyModel, Qt
from PySide6.QtGui import QColor, QImage, QKeySequence, QMovie, QPen, QPixmap, QShortcut, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QDialog, QGraphicsEllipseItem, QGraphicsPixmapItem,
                               QGraphicsScene, QGraphicsView, QLabel,
                               QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QStackedWidget,
                               QTableView, QTabWidget, QTextBrowser, QToolTip, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from ..core import chartobjects, contactsheet
from ..core import fileview as FV
from . import look
from .common import (GOLD, ElidedLabel, FlowLayout, ask_choice, copy_path, copy_picture, fit_to_screen, open_path, set_applies,
                     show_in_folder)

MAX_TREE = 20000           # JSON tree rows shown before the rest are left to the raw text
WRITING = "Read only: a run is still writing this folder. It can be edited once the run ends or pauses."


def _buttons(path: str, parent: QWidget, extra=()) -> FlowLayout:
    """A tab's button row: its own buttons, then Open externally, Show in folder and Copy path (#221)."""
    row = FlowLayout()
    for text, fn, tip in (*extra,
                          ("Open externally", lambda: open_path(path, parent), "Open it in your system's program"),
                          ("Show in folder", lambda: show_in_folder(path, parent), "Show the file in your file manager"),
                          ("Copy path", lambda: copy_path(path, parent),
                           "Copy the file's full path, to paste into a bug report or another program")):
        b = QPushButton(text)
        b.setToolTip(tip)
        b.setAutoDefault(False)
        b.clicked.connect(fn)
        row.addWidget(b)
    return row


# ------------------------------------------------------------------------------------- pictures
class ZoomView(QGraphicsView):
    on_hover = None          # fn(scene point, global point), when the picture has something to say on hover
    on_click = None          # fn(scene point, global point), for a click that didn't drag the picture
    _pressed = None

    def wheelEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        f = 1.25 if ev.angleDelta().y() > 0 else 0.8
        self.scale(f, f)

    def mousePressEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        self._pressed = ev.position().toPoint() if ev.button() == Qt.MouseButton.LeftButton else None
        super().mousePressEvent(ev)

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        super().mouseReleaseEvent(ev)
        at, start, self._pressed = ev.position().toPoint(), self._pressed, None
        if self.on_click is not None and start is not None and ev.button() == Qt.MouseButton.LeftButton \
                and (at - start).manhattanLength() < QApplication.startDragDistance():
            self.on_click(self.mapToScene(at), ev.globalPosition().toPoint())

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        super().mouseMoveEvent(ev)
        if self.on_hover is not None and not ev.buttons():
            self.on_hover(self.mapToScene(ev.position().toPoint()), ev.globalPosition().toPoint())


def qimage_array(img: QImage):
    """A 16-bit or floating-point QImage's pixels as a numpy array (H x W, or H x W x 3); None for an
    8-bit one, which shows as it is."""
    import numpy as np
    f, w, h, bpl = img.format(), img.width(), img.height(), img.bytesPerLine()
    F = QImage.Format
    if f == F.Format_Grayscale16:
        return np.frombuffer(img.constBits(), np.uint16).reshape(h, bpl // 2)[:, :w].copy()
    if f in (F.Format_RGBX64, F.Format_RGBA64, F.Format_RGBA64_Premultiplied):
        return np.frombuffer(img.constBits(), np.uint16).reshape(h, bpl // 2)[:, :4 * w].reshape(h, w, 4)[..., :3].copy()
    if f in (F.Format_RGBX32FPx4, F.Format_RGBA32FPx4, F.Format_RGBA32FPx4_Premultiplied):
        a = np.frombuffer(img.constBits(), np.float32).reshape(h, bpl // 4)[:, :4 * w].reshape(h, w, 4)[..., :3]
        return a[..., 0].copy() if np.array_equal(a[..., 0], a[..., 1]) and np.array_equal(a[..., 0], a[..., 2]) else a.copy()
    return None


def array_qimage(a) -> QImage:
    """An 8-bit numpy picture (H x W or H x W x 3) as a QImage."""
    import numpy as np
    a = np.ascontiguousarray(a)
    h, w = a.shape[:2]
    if a.ndim == 2:
        return QImage(a.data, w, h, w, QImage.Format.Format_Grayscale8).copy()
    return QImage(a.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()


def picture_of(path: str) -> tuple[QPixmap, str, FV.FitsView | None]:
    """A file as the picture viewer shows it: (pixmap, a note on how it was shown, a FITS file's view)."""
    kind = FV.kind_of(path)
    if kind == "fits":
        import numpy as np
        fv = FV.read_fits(path)
        if fv.data is None:
            return QPixmap(), fv.note, fv
        a, note = FV.stretch(np.flipud(np.asarray(fv.data)))         # FITS rows run from the bottom up
        return QPixmap.fromImage(array_qimage(a)), f"{fv.note}, {note}", fv
    img = QImage(path)
    arr = qimage_array(img) if kind == "tiff" and not img.isNull() else None
    if arr is not None:
        a, note = FV.stretch(arr)
        return QPixmap.fromImage(array_qimage(a)), note, None
    return QPixmap.fromImage(img) if kind == "tiff" else QPixmap(path), "", None


class PictureView(QWidget):
    """A picture fit to the window; wheel to zoom, drag to pan, Left / Right for the previous / next one of
    `paths` (a folder's pictures). A contact sheet says on hover why a frame was rejected (#225); a finished
    picture with known objects in it says what one is on a click (#1291)."""

    def __init__(self, paths: list[str], index: int, parent=None):
        super().__init__(parent)
        self.paths, self.index = paths, index
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.scene = QGraphicsScene(self)
        self.view = ZoomView(self.scene)
        self.view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.view.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.view.setMouseTracking(True)
        self.view.viewport().setMouseTracking(True)
        self.view.on_hover = self._hover
        self.view.on_click = self._click
        self.objects: chartobjects.Objects | None = None
        self.ring: QGraphicsEllipseItem | None = None
        self.sheet: contactsheet.Sheet | None = None
        self._tip = ""
        self.header = QPlainTextEdit()          # a FITS file's header and parts
        self.header.setReadOnly(True)
        self.header.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        split = QSplitter()
        split.addWidget(self.view)
        split.addWidget(self.header)
        split.setStretchFactor(0, 3)
        lay.addWidget(split, 1)
        self.lab = ElidedLabel(min_width=80, hint_cap=640)
        self.lab.setObjectName("muted")
        lay.addWidget(self.lab)
        row = FlowLayout()
        for text, art, fn, tip in (
                ("◀", "left", lambda: self.step(-1), "Previous picture (Left)"),
                ("Fit", "", self.fit, "The whole picture in the window"),
                ("100 %", "", self.actual, "One screen pixel per picture pixel"),
                ("▶", "right", lambda: self.step(1), "Next picture (Right)"),
                ("Open externally", "", lambda: open_path(self.path, self), "Open it in your system's program"),
                ("Show in folder", "", lambda: show_in_folder(self.path, self), "Show the file in your file manager"),
                ("Copy path", "", lambda: copy_path(self.path, self),
                 "Copy the picture's full path, to paste into a bug report or another program"),
                ("Copy picture", "", self.copy_picture,
                 "Copy the picture as it is shown, to paste into a message or another program"),
                ("Export for posting…", "", self.export_for_posting,
                 "A JPEG sized for sharing, with an sRGB profile, and a caption written from the run")):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.setAutoDefault(False)
            if art:
                look.decorate(b, art, glyph=text)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        for key, d in ((Qt.Key.Key_Left, -1), (Qt.Key.Key_Right, 1)):
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(lambda d=d: self.step(d))
        self.item: QGraphicsPixmapItem | None = None
        self.load()

    @property
    def path(self) -> str:
        return self.paths[self.index]

    def copy_picture(self) -> bool:
        """The picture shown, on the clipboard (#221): the one on screen, so a FITS file copies as it is shown."""
        pix = self.item.pixmap() if self.item is not None else None
        return copy_picture(pix if pix is not None and not pix.isNull() else self.path, self, Path(self.path).name)

    def export_for_posting(self):
        """Export for posting… (#1230), for a finished picture; a note for any other file."""
        from .export_dialog import open_export
        dlg = open_export(self.path, self)
        if dlg is None:
            self.lab.setText(f"{Path(self.path).name}: only a finished JPEG, PNG or TIFF can be exported for posting "
                             "(not a linear file)")
        return dlg

    def load(self) -> None:
        p = self.path
        try:
            pm, note, fv = picture_of(p)
        except (OSError, ValueError, ImportError) as e:
            pm, note, fv = QPixmap(), f"couldn't read it: {e}", None
        self.scene.clear()
        self.ring = None
        self.item = self.scene.addPixmap(pm)
        self.scene.setSceneRect(self.item.boundingRect())
        self.header.setVisible(fv is not None)
        if fv is not None:
            self.header.setPlainText("Parts of this file:\n" + "\n".join(fv.parts) + "\n\n" + fv.header)
        self.sheet = contactsheet.load(p)
        self._tip = ""
        QToolTip.hideText()
        self.objects = None if self.sheet else chartobjects.load(p, pm.width(), pm.height())
        hint = ("   Point at a frame to see why it was rejected." if self.sheet else
                "   Click an object to see what it is." if self.objects else "")
        extra = f"   {note}" if note else ""
        self.line = (f"{p}   ({pm.width()} × {pm.height()})   {self.index + 1} of {len(self.paths)}{extra}{hint}")
        self.lab.setText(self.line)
        self.fit()
        title = getattr(self.window(), "picture_changed", None)
        if title:
            title(self)

    def _hover(self, at, global_pos) -> None:
        text = self.sheet.text_at(at.x(), at.y()) if self.sheet else None
        if text:
            QToolTip.showText(global_pos, text, self.view)
        elif self._tip:
            QToolTip.hideText()
        self._tip = text or ""

    def _click(self, at, global_pos) -> None:
        """A click on a finished picture: the object there ringed, with what it is under the picture and beside the
        pointer. A click on bare sky takes that away again."""
        if self.objects is None:
            return
        zoom = max(self.view.transform().m11(), 1e-6)            # screen pixels for each of the picture's
        o = self.objects.at(at.x(), at.y(), chartobjects.NEAR_PX / zoom)
        if self.ring is not None:
            self.scene.removeItem(self.ring)
            self.ring = None
        if o is None:
            self.lab.setText(self.line)
            QToolTip.hideText()
            return
        r = max(self.objects.radius(o), 14 / zoom)
        x, y = o["x"] * self.objects.scale, o["y"] * self.objects.scale
        pen = QPen(QColor(GOLD), 2)
        pen.setCosmetic(True)                                    # as thick at any zoom
        self.ring = self.scene.addEllipse(x - r, y - r, 2 * r, 2 * r, pen)
        self.scene.setSceneRect(self.item.boundingRect())
        lines = chartobjects.text(o)
        self.lab.setText("  ·  ".join(lines))
        QToolTip.showText(global_pos, "\n".join(lines), self.view)

    def step(self, d: int) -> None:
        if self.paths:
            self.index = (self.index + d) % len(self.paths)
            self.load()

    def fit(self) -> None:
        if self.item:
            self.view.resetTransform()
            self.view.fitInView(self.item, Qt.AspectRatioMode.KeepAspectRatio)

    def actual(self) -> None:
        self.view.resetTransform()

    def showEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        super().showEvent(ev)
        self.fit()


# ---------------------------------------------------------------------------------- other kinds
class _Tab(QWidget):
    """A tab: its content, a line under it, and the button row."""

    def __init__(self, path: str, parent=None, extra=()):
        super().__init__(parent)
        self.path = path
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.line = QLabel()
        self.line.setObjectName("muted")
        self.line.setWordWrap(True)
        self.extra = extra

    def finish(self, content: QWidget, line: str = "") -> None:
        self.lay.addWidget(content, 1)
        self.line.setText(line)
        self.line.setVisible(bool(line))
        self.lay.addWidget(self.line)
        self.lay.addLayout(_buttons(self.path, self, self.extra))

    def can_close(self) -> bool:
        return True


class TextTab(_Tab):
    """Plain text with Find; a log opens at its end."""

    def __init__(self, path: str, log: bool = False, parent=None):
        super().__init__(path, parent)
        self.text = QPlainTextEdit(FV.read_text(path))
        self.text.setReadOnly(True)
        self.find = QLineEdit()
        self.find.setPlaceholderText("Find (Enter for the next)")
        self.find.setClearButtonEnabled(True)
        self.find.returnPressed.connect(self.find_next)
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.find)
        v.addWidget(self.text, 1)
        self.finish(box)
        if log:
            self.text.moveCursor(self.text.textCursor().MoveOperation.End)

    def find_next(self) -> bool:
        """The next place the Find text is, from the cursor, going round to the top once."""
        s = self.find.text()
        if not s:
            return False
        if self.text.find(s):
            return True
        self.text.moveCursor(self.text.textCursor().MoveOperation.Start)
        return self.text.find(s)


class RichTab(_Tab):
    """Markdown or HTML rendered (HTML as Qt's text browser can: no scripts or styles beyond the basics)."""

    def __init__(self, path: str, kind: str, parent=None):
        super().__init__(path, parent)
        self.browser = QTextBrowser()
        self.browser.setOpenExternalLinks(True)
        text = FV.read_text(path)
        self.browser.setSearchPaths([str(Path(path).parent)])
        if kind == "markdown":
            self.browser.setMarkdown(text)
        else:
            self.browser.setHtml(text)
        self.finish(self.browser, "" if kind == "markdown" else "A basic rendering: Open externally shows it in your browser.")


class JsonTab(_Tab):
    """A JSON file as a tree, with its raw text a click away."""

    def __init__(self, path: str, parent=None):
        super().__init__(path, parent, (("Raw text", self.toggle, "The file as it is, or the tree"),))
        self.stack = QStackedWidget()
        value, text, err = FV.read_json(path)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Key", "Value"])
        self.raw = QPlainTextEdit(text)
        self.raw.setReadOnly(True)
        self.stack.addWidget(self.tree)
        self.stack.addWidget(self.raw)
        self.count = 0
        if err is None:
            self._fill(self.tree.invisibleRootItem(), value)
            self.tree.expandToDepth(0)
            self.tree.resizeColumnToContents(0)
        else:
            self.stack.setCurrentWidget(self.raw)
        line = f"Not valid JSON ({err}): shown as text." if err else (
            f"Only the first {MAX_TREE} entries are in the tree; Raw text has them all." if self.count >= MAX_TREE else "")
        self.finish(self.stack, line)

    def _fill(self, parent: QTreeWidgetItem, value) -> None:
        for key, shown, child in FV.json_rows(value):
            if self.count >= MAX_TREE:
                return
            self.count += 1
            item = QTreeWidgetItem(parent, [key, shown])
            if child is not None:
                self._fill(item, child)

    def toggle(self) -> None:
        self.stack.setCurrentIndex(1 - self.stack.currentIndex())


class CsvTab(_Tab):
    """A CSV as a table that sorts by a click on a column, and can be edited and saved (cells only; the
    file keeps its columns, order, encoding and line endings, and a .bak of it as it was)."""

    def __init__(self, path: str, writing: bool, parent=None):
        super().__init__(path, parent, (("Save", self.save, "Save the edited cells (a copy of the file as it was "
                                                             "goes to .bak)"),))
        self.doc = FV.read_csv(path)
        self.model = QStandardItemModel()
        rows = self.doc.rows
        width = max((len(r) for r in rows), default=0)
        self.model.setColumnCount(width)
        if rows:
            self.model.setHorizontalHeaderLabels(rows[0] + [""] * (width - len(rows[0])))
        for r in rows[1:]:
            self.model.appendRow([QStandardItem(c) for c in r] + [QStandardItem("") for _ in range(width - len(r))])
        proxy = QSortFilterProxyModel(self)
        proxy.setSourceModel(self.model)
        self.table = QTableView()
        self.table.setModel(proxy)
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(-1, Qt.SortOrder.AscendingOrder)       # as in the file until a column is clicked
        self.dirty = False
        self.writing = writing
        self.model.itemChanged.connect(self._changed)
        self.finish(self.table, WRITING if writing else "")
        self.save_btn = self.findChildren(QPushButton)[0]
        if writing:
            self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._grey()

    def _grey(self) -> None:
        set_applies(self.save_btn, self.dirty and not self.writing,
                    WRITING if self.writing else "Edit a cell first: nothing has changed.")

    def _changed(self, _item) -> None:
        self.dirty = self.rows() != self.doc.rows
        self._grey()
        tabs = self.window()
        if hasattr(tabs, "mark"):
            tabs.mark(self, self.dirty)

    def rows(self) -> list[list[str]]:
        """The table's cells in the file's own order, each record as long as it was (an edited cell past a
        short record's end lengthens it)."""
        out = [list(self.doc.rows[0])] if self.doc.rows else []
        for i, old in enumerate(self.doc.rows[1:]):
            cells = [self.model.item(i, c).text() for c in range(self.model.columnCount())]
            keep = max(len(old), max((c + 1 for c, v in enumerate(cells) if v), default=0))
            out.append(cells[:keep])
        return out

    def save(self) -> bool:
        try:
            FV.save_csv(self.doc, self.rows())
        except FV.ChangedOnDisk:
            if not ask_choice(self, "Save table", f"“{Path(self.path).name}” changed on disk since it was opened. "
                                                   "Save your edits over it?", "Save over it", "Don't save"):
                return False
            FV.save_csv(self.doc, self.rows(), force=True)
        except OSError as e:
            QMessageBox.warning(self, "Save table", f"Couldn't save {self.path}:\n\n{e}")
            return False
        self.dirty = False
        self._changed(None)
        return True

    def can_close(self) -> bool:
        if not self.dirty:
            return True
        if ask_choice(self, "Close table", f"Save your edits to “{Path(self.path).name}” first?", "Save", "Don't save"):
            return self.save()
        return True


class MovieTab(_Tab):
    """A GIF, playing."""

    def __init__(self, path: str, parent=None):
        super().__init__(path, parent, (("Pause", self.toggle, "Pause or play"),))
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.movie = QMovie(path)
        self.label.setMovie(self.movie)
        self.movie.start()
        self.finish(self.label, f"{self.movie.frameCount()} frames" if self.movie.frameCount() > 0 else "")

    def toggle(self) -> None:
        self.movie.setPaused(self.movie.state() == QMovie.MovieState.Running)


class VideoTab(_Tab):
    """An MP4, playing through Qt Multimedia; where that can't play it, a line says so."""

    def __init__(self, path: str, parent=None):
        super().__init__(path, parent, (("Play / pause", self.toggle, "Play or pause"),))
        self.player = None
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
            from PySide6.QtMultimediaWidgets import QVideoWidget
        except ImportError:
            self.finish(QLabel(), "This computer's Qt can't play videos: Open externally plays it.")
            return
        video = QVideoWidget()
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(video)
        self.player.setSource(QUrl.fromLocalFile(str(Path(path).resolve())))
        self.player.errorOccurred.connect(lambda *_: self.line.setText(
            f"It can't play here ({self.player.errorString()}): Open externally plays it."))
        self.finish(video, "")
        self.player.play()

    def toggle(self) -> None:
        if self.player is None:
            return
        from PySide6.QtMultimedia import QMediaPlayer
        playing = self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        self.player.pause() if playing else self.player.play()

    def can_close(self) -> bool:
        if self.player is not None:
            self.player.stop()
        return True


class SummaryTab(_Tab):
    """A SER video, NPY or NPZ file in a few lines (its data isn't loaded)."""

    def __init__(self, path: str, parent=None):
        super().__init__(path, parent)
        lab = QLabel("\n".join(FV.summary(path)))
        lab.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.finish(lab)


def make_tab(path: str, kind: str, pictures: list[str] | None, writing: bool) -> QWidget:
    """The tab for a file of kind `kind` (core.fileview.kind_of)."""
    if kind in ("picture", "tiff", "fits"):
        paths = pictures if pictures and path in pictures else [path]
        return PictureView(paths, paths.index(path))
    makers = {"movie": MovieTab, "video": VideoTab, "json": JsonTab, "summary": SummaryTab,
              "text": TextTab, "log": lambda p: TextTab(p, log=True),
              "markdown": lambda p: RichTab(p, "markdown"), "html": lambda p: RichTab(p, "html"),
              "csv": lambda p: CsvTab(p, writing)}
    return makers[kind](path)


class FileViewer(QDialog):
    """One window, a tab for each open file. open_file() opens a file, or shows its tab when it is open."""

    def __init__(self, parent=None, writing: Callable[[Path], bool] | None = None):
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.setWindowTitle("Files")
        self.writing = writing
        self.resize(1200, 850)
        fit_to_screen(self, 1200, 850)
        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(lambda _i: self._title())
        lay.addWidget(self.tabs)
        sc = QShortcut(QKeySequence(QKeySequence.StandardKey.Close), self)
        sc.activated.connect(lambda: self.close_tab(self.tabs.currentIndex()))

    def _find(self, path: str) -> int:
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if getattr(w, "path", None) == path or path in (getattr(w, "paths", None) or ()):
                return i
        return -1

    def open_file(self, path, pictures: list[str] | None = None) -> QWidget | None:
        """The file's tab (a new one, or its tab when it is already open); None when it isn't opened (a
        kind the viewer doesn't show goes to the system's program; a large file the user didn't want)."""
        path = str(path)
        kind = FV.kind_of(path)
        if kind is None:
            open_path(path, self.parentWidget())
            return None
        i = self._find(path)
        if i >= 0:
            w = self.tabs.widget(i)
            if isinstance(w, PictureView) and w.path != path:
                w.index = w.paths.index(path)
                w.load()
            self.tabs.setCurrentIndex(i)
            return w
        if FV.too_large(path) and not ask_choice(
                self, "Open file", f"“{Path(path).name}” is {Path(path).stat().st_size / 1e6:.0f} MB, and may take "
                                   "a while to load here. Open it anyway?", "Open it", "Don't open"):
            return None
        writing = bool(self.writing and self.writing(Path(path)))
        try:
            w = make_tab(path, kind, pictures, writing)
        except (OSError, ValueError, ImportError) as e:
            QMessageBox.warning(self, "Open file", f"Couldn't open {path}:\n\n{e}")
            return None
        self.tabs.setCurrentIndex(self.tabs.addTab(w, Path(path).name))
        self.tabs.setTabToolTip(self.tabs.currentIndex(), path)
        self._title()
        return w

    def picture_changed(self, view: PictureView) -> None:
        i = self.tabs.indexOf(view)
        if i >= 0:
            self.tabs.setTabText(i, Path(view.path).name)
            self.tabs.setTabToolTip(i, view.path)
            self._title()

    def mark(self, tab: QWidget, dirty: bool) -> None:
        """A tab with unsaved edits has a * after its name."""
        i = self.tabs.indexOf(tab)
        if i >= 0:
            self.tabs.setTabText(i, Path(tab.path).name + (" *" if dirty else ""))

    def _title(self) -> None:
        w = self.tabs.currentWidget()
        self.setWindowTitle(Path(w.path).name if w is not None else "Files")

    def close_tab(self, i: int) -> bool:
        w = self.tabs.widget(i)
        if w is None:
            return True
        if not getattr(w, "can_close", lambda: True)():
            return False
        self.tabs.removeTab(i)
        w.deleteLater()
        if not self.tabs.count():
            self.hide()
        return True

    def closeEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        while self.tabs.count():
            if not self.close_tab(0):
                ev.ignore()
                return
        super().closeEvent(ev)

