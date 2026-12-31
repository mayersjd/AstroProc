"""Updating a download in place and going back (core/releaseupdate.py, #1280), on made-up releases: what the download must
be, which files are touched, a swap cut short after every single step, and the way back. No Qt, no internet.

    python tests/releaseupdate_check.py
"""
import ctypes
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import types
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "dev"))
import release_files  # noqa: E402

from astrogui.core import releaseupdate as R  # noqa: E402
from astrogui.core import updating as U  # noqa: E402

os.environ.pop("ASTROGUI_NO_OPEN", None)     # what is started here is written down, not opened
fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


def says(fn, *words, what="", kind=R.UpdateError):
    try:
        fn()
    except kind as e:
        check(all(w in str(e) for w in words), f"{what}: {str(e).splitlines()[0]}")
        return
    check(False, f"{what}: nothing was said")


SYSTEM = U.this_system()
PROGRAM = U.PROGRAMS[SYSTEM]
tmp = Path(tempfile.mkdtemp(prefix="relupdate_"))
COMMON = {"README.md": "read me\n", "_tools/setup_all.py": "setup\n", "_tools/cometproc/keep.py": "same\n"}
V7 = {**COMMON, "_tools/cometproc/a.py": "old a\n", "_tools/cometproc/gone/b.py": "old b\n",
      "_tools/cometproc/requirements.lock": "numpy==1\n", "_tools/planetproc/requirements.lock": "numpy==1\n"}
V8 = {**COMMON, "README.md": "read me 1.8\n", "_tools/cometproc/a.py": "new a\n", "_tools/newproc/c.py": "new c\n",
      "_tools/cometproc/requirements.lock": "numpy==2\n", "_tools/planetproc/requirements.lock": "numpy==1\n"}


def release(root, version, files):
    for rel, text in {**files, "_tools/VERSION": version + "\n"}.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode())
    p = R.program_inside(root, SYSTEM)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(f"program {version}".encode())
    p.chmod(0o755)
    release_files.write(root, SYSTEM)
    return root


MINE = {"_tools/astro_gear.json": "my gear", "_tools/astro_site.json": "my site", "_tools/cometproc/cometproc_settings.json": "{}",
        "_tools/cometproc/.venv/lib/x.py": "venv", "_processed/M 42/result.txt": "result", "Orion/IMG_1.CR2": "photo",
        "_tools/cometproc/gone/my notes.txt": "mine", "_tools/myproc/tool.py": "my own tool"}


def installed(name):
    """1.7.0 in use: with your files in it, and a README that you changed."""
    root = release(tmp / name / "Astro Proc", "1.7.0", V7)
    for rel, text in MINE.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    (root / "README.md").write_text("my README\n", encoding="utf-8")
    return root


def ready(name):
    root = installed(name)
    release(R.work_dir(root / "_tools") / "new", "1.8.0", V8)
    R._write(root / "_tools", {"phase": R.READY, "from": "1.7.0", "to": "1.8.0", "system": SYSTEM})
    return root


