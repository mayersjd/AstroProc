"""Packages that a few tests of astrocore and dev need and no processing tool has: PySide6 and astropy (#1600).

Both suites run with a processing tool's .venv (run_all_tests.py, BORROW). astrogui's has the two packages, but not
what else the tests import. Installing them into a tool's .venv would make every setup much larger, and would hide it
when that tool came to need one of them itself. So a test that needs one asks for it here."""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]


def site_packages(venv: Path) -> Path | None:
    """A .venv's packages, when its Python is of the same version as this one: another's compiled ones don't load."""
    try:
        cfg = (venv / "pyvenv.cfg").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    said = [v.strip() for k, _, v in (ln.partition("=") for ln in cfg.splitlines()) if k.strip() in ("version", "version_info")]
    ours = f"{sys.version_info[0]}.{sys.version_info[1]}"
    if not said or ".".join(said[0].split(".")[:2]) != ours:
        return None
    return next((p for p in (venv / "Lib" / "site-packages", venv / "lib" / f"python{ours}" / "site-packages") if p.is_dir()), None)


def need(name: str, monkeypatch, venv: Path = TOOLS / "astrogui" / ".venv"):
    """The module `name`: this Python's, or else astrogui's, whose packages come last for the rest of the test, so that
    all others stay this Python's. Neither has it: the test is skipped, and the run says INCOMPLETE."""
    import pytest
    try:
        return importlib.import_module(name)
    except ImportError:
        pass
    site = site_packages(venv)
    if site:
        monkeypatch.setattr(sys, "path", [*sys.path, str(site)])
        importlib.invalidate_caches()
        try:
            return importlib.import_module(name)
        except ImportError:
            pass
    pytest.skip(f"{name.split('.')[0]} is in neither this Python nor astrogui's .venv (set up the tools again)")
