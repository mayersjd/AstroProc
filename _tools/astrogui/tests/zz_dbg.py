"""How the window looks, against saved pictures (#1304), with real Qt (offscreen).

    python tests/screenshots_check.py              # compare with tests/screenshots/pictures
    python tests/screenshots_check.py --accept     # make the pictures again, after a change on purpose

Every tab, the settings dialog and the first-run tour are drawn at the smallest window, at a usual size and at 150 %
scaling, in the normal and the night colours. A picture that differs by more than the tolerance fails, and leaves three
in _test_logs/screenshots: NAME-before.png, NAME-after.png and NAME-difference.png (what changed, in white).

What is drawn is the same on every run: a made-up tool and planner that answer from tests/screenshots/planner.json, the
sample gear and sites, a library of flat pictures, fixed dates, versions and disk space, and the fonts in
tests/screenshots (the system's own are never used). Qt's drawing changes a little from one version to the next, so the
pictures are compared only on Linux and with the PySide6 version that made them (pictures/made_with.json); with another
the window is drawn, but not compared. When requirements.lock moves on to another version the check fails, so that the
pictures are made again and the comparison never stays off.
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHOTS = HERE / "screenshots"
SAVED = SHOTS / "pictures"
MADE = SAVED / "made_with.json"
LOGS = HERE.parents[1] / "_test_logs" / "screenshots"
HOME = Path("/tmp/astroproc-pictures")          # a fixed place, since the window shows the library's path
MOST = 5_000_000                                # bytes, for tests/screenshots: git keeps every version
SMALL, USUAL, LAPTOP = (720, 460), (1300, 860), (1280, 720)
SCALES = {"1": [("small", SMALL), ("usual", USUAL)], "1.5": [("150", LAPTOP)]}

# the tolerance: the mean of each BLOCK x BLOCK pixels may move by STEP of 255 (half of it in the night colours, which
# are dimmer), and FEW blocks by more: a tick taken out of a box is 4
BLOCK, STEP, FEW = 4, 10, 2

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


# ============================================================================ comparing
def rgb(path):
    """A picture as rows of (R, G, B)."""
    import numpy as np
    from PySide6.QtGui import QImage
    im = QImage(str(path)).convertToFormat(QImage.Format.Format_RGB888)
    a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())
    return a[:, :im.width() * 3].reshape(im.height(), im.width(), 3).astype(np.int16)


def few_colours(im, path, step=STEP) -> None:
    """Saves a picture with 256 colours, which takes half the room: its 64 most common ones, then each time the one
    furthest from those already taken, so that no colour ends up far from its own. One that needs more keeps them all."""
    import numpy as np
    from PySide6.QtGui import QImage, qRgb
    im = im.convertToFormat(QImage.Format.Format_RGB32)
    a = np.frombuffer(im.constBits(), np.uint32).reshape(im.height(), im.width()) & 0xFFFFFF
    seen, where, count = np.unique(a, return_inverse=True, return_counts=True)
    parts = np.stack([seen >> 16, seen >> 8 & 255, seen & 255], axis=-1).astype(np.int32)
    far = np.full(len(seen), 1 << 30, np.int32)         # each colour's distance to the nearest taken, and which it is
    near = np.zeros(len(seen), np.uint8)
    common = np.argsort(-count, kind="stable")[:64]
    taken = []
    for k in range(min(256, len(seen))):
        c = int(common[k]) if k < len(common) else int(far.argmax())
        taken.append(c)
        d = np.square(parts - parts[c]).sum(axis=1)
        near[d < far] = k
        far = np.minimum(far, d)
    out = np.ascontiguousarray(near[where].reshape(a.shape))
    q = QImage(out.data, im.width(), im.height(), im.width(), QImage.Format.Format_Indexed8)
    q.setColorTable([qRgb(*(int(x) for x in parts[c])) for c in taken])
    q.save(str(path), "PNG", 0)                         # 0: the smallest file
    if changed(rgb(path), np.ascontiguousarray(parts[where].reshape(*a.shape, 3)), step).any():
        im.save(str(path), "PNG", 0)


def changed(a, b, step=STEP):
    """The blocks that differ by more than the tolerance, as a small picture of True and False."""
    import numpy as np
    h, w = (n // BLOCK * BLOCK for n in a.shape[:2])
    d = (a[:h, :w] - b[:h, :w]).reshape(h // BLOCK, BLOCK, w // BLOCK, BLOCK, 3)
    return np.abs(d.mean(axis=(1, 3))).max(axis=2) > step


def differs(a, b, step=STEP) -> str:
    """What is different, in words; "" when the two look the same."""
    if a.shape != b.shape:
        return f"{b.shape[1]} x {b.shape[0]} pixels, was {a.shape[1]} x {a.shape[0]}"
    d = changed(a, b, step)
    if d.sum() <= FEW:
        return ""
    ys, xs = d.nonzero()
    return (f"{int(d.sum())} blocks of {BLOCK} x {BLOCK} pixels differ, from ({xs.min() * BLOCK}, {ys.min() * BLOCK}) "
            f"to ({(xs.max() + 1) * BLOCK}, {(ys.max() + 1) * BLOCK})")


def keep_difference(name, before, after, step) -> None:
    """The three pictures of a failure, in _test_logs, which CI keeps."""
    import numpy as np
    from PySide6.QtGui import QImage
    LOGS.mkdir(parents=True, exist_ok=True)
    if before.exists():
        shutil.copyfile(before, LOGS / f"{name}-before.png")
    shutil.copyfile(after, LOGS / f"{name}-after.png")
    if before.exists():
        a, b = rgb(before), rgb(after)
        if a.shape == b.shape:
            d = np.kron(changed(a, b, step), np.ones((BLOCK, BLOCK), bool))
            pic = (b // 4).astype(np.uint8)
            pic[:d.shape[0], :d.shape[1]][d] = 255
            pic = np.ascontiguousarray(pic)
            QImage(pic.data, pic.shape[1], pic.shape[0], 3 * pic.shape[1], QImage.Format.Format_RGB888).save(
                str(LOGS / f"{name}-difference.png"))


# ============================================================================ drawing: one process for each scale
FAKE_PLANNER = '''"""A planner that answers from planner.json."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if "info" in sys.argv:
    print(json.dumps({"tool": "astroplan", "version": "1.0.0", "title": "The planner", "category": "planning",
                      "stages": ["plan"], "review_points": [], "commands": ["info", "run", "sky", "serve"],
                      "settings": [{"key": "sky.limit", "default": 40, "type": "int"}],
                      "interactive": {"command": "serve", "protocol": "astroplan/1", "title": "Planner"}}))
    sys.exit(0)
