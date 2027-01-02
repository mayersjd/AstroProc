"""Planner tab: a live view of a planning tool (astroplan) that has an interactive `serve` process.

The views share the night and the gear setups chosen at the top:

* What's up: every target worth photographing that night (or at the time on the slider), ranked
  for your gear; the sky map, the night's altitudes and the events (Moon, meteor showers, close
  pairs, eclipses). Changing anything asks the tool again; answers come back in a fraction of a
  second because the process stays running.
* Target: one target's nights ahead (type to search: planets, Messier and named objects, comets
  and asteroids from the orbit lists), with the gear ranking and its charts.
* Eclipses: lunar and solar eclipses ahead, worked out for your site, and where to go for one (planner_path.py).
* Highlights: the weeks ahead's close pairs, oppositions, elongations, meteor peaks, eclipses and bright comets,
  each with whether and when it is seen from the site, and Plan this (#1251).
* Moon: when a named crater or valley is well lit, or what is on the day-night line that night (planner_moon.py).
* Framing: a target over a colour sky image with your setups' fields at any camera angle, a mosaic
  grid, the image scale and sampling, and each setup as its camera would see it.

"Save to library" runs the tool's ordinary command (sky / plan / eclipses / highlights / moon / frame) as a queued run, so the
result is kept in _processed\\_plans\\ like every other result.
"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

from PySide6.QtCore import QDate, QSize, QStringListModel, Qt, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QCompleter, QDateEdit, QFormLayout, QFrame,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QPlainTextEdit,
                               QProgressBar, QPushButton, QScrollArea, QSlider, QSpinBox, QSplitter,
                               QTableWidget, QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout, QWidget)

from ..core import recent
from ..core.jobs import Job
from ..core.live import LiveClient, interactive
from ..core.paths import app_dir
from . import look
from .common import (STATUS_COLOUR, ElidedLabel, EmptyOverlay, FlowLayout, WordCompleter, WrapLabel, adjustable_columns, empty_state,
                     muted, relax_combo, scaled_font, set_applies)
from .picture import ImageView
from .planner_moon import MoonView
from .planner_path import PathView, eclipse_date
from .planner_prepare import PrepareDialog
from .planner_print import PrintDialog, keep_and_open
from .planner_weather import WeatherView

PROTOCOL = "astroplan/1"
NO_PLANNER = ("No planning tool found. The Planner needs astroplan (0.3 or later) in the tools folder. "
              "Check the tools folder in AstroProc settings (File menu), then start AstroProc again.")
NEEDS_SITE = (0, 1, 2, 4, 5)                # the views (all but Framing) that need a site
HIGHLIGHTS = 4                              # the Highlights view's tab
MOON = 5                                    # the Moon view's tab
NO_SITE = "Needs your site: set it in the Site tab. (Framing works without one for a fixed target.)"
SITE_NOTE = ("The Planner needs your observing site for What's up, Target, Eclipses, Highlights and Moon, so "
             "they are greyed until one is set. Framing works without one.")   # on the page, not only in a tooltip (#1272)
SLIDER_OFF = "Tick At one time to move through the night."
BEST_ANGLE = "Use the best angle"                     # the Framing button; the best one needs the fewest panels
NO_FILTER = "None"                                    # the Framing view's filter list
PICK_FILTER = "Pick a filter on the left to see what it does to the target's colours"
SITE_AUTO = "Site: Auto (your usual site)"           # as the Run tab says it
NO_ECLIPSES = "No eclipses in this time. Look further ahead (Look ahead, on the left)."
NO_HIGHLIGHTS = "Nothing in this time. Look further ahead (Look ahead, on the left)."
KIND_LABELS = [("planet", "Planets"), ("moon", "Moon"), ("deep sky", "Deep sky"), ("comet", "Comets"),
               ("asteroid", "Asteroids")]


def highlight_target(e: dict):
    """Where Plan this goes for a highlight: ("target", name, night) for a planet, the Moon's partner or a comet;
    ("sky", "", night) for a meteor shower; ("eclipses", "", night) for an eclipse; None for anything else."""
    night = (e.get("seen") or {}).get("night") or str(e.get("time") or "")[:10]
    kind = e.get("kind")
    if kind == "meteor shower":
        return "sky", "", night
    if kind == "eclipse":
        return "eclipses", "", night
    if kind == "comet" and e.get("designation"):
        return "target", str(e["designation"]), night
    if kind in ("opposition", "greatest elongation") and e.get("planet"):
        return "target", str(e["planet"]), night
    if kind == "close pair":
        others = [b for b in e.get("bodies") or [] if b != "Moon"]
        return ("target", others[0], night) if others else None
    return None


def _f(v, fmt="{:.1f}", none="") -> str:
    try:
        if v is None:
            return none
        return fmt.format(v)
    except (TypeError, ValueError):
        return str(v)


def _hm(iso: str | None) -> str:
    return iso[11:16] if iso and len(iso) >= 16 else ""


def _planner_changed(tool, old) -> bool:
    """Whether the planner tool came, went, or is another tool or version than before."""
    return (tool is None) != (old is None) or bool(tool and old and
                                                    (tool.name, tool.version) != (old.name, old.version))


def _no_planner_text(tools: dict) -> str:
    """Why the Planner can't start: astroplan needs attention, or there is none."""
    broken = next((t for t in tools.values() if t.name == "astroplan" and not t.ok), None)
    return ("astroplan is in the tools folder but needs attention, so the Planner can't start. Pick "
            "Target planning on the left: the Run tab says what is wrong and offers Set up environment…; "
            "then start AstroProc again." if broken else NO_PLANNER)


def _night_row(n: dict) -> list[str]:
    """One night of the plan as a row of the nights table."""
    nb = next((x for x in n.get("neighbours") or [] if x.get("kind") != "moon"), None)
    when = f"{_hm(n.get('obs_from'))}-{_hm(n.get('obs_to'))}" if n.get("obs_from") else ""
    moon = f"{_f((n.get('moon_illum') or 0) * 100, '{:.0f}')} % {_f(n.get('moon_sep'), '{:.0f}')}°"
    return [n["date"], _f(n.get("hours")), _f(n.get("blocked_hours")), when, _f(n.get("alt"), "{:.0f}°"),
            _compass(n.get("az")), _f(n.get("magnitude")), moon, f"{nb['name']} {nb['sep_deg']:.1f}°" if nb else ""]


class _SideScroll(QScrollArea):
    """The Framing view's controls, which scroll on their own. It asks for the width its controls need, worked out
    each time (so it follows the text size), and no more than 520 px. A width fixed when the view was built (320 px)
    made the Planner tab wider than its area at the smallest window."""

    def minimumSizeHint(self):  # noqa: N802
        w = self.widget()
        need = int(w.minimumSizeHint().width()) if w is not None else 0
        need += int(self.verticalScrollBar().sizeHint().width())
        return QSize(min(need, 520), super().minimumSizeHint().height())


def _table(name: str, headers: list[str], key: str = "") -> QTableWidget:
    """A table to read, not to edit; name: what a screen reader calls it."""
    t = QTableWidget(0, len(headers))
    t.setAccessibleName(name)
    t.setHorizontalHeaderLabels(headers)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    t.verticalHeader().setVisible(False)
    t.setAlternatingRowColors(True)
    t.columns = adjustable_columns(t, "planner-" + (key or "-".join(h.lower() for h in headers[:2])), cap=360)
    return t


KIND_TEXT = {"sky": "What's up", "plan": "Planning", "eclipses": "Working out eclipses", "frame": "Framing",
             "highlights": "Highlights", "moon": "The Moon's features", "features": "Looking up names",
             "path": "Where to go", "print": "The page to print", "prepare": "What is ready", "weather": "The forecast",
             "names": "Looking up names", "update": "Updating the orbit lists", "hello": "Starting"}
PLAN_EMPTY = ("Type a target (Jupiter, M 42, a comet's name…) and press Plan: its best nights and times "
              "appear here.")


def _fill(t: QTableWidget, rows: list[list[str]], data: list | None = None) -> None:
    t.setSortingEnabled(False)
    t.setRowCount(len(rows))
    for r, vals in enumerate(rows):
        for c, v in enumerate(vals):
            it = QTableWidgetItem(str(v))
            if c and str(v).replace(".", "", 1).replace("-", "", 1).replace("°", "").replace("%", "").strip().isdigit():
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if data is not None and c == 0:
                it.setData(Qt.ItemDataRole.UserRole, data[r])
            t.setItem(r, c, it)
    t.columns.fit()             # columns you have not set yet fit the new rows

def _target_size(t: dict) -> str:
    """A sky table target's size: its catalogue major axis, else its angular diameter that night (in
    arcminutes for the Moon, arcseconds otherwise); empty without either."""
    tg = t["target"]
    if tg.get("maj_arcmin"):
        return _f(tg["maj_arcmin"], "{:.0f}'")
    if (t.get("night") or {}).get("ang_diam"):
        d = t["night"]["ang_diam"]
        return _f(d / 60, "{:.0f}'") if tg["kind"] == "moon" else _f(d, '{:.0f}"')
    return ""


def _sky_row(i: int, t: dict, at: bool, star) -> list:
    """One row of the sky table: rank, name (a ★ for a watched target when there is no star icon), kind,
    magnitude, size, altitude now (`at`) or hours up, highest, best time, Moon distance, score and best setup."""
    tg = t["target"]
    size = _target_size(t)
    return [i, ("★ " if t.get("watch") and star is None else "") + tg["name"], tg["kind"], _f(t.get("magnitude")), size,
            _f(t.get("now_alt"), "{:.0f}°") if at else _f(t.get("hours")),
            _f(t.get("highest"), "{:.0f}°"), _hm(t.get("best_time")), _f(t.get("moon_sep"), "{:.0f}°"),
            _f(t.get("score"), "{:.0f}"), f"{t.get('best_setup')} ({_f((t.get('fit') or 0) * 100, '{:.0f}')} %)"]


# The sky list's field-fill filter (#28): (label, what it keeps), from astroplan's fill class for each target's
# best setup. A list from an astroplan without fill classes keeps everything.
FILL_CHOICES = [("Any", None),
                ("Fits the field", ("fits", 0)),
                ("Fits, or a mosaic up to 4 panels", ("fits", 4)),
                ("Needs a mosaic", ("mosaic", 0)),
                ("Too small", ("small", 0))]


