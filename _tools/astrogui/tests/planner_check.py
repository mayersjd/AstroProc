"""The Planner tab with real Qt (offscreen) and the real astroplan: start its live process, list
what's up, move the time slider, plan a target, list eclipses and the highlights ahead, and queue a save.

    python tests/planner_check.py [TOOLS_DIR] [SCREENSHOT_DIR]

TOOLS_DIR holds astroplan and astrocore (default: the _tools folder this AstroProc is in). Needs
PySide6 (AstroProc's .venv has it) and astroplan's packages in the Python that runs astroplan.
Prints SKIP and exits 0 when PySide6 isn't installed.
"""
import datetime as dt
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ["ASTROGUI_NO_OPEN"] = "1"

try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

from astrogui.core.discovery import discover  # noqa: E402
from astrogui.core.live import interactive  # noqa: E402
from astrogui.core.state import AppSettings  # noqa: E402
from astrogui.ui.planner_panel import PlannerPanel  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


app = QApplication.instance() or QApplication(sys.argv)


def spin(pred, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.02)
    return False


src = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parents[1]
shots = Path(sys.argv[2]) if len(sys.argv) > 2 else None
lib = Path(tempfile.mkdtemp(prefix="lib_")) / "Astrophotography"
tools_dir = lib / "_tools"
tools_dir.mkdir(parents=True)
for name in ("astroplan", "astrocore"):
    shutil.copytree(src / name, tools_dir / name, ignore=shutil.ignore_patterns("__pycache__", ".venv", "tests"))
venv = src / "astroplan" / ".venv"
overrides = {}
if venv.exists():                     # use astroplan's own Python (the copy has no .venv)
    py = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    overrides["astroplan"] = str(py)
tools = {t.name: t for t in discover(tools_dir, overrides, force=True)}
ap = tools.get("astroplan")
if ap is None or not ap.ok:
    print(f"SKIP: astroplan isn't ready here ({ap.error if ap else 'not found'}); set up its environment first")
    sys.exit(0)
check(True, "astroplan found and ready")
check(interactive(ap) == {"command": "serve", "protocol": "astroplan/1", "title": "Planner"}, "astroplan offers the Planner")
if fails:
    sys.exit(1)

config = {"site": {"latitude": 51.48, "longitude": 0.0, "elevation_m": 0, "timezone": "Europe/London"},
          "plan": {"check_planets": False}, "sky": {"eclipse_months": 0}}
# the gear comes from the shared gear file in the tools folder (AstroProc's Gear tab)
sys.path.insert(0, str(tools_dir / "astrocore"))
from astrocore import gear as G  # noqa: E402
g = G.empty()
g["cameras"] = [G.from_database("cameras", "Canon EOS 4000D")]
g["optics"] = [G.from_database("optics", "Orion StarMax 90mm Maksutov-Cassegrain"),
               {"name": "200 mm lens", "kind": "lens", "focal_mm": 200}]
g["setups"] = [{"name": "Mak", "camera": "Canon EOS 4000D", "optic": "Orion StarMax 90mm Maksutov-Cassegrain"},
               {"name": "200 mm lens", "camera": "Canon EOS 4000D", "optic": "200 mm lens"}]
G.save(g, tools_dir / "astro_gear.json")
os.environ.pop("ASTRO_GEAR", None)
from astrogui.core import gearlib  # noqa: E402
gearlib.use_tools_dir(tools_dir)        # as AstroProc does: tool runs are told where the gear file is
panel = PlannerPanel(AppSettings(), lambda tool: ("test profile", config, False, []))
panel.resize(1300, 850)
panel.show()
queued = []
panel.run_requested.connect(lambda job, now: queued.append(job))
panel.set_tools(tools, str(lib))
panel.offline.setChecked(True)          # no downloads in the test
panel.night.setDate(panel.night.date().fromString("2026-11-04", "yyyy-MM-dd"))
panel.activate()
check(spin(lambda: panel.sky_table.rowCount() > 20 and panel.gear_actions), "what's up: targets listed")      # in either order
check([a.text() for a in panel.gear_actions] == ["Mak", "200 mm lens"], f"gear setups from the shared gear file ({[a.text() for a in panel.gear_actions]})")
names = [t["target"]["name"] for t in panel.sky["targets"]]
check(any("M 31" in n for n in names) and "Saturn" in names, "M 31 and Saturn are up on 2026-11-04")
check(panel.sky_table.rowCount() == panel.limit.value(), "the table shows the 'Targets listed' best")


