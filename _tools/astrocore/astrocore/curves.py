"""How much light of each colour a filter passes and a camera records (#1284).

A filter's curve, `filter_curve(entry)`, comes from the first of these that the gear entry has:

1. a transmission curve read off its maker's chart (data/light_curves.json, named by the entry's `curve`);
2. its narrow bands, [centre, width] or [centre, width, peak] each (`bands_nm`), or `centre_nm` and
   `bandwidth_nm`: worked out with steep edges, half of the peak at half the width from the centre;
3. a neutral density: the same share of every colour.

A filter with none of them has no curve, and None says so; it is never guessed. An entry added to a gear file
before curves came in is found again in the built-in list by its name.

A camera's response, `camera_response(name)`, is its measured red, green and blue sensitivity where there is one,
else a typical one, and `how` says which. A one-shot-colour astronomy camera gets the typical one too: its red end
is then too low, since the measured cameras have an infrared-cut filter that weakens H-alpha. Mono cameras have
none, and nor have cameras whose own filter was replaced for astronomy.

`recorded(spectrum, response, filters)` adds it up: the red, green and blue that a light makes. A spectrum is a
function of the wavelength (nm), or a list of lines [(nm, strength), ...]. Outside the wavelengths that a curve
covers, its light is left out and `covered` says how much of the camera's response was covered.

Standard library only: AstroProc's window reads this file too.
"""
from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
COLOURS = ("red", "green", "blue")
# wavelengths in air (nm), NIST Atomic Spectra Database
NEBULA_LINES = {"H-beta": 486.13, "O III": 500.68, "H-alpha": 656.28, "N II": 658.34, "S II": 671.64}
LAMP_LINES = {"mercury": (435.83, 546.07, 576.96, 579.07), "sodium": (589.00, 589.59)}
PEAK = 0.9                  # a narrow band's peak when its maker gives none
EDGE = 4                    # how steep a worked-out band's edges are: 1 / (1 + |2 (nm - centre) / width|^EDGE),
                            # as the dual-band filters' makers draw them (dev/read_filter_charts.py)
# cameras sold with their infrared-cut filter replaced: no measured or typical curve fits their red end
ASTRO_MODIFIED = ("Canon EOS 20Da", "Canon EOS 60Da", "Canon EOS Ra", "Nikon D810A")


@dataclass(frozen=True)
class Curve:
    """The share of light a filter passes (0..1), wavelength by wavelength."""
    name: str
    how: str                            # where it comes from, in words
    source: str = ""
    from_nm: float = 0.0
    step_nm: float = 1.0
    share: tuple[float, ...] = ()       # sampled; empty for a curve that is worked out
    bands: tuple[tuple[float, float, float], ...] = ()      # (centre, width, peak)
    flat: float | None = None           # the same at every wavelength

    def at(self, nm: float) -> float | None:
        """The share passed at a wavelength; None where the curve says nothing."""
        if self.flat is not None:
            return self.flat
        if self.bands:
            return max(p / (1 + abs(2 * (nm - c) / w) ** EDGE) for c, w, p in self.bands)
        return _sample(self.share, self.from_nm, self.step_nm, nm)

    @property
    def span(self) -> tuple[float, float] | None:
        """The wavelengths it covers; None for all of them."""
        return (self.from_nm, self.from_nm + self.step_nm * (len(self.share) - 1)) if self.share else None


@dataclass(frozen=True)
class Response:
    """A colour camera's sensitivity to each wavelength, as a share of its green's peak."""
    name: str
    how: str
    measured: bool
    source: str
    from_nm: float
    step_nm: float
    red: tuple[float, ...]
    green: tuple[float, ...]
    blue: tuple[float, ...]

    def at(self, nm: float) -> tuple[float, float, float]:
        """(red, green, blue) at a wavelength; 0 outside the measured range."""
        return tuple(_sample(getattr(self, c), self.from_nm, self.step_nm, nm) or 0.0 for c in COLOURS)


@dataclass(frozen=True)
class Recorded:
    rgb: tuple[float, float, float]
    covered: float                      # the share of the camera's response where every filter's curve is known


def _sample(values, first: float, step: float, nm: float) -> float | None:
    x = (nm - first) / step
    if x < 0 or x > len(values) - 1:
        return None
    i = min(int(x), len(values) - 2)
    return values[i] + (x - i) * (values[i + 1] - values[i])


