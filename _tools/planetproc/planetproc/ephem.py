"""How big a planet looks on a date: JPL Horizons (through astrocore.horizons, cached) or the
built-in ephemeris (astrocore.planets) when Horizons can't be reached.
"""
from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

# the planets' sizes, poles and built-in positions are astrocore's; these names stay for planetproc's code
from astrocore.planets import (  # noqa: F401
    ARCSEC_PER_RAD,
    AU_KM,
    EQ_DIAMETER_KM,
    HORIZONS_ID,
    POLAR_RATIO,
    POLES,
    SATURN_POLE,
    SATURN_RING_RATIO,
    builtin,
    central_meridians,
    geocentric,
    saturn_ring_tilt,
    sub_earth_latitude,
)

_HORIZONS_DOWN = False      # after one failure, don't wait on Horizons again in this process


def _horizons_diameter(planet: str, start: dt.datetime, stop: dt.datetime, mid: dt.datetime, cache_dir, fetch):
    """The angular diameter from JPL Horizons (or its cache): (result, None), or (None, why not)."""
    try:
        from astrocore import horizons
        r = horizons.query(HORIZONS_ID[planet], start, stop, {}, step_min=10, timeout_s=15,
                           cache_dir=cache_dir, quantities="13,20", fetch=fetch)
        v = horizons.at(r["rows"], mid).get("ang_diam") if r.get("ok") else None
        if v is not None and math.isfinite(v) and v > 0:
            cached = str(r.get("source", "")).startswith("cache")
            return {"ang_diam": round(float(v), 3), "source": "JPL Horizons" + (" (cached)" if cached else "")}, None
        return None, r.get("error") or "no angular diameter in the answer"
    except Exception as e:  # noqa: BLE001 - astrocore missing or broken: use the built-in
        return None, f"{type(e).__name__}: {e}"


def angular_diameter(planet: str, start: dt.datetime, stop: dt.datetime | None = None,
                     cache_dir: Path | None = None, use_horizons: bool = True, fetch=None) -> dict | None:
    """The planet's equatorial angular diameter (arcsec) in the middle of a capture:
    {"ang_diam", "source"[, "horizons_error"][, "ring_tilt" (Saturn)]}; None for an unknown planet.
    Horizons answers are cached in cache_dir, so re-runs work offline."""
    global _HORIZONS_DOWN
    if planet not in EQ_DIAMETER_KM:
        return None
    stop = stop or start
    mid = start + (stop - start) / 2
    out = None
    err = None
    import os
    if os.environ.get("PLANETPROC_OFFLINE"):              # tests: never reach the internet
        use_horizons = False
    if use_horizons and not _HORIZONS_DOWN:
        out, err = _horizons_diameter(planet, start, stop, mid, cache_dir, fetch)
        if out is None:
            _HORIZONS_DOWN = True
    if out is None:
        b = builtin(planet, mid)
        out = {"ang_diam": round(b["ang_diam"], 3), "source": "built-in ephemeris"}
        if err:
            out["horizons_error"] = err
    if planet == "Saturn":
        out["ring_tilt"] = round(saturn_ring_tilt(mid), 2)
    return out


CM_NAMES = {"system_I": "I", "system_II": "II", "system_III": "III", "longitude": ""}


def central_meridian_at(planet: str, when: dt.datetime | None) -> dict | None:
    """The planet's central meridian longitudes (deg, west) at `when` (UTC), rounded to 0.1 deg, with
    the time: {"at_utc", "system_I", "system_II"} for Jupiter, {"at_utc", "system_III"} for Saturn,
    {"at_utc", "longitude"} for Mars; None for the other planets or with no time."""
    if when is None:
        return None
    cm = central_meridians(planet, when)
    if not cm:
        return None
    return {"at_utc": when.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            **{k: round(v, 1) for k, v in cm.items()}}


def central_meridian_mid(planet: str, start_utc: str | None, duration_s=None) -> dict | None:
    """central_meridian_at the middle of a capture that started at `start_utc` (ISO, UTC) and lasted
    `duration_s`; None when the start time isn't known (a date alone says nothing of the longitude)."""
    try:
        start = dt.datetime.strptime(str(start_utc)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None
    return central_meridian_at(planet, start + dt.timedelta(seconds=float(duration_s or 0) / 2.0))


def central_meridian_text(cm: dict | None) -> str:
    """"CM I 268.1°, II 72.7°" (Jupiter), "CM III 12.3°" (Saturn), "CM 111.5°" (Mars); "" for None."""
    if not cm:
        return ""
    parts = [f"{CM_NAMES[k]} {v:.1f}°".strip() for k, v in cm.items() if k in CM_NAMES]
    return "CM " + ", ".join(parts)
