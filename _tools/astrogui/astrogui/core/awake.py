"""Keep the computer awake while a run is going (#26).

A computer that goes to sleep stalls an overnight queue. While a run is going, AstroProc asks the system not
to sleep, in the way each one offers, and lets go when the run ends, however it ends:

* Windows: SetThreadExecutionState with ES_SYSTEM_REQUIRED, held by the thread that runs the job;
* macOS: `caffeinate -i -w <AstroProc's process>`, which also ends by itself if AstroProc does;
* Linux and the rest: `systemd-inhibit --what=sleep:idle`, where systemd's logind is there.

The screen may still turn off, which doesn't stop a run. Where none of these works, nothing is held and
`hold()` says why, for the run's log. Qt-free; the system calls can be replaced for the checks.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


class Awake:
    """One hold on the system's sleep: hold() when a run starts, release() when it ends (again is harmless)."""

    def __init__(self, platform: str = sys.platform, popen=subprocess.Popen, which=shutil.which, kernel32=None,
                 settle_s: float = 0.3):
        self.platform = platform
        self.popen = popen
        self.which = which
        self.kernel32 = kernel32
        self.settle_s = settle_s          # how long a helper gets to fail at once (no logind, say)
        self.proc = None
        self.held = False

    def hold(self, why: str = "an AstroProc run is going") -> str:
        """Ask the system not to sleep. Returns "" when it is held, else why it can't be (nothing is held)."""
        if self.held:
            return ""
        try:
            if self.platform.startswith("win"):
                return self._hold_windows()
            if self.platform == "darwin":
                return self._hold_helper(["caffeinate", "-i", "-w", str(os.getpid())], "caffeinate")
            return self._hold_helper(["systemd-inhibit", "--what=sleep:idle", "--who=AstroProc", f"--why={why}",
                                      "--mode=block", "sleep", "infinity"], "systemd-inhibit")
        except (OSError, AttributeError, ValueError) as e:
            self.proc = None
            return f"{type(e).__name__}: {e}"

    def _hold_windows(self) -> str:
        k = self.kernel32
        if k is None:
            import ctypes
            k = ctypes.windll.kernel32
        if not k.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED):
            return "Windows refused to keep the computer awake"
        self.held = True
        return ""

    def _hold_helper(self, argv: list[str], name: str) -> str:
        if not self.which(argv[0]):
            return f"{name} isn't on this computer"
        self.proc = self.popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + self.settle_s
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                code, self.proc = self.proc.returncode, None
                return f"{name} stopped at once (exit {code})"
            time.sleep(0.05)
        self.held = True
        return ""

    def release(self) -> None:
        """Let the system sleep again."""
        if not self.held:
            return
        self.held = False
        if self.platform.startswith("win"):
            k = self.kernel32
            if k is None:
                import ctypes
                k = ctypes.windll.kernel32
            try:
                k.SetThreadExecutionState(ES_CONTINUOUS)
            except (OSError, AttributeError):
                pass
            return
        proc, self.proc = self.proc, None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(5)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    proc.kill()
                except OSError:
                    pass