# the field filter (#28): from astroplan's fill class for each target's best setup, without re-planning
from PySide6.QtCore import Qt  # noqa: E402
def listed():
    return [panel.sky_table.item(r, 0).data(Qt.ItemDataRole.UserRole) for r in range(panel.sky_table.rowCount())]


check(all((t.get("fill") or {}).get("class") in ("fits", "mosaic", "small", "unknown") for t in panel.sky["targets"]),
      "each target comes with its field-fill class")
asked = panel.sky
for lab, cls in (("Needs a mosaic", {"mosaic"}), ("Too small", {"small"}), ("Fits the field", {"fits"})):
    panel.fill_box.setCurrentIndex(panel.fill_box.findText(lab))
    got = listed()
    want = [t for t in panel.sky["targets"] if t["fill"]["class"] in cls]
    check(got == want[:panel.limit.value()] and panel.sky is asked and lab.lower() in panel.sky_note.text(),
          f"{lab}: only those targets, from the same list ({len(got)} of {len(panel.sky['targets'])})")
panel.fill_box.setCurrentIndex(panel.fill_box.findText("Fits, or a mosaic up to 4 panels"))
check(all(t["fill"]["class"] == "fits" or (t["fill"]["class"] == "mosaic" and t["fill"]["panels"] <= 4) for t in listed()),
      "fits, or a mosaic of up to 4 panels")
check(any(t["target"]["name"] == "Saturn" for t in [t for t in panel.sky["targets"] if t["fill"]["class"] == "small"]),
      "Saturn is too small for the field")
panel.fill_box.setCurrentIndex(0)
check(len(listed()) == panel.limit.value() and "of them" not in panel.sky_note.text(), "Any lists them all again")
check(panel.sky_map.path and Path(panel.sky_map.path).exists(), "sky map shown")
if shots:
    shots.mkdir(parents=True, exist_ok=True)
    spin(lambda: False, 0.5)
    panel.grab().save(str(shots / "planner_whats_up.png"))

