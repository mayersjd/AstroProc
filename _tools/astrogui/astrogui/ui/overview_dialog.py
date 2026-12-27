"""File ▸ Library overview… (#1248): the library's folders with what each tool has made of them, and Process what
is new, which shows the list and asks before it puts anything in the Queue. The states are worked out in
core/overview.py; this only shows them. Each tool's list runs in the background, with Cancel."""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout)

from ..core import overview as O
from ..core.bundle import astrocore_version
from ..core.choose import ListRun, choose_spec
from ..core.jobs import Job

COLUMNS = ("Folder", "Tool", "State", "Why")


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8")
    except OSError:
        return ""


class OverviewDialog(QDialog):
    """The overview of `library`, from each of `tools` that can list what it would process."""
    ready = Signal(object, object)          # (entries, errors), from the background thread
    queued = Signal(object)                 # the jobs added, for the window

    def __init__(self, library: Path, tools: list, tools_dir: Path, parent=None, ask=None):
        super().__init__(parent)
        self.setWindowTitle("Library overview")
        self.library, self.tools, self.tools_dir = Path(library), list(tools), Path(tools_dir)
        self.ask = ask or self._ask
        self.entries: list[O.Entry] = []
        self.errors: list[str] = []
        self.runs: list[ListRun] = []
        self._cancelled = False
        lay = QVBoxLayout(self)
        self.status = QLabel("Reading the library…")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(list(COLUMNS))
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        lay.addWidget(self.tree, 1)
        self.note = QLabel("It reads the library and _processed and changes nothing. Folders made by an older "
                           "version are queued only when you tick them.")
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        row = QHBoxLayout()
        self.process_btn = QPushButton("Process what is new…")
        self.process_btn.setEnabled(False)
        self.process_btn.setToolTip("Shows the folders first, and asks before anything goes in the Queue")
        self.process_btn.clicked.connect(self.process_new)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.cancel)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        row.addWidget(self.process_btn)
        row.addStretch(1)
        row.addWidget(self.cancel_btn)
        row.addWidget(close)
        lay.addLayout(row)
        self.resize(900, 520)
        self.ready.connect(self._show)

    # ---------------------------------------------------------------- reading, off the window's thread
    def start(self) -> None:
        listing = [(t, choose_spec(t, "run")) for t in self.tools]
        listing = [(t, s) for t, s in listing if s]
        if not listing:
            self._show([], ["No tool here can list what it would process."])
            return
        got: dict[str, list] = {}
        errors: list[str] = []
        left = [len(listing)]
        lock = threading.Lock()

        def done(tool, items, error):
            with lock:
                if items is not None:
                    got[tool.name] = items
                elif error and error != "cancelled":
                    errors.append(error)
                left[0] -= 1
                last = left[0] == 0
            if last and not self._cancelled:
                self._finish(got, errors)
        for tool, spec in listing:
            run = ListRun(tool, spec, str(self.library),
                          on_done=lambda items, error, tool=tool: done(tool, items, error))
            self.runs.append(run)
            run.start()

    def _finish(self, got: dict, errors: list) -> None:
        tools = {t.name: t for t in self.tools}
        versions = {n: t.version for n, t in tools.items()}
        versions["astrocore"] = astrocore_version(self.tools_dir)
        logs = {n: _read(Path(t.folder) / "CHANGELOG.md") for n, t in tools.items()}
        logs["astrocore"] = _read(self.tools_dir / "astrocore" / "CHANGELOG.md")
        try:
            entries = O.overview(got, self.library / "_processed", self.library, versions, logs)
        except Exception as e:  # noqa: BLE001 - say it, don't crash the window
            entries, errors = [], [*errors, f"{type(e).__name__}: {e}"]
        self.ready.emit(entries, errors)

    def cancel(self) -> None:
        self._cancelled = True
        for r in self.runs:
            r.cancel()
        self.status.setText("Cancelled: nothing was read further.")
        self.cancel_btn.setEnabled(False)

    def reject(self) -> None:
        self.cancel()
        super().reject()

    # ---------------------------------------------------------------- showing
    def _show(self, entries, errors) -> None:
        self.entries, self.errors = list(entries), list(errors)
        self.cancel_btn.setEnabled(False)
        self.tree.clear()
        order = {O.NEW: 0, O.OLDER: 1, O.UNFINISHED: 2, O.DONE: 3}
        for e in sorted(self.entries, key=lambda e: (order[e.state], e.tool, e.id.lower())):
            it = QTreeWidgetItem([e.id, e.tool, e.state_text, e.why])
            it.setData(0, Qt.ItemDataRole.UserRole, (e.tool, e.id))
            it.setToolTip(3, e.why)
            if e.state == O.OLDER:
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(0, Qt.CheckState.Unchecked)
            self.tree.addTopLevelItem(it)
        for c in range(len(COLUMNS) - 1):
            self.tree.resizeColumnToContents(c)
        n = O.counts(self.entries)
        text = (f"{n[O.NEW]} never processed, {n[O.OLDER]} made by an older version whose results have changed "
                f"since, {n[O.UNFINISHED]} started and not finished, {n[O.DONE]} processed.")
        if self.errors:
            text += " Couldn't read: " + "; ".join(self.errors)
        self.status.setText(text)
        self.process_btn.setEnabled(bool(n[O.NEW]) or bool(n[O.OLDER]))

    def chosen_older(self) -> set:
        out = set()
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            if it.checkState(0) == Qt.CheckState.Checked:
                out.add(tuple(it.data(0, Qt.ItemDataRole.UserRole)))
        return out

    # ---------------------------------------------------------------- queueing, after asking
    def jobs(self) -> list[Job]:
        return [Job(tool=tool, command="run", root=str(self.library), options={"--only": ids},
                    title=f"{tool}: {len(ids)} folder{'s' if len(ids) != 1 else ''} from the library overview")
                for tool, ids in O.to_queue(self.entries, self.chosen_older()).items()]

    def _ask(self, text: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, "Process what is new", text, parent=self)
        yes = box.addButton("Add to the queue", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Not now", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(yes)
        box.exec()
        return box.clickedButton() is yes

    def process_new(self) -> list[Job]:
        jobs = self.jobs()
        if not jobs:
            return []
        lines = [f"{j.tool}: " + ", ".join(j.options["--only"]) for j in jobs]
        n = sum(len(j.options["--only"]) for j in jobs)
        if not self.ask(f"Add {n} folder{'s' if n != 1 else ''} to the queue? They run one after another, when "
                        "you start the queue.\n\n" + "\n".join(lines)):
            return []
        self.queued.emit(jobs)
        return jobs
