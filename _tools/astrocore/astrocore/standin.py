"""Stand-in programs for tests: a small Python script that a tool can start as if it were a real
program (ASTAP, say), on Linux, macOS and Windows alike.

On Linux and macOS the script itself is the program (a #! line and the executable bit). Windows
can't start a script that way, so there the script is saved as <name>.py beside a <name>.cmd that
runs it with this Python; the .cmd is what the tool is pointed at. subprocess starts a .cmd
through cmd.exe, which passes on the arguments and the exit code.

cmd.exe reads a .cmd file in the console's code page, which is not UTF-8 and depends on how the program
was started (a hidden console, CREATE_NO_WINDOW, gets the system's default). So the .cmd holds no character
outside ASCII: it finds the script beside itself (%~dpn0.py), and names a Python whose path has other
characters by its short 8.3 path, or else through an environment variable that this process sets and the
programs it starts inherit (#50).
"""
from __future__ import annotations

import hashlib
import os
import stat
import sys
from pathlib import Path

ENV_PREFIX = "ASTROPROC_STANDIN_PYTHON_"


def _ascii(text: str) -> bool:
    return text.isascii()


def short_path(path: str) -> str | None:
    """Windows' short 8.3 form of an existing path (None elsewhere, or when the volume keeps none)."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        get = ctypes.windll.kernel32.GetShortPathNameW
        n = get(str(path), None, 0)
        if not n:
            return None
        buf = ctypes.create_unicode_buffer(n)
        return buf.value if get(str(path), buf, n) else None
    except (AttributeError, OSError):
        return None


def cmd_text(py: str, short: str | None = None) -> tuple[str, dict[str, str]]:
    """The .cmd that runs the script beside it (same name, .py) with the Python `py`, all in ASCII, and the
    environment variable it needs when neither `py` nor its short path `short` is ASCII."""
    env: dict[str, str] = {}
    if _ascii(py):
        exe = py
    elif short and _ascii(short):
        exe = short
    else:
        var = ENV_PREFIX + hashlib.sha1(py.encode("utf-8")).hexdigest()[:10].upper()
        env[var] = py
        exe = f"%{var}%"
    return f'@"{exe}" "%~dpn0.py" %*\r\n@exit /b %ERRORLEVEL%\r\n', env


def make_program(path: str | Path, code: str, python: str | None = None) -> str:
    """Write a stand-in program at `path` (no extension needed) running the Python `code`.
    Returns the path to start it by: `path` itself, or `path`.cmd on Windows."""
    path = Path(path)
    py = python or sys.executable
    if code.startswith("#!"):                        # the caller's own #! line (kept elsewhere)
        code = code.split("\n", 1)[1] if "\n" in code else ""
    if os.name == "nt":
        script = path.with_suffix(".py")
        script.write_text(code, encoding="utf-8")
        cmd = path.with_suffix(".cmd")
        text, env = cmd_text(py, None if _ascii(py) else short_path(py))
        os.environ.update(env)                      # inherited by whatever starts the stand-in
        cmd.write_bytes(text.encode("ascii"))       # cmd.exe reads it in the console's code page (#50)
        return str(cmd)
    path.write_text(f"#!{py}\n{code}", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(path)
