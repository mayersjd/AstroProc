"""`AstroProc --selftest [REPORT_FILE]`: start the program's window without showing it and say what happened.

For a freshly built AstroProc (setup, and the build workflow on GitHub): it proves that the built program
starts, that everything the window needs was bundled (its pictures, and what opens a FITS file), and that it
finds the `_tools` folder it sits beside. It uses a throw-away settings folder and Qt's offscreen platform,
so it opens no window and leaves your settings alone. The result goes to REPORT_FILE (a windowed program on
Windows has no console to print to) and is printed too; the exit code is 0 when everything worked, 1 when
not.

`AstroProc --selftest-restart REPORT_FILE`: the restart after a change of the UI scale, for real (#1545). The window
starts AstroProc again and closes, and the new copy runs the self-test above once this one has ended. A copy that
runs from this one's unpacked files then lacks its pictures. The report comes from the new copy, so it is there
only some seconds after this one has ended.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import traceback

WAIT_S = 60.0           # for the copy that started this one to end


def run(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    report = args[1] if len(args) > 1 and args[0] == "--selftest" else None
    before = [int(p) for p in args[2:]] if report else []           # the copy that started this one (--selftest-restart)
    lines: list[str] = []
    ok = True
    home = tempfile.mkdtemp(prefix="astroproc_selftest_")
    os.environ["ASTROPROC_HOME"] = home
    os.environ["ASTROGUI_NO_OPEN"] = "1"
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from .core.paths import default_tools_dir, is_frozen
        tools = default_tools_dir()
        lines.append(f"frozen: {is_frozen()}")
        if before:
            if _still_running(before):
                ok = False
                lines.append("FAIL: the copy that started this one hasn't ended (is it showing a warning?)")
            else:
                lines.append("restart: the copy before this one has ended")
        lines.append(f"tools folder: {tools}")
        if tools.name != "_tools":
            ok = False
            lines.append("FAIL: no _tools folder was found beside the program")
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(["AstroProc"])
        from .ui.main_window import MainWindow
        win = MainWindow()
        win.show()
        for _ in range(5):
            app.processEvents()
        lines.append(f"title: {win.windowTitle()}")          # with the suite's version, read from _tools/VERSION
        win.close()
        lines.append("window: opened and closed")
        missing = _missing_icons()
        if missing:
            ok = False
            lines.append("FAIL: pictures not found or not drawable: " + ", ".join(missing))
        else:
            lines.append("icons: app, arrows, tools and statuses draw")
        lines.append("FITS: " + _read_a_fits(home))
    except Exception:       # noqa: BLE001 (whatever went wrong is the report)
        ok = False
        lines.append("FAIL:\n" + traceback.format_exc())
    finally:
        shutil.rmtree(home, ignore_errors=True)
    lines.append("selftest ok" if ok else "selftest FAILED")
    _write_out("\n".join(lines) + "\n", report)
    return 0 if ok else 1


def restart(argv: list[str]) -> int:
    """`--selftest-restart REPORT_FILE`: change the UI scale and say yes to the restart, as a person does."""
    report = os.path.abspath(argv[1])
    home = tempfile.mkdtemp(prefix="astroproc_selftest_")
    os.environ["ASTROPROC_HOME"] = home
    os.environ.pop("ASTROGUI_NO_OPEN", None)            # the new copy has to start
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox

        from .core import updating
        from .core.paths import is_frozen
        from .ui import main_window
        app = QApplication.instance() or QApplication(["AstroProc"])
        command = main_window.restart_command

        def with_report() -> tuple[str, list[str], str]:
            prog, args, cwd = command()
            return prog, [*args, "--selftest", report, *map(str, updating.our_pids(is_frozen()))], cwd

        main_window.restart_command = with_report
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
        win = main_window.MainWindow()
        win.show()
        app.processEvents()
        win._offer_restart(125)
    except Exception:       # noqa: BLE001 (whatever went wrong is the report)
        _write_out("FAIL: the restart\n" + traceback.format_exc() + "selftest FAILED\n", report)
        return 1
    finally:
        shutil.rmtree(home, ignore_errors=True)
    return 0


def _still_running(pids: list[int]) -> bool:
    """Whether one of these processes is still there after WAIT_S."""
    from .core.releaseupdate import _running
    end = time.monotonic() + WAIT_S
    while any(_running(p) for p in pids):
        if time.monotonic() > end:
            return True
        time.sleep(0.2)
    return False


def _read_a_fits(folder: str) -> str:
    """Write a small compressed FITS file and open it as the file viewer does. astropy loads its decompression
    code only then, so a part of it that wasn't bundled (hooks/hook-astropy.py) shows up here, not at the start."""
    import numpy as np
    from astropy.io import fits

    from .core import fileview
    path = os.path.join(folder, "selftest.fits")
    data = np.arange(48 * 64, dtype=np.int16).reshape(48, 64)
    fits.HDUList([fits.PrimaryHDU(), fits.CompImageHDU(data, name="SCI")]).writeto(path)
    view = fileview.read_fits(path)
    if view.data is None or not np.array_equal(view.data, data):
        raise RuntimeError("a compressed FITS file didn't read back as it was written")
    return "a compressed file opens"


def _missing_icons() -> list[str]:
    """The bundled pictures that Qt can't find or draw (the SVG plugin, the .ico reader)."""
    from .ui import look
    return [n for n, ic in (("app icon", look.app_icon()), ("arrow icon", look.icon("up")),
                            ("tool icon", look.tool_icon_by_art("planetary")),
                            ("status icon", look.status_icon("done"))) if ic is None]


def _write_out(text: str, report: str | None) -> None:
    """The self-test's text to the report file (when asked) and to the console (when there is one)."""
    if report:
        try:
            with open(report, "w", encoding="utf-8") as fh:
                fh.write(text)
        except OSError:
            pass
    try:
        sys.stdout.write(text)
    except (AttributeError, OSError):       # no console (windowed program)
        pass
