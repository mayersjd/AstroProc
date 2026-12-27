"""Entry point for PyInstaller (AstroProc.exe, AstroProc.app, AstroProc) and for running from source: python astrogui_main.py"""
import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        from astrogui.selftest import run
        sys.exit(run(sys.argv[1:]))
    if len(sys.argv) > 1 and sys.argv[1] == "--first-run-check":
        from astrogui.firstrun import run as first_run
        sys.exit(first_run(sys.argv[1:]))
    from astrogui.ui.app import main
    sys.exit(main())
