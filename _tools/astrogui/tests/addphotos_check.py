#!/usr/bin/env python3
"""Add photos… (#479): the plan (which night, which folder, what is skipped or renamed), the copying (never
moving, never overwriting, nothing half-written), and the dialog in the window, with real Qt (offscreen).

    python tests/addphotos_check.py
"""
import datetime as dt
import ntpath
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")

from astrogui.core import addphotos as A  # noqa: E402
from astrogui.core import resultslink  # noqa: E402

fails = []
try:                    # the library path has letters a Windows console (cp1252) can't print
    sys.stdout.reconfigure(errors="replace")
except (AttributeError, ValueError):
    pass


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


def photo(path: Path, data: bytes, when: dt.datetime) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    t = when.timestamp()
    os.utime(path, (t, t))
    return path


base = Path(tempfile.mkdtemp(prefix="addphotos_"))
card = base / "card" / "DCIM" / "100CANON"
lib = base / "Ästro Ω library"                      # a non-ASCII library path, as on some Windows user folders
lib.mkdir()
(lib / "_processed").mkdir()
(lib / "Cameras").mkdir()
(lib / "NGC 7000").mkdir()

# ---------------------------------------------------------------- nights, noon to noon
check(A.night_of(dt.datetime(2026, 1, 16, 2, 30)) == dt.date(2026, 1, 15), "02:30 belongs to the evening before")
check(A.night_of(dt.datetime(2026, 1, 15, 21, 0)) == dt.date(2026, 1, 15), "21:00 belongs to its own date")
check(A.night_of(dt.datetime(2026, 1, 16, 12, 0)) == dt.date(2026, 1, 16), "noon starts the next night")

ev = dt.datetime(2026, 1, 15, 21, 0)
lights = [photo(card / "IMG_0001.CR2", b"a" * 1000, ev),
          photo(card / "IMG_0002.CR2", b"b" * 1000, ev + dt.timedelta(hours=5)),     # 02:00: the same night
          photo(card / "IMG_0003.CR2", b"c" * 1000, ev + dt.timedelta(days=1))]       # the next night
before = {p: (p.read_bytes(), p.stat().st_mtime) for p in lights}

# ---------------------------------------------------------------- targets
check(A.existing_targets(lib) == ["NGC 7000"], "existing targets: AstroProc's own folders and Cameras left out")
own = base / "AstroProc as the library"              # the clone is the library, so its Results link is at the top (#1209)
for d in ("_tools", "_processed", "M42"):
    (own / d).mkdir(parents=True)
check(resultslink.ensure(own, own / "_processed") is None and (own / "Results").is_dir(), "the Results link is made")
check(A.existing_targets(own) == ["M42"], f"AstroProc's Results link isn't a target ({A.existing_targets(own)})")
# the setup folders at the top of the AstroProc folder (#1275): not targets; a photo folder with one of their names is
for system, script in (("Windows", "setup.bat"), ("macOS", "setup.command"), ("Linux", "setup.sh")):
    (own / system).mkdir()
    (own / system / script).write_text("setup", encoding="utf-8")
(own / "Windows" / "uninstall.bat").write_text("uninstall", encoding="utf-8")
(own / "macOS" / ".DS_Store").write_text("", encoding="utf-8")
check(A.existing_targets(own) == ["M42"], f"the setup folders aren't targets ({A.existing_targets(own)})")
check(all(A.is_setup_folder(own / d) for d in ("Windows", "macOS", "Linux")), "the setup folders are known as such")
photos = base / "photos named like a system"
for d in ("linux", "Windows"):
    (photos / d).mkdir(parents=True)
(photos / "linux" / "IMG_0001.CR2").write_bytes(b"x")
(photos / "Windows" / "setup.bat").write_text("unpacked into a photo folder", encoding="utf-8")
(photos / "Windows" / "2026-01-15").mkdir()
check(A.existing_targets(photos) == ["linux", "Windows"],
      f"photo folders named like a setup folder stay targets ({A.existing_targets(photos)})")
