"""Guide me, the questions before a tool's first run (#1543), with real Qt (offscreen) and the tools' own `info` and --help:

* for every tool and every answer, the run is exactly the one that the answers stand for;
* the questions show by themselves at a tool's first run, and not for a tool that has run, was asked, or processes no photos;
* no finish is chosen at the very first run, and Start waits for one; the next tool starts from the last tool's answers, as far as it
  offers them;
* what the tool finds in the folder is said, and what to look for when it finds nothing;
* Show all options leaves the questions with the answers in the form, and they don't come back by themselves;
* the line above the form says what was chosen, as the form has it, and Change… opens the questions again;
* Guide me asks what you photographed first, and picks that tool.

    python tests/guide_check.py
"""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

from astrogui.core import guide  # noqa: E402
from astrogui.core.discovery import Launcher, probe, venv_python  # noqa: E402
from astrogui.core.jobs import Job, build_args  # noqa: E402
from astrogui.core.state import AppSettings  # noqa: E402
from astrogui.ui.common import apply_dark_theme  # noqa: E402
from astrogui.ui.run_panel import RunPanel  # noqa: E402

TOOLS_DIR = Path(__file__).resolve().parents[2]
fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


NAMES = ("deepskyproc", "cometproc", "planetproc", "solarproc", "lunarproc", "eclipseproc", "astroplan")
tools = {}
for name in NAMES:
    folder = TOOLS_DIR / name
    # each tool with its own .venv, as in the window; where there is none (CI has one Python for all), with this one (#1600)
    py = str(venv_python(folder)) if venv_python(folder).exists() else sys.executable
    t = probe(name, folder, name, Launcher([py, "-m", name], "python", "", python=[py]))
    if not t.ok:
        print(f"SKIP: {name} doesn't run here: {t.error}")
        continue
    tools[name] = t
if len(tools) < 2:
    sys.exit(1 if fails else 0)

tmp = Path(tempfile.mkdtemp(prefix="guidecheck_"))
library = tmp / "Photos"
library.mkdir()
app = QApplication.instance() or QApplication([])
apply_dark_theme(app)
settings = AppSettings(tmp / "settings.json")
ran: list[Job] = []


def new_panel() -> RunPanel:
    p = RunPanel(settings, lambda tool: ("", None, False, []))
    p.library = str(library)
    p.jobs_provider = lambda: ran
    p.tools_provider = lambda: list(tools.values())
    p.resize(900, 700)
    p.show()
    return p


def command(tool, a: guide.Answers) -> list[str]:
    """The run that the form makes of the answers, without the folder and the gear."""
    settings.data.clear()
    p = new_panel()
    p.set_tool(tool)
    for key, answer in ((p.guide_page.finishes, a.finish), (p.guide_page.checks, a.check)):
        if key[answer].isEnabled():
            key[answer].setChecked(True)
    got = []
    p.run_requested.connect(lambda job, now: got.append((job, now)))
    p.run_btn.click()
    p.close()
    if not got:
        return []
    args = build_args(got[0][0], tool)
    return [x for x in args if x in ("run", "--review", "--no-finish", "--from", "--overwrite")] + [got[0][0].ending]


# the issue's table: what each answer runs
FULL = ["run"]
for name, t in tools.items():
    if name == "astroplan":
        continue
    stacker = name in ("deepskyproc", "cometproc")
    offered = guide.offered(t)
    check(offered == (["here", "elsewhere", "auto"] if stacker else ["elsewhere", "auto"]), f"{name} offers {offered}")
    for a in ([guide.Answers(f, c) for f in offered for c in (False, True)]):
        want = FULL + (["--review"] if a.check else []) + (["--no-finish"] if stacker and a.finish == "elsewhere" else []) \
            + ["" if a.finish == "auto" else a.finish]
        got = command(t, a)
        check(got == want, f"{name}, {a.finish}, {'check' if a.check else 'no check'}: {' '.join(got)}")

# when it shows by itself, and what it opens with
settings.data.clear()
panel = new_panel()
first = tools.get("deepskyproc") or next(iter(tools.values()))
other = tools.get("planetproc") or next(t for t in tools.values() if t is not first)
panel.set_tool(first)
page = panel.guide_page
check(panel.guiding and page.isVisible() and not panel.form_box.isVisible(), "a tool's first run: the questions show in place of the form")
check(not any(page.finishes[k].isChecked() for k in ("here", "elsewhere", "auto")) and page.checks[False].isChecked(),
      "no finish is chosen, and the frames aren't checked")
check(not panel.run_btn.isEnabled() and not panel.queue_btn.isEnabled() and "finish" in panel.run_btn.toolTip() and panel.run_btn.text() == "Start",
      "Start waits for the finish, and says so")
check(not page.what_box.isVisible(), "What did you photograph? isn't asked: the tool says it")
page.finishes["elsewhere"].setChecked(True)
page.checks[True].setChecked(True)
said = page.summary_lab.text()
check(panel.run_btn.isEnabled() and "linear file" in said and "pauses for you to check" in said and "once the photos are sorted" in said,
      f"the summary says what will happen: {said}")
