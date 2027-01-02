"""Queue tab: jobs waiting, running and done; start/stop the queue, reorder, continue, retry."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, QTime, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QDialogButtonBox, QLabel, QMenu, QMessageBox, QPushButton,
                               QTimeEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..core import diskspace, guide, queuetime, runnotice
from ..core.jobs import FINISHED, STATUS_PAUSED, STATUS_QUEUED, STATUS_RUNNING, Job
from . import look
from .common import (BUG_REPORT_TIP, MUTED, STATUS_COLOUR, STATUS_TEXT, EmptyOverlay, FlowLayout, adjustable_columns, copy_path,
                     muted, open_path, set_applies, show_in_folder)
from .queue import QueueController


def _when(iso: str | None) -> str:
    """A run's time as the window shows times: 2026-01-10 00:26 (the seconds made Finished too wide to read)."""
    return (iso or "").replace("T", " ")[:16]


HELD_TEXT = "Paused by you"


class _QueueTree(QTreeWidget):
    """The list, where a queued run can be dragged to a new place among the queued runs (#235). Qt doesn't move
    the row itself: the queue is reordered and the list drawn again."""
    dropped = Signal(str, str, bool)     # the dragged run's id, the run it was dropped on, after it?

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.invisibleRootItem().setFlags(Qt.ItemFlag.ItemIsEnabled)     # no drop between or below the rows

    def dropEvent(self, event) -> None:
        src = self.selectedItems()
        dst = self.itemAt(event.position().toPoint())
        event.setDropAction(Qt.DropAction.IgnoreAction)
        event.accept()
        if not src or dst is None or dst is src[0]:
            return
        after = self.dropIndicatorPosition() == QAbstractItemView.DropIndicatorPosition.BelowItem
        self.dropped.emit(src[0].data(0, Qt.ItemDataRole.UserRole), dst.data(0, Qt.ItemDataRole.UserRole), after)


class StartTimeDialog(QDialog):
    """Pick the time the queue starts by itself, or turn that off."""

    def __init__(self, current: datetime | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Start the queue at a set time")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Start the queue by itself at:"))
        self.time = QTimeEdit()
        self.time.setDisplayFormat("HH:mm")
        t = current or datetime.now().replace(second=0, microsecond=0)
        self.time.setTime(QTime(t.hour, t.minute))
        lay.addWidget(self.time)
        lay.addWidget(muted("The next time the clock shows this, today or tomorrow. AstroProc has to be open "
                            "then; if the computer sleeps through it, the queue starts when it wakes."))
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.off_btn = box.addButton("Don't start at a set time", QDialogButtonBox.ButtonRole.DestructiveRole)
        self.off_btn.setEnabled(current is not None)
        self.turned_off = False
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        self.off_btn.clicked.connect(self._off)
        lay.addWidget(box)

    def _off(self) -> None:
        self.turned_off = True
        self.accept()

    def chosen(self, now: datetime | None = None) -> datetime | None:
        if self.turned_off:
            return None
        t = self.time.time()
        return queuetime.next_at(t.hour(), t.minute(), now)