# one time on the slider: 05:30, planets only
panel.kind_boxes["deep sky"].setChecked(False)
panel.kind_boxes["asteroid"].setChecked(False)
panel.kind_boxes["comet"].setChecked(False)
panel.at_time.setChecked(True)
a, _ = panel.night_dark
panel.slider.setValue(int(((a.replace(hour=5, minute=30) + __import__("datetime").timedelta(days=1)) - a)
                          .total_seconds() // 900))
check(spin(lambda: (panel.sky.get("time") or "").startswith("2026-11-05T05:30")), "the slider asks for 05:30")
names = [panel.sky_table.item(r, 1).text() for r in range(panel.sky_table.rowCount())]
check("Jupiter" in names and "Saturn" not in names, f"at 05:30 Jupiter is up and Saturn has set ({names})")
check(panel.sky_table.horizontalHeaderItem(5).text() == "Now", "column shows the altitude now")

# gear: only the Mak
panel.gear_actions[1].setChecked(False)
check(spin(lambda: panel.sky_table.rowCount() > 0 and all(
    panel.sky_table.item(r, 10).text().startswith("Mak") for r in range(panel.sky_table.rowCount()))
    and "Mak" in panel.gear_btn.text()), "gear choice limits the best setup to the Mak")

# plan the selected row
row = next(r for r in range(panel.sky_table.rowCount()) if panel.sky_table.item(r, 1).text() == "Jupiter")
panel.sky_table.selectRow(row)
panel._plan_selected()
check(spin(lambda: panel.nights_table.rowCount() == 14), "planning Jupiter fills 14 nights")
check(panel.app_settings.get("recent_targets") == ["Jupiter"], "a planned target is a recent target (#30)")
panel.recent_menu.aboutToShow.emit()
check([a.text() for a in panel.recent_menu.actions() if not a.isSeparator()] == ["Jupiter", "Clear recent targets"],
      "Recent offers it")
panel.plan_target("M 31")
check(spin(lambda: panel.app_settings.get("recent_targets") == ["M 31", "Jupiter"]), "and the next one comes first")
panel.recent_menu.aboutToShow.emit()
next(a for a in panel.recent_menu.actions() if a.text() == "Jupiter").trigger()
check(spin(lambda: panel.app_settings.get("recent_targets") == ["Jupiter", "M 31"] and "Jupiter" in
           panel.plan_text.toPlainText()), "picking a recent target plans it")
check("Jupiter" in panel.plan_text.toPlainText() and panel.field.path, "plan text and field chart")
if shots:
    spin(lambda: False, 0.5)
    panel.grab().save(str(shots / "planner_target.png"))

# Print… (#1299): the box's choices, and a PDF of AstroProc's own, opened
from PySide6.QtWidgets import QDialog  # noqa: E402
from astrogui.ui import planner_print, planner_weather  # noqa: E402
opened = []
planner_print.open_path = lambda p, _parent=None: opened.append(Path(p))
box = planner_print.PrintDialog("Jupiter", panel.app_settings, panel)
check(box.choice() == {"paper": "a4", "coordinates": False}, "Print…: A4, and no coordinates, at first")
box.paper.setCurrentIndex(1)
box._ok()
check(planner_print.PrintDialog("x", panel.app_settings).choice()["paper"] == "letter", "the paper is remembered")
planner_print.PrintDialog.exec = lambda self: QDialog.DialogCode.Accepted
panel.plan_print.click()
check(spin(lambda: len(opened) == 1) and opened[0].name.startswith("Jupiter") and b"612 792" in opened[0].read_bytes(),
      f"the target's page is made on US Letter and opened ({opened})")

# Prepare for a trip… (#1300): what is ready, the run behind Prepare, and the marks in the list while working offline
panel.at_time.setChecked(False)
panel.kind_boxes["deep sky"].setChecked(True)
marks = lambda: [panel.sky_table.item(r, 2).toolTip() for r in range(panel.sky_table.rowCount())]    # noqa: E731
check(spin(lambda: any("sky images aren't here" in m for m in marks())) and "need the internet" in panel.sky_note.text() and "" in marks(),
      f"offline: what needs the internet is marked ({sum(map(bool, marks()))} of {len(marks())})")
panel.kind_boxes["deep sky"].setChecked(False)
panel.at_time.setChecked(True)
from astrogui.ui import planner_prepare  # noqa: E402


def a_trip(box):
    """In place of the box's exec: check a trip, change it, and press Prepare."""
    a_trip.box = box
    box.places.setPlainText("Luxor=25.69,32.64,80,Africa/Cairo")
    box.targets.setPlainText("M 42\nC/2099 Z9")
    box.nights.setValue(3)
    box.check_btn.click()
    a_trip.busy = not box.check_btn.isEnabled()
    a_trip.found = spin(lambda: "Missing" in box.list.toPlainText())
    a_trip.text, a_trip.note = box.list.toPlainText(), box.note.text()
    box.places.setPlainText("Nowhere=95,0")
    a_trip.changed = box.note.text()
    box.check_btn.click()
    a_trip.refused = spin(lambda: "latitude is -90 to 90" in box.note.text())
    box.places.setPlainText("Luxor=25.69,32.64,80,Africa/Cairo")
    box._ok()
    return QDialog.DialogCode.Accepted


planner_prepare.PrepareDialog.exec = a_trip
panel.prepare_btn.click()
check(a_trip.found and a_trip.busy and "Positions of C/2099 Z9 at Luxor" in a_trip.text and "requests" in a_trip.note, f"what is missing for the trip ({a_trip.note})")
check(a_trip.refused and "press Check again" in a_trip.changed, "a changed trip asks for another Check; a place that doesn't read is said")
job = queued[-1]
check(job.command == "prepare" and job.options["--place"] == ["Luxor=25.69,32.64,80,Africa/Cairo"] and job.options["--target"] == ["M 42", "C/2099 Z9"]
      and job.options["--gear"] == ["Mak"] and "--set" not in job.options, f"Prepare queues the run ({job.describe()})")
first = dt.date.fromisoformat(job.options["--start"])
check((dt.date.fromisoformat(job.options["--end"]) - first).days == 2 and panel.prepare_box is None, "for three nights")
check(planner_prepare.PrepareDialog(panel.app_settings, first, [], ["M 31"]).request()["targets"] == ["M 31", "M 42", "C/2099 Z9"],
      "the trip is remembered")

# completion
panel.target.setText("andro")
panel._request_names()
check(spin(lambda: any(n.startswith("M 31") for n in panel.names_model.stringList())), "typing 'andro' offers M 31")

# eclipses (offline: unconfirmed candidates)
panel.views.setCurrentIndex(2)
check(spin(lambda: panel.ecl_list.count() > 0), f"eclipses listed ({panel.ecl_list.count()})")
from astrogui.core.jobs import build_args  # noqa: E402

# where to go for one of them (#1297): the path of 2027 August 2, with places compared and one planned
path = panel.path
panel.ecl_tabs.setCurrentWidget(path)
check(not path.save_btn.isEnabled() and "Pick an eclipse" in path.save_btn.toolTip(), "with no eclipse picked, it says to")
row = next(i for i in range(panel.ecl_list.count()) if "2027-08-02" in panel.ecl_list.item(i).text())
panel.ecl_list.setCurrentRow(row)
check(spin(lambda: path.map.path and path.table.rowCount() == 1), "the path of 2027-08-02, with the own site")
check(path.date == "2027-08-02" and not path.remove_btn.isEnabled(), "and the own site can't be taken out")
path.place.setText("Luxor=25.69,32.64,80,Africa/Cairo")
path.add_place()
check(spin(lambda: path.table.rowCount() == 1 and path.table.item(0, 0).text() == "Luxor"), "a place added")
check(path.table.item(0, 1).text() == "Total" and path.table.item(0, 2).text().startswith("6 min 1")
      and path.table.item(0, 3).text() == "2027-08-02 13:05" and path.place.text() == "",
      f"Luxor: {[path.table.item(0, c).text() for c in range(7)]}")
path.table.selectRow(0)
panel.ecl_print.click()
check(spin(lambda: len(opened) == 2) and opened[1].name == "Eclipse of 2027-08-02.pdf" and opened[1].stat().st_size > 10000,
      f"the eclipse's page for Luxor ({opened[1:]}; {panel.status.text()})")
path.table.clearSelection()
path.place.setText("Nowhere=95,0")
path.add_place()
check(spin(lambda: "latitude is -90 to 90" in panel.status.text()) and path.places() == ["Luxor=25.69,32.64,80,Africa/Cairo"]
      and path.place.text() == "Nowhere=95,0", "a place that doesn't read is said, and stays in the box")
path.place.clear()
check(not path.plan_btn.isEnabled() and "Select a place" in path.plan_btn.toolTip(), "Plan this place greyed with none selected")
path.table.selectRow(0)
path.plan_btn.click()
job = queued[-1]
check(job.command == "shoot" and job.options["--date"] == "2027-08-02" and job.config["site"]["latitude"] == 25.69
      and job.config["site"]["timezone"] == "Africa/Cairo" and config["site"]["latitude"] == 51.48,
      f"Plan this place queues shoot there, and the own site stays ({job.describe()})")
panel._save("path")
pargs = build_args(queued[-1], ap, "cfg.json")
check(pargs[:3] == ["path", "--root", str(lib)] and pargs[pargs.index("--date") + 1] == "2027-08-02"
      and "Luxor=25.69,32.64,80,Africa/Cairo" in pargs, f"Save queues astroplan path {pargs}")
if shots:
    spin(lambda: False, 0.5)
    panel.grab().save(str(shots / "planner_path.png"))
path.remove_place()
check(spin(lambda: path.table.rowCount() == 1 and path.table.item(0, 0).text() == "Your site"), "taken out again")

# framing (offline: no sky image, the chart with the fields and panels)
panel.target.setText("M 42")
panel.views.setCurrentIndex(3)
check(panel.f_target.text() == "M 42", "Framing takes the Target view's target")
check(spin(lambda: panel.f_all.path and panel.f_text.toPlainText().startswith("M 42")), "framing M 42 drawn")
check([panel.f_setup.itemText(i) for i in range(panel.f_setup.count())] == ["Best suited", "Mak", "200 mm lens"],
      "setups to frame with")
panel.f_setup.setCurrentIndex(2)
panel.f_panels.setCurrentText("2x2")
check(spin(lambda: panel.f_panels_table.rowCount() == 4 and "200 mm lens (chosen)" in panel.f_text.toPlainText()),
      "a 2x2 mosaic of the 200 mm lens")
panel.f_angle_box.setValue(40)
check(spin(lambda: "camera angle 40" in panel.f_text.toPlainText()), "turning the camera redraws")
# the busy bar under Frame: shown and the button greyed while a framing is made, gone when it is back
panel._request_frame()
check(panel.f_busy_box.isVisibleTo(panel) and not panel.f_go.isEnabled()
      and panel.f_busy_lab.text().startswith("Framing… "), "Frame shows the busy bar and greys the button")
check(spin(lambda: not panel.f_busy_box.isVisibleTo(panel) and panel.f_go.isEnabled()),
      "the busy bar goes when the framing is back")
panel._request_frame()
panel._request_frame()                       # asked again before the first came back: only the newest ends it
check(spin(lambda: not panel.f_busy_box.isVisibleTo(panel)) and not panel.pending, "two quick Frames end once")
if shots:
    spin(lambda: False, 0.5)
    panel.grab().save(str(shots / "planner_framing.png"))
# a filter: its picture and words (offline: the curve alone), found by any words of its name (#1285)
names = [panel.f_filter.itemText(i) for i in range(panel.f_filter.count())]
check(names[0] == "None" and len(names) > 100 and not any("AstroSolar" in n for n in names), f"filters to preview ({len(names)})")
panel.f_filter.setEditText("extreme")
panel.f_filter.lineEdit().editingFinished.emit()
check(panel._filter() == "" and panel.f_filtered.path is None, "part of a name isn't a filter yet")
panel.f_filter.setCurrentIndex(panel.f_filter.findText('Optolong L-eXtreme 2"'))
panel.f_filter.activated.emit(panel.f_filter.currentIndex())
check(spin(lambda: panel.f_filtered.path and "glowing nebula" in panel.f_filter_words.text()), "a filter's picture and words")
check(panel.f_pics.currentWidget() is panel.f_filter_page and "With a filter" in panel.f_text.toPlainText(),
      "its page comes to the front, and the Details have its words")
if shots:
    spin(lambda: False, 0.5)
    panel.grab().save(str(shots / "planner_filter.png"))
panel._save("frame")
check(queued[-1].options["--filter"] == 'Optolong L-eXtreme 2"' and "--filter" in build_args(queued[-1], ap, "cfg.json"),
      "Save keeps the filter")
panel.f_filter.setCurrentIndex(0)
panel.f_filter.activated.emit(0)
check(spin(lambda: panel.f_filtered.path is None and panel.f_filter_words.text() == ""), "None takes the picture away")
panel._save("frame")
check(queued and queued[-1].command == "frame" and queued[-1].options["--angle"] == "40" and not queued[-1].options["--filter"]
      and queued[-1].options["--gear"][0] == "200 mm lens" and queued[-1].options["--panels"] == "2x2",
      "Save queues astroplan frame")
fargs = build_args(queued[-1], ap, "cfg.json")
check(fargs[:3] == ["frame", "--root", str(lib)] and "--offline" in fargs, f"frame command line {fargs}")

# save to library: a queued ordinary run
panel.views.setCurrentIndex(0)
panel._save("sky")
check(queued and queued[-1].command == "sky" and queued[-1].options["--time"] == "05:30"
      and queued[-1].options["--gear"] == ["Mak"] and queued[-1].config == config, "Save queues astroplan sky")
args = build_args(queued[-1], ap, "cfg.json")
check(args[:3] == ["sky", "--root", str(lib)] and "--kind" in args and "--offline" in args, f"command line {args}")

# the weather (#1301): off at first, nothing asked for; then the forecast kept for this night, without a network
sys.path.insert(0, str(tools_dir / "astroplan"))
from astroplan import weather as W  # noqa: E402
panel.night.setDate(panel.night.date().fromString("2026-11-04", "yyyy-MM-dd"))
check(not panel.weather.enabled() and "weather" not in panel.latest and not panel.weather.compare_btn.isEnabled(),
      "the forecast is off at first, and nothing asked for it")
check("0.1 degree" in planner_weather.SENT and "non-commercial" in planner_weather.SENT, "the page says what is sent, and to whom")
t0 = dt.datetime(2026, 11, 4, tzinfo=dt.timezone.utc)
made = [{"t": t0 + dt.timedelta(hours=k), "cloud": 10.0 if k < 27 else 95.0, "low": 0.0, "mid": 0.0, "high": 10.0, "humidity": 80.0, "temp": 5.0,
         "dew": 4.0, "wind": 2.0, "gust": 10.0} for k in range(72)]
W._keep(W.cache_dir(lib / "_processed"), (51.5, 0.0), dt.datetime.now(dt.timezone.utc), made)
panel.weather.on.setChecked(True)
check(spin(lambda: panel.weather.hours.rowCount() > 12), f"ticked: the night's hours are listed ({panel.weather.words.text()})")
check("Clear from 16:00 to 02:00. Dew likely all night" in panel.weather.words.text() and "36 km/h" in panel.weather.words.text()
      and "Weather data by" in panel.weather.credit.text(), f"in words, with the credit ({panel.weather.words.text()})")
check([panel.weather.hours.item(0, c).text() for c in range(10)] == ["16:00", "10 %", "0 %", "0 %", "10 %", "80 %", "5\u00b0C", "4\u00b0C", "7 km/h", "36 km/h"],
      "each hour's row")
check(panel.app_settings.get("planner_weather") is True and panel.weather.request()["compare"] is False, "remembered; no other site is asked for")
panel.weather.show_result({"units": "us", "sites": [{"site": "Greenwich", "words": ["Clear all night."], "hours": [{"t": "2026-11-04T17:00:00+00:00",
                           "cloud": 0, "temp": 10, "gust": 10}], "asked": "2026-11-04T12:00:00+00:00"},
                          {"site": "New York", "words": [], "note": "no forecast yet for this night", "hours": []}]})
check(panel.weather.site_table.isVisibleTo(panel.weather) and panel.weather.hours.item(0, 6).text() == "50\u00b0F", "two sites side by side, in US units")
panel.weather.site_table.selectRow(1)
check(panel.weather.words.text() == "New York: No forecast yet for this night." and panel.weather.hours.rowCount() == 0, "a site without one says why")
if shots:
    panel.views.setCurrentIndex(0)
    panel.weather.site_table.selectRow(0)
    panel.weather.parentWidget().parentWidget().setCurrentWidget(panel.weather)
    spin(lambda: False, 0.5)
    panel.grab().save(str(shots / "planner_weather.png"))
panel.night.setDate(panel.night.date().fromString("2026-12-24", "yyyy-MM-dd"))
check(spin(lambda: "no forecast yet" in panel.weather.words.text().lower()) and panel.sky_table.rowCount() > 0, "beyond its reach, it says so")
panel.weather.on.setChecked(False)
check(panel.weather.hours.rowCount() == 0 and not panel.weather.hours.isVisibleTo(panel.weather), "off again: the forecast goes")

# highlights (#1251): the weeks ahead, offline, and Plan this
panel.night.setDate(panel.night.date().fromString("2025-01-01", "yyyy-MM-dd"))
panel.hl_days.setValue(30)
panel.views.setCurrentIndex(4)
check(spin(lambda: any("Mars at opposition" in panel.hl_list.item(i).text() for i in range(panel.hl_list.count()))),
      f"highlights listed, Mars's opposition among them ({panel.hl_list.count()})")
row = next(i for i in range(panel.hl_list.count()) if "Mars at opposition" in panel.hl_list.item(i).text())
panel.hl_list.setCurrentRow(row)
check(panel.hl_plan.isEnabled(), "Plan this offered for a planet")
check(panel.plan_highlight() == "target" and panel.views.currentIndex() == 1 and panel.target.text() == "Mars"
      and panel._night_iso() == "2025-01-15", "Plan this plans Mars from the night of its opposition")
check(spin(lambda: "plan" not in panel.pending.values()), "and the plan comes back")
panel.views.setCurrentIndex(4)
check(spin(lambda: panel.hl_list.count() > 0), "the highlights again")
shower = next((i for i in range(panel.hl_list.count()) if "meteor shower" in panel.hl_list.item(i).text()), None)
if shower is not None:
    panel.hl_list.setCurrentRow(shower)
    check(panel.plan_highlight() == "sky" and panel.views.currentIndex() == 0, "a meteor shower opens What's up")
panel._save("highlights")
check(queued and queued[-1].command == "highlights" and queued[-1].options["--ahead"] == "30",
      "Save queues astroplan highlights")
hargs = build_args(queued[-1], ap, "cfg.json")
check(hargs[:3] == ["highlights", "--root", str(lib)] and "--offline" in hargs, f"highlights command line {hargs}")
from astrogui.ui.planner_panel import highlight_target  # noqa: E402
check(highlight_target({"kind": "close pair", "bodies": ["Moon", "Saturn"], "seen": {"night": "2025-01-04"}})
      == ("target", "Saturn", "2025-01-04") and highlight_target({"kind": "close pair", "bodies": ["Moon"]}) is None,
      "a pair with the Moon plans its planet")

# the Moon's features (#1302): the night's day-night line, then one feature's times, offline
panel.night.setDate(panel.night.date().fromString("2027-01-14", "yyyy-MM-dd"))
moon = panel.moon
panel.views.setCurrentWidget(moon)
check(not moon.nights.isEnabled() and "type its name" in moon.nights.toolTip(), "Nights ahead greyed with no feature, and why")
check(spin(lambda: "day-night line on the night of 2027-01-14" in moon.text.toPlainText()) and moon.image.path,
      "with no name: what is on the day-night line that night, with a picture")
moon.feature.setText("coper")
moon.feature.textEdited.emit("coper")
check(spin(lambda: "Copernicus" in moon.names.stringList()), "typing 'coper' offers Copernicus")
moon.feature.setText("Copernicus")
moon.feature.returnPressed.emit()
check(spin(lambda: moon.text.toPlainText().startswith("Copernicus (crater") and "sunrise on it" in moon.text.toPlainText())
      and moon.nights.isEnabled(), "Copernicus: the coming times it is well lit")
if shots:
    spin(lambda: False, 0.5)
    panel.grab().save(str(shots / "planner_moon.png"))
panel._save("moon")
margs = build_args(queued[-1], ap, "cfg.json")
check(margs[:3] == ["moon", "--root", str(lib)] and margs[margs.index("--feature") + 1] == "Copernicus"
      and margs[margs.index("--nights") + 1] == "60", f"Save queues astroplan moon {margs}")
moon.feature.setText("nowhere at all")
moon.feature.returnPressed.emit()
check(spin(lambda: "no feature of the Moon" in panel.status.text()), "an unknown name says so")
moon.feature.setText("")
moon.feature.textEdited.emit("")
check(spin(lambda: "day-night line" in moon.text.toPlainText()), "emptied, it is the night's line again")
panel._save("moon")
check("--feature" not in queued[-1].options and queued[-1].describe().count("The Moon on 2027-01-14") == 1,
      f"and Save keeps that ({queued[-1].describe()})")

# restart after a settings change, still answering
panel.settings_changed("astroplan")
check(spin(lambda: panel.status.text().startswith("Planner ready") or panel.status.text() == "Ready", 30),
      "restarts after a settings change")
panel.shutdown()
print()
print("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
