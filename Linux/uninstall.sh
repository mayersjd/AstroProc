#!/bin/sh
# Removes this copy of AstroProc; your photos, results (_processed) and the photo library stay, and so do your gear,
# site and preset files unless you add --my-files. It lists what goes, with sizes, and asks once; --dry-run only
# lists it. Close AstroProc first.
cd "$(dirname "$0")/.." || exit 2
exec sh _tools/uninstall_uv.sh "$@"
