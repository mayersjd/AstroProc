"""The Planner's Where to go tab, for the eclipse chosen in the Eclipses view: a solar eclipse's path on a map, or where
a lunar one is seen whole, and several places side by side (#1297).

The view only shows and asks, as planner_moon.py does: the Planner tab (planner_panel.py) sends what `request`
returns, and starts the runs behind Plan this place and Save to library.
"""
from __future__ import annotations

from PySide6.QtCore import QStringListModel, Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QCompleter, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
                               QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from .common import EmptyOverlay, FlowLayout, adjustable_columns, scaled_font, set_applies
from .picture import ImageView

PLACES = "planner_eclipse_places"                 # the places compared, kept in AstroProc's settings
HEADERS = ["Place", "What happens there", "Lasts", "Greatest", "Height", "To the centre line", "To the limit"]
KEYS = ("here", "lasts", "when", "height", "centre", "limit")
PICK = "Pick an eclipse in the list above to see where to go for it."
PICK_PLACE = "Select a place in the table first."
OWN_PLACE = "This is your own site. Add a place to compare it, then select it here to take it out again."


def eclipse_date(e: dict | None) -> str:
    """The UT date of an eclipse in the planner's list."""
    import datetime as dt
    text = str((e or {}).get("greatest") or (e or {}).get("syzygy") or "")
    if not text:
        return ""
    t = dt.datetime.fromisoformat(text)
    return (t.astimezone(dt.timezone.utc) if t.tzinfo else t).date().isoformat()


