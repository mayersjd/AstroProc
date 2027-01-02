"""The gear a run used, for the Results tab: read from the tools' own records.

Every processing tool writes what its gear check found in one layout (astrocore.gearrecord, #335):
{"format": 2, "tool", "choice", "confirmed", "paused_after", "mismatches", "groups": {name: entry}},
one entry per light group (deepskyproc) or one for all the frames ("all frames"). It is:

* cometproc, eclipseproc, deepskyproc: `gear.json` in the night's or session's folder;
* planetproc, solarproc, lunarproc: "gear" in each capture's `session.json` and `report.json`.

Earlier runs have an older shape: format 1, which also had a single entry's keys at the top, or each
family's own from before it (flat, or with "groups" and no "format"). `as_record` turns those into the
layout, so everything after it reads one layout.

`find(folder, root)` looks in the folder and the folders above it (up to the `_processed` root),
so a run's subfolders (`finished\\`, `stacks\\`) show their run's gear too. `summary(record)`
turns a record into a few plain lines. Qt-free; never raises on odd files.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from . import outputs
from .helpers import finite_float

GEAR_JSON = "gear.json"
MAX_UP = 4                                 # folders above the one shown that are searched
FOCAL_CSV = "focal_lengths.csv"            # in the run, or in a deep-sky night's stacks folder


@dataclass
class GearLine:
    text: str
    kind: str = "info"                     # info | warning | ok


@dataclass
class GearInfo:
    source: Path                           # the file the record came from
    lines: list[GearLine] = field(default_factory=list)
    focal_csv: Path | None = None          # per-frame focal lengths (deepskyproc), if any

    @property
    def warnings(self) -> int:
        return sum(1 for ln in self.lines if ln.kind == "warning")


def _read(path: Path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError, UnicodeDecodeError):
        return None


FORMAT = 2                                 # astrocore.gearrecord's layout
ALL = "all frames"                         # its one group for a check that covers all the frames
_TOP = ("choice", "confirmed", "paused_after")
_NOTES = ("file", "note")                  # the whole run's too, only in a record that has them


def as_record(d) -> dict | None:
    """A gear check in the one layout (astrocore.gearrecord): as it is when it already is, else turned
    from a run's older shape (flat, or deepskyproc's "groups"). None when `d` isn't a gear check."""
    if not isinstance(d, dict):
        return None
    written = isinstance(d.get("groups"), dict)
    if d.get("format") == FORMAT and written:
        return d
    if not (written or any(k in d for k in ("setup", "how", "choice", "candidates", "capture_camera", "frames"))):
        return None
    if written:
        groups = {str(k): v for k, v in d["groups"].items() if isinstance(v, dict)}
        if list(groups) == [ALL]:          # format 1 had "file" and "note" in the entry as well
            groups = {ALL: {k: v for k, v in groups[ALL].items() if k not in _NOTES}}
    else:
        groups = {ALL: {k: v for k, v in d.items() if k not in _TOP + _NOTES}}
    return {"format": FORMAT, "tool": d.get("tool") or "", **{k: d.get(k) for k in _TOP},
            "mismatches": list(d.get("mismatches") or []), "groups": groups, **{k: d[k] for k in _NOTES if k in d}}


def _record_in(folder: Path) -> tuple[dict, Path] | None:
    """The gear check in a folder, in the one layout, and the file it came from."""
    p = outputs.find(folder, GEAR_JSON)
    if p.is_file():
        rec = as_record(_read(p))
        if rec is not None:
            return rec, p
    for name in ("session.json", "report.json"):
        p = outputs.find(folder, name)
        if p.is_file():
            d = _read(p)
            rec = as_record(d.get("gear")) if isinstance(d, dict) else None
            if rec is not None:
                return rec, p
    return None


def _within(folder: Path, root: Path | None) -> bool:
    if root is None:
        return True
    try:
        folder.resolve().relative_to(root.resolve())
        return True
    except (ValueError, OSError):
        return False


def find(folder: Path, root: Path | None = None) -> GearInfo | None:
    """The gear record for this folder or the nearest folder above it (not above root)."""
    cur = Path(folder)
    for _ in range(MAX_UP + 1):
        if not _within(cur, root):
            break
        if root is not None and cur.resolve() == Path(root).resolve():
            break                          # the _processed folder itself holds no run
        hit = _record_in(cur)
        if hit:
            rec, src = hit
            info = GearInfo(source=src, lines=summary(rec))
            run = outputs.result_of(src.parent)
            info.focal_csv = next((c for d in (run, run / "stacks") if (c := outputs.find(d, FOCAL_CSV)).is_file()), None)
            return info
        if cur.parent == cur:
            break
        cur = cur.parent
    return None


# --------------------------------------------------------------------------- formatting
def _mm(v) -> str:
    f = finite_float(v)
    return f"{f:.0f} mm" if f else ""


def _scale(v) -> str:
    f = finite_float(v)
    return f'{f:.3f}"/px' if f else ""


FIX_FOR_GOOD = "to make it permanent, assign the folder a setup or lock a setup to the camera in the Gear tab"


