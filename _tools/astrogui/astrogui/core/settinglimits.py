"""Which settings do nothing with the others as they are, and which values are out of the usual range (#1288).

The tool's `info` says what a setting needs (`depends_on`) and its range (`min`, `max`); how to read that is
astrocore.limits', loaded from the tools folder as the gear module is. With an older tool or astrocore there is
nothing to say, and the Settings tab is as it was.
"""
from __future__ import annotations

import json  # noqa: F401  (limits.py's own import, named here so the frozen AstroProc.exe bundles it)
from collections.abc import Callable
from pathlib import Path

from .helpers import SourceModule


class LimitsUnavailable(Exception):
    pass


_SOURCE = SourceModule("limits", LimitsUnavailable, "1.59")


def value_text(v) -> str:
    """A value as the Settings tab shows it."""
    if isinstance(v, bool):
        return "Yes" if v else "No"
    return "empty" if v is None or v == "" else str(v)


def notes(tools_dir: str | Path, settings: list[dict], values: dict, name: Callable[[str], str]
          ) -> tuple[dict[str, str], dict[str, str]]:
    """({setting: why it does nothing now}, {setting: what is usual}) for these values; name: a setting's key as the
    tab names it."""
    if not any("depends_on" in s or "min" in s or "max" in s for s in settings):
        return {}, {}
    try:
        L = _SOURCE.load(tools_dir)
    except (LimitsUnavailable, OSError):
        return {}, {}
    lists = {s["key"] for s in settings if isinstance(s.get("default"), list)}
    idle, odd = {}, {}
    for s in settings:
        k = s["key"]
        try:
            why = L.idle(s.get("depends_on"), values)
            if why is not None:
                idle[k] = f"Does nothing now: only when {L.in_words(why, name, value_text, lists)}."
            strange = L.outside(s, values.get(k))
            if strange:
                odd[k] = strange
        except (TypeError, ValueError, AttributeError, KeyError):       # a tool's `info` in a form this doesn't know
            continue
    return idle, odd
