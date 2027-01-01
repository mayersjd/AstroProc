"""The tools' `graphics` command (astrocore.gpucheck, #1266)."""
import json
import os
import subprocess
import sys
import zipfile
from argparse import Namespace
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import gpu, gpucheck  # noqa: E402


def _run(capsys, install=False):
    code = gpucheck.run(Namespace(json=True, install=install), "deepskyproc")
    events = [json.loads(ln) for ln in capsys.readouterr().out.splitlines()]
    return code, events[-1], " ".join(e.get("message", "") for e in events)


@pytest.fixture(autouse=True)
def _a_new_run(monkeypatch):
    monkeypatch.setattr(gpucheck, "_ONCE", {})


def test_a_card_is_checked_and_timed(card, monkeypatch, capsys):
    monkeypatch.setattr(gpucheck, "SIZES", ((600, 900),))
    code, done, said = _run(capsys)
    assert code == 0 and done["status"] == "ok" and card.info["name"] in said and "ms a frame" in said
    assert "graphics_card = auto" in said


def test_a_card_with_a_wrong_answer_is_not_for_stacking(card, monkeypatch, capsys):
    monkeypatch.setattr(gpucheck, "SIZES", ((600, 900),))
    real = gpucheck._processor
    monkeypatch.setattr(gpucheck, "_processor", lambda *a: real(*a) + np.float32(1.0))
    code, done, said = _run(capsys)
    assert code == 4 and done["status"] == "error" and "isn't the processor's" in said and "Leave" in said


def test_a_smaller_test_for_a_smaller_card(monkeypatch):
    asked = []

    def check(card, shape, rep):
        asked.append(shape)
        if shape != gpucheck.SIZES[-1]:
            raise gpu.TooBig("full")
        return {"shape": shape}
    monkeypatch.setattr(gpucheck, "_check", check)
    assert gpucheck.check(None, None) == {"shape": gpucheck.SIZES[-1]} and asked == list(gpucheck.SIZES)


def test_no_package_says_how_to_add_it(monkeypatch, capsys):
    monkeypatch.setattr(gpu, "installed", lambda: False)
    code, done, said = _run(capsys)
    assert code == 1 and done["status"] == "nothing" and "-m deepskyproc graphics --install" in said and gpucheck.package() in said


@pytest.mark.parametrize("works", [True, False])
def test_install_adds_the_package_to_this_python(monkeypatch, capsys, works):
    ran = []

    def pip(argv, **kw):
        ran.append(argv)
        return subprocess.CompletedProcess(argv, 0 if works else 1, "", "" if works else "ERROR: No matching distribution\n")
    monkeypatch.setattr(gpucheck.subprocess, "run", pip)
    monkeypatch.setattr(gpu, "installed", lambda: False)
    monkeypatch.setattr(gpucheck, "have", lambda: None)
    code, _done, said = _run(capsys, install=True)
    assert [argv[:4] + argv[-2:] for argv in ran] == [[sys.executable, "-m", "pip", "install", "-r", str(gpucheck.REQUIREMENTS)]]
    assert code == (1 if works else 4) and ("No matching" in said) is not works


class _Rep:
    tool = "deepskyproc"

    def __init__(self):
        self.said, self.warned = [], []

    def info(self, text):
        self.said.append(text)

    def warning(self, text):
        self.warned.append(text)


def _as_a_tool(monkeypatch, version, why=None) -> list:
    """This Python as a tool's .venv with this version of the package; returns the pip runs, which end with `why`."""
    ran = []
    monkeypatch.setattr(sys, "prefix", str(Path(sys.base_prefix) / "tool" / ".venv"))
    monkeypatch.delitem(sys.modules, "wgpu", raising=False)
    monkeypatch.setattr(gpucheck, "have", lambda: version)
    monkeypatch.setattr(gpucheck, "_pip", lambda: ran.append(1) or why)
    return ran


def test_a_run_adds_the_package_once(monkeypatch):
    for version, runs in ((None, 1), ("0.1.0", 1), (gpucheck.package().split("==")[1], 0)):
        monkeypatch.setattr(gpucheck, "_ONCE", {})
        ran, rep = _as_a_tool(monkeypatch, version), _Rep()
        assert gpucheck.provide(rep) is None and gpucheck.provide(rep) is None
        assert len(ran) == runs and len(rep.said) == runs and not rep.warned, version


