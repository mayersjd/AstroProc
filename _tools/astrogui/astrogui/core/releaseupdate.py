"""Update a release's download in place, and go back (#1280). No Qt.

  1. fetch      the new release's file for this system, from this repository's releases only, over HTTPS; its size and
                SHA-256 have to be what GitHub says they are
  2. unpack     beside the old copy, in `_tools/_update/new`; its own list of files has to fit, and its program has to
                start (`--selftest`)
  3. finish     with AstroProc closed, the new program (from `new`) puts the old release's files aside in
                `_tools/_update/old`, moves the new ones into place, its own program last, and starts it

Only files on the old release's list are taken away, and only files on the new one's are put in. Everything else in the
AstroProc folder, which may hold the photo library, isn't looked at. A file of the release that you changed is put aside
like the others, and named afterwards.

`state.json` says how far it got. The steps are written down before the first file is moved, and each can be seen on the
disk: so a swap that was cut short (a power cut) is undone at the next start, or finished when only the last word was
missing. The program at the top is replaced in one step and last, so there is always one that starts. (macOS: its
folder is renamed away and the new one renamed in, two steps.)

Going back is the same swap with `old` as the new one. One old copy is kept.
"""
from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from . import updating as U
from .discovery import _child_env
from .paths import CREATE_NO_WINDOW

WORK = "_update"                        # in _tools, where no tool looks for photos
STATE = "state.json"
READY, SWAPPING, DONE, FAILED, KEPT = "ready", "swapping", "done", "failed", "kept"
FROM = "https://github.com/mayersjd/AstroProc/releases/download/"
HOSTS = re.compile(r"(?:[\w-]+\.)*(?:github\.com|githubusercontent\.com)")
SPACE = 4.0                             # free space needed: this many times the file (it, unpacked, and the old copy)
LISTED = f"_tools/{U.MANIFEST}"
FINISH = "--finish-update"              # the new program's option for step 3
SELFTEST_TIMEOUT_S = 180
_JUNCTION = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)
READ_TIMEOUT_S = 30.0
BUSY = "busy"           # never written: what a start sees while another process puts an update in place
TRY_S = 20              # a new version that a start handed over to has begun by then
AT_IT = "at-it"         # in the update's folder: the process that puts it in place now
AT_IT_S = 300           # after so long it isn't at it any more, whatever its number belongs to now


class UpdateError(Exception):
    """Why an update stopped, as a sentence for the window. Nothing of the running copy has changed."""


class Stopped(UpdateError):
    """The person pressed Cancel."""


def work_dir(tools_dir: Path) -> Path:
    return Path(tools_dir) / WORK


# ------------------------------------------------------------------------------------ 1. the file
@dataclass(frozen=True)
class Asset:
    version: str
    name: str
    url: str
    size: int
    sha256: str


def asset_name(version: str, system: str) -> str:
    return f"AstroProc-{version}-{system}." + ("tar.gz" if system == "linux" else "zip")


def asset_for(answer: dict, system: str) -> Asset:
    """This system's file in GitHub's answer about a release; UpdateError when it isn't there or can't be checked."""
    version = str(answer.get("tag_name") or "").lstrip("v")
    want = asset_name(version, system)
    a = next((x for x in answer.get("assets") or [] if isinstance(x, dict) and x.get("name") == want), None)
    if a is None:
        raise UpdateError(f"AstroProc {version} has no download for this system ({want}).")
    digest, url, size = str(a.get("digest") or ""), str(a.get("browser_download_url") or ""), a.get("size")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest) or not isinstance(size, int) or size <= 0:
        raise UpdateError("GitHub gives no checksum for the download, so it can't be checked.")
    if url != f"{FROM}{urllib.parse.quote(str(answer['tag_name']))}/{want}":
        raise UpdateError("The download isn't where this repository's releases are.")
    return Asset(version, want, url, size, digest[7:])


