#!/usr/bin/env python3
"""The frame browser: step through a night's lights, accept or reject one by hand, kept in manifest.csv (#202).

    python tests/frames_check.py

A run folder as the frame tools write it (manifest.csv and contact_sheets with tiles.json). The Qt-free part
(astrogui.core.framebrowser): the lights in the order they were taken, their grades and reasons, and writing a
class into manifest.csv without touching anything else; then astrocore's own readers (inventory.load_overrides,
which a new run of the night keeps, and the rule the calibrate and stack stages use) to show a re-run honours it.
With real Qt (offscreen): the dialog, its keys and buttons, the Frames… button in Results and Check frames… on a
run paused for review. The Qt part prints SKIP when PySide6 isn't installed.
"""
import csv
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ["ASTROGUI_NO_OPEN"] = "1"

from astrogui.core import framebrowser as fb  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


processed = Path(tempfile.mkdtemp(prefix="frames_")) / "_processed"
run = processed / "M31" / "2026-01-15" / "2026-01-15_processed-20260116-0900_v1.8.0"
(run / "contact_sheets").mkdir(parents=True)
(run / "stacks").mkdir()
FIELDS = ["path", "camera", "timestamp", "exposure_s", "stars", "fwhm_px", "elong", "sky", "auto_class", "cls",
          "group", "quality", "score", "notes"]
FRAMES = [  # name, minute, cls, auto, quality, score, notes
    ("IMG_0003.CR2", 3, "light", "light", "ok", "0.9", ""),
    ("IMG_0000.CR2", 0, "light", "light", "ok", "0.6", ""),
    ("IMG_0001.CR2", 1, "reject", "reject", "soft (FWHM 5.1 vs 3.0 px); elongated stars (1.62: trailing/wind?)", "", ""),
    ("IMG_0002.CR2", 2, "reject", "light", "ok", "0.4", "class set by hand (auto: light)"),
    ("IMG_0004.CR2", 4, "light", "light", "ok", "0.8", ""),
]
OTHER = [("DARK_0001.CR2", "dark"), ("FLAT_0001.CR2", "flat")]


def path_of(name):
    return f"/library/M31/2026-01-15/{name}"


with open(run / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=FIELDS)
    w.writeheader()
    for name, minute, cls, auto, quality, score, notes in FRAMES:
        w.writerow({"path": path_of(name), "camera": "Canon EOS 6D", "timestamp": f"2026-01-15T22:{minute:02d}:00",
                    "exposure_s": "60", "stars": "40", "fwhm_px": "3.1", "elong": "1.1", "sky": "0.12",
                    "auto_class": auto, "cls": cls, "group": "300mm_ISO800_60s", "quality": quality, "score": score,
                    "notes": notes})
    for name, cls in OTHER:
        w.writerow({"path": path_of(name), "auto_class": cls, "cls": cls, "group": "", "quality": "ok"})
original = (run / "manifest.csv").read_bytes()
TW, TH = 60, 40
names = [f[0] for f in FRAMES]
(run / "contact_sheets" / "light.jpg").write_bytes(b"")      # drawn in the Qt part
(run / "contact_sheets" / "tiles.json").write_text(json.dumps({"version": 1, "sheets": {"light.jpg": [
    {"x": 4 + i * (TW + 4), "y": 4, "w": TW, "h": TH, "path": path_of(n), "name": n} for i, n in enumerate(names)]}}))

# ---------------------------------------------------------------- reading (Qt-free)
m = run / "manifest.csv"
check(fb.manifest_of(run) == m and fb.manifest_of(run / "stacks") == m, "the run's manifest, from the run or inside it")
check(fb.manifest_of(processed / "M31") is None, "a folder above the runs has none")
check(fb.has_frames(run) and not fb.has_frames(processed), "a frame tool's run has frames to browse")
frames = fb.load(m)
check([f.name for f in frames] == ["IMG_0000.CR2", "IMG_0001.CR2", "IMG_0002.CR2", "IMG_0003.CR2", "IMG_0004.CR2"],
      "the lights, in the order they were taken (darks and flats left out)")
f1, f2 = frames[1], frames[2]
check(not f1.accepted and f1.reasons == ["soft (FWHM 5.1 vs 3.0 px)", "elongated stars (1.62: trailing/wind?)"]
      and not f1.by_hand, "a rejected frame with its reasons")
check(f2.by_hand and not f2.accepted and "by hand" in f2.text() and "the tool accepted it" in f2.text(),
      "a frame rejected by hand says so")
check(frames[0].grade() == "0.60" and f1.grade() == "", "the grade, when it was graded")
check(frames[0].tile is not None and frames[0].tile[1:] == (68.0, 4.0, 60.0, 40.0), "each frame's thumbnail")
check(fb.counts(frames) == (3, 2, 1), "accepted, rejected and set by hand counted")
noheader = run.parent / "odd"
noheader.mkdir()
(noheader / "manifest.csv").write_text("a,b\n1,2\n")
check(not fb.has_frames(noheader), "a manifest.csv without the class columns isn't a frame tool's")