def _scale_pick_lines(e: dict, prefix: str = "") -> list[GearLine]:
    """A setup the measured image scale chose among the camera's setups, or couldn't."""
    sp = e.get("scale_pick")
    if not isinstance(sp, dict):
        return []
    if sp.get("chosen") and sp.get("first_listed"):              # the scale wasn't measured
        why = str(sp.get("why") or "the image scale couldn't be measured")
        return [GearLine(prefix + f"'{sp['chosen']}' taken, the first setup listed: {why}; {FIX_FOR_GOOD}", "warning")]
    if sp.get("chosen"):
        return [_scale_chosen_line(sp, prefix)]
    return [_scale_unchosen_line(sp, prefix)]


def _scale_chosen_line(sp: dict, prefix: str) -> GearLine:
    """The setup the measured image scale chose, with the runner-up and whether it was a tie."""
    text = f"chosen by the measured image scale {_scale(sp.get('measured_scale_arcsec_px'))}".rstrip()
    if sp.get("runner_up"):
        text += f" (runner-up '{sp['runner_up']}'" + (", which fits about equally)" if sp.get("tied") else ")")
    if sp.get("tied"):
        return GearLine(prefix + text + f"; the nearest was taken on a tie; {FIX_FOR_GOOD}", "warning")
    return GearLine(prefix + text + f"; {FIX_FOR_GOOD}")


def _scale_unchosen_line(sp: dict, prefix: str) -> GearLine:
    """The image scale couldn't choose: why, and the setups it had to choose among."""
    names = ", ".join(f"'{c.get('setup')}'" + (f" {_scale(c.get('expected_scale_arcsec_px'))}"
                                              if _scale(c.get("expected_scale_arcsec_px")) else "")
                      for c in sp.get("candidates") or [] if isinstance(c, dict))
    why = sp.get("why") or "it couldn't choose"
    return GearLine(prefix + f"the image scale couldn't choose the setup ({why}) among {names}; {FIX_FOR_GOOD}",
                    "warning")


def _setup_line(e: dict, prefix: str = "") -> GearLine:
    setup = e.get("setup")
    bits = []
    how = e.get("how")
    if setup:
        bits.append(f"setup '{setup}'" + (f" ({how})" if how else ""))
    elif e.get("candidates"):
        bits.append("setup to be chosen by the image scale among "
                    + ", ".join(f"'{c.get('setup')}'" for c in e["candidates"] if isinstance(c, dict)))
    else:
        bits.append("no gear setup" + (f" ({how})" if how else "")
                    + ": pixel size from the built-in camera list, focal length from EXIF")
    optics = ", ".join(x for x in (_mm(e.get("focal_mm")), _scale(e.get("expected_scale_arcsec_px"))) if x)
    if optics:
        bits.append(f"- {optics}")
    return GearLine(prefix + " ".join(bits))


def _measurements(e: dict) -> list[dict]:
    """A gear check entry's scale measurements: one per body (eclipseproc), else its one measurement
    (cometproc, deepskyproc, planetproc), else none."""
    meas = e.get("measured")
    if isinstance(meas, list):
        return [m for m in meas if isinstance(m, dict)]
    if finite_float(e.get("measured_scale_arcsec_px")):
        src = e.get("measured_from")
        if not src and isinstance(meas, dict):
            src = meas.get("used")
        return [{"from": src, "measured_scale_arcsec_px": e.get("measured_scale_arcsec_px"),
                 "implied_focal_mm": e.get("implied_focal_mm"), "scale_off": e.get("scale_off")}]
    return []


def _measured_line(m: dict, exp, prefix: str) -> GearLine | None:
    """One measurement's line: the scale, where it came from, the focal length it implies and how far
    it is off the setup's (exp, the expected scale) when known. None without a scale."""
    ms = finite_float(m.get("measured_scale_arcsec_px"))
    if not ms:
        return None
    text = f"measured {_scale(ms)}"
    if m.get("from"):
        text += f" from {m['from']}"
    f = finite_float(m.get("implied_focal_mm"))
    if f:
        text += f": about {f:.0f} mm"
    off = finite_float(m.get("scale_off"))
    if off is None and exp:
        off = ms / exp - 1
    kind = "info"
    if off is not None:
        text += f" ({abs(off) * 100:.0f}% {'coarser' if off > 0 else 'finer'} than the setup)"
        kind = "warning" if abs(off) > 0.10 else "ok"
    return GearLine(prefix + text, kind)


def _measured_lines(e: dict, prefix: str = "") -> list[GearLine]:
    """Measured image scale and the focal length it implies (one per measurement)."""
    exp = finite_float(e.get("expected_scale_arcsec_px"))
    lines = (_measured_line(m, exp, prefix) for m in _measurements(e))
    return [x for x in lines if x is not None]


