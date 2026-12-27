"""AstroProc's own settings dialog, and the About box."""
from __future__ import annotations

import html
import os
import sys
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QToolButton,
                               QVBoxLayout, QWidget)

from .. import __version__
from ..core import helpdocs, suite
from ..core.bundle import astrocore_version
from ..core.paths import app_dir, default_tools_dir
from . import look
from .common import (DEFAULT_UI_SCALE, STATUS_COLOUR, UI_SCALES, FlowLayout, WrapLabel, clamp_ui_scale, help_link,
                     muted, open_path,
                     tool_title)


def pictures_dir() -> str:
    """Where a photo library is looked for first: the user's Pictures folder (else their home folder). The
    pickers opened in the AstroProc folder, which holds the program, not photos (#473)."""
    for loc in (QStandardPaths.StandardLocation.PicturesLocation, QStandardPaths.StandardLocation.HomeLocation):
        d = QStandardPaths.writableLocation(loc)
        if isinstance(d, str) and d and Path(d).is_dir():
            return str(Path(d))
    return str(Path.home())


def _path_row(le: QLineEdit, title: str, parent: QWidget, start: str = "") -> QWidget:
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(le, 1)
    b = QPushButton("Browse…")
    b.setToolTip(f"Choose the {title.lower()}")

    def pick():
        d = QFileDialog.getExistingDirectory(parent, title, le.text() or start)
        if d:
            le.setText(str(Path(d)))
    b.clicked.connect(pick)
    h.addWidget(b)
    return w


LIBRARY_DOC = "docs/LIBRARY.md"           # Library folders: how to arrange the photos (#479)
LIBRARY_QUESTION = (
    "Choose your photo library: the folder that holds your astro photos and videos, one folder per object "
    "(How to arrange it… shows how).\n\n"
    "All results go into one _processed folder inside it. Your photos are not moved or changed.\n\n"
    "No photos sorted yet? Choose Not now: the tour ends by running a tool on a small sample library, so you "
    "can see what AstroProc makes first.")