# ---------------------------------------------------------------- writing (Qt-free)
check(fb.set_classes(m, {path_of("IMG_0001.CR2"): "light"}) == 1, "accepting a rejected frame changes one row")
after = (run / "manifest.csv").read_bytes()
before_lines, after_lines = original.decode().splitlines(), after.decode().splitlines()
diff = [(a, b) for a, b in zip(before_lines, after_lines, strict=False) if a != b]
check(len(before_lines) == len(after_lines) and len(diff) == 1 and "IMG_0001" in diff[0][0],
      "only that frame's row changes; the columns, rows and their order stay")
check(diff and diff[0][1].split(",")[FIELDS.index("cls")] == "light"
      and diff[0][1].split(",")[FIELDS.index("auto_class")] == "reject", "...its cls, not what the tool measured")
check(original.count(b"\r\n") == after.count(b"\r\n"), "the line endings stay as they were")
check(not (run / "manifest.csv.tmp").exists(), "no temporary file is left")
check(fb.set_classes(m, {path_of("IMG_0001.CR2"): "light"}) == 0, "setting the same class again changes nothing")
check(fb.set_classes(m, {path_of("DARK_0001.CR2"): "reject"}) == 0, "a dark is never made a rejected light")
try:
    fb.set_classes(m, {path_of("IMG_0000.CR2"): "skip"})
    check(False, "a class other than light or reject is refused")
except ValueError:
    check(True, "a class other than light or reject is refused")
fb.set_classes(m, {path_of("IMG_0000.CR2"): "reject", path_of("IMG_0002.CR2"): "auto"})
by = {f.name: f for f in fb.load(m)}
check(not by["IMG_0000.CR2"].accepted and by["IMG_0000.CR2"].by_hand, "rejecting an accepted frame")
check(by["IMG_0002.CR2"].accepted and not by["IMG_0002.CR2"].by_hand, "Tool's choice puts back what the tool decided")

# ---------------------------------------------------------------- the tools honour it (astrocore's own readers)
# in deepskyproc's own Python where the tools are set up: AstroProc's has no scipy, which astrocore needs
READ = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from astrocore.calibrate import _group_lights
from astrocore.inventory import load_overrides
run = Path(sys.argv[2])
print(json.dumps([load_overrides(run / "manifest.csv"),
                  sorted({Path(p).name for p in _group_lights(run, "300mm_ISO800_60s")})]))
