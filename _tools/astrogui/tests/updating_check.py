"""Which kind of copy AstroProc is and what stands in the way of updating it (core/updating.py, #1280): made-up clones
and downloads, and the list of a download's files. No Qt, no internet.

    python tests/updating_check.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "dev"))
import release_files  # noqa: E402

from astrogui.core import updating as U  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


tmp = Path(tempfile.mkdtemp(prefix="updating_"))

# ---------------------------------------------------------------- paths
check(all(U.is_yours(p) for p in ("_tools/astro_gear.json", "_tools/Astro_Site.json", "_tools/astro_presets.json",
                                  "_tools/cometproc/cometproc_settings.json", "_tools/cometproc/.venv/bin/python",
                                  "_processed/M 42/x.jpg", "_tools/_backup/astro_gear.json", ".git/config")), "yours are known")
check(not any(U.is_yours(p) for p in ("_tools/astro_site.example.json", "_tools/cometproc/cometproc_settings.example.json",
                                      "_tools/VERSION", "README.md")), "the release's examples aren't yours")
check(all(U.safe_path(p) for p in ("README.md", "_tools/a b/c-d.py", ".github/x.yml")), "ordinary paths")
check(not any(U.safe_path(p) for p in ("", "/etc/x", "../x", "a/../../x", "a//b", "C:/x", "C:x", "a\\b", "a/./b", "a/x.", "a/x ")),
      "paths that leave the folder, or that Windows changes, are refused")

# ---------------------------------------------------------------- a download
SYSTEM = U.this_system()


def download(name, version="1.7.0", system=SYSTEM):
    root = tmp / name
    (root / "_tools" / "cometproc").mkdir(parents=True)
    (root / "_tools" / "VERSION").write_text(version + "\n", encoding="utf-8")
    (root / "_tools" / "cometproc" / "a.py").write_bytes(b"print(1)\r\n")
    (root / "README.md").write_text("read me\n", encoding="utf-8")
    program = root / U.PROGRAMS[system]
    if system == "macos":
        (program / "Contents" / "MacOS").mkdir(parents=True)
        (program / "Contents" / "MacOS" / "AstroProc").write_bytes(b"program")
    else:
        program.write_bytes(b"program")
    return root


d = download("AstroProc 1.7.0 é")
check(U.look(d / "_tools").kind == U.BY_HAND and "guide" in U.look(d / "_tools").todo, "no list of files: by hand")
listed = release_files.write(d, SYSTEM)
check(set(listed["files"]) == {"_tools/VERSION", "_tools/cometproc/a.py", "README.md"},
      "the list has every file but the program and itself")
c = U.look(d / "_tools")
check(c.can and c.kind == U.RELEASE and c.version == "1.7.0" and c.release.program == U.PROGRAMS[SYSTEM], "a download can update itself")
check(U.edited(d, c.release) == [], "nothing is edited in a fresh one")
(d / "README.md").write_text("mine\n", encoding="utf-8")
(d / "_tools" / "cometproc" / "a.py").unlink()
(d / "_tools" / "astro_gear.json").write_text("{}", encoding="utf-8")
(d / "Holiday").mkdir()
check(U.edited(d, c.release) == ["README.md"], "an edited file is named; a missing one and your own aren't")

other = next(s for s in U.PROGRAMS if s != SYSTEM)
c = U.look(d / "_tools", system=other)
check(not c.can and "another system" in c.why, "a download for another system: by hand")
(d / "_tools" / "VERSION").write_text("1.8.0\n", encoding="utf-8")
c = U.look(d / "_tools")
check(not c.can and "1.8.0" in c.why and "1.7.0" in c.why, "copied over by hand since: the list no longer fits")
(d / "_tools" / "VERSION").write_text("1.7.0\n", encoding="utf-8")
(d / U.PROGRAMS[SYSTEM]).rename(d / "elsewhere")
check(not U.look(d / "_tools").can, "without its program: by hand")

good = {"format": 1, "version": "1.7.0", "system": "windows", "files": {"README.md": "0" * 64}}
check(U.read_manifest(json.dumps(good)) is not None, "a good list is read")
for what, bad in (("a later format", {**good, "format": 2}), ("no files", {**good, "files": {}}),
                  ("a path out of the folder", {**good, "files": {"../x": "0" * 64}}),
                  ("a file of yours", {**good, "files": {"_tools/astro_site.json": "0" * 64}}),
                  ("a bad checksum", {**good, "files": {"README.md": "x"}}), ("a bad version", {**good, "version": "7"}),
                  ("an unknown system", {**good, "system": "amiga"}), ("not an object", [])):
    check(U.read_manifest(json.dumps(bad)) is None, f"refused: {what}")
check(U.read_manifest("{") is None, "refused: half a file")
b = download("with my gear")
(b / "_tools" / "astro_gear.json").write_text("{}", encoding="utf-8")
try:
    release_files.write(b, SYSTEM)
    check(False, "a release with somebody's gear file isn't listed")
except ValueError as e:
    check("astro_gear.json" in str(e), "a release with somebody's gear file isn't listed")
check(release_files.main([str(tmp / "nothing"), "--system", "linux"]) == 1, "no download there: exit code 1")

# ---------------------------------------------------------------- a clone
for url, ok in (("https://github.com/mayersjd/AstroProc.git", True), ("https://github.com/mayersjd/astroproc", True),
                ("git@github.com:mayersjd/AstroProc.git", True), ("ssh://git@github.com/mayersjd/AstroProc", True),
                ("https://me@github.com/mayersjd/AstroProc/", True), ("https://github.com/someone/AstroProc.git", False),
                ("https://example.com/mayersjd/AstroProc", False), ("https://github.com.example.com/mayersjd/AstroProc", False),
                ("https://github.com/mayersjd/AstroProc-archive", False), ("/home/me/AstroProc", False)):
    check(U.follows_this_repository(url) == ok, f"{'follows' if ok else 'does not follow'} this repository: {url}")

if not shutil.which("git"):
    print("SKIP: git isn't installed, so no clone was tried")
else:
    os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
    root = tmp / "clone of mine"
    (root / "_tools").mkdir(parents=True)

    def git(*a):
        subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@example.com", "-c", "commit.gpgsign=false", *a],
                       cwd=root, check=True, capture_output=True)

    def state():
        return U.look(root / "_tools")
    git("init", "-q", "-b", "main")
    (root / "_tools" / "VERSION").write_text("1.7.0+dev\n", encoding="utf-8")
    (root / "notes.txt").write_text("x\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-q", "-m", "one")
    check("doesn't follow" in state().why, "no origin")
    git("remote", "add", "origin", "https://github.com/mayersjd/AstroProc.git")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    check(state().can and state().kind == U.CLONE and state().version == "1.7.0+dev", "a clone on main can update itself")
    (root / "my photos").mkdir()
    (root / "my photos" / "a.jpg").write_bytes(b"x")
    check(state().can, "files git doesn't know don't matter")
    (root / "notes.txt").write_text("changed\n", encoding="utf-8")
    check(not state().can and "notes.txt" in state().why and "stash" in state().todo, "an edited file is named")
    git("commit", "-q", "-am", "two")
    check(not state().can and "commits of its own" in state().why, "a commit of its own")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    git("switch", "-q", "-c", "try")
    check(not state().can and "branch try" in state().why, "another branch")
    git("checkout", "-q", "--detach")
    check(not state().can and "isn't on a branch" in state().why, "no branch")
    git("switch", "-q", "main")
    git("remote", "set-url", "origin", "https://user:secret@github.com/someone/AstroProc.git")
    check(not state().can and "fork" in state().why and "secret" not in state().why + state().todo,
          "a fork, without repeating its address")
    git("remote", "set-url", "origin", "https://github.com/mayersjd/AstroProc.git")
    inner = root / "copy" / "_tools"
    inner.mkdir(parents=True)
    check(U.look(inner).kind == U.BY_HAND and "Git" not in U.look(inner).why, "a copy inside a clone isn't that clone")
    c = U.look(root / "_tools", git=lambda a, r: (-1, "no git"))
    check(not c.can and "wasn't found" in c.why, "no Git on the computer")
    c = U.look(root / "_tools", git=lambda a, r: (128, "fatal: detected dubious ownership\nmore"))
    check(not c.can and "dubious ownership" in c.why and "more" not in c.why, "what git says is passed on, in a line")

shutil.rmtree(tmp, ignore_errors=True)
print("\nALL OK" if not fails else f"\n{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