class PathView(QWidget):
    changed = Signal()                  # ask the planner again
    plan_wanted = Signal(object)        # a place, as the planner gave it
    save_wanted = Signal()

    def __init__(self, app_settings):
        super().__init__()
        self.app_settings = app_settings
        self.date = ""
        self.found: list[dict] = []
        self.place = QLineEdit()
        self.place.setPlaceholderText("Luxor=25.69,32.64")
        self.place.setToolTip("A place to compare: a name, then = and its latitude and longitude (west negative), with its "
                              "height and time zone if you like (Luxor=25.69,32.64,80,Africa/Cairo). Or the name of "
                              "a saved site")
        self.place.setMinimumWidth(150)
        self.sites = QStringListModel(self)
        comp = QCompleter(self.sites, self)
        comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.place.setCompleter(comp)
        self.place.returnPressed.connect(self.add_place)
        self.place.textChanged.connect(lambda _t: self._apply())
        self.add_btn = QPushButton("Add")
        self.add_btn.clicked.connect(self.add_place)
        self.remove_btn = QPushButton("Remove")
        self.remove_btn.clicked.connect(self.remove_place)
        self.plan_btn = QPushButton("Plan this place")
        self.plan_btn.setToolTip("Make the shooting plan for this eclipse at the selected place, as a run of its own. The "
                                 "place isn't saved as a site")
        self.plan_btn.clicked.connect(self._plan)
        self.save_btn = QPushButton("Save to library")
        self.save_btn.setToolTip("Keep the path, the maps and the files for other map programs (KML, GeoJSON) in the photo "
                                 "library, as a run of its own")
        self.save_btn.clicked.connect(self.save_wanted.emit)
        row = FlowLayout()
        entry = QWidget()                            # the box and its button stay together when the row wraps
        el = QHBoxLayout(entry)
        el.setContentsMargins(0, 0, 0, 0)
        for w in (QLabel("Place:"), self.place, self.add_btn):
            el.addWidget(w)
        for w in (entry, self.remove_btn, self.plan_btn, self.save_btn):
            row.addWidget(w)
        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.columns = adjustable_columns(self.table, "planner-places", cap=360)
        self.table.itemSelectionChanged.connect(self._apply)
        self.empty = EmptyOverlay(self.table, PICK)
        self.map = ImageView("The path on a map appears here")
        self.close = ImageView("A map around the places appears here")
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setFont(scaled_font(mono=True, rel=0.9))
        self.text.setPlaceholderText("The path and the places as text appear here.")
        pics = QTabWidget()
        pics.addTab(self.map, "Map")
        pics.addTab(self.close, "Around the places")
        pics.addTab(self.text, "As text")
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.table)
        split.addWidget(pics)
        split.setSizes([130, 420])
        split.setChildrenCollapsible(False)
        lay = QVBoxLayout(self)
        lay.addLayout(row)
        lay.addWidget(split, 1)
        self._apply()

    # ------------------------------------------------------------------ the places
    def places(self) -> list[str]:
        return [p for p in (self.app_settings.get(PLACES) or []) if isinstance(p, str)]

    def _keep(self, places: list[str]) -> None:
        self.app_settings.set(PLACES, places)
        self.app_settings.save()
        self.changed.emit()

    def add_place(self) -> None:
        text = self.place.text().strip()
        if text:
            self._keep([*(p for p in self.places() if p != text), text])

    def remove_place(self) -> None:
        r = self.table.currentRow()
        if 0 <= r < len(self.places()):
            self._keep([p for k, p in enumerate(self.places()) if k != r])

    def refused(self) -> None:
        """The planner couldn't read the newest place: it goes back in the box, to be put right."""
        text = self.place.text().strip()
        if text and text in self.places():
            self.app_settings.set(PLACES, [p for p in self.places() if p != text])
            self.app_settings.save()

    def set_sites(self, names: list[str]) -> None:
        self.sites.setStringList(names)

    def _selected(self) -> dict | None:
        if not self.found or not self.table.selectedItems():
            return None
        return self.found[self.table.currentRow()]

    def _plan(self) -> None:
        if self._selected():
            self.plan_wanted.emit(self._selected())

    def _apply(self) -> None:
        for b, on, why in ((self.add_btn, bool(self.place.text().strip()), "Type a place first."),
                           (self.plan_btn, self._selected() is not None, PICK_PLACE),
                           (self.remove_btn, self._selected() is not None and bool(self.places()),
                            OWN_PLACE if self._selected() and not self.places() else PICK_PLACE),
                           (self.save_btn, bool(self.date), PICK)):
            set_applies(b, True)
            if not on:
                set_applies(b, False, why)

    # ------------------------------------------------------------------ asking and showing
    def set_eclipse(self, e: dict | None) -> None:
        """The eclipse chosen in the list; asks for its path when it is another one."""
        date = eclipse_date(e)
        if date == self.date:
            return
        self.date = date
        self.clear()
        if date:
            self.changed.emit()

    def clear(self) -> None:
        self.found = []
        self.table.setRowCount(0)
        self.empty.set_text("Working out the path…" if self.date else PICK)
        self.map.show_file(None)
        self.close.show_file(None)
        self.text.setPlainText("")
        self._apply()

    def request(self) -> dict | None:
        return {"date": self.date, "places": self.places()} if self.date else None

    def save_request(self) -> tuple[dict, str] | None:
        """The options and title of a saved run of `path`."""
        return ({"--date": self.date, "--place": self.places()}, f"Where to see the eclipse of {self.date}") if self.date else None

    def show_result(self, res: dict) -> None:
        if self.place.text().strip() in self.places():
            self.place.clear()                       # it was read: ready for the next one
        self.found = res.get("places") or []
        self.table.setRowCount(len(self.found))
        for r, x in enumerate(self.found):
            words = x.get("shown") or {}
            for c, v in enumerate([x.get("name", ""), *(words.get(k, "") for k in KEYS)]):
                it = QTableWidgetItem(str(v))
                it.setToolTip("\n".join(x.get("notes") or []))
                self.table.setItem(r, c, it)
        self.columns.fit()
        self.empty.set_text("" if self.found else "No place yet. Type one above and press Add.")
        pics = res.get("images") or {}
        self.map.show_file(pics.get("map"))
        self.close.show_file(pics.get("places"))
        self.text.setPlainText(res.get("text", ""))
        self._apply()
