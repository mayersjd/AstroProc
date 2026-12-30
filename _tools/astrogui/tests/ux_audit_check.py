#!/usr/bin/env python3
"""The window fixes from the first-time-user UX audit, with real Qt (offscreen).

The toolbar's library label at every window size (#461), Run now in view at the minimum window (#472), the
library picker starting in Pictures (#473), Cancel for a run paused for review (#474), the Results tab
cleared when the library changes (#460), the run pane leaving the Results tab its room (#477), the keyboard
focus outline (#478), a citation link going to its reference (#465), the settings dialog's Advanced part
(#481) and the Settings filter's count (#486).

    python tests/ux_audit_check.py

Prints SKIP and exits 0 when PySide6 isn't installed.
"""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ["ASTROGUI_NO_OPEN"] = "1"
os.environ.pop("ASTRO_GEAR", None)

try:
    from PySide6.QtWidgets import QApplication, QMessageBox
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)
import realfonts  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


app = QApplication.instance() or QApplication(sys.argv)
realfonts.use_real_fonts(app)
from PySide6.QtCore import Qt  # noqa: E402

from astrogui.core import helpdocs, jobs  # noqa: E402
from astrogui.ui import common  # noqa: E402
from astrogui.ui.common import apply_dark_theme, install_focus_ring  # noqa: E402

apply_dark_theme(app)
watcher = install_focus_ring(app)
for n in ("critical", "warning", "information"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))

base = Path(tempfile.mkdtemp(prefix="uxaudit_"))
lib = base / "libraries" / "My Astro Photos"
other = base / "libraries" / "Another library"
tools_dir = base / "AstroProc" / "_tools"
for d in (lib, other, tools_dir):
    d.mkdir(parents=True)
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools_dir / "fakeproc")
# a finished run in the first library, so the Results tab has something on show
run_dir = lib / "_processed" / "Fake" / "2026-11-01"
run_dir.mkdir(parents=True)
from PySide6.QtGui import QColor, QImage  # noqa: E402
img = QImage(64, 48, QImage.Format.Format_RGB32)
img.fill(QColor(90, 90, 90))
img.save(str(run_dir / "final.jpg"))
(run_dir / "report.json").write_text("{}", encoding="utf-8")
(Path(os.environ["ASTROGUI_HOME"]) / "settings.json").write_text(
    json.dumps({"tools_dir": str(tools_dir), "library": str(lib), "tour_seen": True,
                "tools": {"fakeproc": {"guide": {"left": True}}}}), encoding="utf-8")

from astrogui.ui.main_window import MainWindow  # noqa: E402


def wait(pred, timeout=60.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.02)
    return False


def settle():
    for _ in range(4):
        app.processEvents()


w = MainWindow()
w.resize(1350, 896)
w.show()
check(wait(lambda: "fakeproc" in w.tools and not w._loading, 120), "the fake tool is found")

# ---------------------------------------------------------------- the library label (#461)
for size in [(720, 460), (900, 600), (1350, 896)]:
    w.resize(*size)
    settle()
    lab = w.lib_lab
    check(lab.isVisible() and lab.visibleRegion().boundingRect().width() >= 60
          and "My Astro Photos" in lab.toolTip(), f"{size[0]}x{size[1]}: the library is named in the toolbar")
check("Photo library:" in w.lib_lab.toolTip() and "Tools:" in w.lib_lab.toolTip(),
      "its tooltip gives the whole library and tools paths")
# a longer library chosen on a shown window: the label grows without a resize (#1261)
from PySide6.QtWidgets import QLabel  # noqa: E402
w.resize(1400, 896)
settle()
saved_library = w.library
w.library = ""
w._show_library()
settle()
w.library = str(Path(saved_library).parent / "A much longer photo library name" / "Deep sky" / "My Astro Photos")
w._show_library()
settle()
shown = QLabel.text(w.lib_lab)
check(shown == w.lib_lab.text(), f"a longer library is named whole without resizing the window ({shown!r})")
w.library = saved_library
w._show_library()
settle()

# ---------------------------------------------------------------- Run now in view (#472)
w.tabs.setCurrentWidget(w.run_panel)
for size in [(720, 460), (1350, 896)]:
    w.resize(*size)
    settle()
    for b in (w.run_panel.run_btn, w.run_panel.queue_btn):
        r = b.visibleRegion().boundingRect()
        check(b.isVisible() and r.width() == b.width() and r.height() == b.height(),
              f"{size[0]}x{size[1]}: {b.text()} is fully in view without scrolling")
check(w.run_panel.action_bar.parentWidget() is not None
      and not w.run_panel.form_box.isAncestorOf(w.run_panel.run_btn), "the buttons are outside the scrolling form")
w.resize(1350, 896)
settle()

