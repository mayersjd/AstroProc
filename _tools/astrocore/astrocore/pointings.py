"""Where a night's frames point, and which of them are one panel of a mosaic (#1309).

Capture programs write the target's place into a FITS header, as RA and Dec (NINA, SharpCap, ASIAIR). Frames whose places
are further apart than dithering, drift and re-centring explain are panels of a mosaic. Camera raws say nothing: there
a folder or file name does, such as "Panel 2".
"""
from __future__ import annotations

import math
import re
import statistics

SAME_PLACE = 0.35             # places nearer to each other than this share of the field's short side are one panel's
_NAME = re.compile(r"(?:^|[^a-z])(?:panel|pane|tile)[ _-]*(\d{1,3})(?!\d)", re.IGNORECASE)


def _sexagesimal(text: str) -> float | None:
    """"18 02 57" or "-24:21:03" as a number."""
    m = re.fullmatch(r"\s*([+-]?)(\d{1,3})[\s:hd]+(\d{1,2})(?:[\s:m]+(\d{1,2}(?:\.\d*)?)s?)?\s*", str(text))
    if not m:
        return None
    v = int(m[2]) + int(m[3]) / 60 + float(m[4] or 0) / 3600
    return -v if m[1] == "-" else v


def of_header(hdr: dict) -> dict:
    """{"ra_deg", "dec_deg", "field_deg"} as far as the header says: where the frame points, and its short side on the sky."""
    out = {}
    ra, dec = _sexagesimal(hdr.get("OBJCTRA", "")), _sexagesimal(hdr.get("OBJCTDEC", ""))
    if ra is not None and dec is not None:
        ra *= 15
    else:
        try:
            ra, dec = float(hdr["RA"]), float(hdr["DEC"])
        except (KeyError, TypeError, ValueError):
            ra = dec = None
    if ra is not None and 0 <= ra <= 360 and -90 <= dec <= 90 and (ra, dec) != (0.0, 0.0):
        out.update(ra_deg=round(ra, 5), dec_deg=round(dec, 5))
    try:
        um, focal, side = float(hdr["XPIXSZ"]), float(hdr["FOCALLEN"]), min(int(hdr["NAXIS1"]), int(hdr["NAXIS2"]))
        if um > 0 and focal > 0:
            out["field_deg"] = round(math.degrees(side * um / 1000 / focal), 4)
    except (KeyError, TypeError, ValueError):
        pass
    return out


def apart(a, b) -> float:
    """Degrees between two places (RA, Dec) on the sky."""
    (ra, da), (rb, db) = ((math.radians(v) for v in p) for p in (a, b))
    h = math.sin((db - da) / 2) ** 2 + math.cos(da) * math.cos(db) * math.sin((rb - ra) / 2) ** 2
    return math.degrees(2 * math.asin(min(1.0, math.sqrt(h))))


def clusters(places: list, near: float) -> list[list[int]]:
    """Which places (RA, Dec) belong together: each within near degrees of the first of its group, the largest group
    taken first. In the order of north to south, then of rising RA."""
    left = set(range(len(places)))
    out = []
    while left:
        around = {i: [j for j in left if apart(places[i], places[j]) <= near] for i in left}
        i = max(around, key=lambda k: (len(around[k]), -k))
        out.append(sorted(around[i]))
        left -= set(around[i])
    return sorted(out, key=lambda c: (-round(places[c[0]][1], 1), places[c[0]][0]))


def named(path: str) -> int | None:
    """The panel that a frame's name or one of its nearest folders gives, as in "Panel 2"."""
    for part in reversed(re.split(r"[\\/]", str(path))[-4:]):
        if m := _NAME.search(part):
            return int(m[1])
    return None


def panels(frames: list) -> list[list]:
    """The frames of one light group, a list for each panel; one list when nothing says that there are several."""
    known = [f for f in frames if math.isfinite(f.ra_deg) and math.isfinite(f.dec_deg)]
    fields = [f.field_deg for f in frames if math.isfinite(f.field_deg)]
    if known and len(known) == len(frames) and fields:
        got = clusters([(f.ra_deg, f.dec_deg) for f in known], SAME_PLACE * statistics.median(fields))
        return [[known[i] for i in c] for c in got]
    by_name: dict = {}
    for f in frames:
        by_name.setdefault(named(f.path), []).append(f)
    return [by_name[k] for k in sorted(by_name)] if len(by_name) > 1 and None not in by_name else [list(frames)]
