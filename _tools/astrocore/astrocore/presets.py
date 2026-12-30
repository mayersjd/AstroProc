"""Named finish presets: the finish options that set how the pictures look, kept under a name, applied
to another target with `--preset NAME`, and passed on as one small file.

One file serves every tool: astro_presets.json in the tools folder (next to astrocore), or the file
ASTRO_PRESETS names. It holds the presets you saved; the built-in ones (one for each choice of
finish.stretch, finish.noise_reduction and finish.star_colour) come from the tool and are never written.

A preset is only finish options, so it changes how the pictures look and nothing that is measured or
stacked. Applied, it sits between a --config file and --set: DEFAULTS < --config < --preset < --set, so
a run with a preset is the same run as one with its options typed out.

Standard library only: the tools' `preset` command must not load numpy or OpenCV.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

FILE_NAME = "astro_presets.json"
EXPORT_FORMAT = "astroproc-preset"
EXPORT_VERSION = 1

# the finish options that set the pictures' look (report.json keeps them under "options")
LOOK_KEYS = ("sky_colour", "stretch", "noise_reduction", "star_colour", "star_colour_amount", "star_reduction",
             "saturation", "sky_level", "stretch_level", "shadows_mad", "denoise", "colour_denoise", "looks",
             "star_saturation", "stretch_method", "ghs_b", "ghs_hp", "enhance_contrast", "enhance_scale_px", "enhance_saturation",
             "hdr_method", "hdr_strength", "hdr_scale", "apart", "apart_stretch", "apart_brightness", "apart_colour",
             "palette", "palette_ha", "palette_oiii", "palette_sii")
NAME_OR_NUMBER = ("star_reduction",)            # these take a number too, beside their choices

# built-in presets: "<prefix>-<choice>" for each choice of these settings
BUILTIN_FROM = {"stretch": "stretch", "noise_reduction": "noise", "star_colour": "stars"}

NAME_OK = re.compile(r"^[\w][\w .+-]{0,59}$")


def default_path() -> Path:
    """ASTRO_PRESETS if set, else <tools folder>/astro_presets.json (the folder holding astrocore)."""
    env = os.environ.get("ASTRO_PRESETS")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[2] / FILE_NAME


def stands_for() -> dict[str, dict]:
    """The settings whose value is a name for several others': {setting: {name: {setting: value}}}."""
    from .finish import NOISE_PRESETS, STRETCH_PRESETS
    return {"stretch": STRETCH_PRESETS, "noise_reduction": NOISE_PRESETS}


def builtins(tool: str, choices: dict) -> dict[str, dict]:
    """The built-in presets of a tool whose settings have these CHOICES ({"finish.stretch": [...]}):
    {name: preset}. A tool without those settings has none."""
    out = {}
    for key, prefix in BUILTIN_FROM.items():
        for value in choices.get(f"finish.{key}", []):
            name = f"{prefix}-{value}"
            out[name] = {"name": name, "tool": tool, "finish": {key: value}, "builtin": True}
    return out


def check_name(name: str) -> str:
    """The name, stripped; ValueError for one a file or a command line can't carry."""
    name = (name or "").strip()
    if not NAME_OK.match(name):
        raise ValueError(f"preset name {name!r}: use letters, digits, spaces, '.', '+', '-' or '_' "
                         "(up to 60, starting with a letter or digit)")
    return name


def validate(finish: dict, defaults: dict, choices: dict) -> list[str]:
    """What is wrong with a preset's finish options for a tool with these finish DEFAULTS and CHOICES."""
    problems = []
    if not isinstance(finish, dict) or not finish:
        return ["a preset needs at least one finish option"]
    for k, v in finish.items():
        why = _option_problem(k, v, defaults, choices)
        if why:
            problems.append(why)
    return problems


def _option_problem(k: str, v, defaults: dict, choices: dict) -> str | None:
    """What is wrong with one finish option of a preset; None when it is fine."""
    if k not in LOOK_KEYS:
        return f"finish.{k} is not a look option (a preset holds only {', '.join(LOOK_KEYS)})"
    if k not in defaults:
        return f"finish.{k} is not a setting of this tool"
    number = isinstance(v, (int, float)) and not isinstance(v, bool)
    if f"finish.{k}" in choices and v not in choices[f"finish.{k}"] and not (number and k in NAME_OR_NUMBER):
        return f"finish.{k}: {v!r} is not one of {', '.join(map(str, choices[f'finish.{k}']))}"
    if k == "looks":
        return None if isinstance(v, list) and all(isinstance(x, str) for x in v) else \
            "finish.looks must be a list of look names"
    if defaults[k] is not None and not isinstance(defaults[k], str) and v is not None \
            and not isinstance(v, (int, float)):
        return f"finish.{k}: {v!r} must be a number"
    return None


