"""The stand-in program's Windows .cmd holds only ASCII, so cmd.exe reads it the same in any console code page,
a hidden one (CREATE_NO_WINDOW) included, when Python or the folder has other characters in its path (#50).
The .cmd text is checked on every system; starting it is Windows only (test_platesolve.py)."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import standin  # noqa: E402


def test_ascii_python_is_named_as_it_is():
    text, env = standin.cmd_text(r"C:\Python313\python.exe")
    assert text == '@"C:\\Python313\\python.exe" "%~dpn0.py" %*\r\n@exit /b %ERRORLEVEL%\r\n' and env == {}


def test_the_script_is_found_beside_the_cmd():
    """Not by its path, which may have any characters: %~dpn0 is the .cmd's own path without .cmd."""
    text, _ = standin.cmd_text(r"C:\Python313\python.exe")
    assert '"%~dpn0.py"' in text and "Users" not in text


def test_non_ascii_python_by_its_short_path():
    py = r"C:\Users\Jürgen\项目\.venv\Scripts\python.exe"
    text, env = standin.cmd_text(py, r"C:\Users\JRGEN~1\B3C1~1\.venv\Scripts\python.exe")
    assert text.isascii() and "JRGEN~1" in text and env == {}


@pytest.mark.parametrize("short", [None, r"C:\Users\Jürgen\x.exe"])
def test_non_ascii_python_through_the_environment(short):
    """No short path (or one that isn't ASCII either): the .cmd reads Python's path from a variable."""
    py = r"C:\Users\Jürgen\项目\.venv\Scripts\python.exe"
    text, env = standin.cmd_text(py, short)
    (var, value), = env.items()
    assert text.isascii() and value == py and var.startswith(standin.ENV_PREFIX) and f'@"%{var}%"' in text
    assert standin.cmd_text(py, short)[1] == env                  # the same Python, the same variable
    assert standin.cmd_text(py + "x", short)[1].keys() != env.keys()


def test_made_program_runs(tmp_path):
    """On this system: the stand-in starts as a program and passes on its arguments and exit code, also from a
    folder with characters outside ASCII."""
    folder = tmp_path / "Jürgen 项目"
    folder.mkdir()
    prog = standin.make_program(folder / "astap_cli", "import sys\nprint('OK', sys.argv[1:])\nsys.exit(4)\n")
    if os.name == "nt":
        assert Path(prog).read_bytes().isascii()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    cp = subprocess.run([prog, "-f", "x y"], capture_output=True, text=True, creationflags=flags)
    assert cp.returncode == 4 and "OK ['-f', 'x y']" in cp.stdout