def ask_for_library(parent: QWidget, start: str, on_help=None) -> str:
    """Explain what the photo library is, then pick its folder. "" when the user doesn't choose one.
    With `on_help`, a How to arrange it… button closes the question and calls on_help(LIBRARY_DOC), to
    show the Library folders page; the question comes again when a library is next needed (#479)."""
    box = QMessageBox(parent)
    box.setWindowTitle("Choose your photo library")
    box.setText(LIBRARY_QUESTION if on_help else LIBRARY_QUESTION.replace(
        "How to arrange it… shows how", "how to arrange it: Help menu, Library folders"))
    pick = box.addButton("Choose folder…", QMessageBox.ButtonRole.AcceptRole)
    how = box.addButton("How to arrange it…", QMessageBox.ButtonRole.HelpRole) if on_help else None
    box.addButton("Not now", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(pick)
    box.exec()
    if how is not None and box.clickedButton() is how:
        on_help(LIBRARY_DOC)
        return ""
    if box.clickedButton() is not pick:
        return ""
    return QFileDialog.getExistingDirectory(parent, "Photo library", start or pictures_dir())


class AppSettingsDialog(QDialog):
    help_requested = Signal(str)          # a document to show in the Help tab (the dialog closes)

    def __init__(self, library: str, tools_dir: str, tool_names: list[str], overrides: dict[str, str],
                 parent=None, ui_scale: int = DEFAULT_UI_SCALE, titles: dict[str, str] | None = None,
                 stop_long: bool = False, notices: bool = True, updates: bool = True):
        super().__init__(parent)
        self.setWindowTitle("AstroProc settings")
        self.resize(760, 480)
        lay = QVBoxLayout(self)
        g = QGroupBox("Folders")
        f = QFormLayout(g)
        self.library = QLineEdit(library)
        f.addRow("Photo library:", _path_row(self.library, "Photo library", self, pictures_dir()))
        f.addRow("", help_link("Results go into a _processed folder inside it, and the Results tab shows them. "
                               "New runs start with this folder. How to arrange it: "
                               f'<a href="help:{LIBRARY_DOC}">Library folders</a>.', self._help))
        lay.addWidget(g)

        # Advanced: the tools folder and a Python per tool. Shown to everyone, they made people who don't use
        # Python wonder whether they had to fill them in (#481); closed unless one of them is set.
        self.adv_btn = QToolButton()
        self.adv_btn.setText("Advanced: tools folder and Python per tool")
        self.adv_btn.setCheckable(True)
        self.adv_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.adv_btn.setAutoRaise(True)
        self.adv_btn.setToolTip("Only needed when the tools live somewhere else, or a tool should run with another Python")
        lay.addWidget(self.adv_btn)
        self.advanced = QWidget()
        al = QVBoxLayout(self.advanced)
        al.setContentsMargins(0, 0, 0, 0)
        g1 = QGroupBox("Tools folder")
        f1 = QFormLayout(g1)
        self.tools_dir = QLineEdit(tools_dir)
        f1.addRow("Tools folder:", _path_row(self.tools_dir, "Tools folder", self))
        f1.addRow("", muted(f"The folder that holds the tools: each sub-folder with a Python package in it "
                            f"(name{os.sep}__main__.py) is one."))
        al.addWidget(g1)

        g2 = QGroupBox("Python per tool")
        f2 = QFormLayout(g2)
        f2.addRow(muted("Leave a box empty for the usual: the tool's own environment (.venv), else "
                        + ("py -3.13" if sys.platform == "win32" else "python3") + ". Type a Python only to run a "
                        "tool with another one."))
        self.overrides: dict[str, QLineEdit] = {}
        example = (r"e.g. C:\Python313\python.exe   or   py -3.13" if sys.platform == "win32"
                   else "e.g. /usr/bin/python3.13")
        for name in tool_names:
            le = QLineEdit(overrides.get(name, ""))
            le.setPlaceholderText(example)
            lab = QLabel(f"{(titles or {}).get(name, name)}:")
            lab.setToolTip(f"The tool in the {name} folder")
            f2.addRow(lab, le)
            self.overrides[name] = le
        al.addWidget(g2)
        lay.addWidget(self.advanced)
        try:
            moved = Path(tools_dir).resolve() != Path(default_tools_dir()).resolve()
        except (OSError, ValueError):
            moved = False
        self.adv_btn.toggled.connect(self._show_advanced)
        self.adv_btn.setChecked(bool(overrides) or moved)
        self._show_advanced(self.adv_btn.isChecked())

        g3 = QGroupBox("Appearance")
        f3 = QFormLayout(g3)
        self.scale = QComboBox()
        for pct in UI_SCALES:
            self.scale.addItem(f"{pct} %", pct)
        self._scale0 = clamp_ui_scale(ui_scale)
        self.scale.setCurrentIndex(max(self.scale.findData(self._scale0), 0)
                                   if self._scale0 in UI_SCALES else self.scale.findData(DEFAULT_UI_SCALE))
        self.scale.setToolTip("Makes all of AstroProc bigger or smaller: text, buttons and pictures")
        f3.addRow("UI scale:", self.scale)
        f3.addRow("", muted("Bigger text and controls for a high-resolution screen, or smaller to fit more. "
                            "Applies when AstroProc starts again (you are asked whether to restart now)."))
        lay.addWidget(g3)

        g4 = QGroupBox("Runs")
        f4 = QVBoxLayout(g4)
        self.stop_long = QCheckBox("Stop a run when a stage runs far longer than usual")
        self.stop_long.setChecked(bool(stop_long))
        self.stop_long.setToolTip("A stage that has run more than 3 times its usual time (from earlier runs) is "
                                  "always flagged in the log. Tick this to stop the run there too, so a stuck run "
                                  "doesn't hold up the queue.")
        f4.addWidget(self.stop_long)
        f4.addWidget(muted("A stage's usual time comes from its earlier runs; a stage is flagged only after "
                           "running more than 3 times that, and at least 2 minutes. Off: the run is flagged and "
                           "carries on."))
        self.notices = QCheckBox("Show a desktop notice when a run finishes, pauses for review or fails")
        self.notices.setChecked(bool(notices))
        self.notices.setToolTip("Only while AstroProc isn't the window in front. A queue that runs by itself gives "
                                "one notice at its end; a pause or a failure always gives one.")
        f4.addWidget(self.notices)
        f4.addWidget(muted("Click the notice to bring AstroProc forward. It names the tool and the target, never "
                           "a folder's path, since it can show on a locked screen."))
        lay.addWidget(g4)

        g5 = QGroupBox("New versions")
        f5 = QVBoxLayout(g5)
        self.updates = QCheckBox("Look for a new version of AstroProc once a day")
        self.updates.setChecked(bool(updates))
        self.updates.setToolTip("AstroProc asks GitHub for its newest release. When one is out, a line at the "
                                "bottom of the window says so, with what's new and a button to update.")
        f5.addWidget(self.updates)
        f5.addWidget(muted("One request to GitHub a day, which sees the address it comes from. Nothing about "
                           "this computer or your photos is sent."))
        lay.addWidget(g5)

        row = QHBoxLayout()
        b = QPushButton("Open AstroProc's data folder")
        b.setToolTip("Profiles, run logs, the queue and this window's settings")
        b.clicked.connect(lambda: open_path(app_dir(), self))
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        # a folder that doesn't exist is said here, before OK takes it (a run then failed with "doesn't exist")
        self.problem = WrapLabel()
        self.problem.setStyleSheet(f"color: {STATUS_COLOUR['failed']}")
        self.problem.hide()
        lay.addWidget(self.problem)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        # as tall as the contents ask for: at 480 px the rows of "Python per tool" were squeezed below a line
        # edit's height (their text cut off) as soon as there were seven tools
        self.resize(760, max(480, int(self.sizeHint().height())))

    def _help(self, rel: str) -> None:
        """A help link: close the dialog (nothing is saved) and show the document in the Help tab."""
        self.help_requested.emit(rel)
        self.reject()

    def _show_advanced(self, on: bool) -> None:
        self.advanced.setVisible(on)
        self.adv_btn.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        self.adjustSize()

    def accept(self) -> None:
        bad = [f"The {what} {p} doesn't exist." for what, p in (("photo library", self.library.text().strip()),
                                                              ("tools folder", self.tools_dir.text().strip()))
               if p and not Path(p).is_dir()]
        if bad:
            self.problem.setText("⚠ " + " ".join(bad) + " Pick it with Browse…, or clear the box.")
            self.problem.show()
            return
        super().accept()

    def values(self) -> tuple[str, str, dict[str, str]]:
        return (self.library.text().strip(), self.tools_dir.text().strip(),
                {k: le.text().strip() for k, le in self.overrides.items() if le.text().strip()})

    def stop_long_stages(self) -> bool:
        """Stop a run whose stage runs far longer than usual (#229)."""
        return self.stop_long.isChecked()

    def notices_on(self) -> bool:
        """A desktop notice when a run ends (#1228)."""
        return self.notices.isChecked()

    def updates_on(self) -> bool:
        """Look for a new version once a day (#1231)."""
        return self.updates.isChecked()

    def ui_scale(self) -> int:
        """The UI scale picked, in percent."""
        return int(self.scale.currentData() or DEFAULT_UI_SCALE)


class AboutDialog(QDialog):
    """About AstroProc: the icon, the suite's version, the versions of the window, the shared code and the tools
    found, the licence, the credits."""
    help_requested = Signal(str)          # a document to show in the Help tab

    def __init__(self, tools: dict, tools_dir, parent=None):
        super().__init__(parent)
        self.setWindowTitle("About AstroProc")
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.pic = QLabel()
        pm = look.pixmap(look.app_icon(), 96, self)
        if pm is not None:
            self.pic.setPixmap(pm)
        top.addWidget(self.pic, 0, Qt.AlignmentFlag.AlignTop)
        head = QVBoxLayout()
        title = QLabel(html.escape(suite.name(tools_dir)))
        title.setObjectName("title")
        head.addWidget(title)
        head.addWidget(muted("Astrophotography processing tools: planetary, deep-sky, comet, eclipse, solar and "
                             "lunar processing, and a target planner, in one window."))
        v = suite.version(tools_dir)
        self.dev_note = muted(f"Release {v.removesuffix(suite.DEV)} plus later changes: each part's own version "
                              "is below.")
        self.dev_note.setVisible(suite.is_dev(v))
        head.addWidget(self.dev_note)
        top.addLayout(head, 1)
        lay.addLayout(top)
        parts = [("The window", "astrogui", __version__), ("Shared code", "astrocore", astrocore_version(tools_dir)),
                 *((tool_title(t), t.name, t.version or "") for t in tools.values())]
        rows = "".join(f"<tr><td>{html.escape(title)}&nbsp;&nbsp;</td><td>{html.escape(name)}</td>"
                       f"<td>&nbsp;&nbsp;{html.escape(version)}</td></tr>" for title, name, version in parts)
        self.tools_lab = QLabel(f"<table>{rows}</table>" + ("" if tools else "No tools found yet."))
        self.tools_lab.setTextFormat(Qt.TextFormat.RichText)
        self.tools_lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.tools_lab)
        lay.addWidget(muted("MIT licensed (LICENSE in the AstroProc folder). The catalogues, maps and online data "
                            "it uses keep their own terms: see Data credits. The window is made with Qt and Qt for "
                            "Python (PySide6), used under the GNU LGPL, version 3."))
        row = FlowLayout(right=True)
        links = [("User guide", "docs/USER-GUIDE.md"), ("Data credits", "DATA-CREDITS.md")]
        if helpdocs.find_doc("THIRD-PARTY-LICENSES.txt", tools_dir) is not None:      # the build makes it
            links.append(("Software licences", "THIRD-PARTY-LICENSES.txt"))
        for text, rel in links:
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, r=rel: (self.help_requested.emit(r), self.close()))
            row.addWidget(b)
        row.addStretch(1)
        close = QPushButton("Close")
        close.setDefault(True)
        close.clicked.connect(self.close)
        row.addWidget(close)
        lay.addLayout(row)
        self.resize(520, max(300, int(self.sizeHint().height())))