@lru_cache(maxsize=1)
def _data() -> dict:
    return json.loads((DATA / "light_curves.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _built_in() -> dict:
    """The built-in gear list's filters and cameras by name."""
    db = json.loads((DATA / "gear_db.json").read_text(encoding="utf-8"))
    return {part: {e["name"]: e for e in db[part]} for part in ("filters", "cameras")}


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


# ----------------------------------------------------------------------------------- filters
def filter_curve(f: dict) -> Curve | None:
    """The curve of a gear file's or the built-in list's filter; None when nothing says what it passes."""
    own = _curve_of(f)
    if own is not None:
        return own
    listed = _built_in()["filters"].get(re.sub(r" \(\d+\)$", "", str(f.get("name") or "")))
    return _curve_of(listed) if listed is not None and listed is not f else None


def _curve_of(f: dict) -> Curve | None:
    name = str(f.get("name") or "filter")
    rec = _data()["filters"].get(f.get("curve"))
    if rec:
        return Curve(name, rec["how"], rec["source"], rec["from_nm"], rec["step_nm"],
                     tuple(p / 100 for p in rec["percent"]))
    bands = _bands(f)
    if bands:
        peak = "" if all(len(b) > 2 for b in f.get("bands_nm") or []) and f.get("bands_nm") else \
            f", with a peak of {PEAK:.0%} assumed"
        return Curve(name, f"worked out from the centre and width its maker gives{peak}", bands=bands)
    if f.get("kind") == "nd":
        t, od = _num(f.get("transmission")), _num(f.get("od"))
        share = t if t and 0 < t <= 1 else 10 ** -od if od is not None and od >= 0 else None
        if share is not None:
            return Curve(name, "neutral density: the same share of every colour", flat=share)
    return None


def _bands(f: dict) -> tuple[tuple[float, float, float], ...]:
    given = f.get("bands_nm") or ([[f.get("centre_nm"), f.get("bandwidth_nm")]] if f.get("centre_nm") else [])
    out = []
    for b in given:
        v = [_num(x) for x in b] if isinstance(b, (list, tuple)) else []
        if len(v) not in (2, 3) or any(x is None or x <= 0 for x in v):
            return ()
        out.append((v[0], v[1], min(v[2], 1.0) if len(v) == 3 else PEAK))
    return tuple(out)


# ----------------------------------------------------------------------------------- cameras
def camera_response(name: str, kind: str = "", colour: bool = True) -> Response | None:
    """A camera's colour response, by its name in the gear list: measured, else typical. None for a mono camera
    and for one whose own filter was replaced."""
    listed = _built_in()["cameras"].get(name) or {}
    if not colour or listed.get("colour") is False or name in ASTRO_MODIFIED:
        return None
    rec = _data()["cameras"].get(name)
    if rec:
        return _response(name, rec, "measured", True)
    typ = _data()["typical"]
    maker = next((m for m in ("Canon", "Nikon") if name.startswith(m)), "any")
    how = typ[maker]["how"]
    if (kind or listed.get("kind")) == "astro":
        how += "; an astronomy camera records more of the deepest red"
    return _response(name, typ[maker], how, False)


def _response(name: str, rec: dict, how: str, measured: bool) -> Response:
    return Response(name, how, measured, rec["source"], rec["from_nm"], rec["step_nm"],
                    *(tuple(v / 1000 for v in rec[c]) for c in COLOURS))


# ----------------------------------------------------------------------------------- adding it up
def recorded(spectrum: Callable[[float], float] | Iterable[tuple[float, float]], response: Response,
             filters: Iterable[Curve] = ()) -> Recorded:
    """The red, green and blue that a light makes in the camera through the filters (any unit: compare two)."""
    filters = tuple(filters)
    n = len(response.green)
    end = response.from_nm + response.step_nm * (n - 1)

    def through(nm: float) -> float | None:
        t = 1.0
        for c in filters:
            s = c.at(nm)
            if s is None:
                return None
            t *= s
        return t
    grid = [response.from_nm + i for i in range(int(end - response.from_nm) + 1)]
    whole = known = 0.0
    total = [0.0, 0.0, 0.0]
    lines = None if callable(spectrum) else list(spectrum)
    for nm in grid:
        r = response.at(nm)
        t = through(nm)
        whole += sum(r)
        if t is None:
            continue
        known += sum(r)
        if lines is None:
            s = spectrum(nm) * t
            for i in range(3):
                total[i] += s * r[i]
    for nm, strength in lines or ():
        t = through(nm)
        if t is not None:
            for i, v in enumerate(response.at(nm)):
                total[i] += strength * t * v
    return Recorded(tuple(total), known / whole if whole else 0.0)


def passed(spectrum, response: Response, filters: Iterable[Curve]) -> tuple[float | None, ...]:
    """The share of the light's red, green and blue that the filters leave; None for a colour that the light
    doesn't make in this camera."""
    spectrum = spectrum if callable(spectrum) else list(spectrum)
    bare, with_ = recorded(spectrum, response), recorded(spectrum, response, filters)
    return tuple(b / a if a > 0 else None for a, b in zip(bare.rgb, with_.rgb, strict=True))
