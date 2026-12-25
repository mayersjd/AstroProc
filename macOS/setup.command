#!/bin/sh
# One-click setup for macOS: double-click this in Finder and it runs in a Terminal window. It installs uv (a small
# Python manager) if needed, downloads Python 3.13, gives every tool its own .venv, then starts AstroProc. Needs
# internet. Run it again any time: tools that are ready are skipped. Options go to _tools/setup_all.py.
cd "$(dirname "$0")/.." || exit 2
sh _tools/setup_uv.sh "$@"
status=$?
[ $status -ne 0 ] && { echo; echo "Press Return to close."; read -r _; }
exit $status
