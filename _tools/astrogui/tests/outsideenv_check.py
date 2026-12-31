#!/usr/bin/env python3
"""Programs that the built Linux program starts get the system's libraries, not AstroProc's own (issue #1546).

PyInstaller points LD_LIBRARY_PATH at the folder where the program unpacked itself. Checks that a tool's Python, git, and
the system's opener (files, folders and web links) are started without that folder, that a value the user had set is
kept, and that no place in AstroProc starts a program without choosing its environment.
"""
from __future__ import annotations

import ast
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from astrogui.core import discovery, paths, releaseupdate, updating  # noqa: E402

fails = 0
UNPACKED = "/tmp/_MEI00000000"


def check(ok: bool, what: str) -> None:
    global fails
    print(("ok   " if ok else "FAIL ") + what)
    fails += 0 if ok else 1


def built(before: str | None) -> None:
    """The environment as the built program finds its own, started with `before` as LD_LIBRARY_PATH."""
    paths.is_frozen = lambda: True
    os.environ.update(LD_LIBRARY_PATH=UNPACKED, _PYI_APPLICATION_HOME_DIR=UNPACKED, _PYI_ARCHIVE_FILE="/opt/AstroProc")
    os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
    if before is not None:
        os.environ["LD_LIBRARY_PATH_ORIG"] = before


real_env, real_frozen = dict(os.environ), paths.is_frozen
try:
    # --- the environment itself ---
    for before, want in ((None, None), ("", None), ("/opt/mine/lib", "/opt/mine/lib")):
        built(before)
        for name, env in (("a program outside", paths.outside_env()), ("a tool", discovery.child_env()),
                          ("another copy of AstroProc", releaseupdate.fresh_env())):
            check(env.get("LD_LIBRARY_PATH") == want and "LD_LIBRARY_PATH_ORIG" not in env
                  and not any(k.startswith("_PYI") for k in env),
                  f"{name}, with {before!r} from before: LD_LIBRARY_PATH is {want!r}")
    paths.is_frozen = lambda: False
    os.environ["LD_LIBRARY_PATH"] = "/opt/mine/lib"
    check(paths.outside_env()["LD_LIBRARY_PATH"] == "/opt/mine/lib", "from source, the user's own value stays")

    # --- what the started programs really see ---
    if not sys.platform.startswith("linux"):
        print("SKIP: platform: starting git and the system's opener, which is only different on Linux")
    else:
        from astrogui.ui import common

        def asked(name: str, start) -> str:
            """What the stand-in for `name` found in LD_LIBRARY_PATH."""
            said = Path(tmp) / f"{name}.txt"
            said.unlink(missing_ok=True)
            start()
            until = time.monotonic() + 20
            while time.monotonic() < until and not (said.exists() and said.read_text(encoding="utf-8").endswith("\n")):
                time.sleep(0.02)
            return said.read_text(encoding="utf-8").strip() if said.exists() else "(didn't run)"

        with tempfile.TemporaryDirectory() as tmp:
            for name in ("git", "xdg-open", "python"):
                f = Path(tmp) / name
                f.write_text(f'#!/bin/sh\necho "${{LD_LIBRARY_PATH-none}}" > "{tmp}/{name}.txt"\n', encoding="utf-8")
                f.chmod(0o755)
            os.environ["PATH"] = tmp + os.pathsep + real_env.get("PATH", "")
            os.environ.pop("ASTROGUI_NO_OPEN", None)            # the stand-ins are what opens
            common.is_frozen = lambda: True
            tool = SimpleNamespace(folder=Path(tmp), argv=lambda args: [str(Path(tmp) / "python"), *args])
            for before, want in ((None, "none"), ("/opt/mine/lib", "/opt/mine/lib")):
                built(before)
                discovery._py_ok.clear()
                for what, name, start in (
                        ("a tool", "python", lambda: discovery._call(tool, ["info"])),
                        ("the look for a Python", "python", lambda: discovery._runs([str(Path(tmp) / "python")])),
                        ("git", "git", lambda: updating.git_run(["status"], Path(tmp))),
                        ("a folder's opener", "xdg-open", lambda: common._system_open(tmp)),
                        ("a web link's opener", "xdg-open", lambda: common.open_url("https://example.org/"))):
                    got = asked(name, start)
                    check(got == want, f"{what}, with {before!r} from before, finds {want!r} (got {got!r})")
finally:
    paths.is_frozen = real_frozen
    os.environ.clear()
    os.environ.update(real_env)

# --- no program is started without choosing its environment ---
NOT_ON_LINUX = {"ditto", "taskkill", "cmd"}
bare = []
for f in sorted((ROOT / "astrogui").rglob("*.py")):
    for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)):
            continue
        if n.func.value.id != "subprocess" or n.func.attr not in ("run", "Popen", "call", "check_call", "check_output"):
            continue
        first = n.args[0].elts[0] if n.args and isinstance(n.args[0], ast.List) and n.args[0].elts else None
        if isinstance(first, ast.Constant) and first.value in NOT_ON_LINUX:
            continue
        if not any(k.arg in ("env", None) for k in n.keywords):         # None: **keywords, which carry it
            bare.append(f"{f.relative_to(ROOT)}:{n.lineno}")
check(not bare, "every program is started with an environment chosen for it" + (f": not {', '.join(bare)}" if bare else ""))

print("\nALL OK" if not fails else f"\n{fails} FAILED")
sys.exit(1 if fails else 0)
