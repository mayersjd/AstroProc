"""Compare settings (#199): which settings differ between two runs of one target, from what each
run's report.json recorded (astrocore.runsettings). Opened from the Results tab; changes nothing."""
from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtWidgets import (QAbstractItemView, QDialog, QDialogButtonBox, QHeaderView, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

from ..core import runs, settingsdiff
from .common import WrapLabel, muted


class CompareDialog(QDialog):
    def __init__(self, tools_dir: str | Path, run_a: runs.Run, run_b: runs.Run, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Compare settings")
        self.resize(760, 460)
        lay = QVBoxLayout(self)
        self.head = WrapLabel()
        lay.addWidget(self.head)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Setting", "This run", "The other run"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().hide()
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        for c in (1, 2):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.table, 1)
        self.note = muted()
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.result_data: dict | None = None
        self.show_runs(tools_dir, run_a, run_b)

    def show_runs(self, tools_dir, run_a: runs.Run, run_b: runs.Run) -> None:
        self.table.setRowCount(0)
        head = f"<b>{html.escape(run_a.obj)}</b><br>This run: {html.escape(run_a.label)}<br>" \
               f"The other run: {html.escape(run_b.label)}"
        try:
            res = settingsdiff.compare(tools_dir, run_a.path, run_b.path)
        except settingsdiff.SettingsDiffUnavailable as e:
            self.head.setText(head)
            self.note.setText(f"Can't compare settings here: {e}. Update the tools, then try again.")
            self.table.hide()
            return
        self.result_data = res
        diff = res["differences"]
        if not res["a"] and not res["b"]:
            self.head.setText(head)
            self.note.setText("Neither run recorded its settings in a report, so they can't be compared. Runs of "
                              "this kind (or from an older version) don't record them.")
            self.table.hide()
            return
        self.table.show()
        for d in diff:
            r = self.table.rowCount()
            self.table.insertRow(r)
            for c, text in enumerate((d["key"], d["a_text"], d["b_text"])):
                self.table.setItem(r, c, QTableWidgetItem(text))
        if not diff:
            self.table.hide()
        self.head.setText(head + _count_text(res))
        self.note.setText(_source_note(res))


def _count_text(res: dict) -> str:
    """How many settings differ (and how many are alike), or that none do, for under the heading."""
    n = len(res["differences"])
    if n:
        return f"<br><br><b>{n} setting{'s' if n != 1 else ''} differ</b>" + \
               (f"; {res['same']} recorded alike." if res["same"] else ".")
    return "<br><br><b>The two runs used the same recorded settings.</b>"


def _source_note(res: dict) -> str:
    """Where the settings come from, and which run's are shown as defaults when only one recorded them."""
    missing = [w for w, rep in (("this run", res["a"]), ("the other run", res["b"])) if not rep]
    return (("Only " + " and ".join(w for w in ("this run", "the other run") if w not in missing)
             + f" recorded its settings, so {missing[0]}'s are shown as defaults. ") if missing else
            "From the settings each run's report.json recorded: a finish's look options, and the "
            "settings a run changed from the tool's defaults.")
