"""Settings profiles: JSON config files in the tools' own format ({"section": {"key": value}}).

A profile holds only the settings that differ from the tool's defaults (as
reported by `info`), plus any "_comment" keys, which tools ignore. Profiles live
in %APPDATA%\\AstroProc\\profiles\\<tool>\\; a tool's own settings file in its folder
(cometproc_settings.json) is offered as a profile too.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .paths import sub_dir

DEFAULTS_NAME = "Defaults"


def split_key(key: str) -> tuple[str, str]:
    section, _, name = key.partition(".")
    return section, name


def nest(flat: dict) -> dict:
    out: dict = {}
    for key, val in flat.items():
        sec, name = split_key(key)
        if not name:
            out[sec] = val
        else:
            out.setdefault(sec, {})[name] = val
    return out


def flatten(cfg: dict) -> tuple[dict, dict]:
    """(settings as {"section.key": value}, comments as {"section" or "": {"_comment": ...}})."""
    flat, comments = {}, {}
    for sec, items in (cfg or {}).items():
        if sec.startswith("_"):
            comments.setdefault("", {})[sec] = items
            continue
        if isinstance(items, dict):
            for k, v in items.items():
                if k.startswith("_"):
                    comments.setdefault(sec, {})[k] = v
                else:
                    flat[f"{sec}.{k}"] = v
        else:
            flat[sec] = items
    return flat, comments


def _same(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b or (type(a) is type(b) and a == b)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return float(a) == float(b)
    return a == b


# --------------------------------------------------------------------------- values <-> text
def format_value(value, typ: str = "") -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list) and all(_plain(v) for v in value):
        return ", ".join(str(v) for v in value)            # natural, eye: not ["natural", "eye"]
    if isinstance(value, (list, dict)):
        return json.dumps(value)
    return str(value)


def _plain(v) -> bool:
    """A list item the Settings tab can show bare: a number, or text with no comma or bracket in it."""
    if isinstance(v, bool) or v is None:
        return False
    if isinstance(v, (int, float)):
        return True
    return isinstance(v, str) and bool(v.strip()) and not any(c in v for c in ',[]{}"') and v == v.strip()


def parse_value(text: str, typ: str, default=None):
    """The value typed into the form, as the setting's type. Raises ValueError with a readable message."""
    t = (typ or "").lower()
    s = text.strip()
    nullable = "null" in t or default is None
    if s == "" and nullable:
        return None
    if t in _PARSERS:
        return _PARSERS[t](s)
    if t == "list" and not s.startswith("["):              # natural, eye (as the tab shows a list)
        return _parse_list_text(s)
    if t in ("list", "dict"):
        return _parse_json_of(s, t)
    if t == "str":
        return text
    # number|null, NoneType or unknown: JSON if it parses, else text
    try:
        return json.loads(s)
    except ValueError:
        return text


def _parse_bool(s: str) -> bool:
    """true/1/yes/on or false/0/no/off, any case."""
    if s.lower() in ("true", "1", "yes", "on"):
        return True
    if s.lower() in ("false", "0", "no", "off"):
        return False
    raise ValueError("expected true or false")


def _parse_int(s: str) -> int:
    """A whole number, also written as a float with nothing after the point (4.0, 1e3)."""
    try:
        return int(s)
    except ValueError:
        f = float(s)
        if f.is_integer():
            return int(f)
        raise ValueError("expected a whole number") from None


def _parse_float(s: str) -> float:
    """A number."""
    try:
        return float(s)
    except ValueError:
        raise ValueError("expected a number") from None


_PARSERS = {"bool": _parse_bool, "int": _parse_int, "float": _parse_float}


def _parse_list_text(s: str) -> list:
    """A list typed as comma-separated items: numbers stay numbers, everything else is text."""
    out = []
    for part in (x.strip() for x in s.split(",")):
        if not part:
            continue
        try:
            v = json.loads(part)
            out.append(v if isinstance(v, (int, float)) and not isinstance(v, bool) else part)
        except ValueError:
            out.append(part)
    return out


def _parse_json_of(s: str, t: str):
    """A list or dict typed as JSON, checked to be that type."""
    try:
        v = json.loads(s)
    except ValueError as e:
        raise ValueError(f"expected JSON ({'[...]' if t == 'list' else '{...}'}): {e}") from None
    if t == "list" and not isinstance(v, list):
        raise ValueError("expected a list in [ ]")
    if t == "dict" and not isinstance(v, dict):
        raise ValueError("expected an object in { }")
    return v


_KINDS = {"bool": "true or false", "int": "a whole number", "float": "a number", "str": "text", "list": "a list",
          "dict": "an object", "tuple": "a list"}


_FITS = {"bool": lambda v: isinstance(v, bool),
         "int": lambda v: not isinstance(v, bool) and (isinstance(v, int)
                                                       or (isinstance(v, float) and v.is_integer())),
         "float": lambda v: not isinstance(v, bool) and isinstance(v, (int, float)),
         "str": lambda v: isinstance(v, str), "list": lambda v: isinstance(v, list),
         "tuple": lambda v: isinstance(v, list), "dict": lambda v: isinstance(v, dict)}


