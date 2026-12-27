"""Start the GUI."""
from __future__ import annotations

import datetime as dt
import sys
import traceback
from pathlib import Path

from ..core.paths import IS_WINDOWS, app_dir, is_frozen


def _crash_log(text: str) -> str:
    p = app_dir() / "crash.log"
    try:
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(f"\n===== {dt.datetime.now().isoformat(timespec='seconds')}\n{text}\n")
    except OSError:
        pass
    return str(p)


def pyside_missing(error: object, frozen: bool | None = None, platform: str | None = None) -> str:
    """What to say when PySide6 won't load, for the system AstroProc runs on (#124). From source, the one-click
    setup builds astrogui's .venv again: Windows\\setup.bat, macOS/setup.command or Linux/setup.sh (#1275). A
    downloaded program has no .venv and no pip to repair, so it says to download it again."""
    frozen = is_frozen() if frozen is None else frozen
    platform = sys.platform if platform is None else platform
    head = f"AstroProc needs PySide6: {error}\n\n"
    if frozen:
        need = " On Linux it needs glibc 2.35 or newer (Ubuntu 22.04 or later)." if platform.startswith("linux") else ""
        return head + ("This download of AstroProc couldn't load its window library. Download it again from the "
                       f"Releases page on GitHub.{need}")
    setup = ("setup.bat in the Windows folder" if platform.startswith("win")
             else "setup.command in the macOS folder" if platform == "darwin" else "./Linux/setup.sh")
    return head + f"Run the one-click setup again: {setup}, in the AstroProc folder."


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    if IS_WINDOWS:
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Astrophotography.AstroProc")
        except (AttributeError, OSError):
            pass
    if finish_waiting_update():
        return 0
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError as e:
        msg = pyside_missing(e)
        _crash_log(msg)
        print(msg, file=sys.stderr)
        return 2

    from ..core.state import AppSettings
    from .common import apply_ui_scale
    try:
        apply_ui_scale(AppSettings().get("ui_scale", 100))     # Qt reads it once, so before the QApplication
    except Exception:   # noqa: BLE001  (a bad settings file must not stop AstroProc from starting)
        pass
    app = QApplication(argv)
    app.setApplicationName("AstroProc")
    app.setOrganizationName("Astrophotography")
    # Wayland and Linux docks find the menu entry setup writes (astroproc.desktop), and with it the icon
    app.setDesktopFileName("astroproc")
    from .look import app_icon
    icon = app_icon()
    if icon is not None:
        app.setWindowIcon(icon)              # every window: title bar, taskbar, Alt-Tab, the dock
    from .common import apply_dark_theme, install_focus_ring, install_wheel_guard
    apply_dark_theme(app)
    install_wheel_guard(app)
    app._focus_ring = install_focus_ring(app)       # kept: the filter lives as long as the app (#478)

    def excepthook(etype, value, tb):
        text = "".join(traceback.format_exception(etype, value, tb))
        path = _crash_log(text)
        try:
            QMessageBox.critical(None, "AstroProc error",
                                 f"Something went wrong (details saved in {path}):\n\n{text[-2500:]}")
        except Exception:   # noqa: BLE001
            print(text, file=sys.stderr)
    sys.excepthook = excepthook

    if is_frozen() and IS_WINDOWS:
        # PyInstaller points the DLL search path at its own folder; the tools' Pythons must not inherit it
        try:
            from PySide6.QtGui import QImageReader
            QImageReader.supportedImageFormats()      # load Qt's image plugins first
            import ctypes
            ctypes.windll.kernel32.SetDllDirectoryW(None)
        except (AttributeError, OSError):
            pass

    from .main_window import MainWindow
    win = MainWindow()
    win.show()
    QTimer.singleShot(0, win.show_update_result)
    QTimer.singleShot(0, win.ensure_library)     # the first start asks for the photo library
    win.request_tour_on_start()                  # then the tour, the first time (and after it gains steps)
    return app.exec()


def start_detached(argv: list[str], cwd: str | None = None, creationflags: int = 0) -> None:
    """Start a program that goes on when this one ends. creationflags: Windows', for a console window of its own."""
    import subprocess

    from ..core.releaseupdate import fresh_env
    if IS_WINDOWS:
        kw = {"creationflags": creationflags or 0x00000008 | 0x00000200}        # DETACHED_PROCESS | NEW_PROCESS_GROUP
    else:
        kw = {"start_new_session": True}
    if not creationflags:
        kw.update(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.Popen(argv, cwd=cwd, env=fresh_env(), **kw)


def finish_waiting_update() -> bool:
    """An update that was got ready and left for the next start (#1280): this start hands over to it. True when it did;
    a problem with it never keeps AstroProc from starting."""
    if not is_frozen():
        return False
    from ..core import releaseupdate, updating
    from ..core.paths import default_tools_dir
    from ..core.state import AppSettings
    try:
        tools = Path(AppSettings().get("tools_dir") or default_tools_dir())
        phase = releaseupdate.at_start(tools).get("phase")
        if phase == releaseupdate.BUSY:                 # opened once more meanwhile: AstroProc opens when that is done
            return True
        if phase != releaseupdate.READY:
            return False
        argv, cwd = releaseupdate.finish_command(tools, updating.our_pids(True))
        start_detached(argv, cwd=str(cwd))
        return True
    except Exception:   # noqa: BLE001
        return False


def restart_command() -> tuple[str, list[str], str]:
    """How to start AstroProc again (program, arguments, working folder): the exe itself, or this Python
    with astrogui_main.py, as the launcher and setup start it."""
    if is_frozen():
        return sys.executable, [], str(Path(sys.executable).parent)
    gui = Path(__file__).resolve().parents[2]          # the folder holding astrogui_main.py
    return sys.executable, [str(gui / "astrogui_main.py")], str(gui)