for bad, word in (("", "Type"), ("M42: Orion", "can't hold"), ("CON", "Windows"), ("Orion.", "Windows"),
                  ("_processed", "AstroProc's own")):
    check(word in A.target_problem(bad), f"target {bad!r} refused ({A.target_problem(bad)})")
check(A.target_problem("M42 - Orion Nebula") == "", "a catalogue name is a fine folder name")

# ---------------------------------------------------------------- the plan
p = A.plan(lights, lib, "M42 - Orion Nebula", "lights")
dests = [c.dest.relative_to(lib).as_posix() for c in p.copies]
check(dests == ["M42 - Orion Nebula/2026-01-15/IMG_0001.CR2", "M42 - Orion Nebula/2026-01-15/IMG_0002.CR2",
                "M42 - Orion Nebula/2026-01-16/IMG_0003.CR2"], f"lights go into the target's night folders ({dests})")
check(p.nights == {dt.date(2026, 1, 15): 2, dt.date(2026, 1, 16): 1}, "two nights")
darks = [photo(card / "darks" / f"IMG_9{i}.CR2", bytes([i]) * 500, ev + dt.timedelta(hours=6)) for i in range(3)]
p = A.plan(darks, lib, "M42 - Orion Nebula", "darks", night=dt.date(2026, 1, 15))
check({c.dest.parent.relative_to(lib).as_posix() for c in p.copies} == {"M42 - Orion Nebula/2026-01-15/Darks"},
      "darks go in the night's Darks folder; one night for all when asked")
p = A.plan(darks[:1], lib, "Jupiter", "dark flats", night=dt.date(2026, 2, 1))
check(p.copies[0].dest.parent.name == "Dark Flats", "dark flats in Dark Flats")
try:
    A.plan(lights, lib, "M42", "sky")
    check(False, "an unknown kind is refused")
except ValueError:
    check(True, "an unknown kind is refused")

# ---------------------------------------------------------------- copying
p = A.plan(lights, lib, "M42 - Orion Nebula", "lights")
check(A.space_problem(p, lib) == "", "the copies fit")
seen = []
res = A.copy_plan(p, progress=lambda d, t, b: seen.append((d, t, b)))
check(res == {"copied": 3, "skipped": 0, "failed": [], "cancelled": False}, f"copied ({res})")
check(seen[-1] == (3, 3, 3000), "progress per file")
out = lib / "M42 - Orion Nebula" / "2026-01-15" / "IMG_0001.CR2"
check(out.read_bytes() == b"a" * 1000 and abs(out.stat().st_mtime - lights[0].stat().st_mtime) < 2,
      "a copy has the same bytes and keeps the file's time")
check(all((q.read_bytes(), q.stat().st_mtime) == before[q] for q in lights), "the originals are unchanged and still there")
check(not list(lib.rglob("*" + A.PART)), "nothing half-written left")

p = A.plan(lights, lib, "M42 - Orion Nebula", "lights")
check(all(c.skip for c in p.copies) and not p.to_copy and p.bytes == 0, "the same files again: all skipped")
other = photo(base / "card2" / "IMG_0001.CR2", b"z" * 1000, ev)
p = A.plan([other], lib, "M42 - Orion Nebula", "lights")
check(p.copies[0].dest.name == "IMG_0001 (2).CR2" and not p.copies[0].skip,
      "another file with a name already there gets a new name: nothing is overwritten")
twins = [photo(base / "a" / "IMG_7.CR2", b"1" * 10, ev), photo(base / "b" / "IMG_7.CR2", b"2" * 10, ev)]
p = A.plan(twins, lib, "NGC 7000", "lights")
check(sorted(c.dest.name for c in p.copies) == ["IMG_7 (2).CR2", "IMG_7.CR2"], "two new files with one name: both kept")

