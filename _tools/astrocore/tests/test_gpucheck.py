"""The tools' `graphics` command (astrocore.gpucheck, #1266)."""
import json
import subprocess
import sys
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
    code, _done, said = _run(capsys, install=True)
    assert ran == [[sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-r", str(gpucheck.REQUIREMENTS)]]
    assert code == (1 if works else 4) and ("No matching" in said) is not works


def test_one_version_for_everyone():
    name, version = gpucheck.package().split("==")
    assert name == "wgpu" and version.count(".") == 2


def test_standard_library_only():
    """A tool's `info` and --help load gpucheck: no numpy."""
    code = "import sys; import astrocore.gpucheck; print('numpy' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"
