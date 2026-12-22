"""Each tool's `setting_flags` (#843): every option it names is one of the tool's options, and every setting it
points at is one the tool lists, so AstroProc moves exactly those options from the Run tab to the Settings tab."""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import docs_audit as A  # noqa: E402
import settings_tables as T  # noqa: E402

TOOLS = ["astroplan", "deepskyproc", "eclipseproc", "lunarproc", "planetproc", "solarproc"]


@pytest.mark.parametrize("tool", TOOLS)
def test_setting_flags_name_real_options_and_settings(tool):
    info = A.tool_info(tool)
    if info is None:
        pytest.skip(f"{tool} doesn't run here")
    flags = info.get("setting_flags") or {}
    assert flags, f"{tool} names no setting_flags"
    keys = {s["key"] for s in info.get("settings", [])}
    assert set(flags.values()) <= keys, f"{tool}: not settings: {sorted(set(flags.values()) - keys)}"
    commands = [c for c in info.get("commands", []) if c not in ("info", "init-config")]
    seen = set()
    for cmd in commands:
        try:
            text = T.tool_help(tool, cmd)
        except RuntimeError:
            continue
        seen |= set(re.findall(r"(?<![\w-])(--[a-z][a-z0-9-]*)", text))
    assert set(flags) <= seen, f"{tool}: not options: {sorted(set(flags) - seen)}"