panel.all_btn.click()
check(not panel.guiding and panel.form_box.isVisible() and panel.review_cb.isChecked() and "--no-finish" in panel.cmd.text(),
      f"Show all options: the form, with the answers in it ({panel.cmd.text()[-60:]})")
check(panel.guide_lab.isVisible() and "another program · frames checked first" in panel.guide_lab.text(), f"the line above it: {panel.guide_lab.text()}")
panel.review_cb.setChecked(False)
check("frames not checked" in panel.guide_lab.text(), "the line follows the form")
panel.set_tool(other)
check(panel.guiding and page.finishes["elsewhere"].isChecked() and page.checks[True].isChecked(), "the next tool starts from the last tool's answers")
panel.all_btn.click()
panel.set_tool(first)
check(not panel.guiding, "the questions don't come back by themselves")
panel.guide_lab.linkActivated.emit("change")
check(panel.guiding and page.finishes["elsewhere"].isChecked() and page.checks[False].isChecked() is False, "Change… opens them again with the answers")
panel.end_guide()
if "cometproc" in tools:
    ran.append(Job(tool="cometproc", started="2026-12-01T20:00:00"))
    panel.set_tool(tools["cometproc"])
    check(not panel.guiding, "a tool that has run before isn't asked about by itself")
settings.set("guide_last", {"finish": "here", "check": False})
if "solarproc" in tools:
    panel.set_tool(tools["solarproc"])
    check(panel.guiding and not page.finishes["here"].isEnabled() and not page.finishes["here"].isChecked() and not page.answers.finish,
          "an answer that the tool doesn't offer isn't chosen for it")
if "astroplan" in tools:
    panel.set_tool(tools["astroplan"])
    check(not panel.guiding and not panel.guide_btn.isEnabled() and "no photos" in panel.guide_btn.toolTip(), "the planner has no questions")

# Guide me: what did you photograph?
wanted = []
panel.tool_wanted.connect(lambda n: (wanted.append(n), panel.set_tool(tools[n])))
panel.set_tool(first)
panel.guide_btn.click()
check(page.what_box.isVisible() and "astroplan" not in page.what_buttons and all(b.accessibleName() for b in page.what_buttons.values()),
      f"Guide me asks what you photographed: {[b.text() for b in page.what_buttons.values()]}")
page.what_buttons[other.name].click()
check(wanted == [other.name] and panel.tool is other and panel.guiding and page.what_box.isVisible(), "and picks that tool")


# what is found in the folder
def listed(p, seconds=60) -> str:
    end = time.time() + seconds
    while time.time() < end and p.found_lab.text().startswith("Looking"):
        app.processEvents()
        time.sleep(0.02)
    return p.found_lab.text()


check("finds nothing to process" in listed(page) and "It looks for" in page.found_lab.text(), f"an empty folder: {page.found_lab.text()[:160]}")
items = [{"id": "M42", "parent": None, "label": "M42", "detail": "2 nights, 8 frames"}, {"id": "M42/a", "parent": "M42", "label": "a"},
         {"id": "M42/b", "parent": "M42", "label": "b"}, {"id": "M31", "parent": None, "label": "M31", "detail": "1 night, 5 frames"}]
page._listed(page._asked, items, None)
check("M42: 2 nights, 8 frames; M31: 1 night, 5 frames" in page.found_lab.text(), f"what is found: {page.found_lab.text()}")
page.finishes["auto"].setChecked(True)
check("of M42 and M31" in page.summary_lab.text(), f"the summary names it: {page.summary_lab.text()}")
page.set_only(["M31"])
check("of M31" in page.summary_lab.text() and "M42" not in page.summary_lab.text(), "and only what was ticked with Choose…")
page.root.setText(str(tmp))
check(page.only == [] and panel.root.text() == str(tmp), "another folder: its box is the form's, and nothing stays ticked")
page._listed(page._asked, None, "it broke")
check("couldn't be listed" in page.found_lab.text() and panel.run_btn.isEnabled(), "a list that fails doesn't stop you")
panel.set_gear_setups([])
panel._guide_answered()
check("Gear: <b>not set</b>" in page.setup_lab.text() and "href='gear'" in page.setup_lab.text(), f"gear that isn't there is said: {page.setup_lab.text()}")
panel.set_gear_setups(["Lens on tracker"])
panel._guide_answered()
check("not set" not in page.setup_lab.text().split("<br>")[0], "and gear that is")
kept = json.loads(json.dumps(settings.data))
check(kept["tools"][other.name]["guide"] == {"finish": "auto", "check": page.answers.check}, "the answers are kept beside the form's")
panel.set_busy(True)
check(panel.folded and not page.isVisible() and not panel.form_box.isVisible(), "a run folds the questions away too")
panel.set_busy(False)
check(page.isVisible(), "and they come back when it ends")
panel.close()
shutil.rmtree(tmp, ignore_errors=True)
print("\nALL CHECKS PASSED" if not fails else f"\n{len(fails)} CHECK(S) FAILED")
sys.exit(1 if fails else 0)
