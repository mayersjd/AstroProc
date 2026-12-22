"""The suite's version (core/suite.py, #898): read from the tools folder's VERSION, however an editor saved it;
from the copy in the program when the folder has none; and never a reason to build the program again. No Qt."""
from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import build_exe  # noqa: E402
from astrogui.core import paths, suite  # noqa: E402
from astrogui.core.doctor import report_text  # noqa: E402

fails: list[str] = []


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        fails.append(what)


repo_tools = HERE.parents[1]
own = (repo_tools / "VERSION").read_text(encoding="utf-8").strip()
check(re.fullmatch(r"\d+\.\d+\.\d+(\+dev)?", own) and suite.version(repo_tools) == own,
      f"the repository's own VERSION is read ({own})")

with tempfile.TemporaryDirectory() as tmp:
    # a folder name with letters outside ASCII, as a Windows user name often has
    tools = Path(tmp) / "Jürgen Übung" / "_tools"
    tools.mkdir(parents=True)
    f = tools / "VERSION"
    for raw, want, how in ((b"2.3.4\n", "2.3.4", "a release"), (b"2.3.4+dev\n", "2.3.4+dev", "later changes"),
                           (b"2.3.4\r\n", "2.3.4", "Windows line ending"),
                           (b"\xef\xbb\xbf2.3.4+dev\r\n", "2.3.4+dev", "byte-order mark and Windows line ending"),
                           (b"2.3.4", "2.3.4", "no line ending")):
        f.write_bytes(raw)
        check(suite.version(tools) == want and suite.version(str(tools)) == want, f"{how}: {raw!r} is {want}")
    f.write_text("2.4.0\n")
    check(suite.name(tools) == "AstroProc 2.4.0", "a changed file is read again, not remembered")
    check(suite.is_dev("2.4.0+dev") and not suite.is_dev("2.4.0"), "+dev marks later changes")

    # the built program: its own copy is in help/_tools (astrogui.spec), used only when the folder gives none
    inside = Path(tmp) / "bundle"
    (inside / "help" / "_tools").mkdir(parents=True)
    (inside / "help" / "_tools" / "VERSION").write_text("1.9.0\n")
    was = paths.is_frozen
    from astrogui.core import helpdocs
    helpdocs.is_frozen = lambda: True
    sys._MEIPASS = str(inside)
    try:
        check(suite.version(tools) == "2.4.0", "the tools folder's version wins over the program's copy")
        f.write_bytes(b"not a version\xff\n")
        check(suite.version(tools) == "1.9.0", "an unreadable VERSION falls back on the program's copy")
        f.unlink()
        check(suite.version(tools) == "1.9.0" and suite.version("") == "1.9.0" and suite.version(None) == "1.9.0",
              "so does a tools folder without one, and no tools folder")
        (inside / "help" / "_tools" / "VERSION").unlink()
        check(suite.version(tools) == "" and suite.name(tools) == "AstroProc", "with neither, just AstroProc")
    finally:
        del sys._MEIPASS
        helpdocs.is_frozen = was

spec = (HERE.parent / "astrogui.spec").read_text(encoding="utf-8")
check('("VERSION", "help/_tools")' in spec, "the build puts VERSION where the program looks for its copy")
check(not any("VERSION" in name for name in build_exe.HASHED_FILES), "a new suite version needs no new build")
check(report_text([], "All good.", "2.3.4+dev").startswith("AstroProc 2.3.4+dev setup check\n")
      and report_text([], "All good.", "").startswith("AstroProc setup check\n"),
      "Check setup's report starts with the suite's version")

print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