def fill_keeps(t: dict, want) -> bool:
    """Does the sky list's field filter `want` (from FILL_CHOICES) keep target t?"""
    fill = t.get("fill")
    if want is None or not fill:
        return True
    cls, panels = want
    if fill.get("class") == cls:
        return True
    return bool(panels) and fill.get("class") == "mosaic" and 0 < int(fill.get("panels") or 0) <= panels


def _sky_note(res: dict, n: int, lim: int, at: bool, kept: int | None = None, what: str = "") -> str:
    """The line under the sky table: how many targets are up and when, how many the field filter keeps, how
    many are listed, and whether the horizon profile left some out."""
    shown = n if kept is None else kept
    return (f"{n} target{'s' if n != 1 else ''} up" + (f" at {res['time'][11:16]}" if at else " tonight") +
            (f", {kept} of them {what.lower()}" if kept is not None else "") +
            f" (the best {min(shown, lim)} listed). "
            + ("Targets behind your horizon profile are left out. "
               if (res.get("site") or {}).get("horizon") else "")
            + "Double-click one to plan it.")


class PlannerPanel(QWidget):
    run_requested = Signal(object, bool)        # (Job, run now)
    site_requested = Signal()                   # "Open the Site tab" on the note shown while no site is set
    _message = Signal(object)
    _exited = Signal(int, str)

    def __init__(self, app_settings, config_provider):
        super().__init__()
        self.app_settings = app_settings
        self.config_provider = config_provider    # tool -> (label, config, dirty, problems)
        self.tool = None
        self.library = ""
        self.library_gate = lambda: True       # the main window's: False while no library is chosen
        self.client: LiveClient | None = None
        self.active = False
        self.pending: dict[int, str] = {}
        self.latest: dict[str, int] = {}
        self.hello: dict = {}
        self.no_site = False                  # the planner said no site is set
        self._view_before: int | None = None
        self.sky: dict = {}
        self._plan_asked = ""                # the target the last plan was asked for, kept as recent once planned
        self.night_dark: tuple[dt.datetime, dt.datetime] | None = None
        self._message.connect(self._on_message)
        self._exited.connect(self._on_exit)
        self.timers = {k: self._timer(fn) for k, fn in (("sky", self._request_sky), ("plan", self._request_plan),
                                                         ("eclipses", self._request_eclipses),
                                                         ("highlights", self._request_highlights),
                                                         ("moon", self._request_moon),
                                                         ("weather", self._request_weather),
                                                         ("path", self._request_path),
                                                         ("names", self._request_names),
                                                         ("frame", self._request_frame),
                                                         ("restart", self.restart))}
        self.timers["restart"].setInterval(800)

        # -- header: the tool, status, restart, update lists
        self.title = QLabel("<b>Planner</b>")
        # one line, shortened with "…" (the whole message in its tooltip): wrapped, a long warning pushed
        # the Planner's controls down
        self.status = ElidedLabel(min_width=120, hint_cap=360)     # a long warning shortens, the buttons stay put
        self.status.setObjectName("muted")
        restart = QPushButton("Restart")
        restart.setToolTip("Start the planner again (after changing its settings, or if it stopped)")
        restart.clicked.connect(self.restart)
        self.update_btn = QPushButton("Update comet/asteroid lists")
        self.update_btn.setToolTip("Download the comet and asteroid orbit lists from JPL now (otherwise once a day)")
        self.update_btn.clicked.connect(lambda: self._send("update", "update"))
        head = FlowLayout()
        head.addWidget(self.title)
        head.addWidget(self.status, 1)
        head.addWidget(self.update_btn)
        head.addWidget(restart)

        # -- shared: night, gear, offline
        self.night = QDateEdit()
        self.night.setAccessibleName("Night of")
        self.night.setCalendarPopup(True)
        self.night.setDisplayFormat("yyyy-MM-dd")
        self.night.setDate(self._tonight())
        self.night.dateChanged.connect(self._night_changed)
        prev_b, next_b, tonight_b = QToolButton(), QToolButton(), QPushButton("Tonight")
        look.decorate(prev_b, "left", glyph="◀")
        look.decorate(next_b, "right", glyph="▶")
        prev_b.setToolTip("The night before")
        next_b.setToolTip("The night after")
        prev_b.clicked.connect(lambda: self.night.setDate(self.night.date().addDays(-1)))
        next_b.clicked.connect(lambda: self.night.setDate(self.night.date().addDays(1)))
        tonight_b.clicked.connect(lambda: self.night.setDate(self._tonight()))
        self.gear_btn = QToolButton()
        self.gear_btn.setText("Gear: all setups")
        self.gear_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        # room for the menu arrow after the text (it was drawn over the last letters)
        self.gear_btn.setStyleSheet("QToolButton { padding-right: 18px; } "
                                    "QToolButton::menu-indicator { subcontrol-origin: padding; "
                                    "subcontrol-position: right center; right: 4px; }")
        self.gear_menu = QMenu(self)
        self.gear_btn.setMenu(self.gear_menu)
        self.gear_actions: list[QAction] = []
        self.site_box = relax_combo(QComboBox(), 22)
        self.site_box.setAccessibleName("Site")
        self.site_box.setToolTip("Which of your saved sites (Site tab) the planner uses. Auto = the locked site, else the first.")
        self.site_box.addItem(SITE_AUTO, "auto")
        self.site_box.currentIndexChanged.connect(self._site_picked)
        self.offline = QCheckBox("Work offline")      # "Offline" alone read like a status (#486)
        self.offline.setToolTip("Don't download anything: use the last comet/asteroid lists and cached JPL answers")
        self.offline.toggled.connect(self._changed_all)
        self.prepare_box: PrepareDialog | None = None
        self.prepare_btn = QPushButton("Prepare for a trip…")
        self.prepare_btn.setToolTip("Fetch ahead what the Planner needs from the internet, and see what is ready")
        self.prepare_btn.clicked.connect(self._prepare)
        shared = FlowLayout()
        night_box = QWidget()          # the date and its arrows stay together when the row wraps
        nb = QHBoxLayout(night_box)
        nb.setContentsMargins(0, 0, 0, 0)
        for wdg in (QLabel("Night of"), prev_b, self.night, next_b, tonight_b):
            nb.addWidget(wdg)
        shared.addWidget(night_box)
        shared.addSpacing(16)
        shared.addWidget(self.gear_btn)
        shared.addSpacing(16)
        shared.addWidget(self.site_box)
        shared.addSpacing(16)
        shared.addWidget(self.offline)
        shared.addWidget(self.prepare_btn)
        shared.addStretch(1)

        self.views = QTabWidget()
        for build, title, ic in ((self._build_sky, "What's up", look.icon("star")),
                                 (self._build_target, "Target", look.tool_icon_by_art("planning")),
                                 (self._build_eclipses, "Eclipses", look.tool_icon_by_art("eclipse")),
                                 (self._build_framing, "Framing", look.icon("frame")),
                                 (self._build_highlights, "Highlights", look.icon("star")),
                                 (self._build_moon, "Moon", look.tool_icon_by_art("lunar"))):
            i = self.views.addTab(build(), title)
            if ic is not None:
                self.views.setTabIcon(i, ic)
        self.views.currentChanged.connect(self._view_changed)

        self.placeholder = empty_state(NO_PLANNER)
        # with no site, a line on the page says why three views are greyed, with the way to fix it (#1272)
        self.site_note = QFrame()
        self.site_note.setObjectName("banner")
        note_lay = QHBoxLayout(self.site_note)
        self.site_note_lab = QLabel(SITE_NOTE)
        self.site_note_lab.setWordWrap(True)
        self.site_btn = QPushButton("Open the Site tab")
        self.site_btn.setToolTip("Set where you observe from; the Planner reads it again when it is saved")
        self.site_btn.clicked.connect(self.site_requested.emit)
        note_lay.addWidget(self.site_note_lab, 1)
        note_lay.addWidget(self.site_btn)
        self.site_note.hide()
        lay = QVBoxLayout(self)
        lay.addLayout(head)
        lay.addLayout(shared)
        lay.addWidget(self.site_note)
        lay.addWidget(self.views, 1)
        lay.addWidget(self.placeholder, 1)
        self.target.textChanged.connect(lambda _t: self._apply_targets())
        self.f_target.textChanged.connect(lambda _t: self._apply_targets())
        self._apply_targets()
        set_applies(self.slider, False, SLIDER_OFF)
        self._show_enabled(False)

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        """The least height the panel needs at this width. The scroll area it sits in gives a panel the height this
        returns, and Qt's answer is the preferred one (every text in full, every picture at its hint): taller than
        the window, so the pictures were scaled to a pane that ran off the bottom of the screen."""
        lay = self.layout()
        return lay.minimumHeightForWidth(width) if lay is not None else -1

    # ------------------------------------------------------------------ building
    def _timer(self, fn) -> QTimer:
        t = QTimer(self)
        t.setSingleShot(True)
        t.setInterval(250)
        t.timeout.connect(fn)
        return t

    def _build_sky(self) -> QWidget:
        w = QWidget()
        left = QWidget()
        lv = QVBoxLayout(left)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        lv.addLayout(form)
        self.at_time = QCheckBox("At one time")
        self.at_time.setToolTip("Off: rate targets over the whole night. On: what's up at the slider's time")
        self.at_time.toggled.connect(self._time_toggled)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setAccessibleName("The time on the night")
        self.slider.setRange(0, 48)
        self.slider.setValue(16)
        self.slider.valueChanged.connect(self._slider_moved)
        self.time_lab = QLabel("")
        self.time_lab.setMinimumWidth(48)
        trow = QHBoxLayout()
        trow.addWidget(self.slider, 1)
        trow.addWidget(self.time_lab)
        form.addRow(self.at_time)
        form.addRow(trow)
        self.kind_boxes: dict[str, QCheckBox] = {}
        kinds = QVBoxLayout()
        for k, lab in KIND_LABELS:
            cb = QCheckBox(lab)
            cb.setChecked(True)
            cb.toggled.connect(lambda _=False: self.timers["sky"].start())
            self.kind_boxes[k] = cb
            kinds.addWidget(cb)
        form.addRow("Show:", kinds)
        self.min_alt = QSpinBox()
        self.min_alt.setAccessibleName("Lowest altitude")
        self.min_alt.setRange(0, 80)
        self.min_alt.setValue(20)
        self.min_alt.setSuffix("°")
        self.min_alt.valueChanged.connect(lambda _=0: self.timers["sky"].start())
        form.addRow("Lowest altitude:", self.min_alt)
        self.limit = QSpinBox()
        self.limit.setAccessibleName("Targets listed")
        self.limit.setRange(5, 500)
        self.limit.setValue(40)
        self.limit.valueChanged.connect(lambda _=0: self.timers["sky"].start())
        form.addRow("Targets listed:", self.limit)
        self.fill_box = relax_combo(QComboBox(), 14)     # a long choice doesn't widen the controls
        self.fill_box.setAccessibleName("Field")
        for lab, want in FILL_CHOICES:
            self.fill_box.addItem(lab, want)
        self.fill_box.setToolTip("Keep only the targets that fill your best setup's field this way: fits (a "
                                 "tenth of the field's short side up to all of it), needs a mosaic, or too small")
        i = next((k for k, (lab, _) in enumerate(FILL_CHOICES) if lab == self.app_settings.get("planner_fill")), 0)
        self.fill_box.setCurrentIndex(i)
        self.fill_box.currentIndexChanged.connect(self._fill_changed)
        form.addRow("Field:", self.fill_box)
        plan_b = self.plan_sel_btn = QPushButton("Plan the selected target")
        plan_b.setToolTip("Open the selected target in the Target view, with its best nights (or double-click it)")
        plan_b.clicked.connect(self._plan_selected)
        save_b = QPushButton("Save to library")
        save_b.setToolTip("Keep this list in the photo library (its _processed folder, under _plans), as a run of "
                          "its own")
        save_b.clicked.connect(lambda: self._save("sky"))
        form.addRow(plan_b)
        form.addRow(save_b)
        self.sky_note = muted("")
        lv.addWidget(self.sky_note)
        lv.addStretch(1)
        left.setMaximumWidth(330)

        self.sky_table = _table("What's up", ["#", "Target", "Kind", "Mag", "Size", "Hours", "Highest", "When", "Moon", "Score",
                                 "Best setup (fit)"])
        self.sky_table.cellDoubleClicked.connect(lambda r, c: self._plan_selected())
        self.sky_table.itemSelectionChanged.connect(self._sky_selected)
        set_applies(plan_b, False, "Select a target in the list first.")
        self.sky_map = ImageView("The sky map appears here")
        self.tonight = ImageView("Altitudes through the night appear here")
        self.events = QPlainTextEdit()
        self.events.setReadOnly(True)
        self.events.setFont(scaled_font(mono=True, rel=0.9))      # the base size, as the run log
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        pics = QTabWidget()
        pics.addTab(self.sky_map, "Sky map")
        pics.addTab(self.tonight, "Through the night")
        pics.addTab(self.events, "Events and full list")
        pics.addTab(self.details, "Selected target")
        self.weather = WeatherView(self.app_settings)
        self.weather.wanted.connect(self._request_weather)
        pics.addTab(self.weather, "Weather")
        right = QSplitter(Qt.Orientation.Vertical)
        right.addWidget(self.sky_table)
        right.addWidget(pics)
        right.setSizes([330, 420])
        h = QHBoxLayout(w)
        h.addWidget(left)
        h.addWidget(right, 1)
        return w

    def _build_target(self) -> QWidget:
        w = QWidget()
        left = QWidget()
        lv = QVBoxLayout(left)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)   # the box takes the row
        lv.addLayout(form)
        self.target = QLineEdit()
        self.target.setAccessibleName("Target")
        self.target.setPlaceholderText("Jupiter, M 42, C/2023 A3, 4 Vesta, 83.8,-5.4…")
        self.names_model = QStringListModel(self)
        comp = QCompleter(self.names_model, self)
        comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        comp.setFilterMode(Qt.MatchFlag.MatchContains)
        comp.activated.connect(lambda _t: self.timers["plan"].start())
        self.target.setCompleter(comp)
        self.target.textEdited.connect(lambda _t: self.timers["names"].start())
        self.target.returnPressed.connect(self._request_plan)
        self.target.setMinimumWidth(180)          # its placeholder was cut to "Jupiter, M 42, C/…"
        self.recent_btn = QToolButton()
        self.recent_btn.setText("Recent")
        self.recent_btn.setToolTip("The targets you planned recently")
        self.recent_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.recent_menu = QMenu(self.recent_btn)
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        self.recent_btn.setMenu(self.recent_menu)
        form.addRow("Target:", self.target)
        self.days = QSpinBox()
        self.days.setAccessibleName("Days")
        self.days.setRange(1, 366)
        self.days.setValue(14)
        self.days.valueChanged.connect(lambda _=0: self.timers["plan"].start() if self.target.text().strip() else None)
        form.addRow("Nights:", self.days)
        go = self.plan_btn = QPushButton("Plan")
        go.clicked.connect(self._request_plan)
        save_b = self.plan_save = QPushButton("Save to library")
        save_b.setToolTip("Keep this plan in the photo library (its _processed folder, under _plans), as a run of "
                          "its own")
        save_b.clicked.connect(lambda: self._save("plan"))
        frame_b = self.plan_frame = QPushButton("Frame this target")
        frame_b.setToolTip("Open it in the Framing view: your setups' fields over a colour sky image")
        frame_b.clicked.connect(self._frame_target)
        prow = QHBoxLayout()                 # Recent beside Plan: beside the target box it widened the view
        prow.setContentsMargins(0, 0, 0, 0)
        prow.addWidget(go, 1)
        prow.addWidget(self.recent_btn)
        form.addRow(prow)
        self.plan_print = QPushButton("Print…")
        self.plan_print.setToolTip("The best of these nights on one page: the time to shoot, the height chart, the gear, the "
                                   "field and the calibration frames to take, as a PDF")
        self.plan_print.clicked.connect(self._print_plan)
        form.addRow(save_b)
        form.addRow(self.plan_print)
        form.addRow(frame_b)
        self.plan_note = muted("")
        lv.addWidget(self.plan_note)
        lv.addStretch(1)
        left.setMaximumWidth(330)

        self.nights_table = _table("The target's nights", ["Night", "Hours", "Behind horizon", "Up (dark)", "Highest", "Towards", "Mag", "Moon",
                                    "Nearest bright star"])
        self.nights_table.setColumnHidden(2, True)      # shown when the site has a horizon profile
        self.plan_empty = EmptyOverlay(self.nights_table, PLAN_EMPTY)
        self.plan_text = QPlainTextEdit()
        self.plan_text.setReadOnly(True)
        self.plan_text.setPlaceholderText("The plan as text appears here once you press Plan.")
        self.plan_text.setFont(scaled_font(mono=True, rel=0.9))      # the base size, as the run log
        self.best_night = ImageView("The best night's altitudes appear here")
        self.field = ImageView("The field with your setups appears here")
        pics = QTabWidget()
        pics.addTab(self.plan_text, "Plan")
        pics.addTab(self.best_night, "Best night")
        pics.addTab(self.field, "Field and gear")
        right = QSplitter(Qt.Orientation.Vertical)
        right.addWidget(self.nights_table)
        right.addWidget(pics)
        right.setSizes([280, 470])
        h = QHBoxLayout(w)
        h.addWidget(left)
        h.addWidget(right, 1)
        return w

    def _build_framing(self) -> QWidget:
        w = QWidget()
        left = QWidget()
        lv = QVBoxLayout(left)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        lv.addLayout(form)
        self.f_target = QLineEdit()
        self.f_target.setAccessibleName("Target")
        self.f_target.setPlaceholderText("M 42, NGC 7000, Jupiter, C/2023 A3…")
        comp = QCompleter(self.names_model, self)
        comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        comp.setFilterMode(Qt.MatchFlag.MatchContains)
        comp.activated.connect(lambda _t: self.timers["frame"].start())
        self.f_target.setCompleter(comp)
        self.f_target.textEdited.connect(lambda _t: self._names_for(self.f_target))
        self.f_target.returnPressed.connect(self._request_frame)
        form.addRow("Target:", self.f_target)
        self.f_setup = relax_combo(QComboBox(), 14)      # a long setup name doesn't widen the controls
        self.f_setup.setAccessibleName("Gear setup")
        self.f_setup.setToolTip("The setup the mosaic and the camera's view are for (the others are drawn too)")
        self.f_setup.currentIndexChanged.connect(self._frame_changed)
        form.addRow("Setup:", self.f_setup)
        self.f_angle = QSlider(Qt.Orientation.Horizontal)
        self.f_angle.setAccessibleName("Camera angle")
        self.f_angle.setRange(0, 359)
        self.f_angle_box = QSpinBox()
        self.f_angle_box.setAccessibleName("Camera angle")
        self.f_angle_box.setRange(0, 359)
        self.f_angle_box.setSuffix("°")
        self.f_angle.valueChanged.connect(self.f_angle_box.setValue)
        self.f_angle_box.valueChanged.connect(self.f_angle.setValue)
        self.f_angle_box.valueChanged.connect(self._frame_changed)
        tip = "Camera angle: where the top of the frame points, degrees from north through east (0: north up)"
        self.f_angle.setToolTip(tip)
        self.f_angle_box.setToolTip(tip)
        ang = QHBoxLayout()
        ang.addWidget(self.f_angle, 1)
        ang.addWidget(self.f_angle_box)
        form.addRow("Angle:", ang)
        self.f_panels = QComboBox()
        self.f_panels.setAccessibleName("Panels")
        self.f_panels.setEditable(True)
        self.f_panels.addItems(["1 × 1", "auto", "2 × 1", "1 × 2", "2 × 2", "3 × 2", "2 × 3", "3 × 3", "4 × 3"])
        self.f_panels.setToolTip("Mosaic panels, columns × rows (the frame's width × height), or auto to cover the "
                                 "target's catalogue size")
        self.f_panels.currentTextChanged.connect(self._frame_changed)
        form.addRow("Panels:", self.f_panels)
        self.f_overlap = QSpinBox()
        self.f_overlap.setAccessibleName("Overlap")
        self.f_overlap.setRange(0, 60)
        self.f_overlap.setValue(15)
        self.f_overlap.setSuffix(" %")
        self.f_overlap.valueChanged.connect(self._frame_changed)
        form.addRow("Overlap:", self.f_overlap)
        self.f_survey = relax_combo(QComboBox(), 14)     # nor does "Mellinger panorama (wide fields)"
        self.f_survey.setAccessibleName("Picture from")
        for key, label in (("auto", "Automatic (by field size)"), ("panstarrs", "Pan-STARRS colour (small fields)"),
                           ("dss", "DSS2 colour"), ("mellinger", "Mellinger panorama (wide fields)")):
            self.f_survey.addItem(label, key)
        self.f_survey.currentIndexChanged.connect(self._frame_changed)
        form.addRow("Sky image:", self.f_survey)
        self.f_filter = relax_combo(QComboBox(), 14)     # nor do the filters' names
        self.f_filter.setAccessibleName("Filter")
        self.f_filter.setEditable(True)
        self.f_filter.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.f_filter.setToolTip("Also show what a filter does to the target's colours: yours first, then the built-in "
                                 "list. Type any words of its name.")
        self.f_filter.lineEdit().setPlaceholderText(NO_FILTER)
        self.f_filter.activated.connect(self._filter_chosen)
        self.f_filter.lineEdit().editingFinished.connect(self._filter_chosen)
        self._filter_shown = ""
        form.addRow("Filter:", self.f_filter)
        go = QPushButton("Frame")
        go.clicked.connect(self._request_frame)
        self.f_go = go
        # while a framing is being made: a moving bar and the seconds so far (the sky image can take a minute)
        self.f_busy = QProgressBar()
        self.f_busy.setRange(0, 0)                   # no known end: the bar just moves
        self.f_busy.setTextVisible(False)
        self.f_busy.setMaximumHeight(8)
        self.f_busy_lab = muted("")
        busy_box = QWidget()
        bl = QVBoxLayout(busy_box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(2)
        bl.addWidget(self.f_busy)
        bl.addWidget(self.f_busy_lab)
        busy_box.setVisible(False)
        self.f_busy_box = busy_box
        self.f_busy_started: float | None = None
        self.f_busy_tick = QTimer(self)
        self.f_busy_tick.setInterval(1000)
        self.f_busy_tick.timeout.connect(self._frame_busy_text)
        # short, so the controls stay narrow at the smallest window ("Use the angle with the fewest panels" was the
        # widest thing in them); the tooltip says what it does
        self.f_best = QPushButton(BEST_ANGLE)
        self.f_best.setToolTip("Turn the camera to the angle that covers the target with the fewest panels")
        set_applies(self.f_best, False, "Frame a target first.")
        self.f_best.clicked.connect(self._use_best_angle)
        save_b = self.f_save = QPushButton("Save to library")
        save_b.setToolTip("Keep these pictures and the mosaic's panel list in the photo library (its _processed "
                          "folder, under _plans), as a run of its own")
        save_b.clicked.connect(lambda: self._save("frame"))
        form.addRow(go)
        form.addRow(busy_box)
        form.addRow(self.f_best)
        form.addRow(save_b)
        self.f_note = muted("The first look at a field downloads its sky image (a few seconds); after that it is "
                            "cached, and turning the camera needs no download.")
        lv.addWidget(self.f_note)
        lv.addStretch(1)

        self.f_all = ImageView("Every setup's field over the sky appears here")
        self.f_camera = ImageView("The chosen setup as its camera sees it appears here")
        self.f_filtered = ImageView(PICK_FILTER)
        self.f_filter_words = WrapLabel("")
        self.f_filter_words.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        filtered = QWidget()
        fv = QVBoxLayout(filtered)
        fv.addWidget(self.f_filtered, 1)
        fv.addWidget(self.f_filter_words)
        self.f_text = QPlainTextEdit()
        self.f_text.setReadOnly(True)
        self.f_text.setFont(scaled_font(mono=True, rel=0.9))      # the base size, as the run log
        self.f_panels_table = _table("Panels", ["Panel", "Row", "Col", "RA", "Dec"])
        pics = QTabWidget()
        pics.addTab(self.f_all, "All setups")
        pics.addTab(self.f_camera, "As the camera sees it")
        pics.addTab(filtered, "With a filter")
        pics.addTab(self.f_text, "Details")
        pics.addTab(self.f_panels_table, "Panels")
        self.f_pics, self.f_filter_page = pics, filtered
        # the controls and the pictures share the window; the handle between them moves (the pictures take the rest)
        split = QSplitter(Qt.Orientation.Horizontal)
        # the controls scroll on their own: with many setups the readouts and warnings under them are taller than the
        # window, and they must not make the pictures beside them taller than it too
        side = _SideScroll()
        side.setWidgetResizable(True)
        side.setFrameShape(QFrame.Shape.NoFrame)
        side.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        side.setWidget(left)
        side.setMaximumWidth(520)
        split.addWidget(side)
        split.addWidget(pics)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setChildrenCollapsible(False)
        split.setSizes([330, 900])
        self.f_split = split
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(split)
        return w

    def _build_eclipses(self) -> QWidget:
        w = QWidget()
        left = QWidget()
        lv = QVBoxLayout(left)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        lv.addLayout(form)
        self.months = QSpinBox()
        self.months.setAccessibleName("Months")
        self.months.setRange(1, 240)
        self.months.setValue(24)
        self.months.setSuffix(" months")
        self.months.valueChanged.connect(lambda _=0: self.timers["eclipses"].start())
        form.addRow("Look ahead:", self.months)
        save_b = QPushButton("Save to library")
        save_b.setToolTip("Keep this list in the photo library (its _processed folder, under _plans), as a run of "
                          "its own")
        save_b.clicked.connect(lambda: self._save("eclipses"))
        form.addRow(save_b)
        self.ecl_print = QPushButton("Print…")
        self.ecl_print.setToolTip("The selected eclipse's shooting plan as a PDF: the contact times, and each step with a "
                                  "square to tick, the filter and the exposures. For your site, or for the place "
                                  "selected in Where to go, with your first ticked gear setup")
        self.ecl_print.clicked.connect(self._print_eclipse)
        set_applies(self.ecl_print, False, "Select an eclipse in the list first.")
        form.addRow(self.ecl_print)
        lv.addWidget(muted("From the night chosen above. Worked out with JPL Horizons (internet once, then "
                          "cached). Never look at the Sun without a proper solar filter."))
        lv.addStretch(1)
        left.setMaximumWidth(330)
        self.ecl_list = QListWidget()
        self.ecl_list.setAccessibleName("Eclipses")
        self.ecl_list.setWordWrap(True)
        self.ecl_list.currentItemChanged.connect(self._eclipse_selected)
        self.ecl_empty = EmptyOverlay(self.ecl_list)
        self.ecl_image = ImageView("A chart of the selected eclipse appears here (eclipses visible from your site)")
        right = QSplitter(Qt.Orientation.Vertical)
        right.addWidget(self.ecl_list)
        self.path = PathView(self.app_settings)
        self.path.changed.connect(self.timers["path"].start)
        self.path.plan_wanted.connect(self._plan_place)
        self.path.save_wanted.connect(lambda: self._save("path"))
        self.ecl_tabs = QTabWidget()
        self.ecl_tabs.addTab(self.ecl_image, "At your site")
        self.ecl_tabs.addTab(self.path, "Where to go")
        self.ecl_tabs.currentChanged.connect(lambda _i: self._path_eclipse())
        right.addWidget(self.ecl_tabs)
        right.setSizes([200, 550])
        h = QHBoxLayout(w)
        h.addWidget(left)
        h.addWidget(right, 1)
        return w

    def _build_highlights(self) -> QWidget:
        """The highlights ahead (#1251): close pairs, oppositions, elongations, meteor peaks, eclipses and comets, each
        with whether and when it is seen from the site, and Plan this."""
        w = QWidget()
        left = QWidget()
        lv = QVBoxLayout(left)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        lv.addLayout(form)
        self.hl_days = QSpinBox()
        self.hl_days.setAccessibleName("Days")
        self.hl_days.setRange(1, 120)
        self.hl_days.setValue(45)
        self.hl_days.setSuffix(" days")
        self.hl_days.valueChanged.connect(lambda _=0: self.timers["highlights"].start())
        form.addRow("Look ahead:", self.hl_days)
        self.hl_plan = QPushButton("Plan this")
        self.hl_plan.setToolTip("A planet, the Moon's partner or a comet: plan it from that night in Target. A meteor "
                                "shower: What's up on that night. An eclipse: the Eclipses view.")
        self.hl_plan.setEnabled(False)
        self.hl_plan.clicked.connect(self.plan_highlight)
        form.addRow(self.hl_plan)
        save_b = QPushButton("Save to library")
        save_b.setToolTip("Keep this calendar in the photo library (its _processed folder, under _plans), as a run "
                          "of its own")
        save_b.clicked.connect(lambda: self._save("highlights"))
        form.addRow(save_b)
        lv.addWidget(muted("From the night chosen above, for your site: each event says whether you can see it in the "
                          "dark (in twilight for Mercury and Venus) and when. Close pairs are as seen from the "
                          "Earth's centre, and a comet's brightness is a forecast."))
        lv.addStretch(1)
        left.setMaximumWidth(330)
        self.hl_list = QListWidget()
        self.hl_list.setAccessibleName("Highlights")
        self.hl_list.setWordWrap(True)
        self.hl_list.currentItemChanged.connect(self._highlight_selected)
        self.hl_list.itemDoubleClicked.connect(lambda _it: self.plan_highlight())
        self.hl_empty = EmptyOverlay(self.hl_list)
        h = QHBoxLayout(w)
        h.addWidget(left)
        h.addWidget(self.hl_list, 1)
        return w

    def _build_moon(self) -> QWidget:
        """The Moon's features (#1302): planner_moon.py's view, asked through this panel's process."""
        self.moon = MoonView()
        self.moon.changed.connect(self.timers["moon"].start)
        self.moon.names_wanted.connect(lambda q: self._send("features", "features", query=q, limit=40))
        self.moon.save_wanted.connect(lambda: self._save("moon"))
        return self.moon

    # ------------------------------------------------------------------ tool and process
    def set_tools(self, tools: dict, library: str) -> None:
        tool = next((t for t in tools.values() if t.ok and (interactive(t) or {}).get("protocol") == PROTOCOL), None)
        changed = _planner_changed(tool, self.tool)
        self.tool = tool
        self.library = library
        self._show_enabled(tool is not None)
        if tool is None:
            self.placeholder.setText(_no_planner_text(tools))
        if tool is not None:
            self.title.setText(f"<b>{interactive(tool).get('title', 'Planner')}</b> ({tool.name} {tool.version})")
        if changed and self.client is not None:
            self.restart()

    def set_library(self, library: str) -> None:
        if library != self.library:
            self.library = library
            if self.client is not None:
                self.restart()

    def settings_changed(self, tool_name: str) -> None:
        if self.tool is not None and tool_name == self.tool.name and self.client is not None:
            self.timers["restart"].start()

    def set_sites(self, names: list[str]) -> None:
        """The saved sites (Site tab). Keeps the pick when it still exists."""
        cur = self.site_box.currentData() or "auto"
        self.site_box.blockSignals(True)
        self.site_box.clear()
        self.site_box.addItem(SITE_AUTO, "auto")
        for n in names:
            self.site_box.addItem(n, n)
        self.path.set_sites(names)
        i = self.site_box.findData(cur)
        self.site_box.setCurrentIndex(max(i, 0))
        self.site_box.blockSignals(False)

    def _site_picked(self, _i: int = 0) -> None:
        if self.tool is not None and self.client is not None:
            self.timers["restart"].start()

    def _site_cfg(self, cfg: dict) -> dict:
        """The tool's settings with the picked site name (a copy; the Settings tab is untouched)."""
        name = self.site_box.currentData() or "auto"
        if name == "auto":
            return cfg
        out = dict(cfg)
        out["site"] = dict(cfg.get("site") or {}, name=name)
        return out

    def gear_changed(self) -> None:
        """The shared gear or site file was saved: a running planner starts again to read it."""
        if self.tool is not None and self.client is not None:
            self.timers["restart"].start()

    def activate(self) -> None:
        """The tab was shown: start the planner the first time."""
        self.active = True
        if self.tool is not None and self.client is None:
            self.restart()

    def restart(self) -> None:
        if self.tool is None:
            return
        if self.client is not None:
            self.client.on_exit = None
            self.client.stop()
        _label, cfg, _dirty, _problems = self.config_provider(self.tool)
        cfg = self._site_cfg(cfg)
        # with no photo library yet, a scratch one in AstroProc's own folder: astroplan keeps its orbit lists and
        # caches under the library, and without one wrote them into the tool's own folder
        lib = self.library
        if not lib:
            lib = str(app_dir() / "planner")
            Path(lib).mkdir(parents=True, exist_ok=True)
        self.client = LiveClient(self.tool, lib, cfg, self._message.emit,
                                 lambda code, err: self._exited.emit(code, err))
        self.pending.clear()
        self.latest.clear()
        self._frame_busy(False)
        self._say("Starting the planner…")
        try:
            self.client.start()
        except OSError as e:
            self._say(f"The planner couldn't start: {e}. Check setup (Tools menu) says what is missing.", "error")

    def _say(self, text: str, level: str = "") -> None:
        """The status line: the tools' own prefix ("eclipses: …") taken off and a capital put on, in the
        warning or error colour for those (UI style guide: Meaning), the whole text in the tooltip."""
        text = str(text or "")
        m = re.match(r"^(sky|plan|eclipses|frame|framing|moon|path|print|weather|names|update|hello)\s*:\s*", text)
        if m:
            text = text[m.end():]
        text = text[:1].upper() + text[1:]
        self.status.setText(text)
        self.status.setToolTip(text if len(text) > 60 else "")
        colour = {"warning": STATUS_COLOUR["paused"], "error": STATUS_COLOUR["failed"]}.get(level)
        self.status.setStyleSheet(f"color: {colour};" if colour else "")

    def shutdown(self) -> None:
        if self.client is not None:
            self.client.on_exit = None
            self.client.stop()

    def _show_enabled(self, on: bool) -> None:
        self.views.setVisible(on)
        self.placeholder.setVisible(not on)
        self.site_note.setVisible(on and self.no_site)
        set_applies(self.update_btn, on, "No planning tool found: see the message below.")

    # ------------------------------------------------------------------ requests
    def _send(self, kind: str, op: str, **params) -> None:
        if self.tool is None:
            return
        if self.client is None:
            self.restart()
        rid = self.client.send(op, **params)
        self.pending[rid] = kind
        self.latest[kind] = rid
        if kind == "frame":
            self._frame_busy(True)
        if kind in ("sky", "plan", "eclipses", "update", "frame", "highlights", "moon", "path", "print"):
            self._say({"sky": "Working out what's up…", "plan": "Planning…",
                                 "frame": "Framing (the first look at a field downloads its sky image)…",
                                 "eclipses": "Working out eclipses…",
                                 "highlights": "Working out the highlights ahead…",
                                 "moon": "Working out the light on the Moon…",
                                 "path": "Working out where the eclipse is seen…",
                                 "print": "Making the page to print…",
                                 "update": "Downloading the comet and asteroid lists…"}[kind])

    def _night_iso(self) -> str:
        return self.night.date().toString("yyyy-MM-dd")

    def _gear(self) -> list[str] | None:
        names = [a.text() for a in self.gear_actions if a.isChecked()]
        return None if len(names) == len(self.gear_actions) else names

    def _kinds(self) -> list[str]:
        return [k for k, cb in self.kind_boxes.items() if cb.isChecked()]

    def _slider_time(self) -> dt.datetime | None:
        if self.night_dark is None:
            return None
        a, _ = self.night_dark
        return a + dt.timedelta(minutes=15 * self.slider.value())

    def _request_sky(self) -> None:
        if self.no_site:
            return
        kinds = self._kinds()
        if not kinds:
            self.sky_note.setText("Tick at least one kind of target.")
            return
        t = self._slider_time() if self.at_time.isChecked() else None
        self._send("sky", "sky", night=self._night_iso(), time=t.strftime("%H:%M") if t else None, kinds=kinds,
                   gear=self._gear(), min_alt=self.min_alt.value(), limit=self.limit.value(),
                   offline=self.offline.isChecked())

    def _request_weather(self) -> None:
        """The night's forecast, when its box is ticked: apart from the list, which never waits for it."""
        if not self.no_site and self.weather.enabled():
            self._send("weather", "weather", night=self._night_iso(), offline=self.offline.isChecked(), **self.weather.request())

    def _fill_recent_menu(self) -> None:
        """The targets planned recently, newest first (#30); picking one plans it."""
        m = self.recent_menu
        m.clear()
        names = [n for n in (self.app_settings.get(recent.RECENT_TARGETS) or []) if isinstance(n, str)]
        if not names:
            m.addAction("No recent targets yet").setEnabled(False)
        for n in names:
            m.addAction(n).triggered.connect(lambda _=False, n=n: self.plan_target(n))
        m.addSeparator()
        a = m.addAction("Clear recent targets")
        a.setEnabled(bool(names))
        a.triggered.connect(lambda _=False: (self.app_settings.set(recent.RECENT_TARGETS, []), self.app_settings.save()))

    def plan_target(self, name: str) -> None:
        """Type a target into the Target view and plan it."""
        self.target.setText(name)
        self._request_plan()

    def _request_plan(self) -> None:
        name = self.target.text().strip()
        if not name or self.no_site:
            return
        self._plan_asked = name
        self._send("plan", "plan", target=name, start=self._night_iso(), days=self.days.value(), gear=self._gear(),
                   offline=self.offline.isChecked())

    def _request_eclipses(self) -> None:
        if self.no_site:
            return
        self._send("eclipses", "eclipses", start=self._night_iso(), months=self.months.value(),
                   offline=self.offline.isChecked())

    def _request_highlights(self) -> None:
        if self.no_site:
            return
        self._send("highlights", "highlights", start=self._night_iso(), days=self.hl_days.value(),
                   offline=self.offline.isChecked())

    def _request_moon(self) -> None:
        if not self.no_site:
            self._send("moon", "moon", start=self._night_iso(), **self.moon.request())

    def _request_path(self) -> None:
        req = self.path.request()
        if req and not self.no_site:
            self._send("path", "path", **req)

    def _request_names(self) -> None:
        q = self.target.text().strip()
        if len(q) >= 1:
            self._send("names", "names", query=q, limit=40)

    def _names_for(self, edit: QLineEdit) -> None:
        q = edit.text().strip()
        if q:
            self._send("names", "names", query=q, limit=40)

    def _request_frame(self) -> None:
        name = self.f_target.text().strip()
        if not name:
            return
        setup = self.f_setup.currentData()
        gear = self._gear()
        if setup:
            gear = [setup] + [g for g in (gear or [a.text() for a in self.gear_actions]) if g != setup]
        self._send("frame", "frame", target=name, night=self._night_iso(), gear=gear,
                   angle=self.f_angle_box.value(), panels=self._panels(),
                   overlap=self.f_overlap.value(), survey=self.f_survey.currentData(), filter=self._filter(),
                   offline=self.offline.isChecked())

    def _panels(self) -> str:
        """The mosaic as the tool takes it ("2x1"); the list shows "2 × 1"."""
        return self.f_panels.currentText().replace("×", "x").replace(" ", "").strip() or "1x1"

    def _filter(self) -> str:
        """The filter chosen for the framing; "" for none, or for text that is no filter's name."""
        text = self.f_filter.currentText().strip()
        return text if self.f_filter.findText(text, Qt.MatchFlag.MatchFixedString) > 0 else ""

    def _filter_chosen(self, *_a) -> None:
        """A filter was picked, or taken away: frame again and show its picture."""
        name = self._filter()
        if name == self._filter_shown:
            return
        self._filter_shown = name
        if name:
            self.f_pics.setCurrentWidget(self.f_filter_page)
        self._frame_changed()

    def _fill_filters(self, res: dict) -> None:
        """The planner's filters: none, yours, then the built-in list's. An older astroplan sends none."""
        names = [f["name"] for f in res.get("filters") or []]
        mine = sum(1 for f in res.get("filters") or [] if f.get("mine"))
        cur = self._filter() or str((res.get("frame") or {}).get("filter") or "")
        self.f_filter.blockSignals(True)
        self.f_filter.clear()
        self.f_filter.addItems([NO_FILTER, *names])
        if 0 < mine < len(names):
            self.f_filter.insertSeparator(1 + mine)
        self.f_filter.setCompleter(WordCompleter(names, self.f_filter))
        self.f_filter.setCurrentIndex(max(0, self.f_filter.findText(cur)) if cur else 0)
        self.f_filter.blockSignals(False)
        self._filter_shown = self._filter()
        set_applies(self.f_filter, bool(names), "This astroplan is too old to preview a filter.")

    def _frame_busy(self, on: bool) -> None:
        """Show (or hide) the moving bar under Frame, and grey the button while a framing is made."""
        import time
        if on and self.f_busy_started is None:
            self.f_busy_started = time.monotonic()
        elif not on:
            self.f_busy_started = None
        self.f_busy_box.setVisible(on)
        self._apply_targets()
        if on:
            self._frame_busy_text()
            self.f_busy_tick.start()
        else:
            self.f_busy_tick.stop()

    def _frame_busy_text(self) -> None:
        import time
        if self.f_busy_started is None:
            return
        n = int(time.monotonic() - self.f_busy_started)
        more = " (downloading the sky image; up to a minute when CDS is down)" if n >= 5 else ""
        self.f_busy_lab.setText(f"Framing… {n} s{more}")

    def _frame_changed(self, *_):
        if self.f_target.text().strip():
            self.timers["frame"].start()

    def _frame_target(self) -> None:
        name = self.target.text().strip()
        if name:
            self.f_target.setText(name)
        self.views.setCurrentIndex(3)
        self._request_frame()

    def _use_best_angle(self) -> None:
        a = self.f_best.property("angle")
        if a is not None:
            self.f_angle_box.setValue(int(a))

    # ------------------------------------------------------------------ changes
    def _changed_all(self, *_):
        self.timers["sky"].start()
        self.weather.new_night()
        self.timers["weather"].start()
        if self.views.currentIndex() == 1 and self.target.text().strip():
            self.timers["plan"].start()
        if self.views.currentIndex() == 2:
            self.timers["eclipses"].start()
        if self.views.currentIndex() == 3:
            self._frame_changed()
        if self.views.currentIndex() == HIGHLIGHTS:
            self.timers["highlights"].start()
        if self.views.currentIndex() == MOON:
            self.timers["moon"].start()

    def _night_changed(self, *_):
        self.night_dark = None
        self._changed_all()

    def _view_changed(self, idx: int) -> None:
        if self.no_site and idx in NEEDS_SITE:
            return
        if idx == 1 and self.target.text().strip() and "plan" not in self.latest:
            self.timers["plan"].start()
        if idx == 2 and "eclipses" not in self.latest:
            self.timers["eclipses"].start()
        if idx == 3 and not self.f_target.text().strip() and self.target.text().strip():
            self.f_target.setText(self.target.text().strip())
        if idx == 3 and "frame" not in self.latest:
            self._frame_changed()
        if idx == HIGHLIGHTS and "highlights" not in self.latest:
            self.timers["highlights"].start()
        if idx == MOON and "moon" not in self.latest:
            self.timers["moon"].start()

    def _time_toggled(self, on: bool) -> None:
        set_applies(self.slider, on, SLIDER_OFF)
        self._slider_moved(self.slider.value())
        self.timers["sky"].start()

    def _slider_moved(self, _v: int) -> None:
        t = self._slider_time()
        self.time_lab.setText(t.strftime("%H:%M") if t else "")
        if self.at_time.isChecked():
            self.timers["sky"].start()

    def _gear_toggled(self, *_):
        on = [a.text() for a in self.gear_actions if a.isChecked()]
        if not on and self.gear_actions:
            self.gear_actions[0].setChecked(True)
            return
        self.gear_btn.setText("Gear: all setups" if len(on) == len(self.gear_actions) else "Gear: " + ", ".join(on))
        self._changed_all()

    # ------------------------------------------------------------------ answers
    def _on_message(self, msg: dict) -> None:
        if msg.get("event") == "ready":
            self._say(f"Planner ready ({self.tool.name} {msg.get('version', '')})")
            self._send("hello", "hello")
            return
        if msg.get("event") == "error":
            self._frame_busy(False)
            self._say(f"The planner couldn't start: {msg.get('message')}", "error")
            return
        rid = msg.get("id")
        kind = self.pending.pop(rid, None)
        if kind is None or rid != self.latest.get(kind):
            return                                   # an answer nobody waits for any more
        if kind == "frame":
            self._frame_busy(False)                  # the newest framing is back (drawn, or an error)
        warnings = [m["message"] for m in msg.get("messages") or [] if m.get("level") == "warning"]
        if not msg.get("ok"):
            if kind == "path":
                self.path.refused()
            if kind == "weather":
                self.weather.refused(str(msg.get("error")))
                return
            if kind == "prepare":
                if self.prepare_box is not None:
                    self.prepare_box.refused(str(msg.get("error")))
                return
            self._say(f"{KIND_TEXT.get(kind, kind.capitalize())} didn't work: {msg.get('error')}", "error")
            return
        res = msg.get("result") or {}
        getattr(self, f"_show_{kind}")(res)
        if warnings:
            self._say(warnings[-1], "warning")
        elif kind not in ("names", "features", "weather", "prepare") and not self.no_site:   # with no site, the line on the page says what's needed (#1272)
            self._say("Ready")

    def _on_exit(self, code: int, err: str) -> None:
        tail = err.strip().splitlines()[-1] if err.strip() else ""
        self._say(f"The planner stopped (exit {code}){': ' + tail if tail else ''}. Press Restart.", "error")
        self.client = None
        self._frame_busy(False)

    def _show_hello(self, res: dict) -> None:
        self.hello = res
        self._fill_gear(res)
        self._fill_frame(res.get("frame") or {})
        if res.get("gear_error"):
            self._say(res["gear_error"], "warning")
        self._fill_sky(res)
        self.moon.fill(res.get("moon") or {})
        self.weather.fill(res.get("weather") or {})
        lists = res.get("lists") or {}
        parts = [f"{k}: {v['count']} ({v['age_h']:.0f} h old)" if v.get("age_h") is not None else f"{k}: none yet"
                 for k, v in lists.items()]
        site = res.get("site") or {}
        self._apply_site(site.get("latitude") is not None)
        if self.no_site:
            self._say("Set your site in the Site tab (or site.latitude / site.longitude in astroplan's "
                                "settings), then Restart.")
            return
        hz = (f" Horizon profile: {len(site['horizon'])} points; targets behind it don't count as up."
              if site.get("horizon") else "")
        self.sky_note.setText(f"Site {_deg(site['latitude'])}, {_deg(site['longitude'])}.{hz} Orbit lists: "
                              + "; ".join(parts))
        self._request_sky()
        self._request_weather()
        if self.views.currentIndex() == 2:
            self._request_eclipses()
        if self.views.currentIndex() == HIGHLIGHTS:
            self._request_highlights()
        if self.views.currentIndex() == MOON:
            self._request_moon()

    def _fill_gear(self, res: dict) -> None:
        """The gear menu (each setup ticked when the planner uses it) and the framing's setup list."""
        self.gear_menu.clear()
        self.gear_actions = []
        use = set(res.get("gear_use") or [])
        for g in res.get("gear") or []:
            a = QAction(g["name"], self.gear_menu)
            a.setCheckable(True)
            a.setChecked(not use or g["name"] in use)
            a.setToolTip(f"{g['camera']}, {g['focal_mm']:.0f} mm: field {g['field_deg'][0]:.2f}° × {g['field_deg'][1]:.2f}°")
            a.toggled.connect(self._gear_toggled)
            self.gear_menu.addAction(a)
            self.gear_actions.append(a)
        self._gear_toggled()
        cur = self.f_setup.currentData()
        self.f_setup.blockSignals(True)
        self.f_setup.clear()
        self.f_setup.addItem("Best suited", None)
        for g in res.get("gear") or []:
            self.f_setup.addItem(g["name"], g["name"])
        i = self.f_setup.findData(cur)
        self.f_setup.setCurrentIndex(max(i, 0))
        self.f_setup.blockSignals(False)
        self._fill_filters(res)

    def _fill_frame(self, fr: dict) -> None:
        """The framing's angle and overlap from the planner's settings, without re-planning."""
        for wdg, key in ((self.f_angle_box, "angle_deg"), (self.f_overlap, "overlap_pct")):
            if key in fr:
                wdg.blockSignals(True)
                v = int(round(float(fr[key])))
                wdg.setValue(v % 360 if key == "angle_deg" else max(0, min(60, v)))
                wdg.blockSignals(False)
        self.f_angle.blockSignals(True)
        self.f_angle.setValue(self.f_angle_box.value())
        self.f_angle.blockSignals(False)

    def _fill_sky(self, res: dict) -> None:
        """The sky list's kinds, lowest altitude, length and days from the planner's settings, without re-planning."""
        sky = res.get("sky") or {}
        for k, cb in self.kind_boxes.items():
            cb.blockSignals(True)
            cb.setChecked(k in (sky.get("kinds") or [k]))
            cb.blockSignals(False)
        for w, key in ((self.min_alt, "min_altitude_deg"), (self.limit, "limit")):
            w.blockSignals(True)
            w.setValue(int(sky.get(key, w.value())))
            w.blockSignals(False)
        self.days.blockSignals(True)
        self.days.setValue(int((res.get("plan") or {}).get("days", 14)))
        self.days.blockSignals(False)

    def _apply_site(self, have: bool) -> None:
        """Grey the views that need a site while none is set, and go back to the one left when it is."""
        was, self.no_site = self.no_site, not have
        self.site_note.setVisible(not have and self.views.isVisibleTo(self))
        if not have:
            if not was:
                self._view_before = self.views.currentIndex()
            for i in NEEDS_SITE:
                self.views.setTabEnabled(i, False)
                self.views.setTabToolTip(i, NO_SITE)
            if self._view_before in NEEDS_SITE:
                self.views.setCurrentIndex(3)
            return
        for i in NEEDS_SITE:
            self.views.setTabEnabled(i, True)
            self.views.setTabToolTip(i, "")
        if was and self._view_before is not None and self.views.currentIndex() == 3:
            self.views.setCurrentIndex(self._view_before)
        self._view_before = None

    def _apply_targets(self) -> None:
        """Plan, Frame and Save are greyed until their target box says what to work on."""
        for edit, buttons in ((self.target, (self.plan_btn, self.plan_save, self.plan_print, self.plan_frame)),
                              (self.f_target, (self.f_go, self.f_save))):
            have = bool(edit.text().strip())
            for b in buttons:
                set_applies(b, True)
                if not have:
                    set_applies(b, False, "Type a target first.")
        if self.f_busy_started is not None:
            set_applies(self.f_go, False, "A framing is being made.")

    def _show_sky(self, res: dict) -> None:
        self.sky = res
        self._set_night(res.get("dark") or {})
        at = res.get("time") is not None
        self.sky_table.horizontalHeaderItem(5).setText("Now" if at else "Hours")
        star = look.icon("star")
        every = res.get("targets") or []
        want = self.fill_box.currentData()
        targets = [t for t in every if fill_keeps(t, want)]
        rows = [_sky_row(i, t, at, star) for i, t in enumerate(targets, 1)]
        watched = [i for i, t in enumerate(targets) if t.get("watch")]
        lim = self.limit.value()
        _fill(self.sky_table, rows[:lim], targets[:lim])
        if star is not None:
            self._mark_watched(watched, lim, star)
        needs = self._mark_lacking(targets[:lim])
        imgs = res.get("images") or {}
        self.sky_map.show_file(imgs.get("sky_map"))
        self.tonight.show_file(imgs.get("tonight"))
        self.events.setPlainText(res.get("text", ""))
        self.sky_note.setText(_sky_note(res, len(every), lim, at, len(targets) if want is not None else None,
                                        self.fill_box.currentText())
                              + (f" {needs} marked in Kind need{'s' if needs == 1 else ''} the internet for a full plan or framing: Prepare for a "
                                 "trip… fetches that ahead." if needs else ""))

    def _fill_changed(self, _i: int = 0) -> None:
        """The field filter: remembered, and the list shown again from the last answer (nothing is re-planned)."""
        self.app_settings.set("planner_fill", self.fill_box.currentText())
        self.app_settings.save()
        if self.sky:
            self._show_sky(self.sky)

    def _set_night(self, dark: dict) -> None:
        """Set the time slider to the night from sunset (to the quarter hour) to sunrise in 15-minute steps,
        keeping the chosen time of night when there was one, else starting 2 h after dusk."""
        if not (dark.get("sunset") and dark.get("sunrise")):
            return
        a = dt.datetime.fromisoformat(dark["sunset"]).replace(second=0, microsecond=0)
        a -= dt.timedelta(minutes=a.minute % 15)
        b = dt.datetime.fromisoformat(dark["sunrise"])
        new = (a, b)
        if self.night_dark == new:
            return
        old_t = self._slider_time()
        self.night_dark = new
        self.slider.blockSignals(True)
        self.slider.setRange(0, max(1, int((b - a).total_seconds() // 900) + 1))
        if old_t is not None:
            want = int(round(((old_t - a).total_seconds() % 86400) / 900))
            self.slider.setValue(min(max(want, 0), self.slider.maximum()))
        else:
            dusk = dt.datetime.fromisoformat(dark["dusk"]) if dark.get("dusk") else a
            self.slider.setValue(int((dusk - a).total_seconds() // 900) + 8)
        self.slider.blockSignals(False)
        self._slider_moved(self.slider.value())

    def _mark_watched(self, watched: list[int], lim: int, star) -> None:
        """A star on the listed rows of watched targets."""
        for r in watched:
            if r < lim and self.sky_table.item(r, 1) is not None:
                self.sky_table.item(r, 1).setIcon(star)
                self.sky_table.item(r, 1).setToolTip("On your watch list")

    def _mark_lacking(self, targets: list[dict]) -> int:
        """Working offline: a mark on the listed targets whose positions or sky images aren't here; how many."""
        rows = [(r, t["lacks"]) for r, t in enumerate(targets) if t.get("lacks")]
        for r, what in rows:
            it = self.sky_table.item(r, 2)
            if it is None:
                continue
            if look.icon("info") is not None:
                it.setIcon(look.icon("info"))
            it.setToolTip("Its positions from JPL aren't here: a plan is worked out from its orbit, good to a few arcminutes" if what == "positions"
                          else "Its sky images aren't here: the framing view draws its chart without them")
        return len(rows)

    def _sky_selected(self) -> None:
        r = self.sky_table.currentRow()
        it = self.sky_table.item(r, 0) if r >= 0 else None
        t = it.data(Qt.ItemDataRole.UserRole) if it else None
        set_applies(self.plan_sel_btn, bool(t), "Select a target in the list first.")
        if not t:
            return
        tg = t["target"]
        lines = [tg["name"], f"{tg['kind']}{(', ' + tg['type']) if tg.get('type') else ''}",
                 f"RA {t['ra']:.3f}, Dec {t['dec']:+.3f}", f"magnitude {_f(t.get('magnitude'))}",
                 f"up in the dark: {_hm(t.get('obs_from'))}-{_hm(t.get('obs_to'))} ({_f(t.get('hours'))} h), highest "
                 f"{_f(t.get('highest'), '{:.0f}')}° at {_hm(t.get('best_time'))}",
                 f"Moon {_f(t.get('moon_sep'), '{:.0f}')}° away", f"best setup: {t.get('best_setup')}: {t.get('why')}"]
        if t.get("full_name"):
            lines.append(f"JPL: {t['full_name']} (orbit elements {_f(t.get('elements_age_days'), '{:.0f}')} days from "
                         "their epoch)")
        self.details.setPlainText("\n".join(lines))

    def _plan_selected(self) -> None:
        r = self.sky_table.currentRow()
        it = self.sky_table.item(r, 0) if r >= 0 else None
        t = it.data(Qt.ItemDataRole.UserRole) if it else None
        if not t:
            return
        tg = t["target"]
        name = tg["query"] if tg["kind"] == "deep sky" else tg["name"]
        self.target.setText(name)
        self.views.setCurrentIndex(1)
        self._request_plan()

    def _show_plan(self, res: dict) -> None:
        if self._plan_asked:                 # planned: a recent target (#30)
            self.app_settings.set(recent.RECENT_TARGETS, recent.remember(
                [n for n in (self.app_settings.get(recent.RECENT_TARGETS) or []) if isinstance(n, str)],
                self._plan_asked, key=recent.target_key))
            self.app_settings.save()
        rows = [_night_row(n) for n in res.get("nights") or []]
        _fill(self.nights_table, rows)
        hz = bool((res.get("site") or {}).get("horizon"))
        self.nights_table.setColumnHidden(2, not hz)
        if hz:
            self.nights_table.horizontalHeaderItem(2).setToolTip(
                "Dark hours the target is high enough but behind your site's horizon (trees, buildings)")
        self.plan_empty.set_text("" if rows else "No nights in this time when the target is up in the dark. Try "
                                 "more Nights, or another night to start from.")
        self.plan_text.setPlainText(res.get("text", ""))
        imgs = res.get("images") or {}
        self.best_night.show_file(imgs.get("best_night"))
        self.field.show_file(imgs.get("field"))
        best = res.get("best") or []
        self.plan_note.setText(f"{res.get('title', '')}: planned for {res.get('planned_for', '')}. "
                               + (f"Best nights: {', '.join(best)}." if best else "Not observable in these nights."))

    def _show_frame(self, res: dict) -> None:
        imgs = res.get("images") or {}
        self.f_all.show_file(imgs.get("framing"))
        self.f_camera.show_file(self._chosen(res, "camera_view"))
        seen = res.get("filter") or {}
        self.f_filtered.show_file(seen.get("picture"))
        self.f_filter_words.setText("\n".join(seen.get("text") or []))
        self.f_text.setPlainText(res.get("text", ""))
        _fill(self.f_panels_table, [[str(p["panel"]), str(p["row"]), str(p["col"]), p["ra_hms"], p["dec_dms"]]
                                    for p in res.get("panels") or []])
        self._show_best_angle(self._chosen(res, "best_angle"))
        self.f_note.setText(self._frame_note(res))

    @staticmethod
    def _chosen(res: dict, key: str):
        """`key` of the chosen setup's framing; None when there is none."""
        chosen = res.get("chosen", "")
        return next((s.get(key) for s in res.get("setups") or [] if s.get("name") == chosen), None)

    def _show_best_angle(self, ba) -> None:
        """The best-angle button: the angle, or switched off with why when none was worked out."""
        set_applies(self.f_best, True)
        if ba is None:
            set_applies(self.f_best, False, "No best angle was worked out for this framing.")
        self.f_best.setProperty("angle", ba)
        self.f_best.setText(f"{BEST_ANGLE}: {ba:.0f}°" if ba is not None else BEST_ANGLE)

    @staticmethod
    def _frame_note(res: dict) -> str:
        """Where the sky image came from (or why there is none), and the framing's warnings."""
        sk = res.get("sky_image")
        note = (f"{sk['label']} ({'cached' if sk['source'] == 'cache' else 'downloaded'}). {sk['credit']}. "
                f"Image cut-out by {sk.get('service') or 'hips2fits (CDS)'}." if sk else
                "No sky image: " + ((res.get("notes") or [""])[-1]))
        warns = res.get("warnings") or []
        return note + ("\n\n" + "\n".join(warns) if warns else "")

    def _show_eclipses(self, res: dict) -> None:
        self.ecl_list.clear()
        found = res.get("eclipses") or []
        unconfirmed = [e for e in found if e.get("confirmed") is False]
        if unconfirmed:
            # said once here, not after every line
            note = QListWidgetItem("Offline: these are possible eclipses, not yet confirmed. With the internet, "
                                   "AstroProc works out which happen and what you see from your site.")
            note.setFlags(Qt.ItemFlag.ItemIsEnabled)
            warn = look.icon("info")
            if warn is not None:
                note.setIcon(warn)
            self.ecl_list.addItem(note)
        for e in found:
            ok = look.icon("check")
            text = e.get("text", "")
            if e.get("confirmed") is False:
                text = re.sub(r";\s*needs internet to work out\)", ")", text)
            it = QListWidgetItem((("✔ " if e.get("visible") else "   ") if ok is None else "") + text)
            if ok is not None and e.get("visible"):
                it.setIcon(ok)
                it.setToolTip("Visible from your site")
            it.setData(Qt.ItemDataRole.UserRole, e)
            self.ecl_list.addItem(it)
        self.ecl_empty.set_text("" if found else NO_ECLIPSES)
        self.ecl_image.show_file(None)

    def _eclipse_selected(self, item, _prev=None) -> None:
        e = item.data(Qt.ItemDataRole.UserRole) if item else None
        self.ecl_image.show_file((e or {}).get("image"))
        set_applies(self.ecl_print, bool(eclipse_date(e)), "Select an eclipse in the list first.")
        self._path_eclipse()

    def _show_highlights(self, res: dict) -> None:
        self.hl_list.clear()
        found = res.get("events") or []
        ok = look.icon("check")
        for e in found:
            seen = (e.get("seen") or {}).get("visible")
            it = QListWidgetItem((("✔ " if seen else "   ") if ok is None else "") + str(e.get("text", "")))
            if ok is not None and seen:
                it.setIcon(ok)
                it.setToolTip("Seen from your site")
            it.setData(Qt.ItemDataRole.UserRole, e)
            self.hl_list.addItem(it)
        for n in res.get("notes") or []:
            note = QListWidgetItem(n)
            note.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.hl_list.addItem(note)
        self.hl_empty.set_text("" if found else NO_HIGHLIGHTS)
        self.hl_plan.setEnabled(False)

    def _highlight_selected(self, item, _prev=None) -> None:
        e = item.data(Qt.ItemDataRole.UserRole) if item else None
        self.hl_plan.setEnabled(bool(e) and highlight_target(e) is not None)

    def plan_highlight(self) -> str | None:
        """Plan this: the selected event's target in Target from its night, or its night in What's up (a meteor
        shower) or in Eclipses (an eclipse). The view it went to, or None."""
        it = self.hl_list.currentItem()
        e = it.data(Qt.ItemDataRole.UserRole) if it else None
        go = highlight_target(e) if e else None
        if go is None:
            return None
        view, name, night = go
        if night:
            self.night.setDate(QDate.fromString(night, "yyyy-MM-dd"))
        if view == "target":
            self.views.setCurrentIndex(1)
            self.plan_target(name)
        elif view == "sky":
            self.views.setCurrentIndex(0)
        else:
            self.views.setCurrentIndex(2)
        return view

    def _path_eclipse(self) -> None:
        """The eclipse for Where to go: the one selected, once that tab is open."""
        if self.ecl_tabs.currentWidget() is self.path:
            it = self.ecl_list.currentItem()
            self.path.set_eclipse(it.data(Qt.ItemDataRole.UserRole) if it else None)

    def _show_path(self, res: dict) -> None:
        self.path.show_result(res)

    def _plan_place(self, place: dict) -> None:
        """The shooting plan at a place of Where to go, with the first gear setup ticked above."""
        site = {"name": "", "latitude": place["lat"], "longitude": place["lon"], "elevation_m": place["h"],
                "timezone": place.get("zone") or "UTC", "horizon": []}
        gear = self._gear() or []
        self._queue("shoot", {"--date": place["date"], "--gear": gear[0] if gear else None},
                    f"Eclipse plan for {place['name']}", dict(site=site))

    # ------------------------------------------------------------------ a trip without internet
    def _prepare(self) -> None:
        """Prepare for a trip…: the box, and the run behind its Prepare."""
        if self.tool is None:
            return
        plan = self.config_provider(self.tool)[1].get("plan") or {}
        typed = [t for t in (self.target.text().strip(), self.f_target.text().strip()) if t]
        box = self.prepare_box = PrepareDialog(self.app_settings, self.night.date().toPython(), self.path.places(),
                                               list(dict.fromkeys([*typed, *(plan.get("targets") or [])])), self)
        box.wanted.connect(self._request_prepare)
        ok = box.exec()
        self.prepare_box = None
        if ok:
            opts = box.options()
            if self._gear():
                opts["--gear"] = self._gear()
            if self.weather.enabled():
                opts["--set"] = ["weather.enabled=true"]
            self._queue("prepare", opts, f"Prepare for a trip from {opts['--start']}")

    def _request_prepare(self) -> None:
        box = self.prepare_box
        if box is not None:
            box.busy()
            self._send("prepare", "prepare", gear=self._gear(), set={"weather.enabled": self.weather.enabled()}, **box.request())

    def _show_prepare(self, res: dict) -> None:
        if self.prepare_box is not None:
            self.prepare_box.show_result(res)

    def _ask_print(self, title: str) -> dict | None:
        """Print…'s box: the paper and the coordinates, or None."""
        box = PrintDialog(title, self.app_settings, self)
        return box.choice() if box.exec() else None

    def _print_plan(self) -> None:
        name = self.target.text().strip()
        choice = self._ask_print(f"{name}, its best night") if name and not self.no_site else None
        if choice:
            self._send("print", "print", what="plan", target=name, start=self._night_iso(), days=self.days.value(),
                       gear=self._gear(), offline=self.offline.isChecked(), **choice)

    def _print_eclipse(self) -> None:
        it = self.ecl_list.currentItem()
        date = eclipse_date(it.data(Qt.ItemDataRole.UserRole) if it else None)
        place = self.path.selected() if self.ecl_tabs.currentWidget() is self.path else None
        where = f" at {place['name']}" if place else ""
        choice = self._ask_print(f"The eclipse of {date}{where}") if date else None
        if choice:
            self._send("print", "print", what="shoot", date=place["date"] if place else date, gear=(self._gear() or [
                a.text() for a in self.gear_actions])[:1], place=place and {k: place.get(k) for k in ("name", "lat", "lon", "h", "zone")},
                       **choice)

    def _show_print(self, res: dict) -> None:
        try:
            keep_and_open(res["pdf"], str(res.get("title") or "Plan"), self)
        except OSError as e:
            self._say(f"The page couldn't be kept in AstroProc's folder: {e}", "error")

    def _show_weather(self, res: dict) -> None:
        self.weather.show_result(res)

    def _show_moon(self, res: dict) -> None:
        self.moon.show_result(res)

    def _show_features(self, res: dict) -> None:
        self.moon.show_names(res.get("names") or [])

    def _show_names(self, res: dict) -> None:
        self.names_model.setStringList(res.get("names") or [])
        for edit in (self.target, getattr(self, "f_target", None)):
            c = edit.completer() if edit is not None else None
            if c is not None and edit.hasFocus():
                c.complete()

    def _show_update(self, res: dict) -> None:
        parts = [f"{k}: {v['count']}" + (f" ({v['error']})" if v.get("error") else "") for k, v in res.items()]
        self.sky_note.setText("Orbit lists: " + "; ".join(parts))
        self._request_sky()

    # ------------------------------------------------------------------ saving
    def _save(self, what: str) -> None:
        req = self._save_request(what, self._night_iso(), self._gear() or [])
        if req is not None:
            self._queue(what, *req)

    def _queue(self, what: str, opts: dict, title: str, over: dict | None = None) -> None:
        """Run a command of the planner as a run of its own; `over`: sections of the settings to use instead."""
        if self.tool is None or not self.library_gate():
            return
        label, cfg, _dirty, _problems = self.config_provider(self.tool)
        cfg = {**self._site_cfg(cfg), **(over or {})}
        job = Job(tool=self.tool.name, command=what, root=self.library, options=opts, profile=label, config=cfg,
                  title_of_command=title)          # named by describe(): "Target planning: Plan Jupiter · …"
        self.run_requested.emit(job, True)
        self._say(f"Saving “{title}” to the library: its progress is below, the result in Results")

    def _save_request(self, what: str, night: str, gear: list):
        """The options and title of a saved run of `what` ("sky", "plan", "frame", else the eclipses); None
        when it needs a target and none is typed."""
        if what == "sky":
            return self._sky_request(night, gear)
        if what == "plan":
            name = self.target.text().strip()
            if not name:
                return None
            return {"--target": [name], "--start": night, "--days": str(self.days.value()), "--gear": gear}, \
                f"Plan {name}"
        if what == "frame":
            return self._frame_request(night, gear)
        if what == "highlights":
            return {"--start": night, "--ahead": str(self.hl_days.value()),
                    "--offline": True if self.offline.isChecked() else None}, f"Highlights from {night}"
        if what == "moon":
            return self.moon.save_request(night)
        if what == "path":
            return self.path.save_request()
        return {"--start": night, "--months": str(self.months.value())}, f"Eclipses from {night}"

    def _sky_request(self, night: str, gear: list):
        """What's up tonight (or at the slider's time): the options and title."""
        t = self._slider_time() if self.at_time.isChecked() else None
        kinds = self._kinds()
        opts = {"--start": night, "--time": t.strftime("%H:%M") if t else None,
                "--kind": kinds if len(kinds) < len(self.kind_boxes) else [], "--gear": gear,
                "--min-alt": str(self.min_alt.value()), "--limit": str(self.limit.value()),
                "--offline": True if self.offline.isChecked() else None}
        return opts, f"What's up {night}" + (f" {t:%H:%M}" if t else "")

    def _frame_request(self, night: str, gear: list):
        """A framing of the typed target (the chosen setup first): the options and title; None without a
        target."""
        name = self.f_target.text().strip()
        if not name:
            return None
        setup = self.f_setup.currentData()
        fgear = ([setup] + [g for g in gear if g != setup]) if setup else gear
        opts = {"--target": [name], "--start": night, "--gear": fgear, "--angle": str(self.f_angle_box.value()),
                "--panels": self._panels(), "--overlap": str(self.f_overlap.value()),
                "--survey": self.f_survey.currentData(), "--filter": self._filter() or None, "--offline": True if self.offline.isChecked() else None}
        return opts, f"Frame {name}"

    @staticmethod
    def _tonight() -> QDate:
        now = dt.datetime.now()
        d = (now - dt.timedelta(days=1)).date() if now.hour < 12 else now.date()
        return QDate(d.year, d.month, d.day)


def _deg(v) -> str:
    """A latitude or longitude to 2 decimals, without "-0.00"."""
    t = f"{float(v):.2f}"
    return "0.00" if t == "-0.00" else t


def _compass(az) -> str:
    if az is None:
        return ""
    return ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][int(((float(az) % 360) + 22.5) // 45) % 8]
