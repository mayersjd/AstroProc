"""The colour matrix of a camera behind a light-pollution filter (#1290).

A camera's colour matrix turns its red, green and blue into real colours for light that reaches the camera whole. A
filter that takes out part of the spectrum changes what the camera records of each colour, so the matrix no longer
fits, and star colours come out paler or stronger than without the filter. The light curves (curves.py) say by how
much: `adjustment` fits one matrix to the camera's curves with the filter and one without, to the same smooth
lights, and gives what turns the second into the first. Applied after the camera's own matrix is known, it keeps
white white, and the error of a typical curve that stands in for the camera's own mostly cancels.

The filter's name comes from the gear file, which can be wrong or out of date. So the stars have the last word
(`agrees`): behind the named filter their measured colours have to follow from blue stars to red ones as typical
star spectra say, and clearly better so than without a filter. Else the matrix stays as it is.

Not adjusted at all: a filter without a curve; narrow bands, which leave too little starlight to judge by; a camera
without colour or with its own filter replaced; and a filter that changes the colours so much (LIMIT) that a small
error in a typical curve would do more harm than the adjustment does good.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import curves, starcolour

DATA = Path(__file__).resolve().parent / "data" / "star_spectra.json"
NM = np.arange(380.0, 721.0, 5.0)
LIMIT = 1.2             # no part of the matrix may change by more (an L-Pro 0.3, CLS filters 0.6 to 1.1, UHC filters over 2)
DRIFT = 0.15            # the stars' colours may drift by so much per magnitude of BP-RP from what the filter gives
LEAD = 0.6              # and by at most this share of their drift from what no filter gives
REDDEST = 1.6           # redder stars are left out: many are ordinary stars behind dust, with another spectrum
MIN_STARS = 20
KINDS = ("light-pollution", "uv-ir-cut", "nd", "other")         # the filters this is for (gear.FILTER_KINDS)


def black_body(t: float) -> np.ndarray:
    """A black body's photons at NM."""
    return NM ** -4.0 / np.expm1(1.4388e7 / (NM * float(t)))


@lru_cache(maxsize=1)
def _smooth_lights() -> np.ndarray:
    """Lights with a smooth spectrum, as most things have: black bodies with broad waves over them."""
    waves = [1 + 0.6 * np.sin(2 * np.pi * (NM - 380) / length + turn)
             for length in (250, 400, 700, 1200) for turn in np.arange(6) * np.pi / 3]
    return np.array([black_body(t) * w for t in (3000, 4000, 5000, 6500, 8500, 12000) for w in waves])


def _seen(spectra: np.ndarray) -> np.ndarray:
    """Linear sRGB of spectra in photons."""
    eye = np.column_stack([np.interp(NM, starcolour._LAM, starcolour._CMF[:, i]) for i in range(3)])
    return ((spectra / NM) @ eye) @ starcolour._XYZ_TO_SRGB.T


def fitted_matrix(rgb: np.ndarray, white_k: float) -> np.ndarray:
    """The matrix from a camera's colours (a white star 1, 1, 1) to linear sRGB that fits smooth lights best and
    keeps white white. rgb: (3, wavelengths), the camera's response at NM."""
    lights, white = _smooth_lights(), black_body(white_k)
    a, b = lights @ rgb.T / (white @ rgb.T), _seen(lights) / _seen(white)
    each = a.sum(axis=1, keepdims=True)
    a, b = a / each, b / each
    m = np.zeros((3, 3))
    for i in range(3):
        q = np.linalg.lstsq(np.column_stack([a[:, 1] - a[:, 0], a[:, 2] - a[:, 0]]), b[:, i] - a[:, 0], rcond=None)[0]
        m[i] = 1 - q.sum(), *q
    return m


def _responses(camera: dict, filters: list[dict], names: list[str]):
    """(the camera's response, each filter's light curve, "") for these, or (None, None, why there is none)."""
    if not filters:
        return None, None, "no filter in the gear setup"
    other = [n for n, f in zip(names, filters, strict=True) if f.get("kind", "other") not in KINDS]
    if other:
        return None, None, f"{other[0]} isn't a filter this works for (it is for light-pollution filters)"
    shapes = [curves.filter_curve(f) for f in filters]
    if None in shapes:
        return None, None, f"there is no light curve for {names[shapes.index(None)]}"
    camera_response = curves.camera_response(str(camera.get("name") or ""), str(camera.get("kind") or ""),
                                             camera.get("colour", True) is not False)
    if camera_response is None:
        return None, None, f"there is no light curve for the camera ({camera.get('name') or 'not named'})"
    return camera_response, shapes, ""