# ---------------------------------------------------------------- the library picker (#473)
from astrogui.ui.dialogs import AppSettingsDialog, pictures_dir  # noqa: E402
pd = pictures_dir()
check(Path(pd).is_dir() and Path(pd).resolve() != tools_dir.parent.resolve(),
      f"the library picker starts in Pictures or the home folder, not the AstroProc folder ({pd})")

# ---------------------------------------------------------------- Advanced settings (#481)
from astrogui.core.paths import default_tools_dir  # noqa: E402
dlg = AppSettingsDialog(str(lib), str(default_tools_dir()), ["fakeproc"], {}, w)
dlg.show()
settle()
check(dlg.advanced.isHidden() and not dlg.adv_btn.isChecked(), "settings: the tools folder and Python per tool are folded away")
dlg.adv_btn.click()
settle()
check(not dlg.advanced.isHidden(), "Advanced opens them")
dlg.close()
for over, tdir, what in [({"fakeproc": "/usr/bin/python3"}, default_tools_dir(), "a Python set for a tool"),
                         ({}, tools_dir, "the tools in another folder")]:
    dlg = AppSettingsDialog(str(lib), str(tdir), ["fakeproc"], over, w)
    dlg.show()
    settle()
    check(not dlg.advanced.isHidden(), f"with {what}, Advanced starts open")
    dlg.close()

# ---------------------------------------------------------------- the Results tab and the library (#460)
w.tabs.setCurrentWidget(w.results_panel)
rp = w.results_panel
rp.set_root(lib / "_processed")
rp.show_folder(run_dir)
check(wait(lambda: rp.images.count() > 0, 20), "a run's pictures are on show")
rp.set_root(other / "_processed")
settle()
check(rp.images.count() == 0 and rp.files.count() == 0 and rp.folder is None,
      "another library: nothing of the old one's run stays on show")
rp.refresh()
settle()
check(rp.images.count() == 0, "Refresh keeps it empty while the new library has no results")
rp.set_root(lib / "_processed")
settle()

# ---------------------------------------------------------------- the run pane on other tabs (#477)
slow = jobs.Job(tool="fakeproc", root=str(lib), env={"FAKEPROC_SLOW": "stack=30"})
w.queue.add(slow, start=True)
check(wait(lambda: getattr(w.queue.current, "proc", None) is not None, 30), "a slow run is going")
w.tabs.setCurrentWidget(w.run_panel)
settle()
w.progress.log_toggle.setChecked(True)      # with the full log open (#842); folded, the pane is small on every tab
settle()
on_run = w._right.sizes()[1]
w.tabs.setCurrentWidget(w.results_panel)
settle()
on_results = w._right.sizes()[1]
check(on_results < on_run and w._peeking, f"on Results the run pane shows only its top ({on_results} px, {on_run} on Run)")
w.tabs.setCurrentWidget(w.run_panel)
settle()
check(w._right.sizes()[1] >= on_run - 2 and not w._peeking, "back on Run it has its room again")
ended = []           # the runs whose end the window has dealt with, a moment after running_job clears (#881)
w.queue.job_finished.connect(ended.append)
w.queue.cancel_current()
check(wait(lambda: bool(ended), 30) and w.queue.running_job is None, "the run is cancelled")

# ---------------------------------------------------------------- Cancel while paused for review (#474)
paused = jobs.Job(tool="fakeproc", root=str(lib), status=jobs.STATUS_PAUSED, resume_from="stack")
w.queue.jobs.append(paused)
check(w.queue.end_paused(paused) and paused.status == jobs.STATUS_CANCELLED and paused.resume_from is None,
      "a paused run can be ended: it is cancelled and no longer waits to go on")
check(not w.queue.end_paused(paused), "a run that isn't paused is left as it is")

# ---------------------------------------------------------------- the focus outline (#478)
w.activateWindow()
w.tabs.setCurrentWidget(w.run_panel)
settle()
target = w.run_panel.run_btn
target.setFocus(Qt.FocusReason.TabFocusReason)
settle()
ring = watcher.ring
check(ring.isVisible() and ring.target is target, "Tab to a control: the outline shows around it")
check(ring.geometry().contains(target.mapTo(w, target.rect().center())), "the outline is where the control is")
w.run_panel.queue_btn.setFocus(Qt.FocusReason.MouseFocusReason)
settle()
check(not ring.isVisible(), "a click: no outline")
check(common.FOCUS_RING == common.PERIWINKLE, "the outline uses the theme's focus colour")

