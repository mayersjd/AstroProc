"""Prepare for a trip… in the Planner: what a place without internet will need, what of it is here already, and the run that
fetches the rest (#1300).

The box only shows and asks, as the other planner_*.py do: the Planner tab (planner_panel.py) sends what `request` returns,
and starts the run behind Prepare.
"""
from __future__ import annotations

import datetime as dt

from PySide6.QtCore import QDate, Signal
from PySide6.QtWidgets import (QDateEdit, QDialog, QDialogButtonBox, QFormLayout, QPlainTextEdit, QPushButton, QSpinBox,
                               QVBoxLayout)

from .common import WrapCheckBox, WrapLabel, fit_to_screen, muted, scaled_font, set_applies

TRIP = "planner_trip"                             # the places and targets of the last trip, kept in AstroProc's settings
INTRO = ("Fetches ahead what the Planner needs from the internet, so that it works where there is none: comets' and planets' "
         "positions, the comet and asteroid lists, eclipses and the framing view's sky images.")


def lines_of(edit: QPlainTextEdit) -> list[str]:
    return [x.strip() for x in edit.toPlainText().splitlines() if x.strip()]


class PrepareDialog(QDialog):
    """The trip, and the list of what is ready for it."""
    wanted = Signal()                             # ask the planner what is ready

    def __init__(self, app_settings, first: dt.date, places: list[str], targets: list[str], parent=None):
        super().__init__(parent)
        self.app_settings = app_settings
        self.checked: dict | None = None          # the trip that the list below is for
        self.setWindowTitle("Prepare for a trip")
        kept = app_settings.get(TRIP) or {}
        self.first = QDateEdit(QDate(first.year, first.month, first.day))
        self.first.setCalendarPopup(True)
        self.first.setDisplayFormat("yyyy-MM-dd")
        self.nights = QSpinBox()
        self.nights.setRange(1, 120)
        self.nights.setValue(int(kept.get("nights") or 7))
        self.places = QPlainTextEdit("\n".join(kept.get("places") or places))
        self.places.setPlaceholderText("Your own site")
        self.places.setToolTip("One to a line: a saved site's name, or a name, then = and its latitude and longitude (west "
                               "negative), with its height and time zone if you like (Luxor=25.69,32.64,80,Africa/Cairo). "
                               "With none, your own site")
        self.targets = QPlainTextEdit("\n".join(dict.fromkeys([*targets, *(kept.get("targets") or [])])))
        self.targets.setPlaceholderText("C/2023 A3")
        self.targets.setToolTip("One to a line: what you may want to plan or frame there")
        self.months = QSpinBox()
        self.months.setRange(1, 120)
        self.months.setSuffix(" months")
        self.months.setValue(int(kept.get("months") or 24))
        for w in (self.places, self.targets):
            w.setTabChangesFocus(True)
            w.setMaximumHeight(76)
            w.textChanged.connect(self._apply)
        self.first.dateChanged.connect(self._apply)
        self.nights.valueChanged.connect(self._apply)
        self.months.valueChanged.connect(self._apply)
        self.again = WrapCheckBox("Fetch positions and lists again, though they are here")
        self.again.setToolTip("Tick this shortly before you leave: a comet's place and brightness change")
        self.again.toggled.connect(self._apply)
        form = QFormLayout()
        form.addRow("First night:", self.first)
        form.addRow("Nights:", self.nights)
        form.addRow("Places:", self.places)
        form.addRow("Targets:", self.targets)
        form.addRow("Eclipses:", self.months)
        self.months.setToolTip("How far ahead to look for eclipses")
        self.note = WrapLabel("")
        self.list = QPlainTextEdit()
        self.list.setReadOnly(True)
        self.list.setFont(scaled_font(mono=True, rel=0.9))
        self.list.setPlaceholderText("Press Check to see what is ready and what is missing.")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.check_btn = QPushButton("Check")
        self.check_btn.setToolTip("See what is here already. It asks nothing of the internet")
        self.go = QPushButton("Prepare")
        self.go.setToolTip("Fetch what is missing, one request at a time, as a run of its own")
        buttons.addButton(self.check_btn, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(self.go, QDialogButtonBox.ButtonRole.AcceptRole)
        self.check_btn.clicked.connect(self.wanted.emit)
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(muted(INTRO))
        lay.addLayout(form)
        lay.addWidget(self.again)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.note)
        lay.addWidget(buttons)
        self.resize(640, 640)
        fit_to_screen(self)
        self._apply()

    # ------------------------------------------------------------------ the trip
    def request(self) -> dict:
        """The trip, as the planner's `prepare` request takes it."""
        a = self.first.date()
        return {"start": a.toString("yyyy-MM-dd"), "end": a.addDays(self.nights.value() - 1).toString("yyyy-MM-dd"),
                "places": lines_of(self.places), "targets": lines_of(self.targets), "months": self.months.value(),
                "refresh": self.again.isChecked()}

    def options(self) -> dict:
        """The same as the options of a saved run."""
        r = self.request()
        return {"--start": r["start"], "--end": r["end"], "--place": r["places"], "--target": r["targets"], "--months": str(r["months"]),
                "--refresh": True if r["refresh"] else None}

    def _apply(self, *_a) -> None:
        """Once the trip is changed, the list is of another one."""
        if self.checked is not None and self.checked != self.request():
            self.note.setText("The trip has changed: press Check again.")

    def _ok(self) -> None:
        self.app_settings.set(TRIP, {"places": lines_of(self.places), "targets": lines_of(self.targets),
                                     "nights": self.nights.value(), "months": self.months.value()})
        self.app_settings.save()
        self.accept()

    # ------------------------------------------------------------------ the answers
    def busy(self) -> None:
        self.checked = self.request()
        set_applies(self.check_btn, False, "Checking what is here.")
        self.note.setText("Checking what is here…")

    def show_result(self, res: dict) -> None:
        set_applies(self.check_btn, True)
        self.list.setPlainText(res.get("text", ""))
        n = int(res.get("requests") or 0)
        self.note.setText(f"There are about {n} requests and {res.get('mb')} MB to fetch." if n else "Everything that can be fetched now is here.")
        self._apply()

    def refused(self, why: str) -> None:
        set_applies(self.check_btn, True)
        self.checked = None
        self.list.clear()
        self.note.setText(why[:1].upper() + why[1:])
