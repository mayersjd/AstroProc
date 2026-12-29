"""Which filter a mono camera's frame was taken through (#1307).

A mono camera records one colour at a time, through the filter that was in front of it. Its frames name the filter in
the FILTER keyword of their header, as NINA, SharpCap, ASIAIR and others write it, or else in the name of a folder
they are in. Many ways of writing one filter get one short name: "Luminance" and "lum" are L, "H-alpha 7nm" and
"Halpha" are Ha. A name that isn't known stays a filter of its own, so that its frames aren't mixed with others.

Only frames without a Bayer pattern are asked. A colour camera behind a filter isn't grouped by it.
"""
from __future__ import annotations

import re
from pathlib import Path

NAMES = {"L": ("l", "lum", "luminance", "luminosity", "clear"),
         "R": ("r", "red"), "G": ("g", "green"), "B": ("b", "blue"),
         "Ha": ("ha", "halpha", "hydrogenalpha", "h"),
         "OIII": ("oiii", "o3", "o"),
         "SII": ("sii", "s2", "s"),
         "Hb": ("hb", "hbeta")}
BROAD, NARROW = ("L", "R", "G", "B"), ("Ha", "OIII", "SII", "Hb")
NONE = ("", "none", "no filter", "nofilter", "unknown", "empty", "n a", "na", "null")
_BY_NAME = {n: k for k, names in NAMES.items() for n in names}


def _words(text: str) -> list[str]:
    t = re.sub(r"h[\s_-]*(alpha|beta)", r"h\1", str(text).lower())
    t = re.sub(r"\bo[\s_-]+(iii|3)\b", "oiii", t)
    t = re.sub(r"\bs[\s_-]+(ii|2)\b", "sii", t)
    return re.sub(r"[^a-z0-9.]+", " ", t).split()


def canonical(text: str) -> str:
    """A filter's short name from a header's: "L", "R", "G", "B", "Ha", "OIII", "SII" or "Hb", else its own
    letters and digits; "" for none."""
    w = _words(text)
    if " ".join(w) in NONE:
        return ""
    return _known(w) or re.sub(r"[^A-Za-z0-9]+", "-", str(text)).strip("-")[:24]


def _known(words: list[str]) -> str:
    """The filter that the words name: alone, beside a bandwidth ("7nm") or a maker; "" when none or several do. A
    single letter counts only alone, as an "L" also begins "L-Pro"."""
    rest = [x for x in words if not re.fullmatch(r"[0-9.]+(nm)?|nm|mm|filter", x)]
    if len(rest) == 1:
        m = re.fullmatch(r"([a-z]+[23]?)[0-9.]+(nm)?", rest[0])               # "ha7nm"
        return _BY_NAME.get(rest[0]) or (_BY_NAME.get(m[1], "") if m else "")
    found = {_BY_NAME[x] for x in rest if len(x) > 1 and x in _BY_NAME}
    return found.pop() if len(found) == 1 else ""


def _from_folder(path) -> str:
    """The filter that a folder names, the nearest one first; only names that say nothing else ("Ha", "OIII 3nm")."""
    for name in [p.name for p in Path(path).parents][:3]:
        w = [x for x in _words(name) if not re.fullmatch(r"[0-9.]+(nm)?|nm|filter|lights?|flats?", x)]
        if len(w) == 1 and w[0] in _BY_NAME:
            return _BY_NAME[w[0]]
    return ""


def _colourless(hdr: dict) -> bool:
    """A picture of one plane whose header names no Bayer pattern, from no camera known to be a colour one."""
    pattern = str(hdr.get("BAYERPAT", hdr.get("COLORTYP", "")) or "").strip()
    if pattern.upper() not in ("", "NONE", "MONO") or int(hdr.get("NAXIS", 2) or 2) > 2:
        return False
    from . import gear
    known = gear.database_camera(str(hdr.get("INSTRUME") or ""))
    return known is None or known.get("colour") is False


def of_frame(hdr: dict, path) -> str:
    """The filter of a mono camera's frame, from its header or else its folder; "" for a colour camera's frame, and
    when nothing says."""
    if not _colourless(hdr):
        return ""
    return canonical(hdr.get("FILTER") or "") or _from_folder(path)


def is_mono(hdr: dict, path) -> bool:
    """Whether the frame is known to be a mono camera's: its header has no Bayer pattern, and it names a filter or a
    camera that is mono."""
    if not _colourless(hdr):
        return False
    from . import gear
    return bool(of_frame(hdr, path)) or gear.database_camera(str(hdr.get("INSTRUME") or "")) is not None
