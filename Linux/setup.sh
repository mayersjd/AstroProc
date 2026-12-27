#!/bin/sh
# One-click setup for Linux: installs uv (a small Python manager) if needed, downloads Python 3.13, gives every
# tool its own .venv, then starts AstroProc. Needs internet. Run it again any time: tools that are ready are
# skipped. Options go to _tools/setup_all.py (e.g. ./Linux/setup.sh --rebuild).
cd "$(dirname "$0")/.." || exit 2
exec sh _tools/setup_uv.sh "$@"
