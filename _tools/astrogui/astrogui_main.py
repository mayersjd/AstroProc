"""Entry point for PyInstaller (AstroProc.exe, AstroProc.app, AstroProc) and for running from source: python astrogui_main.py"""
import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        from astrogui.selftest import run
        sys.exit(run(sys.argv[1:]))
    if len(sys.argv) > 2 and sys.argv[1] == "--selftest-restart":    # what a change of the UI scale does (#1545)
        from astrogui.selftest import restart
        sys.exit(restart(sys.argv[1:]))
    if len(sys.argv) > 2 and sys.argv[1] == "--finish-update":       # a new version putting itself in place (#1280)
        from astrogui.core.releaseupdate import finish
        sys.exit(finish(sys.argv[1:]))
    if len(sys.argv) > 1 and sys.argv[1] == "--first-run-check":
        from astrogui.firstrun import run as first_run
        sys.exit(first_run(sys.argv[1:]))
    from astrogui.ui.app import main
    sys.exit(main())