"""
sys.path.insert(0, str(HERE.parent.parent / "sample_data"))
from run_samples import python_for  # noqa: E402

got = subprocess.run([python_for("deepskyproc"), "-c", READ, str(HERE.parent.parent / "astrocore"), str(run)],
                     capture_output=True, text=True, encoding="utf-8")
if "ModuleNotFoundError" in got.stderr:
    print(f"SKIP: astrocore can't be imported here ({got.stderr.strip().splitlines()[-1]}): the re-run part isn't checked")
elif got.returncode:
    check(False, f"astrocore reads the manifest ({got.stderr.strip()[-400:]})")
else:
    over, used = json.loads(got.stdout.strip().splitlines()[-1])
    check(over == {path_of("IMG_0000.CR2"): "reject", path_of("IMG_0001.CR2"): "light"},
          f"a new run of the night keeps the classes set here, and only those ({over})")
    check(used == ["IMG_0001.CR2", "IMG_0002.CR2", "IMG_0003.CR2", "IMG_0004.CR2"],
          f"the calibrate and stack stages use the accepted frames: {used}")

# ---------------------------------------------------------------- the dialog (real Qt)
try:
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed")
    print()
    print("FAILED: " + "; ".join(fails) if fails else "All frame browser checks passed.")
    sys.exit(1 if fails else 0)

app = QApplication.instance() or QApplication(sys.argv)
sheet = QImage(4 + len(names) * (TW + 4), TH + 8, QImage.Format.Format_RGB32)
sheet.fill(QColor("black"))
for i in range(len(names)):                       # each thumbnail its own grey, to tell them apart
    for y in range(4, 4 + TH):
        for x in range(4 + i * (TW + 4), 4 + i * (TW + 4) + TW):
            sheet.setPixelColor(x, y, QColor(40 * (i + 1), 40 * (i + 1), 40 * (i + 1)))
sheet.save(str(run / "contact_sheets" / "light.jpg"), "JPG", 100)

from astrogui.ui.frames_dialog import FramesDialog  # noqa: E402

dlg = FramesDialog(m)
dlg.show()
app.processEvents()
changed = []
dlg.changed.connect(changed.append)
check(dlg.table.rowCount() == 5 and dlg.current().name == "IMG_0000.CR2", "the dialog opens on the first frame")
check("5 frames</b>: 4 accepted, 1 rejected, 2 set by hand" in dlg.head.text(), f"its counts: {dlg.head.text()}")


def grey():
    img = dlg.picture.pixmap().toImage()
    return QColor(img.pixel(img.width() // 2, img.height() // 2)).red()


# the sheet holds the thumbnails in the manifest's order: IMG_0003, IMG_0000, IMG_0001, ... (greys 40, 80, 120, ...)
check(dlg.picture.pixmap() is not None and abs(grey() - 80) < 12, "the frame's own thumbnail, from the contact sheet")


dlg.step(1)
check(dlg.current().name == "IMG_0001.CR2" and abs(grey() - 120) < 12, "Next shows the next frame in the same place")
check(dlg.picture.width() == 480 and dlg.picture.height() == 424, "the picture keeps its size from frame to frame (blink)")
check("accepted by hand" in dlg.details.text() and not dlg.accept_btn.isEnabled() and dlg.reject_btn.isEnabled()
      and dlg.auto_btn.isEnabled(), "a frame accepted by hand: Reject and Tool's choice offered")
check(dlg.set_current("auto") and changed, "Tool's choice is saved at once")
check(not dlg.current().accepted and dlg.current().name == "IMG_0001.CR2", "...and the browser stays on the frame")
dlg.step(1)
check(dlg.current().name == "IMG_0002.CR2" and dlg.current().accepted, "the next one")
dlg.reject_btn.click()
app.processEvents()
check({f.name: f.cls for f in fb.load(m)}["IMG_0002.CR2"] == "reject", "Reject writes the frame's class to the file")
dlg.only_rejected.setChecked(True)
app.processEvents()
check([f.name for f in dlg._shown] == ["IMG_0000.CR2", "IMG_0001.CR2", "IMG_0002.CR2"],
      "only the rejected frames and those set by hand, when asked")
check(dlg.current().name == "IMG_0002.CR2", "...staying on the frame shown")
dlg.only_rejected.setChecked(False)
app.processEvents()
dlg.table.setCurrentCell(0, 1)
dlg.accept_btn.click()
app.processEvents()
check({f.name: f.cls for f in fb.load(m)}["IMG_0000.CR2"] == "light", "Accept puts a frame back in the stack")
dlg.close()

# a run with no contact sheets: the frames, with no picture
(run / "contact_sheets" / "tiles.json").unlink()
dlg2 = FramesDialog(m)
check(dlg2.table.rowCount() == 5 and "No thumbnail" in dlg2.picture.text(), "with no contact sheets, the frames alone")
dlg2.close()

# ---------------------------------------------------------------- where it opens (real Qt)
from astrogui.core import jobs  # noqa: E402
from astrogui.ui.progress_panel import ProgressPanel  # noqa: E402
from astrogui.ui.results_panel import ResultsPanel  # noqa: E402

rp = ResultsPanel()
rp.set_root(processed)
rp.show_folder(run)
app.processEvents()
check(rp.run_row.offers(rp.frames_btn), "Results shows Frames… for a frame tool's run")
d = rp.open_frames()
check(d is not None and d.manifest == m, "...which opens the run's frames")
d and d.close()
rp.show_folder(run / "stacks")
check(rp.run_row.offers(rp.frames_btn), "...also from a folder inside the run")
other = processed / "Jupiter" / "2026-01-15_processed-20260116-0900_v1.6.0"
other.mkdir(parents=True)
(other / "a.jpg").write_bytes(b"")
rp.show_folder(other)
check(not rp.run_row.offers(rp.frames_btn) and rp.open_frames() is None, "a run with no frames has none")

pp = ProgressPanel()
job = jobs.Job(tool="deepskyproc", root=str(processed.parent), status="paused", resume_from="calibrate",
               review_message="check each night's contact_sheets and manifest.csv")
job.sessions = {"M31 2026-01-15": str(run), "M31 2026-01-16": str(other)}
pp.show_job(job, None, ["inventory", "calibrate", "stack"])
pp.show()
app.processEvents()
check(not pp.review_frames.isHidden(), "a run paused for review offers Check frames…")
asked = []
pp.frames_requested.connect(asked.append)
pp.review_frames.click()
check(asked == [[str(run)]], "...for the nights that have frames")
job2 = jobs.Job(tool="planetproc", status="paused", resume_from="stack", review_message="check")
job2.sessions = {"Jupiter": str(other)}
pp.show_job(job2, None, ["stack"])
app.processEvents()
check(pp.review_frames.isHidden(), "a paused run with no frames doesn't")

print()
print("FAILED: " + "; ".join(fails) if fails else "All frame browser checks passed.")
sys.exit(1 if fails else 0)