def content(root):
    """Every file but the update's own."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and not p.relative_to(root).as_posix().startswith("_tools/_update/")}


def program(root):
    return R.program_inside(root, SYSTEM).read_bytes()


# ---------------------------------------------------------------- GitHub's answer
DIGEST = "ab" * 32


def answer(**kw):
    n = R.asset_name("1.8.0", SYSTEM)
    a = {"name": n, "size": 10, "digest": "sha256:" + DIGEST, "browser_download_url": R.FROM + "v1.8.0/" + n, **kw}
    return {"tag_name": "v1.8.0", "assets": [{"name": "AstroProc-1.8.0-changes.md"}, a]}


a = R.asset_for(answer(), SYSTEM)
check(a.version == "1.8.0" and a.size == 10 and a.sha256 == DIGEST and a.name.startswith(f"AstroProc-1.8.0-{SYSTEM}."), "the file for this system")
says(lambda: R.asset_for({"tag_name": "v1.8.0", "assets": []}, SYSTEM), "no download", what="no file for this system")
for bad in ({"digest": None}, {"digest": "md5:1"}, {"size": 0}, {"size": "10"}):
    says(lambda bad=bad: R.asset_for(answer(**bad), SYSTEM), "checked", what=f"can't be checked {bad}")
for url in ("https://example.com/x", a.url.replace("https", "http"), a.url.replace("mayersjd", "someone"), a.url + "?x"):
    says(lambda url=url: R.asset_for(answer(browser_download_url=url), SYSTEM), "isn't where", what="another address")

# ---------------------------------------------------------------- the download
DATA = os.urandom(700_000)


class Answer(io.BytesIO):
    """An opener whose answer is these bytes, cut off with an error after `breaks`."""
    def __init__(self, data, breaks=None):
        super().__init__(data)
        self.breaks = breaks

    def open(self, req, timeout=None):
        if isinstance(self.breaks, Exception):
            raise self.breaks
        return self

    def read(self, n=-1):
        if self.breaks is not None and self.tell() >= self.breaks:
            raise ConnectionResetError(104, "Connection reset by peer")
        return super().read(n)


asset = R.Asset("1.8.0", "x.zip", a.url, len(DATA), hashlib.sha256(DATA).hexdigest())
to = tmp / "dl" / "x.zip"
seen = []
R.fetch(asset, to, lambda n, of: seen.append((n, of)), opener=Answer(DATA))
check(to.read_bytes() == DATA and seen[-1] == (len(DATA), len(DATA)) and len(seen) > 1, "a download comes whole, with its progress")
to.unlink()
for what, opener, words in (("one byte wrong", Answer(DATA[:-1] + b"?" if DATA[-1:] != b"?" else DATA[:-1] + b"!"), ("checksum",)),
                            ("too short", Answer(DATA[:-5]), ("checksum",)), ("too long", Answer(DATA + b"x"), ("checksum",)),
                            ("cut off", Answer(DATA, 300_000), ("Connection reset",)),
                            ("no internet", Answer(b"", urllib.error.URLError("no route")), ("no route",))):
    says(lambda opener=opener: R.fetch(asset, to, opener=opener), *words, what=what)
    check(not to.exists() and not list(to.parent.iterdir()), f"{what}: nothing is left of it")
says(lambda: R.fetch(asset, to, stopped=lambda: True, opener=Answer(DATA)), "Stopped", what="Cancel", kind=R.Stopped)
h = R._OnlyGitHub()
for url, ok in (("https://release-assets.githubusercontent.com/x", True), ("https://github.com/x", True),
                ("http://github.com/x", False), ("https://evilgithub.com/x", False), ("https://github.com.example.com/x", False)):
    try:
        h.redirect_request(R.urllib.request.Request(a.url), None, 302, "", {}, url)
        went = True
    except R.UpdateError:
        went = False
    check(went == ok, f"led on to {url}: {'followed' if ok else 'refused'}")
check("free space" in R.room_problem(tmp, 100, free=399) and R.room_problem(tmp, 100, free=400) == "", "too little space is said first")

# ---------------------------------------------------------------- unpacking
src = release(tmp / "pack" / "AstroProc-1.8.0", "1.8.0", V8)


def pack(folder, to, system):
    if system == "linux":
        with tarfile.open(to, "w:gz") as t:
            t.add(folder, folder.name)
    else:
        with zipfile.ZipFile(to, "w") as z:
            for p in sorted(folder.rglob("*")):
                z.write(p, p.relative_to(folder.parent).as_posix())
    return to


for system in ("linux", "windows"):
    out = tmp / f"out {system}"
    R.unpack(pack(src, tmp / f"{system}.pack", system), out, system)
    check(content(out) == content(src) and not list(tmp.glob("*.unpacking")), f"the {system} file unpacks as it was packed")
m = R.check_unpacked(tmp / "out windows", "1.8.0", SYSTEM)
check(m.version == "1.8.0", "and its list fits")
says(lambda: R.check_unpacked(tmp / "out windows", "1.9.0", SYSTEM), "isn't the release", what="another version inside")
(tmp / "out windows" / "_tools" / "newproc" / "c.py").write_text("damaged", encoding="utf-8")
says(lambda: R.check_unpacked(tmp / "out windows", "1.8.0", SYSTEM), "damaged", what="a damaged file")
(tmp / "out linux" / R.LISTED).unlink()
says(lambda: R.check_unpacked(tmp / "out linux", "1.8.0", SYSTEM), "by hand", what="a release without a list")
with zipfile.ZipFile(tmp / "bad.zip", "w") as z:
    z.writestr("AstroProc/../../evil.txt", "x")
says(lambda: R.unpack(tmp / "bad.zip", tmp / "bad", "windows"), "leaves its folder", what="a zip that reaches out")
with tarfile.open(tmp / "bad.tar.gz", "w:gz") as t:
    link = tarfile.TarInfo("AstroProc/link")
    link.type, link.linkname = tarfile.SYMTYPE, "/etc"
    t.addfile(link)
says(lambda: R.unpack(tmp / "bad.tar.gz", tmp / "bad", "linux"), "link", what="a tar with a link")
(tmp / "half.zip").write_bytes((tmp / "windows.pack").read_bytes()[:200])
says(lambda: R.unpack(tmp / "half.zip", tmp / "bad", "windows"), "unpacked", what="half a zip")
check(not (tmp / "bad").exists() and not (tmp / "evil.txt").exists() and not (tmp.parent / "evil.txt").exists(), "nothing came out of those")

# ---------------------------------------------------------------- the swap
root = ready("whole")
tools = root / "_tools"
before = content(root)
state = R.swap(tools)
after = content(root)
check(state["phase"] == R.DONE and state["changed"] == ["README.md"] and state["set_up"] == ["cometproc"],
      "done: it names the file you changed, and the tool whose libraries changed")
check(all(after[r] == t.encode() for r, t in MINE.items()), "everything of yours is as it was")
want = {**{k: v.encode() for k, v in V8.items()}, "_tools/VERSION": b"1.8.0\n"}
check(all(after[r] == t for r, t in want.items()) and program(root) == b"program 1.8.0", "the new version's files are there")
check(set(after) == {*want, *MINE, R.LISTED, *(k for k in after if k.startswith(PROGRAM))}, "and nothing else")
check((R.work_dir(tools) / "old" / "README.md").read_text(encoding="utf-8") == "my README\n", "your changed README is kept aside")
check(not (R.work_dir(tools) / "old" / "_tools" / "cometproc" / "keep.py").exists(), "a file that is the same in both stays where it is")
check((root / "_tools" / "cometproc" / "gone").is_dir(), "a folder with a file of yours stays")
check(U.look(tools).can and U.look(tools).version == "1.8.0", "the updated copy can update itself again")
state = R.tidy(tools)
check(state["phase"] == R.KEPT and not (R.work_dir(tools) / "new").exists() and R.can_go_back(tools) == "1.7.0", "then the old one is kept for going back")
check(R.recover(tools) == state and R.tidy(tools) == state, "later starts change nothing")

R.go_back(tools)
check(R.read_state(tools)["to"] == "1.7.0" and content(root) == after, "going back is got ready without touching anything")
state = R.swap(tools)
check(state["phase"] == R.DONE and content(root) == before, "going back: every file as before the update, your README too")
R.tidy(tools)
check(R.can_go_back(tools) == "1.8.0", "and the newer one is kept")
R.go_back(tools)
(root / "_tools" / "newproc").write_text("a file where the folder goes", encoding="utf-8")
state = R.swap(tools)
check(state["phase"] == R.FAILED and program(root) == b"program 1.7.0", f"it can't: {state.get('why')}")
R.tidy(tools)
check(R.can_go_back(tools) == "1.8.0", "... and the kept version is still kept")
(root / "_tools" / "newproc").unlink()


# cut short after each step
class Cut(BaseException):
    pass


def cut_after(n):
    left = [n]

    def each(_rel):
        left[0] -= 1
        if left[0] < 0:
            raise Cut
    return each


steps = []
R.swap(ready("count") / "_tools", steps.append)
bad = []
for n in range(len(steps)):
    root = ready(f"cut{n}")
    was = content(root)
    try:
        R.swap(root / "_tools", cut_after(n))
    except Cut:
        pass
    if not R.program_inside(root, SYSTEM).is_file():
        bad.append((n, "no program"))
    state = R.recover(root / "_tools")
    good = content(root) == (was if n < len(steps) - 1 else after)
    if not good or state["phase"] != (R.FAILED if n < len(steps) - 1 else R.DONE) or R.recover(root / "_tools") != state:
        bad.append((n, state))
check(len(steps) > 8 and not bad, f"cut short after each of its {len(steps)} steps: put back, or finished after the last {bad[:2]}")

# a file that can't be moved
root = ready("busy")
was, move = content(root), R._move


def refuse(a, b):
    if a.name == "c.py" and "_update" in a.parts:
        raise PermissionError(13, "in use", str(a))
    move(a, b)


R._move = refuse
state = R.swap(root / "_tools")
R._move = move
check(state["phase"] == R.FAILED and "c.py" in state["why"] and content(root) == was, f"a file in use: put back. {state['why']}")
check(R.tidy(root / "_tools") == {} and R.can_go_back(root / "_tools") == "" and R.read_state(root / "_tools") == {}, "then it's as if nothing had been")

# what stands in the way is said before anything moves
root = ready("folder there")
(root / "_tools" / "newproc" / "c.py").mkdir(parents=True)
says(lambda: R.plan(root, R.work_dir(root / "_tools") / "new"), "folder where", what="a folder where a file goes")
root = ready("unknown file there")
(root / "_tools" / "newproc").mkdir()
(root / "_tools" / "newproc" / "c.py").write_text("mine", encoding="utf-8")
state = R.swap(root / "_tools")
check(state["phase"] == R.DONE and "_tools/newproc/c.py" in state["changed"]
      and (R.work_dir(root / "_tools") / "old" / "_tools" / "newproc" / "c.py").read_text(encoding="utf-8") == "mine",
      "a file of yours with a new file's name is kept aside and named")
root = ready("link")
elsewhere = tmp / "elsewhere"
shutil.move(str(root / "_tools" / "cometproc"), str(elsewhere))
try:
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(root / "_tools" / "cometproc"), str(elsewhere)], check=True, capture_output=True)
    else:
        (root / "_tools" / "cometproc").symlink_to(elsewhere, target_is_directory=True)
except (OSError, subprocess.SubprocessError):
    print("SKIP: a link can't be made here")
else:
    was = content(elsewhere)
    state = R.swap(root / "_tools")
    check(state["phase"] == R.FAILED and "link" in state["why"] and content(elsewhere) == was, "a linked folder isn't gone into")

# ---------------------------------------------------------------- from GitHub's file to the new window
root = installed("start to end")
tools = root / "_tools"
packed = pack(src, tmp / R.asset_name("1.8.0", SYSTEM), "linux" if SYSTEM == "linux" else "windows").read_bytes()
real = R.Asset("1.8.0", R.asset_name("1.8.0", SYSTEM), a.url, len(packed), hashlib.sha256(packed).hexdigest())
unpack, starts, was = R.unpack, R.starts, content(root)
if SYSTEM == "macos":                               # (a made-up zip here, not ditto's)
    R.unpack = lambda archive, into, system: unpack(archive, into, "windows")


class Kernel:
    """Windows' error mode, on another system."""
    mode = 0

    def GetErrorMode(self):  # noqa: N802 (Windows' name)
        return self.mode

    def SetErrorMode(self, mode):  # noqa: N802
        self.mode = mode