def adjustment(camera: dict, filters: list[dict], white_k: float = 5800.0) -> dict:
    """What to do for a gear file's camera and the filters in front of it: {"ok": True, "matrix": what to multiply
    the camera's colour matrix by, "with", "without": the responses at NM, "names"}, or {"ok": False, "why"}."""
    names = [str(f.get("name") or "filter") for f in filters]
    out = {"ok": False, "filters": names, "camera": camera.get("name")}
    camera_response, shapes, why = _responses(camera, filters, names)
    if why:
        return {**out, "why": why}
    plain = np.array([camera_response.at(nm) for nm in NM]).T
    passes = np.prod([[c.at(nm) or 0.0 for nm in NM] for c in shapes], axis=0)
    behind = plain * passes
    if (behind.sum(axis=1) <= 0.02 * plain.sum(axis=1)).any():
        return {**out, "why": f"{' and '.join(names)} leaves a colour almost without light"}
    m = fitted_matrix(behind, white_k) @ np.linalg.inv(fitted_matrix(plain, white_k))
    change = float(np.abs(m - np.eye(3)).max())
    out.update(change=round(change, 3), curves={"camera": camera_response.how, "filters": [c.how for c in shapes]})
    if not np.isfinite(change) or change > LIMIT:
        return {**out, "why": f"{' and '.join(names)} changes the colours too much to correct them safely"}
    return {**out, "ok": True, "matrix": m, "with": behind, "without": plain}


# ----------------------------------------------------------------------------------- the stars' word
@lru_cache(maxsize=1)
def _table() -> tuple[np.ndarray, np.ndarray]:
    d = json.loads(DATA.read_text(encoding="utf-8"))
    nm = d["from_nm"] + d["step_nm"] * np.arange(len(d["photons"][0]))
    return np.array(d["bprp"]), np.array([np.interp(NM, nm, np.log(row)) for row in d["photons"]])


def star_spectra(bprp: np.ndarray) -> np.ndarray:
    """A typical star's photons at NM for each BP-RP (the table's ends beyond them)."""
    at, logs = _table()
    return np.exp(np.column_stack([np.interp(bprp, at, logs[:, k]) for k in range(logs.shape[1])]))


def _ratios(rgb: np.ndarray) -> np.ndarray:
    with np.errstate(all="ignore"):
        return np.log(np.column_stack([rgb[:, 0] / rgb[:, 1], rgb[:, 2] / rgb[:, 1]]))


def drift(flux: np.ndarray, expected: np.ndarray, bprp: np.ndarray) -> float:
    """How fast the stars' measured colours leave the expected ones from blue stars to red ones: the slopes of
    ln red/green and ln blue/green against BP-RP, together. A constant difference is the balance, not drift."""
    d = _ratios(flux) - _ratios(expected)
    ok = np.isfinite(d).all(axis=1)
    x, slopes = bprp[ok], []
    for y in d[ok].T:
        use = np.ones(len(y), bool)
        for _ in range(4):
            line = np.polyfit(x[use], y[use], 1)
            off = y - np.polyval(line, x)
            new = np.abs(off) <= 3 * 1.4826 * np.median(np.abs(off[use] - np.median(off[use]))) + 1e-9
            if new.sum() < MIN_STARS // 2:
                break
            use = new
        slopes.append(line[0])
    return float(np.hypot(*slopes))


def agrees(flux: np.ndarray, bprp: np.ndarray, adj: dict) -> dict:
    """Whether the stars look as they should behind the named filter: {"agrees", "drift", "drift_without", "stars"}.
    flux: each star's red, green and blue as the camera records them, in any balance."""
    keep = np.isfinite(bprp) & (bprp <= REDDEST) & (np.asarray(flux) > 0).all(axis=1)
    out = {"agrees": False, "stars": int(keep.sum()), "drift": None, "drift_without": None}
    if keep.sum() < MIN_STARS or np.std(bprp[keep]) < 0.1:
        return out
    light = star_spectra(bprp[keep])
    named, none = (drift(np.asarray(flux)[keep], light @ adj[k].T, bprp[keep]) for k in ("with", "without"))
    return {**out, "agrees": bool(named < DRIFT and named < LEAD * none), "drift": round(named, 3),
            "drift_without": round(none, 3)}