def _frame_focal_lines(ff, prefix: str = "") -> list[GearLine]:
    """The per-frame focal lengths' summary (focal_lengths.csv): one record, or one per group."""
    if not isinstance(ff, dict) or not ff:
        return []
    if "frames" not in ff:                                  # eclipseproc: {group: summary}
        many = len(ff) > 1
        out: list[GearLine] = []
        for name, sub in ff.items():
            out += _frame_focal_lines(sub, prefix + (f"{name}: " if many else ""))
        return out
    pct, lo, hi, med = _focal_range(ff)
    text, bits = _focal_text(ff, pct, lo, hi, med, _focal_bits(ff, med))
    if text is None:
        return []
    if bits:
        text += " (" + ", ".join(bits) + ")"
    return [GearLine(prefix + text)]


def _focal_range(ff: dict) -> tuple[bool, float | None, float | None, float | None]:
    """Whether the range is 5-95 % of frames (eclipseproc), the range's ends and the median (mm)."""
    pct = ff.get("focal_min_mm") is None and ff.get("focal_p5_mm") is not None   # eclipseproc: 5-95 %
    lo = finite_float(ff.get("focal_p5_mm" if pct else "focal_min_mm"))
    hi = finite_float(ff.get("focal_p95_mm" if pct else "focal_max_mm"))
    med = finite_float(ff.get("focal_median_mm"))
    return pct, lo, hi, med


def _focal_bits(ff: dict, med: float | None) -> list[str]:
    """The details in brackets: the median, the drift over the night and the frames measured."""
    n, of = ff.get("frames"), ff.get("of_frames")
    bits = []
    if med:
        bits.append(f"median {med:.0f} mm")
    drift = finite_float(ff.get("drift_pct"))
    if drift is not None and drift >= 0.5:
        bits.append(f"drifting {drift:.1f}% over the night")
    if n:
        bits.append(f"{n} of {of} frames" if of and of != n else f"{n} frames")
    return bits


def _focal_text(ff: dict, pct: bool, lo, hi, med, bits: list[str]) -> tuple[str | None, list[str]]:
    """The line's text before the brackets (None when there is nothing to say) and the details left
    for the brackets: a range, one length, the median (then not repeated) or the scale's spread."""
    if lo and hi and round(lo) != round(hi):
        if pct:
            bits.insert(0, "5-95% of frames")
        return f"per frame: {lo:.0f}-{hi:.0f} mm", bits
    if lo and hi and not med:
        return f"per frame: {lo:.0f} mm", bits
    if med:
        return f"per frame: {med:.0f} mm", bits[1:]
    sp = finite_float(ff.get("spread_pct"))
    if sp is None:
        return None, bits
    return f"per frame: image scale within {sp:.2f}%", bits


def _setup_lines(groups: dict) -> list[GearLine]:
    """The setup, scale, measurement and focal-length lines of each group, named when there are two or more."""
    lines: list[GearLine] = []
    for name, e in groups.items():
        if not isinstance(e, dict):
            continue
        pre = f"{name}: " if len(groups) > 1 else ""
        lines.append(_setup_line(e, pre))
        lines += _scale_pick_lines(e, pre)
        lines += _measured_lines(e, pre)
        lines += _frame_focal_lines(e.get("frame_focal"), pre)
    return lines


def _listed_mismatches(rec: dict, groups) -> list[str]:
    """The record's mismatches, else its light groups' (each once)."""
    mism = [str(m) for m in (rec.get("mismatches") or []) if m]
    if not mism and isinstance(groups, dict):
        # deepskyproc keeps every group's mismatches at the top too; use the groups' only without them
        for e in groups.values():
            if isinstance(e, dict):
                mism += [str(m) for m in (e.get("mismatches") or []) if m and str(m) not in mism]
    return mism


def _mismatches(rec: dict, groups) -> list[str]:
    """What disagrees with the gear setup, each said once."""
    mism = _listed_mismatches(rec, groups)
    # deepskyproc lists a group's mismatch both with and without "<group>: " in front: keep one
    names = list(groups) if isinstance(groups, dict) else []
    prefixed = {m.split(": ", 1)[1] for m in mism if any(m.startswith(f"{n}: ") for n in names)}
    if len(names) <= 1:
        return [m for m in mism if not any(m.startswith(f"{n}: ") for n in names) or m.split(": ", 1)[1] not in mism]
    return [m for m in mism if m not in prefixed]


def summary(rec: dict) -> list[GearLine]:
    """A few plain lines about a gear record of any tool (in the one layout, or a run's older shape)."""
    rec = as_record(rec)
    if rec is None:
        return []
    groups = rec["groups"]
    lines = _setup_lines(groups)
    note = rec.get("note") or next((e.get("note") for e in groups.values() if e.get("note")), None)
    if note:
        lines.append(GearLine(str(note)))
    mism = _mismatches(rec, groups)
    for m in mism:
        lines.append(GearLine(m, "warning"))
    if mism:
        lines.append(GearLine("confirmed: the run carried on with this setup (--gear-confirmed)"
                              if rec.get("confirmed") else
                              "not confirmed: the run paused here for you to check the gear", "ok"
                              if rec.get("confirmed") else "warning"))
    return lines
