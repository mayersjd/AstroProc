"""A run's files in their three groups (#1757), with real Qt (offscreen): the same for a run that has them in the folders finished,
linear and details and for one from before, whose records are found in both.

    python tests/outputs_check.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_NO_OPEN"] = "1"
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
sys.path[:0] = [str(HERE.parent), str(HERE)]

from astrogui.core import (adjusting, bundle, chartobjects, diagnosis, framebrowser, gallery, gearinfo, linear, outputs,  # noqa: E402
                           postexport, runs)

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


ONE = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de0000000c4944415408d763f8cfc000000301010018dd8db0"
                    "0000000049454e44ae426082")
FINISH = {"chart": {"objects": [{"name": "M 42", "x": 5, "y": 5}], "scale_arcsec_px": 2.0}, "crop": {"size": [10, 10]}, "look": "natural"}
RECORDS = {"session.json": {"tool": "deepskyproc"}, "cover.json": {"tool": "deepskyproc", "picture": "300mm/finished/natural.jpg"},
           "stage_times.json": {"tool": "deepskyproc", "stages": [{"stage": "finish", "seconds": 3.0}]},
           "stages.json": {"tool": "deepskyproc", "stages": [{"stage": "finish", "text": "", "picture": "300mm/finished/natural.jpg"}]},
           "gear.json": {"tool": "deepskyproc", "setup": "Short tube", "how": "camera locked"},
           "calibration/calibration.json": {"groups": {"g": {"synthetic_flat": {"used": True}}}}}
DIAGNOSIS = {"kind": "picture", "look": "natural", "findings": [{"level": "note", "message": "a gradient"}]}
MANIFEST = "path,cls,auto_class\nC:\\n\\a.fits,light,light\n"
# (the file in a run of now, the same in a run from before, what is in it)
FILES = [*((f"details/{n}" if n != "session.json" else n, n, r) for n, r in RECORDS.items()),
         ("details/manifest.csv", "manifest.csv", MANIFEST), ("stacks/details/focal_lengths.csv", "stacks/focal_lengths.csv", "frame\n"),
         ("details/contact_sheets/light.jpg", "contact_sheets/light.jpg", ONE),
         ("300mm/finished/natural.jpg", "300mm/finished/natural.jpg", ONE), ("300mm/finished/hdr.jpg", "300mm/finished/hdr.jpg", ONE),
         ("300mm/finished/natural.tif", "300mm/finished/natural.tif", b"x"),
         ("300mm/linear/combined.fits", "300mm/combined.fits", b"x"),
         ("300mm/linear/linear_prepared.fits", "300mm/finished/linear_prepared.fits", b"x"),
         ("300mm/details/preview.jpg", "300mm/preview.jpg", ONE), ("300mm/details/report.json", "300mm/report.json", {"stacks": []}),
         ("300mm/details/finish/report.json", "300mm/finished/report.json", FINISH),
         ("300mm/details/finish/adjust.npz", "300mm/finished/adjust.npz", b"x"),
         ("300mm/details/finish/background_model.jpg", "300mm/finished/background_model.jpg", ONE),
         ("300mm/details/finish/diagnosis.json", "300mm/finished/diagnosis.json", DIAGNOSIS),
         ("details/locate.json", "locate.json", {"frame_list": [{"exposure_s": 30.0}, {"exposure_s": 30.0}]})]
proc = Path(tempfile.mkdtemp(prefix="outputs_")) / "_processed"


def make(name: str, which: int) -> Path:
    run = proc / "M42" / name
    for f in FILES:
        p = run / f[which]
        p.parent.mkdir(parents=True, exist_ok=True)
        data = f[2]
        p.write_bytes(data if isinstance(data, bytes) else (data if isinstance(data, str) else json.dumps(data)).encode())
    return run


now, before = make("combined_processed-20270101-2200_v2.0.0", 0), make("combined_processed-20261201-2200_v1.9.0", 1)
TOOL = {"deepskyproc": SimpleNamespace(ok=True, info={"linear_files": [
    {"kind": "untouched", "of": "All nights", "files": ["*/linear/combined.fits"], "done": "", "left": ""},
    {"kind": "prepared", "of": "Ready", "files": ["*/linear/linear_prepared.fits"], "done": "", "left": ""}]})}
for run, what, at in ((now, "a run", 0), (before, "a run from before", 1)):
    files = [str(run / f[at]) for f in FILES]
    got = {g: {Path(p).name for p in ps} for g, ps in outputs.grouped(files, run, TOOLS).items()}
    check(list(got) == ["finished", "linear", "details"] and got["finished"] == {"natural.jpg", "hdr.jpg", "natural.tif"}
          and got["linear"] == {"combined.fits", "linear_prepared.fits"} and {"preview.jpg", "background_model.jpg", "report.json"} <= got["details"],
          f"{what} has its files in three groups ({got.get('finished')}, {got.get('linear')})")
    pic = run / "300mm" / "finished" / "natural.jpg"
    check(runs.cover_of(run, proc) == pic == runs.cover_of(run / "details", proc) == runs.cover_of(pic.parent, proc), f"{what}: its cover")
    check([s.picture for s in runs.stages_of(run)] == [pic] and runs.stage_times(run) == [("finish", 3.0)] and gallery.tool_of(run) == "deepskyproc",
          f"{what}: its stages and their times")
    check(runs.synthetic_flats(run) == ["g"], f"{what}: its synthetic flats")
    check(framebrowser.manifest_of(run / "300mm") == run / FILES[6][at] and framebrowser.has_frames(run), f"{what}: its frames")
    info = gearinfo.find(pic.parent, proc)
    check(info is not None and info.focal_csv == run / FILES[7][at] and "Short tube" in info.lines[0].text, f"{what}: its gear and focal lengths")
    check([d.picture for d in diagnosis.find(run)] == ["300mm, natural"], f"{what}: its picture check")
    found = chartobjects.load(pic, 10, 10)
    check(found is not None and found.items[0]["name"] == "M 42", f"{what}: the objects in its picture")
    check(adjusting.kept_folders(run) == [pic.parent], f"{what}: the pictures that can be changed")
    check([(p.of, p.where, p.files) for p in linear.pictures(run, TOOL)] == [
        ("All nights", "300mm", (run / FILES[12][at],)), ("Ready", "300mm", (run / FILES[13][at],))], f"{what}: its linear pictures")
    check([r.get("look") for r in postexport._reports(pic, run)] == ["natural", None], f"{what}: the reports behind a picture")
    check(postexport._frame_list(run) == {"frames": 2, "total_exposure_s": 60.0}, f"{what}: a comet's frames and exposure, for a post")
    seen: dict = {}
    bundle._walk(seen, run, 0, 0.0)
    check(len(seen) == 2, f"{what}: its reports for a bug report")

deep = proc / "Jupiter" / "2026-12-01" / "first" / "one_processed-20261201-2200_v2.0.0" / "derotated" / "details" / "report.json"
deep.parent.mkdir(parents=True)
deep.write_text("{}")
seen = {}
bundle._walk(seen, proc / "Jupiter", 0, 0.0)
check(list(seen.values()) == [deep], "a bug report finds a result's own report below its target's folder")
plan = [str(proc / "_plans" / n) for n in ("best_night.png", "map.png")]
check(outputs.grouped(plan, proc / "_plans", TOOLS) == {}, "a plan has no groups")
check(outputs.grouped([str(now / "300mm/finished/hdr.jpg")], now / "300mm/finished", TOOLS) == {}, "one group alone has nothing to tell apart")
check(outputs.grouped([str(before / "300mm/finished/natural.jpg")], before, None) == {}, "without the tools' layout an older run isn't sorted")
for name, want in (("finished/natural.jpg", "Natural look"), ("details/stages/03_stack.jpg", "After the stack stage"),
                   ("details/contact_sheets/totality_p2.jpg", "Contact sheet: totality"), ("finished/phases/phase_03_165817.jpg", "Phase 03"),
                   ("finished/contacts/C2_run01_0.001s_best.jpg", "Contact 2: the best frame"), ("linear/combined_float32.tif", "The stack"),
                   ("linear/comet_linear_float32.tif", "Ready to stretch (comet)"), ("finished/my own.jpg", "")):
    check(outputs.title(name) == want, f"{name} is “{want}” ({outputs.title(name)!r})")

try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed")
else:
    from astrogui.ui.frames_dialog import FramesDialog
    from astrogui.ui.results_panel import ResultsPanel
    app = QApplication.instance() or QApplication([])
    panel = ResultsPanel()
    panel.tools_dir = TOOLS
    panel.resize(1100, 800)
    panel.show()
    panel.set_root(proc)

    def tabs():
        return [panel.groups.tabText(i) for i in range(panel.groups.count())]

    def shown():
        return [panel.images.item(i).text() for i in range(panel.images.count())]

    def names():
        return {Path(panel.files.item(i).data(0x0100)).name for i in range(panel.files.count())}
    for run in (now, before):
        title = FramesDialog(framebrowser.manifest_of(run)).windowTitle()
        check(title == f"Frames of {run.name}", f"the frame browser names the run ({title})")
        panel.select_folder(str(run))
        check(tabs()[:2] == ["Finished (3)", "Linear (2)"] and tabs()[2].startswith("Details (") and tabs()[3].startswith("Everything (")
              and not panel.group_row.isHidden(), f"a tab for each group, and one for everything ({tabs()})")
        check(panel.group_shown() == "finished" and shown() == ["Natural look (cover)\nnatural.jpg\n300mm", "HDR look\nhdr.jpg\n300mm"]
              and names() == {"natural.tif"}, f"Finished shows the finished pictures, by what they are ({shown()})")
        panel.groups.setCurrentIndex(1)
        check(shown() == [] and names() == {"combined.fits", "linear_prepared.fits"}, f"Linear shows the stacks ({names()})")
        check("The stack" in panel.files.item(0).text(), "a file says what it is")
        panel.groups.setCurrentIndex(2)
        check("The sky gradient taken out\nbackground_model.jpg\n300mm" in shown() and "manifest.csv" in names() and "natural.tif" not in names(),
              f"Details shows the rest ({shown()})")
        panel.groups.setCurrentIndex(0)
    panel.groups.setCurrentIndex(1)
    panel.select_folder(str(now))
    check(panel.group_shown() == "linear", "the group you chose stays for the next run")
    panel.groups.setCurrentIndex(3)
    check(len(shown()) == 5 and panel.group_shown() == "", f"Everything shows them together ({len(shown())})")
    panel.groups.setCurrentIndex(0)
    panel.select_folder(str(proc / "M42"))
    check(any("run 2027-01-01 22:00" in t for t in shown()) and any("run 2026-12-01 22:00" in t for t in shown()),
          f"with several runs, each picture says which it is from ({shown()[0]!r})")
    panel.select_folder(str(now / "300mm" / "finished"))
    check(panel.group_row.isHidden() and len(shown()) == 2, "a folder of one group has no tabs")
    panel.shutdown()

print("\nALL CHECKS PASSED" if not fails else f"\n{len(fails)} CHECK(S) FAILED")
sys.exit(1 if fails else 0)
