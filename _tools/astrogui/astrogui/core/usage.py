"""CPU and memory use of the running tool and its workers, for the status bar (#227). Qt-free.

A UsageMeter is asked every few seconds for the use of one process tree: the tool's process and every
process under it (its worker processes, and on Windows the real Python behind a .venv launcher). CPU is
the share of the whole computer, all cores together, since the meter last looked; memory is the resident
memory of all of them added up. It needs psutil; without it (an AstroProc set up before #227) sample()
returns None and nothing is shown.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from .runs import human_size

try:
    import psutil
except ImportError:          # an older environment: the status bar just shows no use
    psutil = None


@dataclass
class Usage:
    cpu: float          # percent of the whole computer, 0 to 100
    memory: int         # bytes, resident, added up over the processes
    processes: int      # the tool's process and its workers
    cores: int          # logical cores
    total_memory: int   # the computer's memory, bytes

    def text(self) -> str:
        return f"CPU {self.cpu:.0f} %  ·  Memory {human_size(self.memory)}"

    def tooltip(self) -> str:
        workers = self.processes - 1
        who = "The running tool" + (f" and its {workers} worker process{'es' if workers != 1 else ''}"
                                    if workers > 0 else "")
        return (f"{who}: {self.cpu:.0f} % of this computer's CPU ({self.cores} cores), and "
                f"{human_size(self.memory)} of its {human_size(self.total_memory)} of memory.")


def _exe(p) -> str:
    try:
        return p.exe()
    except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
        return ""


def _name(p) -> str:
    try:
        return p.name().lower()
    except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
        return ""


def available() -> bool:
    return psutil is not None


# Windows' helpers that run beside a program rather than as its work: the console host each console program
# gets, and a virtual environment's python.exe, which only starts the real Python as its child. They are
# measured with the rest but not counted as worker processes (#227: 2 workers showed as 4 on Windows). So is
# the Python launcher (py.exe) that AstroProc starts a tool with when it has no .venv.
HELPERS = {"conhost.exe"}
LAUNCHERS = {"py.exe", "pyw.exe"}     # Windows' Python launcher: it starts the Python it picks as its one child


def _cmd(p) -> list[str]:
    try:
        return p.cmdline()
    except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
        return []


def passes_on(cmd: list[str], child_cmd: list[str]) -> bool:
    """Does a process with this command only start its one child with the same arguments, as a launcher does?
    A venv's python.exe and py.exe start the real Python with what they were given (py.exe drops its own
    -3.13 first), whatever the launcher is called or wherever it lives (#850); a worker is started with other
    arguments."""
    rest = child_cmd[1:]
    return bool(rest) and len(cmd) > len(rest) and cmd[-len(rest):] == rest


def is_helper(name: str, exe: str = "", children: int = 0, cmd: list[str] | None = None,
              child_cmd: list[str] | None = None) -> bool:
    """Is this process one of Windows' helpers (HELPERS, or a launcher starting its one child)?"""
    if name.lower() in HELPERS or (name.lower() in LAUNCHERS and children == 1):
        return True
    if children == 1 and cmd and child_cmd and passes_on(cmd, child_cmd):
        return True
    if children == 1 and name.lower() in ("python.exe", "pythonw.exe") and exe:
        scripts = os.path.dirname(exe)
        return os.path.basename(scripts).lower() == "scripts" and os.path.isfile(
            os.path.join(os.path.dirname(scripts), "pyvenv.cfg"))
    return False


class UsageMeter:
    """Keeps each process it has seen, since psutil measures CPU between two looks at the same one."""

    def __init__(self):
        self._procs: dict[int, object] = {}
        self._root: int | None = None

    def reset(self) -> None:
        self._procs.clear()
        self._root = None

    def _proc(self, pid: int):
        p = self._procs.get(pid)
        if p is None:
            p = psutil.Process(pid)
            p.cpu_percent(None)          # the first look starts the clock: it always says 0
            self._procs[pid] = p
        return p

    def sample(self, pid: int | None) -> Usage | None:
        """The use of `pid` and everything under it since the last sample; None without psutil, without a
        pid, or when the process has ended."""
        if psutil is None or not pid:
            return None
        if pid != self._root:            # a new run, or the next command of the same run
            self.reset()
            self._root = pid
        try:
            root = self._proc(pid)
            tree = [root] + root.children(recursive=True)
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            return None
        cpu = 0.0
        mem = n = 0
        alive = set()
        for p in tree:
            try:
                p = self._proc(p.pid)
                cpu += p.cpu_percent(None)
                mem += p.memory_info().rss
                # a console program's console host is its child too (py.exe's, seen on Windows CI, #850): not
                # one that the launcher starts, so it doesn't count against "its one child"
                kids = [k for k in p.children() if _name(k) not in HELPERS] if os.name == "nt" else []
                helper = os.name == "nt" and is_helper(p.name(), _exe(p), len(kids), _cmd(p),
                                                       _cmd(kids[0]) if len(kids) == 1 else None)
            except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                continue
            alive.add(p.pid)
            n += not helper
        for gone in set(self._procs) - alive:       # finished workers are dropped
            del self._procs[gone]
        if not n:
            return None
        cores = psutil.cpu_count() or 1
        return Usage(cpu=min(100.0, cpu / cores), memory=mem, processes=n, cores=cores,
                     total_memory=psutil.virtual_memory().total)