# ---------------------------------------------------------------- the Settings filter's count (#486)
w.tabs.setCurrentWidget(w.settings_panel)
settle()
w.settings_panel.filter.setText("zzz-no-such-setting")
settle()
check(w.settings_panel.shown_lab.text().startswith("0 of "), f"a filter says how many are shown ({w.settings_panel.shown_lab.text()!r})")
w.settings_panel.filter.setText("")
settle()
check(w.settings_panel.shown_lab.text() == "", "no filter: no count")
# ---------------------------------------------------------------- links to the Help tab (#479, #482)
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QLabel, QPushButton  # noqa: E402

from astrogui.ui.dialogs import LIBRARY_DOC, ask_for_library  # noqa: E402
from astrogui.ui.site_panel import SITE_DOC  # noqa: E402


def press_later(text):
    """Press the button with this text in the dialog that opens next."""
    def go():
        for b in (QApplication.activeModalWidget() or w).findChildren(QPushButton):
            if b.text() == text:
                b.click()
                return
        QTimer.singleShot(50, go)
    QTimer.singleShot(50, go)


asked = []
press_later("How to arrange it…")
got = ask_for_library(w, str(base), asked.append)
check(got == "" and asked == [LIBRARY_DOC], "the library question's How to arrange it… opens Library folders")

dlg = AppSettingsDialog(str(lib), str(tools_dir), ["fakeproc"], {}, w)
wanted = []
dlg.help_requested.connect(wanted.append)
dlg.show()
settle()
link = next(lab for lab in dlg.findChildren(QLabel) if f"help:{LIBRARY_DOC}" in lab.text())
link.linkActivated.emit(f"help:{LIBRARY_DOC}")
settle()
check(wanted == [LIBRARY_DOC] and not dlg.isVisible(), "AstroProc settings links Library folders, and closes for it")

w.tabs.setCurrentWidget(w.site_panel)
settle()
w.help_panel.set_tools(HERE.parent.parent, {})            # the real guides
site_link = next(lab for lab in w.site_panel.findChildren(QLabel) if "help:" in lab.text())
check("North and east are positive" in site_link.text(), "the Site tab gives the sign convention")
site_link.linkActivated.emit(f"help:{SITE_DOC}")
settle()
bar = w.help_panel.browser.verticalScrollBar()
check(w.help_window is not None and w.help_window.isVisible() and bar.value() > 0,
      f"and links the guide's section on the site, scrolled to its heading ({bar.value()})")
check(helpdocs.heading_text("# A\n```\n# not a heading\n```\n## 3. Describe your gear and your site\n",
                            "3-describe-your-gear-and-your-site") == "3. Describe your gear and your site",
      "a heading link is found by the heading's words (code blocks left out)")
w.close()

# ---------------------------------------------------------------- a citation goes to its reference (#465)
md = "Some text [1](#ref-one).\n\n## References\n\n1. <a id=\"ref-one\"></a>Smith, J. A fine paper.\n"
check(helpdocs.anchor_text(md, "ref-one").startswith("Smith, J."), "the words after an HTML anchor are found")
check(helpdocs.anchor_text(md, "ref-none") in (None, ""), "an anchor that isn't there gives nothing")

from astrogui.ui.help_panel import HelpPanel  # noqa: E402
real_tools = HERE.parent.parent
guide = real_tools / "docs" / "USER-GUIDE.md"
anchors = [a for a in helpdocs.re.findall(r'<a id="(ref-[^"]+)"></a>', guide.read_text(encoding="utf-8"))]
hp = HelpPanel()
hp.resize(900, 600)
hp.show()
hp.set_tools(real_tools, {})
check(hp.show_rel("docs/USER-GUIDE.md"), "the user guide opens")
settle()
bar = hp.browser.verticalScrollBar()
bar.setValue(0)
if anchors:
    check(not hp.back_btn.isEnabled(), "a page just opened: Back is greyed")
    bar.setValue(bar.maximum() // 3)                     # reading somewhere in the text
    settle()
    reading = bar.value()
    hp.follow("#" + anchors[-1])
    settle()
    check(bar.value() > 0 and bar.value() != reading, f"a citation link scrolls to its reference ({anchors[-1]})")
    check(hp.back_btn.isEnabled(), "after a citation jump, Back can be pressed (#1273)")
    hp.back_btn.click()
    settle()
    check(bar.value() == reading,
          f"Back returns to the sentence that was being read ({bar.value()} against {reading})")
    check(not hp.back_btn.isEnabled(), "and then, with no page before, Back is greyed again")
else:
    print("SKIP: the user guide has no references to follow")
names = [hp.list.item(i).text() for i in range(hp.list.count())] if hasattr(hp, "list") else []
if names:
    dev = [i for i, t in enumerate(names) if "For developers" in t]
    check(dev and all("CONTRIBUTING" not in t for t in names[:dev[0]]), "the developer documents come last, under their own heading")
hp.close()

shutil.rmtree(base, ignore_errors=True)
print()
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
