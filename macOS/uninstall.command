#!/bin/sh
# Double-click this in Finder to remove this copy of AstroProc; it runs in a Terminal window. Your photos, results
# (_processed) and the photo library stay, and so do your gear, site and preset files unless you add --my-files.
# It lists what goes, with sizes, and asks once. Close AstroProc first.
cd "$(dirname "$0")/.." || exit 2
ASTROPROC_UNINSTALL_PAUSE=1 exec sh _tools/uninstall_uv.sh "$@"