def test_a_run_without_the_package_tries_once_and_says_why(monkeypatch):
    ran = _as_a_tool(monkeypatch, None, "no connection")
    assert [gpucheck.provide(_Rep()) for _ in range(3)] == ["no connection"] * 3 and len(ran) == 1
    # an older version that can't be replaced is used as it is
    monkeypatch.setattr(gpucheck, "_ONCE", {})
    _as_a_tool(monkeypatch, "0.1.0", "no connection")
    rep = _Rep()
    assert gpucheck.provide(rep) is None and "stays at 0.1.0" in rep.said[-1]


def test_a_run_leaves_a_shared_python_and_a_loaded_package_alone(monkeypatch):
    ran = _as_a_tool(monkeypatch, None)
    monkeypatch.setattr(sys, "prefix", sys.base_prefix)
    assert "isn't the tool's own" in gpucheck.provide(_Rep()) and not ran
    monkeypatch.setattr(gpucheck, "_ONCE", {})
    ran = _as_a_tool(monkeypatch, "0.1.0")
    monkeypatch.setitem(sys.modules, "wgpu", object())            # Windows can't replace a library in use
    assert gpucheck.provide(_Rep()) is None and not ran


def test_one_warning_a_run_says_what_to_do():
    for missing, todo in ((True, "-m deepskyproc graphics --install"), (False, "stack.graphics_card to off")):
        gpucheck._ONCE.clear()
        rep = _Rep()
        for _ in range(3):
            gpucheck.warn_unused(rep, "the reason", missing)
        assert len(rep.warned) == 1 and "the reason" in rep.warned[0] and todo in rep.warned[0]


@pytest.mark.parametrize(("end", "why"), [
    (subprocess.TimeoutExpired("pip", 1), "longer than"), (PermissionError("denied"), "denied"),
    ("WARNING: Retrying after connection broken by 'X'\nERROR: No matching distribution found", "couldn't be reached"),
    ("ERROR: a\n\nERROR: No space left on device\n", "No space left"), ("", "code 1")])
def test_pips_failures_in_plain_words(monkeypatch, end, why):
    def pip(argv, **kw):
        assert kw["timeout"] == gpucheck.PIP_SECONDS
        if isinstance(end, Exception):
            raise end
        return subprocess.CompletedProcess(argv, 1, "", end)
    monkeypatch.setattr(gpucheck.subprocess, "run", pip)
    assert why in gpucheck._pip()


def test_a_real_environment_gets_the_package(tmp_path):
    """pip itself in a new .venv, with a made-up wgpu from a folder in place of the Package Index: first with the folder
    empty, then with the package, which the same Python can then import."""
    venv, shelf = tmp_path / "Jane Doe" / ".venv", tmp_path / "a shelf"
    shelf.mkdir()
    subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True, capture_output=True)
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    code = ("import sys; from astrocore import gpucheck as g\n"
            "class Rep:\n    tool = 'deepskyproc'\n    def info(self, t): print('info', t)\n"
            "why = g.provide(Rep()); print('why', why)\n"
            "if why is None:\n    import wgpu; print('works', wgpu.made_up, g.up_to_date())")
    env = {**os.environ, "PIP_NO_INDEX": "1", "PIP_FIND_LINKS": shelf.as_uri(), "PYTHONPATH": str(Path(__file__).resolve().parents[1])}

    def provide() -> str:
        return subprocess.run([str(python), "-c", code], env=env, cwd=tmp_path, capture_output=True, text=True, check=True).stdout
    said = provide()
    assert f"info adding {gpucheck.package()}" in said and "No matching distribution" in said and "works" not in said
    version = gpucheck.package().split("==")[1]
    info = f"wgpu-{version}.dist-info"
    with zipfile.ZipFile(shelf / f"wgpu-{version}-py3-none-any.whl", "w") as z:
        z.writestr("wgpu/__init__.py", "made_up = True\n")
        z.writestr(f"{info}/METADATA", f"Metadata-Version: 2.1\nName: wgpu\nVersion: {version}\n")
        z.writestr(f"{info}/WHEEL", "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
        z.writestr(f"{info}/RECORD", "")
    assert "why None" in (said := provide()) and "works True True" in said and "info adding" in said
    assert "info" not in (said := provide()) and "works True True" in said          # the next run has nothing to add


def test_one_version_for_everyone():
    name, version = gpucheck.package().split("==")
    assert name == "wgpu" and version.count(".") == 2


def test_standard_library_only():
    """A tool's `info` and --help load gpucheck: no numpy."""
    code = "import sys; import astrocore.gpucheck; print('numpy' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"
