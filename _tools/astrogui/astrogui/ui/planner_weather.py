"""The Weather page of the Planner's What's up view: the night's forecast at the site, hour by hour and in words, and at
the other saved sites when Compare sites is pressed (#1301).

Off until its box is ticked, because the planner then sends the site's position, rounded, to a forecast service. The
view only shows and asks; the Planner tab sends what it asks for.
"""
from __future__ import annotations

import datetime as dt

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QHeaderView, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget

from .common import WrapCheckBox, WrapLabel, muted, set_applies

ON = "planner_weather"                 # AstroProc's own setting: the box ticked (None: as the planner's settings say)
SENT = ("From Open-Meteo, a free service for non-commercial use only. It gets your site's position, rounded to 0.1 "
        "degree (about 11 km), and this computer's internet address.")
OTHERS = "Asks for the forecast at your other saved sites too, which sends their rounded positions to Open-Meteo"
COLUMNS = ["Time", "Cloud", "Low", "Middle", "High", "Humidity", "Temp", "Dew point", "Wind", "Gusts"]


def cells(hour: dict, units: str) -> list[str]:
    """One hour's row of the table."""
    pct = lambda k: "" if hour.get(k) is None else f"{hour[k]:.0f} %"                                  # noqa: E731
    us = units == "us"
    temp = lambda k: "" if hour.get(k) is None else (                                                  # noqa: E731
        f"{hour[k] * 9 / 5 + 32:.0f}\u00b0F" if us else f"{hour[k]:.0f}\u00b0C")
    speed = lambda k: "" if hour.get(k) is None else (                                                 # noqa: E731
        f"{hour[k] * 2.23694:.0f} mph" if us else f"{hour[k] * 3.6:.0f} km/h")
    return [str(hour.get("t", ""))[11:16], pct("cloud"), pct("low"), pct("mid"), pct("high"), pct("humidity"), temp("temp"),
            temp("dew"), speed("wind"), speed("gust")]


def _plain_table(headers: list[str], pick: bool) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection if pick else QAbstractItemView.SelectionMode.NoSelection)
    t.verticalHeader().setVisible(False)
    t.setAlternatingRowColors(True)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    return t


class WeatherView(QWidget):
    wanted = Signal()                   # ask for the forecast (request() says of what)

    def __init__(self, app_settings):
        super().__init__()
        self.app_settings = app_settings
        self.sites: list[dict] = []
        self.units = "metric"
        self.comparing = False
        self.on = WrapCheckBox("Get the weather forecast")
        self.on.setChecked(bool(app_settings.get(ON)))
        self.on.toggled.connect(self._switched)
        self.words = WrapLabel("")
        self.words.setTextFormat(Qt.TextFormat.PlainText)
        self.compare_btn = QPushButton("Compare sites")
        self.compare_btn.setToolTip(OTHERS)
        self.compare_btn.clicked.connect(self._compare)
        self.site_table = _plain_table(["Site", "The night"], True)
        self.site_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.site_table.setMaximumHeight(130)
        self.site_table.itemSelectionChanged.connect(self._site_picked)
        self.hours = _plain_table(COLUMNS, False)
        self.credit = WrapLabel("")
        self.credit.setOpenExternalLinks(True)
        top = QHBoxLayout()
        top.addWidget(self.on, 1)
        top.addWidget(self.compare_btn)
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(muted(SENT))
        lay.addWidget(self.words)
        lay.addWidget(self.site_table)
        lay.addWidget(self.hours, 1)
        lay.addWidget(self.credit)
        self._apply()

    # ------------------------------------------------------------------ asking
    def enabled(self) -> bool:
        return self.on.isChecked()

    def request(self) -> dict:
        """What to send; the box, not the planner's settings, says whether the service is asked."""
        return {"compare": self.comparing, "set": {"weather.enabled": True}}

    def fill(self, settings: dict) -> None:
        """The planner's own setting (weather.enabled) ticks the box, until the box has been used."""
        if self.app_settings.get(ON) is None and settings.get("enabled"):
            self.on.blockSignals(True)
            self.on.setChecked(True)
            self.on.blockSignals(False)
            self._apply()

    def new_night(self) -> None:
        """Another night or site was chosen: only the site in use is asked for again."""
        self.comparing = False

    def _switched(self, on: bool) -> None:
        self.app_settings.set(ON, bool(on))
        self.app_settings.save()
        self.comparing = False
        self.sites = []
        self._show()
        if on:
            self.wanted.emit()

    def _compare(self) -> None:
        self.comparing = True
        self.wanted.emit()

    # ------------------------------------------------------------------ showing
    def _apply(self) -> None:
        on = self.enabled()
        set_applies(self.compare_btn, on, "Tick Get the weather forecast first.")
        self.site_table.setVisible(on and len(self.sites) > 1)
        self.hours.setVisible(on)

    def refused(self, why: str) -> None:
        """The planner couldn't answer; the rest of the Planner isn't touched by it."""
        self.sites = []
        self._show()
        self.words.setText(f"No forecast: {why}")

    def show_result(self, res: dict) -> None:
        if not self.enabled():                    # switched off while it was asked for
            return
        self.units = res.get("units") or "metric"
        self.sites = [s for s in res.get("sites") or [] if isinstance(s, dict)]
        self._show()

    def _show(self) -> None:
        t = self.site_table
        t.blockSignals(True)
        t.setRowCount(len(self.sites))
        for r, s in enumerate(self.sites):
            said = " ".join(s.get("words") or []) or str(s.get("note") or "")
            for c, text in enumerate((s.get("site") or "Your site", said)):
                it = QTableWidgetItem(text)
                it.setToolTip(text)
                t.setItem(r, c, it)
        if self.sites:
            t.selectRow(0)
        t.blockSignals(False)
        self._show_site(self.sites[0] if self.sites else None)
        self._apply()

    def _site_picked(self) -> None:
        r = self.site_table.currentRow()
        if 0 <= r < len(self.sites):
            self._show_site(self.sites[r])

    def _show_site(self, s: dict | None) -> None:
        hours = (s or {}).get("hours") or []
        self.hours.setRowCount(len(hours))
        for r, hour in enumerate(hours):
            for c, text in enumerate(cells(hour, self.units)):
                it = QTableWidgetItem(text)
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.hours.setItem(r, c, it)
        if s is None:
            self.words.setText("The night's forecast appears here." if self.enabled() else "")
            self.credit.setText("")
            return
        name = f"{s['site']}: " if s.get("site") else ""
        note = str(s.get("note") or "")
        note = note[:1].upper() + note[1:] + "." if note else ""
        self.words.setText(name + " ".join([*(s.get("words") or []), *([note] if note else [])]))
        try:
            asked = f", asked {dt.datetime.fromisoformat(s['asked']).astimezone():%Y-%m-%d %H:%M}"
        except (KeyError, TypeError, ValueError):
            asked = ""
        self.credit.setText(f'Weather data by <a href="https://open-meteo.com/">Open-Meteo.com</a> (CC BY 4.0){asked}' if hours else "")