# Windows: names that differ only in case are one file
saved = A._key
A._key = lambda path: ntpath.normcase(str(path))
try:
    cased = [photo(base / "c" / "IMG_8.CR2", b"3" * 10, ev), photo(base / "d" / "img_8.cr2", b"4" * 10, ev)]
    p = A.plan(cased, lib, "NGC 7000", "lights")
    check(len({ntpath.normcase(str(c.dest)) for c in p.copies}) == 2,
          "on Windows, IMG_8.CR2 and img_8.cr2 don't land on the same file")
finally:
    A._key = saved

# stopping midway, and a full drive
p = A.plan(darks, lib, "M42 - Orion Nebula", "darks", night=dt.date(2026, 1, 15))
calls = iter([False, True, True])
res = A.copy_plan(p, cancelled=lambda: next(calls))
check(res["cancelled"] and res["copied"] == 1, f"Stop after the first file ({res})")
check(not list(lib.rglob("*" + A.PART)), "nothing half-written after a stop")
check(len(A.plan(darks, lib, "M42 - Orion Nebula", "darks", night=dt.date(2026, 1, 15)).to_copy) == 2,
      "copying again picks up where it stopped")
_du = A.shutil.disk_usage
A.shutil.disk_usage = lambda path: _du(path)._replace(free=100)
try:
    check("GB free" in A.space_problem(A.plan(lights[:1], lib, "Jupiter", "lights"), lib), "a full drive is said")
finally:
    A.shutil.disk_usage = _du

# ---------------------------------------------------------------- the dialog, in the window
try:
    from PySide6.QtWidgets import QApplication, QMessageBox
except ImportError:
    print("SKIP: PySide6 is not installed: the dialog isn't checked")
else:
    import realfonts
    app = QApplication.instance() or QApplication(sys.argv)
    realfonts.use_real_fonts(app)
    for n in ("information", "warning"):
        setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    from astrogui.ui.addphotos_dialog import AddPhotosDialog

    dlg = AddPhotosDialog(str(lib))
    dlg.show()
    app.processEvents()
    check(not dlg.copy_btn.isEnabled() and "files" in dlg.copy_btn.toolTip(), "Copy is greyed until files are chosen")
    check(dlg.target.findText("NGC 7000") >= 0, "the library's targets are offered")
    new = [photo(base / "card3" / f"M_{i}.fits", bytes([i]) * 200, ev) for i in range(4)]
    dlg.set_files(new)
    check(not dlg.copy_btn.isEnabled() and "target" in dlg.copy_btn.toolTip(), "then until the target is given")
    dlg.target.setCurrentText("M31: Andromeda")
    check(not dlg.copy_btn.isEnabled() and "can't hold" in dlg.copy_btn.toolTip(), "a bad name says why")
    dlg.target.setCurrentText("M31 Andromeda")
    dlg.kind.setCurrentIndex(dlg.kind.findData("flats"))
    shown = dlg.preview.text().replace("\u200b", "")
    check(dlg.copy_btn.isEnabled() and "M31 Andromeda/2026-01-15/Flats/" in shown and "4 files" in shown
          and "1 KB" in shown, f"the preview says where they go, and how much ({shown[:120]})")
    got = []
    dlg.added.connect(got.append)
    dlg._copy()
    app.processEvents()
    check(got == [str(lib / "M31 Andromeda")] and len(list((lib / "M31 Andromeda" / "2026-01-15" / "Flats").iterdir())) == 4,
          "Copy copies them and says which target folder they went to")

    from astrogui.ui.main_window import MainWindow
    import json
    (Path(os.environ["ASTROGUI_HOME"]) / "settings.json").write_text(
        json.dumps({"library": str(lib), "tour_seen": True, "tools_dir": str(base / "no tools")}), encoding="utf-8")
    w = MainWindow()
    w.show()
    app.processEvents()
    d = w.add_photos()
    app.processEvents()
    check(d is not None and d.isVisible() and d.library == lib, "Add photos… in the Run tab opens it on the library")
    d.added.emit(str(lib / "M31 Andromeda"))
    check(w.run_panel.root.text() == str(lib / "M31 Andromeda"), "afterwards the Run tab's folder is that target")
    d.reject()
    w.close()

print()
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
