"""The Results tab's gallery (#80): one tile per session with its cover, filters, and opening a tile.

    python tests/gallery_check.py

The first half is Qt-free (core/gallery.py: grouping re-runs, which tool, the cover's three layers, your choice
and the filters). The second half needs real Qt (offscreen) and is skipped when PySide6 isn't installed.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from astrogui.core import gallery  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


def touch(p: Path, data: bytes = b"x") -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


def picture(p: Path, size: int = 32) -> Path:
    """A real (tiny) PNG or JPEG, so the thumbnail loader can read it; `size` px wide."""
    try:
        from PySide6.QtGui import QColor, QImage
    except ImportError:
        return touch(p, b"p" * size)
    p.parent.mkdir(parents=True, exist_ok=True)
    img = QImage(size, size // 2 or 1, QImage.Format.Format_RGB32)
    img.fill(QColor(40, 80, 160))
    img.save(str(p))
    return p


tmp = Path(tempfile.mkdtemp(prefix="gallerycheck_"))
lib = tmp / "lib"
proc = lib / "_processed"
# Jupiter on one night, run twice: the newer run named its cover; the older one didn't
jup_old = proc / "Jupiter" / "2026-11-12" / "2026-11-12_processed-20261112-2130_v0.4.0"
jup_new = proc / "Jupiter" / "2026-11-12" / "2026-11-12_processed-20261113-0910_v0.4.1"
picture(jup_old / "finished" / "final.jpg")
picture(jup_new / "finished" / "final.jpg")
picture(jup_new / "keep" / "best.png")
(jup_new / "stage_times.json").write_text(json.dumps({"tool": "planetproc", "stages": []}))
(jup_new / "cover.json").write_text(json.dumps({"tool": "planetproc", "picture": "keep/best.png"}))
# M31, written before the tools named a cover: the rule picks deepskyproc's natural look
m31 = proc / "M31" / "2026-10-01" / "2026-10-01_processed-20261001-2300_v1.10.0"
picture(m31 / "finished" / "M31_optics" / "preview.jpg", 64)
picture(m31 / "finished" / "M31_optics" / "natural.jpg", 48)
picture(m31 / "contact_sheet.jpg", 200)
(m31 / "report.json").write_text(json.dumps({"tool": "deepskyproc"}))
# a capture of an unknown tool: the largest JPEG in finished, not the larger PNG beside it
odd = proc / "Comet X" / "capA_processed-20260901-0100_v0.1.0"
picture(odd / "finished" / "a.jpg", 20)
picture(odd / "finished" / "b.jpg", 80)
picture(odd / "big.png", 300)
# a planner run
plan = proc / "_plans" / "2026-12-01_processed-20261201-1800_v2.0.0"
picture(plan / "sky.png", 100)
picture(plan / "best_night.png", 30)
(plan / "stages.json").write_text(json.dumps({"tool": "astroplan", "stages": []}))
# a run with no pictures at all
bare = proc / "Mars" / "2026-08-02" / "2026-08-02_processed-20260802-0300_v1.0.0"
touch(bare / "log.txt")

# ---------------------------------------------------------------- sessions
ss = gallery.sessions(proc)
by = {s.obj: s for s in ss}
check(len(ss) == 5, f"one session per target and night, re-runs together ({[s.key for s in ss]})")
check([r.path for r in by["Jupiter"].runs] == [jup_new, jup_old], "a session's runs, newest first")
check(ss[0].obj == "_plans" or ss[0].when >= ss[-1].when, "the newest session first")
check(by["Jupiter"].tool == "planetproc" and by["M31"].tool == "deepskyproc" and by["Comet X"].tool == ""
      and by["_plans"].tool == "astroplan", "each session's tool, from what its runs recorded")
(lib / ".sample.json").write_text('{"recipe": 7, "parts": []}')
check(all(x.label.endswith("\nSynthetic sample") for x in gallery.sessions(proc)), "the sample library's tiles say that they are synthetic (#1282)")
(lib / ".sample.json").unlink()
check(by["Jupiter"].label == "Jupiter\n2026-11-12 · planets" and by["Comet X"].label == "Comet X\n2026-09-01",
      f"the caption: target, date and tool ({by['Jupiter'].label!r}, {by['Comet X'].label!r})")
check(gallery.session_of(ss, jup_old / "finished") is by["Jupiter"] and gallery.session_of(ss, proc) is None,
      "the session of a folder inside a run")

# ---------------------------------------------------------------- covers
check(gallery.cover(by["Jupiter"], proc) == jup_new / "keep" / "best.png", "the tool's own cover (cover.json)")
check(gallery.cover(by["M31"], proc).name == "natural.jpg", "no cover.json: deepskyproc's rule, the natural look")
check(gallery.cover(by["Comet X"], proc) == odd / "finished" / "b.jpg", "an unknown tool: the largest JPEG in finished")
check(gallery.cover(by["_plans"], proc).name == "best_night.png", "the planner: best_night.png")
check(gallery.cover(by["Mars"], proc) is None, "a run with no pictures has no cover")
covers = gallery.choose_cover({}, by["Jupiter"], jup_new / "finished" / "final.jpg", lib)
check(covers == {by["Jupiter"].key: "_processed/Jupiter/2026-11-12/2026-11-12_processed-20261113-0910_v0.4.1/finished/final.jpg"},
      f"your choice is kept relative to the library ({covers})")
check(gallery.cover(by["Jupiter"], proc, lib, covers) == jup_new / "finished" / "final.jpg", "your choice wins")
moved = tmp / "elsewhere" / "lib"
moved.parent.mkdir()
os.rename(lib, moved)
ss2 = gallery.sessions(moved / "_processed")
j2 = next(s for s in ss2 if s.obj == "Jupiter")
check(gallery.cover(j2, moved / "_processed", moved, covers).name == "final.jpg", "and survives a moved library")
os.rename(moved, lib)
check(gallery.reset_cover(covers, by["Jupiter"]) == {} and covers, "Reset to automatic forgets it")
try:
    gallery.choose_cover({}, by["Jupiter"], tmp / "outside.jpg", lib)
    check(False, "a picture outside the library can't be a cover")
except ValueError:
    check(True, "a picture outside the library can't be a cover")
(jup_new / "finished" / "final.jpg").rename(jup_new / "finished" / "gone.jpg")
check(gallery.cover(by["Jupiter"], proc, lib, covers) == jup_new / "keep" / "best.png",
      "a chosen picture that is gone falls back to the tool's")
(jup_new / "finished" / "gone.jpg").rename(jup_new / "finished" / "final.jpg")

# ---------------------------------------------------------------- filters
m = gallery.matches
check(m(by["M31"], "deepskyproc") and not m(by["M31"], "planetproc"), "by tool")
check(m(by["Jupiter"], target="jup") and not m(by["Jupiter"], target="saturn"), "by a part of the target's name")
check(m(by["M31"], date="2026-10") and m(by["M31"], date="2026") and not m(by["M31"], date="2026-11"),
      "by the start of the date")

# ---------------------------------------------------------------- the Results tab (real Qt)
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed (the gallery view part)")
else:
    import time

    from astrogui.ui.results_panel import ResultsPanel
    app = QApplication.instance() or QApplication([])

    class Settings(dict):
        def set(self, k, v):
            self[k] = v

        def save(self):
            self.saved = getattr(self, "saved", 0) + 1

    def wait(pred, timeout=10.0):
        t0 = time.time()
        while time.time() - t0 < timeout:
            app.processEvents()
            if pred():
                return True
            time.sleep(0.02)
        return False

    st = Settings()
    panel = ResultsPanel()
    panel.settings = st
    panel.restore_view()
    panel.set_root(proc)
    g = panel.gallery
    check(panel.view() == "Folders", "Folders is the view to begin with")
    panel.view_btns["Gallery"].click()
    check(panel.view() == "Gallery" and st.get("results_view") == "Gallery", "the Gallery switch, remembered")
    check(g.tiles.count() == 5 and g.tiles.iconSize().width() == 200, f"a tile per session, 200 px ({g.tiles.count()})")
    texts = [g.tiles.item(i).text() for i in range(g.tiles.count())]
    check("Jupiter\n2026-11-12 · planets" in texts, f"each tile says its target, date and tool ({texts})")
    check(wait(lambda: not g.tiles.item(texts.index("Jupiter\n2026-11-12 · planets")).icon().isNull()),
          "the cover picture shows on the tile")
    tools = [g.tool_box.itemText(i) for i in range(g.tool_box.count())]
    check(tools[0] == "Every tool" and "deep sky" in tools and "planets" in tools, f"the tool filter lists the tools ({tools})")
    g.tool_box.setCurrentIndex(tools.index("deep sky"))
    check(g.tiles.count() == 1 and g.tiles.item(0).text().startswith("M31"), "filtered by tool")
    g.tool_box.setCurrentIndex(0)
    g.target_edit.setText("zzz")
    check(g.tiles.count() == 0 and g.empty.isVisible() is not None, "nothing matches: the list says so")
    g.target_edit.setText("jupiter")
    check(g.tiles.count() == 1, "filtered by target")
    g.target_edit.setText("")
    g.date_edit.setText("2026-10")
    check(g.tiles.count() == 1 and g.tiles.item(0).text().startswith("M31"), "filtered by date")
    g.date_edit.setText("")
    jt = next(g.tiles.item(i) for i in range(g.tiles.count()) if g.tiles.item(i).text().startswith("Jupiter"))
    menu = g.menu_for(jt)
    acts = [a.text() for a in menu.actions()]
    check(len(acts) == 4 and acts[0].startswith("Open the newest run of 2026-11-13") and "2026-11-12 21:30" in acts[1]
      and acts[3] == "Compare with another run…",
          f"a tile's menu lists its runs, newest first ({acts})")
    g.tiles.itemActivated.emit(jt)
    check(panel.view() == "Folders" and panel.folder == jup_new, "opening a tile shows its newest run in Folders")
    menu.actions()[1].trigger()
    check(panel.folder == jup_old, "and an earlier run from its menu")
    panel.select_folder(jup_new)
    item = next(panel.images.item(i) for i in range(panel.images.count())
                if panel.images.item(i).data(0x0100).endswith("final.jpg"))
    pm = panel.picture_menu(item)
    acts = [a.text() for a in pm.actions() if a.text()]
    check(acts == ["Copy picture", "Copy path", "Show in folder", "Export for posting…", "Use as cover"],
          f"a picture's menu offers to copy it or its path (#221), and Use as cover ({acts})")
    from PySide6.QtWidgets import QApplication as _QA
    next(a for a in pm.actions() if a.text() == "Copy path").trigger()
    check(_QA.clipboard().text().endswith("final.jpg"), "Copy path puts the picture's path on the clipboard")
    next(a for a in pm.actions() if a.text() == "Use as cover").trigger()
    check(st.get(gallery.COVERS_KEY, {}).get(by["Jupiter"].key, "").endswith("finished/final.jpg"),
          "Use as cover keeps your choice in AstroProc's settings")
    jt = next(g.tiles.item(i) for i in range(g.tiles.count()) if g.tiles.item(i).text().startswith("Jupiter"))
    check(g.menu_for(jt).actions()[-1].text() == "Reset to automatic cover"
          and [a.text() for a in panel.picture_menu(item).actions()][-1] == "Reset to automatic cover",
          "Reset to automatic cover is offered once you chose")
    g.menu_for(jt).actions()[-1].trigger()
    check(by["Jupiter"].key not in st.get(gallery.COVERS_KEY, {}), "and forgets the choice")
    other = ResultsPanel()
    other.settings = st
    panel.set_view("Gallery")
    other.restore_view()
    check(other.view() == "Gallery", "the next start opens the view you used last")
    panel.set_root(tmp / "none" / "_processed")
    check(panel.gallery.tiles.count() == 0, "no _processed: no tiles")
    panel.shutdown()
    other.shutdown()

print()
print("ALL OK" if not fails else f"FAILED: {len(fails)}")
sys.exit(1 if fails else 0)
