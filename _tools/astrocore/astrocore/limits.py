"""Which values make sense for a setting, and which other settings it needs to do anything (#1288).

A setting can take one of its choices or a number: its range then has `names`, the number that each choice stands for.

A tool keeps two tables beside its settings' choices, by "section.key":

  RANGES   {"finish.saturation": span(0, 3, 0.05)}
  NEEDS    {"finish.ghs_b": [needs("finish.stretch_method", "ghs")]}

`settings.describe_settings` puts them into `info` (min, max, step and unit; depends_on), and the README's tables
and AstroProc's Settings tab are made from that. A range is a guide for a form, not a check: the tools take values
outside it unless they say otherwise. A setting's own words ("auto", null) always count as inside it.

`depends_on` is a list of conditions that must all hold, each one of

  {"key": K, "values": [...]}     K has one of these values, or, when K is a list, holds one of them ([] in the
                                  values stands for an empty list)
  {"key": K, "not": [...]}        K has none of them
  {"any": [condition, ...]}       at least one of these holds

Standard library only: the tools' `info` and AstroProc's window read this.
"""
from __future__ import annotations

import json


def span(low: float, high: float, step: float, unit: str = "") -> dict:
    """A setting's sensible range, the step for a slider, and its unit."""
    return {"min": low, "max": high, "step": step, **({"unit": unit} if unit else {})}


def needs(key: str, *values) -> dict:
    return {"key": key, "values": list(values)}


def unless(key: str, *values) -> dict:
    return {"key": key, "not": list(values)}


def either(*conditions: dict) -> dict:
    return {"any": list(conditions)}


def _same(a, b) -> bool:
    """Equal as JSON has it: 1 and 1.0 are, 1 and true aren't."""
    return a == b and type(a) is type(b) if isinstance(a, (bool, list)) or isinstance(b, (bool, list)) else a == b


def holds(condition: dict, values: dict) -> bool:
    """Whether a condition holds with these settings ({"section.key": value}). One about a setting that isn't there
    holds, and so does one of a kind that this version doesn't know: nothing is called idle on a guess."""
    if "any" in condition:
        return any(holds(c, values) for c in condition["any"])
    key = condition.get("key")
    if key not in values:
        return True
    v = values[key]
    have = [*v, list(v)] if isinstance(v, (list, tuple)) else [v]
    if "values" in condition:
        return any(_same(h, v) for h in have for v in condition["values"])
    if "not" in condition:
        return not any(_same(h, v) for h in have for v in condition["not"])
    return True


def idle(conditions, values: dict) -> dict | None:
    """The first condition that doesn't hold: why a setting does nothing now. None when it does something."""
    return next((c for c in conditions or [] if not holds(c, values)), None)


def _plain(v) -> str:
    return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)


def in_words(condition: dict, name=str, value=_plain, lists=()) -> str:
    """A condition as a person reads it: "finish.stretch_method is ghs". name and value: how to write a setting's key
    and one of its values; lists: the keys whose values are lists ("finish.looks has hdr")."""
    if "any" in condition:
        return ", or ".join(in_words(c, name, value, lists) for c in condition["any"])
    want = condition.get("values")
    which = [v for v in (condition.get("not") or [] if want is None else want) if v != []]
    if condition.get("key") in lists:
        verb = "doesn't have" if want is None else "has"
    else:
        verb = "is not" if want is None else "is"
    return f"{name(condition.get('key'))} {verb} " + " or ".join(value(v) for v in which)


def outside(spec: dict, value) -> str | None:
    """What is odd about a value against its range, or None. Words, lists and nothing are never outside."""
    low, high = spec.get("min"), spec.get("max")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if (low is None or value >= low) and (high is None or value <= high):
        return None
    unit = f" {spec['unit']}" if spec.get("unit") else ""
    return f"usually {low:g} to {high:g}{unit}" if low is not None and high is not None else \
        f"usually {low:g}{unit} or more" if low is not None else f"usually {high:g}{unit} or less"
