"""The shared gear file (astro_gear.json) through astrocore's own gear module.

AstroProc does not bundle astrocore: it loads _tools/astrocore/astrocore/gear.py straight from the
tools folder (gear.py needs only the standard library), so the editor and the tools always agree
on the file's format and on the built-in gear list (astrocore/data/gear_db.json).
"""
from __future__ import annotations

import os
from pathlib import Path

# gear.py's own imports, named here so the frozen AstroProc.exe bundles them
import dataclasses  # noqa: F401
import json  # noqa: F401
import math  # noqa: F401
import re  # noqa: F401
import tempfile  # noqa: F401
from collections import abc  # noqa: F401  (curves.py's, as is functools)
from functools import lru_cache  # noqa: F401

from .discovery import set_gear_file
from .helpers import SourceModule


class GearUnavailable(Exception):
    pass


_SOURCE = SourceModule("gear", GearUnavailable, "0.7")
_CURVES = SourceModule("curves", GearUnavailable, "1.54")


def load_module(tools_dir: str | Path):
    """astrocore.gear from this tools folder (cached until the file or folder changes)."""
    return _SOURCE.load(tools_dir)


def filter_curve(tools_dir: str | Path, entry: dict):
    """(astrocore.curves, the filter's light curve) for the Gear tab's plot; None in place of either that isn't
    there: an older astrocore, or a filter whose curve nobody has given."""
    try:
        mod = _CURVES.load(tools_dir)
        return mod, mod.filter_curve(entry)
    except (GearUnavailable, OSError, ValueError, KeyError, TypeError):
        return None, None


def gear_file(tools_dir: str | Path) -> Path:
    """Where the shared gear file is: ASTRO_GEAR, else astro_gear.json in the tools folder."""
    env = os.environ.get("ASTRO_GEAR")
    return Path(env) if env else Path(tools_dir) / "astro_gear.json"


def use_tools_dir(tools_dir: str | Path) -> Path:
    """Tell every tool run about this tools folder's gear file; returns its path."""
    p = gear_file(tools_dir)
    set_gear_file(p)
    return p


def retired_setups(gear: dict) -> set[str]:
    """Names of the setups that are retired (the Gear tab's Retired tick) or use a retired camera or
    telescope/lens: kept in the file for old results, but left out of the pick lists."""
    def gone(part: str, name) -> bool:
        return any(x.get("name") == name and x.get("retired") for x in gear.get(part, []))
    return {s["name"] for s in gear.get("setups", [])
            if s.get("retired") or gone("cameras", s.get("camera")) or gone("optics", s.get("optic"))}
