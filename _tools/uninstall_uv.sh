#!/bin/sh
# The part of the uninstaller that Linux (Linux/uninstall.sh) and macOS (macOS/uninstall.command) share: it starts
# uninstall_all.py with uv's Python, or with python3, which sit outside the AstroProc folder, so the folder can go.
# Nothing is installed or downloaded. Options go to uninstall_all.py (--dry-run, --my-files).
cd "$(dirname "$0")/.." || exit 2
UVEXE=$(command -v uv 2>/dev/null)
[ -z "$UVEXE" ] && [ -x "$HOME/.local/bin/uv" ] && UVEXE="$HOME/.local/bin/uv"
[ -z "$UVEXE" ] && [ -x "$HOME/.cargo/bin/uv" ] && UVEXE="$HOME/.cargo/bin/uv"
if [ -n "$UVEXE" ] && UV_PYTHON_DOWNLOADS=never "$UVEXE" python find 3.13 >/dev/null 2>&1; then
  exec env UV_PYTHON_DOWNLOADS=never "$UVEXE" run --python 3.13 --no-project _tools/uninstall_all.py "$@"
fi
if command -v python3 >/dev/null 2>&1; then
  exec python3 _tools/uninstall_all.py "$@"
fi
echo "No Python found to run the uninstaller. The install guide says how to remove AstroProc by hand:"
echo "https://github.com/mayersjd/AstroProc/blob/main/_tools/docs/INSTALL.md#uninstalling-astroproc"
exit 2
