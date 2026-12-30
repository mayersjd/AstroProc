"""The gear check's record, in the one layout every tool writes (#335).

The single-frame tools (deepskyproc, cometproc, eclipseproc) write it as `gear.json` in the run
folder; the lucky-imaging tools (planetproc, solarproc, lunarproc) as "gear" in each capture's
`session.json` and `report.json`. AstroProc reads the one layout wherever it finds it.

    {"format": 2,
     "tool": "deepskyproc",
     "choice": "auto",            the run's --gear-setup (a setup's name, or "auto")
     "confirmed": false,          --gear-confirmed: carried on past a mismatch
     "paused_after": null,        the stage the run paused after for the gear, if it did
     "mismatches": [...],         every group's mismatches, each once
     "groups": {NAME: ENTRY, ...}}

and, when the check has them, "file" (the gear file read) and "note" (no gear setups yet).
A group is what one setup was worked out for: deepskyproc's light groups (by focal length, ISO and
exposure), or ALL for a tool whose check covers all of a run's or capture's frames at once. An entry
holds the setup and its numbers: "setup", "how" (how it was matched), "camera", "pixel_um",
"focal_mm", "mirrored", "accessories", "expected_scale_arcsec_px", "mismatches", and what the tool
measured beside them under the names it always used ("frames", "frame_focal",
"measured_scale_arcsec_px", "implied_focal_mm", "scale_off", "measured", "disc_check" ...).

Runs made before read the same, because `read` turns every older shape into this one. In format 1 a
record with the one ALL group also had that entry's keys at the top; format 2 took those copies out.
Before format 1 each family wrote its own shape: a flat record (cometproc, eclipseproc, and a
capture's "gear" in the lucky-imaging tools) or one with "groups" (deepskyproc). Standard library
only: AstroProc loads this file from the tools folder as it is.
"""
from __future__ import annotations

FORMAT = 2
READS = (1, FORMAT)                   # the formats is_record takes
ALL = "all frames"                    # the one group of a check that covers all the frames at once

TOP = ("choice", "confirmed", "paused_after")    # the run's, not a group's
NOTES = ("file", "note")                         # the run's too, only in a record that has them


def _mismatches(groups: dict) -> list:
    out: list = []
    for e in groups.values():
        for m in (e.get("mismatches") or []) if isinstance(e, dict) else []:
            if m not in out:
                out.append(m)
    return out


def record(tool: str, groups: dict, choice=None, confirmed=False, paused_after=None, mismatches=None) -> dict:
    """The record of a gear check: `groups` {name: entry}; the mismatches default to the groups'."""
    groups = {str(k): dict(v) for k, v in (groups or {}).items() if isinstance(v, dict)}
    return {"format": FORMAT, "tool": tool or "", "choice": choice, "confirmed": bool(confirmed),
            "paused_after": paused_after,
            "mismatches": list(mismatches) if mismatches is not None else _mismatches(groups),
            "groups": groups}


def _notes(d: dict) -> dict:
    return {k: d[k] for k in NOTES if k in d}


def from_check(tool: str, info: dict) -> dict:
    """The record of a tool's gear check as the tool keeps it while it runs: with "groups"
    (deepskyproc), or flat (one setup for all the frames: cometproc, eclipseproc, a capture). A record
    comes back in this format, whichever it was written in."""
    info = dict(info or {})
    if is_record(info):
        tool, groups = info.get("tool") or tool, info["groups"]
        if list(groups) == [ALL]:                # format 1 had "file" and "note" in the entry as well
            groups = {ALL: {k: v for k, v in groups[ALL].items() if k not in NOTES}}
    elif isinstance(info.get("groups"), dict):
        groups = info["groups"]
    else:
        groups = {ALL: {k: v for k, v in info.items() if k not in TOP + NOTES}}
        info.setdefault("mismatches", [])
    rec = record(tool, groups, *(info.get(k) for k in TOP), info.get("mismatches"))
    return {**rec, **_notes(info)}


def to_check(rec: dict) -> dict:
    """The record back in the shape its tool keeps while it runs: flat for one ALL group, else with
    "groups". A record from before format 1 comes back as it was."""
    if not is_record(rec):
        return dict(rec or {})
    top = {k: rec.get(k) for k in TOP}
    groups = rec.get("groups") or {}
    if list(groups) == [ALL]:
        out = dict(groups[ALL], choice=top["choice"], confirmed=top["confirmed"], **_notes(rec))
        if top["paused_after"] is not None:
            out["paused_after"] = top["paused_after"]
        return out
    return {**top, "mismatches": list(rec.get("mismatches") or []), "groups": {k: dict(v) for k, v in groups.items()},
            **_notes(rec)}


def is_record(d) -> bool:
    return isinstance(d, dict) and d.get("format") in READS and isinstance(d.get("groups"), dict)


def looks_like_check(d) -> bool:
    """A gear check in any shape, new or old (not some other file's dict)."""
    return isinstance(d, dict) and (is_record(d) or isinstance(d.get("groups"), dict)
                                    or any(k in d for k in ("setup", "how", "choice", "candidates", "capture_camera", "frames")))


def read(d, tool: str = "") -> dict | None:
    """Any gear check, new or old, in this layout; None when `d` isn't one."""
    if not looks_like_check(d):
        return None
    return from_check(tool, d)


def entries(rec: dict) -> list[tuple[str, dict]]:
    """A record's groups as (name, entry), in order."""
    return [(k, v) for k, v in ((rec or {}).get("groups") or {}).items() if isinstance(v, dict)]


def first(rec: dict) -> dict:
    """The first group's entry ({} for none): a capture's whole check."""
    es = entries(rec)
    return es[0][1] if es else {}


def capture(gear) -> dict | None:
    """A capture's gear check (report.json's or session.json's "gear", new or old) in the shape the
    lucky-imaging tools keep while they run: flat. None for none."""
    rec = read(gear) if gear is not None else None
    return None if rec is None else to_check(rec)


def on_disk(result: dict, tool: str) -> dict:
    """A capture's result as report.json holds it: its "gear" in this layout, and nothing whose name
    starts with "_" (kept while the tool runs only)."""
    out = {k: v for k, v in result.items() if not k.startswith("_")}
    if isinstance(out.get("gear"), dict):
        out["gear"] = from_check(tool, out["gear"])
    return out
