"""The Settings tab with a tool's ranges and needs (#1288): a setting that does nothing is greyed with the reason and
keeps its value, a number outside its range is marked, and a tool that says neither is as before.

    python tests/settinglimits_check.py [--shot PICTURE.png]

Real Qt (offscreen); skipped when PySide6 isn't installed.
"""
import copy
import os
import shutil
import sys
import tempfile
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

from astrogui.core import settinglimits as SL  # noqa: E402
from astrogui.core.discovery import Launcher, Tool  # noqa: E402
from astrogui.core.state import AppSettings  # noqa: E402
from astrogui.ui.common import apply_dark_theme  # noqa: E402
from astrogui.core import profiles as P  # noqa: E402
from astrogui.ui.settings_panel import SettingsPanel  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


SETTINGS = [
    {"key": "finish.stretch_method", "default": "natural", "type": "str", "choices": ["natural", "ghs"], "help": "the curve"},
    {"key": "finish.ghs_b", "default": 2.0, "type": "float", "min": -5, "max": 15, "step": 0.1, "help": "its shape",
     "depends_on": [{"key": "finish.stretch_method", "values": ["ghs"]}]},
    {"key": "finish.looks", "default": ["natural", "hdr"], "type": "list", "help": "which pictures"},
    {"key": "finish.hdr_strength", "default": 0.6, "type": "float", "min": 0, "max": 1, "step": 0.05,
     "depends_on": [{"key": "finish.looks", "values": ["hdr", "enhanced"]}]},
    {"key": "finish.chart", "default": True, "type": "bool"},
    {"key": "finish.chart_max_labels", "default": 40, "type": "int", "min": 0, "max": 200, "step": 5, "unit": "labels",
     "depends_on": [{"key": "finish.chart", "values": [True]}]},
    {"key": "finish.iterations", "default": None, "type": "number|null", "min": 0, "max": 50, "step": 1},
    {"key": "finish.later", "default": 1, "type": "int", "depends_on": [{"key": "finish.chart", "above": 3}]},
]
app = QApplication.instance() or QApplication(sys.argv)
apply_dark_theme(app)
tools = Path(tempfile.mkdtemp(prefix="tools_"))
(tools / "astrocore" / "astrocore").mkdir(parents=True)
LIMITS = HERE.parents[1] / "astrocore" / "astrocore" / "limits.py"
shutil.copy(LIMITS, tools / "astrocore" / "astrocore" / "limits.py")
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools / "fakeproc")


def tool(settings):
    t = Tool("fakeproc", tools / "fakeproc", "fakeproc", Launcher([sys.executable], "python", "test"))
    t.info = {"name": "fakeproc", "version": "1.0", "settings": copy.deepcopy(settings)}
    return t


def panel(settings):
    p = SettingsPanel(AppSettings())
    p.set_tool(tool(settings))
    p.resize(1100, 520)
    p.show()
    app.processEvents()
    return p


p = panel(SETTINGS)
ed, items, odd = p._editors, p._items, p._odd
b, method = ed["finish.ghs_b"], ed["finish.stretch_method"]
check(not b.isEnabled() and not b.isHidden() and b.toolTip() ==
      "Does nothing now: only when Finish: Stretch method is ghs.", f"greyed, shown, with the reason: {b.toolTip()}")
check(ed["finish.hdr_strength"].isEnabled() and ed["finish.chart_max_labels"].isEnabled(), "what has its need is not")
check(ed["finish.later"].isEnabled(), "a kind of need this version doesn't know greys nothing")
grey = items["finish.ghs_b"].foreground(0).color()
check(grey != items["finish.later"].foreground(0).color() and grey == items["finish.ghs_b"].foreground(3).color(),
      "its name and description are greyed too")
p.tree.setCurrentItem(items["finish.ghs_b"])
check("Does nothing now" in p.about.text() and "Usually -5 to 15." in p.about.text(), "the line under the table says it")

method.setCurrentIndex(1)
check(b.isEnabled() and "Does nothing" not in b.toolTip() and "Does nothing" not in p.about.text(),
      "changing the other setting brings it back at once")
b.setText("22")
b.editingFinished.emit()
check(odd["finish.ghs_b"].isVisibleTo(p) and odd["finish.ghs_b"].text() == "⚠ usually -5 to 15"
      and p._st().values["finish.ghs_b"] == 22 and not p._st().errors, "a value outside the range is marked, and kept")
method.setCurrentIndex(0)
label, cfg, dirty, problems = p.config_for(p.tool)
check(not b.isEnabled() and b.text() == "22" and cfg["finish"]["ghs_b"] == 22 and not problems,
      "greyed again, it keeps its value and the run gets it")
if "--shot" in sys.argv:
    app.processEvents()
    p.grab().save(sys.argv[sys.argv.index("--shot") + 1])
p.reset_one("finish.ghs_b")
check(b.text() == "2.0" and not odd["finish.ghs_b"].isVisibleTo(p) and "Stretch method" in b.toolTip(),
      "Reset works on a greyed one, and the reason stays")
ed["finish.looks"].setText("natural")
ed["finish.looks"].editingFinished.emit()
check("Finish: Looks has hdr or enhanced" in ed["finish.hdr_strength"].toolTip(), "a list: has one of them")
ed["finish.chart"].setChecked(False)
check("Finish: Chart is Yes" in ed["finish.chart_max_labels"].toolTip(), "a tick: said as the tab says it")
p.reset_defaults()
check(ed["finish.hdr_strength"].isEnabled() and not ed["finish.ghs_b"].isEnabled(), "All defaults: worked out again")
check(not odd["finish.iterations"].isVisibleTo(p), "an empty value is not outside a range")

n = panel([{"key": "finish.stars", "default": "off", "type": "str", "choices": ["off", "light"], "min": 0, "max": 1,
             "step": 0.05, "names": {"off": 0, "light": 0.5}, "help": "smaller stars"}])
box = n._editors["finish.stars"]
for typed, want in (("0.35", 0.35), ("Light", "light"), ("huge", "light")):
    box.setEditText(typed)
    box.lineEdit().editingFinished.emit()
    check(n._st().values["finish.stars"] == want and box.currentText() == str(want),
          f"a choice or a number: {typed} gives {n._st().values['finish.stars']}")
spec = n.tool.settings[0]
check([bool(P.check_value(v, spec)) for v in ("light", 0.3, 1, "huge", True)] == [False, False, False, True, True],
      "a settings file can have either too")

plain = [{k: v for k, v in s.items() if k not in ("min", "max", "step", "unit", "depends_on")} for s in SETTINGS]
q = panel(plain)
check(all(e.isEnabled() for e in q._editors.values()) and not q._odd, "an older tool's settings are as before")
(tools / "astrocore" / "astrocore" / "limits.py").unlink()
check(SL.notes(tools, SETTINGS, {}, str) == ({}, {}), "an older astrocore: nothing greyed")

print("\nALL OK" if not fails else f"\n{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