class QueuePanel(QWidget):
    job_selected = Signal(object)        # Job
    report_requested = Signal(object)    # Job

    def __init__(self, queue: QueueController, parent=None):
        super().__init__(parent)
        self.queue = queue
        lay = QVBoxLayout(self)
        top = FlowLayout()
        self.start_btn = QPushButton("Start queue")
        self.start_btn.setObjectName("primary")
        self.start_btn.setToolTip("Run the queued jobs one after another. A job that pauses for review stays "
                                  "paused (Continue it later) and the queue moves on.")
        self.start_btn.clicked.connect(self._toggle)
        top.addWidget(self.start_btn)
        self.at_btn = QPushButton("Start at…")
        self.at_btn.setToolTip("Start the queue by itself at a time you choose, say once you've gone to bed")
        self.at_btn.clicked.connect(self._start_at)
        top.addWidget(self.at_btn)
        self.hold_btn = QPushButton("Pause")
        self.hold_btn.setToolTip("Stop the running run where it is, to free the computer for a while, and carry "
                                 "on later from the same point. The queue waits with it.")
        self.hold_btn.clicked.connect(self._hold)
        self.now_btn = QPushButton("Run selected next")
        self.now_btn.setToolTip("Start the selected queued run as soon as the current one ends, ahead of the others")
        self.now_btn.clicked.connect(self._run_now)
        self.cont_btn = QPushButton("Continue")
        self.cont_btn.setToolTip("Continue a job that paused for review")
        self.cont_btn.clicked.connect(self._continue)
        self.retry_btn = QPushButton("Run again")
        self.retry_btn.setToolTip("Queue the selected run again, with the same folder and settings")
        self.retry_btn.clicked.connect(self._retry)
        self.up_btn = QPushButton()
        look.decorate(self.up_btn, "up", glyph="▲")
        self.up_btn.setToolTip("Move the selected run up the queue")
        self.up_btn.setFixedWidth(34)
        self.up_btn.clicked.connect(lambda: self._move(-1))
        self.down_btn = QPushButton()
        look.decorate(self.down_btn, "down", glyph="▼")
        self.down_btn.setToolTip("Move the selected run down the queue")
        self.down_btn.setFixedWidth(34)
        self.down_btn.clicked.connect(lambda: self._move(1))
        self.remove_btn = QPushButton("Remove")
        self.remove_btn.setToolTip("Take the selected run off the list (its results and log stay on disk)")
        self.remove_btn.clicked.connect(self._remove)
        self.log_btn = QPushButton("Log")
        self.log_btn.setToolTip("Open the selected run's log file (right-click the run to copy its path or show it "
                                "in its folder)")
        self.log_btn.clicked.connect(self._log)
        self.report_btn = QPushButton("Bug report")
        self.report_btn.setToolTip(BUG_REPORT_TIP)
        self.report_btn.clicked.connect(self._report)
        self.clear_btn = QPushButton("Clear finished")
        self.clear_btn.setToolTip("Take the finished runs off the list. A run paused for review stays, so you can "
                                  "still Continue it.")
        self.clear_btn.clicked.connect(queue.clear_finished)
        for b in (self.hold_btn, self.now_btn, self.cont_btn, self.retry_btn, self.up_btn, self.down_btn, self.remove_btn,
                  self.log_btn, self.report_btn):
            top.addWidget(b)
        top.addStretch(1)
        top.addWidget(self.clear_btn)
        lay.addLayout(top)
        self.hint = muted("Add runs from the Run tab with <b>Add to queue</b>. Runs go one at a time.")
        lay.addWidget(self.hint)
        self.at_label = muted("")
        self.at_label.setVisible(False)
        lay.addWidget(self.at_label)

        self.tree = _QueueTree()
        self.tree.setAccessibleName("Runs in the queue")
        self.tree.dropped.connect(self._dropped)
        self.tree.setRootIsDecorated(True)       # a continued run's earlier part folds under it
        self.tree.setColumnCount(5)
        self.tree.setHeaderLabels(["Job", "Status", "Settings", "Started", "Finished"])
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setAlternatingRowColors(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)       # the log's menu (#221)
        self.tree.customContextMenuRequested.connect(self._log_menu_at)
        self.columns = adjustable_columns(self.tree, "queue", [400, 250, 160, 150, None])   # fits "Queued · about 1 h 20 min"
        self.tree.itemSelectionChanged.connect(self._selected)
        self.tree.itemDoubleClicked.connect(lambda *_: self._selected())
        lay.addWidget(self.tree, 1)
        self.empty = EmptyOverlay(self.tree)

        self._sizes: dict[str, int | None] = {}     # a queued run's input size, measured once, for its estimate
        self._times: dict[str, str] = {}             # run id -> its estimate's words (#1228)
        self._tick = QTimer(self)                    # the running run's time left, once a minute
        self._tick.setInterval(60_000)
        self._tick.timeout.connect(lambda: self.refresh() if self.queue.running_job is not None else None)
        self._tick.start()
        queue.changed.connect(self.refresh)
        queue.job_started.connect(lambda j: self.refresh())
        queue.job_finished.connect(lambda j: self.refresh())
        queue.queue_state.connect(self._queue_state)
        queue.job_held.connect(lambda j, held: self.refresh())
        queue.start_time_changed.connect(self._start_time)
        self.refresh()
        self._queue_state(queue.auto)
        self._start_time(queue.start_time)

    # ---------------------------------------------------------------- list
    def refresh(self) -> None:
        sel = self.current()
        sel_id = sel.id if sel else None
        self.tree.blockSignals(True)
        self.tree.clear()
        runs, by_id = self._runs(self.queue.jobs)
        end = self._estimate()
        for j in runs:
            self._add_run(j, by_id, sel_id)
        self.tree.blockSignals(False)
        self.empty.set_text("" if self.queue.jobs else
                            "Nothing queued yet. In the Run tab, pick a tool and press Add to queue; "
                            "runs then go one at a time.")
        self.hint.setText(self._hint(len(self.queue.queued()))
                          + (f" The queue should end {runnotice.end_text(end)}." if end else ""))
        self._buttons()

    def _input_size(self, j: Job) -> int | None:
        """A queued run's input size, measured once (in at most a second; None when it takes longer)."""
        if j.id not in self._sizes:
            self._sizes[j.id] = diskspace.tree_size(j.root, time_limit=1.0) if j.root else None
        return self._sizes[j.id]

    def _estimate(self):
        """Each running and queued run's estimate in words (self._times), from the earlier runs in the list;
        and when the queue should end, or None when a run in it has no estimate (#1228)."""
        self._times = {}
        history = [j for j in self.queue.jobs if j.status in FINISHED]
        run = self.queue.running_job
        running_left = None
        if run is not None:
            total = runnotice.estimate(run, history)
            tr = self.queue.tracker()
            elapsed = runnotice.run_seconds(run) + ((tr.stage_elapsed() or 0.0) if tr is not None else 0.0)
            running_left = runnotice.left(total, elapsed)
            if running_left is not None:
                self._times[run.id] = (f"{runnotice.about(running_left)} left" if running_left > 0
                                       else "longer than earlier runs")
        waiting = []
        for j in self.queue.queued():
            est = runnotice.estimate(j, history, self._input_size(j))
            waiting.append(est)
            if est is not None:
                self._times[j.id] = runnotice.about(est)
        if run is None and not (self.queue.auto and waiting):
            return None
        return runnotice.queue_end(running_left, waiting, running=run is not None)

    @staticmethod
    def _runs(jobs: list[Job]) -> tuple[list[Job], dict]:
        """One row per run, running and queued on top, then the finished newest first; and every job by
        id. A run that paused and was continued shows as its newest part, with the earlier parts folded
        under it (they were separate rows, so one run looked like two or three)."""
        by_id = {j.id: j for j in jobs}
        continued_by = {j.continues: j for j in jobs if j.continues and j.continues in by_id}
        heads = [j for j in jobs if j.id not in continued_by]
        active = [j for j in heads if j.status not in FINISHED]
        done = [j for j in heads if j.status in FINISHED][::-1]
        return active + done, by_id

    def _add_run(self, j: Job, by_id: dict, sel_id: str | None) -> None:
        """A run's row, with its earlier parts (before a review) folded under it."""
        it = self._row(j, sel_id)
        self.tree.addTopLevelItem(it)
        for part in self._job_parts(j, by_id):
            it.addChild(self._row(part, sel_id))
        n_parts = sum(1 for _ in self._job_parts(j, by_id))
        if n_parts:
            it.setToolTip(0, self._job_tip(j) + f"\n\nContinued after a review: its earlier "
                          f"part{'s are' if n_parts > 1 else ' is'} folded under it.")

    @staticmethod
    def _hint(n: int) -> str:
        """The line under the list, for `n` queued runs."""
        return (f"{n} queued. Runs go one at a time; drag a queued run to change the order. A run "
                f"that pauses for review waits for you to <b>Continue</b> it while the queue moves on."
                if n else
                "Add runs from the Run tab with <b>Add to queue</b>. Runs go one at a time.")

    def _row(self, j: Job, sel_id: str | None) -> QTreeWidgetItem:
        held = self.queue.held(j)
        shown = STATUS_PAUSED if held else j.status
        status = HELD_TEXT if held else STATUS_TEXT.get(j.status, j.status)
        if guide.waits(j):
            status = guide.READY
        if j.id in self._times and not held:
            status += f" · {self._times[j.id]}"
        it = QTreeWidgetItem([j.describe(), status,
                              j.profile or "", _when(j.started), _when(j.finished)])
        it.setData(0, Qt.ItemDataRole.UserRole, j.id)
        flags = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
        if j.status == STATUS_QUEUED:        # only queued runs move, and only among themselves
            flags = flags | Qt.ItemFlag.ItemIsDragEnabled | Qt.ItemFlag.ItemIsDropEnabled
        it.setFlags(flags)
        it.setForeground(1, QColor(STATUS_COLOUR.get(shown, MUTED)))
        ic = look.status_icon(shown)
        if ic is not None:
            it.setIcon(1, ic)
        tip = self._job_tip(j)
        it.setToolTip(0, tip)
        it.setToolTip(1, tip)
        if j.id == sel_id:
            it.setSelected(True)
        return it

    @staticmethod
    def _job_tip(j: Job) -> str:
        tip = j.describe(long=True)
        if j.error or j.review_message:
            tip += "\n\n" + (j.error or j.review_message)
        if j.argv:
            tip += "\n\n" + " ".join(j.argv)
        return tip

    @staticmethod
    def _job_parts(j: Job, by_id: dict):
        part = by_id.get(j.continues)
        while part is not None:
            yield part
            part = by_id.get(part.continues)

    def current(self) -> Job | None:
        items = self.tree.selectedItems()
        if not items:
            return None
        return self.queue.job(items[0].data(0, Qt.ItemDataRole.UserRole))

    def _buttons(self) -> None:
        j = self.current()
        self.hold_btn.setText("Resume" if self.queue.held() else "Pause")
        set_applies(self.hold_btn, True)
        if self.queue.running_job is None:
            set_applies(self.hold_btn, False, "No run is going.")
        for b, ok, why in self._button_rules(j):
            set_applies(b, True)
            if not ok:
                set_applies(b, False, why)

    def _button_rules(self, j: Job | None) -> list[tuple]:
        """Each run button, whether it applies to the selected run `j`, and why not when it doesn't."""
        st = j.status if j else None
        pick = "Select a run in the list first."
        queued = "Only for a run that is still queued." if j else pick
        logged = "This run has no log yet." if j else pick
        has_log = bool(j and j.log_path)
        return [(self.now_btn, st == STATUS_QUEUED, queued),
                (self.cont_btn, st == STATUS_PAUSED and bool(j and j.resume_from),
                 "Only for a run that paused for review." if j else pick),
                (self.retry_btn, bool(j) and st in FINISHED, "Only for a run that has finished." if j else pick),
                (self.up_btn, st == STATUS_QUEUED, queued),
                (self.down_btn, st == STATUS_QUEUED, queued),
                (self.remove_btn, bool(j) and st != STATUS_RUNNING,
                 "Cancel the run before removing it." if j else pick),
                (self.log_btn, has_log, logged),
                (self.report_btn, has_log, logged)]

    def _selected(self) -> None:
        self._buttons()
        j = self.current()
        if j:
            self.job_selected.emit(j)

    def _queue_state(self, running: bool) -> None:
        self.start_btn.setText("Stop queue after this run" if running else "Start queue")

    # ---------------------------------------------------------------- actions
    def _start_time(self, at) -> None:
        self.at_btn.setText("Start time…" if at else "Start at…")
        self.at_label.setVisible(at is not None)
        if at is not None:
            self.at_label.setText(f"The queue starts by itself {queuetime.when_text(at)}. "
                                  f"<b>Start queue</b> starts it now instead.")

    def _start_at(self) -> None:
        dlg = StartTimeDialog(self.queue.start_time, self)
        if dlg.exec():
            self.queue.set_start_time(dlg.chosen())

    def _hold(self) -> None:
        if self.queue.held():
            self.queue.resume_current()
        elif not self.queue.pause_current() and self.queue.running_job is not None:
            QMessageBox.information(self, "Pause", "This run can't be paused just now (it is between two steps, "
                                    "or this computer doesn't allow it). Try again in a moment.")

    def _dropped(self, src_id: str, dst_id: str, after: bool) -> None:
        src, dst = self.queue.job(src_id), self.queue.job(dst_id)
        if src and dst:
            self.queue.move_to(src, dst, after)
        self.refresh()

    def _toggle(self) -> None:
        if self.queue.auto:
            self.queue.stop_queue()
        else:
            self.queue.start_queue()

    def _run_now(self) -> None:
        j = self.current()
        if j and j.status == STATUS_QUEUED:
            self.queue.jobs.remove(j)
            self.queue.add(j, front=True, start=True)

    def _continue(self) -> None:
        j = self.current()
        if j:
            self.queue.continue_job(j, start=True)

    def _retry(self) -> None:
        j = self.current()
        if j:
            self.queue.retry(j, start=False)

    def _move(self, d: int) -> None:
        j = self.current()
        if j:
            self.queue.move(j, d)

    def _remove(self) -> None:
        j = self.current()
        if j:
            self.queue.remove(j)

    def _report(self) -> None:
        j = self.current()
        if j:
            self.report_requested.emit(j)

    def _log(self) -> None:
        j = self.current()
        if j and j.log_path:
            open_path(j.log_path, self)

    def log_menu(self) -> QMenu | None:
        """The selected run's menu (right-click): its log opened, its path copied or shown in its folder (#221)."""
        j = self.current()
        if j is None or not j.log_path:
            return None
        m = QMenu(self)
        for text, fn in (("Open log", lambda _c=False: open_path(j.log_path, self)),
                         ("Copy log path", lambda _c=False: copy_path(j.log_path, self)),
                         ("Show log in folder", lambda _c=False: show_in_folder(j.log_path, self))):
            m.addAction(text).triggered.connect(fn)
        return m

    def _log_menu_at(self, pos) -> None:
        m = self.log_menu()
        if m is not None:
            m.exec(self.tree.viewport().mapToGlobal(pos))
