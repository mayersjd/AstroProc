"""The gear check's record, in the one layout every tool writes (#335).

The single-frame tools (deepskyproc, cometproc, eclipseproc) write it as `gear.json` in the run
folder; the lucky-imaging tools (planetproc, solarproc, lunarproc) as "gear" in each capture's
`session.json` and `report.json`. AstroProc reads the one layout wherever it finds it.

    {"format": 1,
     "tool": "deepskyproc",
     "choice": "auto",            the run's --gear-setup (a setup's name, or "auto")
     "confirmed": false,          --gear-confirmed: carried on past a mismatch
     "paused_after": null,        the stage the run paused after for the gear, if it did
     "mismatches": [...],         every group's mismatches, each once
     "groups": {NAME: ENTRY, ...}}

and what else the check says of the whole run: "file" (the gear file read), "note" (no gear setups yet).
A group is what one setup was worked out for: deepskyproc's light groups (by focal length, ISO and
exposure), or ALL for a tool whose check covers all of a run's or capture's frames at once. An entry
holds the setup and its numbers: "setup", "how" (how it was matched), "camera", "pixel_um",
"focal_mm", "mirrored", "accessories", "expected_scale_arcsec_px", "mismatches", and what the tool
measured beside them under the names it always used ("frames", "frame_focal",
"measured_scale_arcsec_px", "implied_focal_mm", "scale_off", "measured", "disc_check" ...).

A record with the one ALL group also has that entry's keys at the top, where they were before format 1
("setup", "how", "focal_mm" ...), so a script that reads them there still works. They are the same values
again: read "groups". They go in a later major step.

Before format 1 each family wrote its own shape: a flat record (cometproc, eclipseproc, and a
capture's "gear" in the lucky-imaging tools) or one with "groups" (deepskyproc). `read` turns those
into this layout too, so runs made before read the same. Standard library only: AstroProc loads this
file from the tools folder as it is.
"""
from __future__ import annotations

FORMAT = 1
ALL = "all frames"                    # the one group of a check that covers all the frames at once

TOP = ("choice", "confirmed", "paused_after")    # the run's, not a group's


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


def from_check(tool: str, info: dict) -> dict:
    """The record of a tool's gear check as the tool keeps it while it runs: with "groups"
    (deepskyproc), or flat (one setup for all the frames: cometproc, eclipseproc, a capture)."""
    info = dict(info or {})
    if is_record(info):
        return dict(info, tool=info.get("tool") or tool or "")
    top = {k: info.pop(k, None) for k in TOP}
    if isinstance(info.get("groups"), dict):
        rec = record(tool, info["groups"], top["choice"], top["confirmed"], top["paused_after"], info.get("mismatches"))
    else:
        rec = record(tool, {ALL: info}, top["choice"], top["confirmed"], top["paused_after"],
                     list(info.get("mismatches") or []))
    # what else the check holds at its top ("file", "note"), and the older keys of a flat one, where they were
    return {**rec, **{k: v for k, v in info.items() if k not in rec}}


def to_check(rec: dict) -> dict:
    """The record back in the shape its tool keeps while it runs: flat for one ALL group, else with
    "groups". A record in an older shape comes back as it was."""
    if not is_record(rec):
        return dict(rec or {})
    top = {k: rec.get(k) for k in TOP}
    groups = rec.get("groups") or {}
    if list(groups) == [ALL]:
        out = dict(groups[ALL], choice=top["choice"], confirmed=top["confirmed"])
        if top["paused_after"] is not None:
            out["paused_after"] = top["paused_after"]
        return out
    return {**{k: v for k, v in rec.items() if k not in ("format", "tool")}, "groups": {k: dict(v) for k, v in groups.items()},
            "mismatches": list(rec.get("mismatches") or [])}


def is_record(d) -> bool:
    return isinstance(d, dict) and d.get("format") == FORMAT and isinstance(d.get("groups"), dict)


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
