"""Every tool's setting ranges and needs (astrocore.limits) against its settings (#1288): they name settings and
values that exist, the defaults are inside, and every number of a finish has a range. That a setting does nothing
without what it needs is checked by dev/idle_settings.py, which runs the tools: here, only that its runs are fair."""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

TOOLS_DIR = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(TOOLS_DIR / "astrocore"), str(TOOLS_DIR / "dev")]

import idle_settings as IS  # noqa: E402

from astrocore import limits as L  # noqa: E402

TOOLS = ("deepskyproc", "cometproc", "planetproc", "eclipseproc", "solarproc", "lunarproc", "astroplan")
# the sections that make the finished pictures
FINISH = {"deepskyproc": ("finish",), "cometproc": ("finish", "tail"), "planetproc": ("post",), "eclipseproc": ("lunar",),
          "solarproc": ("finish", "narrowband"), "lunarproc": ("finish",)}
FINISH_KEYS = {"eclipseproc": ("hdr.natural_", "hdr.enhanced_s", "hdr.enhanced_d", "hdr.streamers_", "ring.enhanced_")}
NO_RANGE = {"lunar.bracket_gap_s", "lunar.max_bracket_s"}                       # not looks: how frames are grouped


def config(tool):
    if str(TOOLS_DIR / tool) not in sys.path:
        sys.path.insert(0, str(TOOLS_DIR / tool))
    return importlib.import_module(f"{tool}.config")


def tables(tool):
    c = config(tool)
    if tool == "deepskyproc":
        from astrocore import defaults as c
    return c.limits() if hasattr(c, "limits") else (getattr(c, "RANGES", {}), getattr(c, "NEEDS", {}))


def conditions(conds):
    for c in conds:
        yield from conditions(c["any"]) if "any" in c else [c]


@pytest.mark.parametrize("tool", TOOLS)
def test_ranges(tool):
    settings = {s["key"]: s for s in config(tool).describe_settings()}
    ranges, _needs = tables(tool)
    assert set(ranges) <= set(settings), set(ranges) - set(settings)
    for k, r in ranges.items():
        s = settings[k]
        assert {n: s[n] for n in r} == r and r["min"] < r["max"] and 0 < r["step"] <= r["max"] - r["min"], k
        assert L.outside(s, s["default"]) is None, (k, s["default"], r)
        steps = (r["max"] - r["min"]) / r["step"]
        assert abs(steps - round(steps)) < 1e-6, (k, "the last step doesn't end at the maximum")
        assert s["type"] in ("int", "float", "number|null", "str|null", "auto|number", "str"), (k, s["type"])


@pytest.mark.parametrize("tool", FINISH)
def test_every_number_of_a_finish_has_a_range(tool):
    missing = [s["key"] for s in config(tool).describe_settings()
               if (s["key"].split(".")[0] in FINISH[tool] or s["key"].startswith(FINISH_KEYS.get(tool, ("-",))))
               and s["type"] in ("int", "float", "auto|number") and "min" not in s and s["key"] not in NO_RANGE]
    assert not missing


@pytest.mark.parametrize("tool", TOOLS)
def test_needs(tool):
    settings = {s["key"]: s for s in config(tool).describe_settings()}
    _ranges, needs = tables(tool)
    assert set(needs) <= set(settings), set(needs) - set(settings)
    for k, conds in needs.items():
        assert settings[k]["depends_on"] == conds and conds
        for c in conditions(conds):
            on = settings[c["key"]]                                             # (KeyError: no such setting)
            assert c["key"] != k and ("values" in c) != ("not" in c), (k, c)
            for v in c.get("values", c.get("not")):
                if on.get("choices"):
                    flat = [x for ch in on["choices"] for x in (ch if isinstance(ch, list) else [ch])]
                    assert v in flat, (k, c)
                elif isinstance(on["default"], bool):
                    assert isinstance(v, bool), (k, c)


@pytest.mark.parametrize("tool", IS.TOOLS)
def test_the_idle_check_turns_off_what_each_setting_needs(tool):
    info = {"settings": config(tool).describe_settings()}
    needs = {s["key"]: s.get("depends_on") or [] for s in info["settings"]}
    base = {s["key"]: s["default"] for s in info["settings"]}
    runs = IS.batches(info, tool)
    for r in runs:
        for k in r["change"]:
            assert not all(L.holds(c, {**base, **r["with"]}) for c in needs[k]), (k, r["with"])
    assert {k for r in runs for k in r["change"]} == {k for k, conds in needs.items() if conds} - IS.NOT_HERE


def test_an_older_tool_without_them_is_as_before():
    from astrocore.settings import describe_settings
    assert describe_settings({"a": {"b": 1}}) == [{"key": "a.b", "default": 1, "type": "int"}]