# Windows' boxes are on here, as on an ordinary computer (GitHub's have them off): the made-up program, which Windows can't
# load, would show one and wait for a click (#1598)
k = ctypes.windll.kernel32 if os.name == "nt" else Kernel()
k.SetErrorMode(0)
says(lambda: R.prepare(U.look(tools), real, opener=Answer(packed)), "doesn't start", what="a program that doesn't start here")
if os.name != "nt":
    ctypes.windll, platform, sys.platform = types.SimpleNamespace(kernel32=k), sys.platform, "win32"
try:
    with R.no_error_boxes():
        inside = k.GetErrorMode()
    try:
        with R.no_error_boxes():
            raise OSError
    except OSError:
        pass
finally:
    if os.name != "nt":
        sys.platform = platform
        del ctypes.windll
check(inside & R.NO_BOXES == R.NO_BOXES and k.GetErrorMode() == 0, "Windows shows no box of its own meanwhile, and may again afterwards")
check(content(root) == was and R.read_state(tools) == {} and not (R.work_dir(tools) / "new").exists(), "... and nothing has changed")
R.starts = lambda *a, **k: ""
said = []
state = R.prepare(U.look(tools), real, opener=Answer(packed), say=said.append)
check(state["phase"] == R.READY and state["to"] == "1.8.0" and content(root) == was and len(said) == 3, "got ready, with the running copy untouched")
argv, cwd = R.finish_command(tools, [11, 12])
check(Path(argv[0]) == R.program_inside(R.work_dir(tools) / "new", SYSTEM) and argv[1:] == [R.FINISH, str(tools), "11", "12"] and cwd == root,
      "the new program finishes it")
