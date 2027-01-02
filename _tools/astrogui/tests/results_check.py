"""Outputs easy to find: the latest runs, what a run produced, the Results link.

    python tests/results_check.py

The first half is Qt-free (core/runs.py, core/resultslink.py). The second half needs real Qt (offscreen)
and is skipped, with the first half's result, when PySide6 isn't installed.
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from astrogui.core import resultslink, runs  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


def touch(p: Path, data: bytes = b"x") -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


tmp = Path(tempfile.mkdtemp(prefix="resultscheck_"))
proc = tmp / "lib" / "_processed"
run_a = proc / "Jupiter" / "2021-06-29" / "cap1_processed-20261112-2130_v0.4.0"
run_b = proc / "Solar Eclipse" / "2024-04-08_processed-20261123-0905_v0.19.1"
run_c = proc / "Solar Eclipse" / "2024-04-08_processed-20261123-0905-2_v0.19.1"      # same-minute collision
run_d = proc / "M42 - Great Orion Nebula" / "combined_processed-20261101-2200_v0.16.0" / "optics1"
old = proc / "Solar Eclipse" / "2024-04-08"                                           # before runs were stamped
touch(run_a / "final.jpg", b"j" * 2048)
touch(run_a / "finished" / "best.png")
touch(run_a / "finished" / "best2.png")
touch(run_a / "report.json", b"{}")
touch(run_a / "catalog.csv")
touch(run_b / "corona.jpg")
touch(run_b / "phases" / "p1.jpg")
touch(run_b / "timelapse.mp4", b"m" * 4096)
touch(run_c / "corona.jpg")
touch(run_d.parent / "finished" / "m42.jpg")
touch(run_d / "stack.fits", b"f" * 100)
touch(old / "old.jpg")

# ---------------------------------------------------------------- finding runs
found = runs.find_runs(proc)
names = [r.path.name for r in found]
check(len(found) == 4, f"four stamped runs are found, the plain-named folder is not ({names})")
check(names[0].endswith("0905-2_v0.19.1"), "the newest run is first, a same-minute collision counts as later")
check(found[-1].obj == "M42 - Great Orion Nebula" and found[-1].base == "combined",
      "a combined run is named after its object")
check(runs.find_runs(proc, limit=2) == found[:2], "the limit keeps the newest")
check(runs.find_runs(tmp / "nope") == [], "a missing _processed gives no runs")
check(found[0].label.startswith("Solar Eclipse") and "2026-11-23 09:05" in found[0].label and "v0.19.1" in found[0].label,
      f"the label says object, time and version ({found[0].label})")
check(not any(r.path.parent == run_a for r in found), "a run's own subfolders are not runs")

# ---------------------------------------------------------------- run_of
check(runs.run_of(run_a / "finished", proc).path == run_a, "a run's finished folder shows its run")
check(runs.run_of(old, proc) is None, "an old plain-named folder is not a run")
check(runs.run_of(proc, proc) is None, "the _processed root is not a run")

# ---------------------------------------------------------------- the sample library's mark (#1282)
sample = tmp / "synthetic-sample"
sample_run = sample / "_processed" / "Jupiter" / "2026-01-10" / "x_processed-20260110-1200_v1.0.0"
(sample_run / "finished").mkdir(parents=True)
(sample / ".sample.json").write_text('{"recipe": 7, "parts": ["jupiter"]}')
real_run = tmp / "photos" / "_processed" / "Jupiter" / "2026-01-10" / "x_processed-20260110-1200_v1.0.0"
real_run.mkdir(parents=True)
check(runs.is_sample(sample_run / "finished") and runs.is_sample(sample / "_processed") and runs.is_sample(sample),
      "a run on the sample library is known as one")
check(not runs.is_sample(real_run) and not runs.is_sample(real_run.parents[3]),
      "and a run with the same folder names in another library isn't")
marked, plain = (runs.summary_lines(runs.summarize(r, r.parents[2])) for r in (sample_run, real_run))
check(marked[0] == runs.SAMPLE_NOTE and marked[1:] == plain, f"its summary says it first ({marked[:1]})")

# ---------------------------------------------------------------- summary
s = runs.summarize(run_a, proc)
check(s.pictures == 3 and s.finished == 2, f"pictures 3, finished 2 ({s.pictures}, {s.finished})")
check(s.files == {"json": 1, "csv": 1}, f"other files counted by type ({s.files})")
check(s.size > 2048 and s.newest is not None and s.run and s.run.version == "0.4.0", "size, newest file and run")
lines = runs.summary_lines(s)
check("3 pictures, 2 of them finished" in lines[1] and "1 CSV" in lines[2] and lines[0].startswith("Run 2026-11-12 21:30"),
      f"the summary reads in plain lines ({lines})")
check(runs.summarize(run_b, proc).finished == 0 and runs.summarize(run_b, proc).files == {"mp4": 1},
      "a run with no finished folder has none finished")
fin = runs.summarize(run_a / "finished", proc)
check(fin.pictures == 2 and fin.finished == 2, "a finished folder opened on its own counts its pictures as finished")
check(runs.summarize(tmp / "none", proc).pictures == 0, "a missing folder summarizes to nothing")
check(runs.human_size(512) == "512 B" and runs.human_size(3 * 1024 * 1024) == "3.0 MB", "sizes read plainly")
check(s.stage_times == [] and not any(ln.startswith("Took") for ln in lines), "a run with no stage times shows none")
import json  # noqa: E402
(run_b / "stage_times.json").write_text(json.dumps({"tool": "planetproc", "session": "x", "total_seconds": 4.2,
                                                     "stages": [{"stage": "process", "seconds": 4.2}]}))
sb = runs.summarize(run_b, proc)
check(sb.stage_times == [("process", 4.2)] and runs.summary_lines(sb)[-1] == "Took process 4.2 s",
      f"one stage's time ({runs.summary_lines(sb)[-1]})")
(run_b / "stage_times.json").write_text(json.dumps({"stages": [
    {"stage": "inventory", "seconds": 12.34}, {"stage": "stack", "seconds": 185}, {"stage": "finish", "seconds": 3725}]}))
tl = runs.summary_lines(runs.summarize(run_b / "finished", proc))[-1]
check(tl == "Took 1 h 05 min: inventory 12.3 s, stack 3 min 05 s, finish 1 h 02 min",
      f"each stage's time and the total, also from a folder inside the run ({tl})")
(run_b / "stage_times.json").write_text("{not json")
check(runs.summarize(run_b, proc).stage_times == [], "an unreadable stage_times.json is left out")
(run_b / "stage_times.json").unlink()
# planetproc's sentence on the finest detail to trust (#1292)
(run_b / "report.json").write_text(json.dumps({"detail": {"known": True, "text": "Detail finer than about 0.9 arcseconds "
                                                          "(3.1 pixels) is not reliable here."}}), encoding="utf-8")
check(runs.summary_lines(runs.summarize(run_b, proc))[-1].startswith("Detail finer than about 0.9 arcseconds"),
      "the summary says which detail can be trusted")
(run_b / "report.json").write_text(json.dumps({"detail": None}), encoding="utf-8")
check(runs.summarize(run_b, proc).detail == "", "a report without it adds nothing")
(run_b / "report.json").unlink()
# a synthetic flat (#330) is named in the summary, approximate
(run_b / "calibration").mkdir()
(run_b / "calibration" / "calibration.json").write_text(json.dumps({"groups": {
    "lights_2": {"flat": "x.npy", "synthetic_flat": {"used": True}}, "lights_1": {"flat": None},
    "lights_3": {"flat": None, "synthetic_flat": {"used": False, "why": "almost no vignetting"}}}}))
sf = runs.summarize(run_b / "finished", proc)
check(sf.synthetic_flats == ["lights_2"] and runs.summary_lines(sf)[-1]
      == "Synthetic flat (approximate, fitted to the lights' sky): lights_2",
      f"the groups with a synthetic flat are named ({runs.summary_lines(sf)[-1]})")
(run_b / "calibration" / "calibration.json").write_text("{not json")
check(runs.summarize(run_b, proc).synthetic_flats == [], "an unreadable calibration.json names none")
(run_b / "calibration" / "calibration.json").unlink()
(run_b / "calibration").rmdir()

# ---------------------------------------------------------------- a note on a run (#219)
before = runs.summarize(run_a, proc)
check(runs.read_note(run_a) == "" and before.note == "", "a run has no note to begin with")
runs.write_note(run_a, "  Tried sigma 2.5; the rings are sharper.\nKeep this one.  ")
after = runs.summarize(run_a, proc)
check((run_a / runs.NOTE_FILE).read_text(encoding="utf-8") == "Tried sigma 2.5; the rings are sharper.\nKeep this one.\n"
      and after.note.startswith("Tried sigma") and runs.summarize(run_a / "finished", proc).note == after.note,
      "a note is kept in note.txt in the run's folder, and found from inside the run")
check(after.files == before.files and after.size == before.size and after.newest == before.newest,
      "the note isn't counted as something the run produced")
runs.write_note(run_a, "   ")
check(not (run_a / runs.NOTE_FILE).exists() and runs.read_note(run_a) == "", "an empty note removes the file")

# ---------------------------------------------------------------- a star on a run (#220)
check(not runs.is_starred(run_a) and runs.starred_runs(proc) == [], "no run is starred to begin with")
runs.set_starred(run_a, True)
runs.set_starred(run_a, True)                                # twice is still one star
starred = runs.summarize(run_a, proc)
check(runs.is_starred(run_a) and [r.path for r in runs.starred_runs(proc)] == [run_a]
      and (run_a / runs.STAR_FILE).read_text(encoding="utf-8").startswith("Starred in AstroProc"),
      "a star is kept in starred.txt in the run's folder, and the starred runs are listed")
check(starred.files == before.files and starred.size == before.size, "the star isn't counted as something the run produced")
check(len(runs.find_runs(proc, limit=None)) == len(found), "every run, with no limit")
runs.set_starred(run_a, False)
check(not (run_a / runs.STAR_FILE).exists() and runs.starred_runs(proc) == [], "taking the star off removes the file")

# ---------------------------------------------------------------- the Results link
top = tmp / "AstroProc"
(top / "_tools").mkdir(parents=True)
check(resultslink.top_folder(top / "_tools") == top, "the top folder is the one holding _tools")
check(resultslink.top_folder(tmp / "elsewhere" / "tools") is None, "a tools folder not named _tools gets no link")
if os.name != "nt":
    check(resultslink.ensure(top, tmp / "missing") is None and not (top / "Results").exists(),
          "no link until _processed exists")
    check(resultslink.ensure(top, proc) is None and (top / "Results").is_symlink()
          and (top / "Results").resolve() == proc.resolve(), "the link points at _processed")
    other = tmp / "lib2" / "_processed"
    other.mkdir(parents=True)
    check(resultslink.ensure(top, other) is None and (top / "Results").resolve() == other.resolve(),
          "a changed library moves the link")
    check(proc.is_dir() and (proc / "Jupiter").exists(), "moving the link leaves the old folder alone")
    (top / "Results").unlink()
    (top / "Results").mkdir()
    (top / "Results" / "mine.txt").write_text("keep")
    msg = resultslink.ensure(top, proc)
    check(msg and "real file or folder" in msg and (top / "Results" / "mine.txt").exists(),
          "a real folder called Results is never replaced")

# ---------------------------------------------------------------- the Results tab (real Qt)
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed (the Results tab part)")
else:
    from astrogui.ui.progress_panel import result_folder
    from astrogui.core.jobs import Job
    from astrogui.ui.results_panel import ResultsPanel
    app = QApplication.instance() or QApplication([])
    panel = ResultsPanel()
    panel.set_root(proc)
    check(panel.latest.count() == 4, f"Latest runs lists the runs ({panel.latest.count()})")
    check("Solar Eclipse" in panel.latest.item(0).text(), "the newest run is first in the list")
    panel.latest.itemClicked.emit(panel.latest.item(3))
    check(str(panel.folder) == str(runs.find_runs(proc)[3].path), "clicking a run shows its folder")
    copy_btn = next(b for b in panel.folder_btns if b.text() == "Copy path")
    copy_btn.click()
    check(app.clipboard().text() == str(runs.find_runs(proc)[3].path) and copy_btn.isEnabled(),
          f"Copy path puts the run folder's full path on the clipboard (#85) ({app.clipboard().text()!r})")
    panel.select_folder(str(run_a))
    txt = panel.sum_lab.text()
    check(not panel.sum_lab.isHidden() and "This run produced" in txt and "3 pictures, 2 of them finished" in txt,
          "the run summary is shown above the pictures")
    from PySide6.QtWidgets import QInputDialog
    check(not panel.run_row.isHidden() and panel.note_box.isHidden() and panel.note_btn.text() == "Add note…",
          "a run shows Add note… when it has none")
    QInputDialog.getMultiLineText = staticmethod(lambda *a, **k: ("Clouds after 23:00 & <rings> blurred.", True))
    check(panel.edit_note() and runs.read_note(run_a) == "Clouds after 23:00 & <rings> blurred.",
          "Add note… saves the note in the run's folder")
    check(panel.note_btn.text() == "Edit note…" and "Your note" in panel.note_lab.text()
          and "&lt;rings&gt;" in panel.note_lab.text(), "the note is shown above the pictures, as text")
    item = next(panel.latest.item(i) for i in range(panel.latest.count())
                if panel.latest.item(i).data(0x0100) == str(run_a))
    check("Your note: Clouds" in item.toolTip(), "and in the Latest runs list's tooltip")
    asked = []
    QInputDialog.getMultiLineText = staticmethod(lambda *a, **k: asked.append(a[3]) or ("", True))
    check(panel.edit_note() and asked == ["Clouds after 23:00 & <rings> blurred."] and runs.read_note(run_a) == ""
          and panel.note_btn.text() == "Add note…", "Edit note… starts from the note; emptied, the note goes")
    panel.select_folder(str(run_a))
    check(not panel.star_btn.isChecked() and panel.star_btn.text() == "Star run", "a run shows Star run (#220)")
    panel.star_btn.click()
    check(runs.is_starred(run_a) and panel.star_btn.isChecked() and panel.star_btn.text() == "Starred",
          "Star run stars it, in the run's folder")
    item = next(panel.latest.item(i) for i in range(panel.latest.count())
                if panel.latest.item(i).data(0x0100) == str(run_a))
    check("Starred" in item.toolTip() and (not item.icon().isNull() or item.text().startswith("★")),
          "the starred run is marked in Latest runs")
    check(all(panel.files.item(i).text() != runs.STAR_FILE for i in range(panel.files.count())),
          "starred.txt isn't listed among the run's files")
    # the files under the pictures can be opened, and it shows (#1755)
    fl = panel.file_list
    check(panel.files.count() == 2 and "(2)" in fl.head_lab.text() and "double-click" in fl.head_lab.text()
          and all(not panel.files.item(i).icon().isNull() for i in range(2)), f"the files' heading says how to open one: {fl.head_lab.text()!r}")
    check(not fl.open_btn.isEnabled() and "Choose a file" in fl.open_btn.toolTip(), "Open waits for a file to be chosen")
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    opened = []
    panel_open, panel.open_file = panel.open_file, lambda p, pictures=None: opened.append(p)
    panel.files.setCurrentRow(1)
    want = panel.files.item(1).data(0x0100)
    fl.open_btn.click()
    QTest.keyClick(panel.files, Qt.Key.Key_Return)
    panel.files.itemDoubleClicked.emit(panel.files.item(1))
    menu = fl.menu(panel.files.item(1))
    menu.actions()[0].trigger()
    check(opened == [want] * 4, f"Open, Enter, a double-click and the menu each open it once ({len(opened)})")
    check([a.text() for a in menu.actions()] == ["Open", "Show in folder", "Copy path"] and fl.menu(None) is None, "its menu has all three")
    menu.actions()[2].trigger()
    check(app.clipboard().text() == str(Path(want)), "Copy path copies the file's path")
    pic = panel.images.item(0).data(0x0100)
    panel.images.setCurrentRow(0)
    QTest.keyClick(panel.images, Qt.Key.Key_Enter)
    check(opened[-1] == pic, "Enter opens a picture too")
    panel.open_file = panel_open
    panel.starred_cb.setChecked(True)
    check(panel.latest.count() == 1 and panel.latest.item(0).data(0x0100) == str(run_a)
          and "Starred runs" in panel.latest_lab.text(), "Starred only lists the starred runs")
    panel.star_btn.click()
    check(not runs.is_starred(run_a) and panel.latest.count() == 0 and panel.star_btn.text() == "Star run",
          "taking the star off takes the run off the starred list")
    panel.starred_cb.setChecked(False)
    check(panel.latest.count() == 4 and "Latest runs" in panel.latest_lab.text(), "and Latest runs again")
    panel.select_folder(str(proc / "Jupiter"))
    check(panel.run_row.isHidden() and panel.note_box.isHidden() and not panel.edit_note(), "a folder that isn't a run has no note")
    check(not panel.set_star(True), "nor a star")
    empty = tmp / "lib" / "_processed" / "Empty"
    empty.mkdir()
    panel.select_folder(str(empty))
    check("Nothing produced" in panel.sum_lab.text(), "an empty folder says nothing was produced")
    panel.set_root(tmp / "gone" / "_processed")
    check(panel.latest.count() == 0 and panel.sum_lab.isHidden() and panel.note_box.isHidden() and panel.run_row.isHidden(),
          "no _processed: no list, no summary, no note")

    j = Job(tool="fakeproc", title="x")
    check(result_folder(None) is None and result_folder(j) is None, "a run that wrote nothing has no results folder")
    j.outputs = [str(run_b / "corona.jpg")]
    check(result_folder(j) == str(run_b), "a run's results folder comes from the files it wrote")
    j.sessions = {"s": str(run_a)}
    check(result_folder(j) == str(run_a), "a session folder wins")

# ---------------------------------------------------------------- compare two runs' settings (#199)
import json  # noqa: E402

from astrogui.core import settingsdiff  # noqa: E402

TOOLS = Path(__file__).resolve().parents[2]
proc2 = tmp / "lib2" / "_processed"
m42 = proc2 / "M42"
cmp_a = m42 / "combined_processed-20261201-2100_v1.4.0"
cmp_b = m42 / "combined_processed-20261205-2100_v1.5.0"
cmp_c = m42 / "2026-12-01_processed-20261201-2000_v1.4.0"          # a night's run: no settings recorded
look = {"stretch": "normal", "noise_reduction": "normal", "saturation": 1.25, "sky_level": None,
        "looks": ["natural", "hdr"]}
touch(cmp_a / "optics1" / "finished" / "report.json", json.dumps({"options": look}).encode())
touch(cmp_b / "optics1" / "finished" / "report.json",
      json.dumps({"options": {**look, "stretch": "gentle", "saturation": 1.25000, "looks": ["natural"]}}).encode())
touch(cmp_c / "stacks" / "report.json", json.dumps({"frames": []}).encode())
res = settingsdiff.compare(TOOLS, cmp_a, cmp_b)
keys = [d["key"] for d in res["differences"]]
check(keys == ["finish.looks", "finish.stretch"] and res["same"] == 3,
      f"two runs' differing settings, by name; equal numbers alike ({keys}, {res['same']} alike)")
st = next(d for d in res["differences"] if d["key"] == "finish.stretch")
lk = next(d for d in res["differences"] if d["key"] == "finish.looks")
check(st["a_text"] == "normal" and st["b_text"] == "gentle" and lk["a_text"] == "natural, hdr",
      "each value in words")
none = settingsdiff.compare(TOOLS, cmp_a, cmp_c)
check(none["b"] == [] and all(not d["in_b"] and d["b_text"] == "default (not recorded)"
                              for d in none["differences"]), "a run that recorded nothing: its side says so")
others = settingsdiff.other_runs(proc2, runs.parse_run(cmp_a, proc2))
check([r.path for r in others] == [cmp_b, cmp_c], "the other runs of the same target, newest first")

try:
    from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox
except ImportError:
    print("SKIP: PySide6 is not installed (Compare settings)")
else:
    from astrogui.ui.results_panel import ResultsPanel
    app = QApplication.instance() or QApplication([])
    panel = ResultsPanel()
    panel.tools_dir = TOOLS
    panel.set_root(proc2)
    panel.select_folder(str(cmp_a / "optics1" / "finished"))
    check(panel.run_row.offers(panel.compare_btn), "a run offers Compare…")
    QInputDialog.getItem = staticmethod(lambda *a, **k: (a[3][0], True))
    dlg = panel.compare_settings()
    check(dlg is not None and dlg.table.rowCount() == 2 and dlg.table.item(1, 0).text() == "finish.stretch"
          and dlg.table.item(1, 2).text() == "gentle" and "2 settings differ" in dlg.settings_head.text(),
          "Compare… lists the settings that differ from the run picked")
    dlg.close()
    from astrogui.ui.compare_dialog import CompareDialog
    open_before = {d for d in panel.findChildren(CompareDialog) if d.isVisible()}
    panel.compare_btn.click()                   # Qt tells a clicked button's method whether it is checked (#1753)
    pressed = [d for d in panel.findChildren(CompareDialog) if d.isVisible() and d not in open_before]
    check(len(pressed) == 1 and pressed[0].table.rowCount() == 2, "pressing Compare… opens the same comparison")
    for d in pressed:
        d.close()
    same = panel.compare_settings(cmp_a)
    check(same is not None and same.table.isHidden() and "same recorded settings" in same.settings_head.text(),
          "a run compared with itself: the same settings")
    same.close()
    told = []
    QMessageBox.information = staticmethod(lambda *a, **k: told.append(a[2]))
    lone = proc2 / "Jupiter" / "cap_processed-20261201-2000_v1.0.0"
    touch(lone / "final.png")
    panel.select_folder(str(lone))
    check(panel.compare_settings() is None and told and "no other run of Jupiter" in told[0],
          "a target with one run says there is nothing to compare with")

# ---------------------------------------------------------------- the tool's cover picture (#212)
proc3 = tmp / "lib3" / "_processed"
cov = proc3 / "Saturn" / "cap_processed-20261210-2200_v1.0.0"
for name in ("a_first.jpg", "final.jpg"):
    touch(cov / name)
touch(cov / "finished" / "z_last.png")
touch(cov / "cover.json", json.dumps({"tool": "planetproc", "picture": "finished/z_last.png"}).encode())
check(runs.cover_of(cov, proc3) == cov / "finished" / "z_last.png", "a run's cover is the picture its cover.json names")
check(runs.cover_of(cov / "finished", proc3) == cov / "finished" / "z_last.png",
      "a folder inside a run shows the run's cover")
bare = proc3 / "Saturn" / "cap2_processed-20261211-2200_v1.0.0"
touch(bare / "final.jpg")
check(runs.cover_of(bare, proc3) is None, "a run that named no cover has none")
for bad in ({"picture": "../../x.jpg"}, {"picture": "/etc/passwd"}, {"picture": "gone.jpg"}, ["x"]):
    touch(bare / "cover.json", json.dumps(bad).encode())
    check(runs.cover_of(bare, proc3) is None, f"no cover from {bad}")
(bare / "cover.json").unlink()

try:
    from PySide6.QtWidgets import QApplication  # noqa: F811
except ImportError:
    print("SKIP: PySide6 is not installed (cover picture)")
else:
    from astrogui.ui.results_panel import ResultsPanel  # noqa: F811
    app = QApplication.instance() or QApplication([])
    panel = ResultsPanel()
    panel.set_root(proc3)
    panel.select_folder(str(cov))
    first = panel.images.item(0)
    check(first is not None and first.text() == "z_last.png (cover)" and "cover" in first.toolTip(),
          f"the Results tab shows the cover first, marked ({first.text() if first else None})")
    check(sum(panel.images.item(i).text().endswith("(cover)") for i in range(panel.images.count())) == 1,
          "only the cover is marked")
    panel.select_folder(str(bare))
    check(not any(panel.images.item(i).text().endswith("(cover)") for i in range(panel.images.count())),
          "a run with no cover marks none")
    panel.shutdown()

# ---------------------------------------------------------------- the stage gallery (#239)
proc4 = tmp / "lib4" / "_processed"
srun = proc4 / "M31" / "2026-12-01_processed-20261201-2000_v1.0.0"
try:
    from PySide6.QtGui import QImage
except ImportError:
    QImage = None


def picture(p: Path, colour=0xFF336699) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    if QImage is None:
        return touch(p)
    img = QImage(64, 48, QImage.Format.Format_RGB32)
    img.fill(colour)
    img.save(str(p))
    return p


picture(srun / "stages" / "01_inventory.jpg")
picture(srun / "stages" / "03_stack.jpg", 0xFF993311)
touch(srun / "stages.json", json.dumps({"tool": "deepskyproc", "stages": [
    {"stage": "inventory", "text": "sorting and grading frames", "picture": "stages/01_inventory.jpg"},
    {"stage": "calibrate", "text": "building master calibration frames", "picture": None},
    {"stage": "stack", "text": "registering and stacking", "picture": "stages/03_stack.jpg"},
    {"stage": "finish", "text": "", "picture": "../../outside.jpg"},
    {"text": "no stage name"}]}).encode())
got = runs.stages_of(srun)
check([s.stage for s in got] == ["inventory", "calibrate", "stack", "finish"],
      f"a run's stages in the order they ran ({[s.stage for s in got]})")
check(got[0].caption == "1. inventory: sorting and grading frames" and got[3].caption == "4. finish",
      "each stage is numbered with its line")
check(got[1].picture is None and got[1].before == srun / "stages" / "01_inventory.jpg"
      and got[2].before == got[1].before and got[2].picture == srun / "stages" / "03_stack.jpg",
      "a stage's before is the last earlier stage's picture")
check(got[3].picture is None and got[3].before == got[2].picture, "a picture outside the run counts as none")
check(runs.stages_of(bare) == [], "a run with no stages.json has no stage gallery")
touch(bare / "stages.json", b"not json")
check(runs.stages_of(bare) == [], "an unreadable stages.json is no stage gallery")
(bare / "stages.json").unlink()

try:
    from PySide6.QtWidgets import QApplication  # noqa: F811
except ImportError:
    print("SKIP: PySide6 is not installed (stage gallery)")
else:
    from astrogui.ui.results_panel import ResultsPanel  # noqa: F811
    app = QApplication.instance() or QApplication([])
    panel = ResultsPanel()
    panel.set_root(proc4)
    panel.select_folder(str(srun))
    check(panel.run_row.offers(panel.stages_btn), "a run with a stage gallery has Stages…")
    dlg = panel.open_stages()
    check(dlg is not None and dlg.list.count() == 4 and dlg.list.item(0).text().startswith("1. inventory"),
          "Stages… lists the run's stages in order")
    check(dlg.list.currentRow() == 2 and dlg.after_lab.text() == "After: 03_stack.jpg"
          and dlg.before_lab.text() == "Before: 01_inventory.jpg" and "registering and stacking" in dlg.text.text(),
          "it opens on the last stage with a picture, before and after side by side")
    dlg.list.setCurrentRow(1)
    check(dlg.after_pic.text() == "This stage made no picture." and dlg.before_lab.text() == "Before: 01_inventory.jpg",
          "a stage with no picture says so and still shows what came before")
    dlg.list.setCurrentRow(0)
    check(dlg.before_pic.text() == "No picture before this stage.", "the first stage has nothing before it")
    viewer = dlg.open_after()
    check(viewer is not None and viewer.index == 0 and len(viewer.paths) == 2, "double-click opens the picture")
    viewer.close()
    dlg.close()
    lone4 = proc4 / "M31" / "2026-12-02_processed-20261202-2000_v1.0.0"
    touch(lone4 / "final.jpg")
    panel.select_folder(str(lone4))
    check(not panel.run_row.offers(panel.stages_btn) and panel.open_stages() is None, "a run with no stage gallery has no Stages…")
    panel.shutdown()

print()
print("FAILED: " + "; ".join(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