def check_value(value, spec: dict) -> str:
    """Whether a value from a settings file fits the setting: "" when it does, else why not, in words. A setting
    whose default is null (type "number|null") takes anything, as the Settings tab does."""
    typ = (spec.get("type") or "").lower()
    if value is None:
        return "" if ("null" in typ or spec.get("default") is None) else "expected a value, not null"
    kinds = {k for k in re.split(r"[|, ]+", typ) if k and k not in ("null", "none", "nonetype")}
    if spec.get("names") and _FITS["float"](value):        # one of its choices, or a number in their place
        return ""
    return _choice_problem(value, spec.get("choices")) or _kind_problem(value, kinds)


def _choice_problem(value, choices) -> str:
    if choices and value not in choices:
        return "expected one of " + ", ".join(format_value(c) for c in choices) + f" (it has {format_value(value)})"
    return ""


def _kind_problem(value, kinds: set[str]) -> str:
    """Why a value is none of the kinds a setting takes; "" when it is one, or a kind isn't one checked here."""
    if not kinds or not kinds <= set(_KINDS) or any(_FITS[k](value) for k in kinds):
        return ""
    want = " or ".join(dict.fromkeys(_KINDS[k] for k in sorted(kinds)))
    return f"expected {want} (it has {json.dumps(value)[:40]})"


def check_config(cfg: dict, settings: list[dict]) -> tuple[dict, dict, list[str]]:
    """A settings file read for import: (its settings as {"section.key": value}, {key: why it doesn't fit} for the
    values that don't fit their setting, the keys the tool doesn't have)."""
    flat, _ = flatten(cfg)
    specs = {s["key"]: s for s in settings}
    problems = {k: why for k, v in flat.items() if k in specs and (why := check_value(v, specs[k]))}
    return flat, problems, [k for k in flat if k not in specs]


def export_config(values: dict, settings: list[dict], comments: dict | None, tool: str, note: str) -> dict:
    """A tool's settings as a file to keep or take to another computer: the profile's file (the settings that
    differ from the defaults, and its comments), marked with the tool it's for and where it came from."""
    cfg = build_config(values, settings, comments)
    return {"_tool": tool, "_exported": note, **{k: v for k, v in cfg.items() if k not in ("_tool", "_exported")}}


# --------------------------------------------------------------------------- profiles
TOOL_FOLDER_NAME = "Tool folder settings"


@dataclass
class Profile:
    name: str
    path: Path | None          # None for the built-in defaults
    kind: str                  # defaults | tool | user

    @property
    def display(self) -> str:
        """The profile's name in the window, and in the Queue's Settings column: a settings file in the tool's
        folder is "Tool folder settings", not its file name ("lunarproc_settings")."""
        return TOOL_FOLDER_NAME if self.kind == "tool" else self.name

    @property
    def label(self) -> str:
        """Its entry in the Profile list (the file's name too, for a settings file in the tool's folder)."""
        if self.kind == "tool":
            return f"{TOOL_FOLDER_NAME} ({self.path.name if self.path else self.name + '.json'})"
        return self.name


def user_profile_dir(tool_name: str) -> Path:
    return sub_dir("profiles") / tool_name


def safe_name(name: str) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return s or "profile"


def list_profiles(tool_name: str, tool_settings_files: list[Path]) -> list[Profile]:
    out = [Profile(DEFAULTS_NAME, None, "defaults")]
    for p in tool_settings_files:
        out.append(Profile(p.stem, p, "tool"))
    d = user_profile_dir(tool_name)
    if d.is_dir():
        for p in sorted(d.glob("*.json"), key=lambda q: q.stem.lower()):
            out.append(Profile(p.stem, p, "user"))
    return out


@dataclass
class LoadedProfile:
    values: dict              # {"section.key": value}, as stored (may include unknown keys)
    comments: dict
    unknown: list[str]        # keys the tool doesn't have (any more)


def load_profile(path: Path | None, settings: list[dict]) -> LoadedProfile:
    if path is None:
        return LoadedProfile({}, {}, [])
    cfg = json.loads(path.read_text(encoding="utf-8"))
    flat, comments = flatten(cfg)
    known = {s["key"] for s in settings}
    return LoadedProfile(flat, comments, [k for k in flat if k not in known])


def overrides_only(values: dict, settings: list[dict]) -> dict:
    """Keep the known settings that differ from the tool's defaults."""
    defaults = {s["key"]: s.get("default") for s in settings}
    return {k: v for k, v in values.items() if k in defaults and not _same(v, defaults[k])}


def build_config(values: dict, settings: list[dict], comments: dict | None = None) -> dict:
    cfg = nest(overrides_only(values, settings))
    for sec, items in (comments or {}).items():
        if sec == "":
            cfg = {**items, **cfg}
        elif sec in cfg and isinstance(cfg[sec], dict):
            cfg[sec] = {**items, **cfg[sec]}
    return cfg


def save_profile(path: Path, values: dict, settings: list[dict], comments: dict | None = None) -> None:
    cfg = build_config(values, settings, comments)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