started, waited = [], []


def alive(pid):
    waited.append(pid)
    return len(waited) < 5


code = R.finish(argv[1:], alive, lambda cmd, **kw: started.append((cmd, kw)))
check(code == 0 and program(root) == b"program 1.8.0" and R.read_state(tools)["phase"] == R.DONE and len(waited) >= 5,
      "it waits for the old one to end, then swaps")
check(started and str(root) in started[0][0][-1] and started[0][1]["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
      and "_update" not in started[0][0][-1], "and starts AstroProc from its usual place")
R.tidy(tools)
R.go_back(tools)
code = R.finish([R.FINISH, str(tools), "11"], lambda pid: True, lambda cmd, **kw: started.append((cmd, kw)), timeout_s=0.3)
check(code == 1 and "still running" in R.read_state(tools)["why"] and program(root) == b"program 1.8.0" and len(started) == 2,
      "AstroProc didn't close: nothing is swapped, and it starts again")

# AstroProc opened twice, or once more while the swap goes on: one process does it, and nobody else touches anything
R.tidy(tools)
R.go_back(tools)
at_it, before, was = R.work_dir(tools) / R.AT_IT, content(root), R.read_state(tools)
other = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
at_it.write_text(str(other.pid), encoding="utf-8")
check(R.being_finished(tools), "another process is at it")
code = R.finish([R.FINISH, str(tools), "11"], lambda pid: False, lambda cmd, **kw: started.append((cmd, kw)))
check(code == 0 and content(root) == before and R.read_state(tools) == was and len(started) == 2 and at_it.exists(),
      "... so a second one leaves everything to it")
os.utime(at_it, (0, 0))
check(not R.being_finished(tools), "... unless that was long ago (its number may be another program's by now)")
at_it.write_text("", encoding="utf-8")
check(R.being_finished(tools), "one that has only just begun counts")
at_it.write_text(str(other.pid), encoding="utf-8")
other.communicate(b"\n")
check(not R.being_finished(tools), "one that has ended doesn't")
code = R.finish([R.FINISH, str(tools), "11"], lambda pid: False, lambda cmd, **kw: started.append((cmd, kw)))
check(code == 0 and R.read_state(tools)["phase"] == R.DONE and not at_it.exists() and len(started) == 3, "... and is taken over from")
R.unpack, R.starts = unpack, starts
check(R.read_state(tmp) == {}, "no update here: no state")
(R.work_dir(tools) / R.STATE).write_text("{half", encoding="utf-8")
check(R.read_state(tools) == {} and R.recover(tools) == {}, "a state that can't be read: none")
json.dumps(state)

shutil.rmtree(tmp, ignore_errors=True)
print("\nALL OK" if not fails else f"\n{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