def _read(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    items = data.get("presets") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise ValueError(f"{path}: not a presets file (no \"presets\" list)")
    return [p for p in items if isinstance(p, dict) and p.get("name") and isinstance(p.get("finish"), dict)]


def _write(path: Path, items: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"presets": items}, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def saved(tool: str, path: str | Path | None = None) -> list[dict]:
    """The tool's saved presets, in the file's order."""
    return [p for p in _read(Path(path) if path else default_path()) if p.get("tool") == tool]


def every(tool: str, choices: dict, path: str | Path | None = None) -> dict[str, dict]:
    """The built-in presets, then the saved ones: {name: preset}."""
    out = builtins(tool, choices)
    for p in saved(tool, path):
        out[p["name"]] = p
    return out


def get(tool: str, name: str, choices: dict, path: str | Path | None = None) -> dict:
    """A preset by name (case doesn't matter); ValueError naming the ones there are."""
    allp = every(tool, choices, path)
    found = {k.lower(): v for k, v in allp.items()}.get((name or "").strip().lower())
    if found is None:
        raise ValueError(f"no preset named {name!r} for {tool} (there are: {', '.join(allp) or 'none'})")
    return found


def overrides(tool: str, names: list[str] | None, choices: dict, over: dict | None = None,
              path: str | Path | None = None) -> dict:
    """The --preset options added to the override dict `over` (returned), in order: a later preset's
    option wins over an earlier one's."""
    over = over if over is not None else {}
    for name in names or []:
        over.setdefault("finish", {}).update(get(tool, name, choices, path)["finish"])
    return over


def save(tool: str, name: str, finish: dict, defaults: dict, choices: dict, path: str | Path | None = None,
         replace: bool = False, source: str | None = None) -> dict:
    """Keep a preset under `name`; ValueError if the options are wrong, the name is a built-in's, or a
    saved preset has it and replace is False."""
    name = check_name(name)
    problems = validate(finish, defaults, choices)
    if problems:
        raise ValueError("; ".join(problems))
    if name.lower() in {k.lower() for k in builtins(tool, choices)}:
        raise ValueError(f"{name!r} is a built-in preset's name: choose another")
    p = Path(path) if path else default_path()
    items = _read(p)
    same = [i for i, x in enumerate(items) if x.get("tool") == tool and x["name"].lower() == name.lower()]
    if same and not replace:
        raise ValueError(f"a preset named {name!r} is already saved (replace it with --replace)")
    entry = {"name": name, "tool": tool, "finish": dict(finish), **({"from": source} if source else {})}
    if same:
        items[same[0]] = entry
    else:
        items.append(entry)
    _write(p, items)
    return entry


def delete(tool: str, name: str, path: str | Path | None = None) -> bool:
    """Remove a saved preset; False when there is none of that name (a built-in can't be removed)."""
    p = Path(path) if path else default_path()
    items = _read(p)
    keep = [x for x in items if not (x.get("tool") == tool and x["name"].lower() == name.strip().lower())]
    if len(keep) == len(items):
        return False
    _write(p, keep)
    return True


def export(preset: dict, file: str | Path) -> Path:
    """Write one preset as a small file to pass on."""
    file = Path(file)
    body = {"format": EXPORT_FORMAT, "version": EXPORT_VERSION, "name": preset["name"], "tool": preset["tool"],
            "finish": preset["finish"]}
    file.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    return file


def read_export(file: str | Path, tool: str) -> dict:
    """A preset file written by export, for this tool; ValueError if it isn't one."""
    data = json.loads(Path(file).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("format") != EXPORT_FORMAT:
        raise ValueError(f"{file}: not an AstroProc preset file")
    if int(data.get("version", 0)) > EXPORT_VERSION:
        raise ValueError(f"{file}: written by a newer AstroProc (preset file version {data.get('version')})")
    if data.get("tool") != tool:
        raise ValueError(f"{file}: a preset for {data.get('tool')}, not {tool}")
    if not isinstance(data.get("finish"), dict):
        raise ValueError(f"{file}: no finish options")
    return {"name": str(data.get("name", "")), "tool": tool, "finish": data["finish"]}


def from_report(path: str | Path) -> tuple[dict, Path]:
    """A run's finish options, from its finish report.json (or the newest one under a folder):
    (options, the report). Options the run worked out from another (None in the report) are left out,
    so the preset works them out the same way."""
    path = Path(path)
    if path.is_dir():
        found = [p for p in path.rglob("report.json") if _options(p) is not None]
        if not found:
            raise ValueError(f"no finished run under {path} (no finish report.json with its options)")
        path = max(found, key=lambda p: p.stat().st_mtime)
    opts = _options(path)
    if opts is None:
        raise ValueError(f"{path}: not a finish report (no \"options\")")
    return {k: v for k, v in opts.items() if k in LOOK_KEYS and v is not None}, path


def _options(report: Path) -> dict | None:
    try:
        data = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    opts = data.get("options") if isinstance(data, dict) else None
    return opts if isinstance(opts, dict) else None


def describe(preset: dict) -> str:
    """name: key=value, ... (built in)"""
    opts = ", ".join(f"{k}={json.dumps(v)}" for k, v in preset["finish"].items())
    return f"{preset['name']}: {opts}" + (" (built in)" if preset.get("builtin") else "")
