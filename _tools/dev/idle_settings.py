#!/usr/bin/env python3
"""Do the settings that say they need another one really do nothing without it (#1288)?

    python dev/idle_settings.py                     # every tool, on the sample library
    python dev/idle_settings.py --only planetproc
    python dev/idle_settings.py --only planetproc --control     # also: which of them change something when they can
    python dev/idle_settings.py --list              # the runs it would make, without making them

A tool's `info` gives a setting's `depends_on` (astrocore.limits). For each of its conditions, the tool runs twice on
the sample library with that condition unfulfilled (and the setting's others as they are): once with the setting's
default, once with quite another value. The results have to be the same: every picture, table and array, and the
reports apart from the settings they repeat. Conditions that can share a run do, but never so that a second one
keeps the same setting idle.

`--control` runs once more per pair with the conditions fulfilled, and lists the settings that changed no picture
then either: for those the sample can't tell. It fails nothing.

Exit code: 0 all do nothing, 1 one changed something, 2 a run failed.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "astrocore")]
import compare_runs as CR
import run_samples as RS

from astrocore import limits as L

TOOLS = [t for t in RS.TOOLS if t != "astroplan"]           # (the planner needs the internet: its own tests do this)
OTHER_LOOK = {"deepskyproc": "eye", "cometproc": "comet", "eclipseproc": "natural"}      # a look when none is left
# what a sample run can't do: programs that aren't there, and answers from the internet
NOT_HERE = {"finish.graxpert_path", "finish.starnet_path", "finish.starnet_args", "platesolve.astap_path", "autostakkert.exe",
            "autostakkert.wait_for_output_s"}

# what only a report says about a setting, with the same pictures: why no stack was checked, where and how smoothly a
# compression of strength 0 would begin, and the stars' temperatures, counted from the eye look's white
SAYS = {"platesolve.check_stacks": {"scale_check"}, "finish.hdr_scale": {"knee_log", "sigma_px"},
        "finish.eye_reference_k": {"reference_k", "temperature_k"}}
MASTER = re.compile(r"_[0-9a-f]{12}\b")           # the end of a calibration master's name goes by the run's folder


def another(s: dict):
    """A value for a setting that is far from its default, and still one that the tool takes."""
    d, choices = s["default"], s.get("choices")
    if choices:
        return next(c for c in choices if c != d)
    if isinstance(d, bool):
        return not d
    if "min" in s:
        low, high = s["min"], s["max"]
        v = low if isinstance(d, (int, float)) and d - low > high - d else high
        v = v or s["step"]                                              # (0 often means off)
        return int(v) if isinstance(d, int) else float(v)
    if isinstance(d, (int, float)):
        return d * 2 if d else 1
    if isinstance(d, list):
        return d[:1] if len(d) > 1 else []
    return "elsewhere"


def unfulfil(c: dict, settings: dict, tool: str) -> dict:
    """The settings that make a condition fail."""
    if "any" in c:
        out: dict = {}
        for key in dict.fromkeys(x["key"] for x in c["any"]):            # one setting named twice has to fail both
            same = [x for x in c["any"] if x["key"] == key]
            one = same[0] if len(same) == 1 else {"key": key, "values": [v for x in same for v in x["values"]]}
            out.update(unfulfil(one, settings, tool))
        return out
    s, bad = settings[c["key"]], c.get("values")
    if bad is None:
        return {c["key"]: c["not"][0]}
    if isinstance(s["default"], list):
        left = [v for v in s["default"] if v not in bad]
        return {c["key"]: left or [OTHER_LOOK[tool]]}
    options = s.get("choices") or ([True, False] if isinstance(s["default"], bool) else
                                   [v for v in (another(s), s["default"]) if v is not None])
    return {c["key"]: next(v for v in options if v not in bad)}


def batches(info: dict, tool: str) -> list[dict]:
    """[{"with": the unfulfilled conditions' settings, "change": {setting: another value}}], few and fair."""
    settings = {s["key"]: s for s in info["settings"]}
    base = {k: s["default"] for k, s in settings.items()}
    todo = [(k, i, unfulfil(c, settings, tool)) for k, s in settings.items() if k not in NOT_HERE
            for i, c in enumerate(s.get("depends_on") or [])]
    out: list[dict] = []

    def fair(over: dict, why: dict) -> bool:
        now = {**base, **over}
        for k, i in why.items():
            for j, c in enumerate(settings[k]["depends_on"]):
                if (j == i) == L.holds(c, now) and (j == i or L.holds(c, base)):
                    return False
        return True
    for k, i, over in todo:
        for b in out:
            if (k not in b["why"] and k not in b["with"] and not set(over) & set(b["why"])
                    and all(b["with"].get(x, v) == v for x, v in over.items())
                    and fair({**b["with"], **over}, {**b["why"], k: i})):
                break
        else:
            if L.holds(settings[k]["depends_on"][i], {**base, **over}):
                raise RuntimeError(f"{k}: {over} doesn't turn off what it needs")
            b = {"with": {}, "why": {}}
            out.append(b)
        b["with"].update(over)
        b["why"][k] = i
    return [{"with": b["with"], "change": {k: another(settings[k]) for k in b["why"]}} for b in out]


def nested(flat: dict) -> dict:
    out: dict = {}
    for k, v in flat.items():
        sec, name = k.split(".", 1)
        out.setdefault(sec, {})[name] = v
    return out


def run(tool: str, lib: Path, flat: dict, keep: Path) -> str:
    """One sample run with these settings, its _processed moved to `keep`; "" or what went wrong."""
    cfg = keep.with_suffix(".json")
    cfg.write_text(json.dumps(nested(flat)), encoding="utf-8")
    for args in RS.commands(tool, lib):
        r = subprocess.run([RS.python_for(tool), "-m", tool, *args, "--config", str(cfg)], cwd=RS.ROOT / tool,
                           env=RS.sample_env(), capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode:
            return (r.stderr or r.stdout)[-1500:]
    shutil.move(str(lib / "_processed"), str(keep))
    return ""


def _without(x, names: set[str]):
    """A report without the named settings, wherever it repeats them (a section left empty goes too)."""
    if isinstance(x, dict):
        out = {k: _without(v, names) for k, v in x.items() if k not in names}
        return {k: v for k, v in out.items() if v != {}}
    if isinstance(x, list):
        return [_without(v, names) for v in x]
    return MASTER.sub("", x) if isinstance(x, str) else x


def differences(a: Path, b: Path, changed: set[str]) -> list[str]:
    """What differs between two runs, without the settings that the reports repeat."""
    na, nb = CR.Norm({str(a): "<run>"}, True), CR.Norm({str(b): "<run>"}, True)
    res = CR.compare_trees(a, b, na, nb)
    names = {k.split(".", 1)[1] for k in changed}.union(*(SAYS.get(k, ()) for k in changed))
    out = [f"only in one run: {x}" for x in [*res["only_old"], *res["only_new"]]]
    for d in res["differ"]:
        if d["file"].endswith(".json"):
            one, two = ([_without(CR.normalise(p, n)[1], names) for p in sorted(root.rglob(Path(d["file"]).name))
                         if CR.key_of(p.relative_to(root).as_posix(), n) == d["file"]] for root, n in ((a, na), (b, nb)))
            if one == two:
                continue
        out.append(f"{d['file']}: {d['how']}")
    return out


def check(tool: str, control: bool, tmp: Path) -> int:
    info = json.loads(subprocess.run([RS.python_for(tool), "-m", tool, "info"], cwd=RS.ROOT / tool, capture_output=True,
                                     text=True, encoding="utf-8", check=True, env=RS.sample_env()).stdout)
    lib = tmp / tool / "library"
    if RS.make_library(lib, [tool]):
        print(f"{tool}: the sample library couldn't be made")
        return 2
    settings = {s["key"]: s for s in info["settings"]}
    worst = 0
    for n, b in enumerate(batches(info, tool), 1):
        out = [tmp / tool / f"{n}{x}" for x in "ab"]
        for again in (False, True):         # once more when they differ: the internet may have answered in one run only
            for flat, keep in ((b["with"], out[0]), ({**b["with"], **b["change"]}, out[1])):
                shutil.rmtree(keep, ignore_errors=True)
                why = run(tool, lib, flat, keep)
                if why:
                    print(f"{tool}: run {n} failed\n{why}")
                    return 2
            found = differences(out[0], out[1], set(b["change"]))
            if not found:
                break
            if not again:
                print(f"{tool}: run {n}: they differ ({len(found)} files, {found[0]}): once more", flush=True)
        print(f"{tool}: run {n}: {len(b['change'])} settings {'do nothing' if not found else 'CHANGE SOMETHING'} with "
              + ", ".join(f"{k} = {json.dumps(v)}" for k, v in b["with"].items()), flush=True)
        for f in found:
            print("   ", f, "\n      after changing", ", ".join(b["change"]))
        worst = max(worst, 1 if found else 0)
        if control:
            _control(tool, lib, settings, b, tmp / tool / f"{n}c")
        for p in out:
            shutil.rmtree(p, ignore_errors=True)
    return worst


def _control(tool: str, lib: Path, settings: dict, b: dict, keep: Path) -> None:
    """With the defaults, does changing these change a picture? (One at a time.)"""
    plain = keep.with_name("plain")
    if not plain.exists():
        run(tool, lib, {}, plain)
    silent = []
    for i, (k, v) in enumerate(b["change"].items()):
        one = keep.with_name(f"{keep.name}{i}")
        why = run(tool, lib, {k: v}, one)
        if why or not differences(plain, one, {k}):
            silent.append(k + (" (failed)" if why else ""))
        shutil.rmtree(one, ignore_errors=True)
    print(f"    control: {len(b['change']) - len(silent)} of {len(b['change'])} change the sample's results with the "
          "defaults" + (f"; not {', '.join(silent)}" if silent else ""), flush=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--only", default="", help="comma-separated tools")
    ap.add_argument("--control", action="store_true", help="also say which settings change something when they can")
    ap.add_argument("--list", action="store_true", help="print the runs without making them")
    a = ap.parse_args(argv)
    tools = [t for t in TOOLS if not a.only or t in a.only.split(",")]
    worst = 0
    with tempfile.TemporaryDirectory(prefix="idle_") as tmp:
        for t in tools:
            if a.list:
                info = json.loads(subprocess.run([RS.python_for(t), "-m", t, "info"], cwd=RS.ROOT / t, capture_output=True,
                                                 text=True, encoding="utf-8", check=True).stdout)
                for b in batches(copy.deepcopy(info), t):
                    print(t, json.dumps(b))
                continue
            worst = max(worst, check(t, a.control, Path(tmp)))
    return worst


if __name__ == "__main__":
    sys.exit(main())