if "serve" in sys.argv:
    answers = json.loads((HERE / "planner.json").read_text(encoding="utf-8"))
    print(json.dumps({"event": "ready", "protocol": "astroplan/1", "version": "1.0.0"}), flush=True)
    for line in sys.stdin:
        q = json.loads(line)
        if q["op"] == "quit":
            break
        a = {"id": q["id"], "op": q["op"], "messages": []}
        a.update({"ok": True, "result": answers[q["op"]]} if q["op"] in answers else {"ok": False, "error": "not in planner.json"})
        print(json.dumps(a), flush=True)
    sys.exit(0)
print("usage: astroplan [-h] {info,run,sky,serve} ...")
'''


def make_library(home: Path) -> tuple[Path, Path]:
    """The tools folder and the photo library: (tools_dir, library)."""
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QColor, QImage, QPainter
    suite = HERE.parent.parent
    lib = home / "Astrophotography"
    tools = lib / "_tools"
    tools.mkdir(parents=True)
    shutil.copytree(HERE / "fake_tools" / "fakeproc", tools / "fakeproc", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(suite / "astrocore", tools / "astrocore",
                    ignore=shutil.ignore_patterns(".venv", "__pycache__", "tests", "*.fits", "*.png"))
    (tools / "VERSION").write_text("1.0.0\n")
    shutil.copy2(suite / "sample_data" / "sample_gear.json", tools / "astro_gear.json")
    shutil.copy2(suite / "sample_data" / "sample_site.json", tools / "astro_site.json")

    def picture(p: Path, w: int, h: int, colour: str, disc: str) -> Path:
        im = QImage(w, h, QImage.Format.Format_RGB32)
        im.fill(QColor(colour))
        q = QPainter(im)
        q.fillRect(QRect(w // 3, h // 3, w // 3, h // 3), QColor(disc))
        q.end()
        p.parent.mkdir(parents=True, exist_ok=True)
        im.save(str(p))
        return p
    chart = picture(home / "chart.png", 900, 600, "#101418", "#5b6bd6")
    plan = tools / "astroplan" / "astroplan"
    plan.mkdir(parents=True)
    (plan / "__init__.py").write_text('__version__ = "1.0.0"\n')
    (plan / "__main__.py").write_text(FAKE_PLANNER, encoding="utf-8")
    (plan / "planner.json").write_text((SHOTS / "planner.json").read_text(encoding="utf-8").replace("PICTURE", str(chart)),
                                       encoding="utf-8")
    proc = lib / "_processed"
    for target, night, tool, colour, disc in (("Jupiter", "2026-11-12", "planetproc", "#0a0a0c", "#c8a878"),
                                              ("M 31", "2026-10-01", "deepskyproc", "#141018", "#b8a8d0"),
                                              ("Moon", "2026-09-20", "lunarproc", "#08080a", "#a8a8a0")):
        run = proc / target / night / f"{night}_processed-20261120-2100_v1.0.0"
        picture(run / "finished" / "final.jpg", 480, 320, colour, disc)
        (run / "stages.json").write_text(json.dumps({"tool": tool, "stages": []}))
        (run / "cover.json").write_text(json.dumps({"tool": tool, "picture": "finished/final.jpg"}))
    when = datetime.datetime(2026, 11, 20, 21, 0, tzinfo=datetime.timezone.utc).timestamp()
    for f in proc.rglob("*"):                    # the Results tab says when the newest was written
        os.utime(f, (when, when))
    return tools, lib


def fix_what_changes() -> None:
    """Free space is always the same. (Dates are the ones in the files, and set on the tabs below.)"""
    real = shutil.disk_usage
    fixed = type(real("/"))(1_000_000_000_000, 400_000_000_000, 600_000_000_000)
    shutil.disk_usage = lambda _p: fixed


def draw(scale: str, out: Path) -> None:
    """Draws every page at this scale's sizes into `out`."""
    home = HOME / f"scale-{scale}"
    shutil.rmtree(home, ignore_errors=True)
    home.mkdir(parents=True)
    (home / "fonts.conf").write_text(f"""<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd"><fontconfig>
<dir>{SHOTS}</dir><cachedir>{home}/fontcache</cachedir>
<match target="font"><edit name="hinting" mode="assign"><bool>false</bool></edit>
<edit name="rgba" mode="assign"><const>none</const></edit></match></fontconfig>""")
    os.environ.update(FONTCONFIG_FILE=str(home / "fonts.conf"), ASTROGUI_HOME=str(home / "settings"), ASTROGUI_NO_OPEN="1",
                      QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR=scale, TZ="UTC", LC_ALL="C.UTF-8")
    for var in ("ASTRO_GEAR", "ASTRO_SITE"):
        os.environ.pop(var, None)
    time.tzset()
    sys.path.insert(0, str(HERE.parent))
    from PySide6.QtCore import QDate, QLocale, Qt
    from PySide6.QtGui import QFontInfo, QImage
    from PySide6.QtWidgets import QApplication
    QLocale.setDefault(QLocale(QLocale.Language.English, QLocale.Country.UnitedKingdom))
    app = QApplication(["screenshots"])
    f = app.font()
    f.setFamily("DejaVu Sans")
    app.setFont(f)
    assert QFontInfo(app.font()).family() == "DejaVu Sans", "the fonts in tests/screenshots aren't used"
    app.setCursorFlashTime(0)                    # no blinking cursor
    from astrogui.ui.common import apply_dark_theme, install_focus_ring
    apply_dark_theme(app)
    install_focus_ring(app)
    fix_what_changes()
    tools, lib = make_library(home)
    (home / "settings").mkdir(exist_ok=True)
    (home / "settings" / "settings.json").write_text(json.dumps({"tools_dir": str(tools), "library": str(lib), "tour_seen": 99,
                                                                 "update_check": False}))
    from astrogui.core.jobs import Job
    from astrogui.ui.dialogs import AppSettingsDialog
    from astrogui.ui.main_window import MainWindow

    def wait(ready, what: str, seconds: float = 40.0) -> None:
        end = time.time() + seconds
        while not ready():
            if time.time() > end:
                raise SystemExit(f"FAIL {what} didn't come in {seconds:.0f} s")
            app.processEvents()
            time.sleep(0.02)

    def grab(win) -> QImage:
        for _ in range(3):
            app.processEvents()
            time.sleep(0.02)
        win.repaint()
        app.processEvents()
        return app.primaryScreen().grabWindow(win.winId()).toImage().convertToFormat(QImage.Format.Format_RGB32)

    def save(win, name: str) -> None:
        """Saved once two pictures in a row are the same: whatever still settles has settled."""
        last = grab(win)
        for _ in range(40):
            now = grab(win)
            if now == last:
                break
            last = now
        last.save(str(out / f"{name}.png"))
        import PySide6.QtWidgets as QW
        for sb in w.run_panel.findChildren(QW.QScrollBar):
            if sb.isVisible() and sb.orientation() == Qt.Orientation.Vertical: print("SB", name, sb.maximum(), sb.pageStep(), sb.height(), sb.value(), sb.mapTo(w, sb.rect().topLeft()).y(), flush=True)
        if "run" in name: open(f"/tmp/form-{name}.txt","w").write("\n".join(f"{type(x).__name__} {x.objectName()} {x.geometry().getRect()} {getattr(x,'text',lambda:'')() if hasattr(x,'text') else ''}" for x in w.run_panel.findChildren(QW.QWidget) if x.isVisible()))

    w = MainWindow()
    w.show()
    wait(lambda: not w._loading and w.tools, "the list of tools")
    pick = {w.tool_list.item(i).data(Qt.ItemDataRole.UserRole): i for i in range(w.tool_list.count())}
    w.queue.jobs[:] = [Job("fakeproc", root=str(lib), id=f"20261120-21000{k}-a", status=s, exit_code=c, created=t, started=a, finished=b,
                           options=o, resume_from=r) for k, (s, c, t, a, b, o, r) in enumerate([
                               ("done", 0, "2026-11-20T21:00:00", "2026-11-20T21:00:05", "2026-11-20T21:12:40", {"--target": ["M 31"]}, None),
                               ("failed", 4, "2026-11-20T21:01:00", "2026-11-20T21:13:00", "2026-11-20T21:14:10", {}, None),
                               ("queued", None, "2026-11-20T21:02:00", None, None, {"--mode": "fast"}, None)])]
    w.queue_panel.refresh()
    p = w.planner_panel

    def pages(tag: str, size, colours: str) -> None:
        w.resize(*size)
        name = lambda what: f"{tag}{colours}-{what}"                         # noqa: E731
        w.tool_list.setCurrentRow(pick["fakeproc"])
        for i in range(w.tabs.count()):
            tab = w.tabs.tabText(i)
            if tab == "Planner":
                w.tool_list.setCurrentRow(pick["astroplan"])
            w.tabs.setCurrentIndex(i)
            if tab == "Planner":
                p.night.setDate(QDate(2027, 1, 10))
                wait(lambda: p.sky_table.rowCount() == 20 and not p.pending, "what's up")
                p.sky_table.selectRow(0)
            save(w, name(tab.lower()))
            if tab == "Planner":
                w.tool_list.setCurrentRow(pick["fakeproc"])
        w.tabs.setCurrentIndex(0)
        shown = []

        def show_and_close(box) -> int:                # in place of exec(), which waits for a person
            box.show()
            save(box, name("dialog"))
            shown.append(box.close())
            return 0
        AppSettingsDialog.exec = show_and_close
        w.open_settings()
        assert shown, "the settings dialog didn't open"
        w.statusBar().clearMessage()
        tour = w.start_tour()
        save(w, name("tour"))
        tour.show_step(2)                              # one that points at a part of the window
        save(w, name("tour-step"))
        tour.finish("skipped")

    for tag, size in SCALES[scale]:
        for colours in ("", "-night"):
            w.night_action.setChecked(bool(colours))
            pages(tag, size, colours)
        w.night_action.setChecked(False)
    if scale == "1":                                   # what the check has to catch: a button moved by 4 pixels
        w.resize(*USUAL)
        w.tabs.setCurrentIndex(0)
        save(w, "test-as-it-is")
        b = w.run_panel.run_btn
        b.move(b.x() - 4, b.y())
        save(w, "test-moved")
    w.close()
    shutil.rmtree(home, ignore_errors=True)


def main() -> int:
    if len(sys.argv) > 3 and sys.argv[1] == "--draw":
        draw(sys.argv[2], Path(sys.argv[3]))
        return 0
    try:
        import numpy  # noqa: F401
        import PySide6
    except ImportError as e:
        print(f"SKIP: PySide6 or numpy is not installed ({e})")
        return 0
    version = ".".join(PySide6.__version__.split(".")[:2])
    accept = "--accept" in sys.argv[1:]
    if not sys.platform.startswith("linux"):
        print("nothing to do on this system: the pictures are compared on Linux only, since each system draws letters its own way")
        return 0
    made = json.loads(MADE.read_text(encoding="utf-8"))["pyside6"] if MADE.exists() else None
    if not accept:
        locked = re.search(r"^pyside6-essentials==(\d+\.\d+)", (HERE.parent / "requirements.lock").read_text(encoding="utf-8"), re.M)
        check(locked and locked[1] == made, f"the pictures are from requirements.lock's PySide6 ({locked and locked[1]}; "
              f"made with {made}). If not, make them again: python tests/screenshots_check.py --accept")
    out = Path(tempfile.mkdtemp(prefix="screenshots_"))
    try:
        return compare(out, version, accept, version == made)
    finally:
        shutil.rmtree(out, ignore_errors=True)


def compare(out: Path, version: str, accept: bool, same_qt: bool) -> int:
    """Draws the pictures and compares them with the saved ones, or saves them."""
    import fcntl

    import numpy as np
    from PySide6.QtGui import QImage
    HOME.mkdir(parents=True, exist_ok=True)
    with open(HOME / "lock", "w") as lock:             # two checks at once would share the folder
        fcntl.flock(lock, fcntl.LOCK_EX)
        runs = {s: subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--draw", s, str(out)]) for s in SCALES}
        for s, r in runs.items():
            check(r.wait() == 0, f"the window is drawn at {float(s) * 100:.0f} %")
    if fails:
        print(f"{len(fails)} FAILED")
        return 1

    # the comparison itself: what it must let pass, and what it must catch
    was, moved = rgb(out / "test-as-it-is.png"), rgb(out / "test-moved.png")
    check(differs(was, moved) != "", f"a button moved by 4 pixels is caught ({differs(was, moved)})")
    rng = np.random.default_rng(1)
    edges = np.clip(was + rng.integers(-8, 9, was.shape), 0, 255)
    edges[300:304, 400:402] += 40                      # one letter's edge a little lighter
    check(differs(was, edges) == "", "slightly different edges aren't")
    few_colours(QImage(str(out / "test-as-it-is.png")), out / "test-few.png")
    check(differs(was, rgb(out / "test-few.png")) == "", "nor the saved pictures' fewer colours")

    names = sorted(p.stem for p in out.glob("*.png") if not p.stem.startswith("test-"))
    if accept:
        old = {p.stem for p in SAVED.glob("*.png")}
        SAVED.mkdir(parents=True, exist_ok=True)
        kept = 0
        for n in names:                                # one that still looks the same is left as it is: less for git
            if n in old and not differs(rgb(SAVED / f"{n}.png"), rgb(out / f"{n}.png"), step_of(n)):
                kept += 1
            else:
                few_colours(QImage(str(out / f"{n}.png")), SAVED / f"{n}.png", step_of(n))
        for n in old - set(names):
            (SAVED / f"{n}.png").unlink()
        MADE.write_text(json.dumps({"pyside6": version}) + "\n", encoding="utf-8")
        print(f"{len(names) - kept} pictures made, {kept} unchanged, {len(old - set(names))} taken out")
    elif not same_qt:
        print(f"     drawn, but not compared: the pictures are from another PySide6 than this {version}, which draws a little "
              "differently")
    else:
        shutil.rmtree(LOGS, ignore_errors=True)
        check(names == sorted(p.stem for p in SAVED.glob("*.png")), "there is a saved picture for each page, and no other")
        for n in names:
            before, after = SAVED / f"{n}.png", out / f"{n}.png"
            what = differs(rgb(before), rgb(after), step_of(n)) if before.exists() else "no saved picture"
            check(not what, n + (f": {what}" if what else ""))
            if what:
                keep_difference(n, before, after, step_of(n))
    size = sum(p.stat().st_size for p in SHOTS.rglob("*") if p.is_file())
    check(size <= MOST, f"tests/screenshots takes {size / 1e6:.1f} MB, of {MOST / 1e6:.0f} at most")
    if fails and not accept:
        print(f"\nLook at the pictures in {LOGS}. If the change is on purpose, accept the new ones with\n"
              "    python tests/screenshots_check.py --accept\nand commit them with it.")
    print("ALL OK" if not fails else f"{len(fails)} FAILED")
    return 1 if fails else 0


def step_of(name: str) -> int:
    return STEP // 2 if "-night-" in name else STEP


if __name__ == "__main__":
    sys.exit(main())
