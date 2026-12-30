"""Try the sample (#1540): which one, then its download with progress. Real photos come from GitHub, after a click that says
how much; the synthetic library is made on this computer and is what is left when the photos can't be had.

The dialog only picks and downloads. `chosen` tells the window what to run: (the set and its library), or (None, None) for
the synthetic library. The work is in core/realsample.py."""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QDialog, QFrame, QHBoxLayout, QProgressBar, QPushButton, QRadioButton, QScrollArea, QVBoxLayout,
                               QWidget)

from ..core import realsample as S
from ..core import releaseupdate as R
from .common import KNOWN_TITLES, WrapLabel, fit_to_screen, muted, set_applies

SYNTHETIC = "Synthetic sample, without a download"


def minutes(m: float) -> str:
    return "under a minute" if m < 1 else f"about {round(m)} minute{'s' if round(m) != 1 else ''}"


class SampleDialog(QDialog):
    """`sets`: (set, "" or why its tool can't run here); `synthetic`: (its tool's title, "" or why it can't be made)."""
    chosen = Signal(object, object)
    progressed = Signal(int, int)
    ended = Signal(object, str)

    def __init__(self, sets: list[tuple[S.RealSet, str]], synthetic: tuple[str, str], base: Path, parent=None, get=None):
        super().__init__(parent)
        self.setWindowTitle("Try the sample")
        self.base, self._get = Path(base), get or S.get
        self._stop, self._working = threading.Event(), False
        lay = QVBoxLayout(self)
        lay.addWidget(WrapLabel("Pick some photos to practise on. They are kept in AstroProc's own folder and processed with their own gear and "
                                "site, so your photo library, gear and site are not touched."))
        self.box = QWidget()
        col = QVBoxLayout(self.box)
        self.group = QButtonGroup(self)
        self.choices: list[tuple[QRadioButton, S.RealSet | None]] = []
        for s, why in sets:
            how = ("Downloaded already" if S.have(self.base, s) else f"{s.size / 1e6:.0f} MB to download")
            self._add(col, f"{s.title} ({KNOWN_TITLES.get(s.tool, s.tool)})",
                      f"{s.about} {how}; {minutes(s.minutes)} to process. Photos by {s.credit}, {s.licence}.", s, why)
        self._add(col, SYNTHETIC, f"Made-up photos, drawn by a script on this computer to show that {synthetic[0] or 'the tools'} works. "
                                  "They are marked as synthetic everywhere.", None, synthetic[1])
        col.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(self.box)
        lay.addWidget(scroll, 1)
        self.bar = QProgressBar()
        self.bar.hide()
        self.step = muted("")
        lay.addWidget(self.bar)
        lay.addWidget(self.step)
        row = QHBoxLayout()
        row.addStretch(1)
        self.go_btn = QPushButton("Run")
        self.go_btn.setObjectName("primary")
        self.go_btn.setDefault(True)
        self.go_btn.clicked.connect(self.go)
        self.close_btn = QPushButton("Not now")
        self.close_btn.setAutoDefault(False)
        self.close_btn.clicked.connect(self.reject)
        row.addWidget(self.go_btn)
        row.addWidget(self.close_btn)
        lay.addLayout(row)
        self.progressed.connect(self._progress)
        self.ended.connect(self._ended)
        self.group.buttonToggled.connect(lambda _b, on: on and self._say_go())
        first = next((b for b, _s in self.choices if b.isEnabled()), None)
        if first is not None:
            first.setChecked(True)
        self._say_go()
        self.resize(640, 560)
        fit_to_screen(self, 640, 560)

    def _add(self, col: QVBoxLayout, title: str, text: str, s: S.RealSet | None, why: str) -> None:
        b = QRadioButton(title)
        b.setAccessibleDescription(text)
        self.group.addButton(b)
        col.addWidget(b)
        line = muted(f"{text} {why}" if why else text)
        line.setContentsMargins(22, 0, 0, 8)
        col.addWidget(line)
        set_applies(b, not why, why)
        self.choices.append((b, s))

    def pick(self, set_id: str | None) -> bool:
        """Choose a set by its name (None: the synthetic library). False when it isn't here or can't be run."""
        for b, s in self.choices:
            if (s.id if s else None) == set_id and b.isEnabled():
                b.setChecked(True)
                return True
        return False

    def current(self) -> tuple[bool, S.RealSet | None]:
        """(whether anything is chosen, the set, or None for the synthetic library)."""
        return next(((True, s) for b, s in self.choices if b.isChecked()), (False, None))

    def _say_go(self) -> None:
        any_, s = self.current()
        self.go_btn.setText("Run" if s is None or S.have(self.base, s) else "Download and run")
        set_applies(self.go_btn, any_ and not self._working, "The photos are being downloaded." if self._working else
                    "None of the tools that these photos need is set up yet.")

    # ---------------------------------------------------------------- the download
    def go(self) -> None:
        any_, s = self.current()
        if not any_ or self._working:
            return
        if s is None:
            self._finish(None, None)
            return
        self._work(True)
        self._set = s
        self.step.setText("Looking for the photos…" if not S.have(self.base, s) else "")
        threading.Thread(target=self._run, args=(s,), daemon=True).start()

    def _run(self, s: S.RealSet) -> None:
        try:
            lib = self._get(s, self.base, lambda n, of: self.progressed.emit(n, of), self._stop.is_set)
            self.ended.emit(lib, "")
        except R.UpdateError as e:
            self.ended.emit(None, str(e))
        except Exception as e:  # noqa: BLE001 - whatever it was, the window has to say so
            self.ended.emit(None, f"The download stopped ({type(e).__name__}: {e}).")

    def _work(self, on: bool) -> None:
        self._working = on
        self._stop.clear()
        self.bar.setVisible(on)
        self.bar.setRange(0, 0)
        self.box.setEnabled(not on)
        self.close_btn.setText("Cancel" if on else "Not now")
        self._say_go()

    def _progress(self, n: int, of: int) -> None:
        self.bar.setRange(0, 1000 if n < of else 0)
        self.bar.setValue(int(1000 * n / max(of, 1)))
        self.step.setText(f"Downloading… {n / 1e6:.0f} of {of / 1e6:.0f} MB" if n < of else "Unpacking…")

    def _ended(self, lib: Path | None, why: str) -> None:
        stopped = self._stop.is_set()
        self._work(False)
        if lib is not None and not stopped:
            self._finish(self._set, lib)
            return
        if stopped:                                     # Cancel; what came whole before it stays for next time
            self.step.setText("Stopped.")
            self._say_go()
            return
        # without the photos there is still the synthetic library, which needs no connection
        other = self.pick(None)
        self.step.setText(f"{why}\n" + ("The synthetic sample is chosen now: it needs no download. To try the photos again, choose them above."
                                        if other else "Check the internet connection, then try again."))

    def _finish(self, s: S.RealSet | None, lib: Path | None) -> None:
        self.accept()
        self.chosen.emit(s, lib)

    def reject(self) -> None:
        if self._working:                               # Cancel, Esc and the window's X: stop, and stay to say so
            self._stop.set()
            self.step.setText("Stopping…")
            return
        super().reject()