class _OnlyGitHub(urllib.request.HTTPRedirectHandler):
    """GitHub hands a release's file over from another of its own addresses; anywhere else is refused."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urllib.parse.urlsplit(newurl)
        if u.scheme != "https" or not HOSTS.fullmatch(u.hostname or ""):
            raise UpdateError("The download led away from GitHub, so it was stopped.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _opener():
    return urllib.request.build_opener(_OnlyGitHub())


def fetch(asset: Asset, to: Path, progress: Callable[[int, int], None] | None = None,
          stopped: Callable[[], bool] = lambda: False, opener=None) -> Path:
    """Download a release's file to `to` and check it. UpdateError when it doesn't come whole and right; what came is
    deleted then."""
    to.parent.mkdir(parents=True, exist_ok=True)
    part = to.with_name(to.name + ".part")
    h, n = hashlib.sha256(), 0
    try:
        req = urllib.request.Request(asset.url, headers={"User-Agent": "AstroProc-update", "Accept": "application/octet-stream"})
        with (opener or _opener()).open(req, timeout=READ_TIMEOUT_S) as r, open(part, "wb") as f:
            while block := r.read(1 << 18):
                if stopped():
                    raise Stopped("Stopped. Nothing was changed.")
                n += len(block)
                if n > asset.size:
                    break
                h.update(block)
                f.write(block)
                if progress:
                    progress(n, asset.size)
        if n != asset.size or h.hexdigest() != asset.sha256:
            raise UpdateError("The download didn't come through whole (its size or checksum is wrong). Try again.")
        os.replace(part, to)
        return to
    except UpdateError:
        raise
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise UpdateError(_why(e, "The download stopped")) from e
    finally:
        part.unlink(missing_ok=True)


def _why(e: Exception, what: str) -> str:
    if isinstance(e, OSError) and e.errno == errno.ENOSPC:
        return f"{what}: the disk is full."
    if isinstance(e, PermissionError):
        return f"{what}: {Path(str(e.filename)).name if e.filename else 'a file'} can't be written. Is it open in another program?"
    reason = getattr(e, "reason", None) or getattr(e, "strerror", None) or e
    return f"{what}: {reason}."


def room_problem(tools_dir: Path, size: int, free: int | None = None) -> str:
    """Why an update can't start here (no space, a folder that can't be written), or ""."""
    try:
        free = shutil.disk_usage(tools_dir).free if free is None else free
        if free < SPACE * size:
            return (f"The update needs about {SPACE * size / 1e6:.0f} MB of free space beside AstroProc; there are "
                    f"{free / 1e6:.0f} MB.")
        probe = work_dir(tools_dir) / "probe"
        probe.parent.mkdir(exist_ok=True)
        probe.write_bytes(b"")
        probe.unlink()
    except OSError as e:
        return _why(e, "The AstroProc folder can't be written")
    return ""


# ------------------------------------------------------------------------------------ 2. unpacked, and tried
def unpack(archive: Path, into: Path, system: str) -> None:
    """A release's file unpacked, without the folder that it holds everything in. UpdateError for a name that would
    leave the folder."""
    whole = into.with_name(into.name + ".unpacking")
    _clear(whole)
    whole.mkdir(parents=True)
    try:
        if system == "macos":               # ditto keeps the app's links and signature as they were packed
            subprocess.run(["ditto", "-x", "-k", str(archive), str(whole)], check=True, capture_output=True)
        elif system == "linux":
            _unpack_tar(archive, whole)
        else:
            _unpack_zip(archive, whole)
        inside = list(whole.iterdir())
        if len(inside) != 1 or not inside[0].is_dir():
            raise UpdateError("The download isn't laid out as a release is.")
        _clear(into)
        os.replace(inside[0], into)
    except UpdateError:
        raise
    except (OSError, ValueError, zipfile.BadZipFile, tarfile.TarError, subprocess.SubprocessError) as e:
        raise UpdateError(_why(e, "The download can't be unpacked")) from e
    finally:
        _clear(whole)


def _checked(name: str) -> str:
    if not U.safe_path(name.rstrip("/")):
        raise UpdateError("The download holds a file whose name leaves its folder.")
    return name


def _unpack_zip(archive: Path, to: Path) -> None:
    with zipfile.ZipFile(archive) as z:
        for i in z.infolist():
            _checked(i.filename)
        z.extractall(to)


def _unpack_tar(archive: Path, to: Path) -> None:
    with tarfile.open(archive, "r:gz") as t:
        members = t.getmembers()
        for m in members:
            _checked(m.name)
            if not (m.isfile() or m.isdir()):
                raise UpdateError("The download holds a link, which no release has.")
        for m in members:
            t.extract(m, to, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))


def check_unpacked(new: Path, version: str, system: str) -> U.Manifest:
    """The unpacked release's list, when everything on it is there as it should be."""
    try:
        m = U.read_manifest((new / LISTED).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        m = None
    if m is None:
        raise UpdateError(f"AstroProc {version} has no list of its files, so it can't be put in place. Install it by hand.")
    if m.version != version or m.system != system or not (new / m.program).exists():
        raise UpdateError("The download isn't the release that it says it is.")
    missing = [p for p in m.files if not (new / p).is_file()]
    if missing or U.edited(new, m):
        raise UpdateError("Files of the download are missing or damaged. Try again.")
    return m


def program_inside(top: Path, system: str) -> Path:
    """The file that runs: the program, or the one inside macOS's bundle."""
    p = top / U.PROGRAMS[system]
    return p / "Contents" / "MacOS" / "AstroProc" if system == "macos" else p


def fresh_env() -> dict:
    """The environment for another copy of the program: without what PyInstaller set for this one, or it would use this
    one's unpacked files."""
    return {**_child_env(), "PYINSTALLER_RESET_ENVIRONMENT": "1"}


NO_BOXES = 0x0001 | 0x0002 | 0x8000     # SEM_FAILCRITICALERRORS, SEM_NOGPFAULTERRORBOX, SEM_NOOPENFILEERRORBOX


@contextmanager
def no_error_boxes() -> Iterator[None]:
    """Windows shows a box for a program that it can't load ("Unsupported 16-Bit Application"), and starting that program
    then waits for a click, whatever the time limit. In here it is an ordinary error, for what is started too, which
    inherits the setting (#1598)."""
    if not sys.platform.startswith("win"):
        yield
        return
    import ctypes
    k = ctypes.windll.kernel32
    before = k.GetErrorMode()
    k.SetErrorMode(before | NO_BOXES)
    try:
        yield
    finally:
        k.SetErrorMode(before)


def starts(new: Path, system: str, timeout: float = SELFTEST_TIMEOUT_S, env: dict | None = None) -> str:
    """Whether the new program opens its window on this computer: "" when it does, else what it said."""
    report = new.parent / "selftest.txt"
    report.unlink(missing_ok=True)
    try:
        with no_error_boxes():
            subprocess.run([str(program_inside(new, system)), "--selftest", str(report)], cwd=new, env=env or fresh_env(),
                           timeout=timeout, capture_output=True, stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
        said = report.read_text(encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError) as e:
        return _why(e, "It didn't start") if isinstance(e, OSError) else "It didn't answer in time."
    finally:
        try:
            report.unlink(missing_ok=True)
        except OSError:
            pass
    return "" if "selftest ok" in said else said.strip()[-400:]


def prepare(copy: U.Copy, asset: Asset, progress=None, stopped=lambda: False, opener=None, env=None, say=lambda s: None) -> dict:
    """Steps 1 and 2: the state that says the swap is ready. The running copy isn't touched."""
    tools, system = copy.root / "_tools", copy.release.system
    why = room_problem(tools, asset.size)
    if why:
        raise UpdateError(why)
    work = work_dir(tools)
    archive, new = work / asset.name, work / "new"
    try:
        say("Downloading")
        fetch(asset, archive, progress, stopped, opener)
        say("Unpacking")
        unpack(archive, new, system)
        check_unpacked(new, asset.version, system)
        if stopped():
            raise Stopped("Stopped. Nothing was changed.")
        say("Trying the new version")
        said = starts(new, system, env=env)
        if said:
            raise UpdateError(f"The new AstroProc doesn't start on this computer, so it wasn't put in place.\n{said}")
        plan(copy.root, new)                # (so that what stands in the way is said now, not after closing)
        return _write(tools, {"phase": READY, "from": copy.version, "to": asset.version, "system": system})
    except BaseException:
        _clear(new)
        raise
    finally:
        archive.unlink(missing_ok=True)


# ------------------------------------------------------------------------------------ 3. the swap
def _state_file(tools: Path) -> Path:
    return work_dir(tools) / STATE


def read_state(tools_dir: Path) -> dict:
    """How far an update of this copy is; {} without one."""
    try:
        d = json.loads(_state_file(Path(tools_dir)).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    ok = isinstance(d, dict) and d.get("system") in U.PROGRAMS and all(isinstance(d.get(k), str) for k in ("phase", "from", "to"))
    return d if ok else {}


def _write(tools: Path, state: dict) -> dict:
    f = _state_file(tools)
    f.parent.mkdir(exist_ok=True)
    tmp = f.with_name(f.name + ".new")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(state, fh, indent=1)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, f)
    return state


def _manifest(top: Path) -> U.Manifest:
    try:
        m = U.read_manifest((top / LISTED).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        m = None
    if m is None:
        raise UpdateError("The list of a release's files can't be read.")
    return m


def is_link(p: Path) -> bool:
    """A symbolic link, or a Windows directory junction."""
    try:
        st = os.lstat(p)
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode) or getattr(st, "st_reparse_tag", 0) == _JUNCTION


def _has_link(root: Path, rel: str, seen: dict[str, bool]) -> bool:
    """Whether a folder on the way to a file is a link: what is behind it may be anywhere. (A folder that OneDrive keeps
    isn't one.)"""
    parts = PurePosixPath(rel).parts[:-1]
    for i in range(1, len(parts) + 1):
        key = "/".join(parts[:i])
        if key not in seen:
            seen[key] = is_link(root / key)
        if seen[key]:
            return True
    return False


def plan(root: Path, new: Path) -> dict:
    """What the swap does: {"aside": files put aside, "place": files put in, "changed": the ones put aside that aren't as
    the old release had them}. UpdateError when something stands in the way. Moves nothing."""
    have, want = _manifest(root), _manifest(new)
    aside, place, changed, seen = [], [], [], {}
    for rel in sorted({*have.files, *want.files, LISTED}):
        dest, src = root / rel, new / rel
        if _has_link(root, rel, seen):
            raise UpdateError(f"{rel.rsplit('/', 1)[0]} in the AstroProc folder is a link to another place.")
        if dest.is_dir():
            raise UpdateError(f"There is a folder where the new version has the file {rel}. Move it, then try again.")
        there = dest.is_file()
        now = U.sha256(dest) if there and rel != LISTED else ""
        goal = want.files.get(rel)
        if there and goal and now == goal and not (src.is_file() and U.sha256(src) != goal):
            continue                                    # the same in both
        if there:
            aside.append(rel)
            if rel != LISTED and now != have.files.get(rel):
                changed.append(rel)
        if goal or rel == LISTED:
            if not src.is_file():
                raise UpdateError(f"{rel} of the other version is missing.")
            place.append(rel)
    if not (new / want.program).exists():
        raise UpdateError(f"{want.program} of the other version is missing.")
    return {"aside": aside, "place": place, "changed": changed}


def swap(tools_dir: Path, after_each: Callable[[str], None] = lambda rel: None) -> dict:
    """Put the version in `new` in place, the old one in `old`. AstroProc has to be closed. When anything goes wrong,
    everything is put back and the state says why. after_each: for the tests."""
    tools = Path(tools_dir)
    root, work, state = tools.parent, work_dir(tools), read_state(tools)
    new, old = work / "new", work / "old"
    if state.get("phase") != READY:
        raise UpdateError("There is no update to finish.")
    try:
        todo = plan(root, new)
        _clear(old)
        old.mkdir()
        state = _write(tools, {**state, "phase": SWAPPING, "aside": todo["aside"], "place": todo["place"]})
        for rel in todo["aside"]:
            _move(root / rel, old / rel)
            after_each(rel)
        for rel in todo["place"]:
            _move(new / rel, root / rel)
            after_each(rel)
        _program_in(root, new, old, state["system"])
        after_each(U.PROGRAMS[state["system"]])
    except (UpdateError, OSError) as e:
        why = str(e) if isinstance(e, UpdateError) else _why(e, "The new version couldn't be put in place")
        if state["phase"] == SWAPPING:
            undo(tools, why)
        else:
            _write(tools, {**state, "phase": FAILED, "why": why})
        return read_state(tools)
    _empty_folders(root, todo["aside"])
    locks = sorted({p.split("/")[1] for p in todo["aside"] + todo["place"] if re.fullmatch(r"_tools/[^/]+/requirements\.lock", p)})
    return _write(tools, {"phase": DONE, "from": state["from"], "to": state["to"], "system": state["system"],
                          "changed": todo["changed"], "set_up": locks})


def _move(a: Path, b: Path) -> None:
    b.parent.mkdir(parents=True, exist_ok=True)
    for wait in (0.1, 0.3, 1.0, 0.0):       # Windows: a virus scanner may have a file open for a moment
        try:
            os.replace(a, b)
            return
        except PermissionError:
            if not wait:
                raise
            time.sleep(wait)


def _program_in(root: Path, new: Path, old: Path, system: str) -> None:
    """The new program at the top in place of the old one, which goes to `old`. `new` keeps its own: it is running."""
    name = U.PROGRAMS[system]
    here, tmp = root / name, root / (name + ".new")
    _clear(tmp)
    if system == "macos":
        shutil.copytree(new / name, tmp, symlinks=True)
        os.replace(here, old / name)
    else:
        shutil.copy2(new / name, tmp)
        shutil.copy2(here, old / name)
    _move(tmp, here)


def _same_program(a: Path, b: Path) -> bool:
    try:
        return U.sha256(a) == U.sha256(b)
    except OSError:
        return False


def undo(tools_dir: Path, why: str) -> dict:
    """Put a swap back that didn't get to its end, from what is on the disk; the state says `why`."""
    tools = Path(tools_dir)
    root, work, state = tools.parent, work_dir(tools), read_state(tools)
    new, old, system = work / "new", work / "old", state["system"]
    name = U.PROGRAMS[system]
    if (old / name).exists() and not _same_program(program_inside(root, system), program_inside(old, system)):
        if system == "macos":
            _clear(root / name)
        os.replace(old / name, root / name)
    _clear(root / (name + ".new"))
    for rel in reversed(state.get("place") or []):
        if not (new / rel).exists() and (root / rel).exists():
            _move(root / rel, new / rel)
    for rel in reversed(state.get("aside") or []):
        if (old / rel).exists():
            _move(old / rel, root / rel)
    _empty_folders(root, state.get("place") or [])
    _clear(old)
    return _write(tools, {**{k: v for k, v in state.items() if k not in ("aside", "place")}, "phase": FAILED, "why": why})


def recover(tools_dir: Path) -> dict:
    """At a start: a swap that was cut short is finished when every file had been moved, else put back."""
    tools = Path(tools_dir)
    root, work, state = tools.parent, work_dir(tools), read_state(tools)
    if state.get("phase") != SWAPPING:
        return state
    new, old, system = work / "new", work / "old", state["system"]
    done = (all((old / r).exists() for r in state.get("aside") or [])
            and all(not (new / r).exists() and (root / r).exists() for r in state.get("place") or [])
            and _same_program(program_inside(root, system), program_inside(new, system)))
    if done:
        locks = sorted({p.split("/")[1] for p in state["aside"] + state["place"] if p.endswith("/requirements.lock")})
        have = _manifest(old)
        changed = [r for r in state["aside"] if r != LISTED and U.sha256(old / r) != have.files.get(r)]
        return _write(tools, {"phase": DONE, "from": state["from"], "to": state["to"], "system": system,
                              "changed": changed, "set_up": locks})
    return undo(tools, "The update was cut short, so the version from before was put back. You can try again.")


def at_start(tools_dir: Path) -> dict:
    """What a start has to do about an update, before the window opens: put a cut-short swap right, and say (phase READY)
    that one waits to be finished. One that was tried and is still waiting didn't work: it isn't tried for ever.
    Phase BUSY: another process is about to put it in place, or at it, and opens AstroProc when it is done."""
    tools = Path(tools_dir)
    if being_finished(tools):
        return {"phase": BUSY}
    state = recover(tools)
    if state.get("phase") != READY:
        return state
    if tried := state.get("tried"):
        if 0 <= time.time() - tried < TRY_S:                            # opened twice: the first one's is on its way
            return {"phase": BUSY}
        return _write(tools, {**state, "phase": FAILED, "why": "The new version didn't finish putting itself in place."})
    _write(tools, {**state, "tried": time.time()})
    return state


def tidy(tools_dir: Path) -> dict:
    """After an update was shown to have worked, or not: the unpacked copy goes; the old one stays for going back."""
    tools = Path(tools_dir)
    state = read_state(tools)
    if state.get("phase") == DONE:
        state = _write(tools, {k: v for k, v in state.items() if k not in ("changed", "set_up")} | {"phase": KEPT})
    elif state.get("phase") == FAILED:
        if state.get("back") and (work_dir(tools) / "new" / LISTED).is_file():      # the kept version stays kept
            _clear(work_dir(tools) / "old")
            os.replace(work_dir(tools) / "new", work_dir(tools) / "old")
            return _write(tools, {"phase": KEPT, "from": state["to"], "to": state["from"], "system": state["system"]})
        _clear(work_dir(tools) / "old")
        _state_file(tools).unlink(missing_ok=True)
        state = {}
    if state.get("phase") != READY:
        _clear(work_dir(tools) / "new")
    return state


def can_go_back(tools_dir: Path) -> str:
    """The version that is kept beside this one, or ""."""
    state = read_state(Path(tools_dir))
    old = work_dir(Path(tools_dir)) / "old"
    return state["from"] if state.get("phase") in (DONE, KEPT) and (old / LISTED).is_file() else ""


def go_back(tools_dir: Path) -> dict:
    """Get the kept version ready to be swapped in again, as an update is; UpdateError when it can't be."""
    tools = Path(tools_dir)
    state, work = read_state(tools), work_dir(tools)
    if not can_go_back(tools):
        raise UpdateError("No earlier version is kept here.")
    plan(tools.parent, work / "old")
    _clear(work / "new")
    os.replace(work / "old", work / "new")
    return _write(tools, {"phase": READY, "from": state["to"], "to": state["from"], "system": state["system"],
                          "back": True})


def _clear(p: Path) -> None:
    """Delete one of the update's own files or folders, a program that is just ending included, or leave it for the
    next start."""
    if p.is_symlink() or p.is_file():
        p.unlink(missing_ok=True)
    elif p.is_dir():
        shutil.rmtree(p, ignore_errors=True)


def _empty_folders(root: Path, files: list[str]) -> None:
    """The folders that files were moved out of, when nothing at all is left in them."""
    for d in sorted({p for f in files for p in PurePosixPath(f).parents if str(p) != "."}, key=lambda p: -len(p.parts)):
        try:
            (root / d).rmdir()
        except OSError:
            pass


# ------------------------------------------------------------------------------------ the new program's part
def finish_command(tools_dir: Path, pids: list[int]) -> tuple[list[str], Path]:
    """(the command that finishes a ready update once these processes have ended, its folder). It is the new version's
    own program, or, going back, the old one's."""
    tools = Path(tools_dir)
    new = work_dir(tools) / "new"
    return [str(program_inside(new, read_state(tools)["system"])), FINISH, str(tools), *map(str, pids)], tools.parent


def finish(argv: list[str], running: Callable[[int], bool] | None = None, start=subprocess.Popen, timeout_s: float = 60.0) -> int:
    """`AstroProc --finish-update TOOLS PID...`: wait until these have ended, swap, and start AstroProc again, whichever
    version is there now. It shows nothing: the window that starts says how it went. When another process is at it
    already (AstroProc opened twice), that one does it."""
    tools = Path(argv[1])
    system = read_state(tools).get("system") or U.this_system()
    alive, end = running or _running, time.monotonic() + timeout_s
    if not _claim(tools):
        return 0
    code = 0
    try:
        while any(alive(int(p)) for p in argv[2:]) and time.monotonic() < end:
            time.sleep(0.2)
        if any(alive(int(p)) for p in argv[2:]):
            raise UpdateError("AstroProc was still running, so the update wasn't put in place.")
        code = 0 if swap(tools)["phase"] == DONE else 1
    except (UpdateError, OSError) as e:
        code = 1
        try:
            _write(tools, {**read_state(tools), "phase": FAILED, "why": str(e)})
        except OSError:
            pass
    finally:
        (work_dir(tools) / AT_IT).unlink(missing_ok=True)
    if os.environ.get("ASTROGUI_NO_OPEN"):                              # the tests: nothing is opened
        return code
    top = program_inside(tools.parent, system)
    start(["open", str(tools.parent / U.PROGRAMS[system])] if system == "macos" else [str(top)], cwd=str(tools.parent), env=fresh_env(),
          **({"creationflags": 0x00000008 | 0x00000200} if os.name == "nt" else {"start_new_session": True}))
    return code


def being_finished(tools_dir: Path) -> bool:
    """Whether another process is putting an update in place right now: nothing here may be touched, or opened."""
    lock = work_dir(tools_dir) / AT_IT
    try:
        age, text = time.time() - lock.stat().st_mtime, lock.read_text(encoding="utf-8")
    except OSError:
        return False
    if not text.strip().isdigit():
        return age < 10                                                 # just made, and not written yet
    return age < AT_IT_S and int(text) != os.getpid() and _running(int(text))


def _claim(tools: Path) -> bool:
    """Say that this process puts the update in place; False when another one does."""
    if being_finished(tools):
        return False
    lock = work_dir(tools) / AT_IT
    try:
        lock.unlink(missing_ok=True)                                    # (left by one that was cut short)
        with open(lock, "x", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except FileExistsError:
        return False
    except OSError:
        pass                                                            # (the swap itself says what is wrong)
    return True


def _running(pid: int) -> bool:
    if sys.platform.startswith("win"):
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x00100000, False, pid)                       # SYNCHRONIZE
        if not h:
            return False
        try:
            return k.WaitForSingleObject(ctypes.c_void_p(h), 0) == 0x102        # WAIT_TIMEOUT
        finally:
            k.CloseHandle(ctypes.c_void_p(h))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True
