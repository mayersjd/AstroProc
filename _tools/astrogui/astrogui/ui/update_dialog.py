"""Update AstroProc… (#1280): what an update of this copy would do, asked first; then its progress, and going back.

The work is in core/updating.py (which copy this is), core/releaseupdate.py (a download) and core/jobs.py (a clone, as a
job in the queue). Nothing is asked of GitHub before this dialog is opened, and nothing is changed before Update."""
from __future__ import annotations

import sys
import threading
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

from ..core import releaseupdate as R
from ..core import updatecheck
from ..core import updating as U
from ..core.paths import is_frozen
from .common import WrapLabel, ask_choice, muted, open_url, set_applies

BUSY = "A run is going or waiting in the queue. Update when the queue is empty."


def newest() -> dict:
    """GitHub's answer about the newest release: {"release": version and page, "answer": all of it}; {} without one."""
    import json
    raw = updatecheck.ask()
    release = updatecheck.release_of(raw)
    return {"release": release, "answer": json.loads(raw)} if release else {}


class UpdateDialog(QDialog):
    """`restart` finishes a ready update; `clone_job` queues a clone's; `busy` says whether runs are going or waiting."""
    looked = Signal(object, object)
    progressed = Signal(int, int)
    said = Signal(str)
    prepared = Signal(object, str)

    def __init__(self, tools_dir: Path, busy, clone_job, restart, parent=None, ask=newest, look=None, prepare=R.prepare):
        super().__init__(parent)
        self.setWindowTitle("Update AstroProc")
        self.setMinimumWidth(560)
        self.tools_dir = Path(tools_dir)
        self.busy, self.clone_job, self.restart = busy, clone_job, restart
        self._ask, self._prepare = ask, prepare
        self._look = look or (lambda: U.look(self.tools_dir, runs=Path(sys.executable).resolve() if is_frozen() else Path()))
        self.copy: U.Copy | None = None
        self.asset: R.Asset | None = None
        self._stop = threading.Event()
        self._working = False
        self._page = ""

        lay = QVBoxLayout(self)
        self.head = WrapLabel("Looking for a new version…")
        self.head.setStyleSheet("font-weight: bold;")
        self.text = WrapLabel("")
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.links = QLabel()
        self.links.setTextFormat(Qt.TextFormat.RichText)
        self.links.linkActivated.connect(self._link)
        self.links.hide()
        self.bar = QProgressBar()
        self.bar.hide()
        self.step = muted("")
        for w in (self.head, self.text, self.links, self.bar, self.step):
            lay.addWidget(w)
        lay.addStretch(1)
        row = QHBoxLayout()
        self.back_btn = QPushButton("Go back…")
        self.back_btn.clicked.connect(self._go_back)
        self.back_btn.hide()
        self.update_btn = QPushButton("Update")
        self.update_btn.clicked.connect(self._update)
        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.reject)
        row.addWidget(self.back_btn)
        row.addStretch(1)
        row.addWidget(self.update_btn)
        row.addWidget(self.close_btn)
        lay.addLayout(row)
        set_applies(self.update_btn, False, "Still looking for a new version.")
        self.looked.connect(self._show)
        self.progressed.connect(self._progress)
        self.said.connect(self._say)
        self.prepared.connect(self._ready)
        threading.Thread(target=lambda: self.looked.emit(self._look(), self._ask()), daemon=True).start()

    # ---------------------------------------------------------------- what it would do
    def _show(self, copy: U.Copy, found: dict) -> None:
        self.copy = copy
        release = found.get("release")
        self._page = release["url"] if release else ""
        have = f"AstroProc {copy.version}".strip() if copy.version else "this copy"
        ahead = bool(release) and updatecheck.newer(release["version"], copy.version)
        self._offer_back()
        self._links(bool(release), not copy.can)
        if copy.kind == U.CLONE:
            self._show_clone(have, release if ahead else None)
        elif not release:
            self.head.setText("GitHub didn't answer")
            self.text.setText(f"You have {have}. AstroProc couldn't ask GitHub for the newest version. Check the internet "
                              f"connection, then try again.")
            set_applies(self.update_btn, False, "The newest version isn't known.")
        elif not ahead:
            self.head.setText(f"You have the newest version ({copy.version or 'not known'})")
            self.text.setText("")
            set_applies(self.update_btn, False, "There is nothing to update to.")
        elif not copy.can:
            self._by_hand(release["version"])
        else:
            self._show_download(found["answer"], release)
        self._grey_when_busy()
        self._fit()

    def _fit(self) -> None:
        """As tall as its text needs at this width: a dialog doesn't grow by itself for text that wraps."""
        self.layout().activate()
        self.resize(self.width(), max(self.layout().totalHeightForWidth(self.width()), self.layout().totalMinimumSize().height()))

    def _say(self, text: str) -> None:
        """The line under the bar; the dialog grows when it needs more room for it."""
        self.step.setText(text)
        self.layout().activate()
        if self.height() < self.layout().totalHeightForWidth(self.width()):
            self._fit()

    def _by_hand(self, version: str) -> None:
        self.head.setText(f"AstroProc {version} is out, and this copy can't update itself")
        self.text.setText(f"{self.copy.why}\n\n{self.copy.todo}")
        set_applies(self.update_btn, False, self.copy.why)

    def _show_clone(self, have: str, release: dict | None) -> None:
        self.head.setText(f"AstroProc {release['version']} is out" if release else "Get the newest code")
        self.text.setText(
            f"You have {have}, a git clone. Update does this:\n\n"
            "•  gets the newest code of main (git pull --ff-only), which can be newer than the last release\n"
            "•  sets up the tools again, where their libraries changed\n"
            "•  builds AstroProc's own program again and starts it, if the window changed\n\n"
            "It is a job in the queue, with its log. Your gear, sites, settings, photos and results stay as they are.")
        set_applies(self.update_btn, True)

    def _show_download(self, answer: dict, release: dict) -> None:
        try:
            self.asset = R.asset_for(answer, self.copy.release.system)
        except R.UpdateError as e:
            self.head.setText(f"AstroProc {release['version']} is out")
            self.text.setText(f"{e}\n\nDownload it by hand, as the install guide says.")
            set_applies(self.update_btn, False, str(e))
            self._links(True, True)
            return
        self.head.setText(f"AstroProc {release['version']} is out (you have {self.copy.version})")
        self.text.setText(
            f"Update does this:\n\n"
            f"•  downloads {self.asset.name} from GitHub ({self.asset.size / 1e6:.0f} MB) and checks it\n"
            f"•  tries the new version beside this one\n"
            f"•  closes AstroProc, puts the new files in place, and starts it again\n"
            f"•  sets up the tools again, where their libraries changed\n\n"
            f"Only AstroProc's own files are replaced. Your gear, sites, settings, photos and results stay as they are. "
            f"{self.copy.version} is kept beside it, so you can go back.")
        set_applies(self.update_btn, True)

    def _links(self, page: bool, guide: bool) -> None:
        part = updatecheck.how_to_update(not (self.copy.root / ".git").exists())     # the download's or the clone's (#1277)
        links = ([f'<a href="{self._page}">What\'s new</a>'] if page else []) + \
                ([f'<a href="{part}">Install guide</a>'] if guide else [])
        self.links.setText(" · ".join(links))
        self.links.setVisible(bool(links))

    def _link(self, href: str) -> None:
        open_url(href)

    def _offer_back(self) -> None:
        old = R.can_go_back(self.tools_dir) if self.copy.kind == U.RELEASE else ""
        self.back_btn.setVisible(bool(old))
        if old:
            self.back_btn.setText(f"Go back to {old}…")
            self.back_btn.setToolTip(f"AstroProc {old} is kept from the last update: put it back in place of this one")

    def _grey_when_busy(self) -> bool:
        if self.busy():
            for b in (self.update_btn, self.back_btn):
                if b.isEnabled():
                    set_applies(b, False, BUSY)
            return True
        return False

    # ---------------------------------------------------------------- doing it
    def _update(self) -> None:
        if self._grey_when_busy():
            self._say(BUSY)
            return
        if self.copy.kind == U.CLONE:
            self.accept()
            self.clone_job()
            return
        self._work(True)
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        try:
            state = self._prepare(self.copy, self.asset, lambda n, of: self.progressed.emit(n, of), self._stop.is_set,
                                  say=lambda s: self.said.emit(f"{s}…"))
            self.prepared.emit(state, "")
        except R.UpdateError as e:
            self.prepared.emit(None, str(e))
        except Exception as e:  # noqa: BLE001 - whatever it was, the window has to say so
            self.prepared.emit(None, f"The update stopped ({type(e).__name__}: {e}). Nothing was changed.")

    def _work(self, on: bool) -> None:
        self._working = on
        self._stop.clear()
        self.bar.setVisible(on)
        self.bar.setRange(0, 0)
        self.close_btn.setText("Cancel" if on else "Close")
        for b in (self.update_btn, self.back_btn):
            set_applies(b, not on, "The update is being got ready.")
        self._fit()

    def _progress(self, n: int, of: int) -> None:
        self.bar.setRange(0, 1000)
        self.bar.setValue(int(1000 * n / max(of, 1)))
        self._say(f"Downloading… {n / 1e6:.0f} of {of / 1e6:.0f} MB")
        if n >= of:
            self.bar.setRange(0, 0)

    def _ready(self, state: dict | None, why: str) -> None:
        self._work(False)
        if state is None:
            self._say(why)
            return
        self._finish_or_later(state["to"])

    def _go_back(self) -> None:
        if self._grey_when_busy():
            self._say(BUSY)
            return
        old = R.can_go_back(self.tools_dir)
        if not ask_choice(self, "Update AstroProc", f"Put AstroProc {old} back in place of {self.copy.version}?\n\nYour gear, "
                          f"sites, settings, photos and results stay as they are. {self.copy.version} is kept, so you can "
                          f"change your mind.", f"Go back to {old}", "Not now"):
            return
        try:
            state = R.go_back(self.tools_dir)
        except (R.UpdateError, OSError) as e:
            self._say(str(e))
            return
        self._finish_or_later(state["to"])

    def _finish_or_later(self, version: str) -> None:
        """The last step needs AstroProc closed: now, or when it starts next."""
        self.head.setText(f"AstroProc {version} is ready")
        self.text.setText("AstroProc has to close for the last step. It starts again by itself, in about a minute.")
        self._say("")
        self.back_btn.hide()
        set_applies(self.update_btn, True)
        self.update_btn.setText("Restart now")
        self.update_btn.clicked.disconnect()
        self.update_btn.clicked.connect(self._restart_now)
        self.update_btn.setDefault(True)
        self.close_btn.setText("At the next start")
        self._fit()

    def _restart_now(self) -> None:
        if self._grey_when_busy():
            self._say(BUSY)
            return
        self.accept()
        self.restart()

    def reject(self) -> None:
        if self._working:                   # Cancel, Esc and the window's X: stop, and stay to say so
            self._stop.set()
            self._say("Stopping…")
            return
        super().reject()
