"""How high a night's target stood: per frame, over the session, and against the best that night and that
site could give.

Light from a low target crosses more air, so it arrives dimmer, redder and blurrier. The capture advice
(astrocore.advisor) says when a target was shot low and when it would have been higher; the session health
report (astrocore.health) keeps the change that comes with the height apart from cloud and from the focus; the
optics history (astrocore.history) has the height in each row.

  Track     a run's target, site and camera clock, and the heights they give: `altitudes(times)`,
            `session(times)`. `of_run` makes it from a run folder. With no site or no position it knows no
            height and says what is missing.
  airmass   how much air a height means, as a multiple of straight up

Every number that gives a height away has "altitude" or "airmass" in its key, and no height goes into the
log: with the time and the target it tells where the site is, and logs go into bug reports
(astrogui/core/scrub.py).
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import statistics
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from . import layout
from . import site as _site
from . import sunmoon
from .values import finite_float as _f

DARK_ALT = (-12.0, -6.0)    # the Sun below this: dark enough for a target to count (nautical dark, else civil dusk)
EPOCH = 0.25                # Julian centuries since J2000 for what hardly changes with the date: the year 2025
STEP_MIN = 10               # minutes between the night's points when looking for the highest
NO_SITE = "no observing site is saved (AstroProc's Site tab)"
NO_POSITION = "the target's place in the sky isn't known: its folder isn't named after a catalogued object, and nothing was plate-solved"
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


def airmass(alt: float) -> float:
    """The air the light crosses from this apparent altitude (deg), as a multiple of straight up: Kasten and
    Young's fit (1989), 2.0 at 30 deg and 38 at the horizon. nan below the horizon."""
    a = _f(alt)
    if not a >= 0:
        return float("nan")
    return 1.0 / (math.sin(math.radians(a)) + 0.50572 * (a + 6.07995) ** -1.6364)


@dataclass
class Track:
    """A run's target as one site saw it. Times are the camera's own (naive), as manifest.csv has them."""

    ra: float | None = None             # J2000, degrees
    dec: float | None = None
    lat: float | None = None
    lon: float | None = None
    timezone: str = "local"             # the zone the camera's clock ran in (astrocore.site.to_utc)
    elevation_m: float = 0.0
    clock_offset_s: float = 0.0         # added to the camera's time
    moves: bool = False                 # a comet: where it stands in another month can't be told from this night's place
    site_name: str = ""                 # set when several sites are saved, so that a report can say which

    @property
    def missing(self) -> str:
        """What keeps the heights from being known, or ''."""
        if self.lat is None or self.lon is None:
            return NO_SITE
        return NO_POSITION if self.ra is None or self.dec is None else ""

    def utc(self, t: dt.datetime) -> dt.datetime:
        t = t + dt.timedelta(seconds=self.clock_offset_s)
        return t.astimezone(dt.timezone.utc) if t.tzinfo is not None else _site.to_utc(t, self.timezone)

    def altitude(self, t: dt.datetime) -> float:
        """The target's apparent altitude (deg) at a camera time; nan when it can't be known."""
        if self.missing:
            return float("nan")
        return sunmoon.star_altaz(self.ra, self.dec, self.utc(t), self.lat, self.lon)[0]

    def altitudes(self, times) -> list[float]:
        return [self.altitude(t) if t is not None else float("nan") for t in times]

    @cached_property
    def _site_best(self) -> float:
        """The highest it ever stands from this site: as it crosses the meridian."""
        ra, dec = sunmoon.precess(self.ra, self.dec, EPOCH)
        return sunmoon.altaz(ra, dec, ra, self.lat)[0]

    def _sun(self, t: dt.datetime) -> tuple[float, float]:
        """The Sun's altitude and hour angle (deg, -180 to 180) at a camera time."""
        p = sunmoon.positions(self.utc(t), self.lat, self.lon)
        ra, dec, _r = p["sun"]
        return sunmoon.altaz(ra, dec, p["lst"], self.lat)[0], (p["lst"] - ra + 180) % 360 - 180

    def _midnight(self, t: dt.datetime) -> dt.datetime:
        """The camera time at which the Sun is lowest, in the night nearest to t."""
        _alt, ha = self._sun(t)
        return t + dt.timedelta(hours=((180 - ha + 180) % 360 - 180) / 15.0)

    def night_best(self, t: dt.datetime) -> tuple[float, dt.datetime]:
        """The highest the target stood in the dark of the night around t, and when (camera time)."""
        mid = self._midnight(t)
        p = sunmoon.positions(self.utc(mid), self.lat, self.lon)
        ra, dec, _r = p["sun"]                               # it moves half a degree at most in 12 h: near enough for dusk
        grid = [mid + dt.timedelta(minutes=m) for m in range(-720, 721, STEP_MIN)]
        sun = [sunmoon.altaz(ra, dec, p["lst"] + m * 360.98564736629 / 1440, self.lat)[0] for m in range(-720, 721, STEP_MIN)]
        dark = next((d for d in ([g for g, s in zip(grid, sun, strict=True) if s < lim] for lim in DARK_ALT) if d), None)
        if dark is None:                                     # a midsummer night that never gets dark: around its middle
            dark = [mid + dt.timedelta(minutes=m) for m in range(-60, 61, STEP_MIN)]
        return max(((self.altitude(g), g) for g in dark), key=lambda x: x[0])

    def best_month(self, t: dt.datetime) -> str:
        """The month in which the target is highest around midnight; '' when those nights aren't dark."""
        mid = self._midnight(t)
        alt_ra = sunmoon.precess(self.ra, self.dec, EPOCH)[0]
        p = sunmoon.positions(self.utc(mid), self.lat, self.lon)
        behind = (alt_ra - p["lst"] + 180) % 360 - 180       # each night the sky is 0.9856 deg further on
        day = mid + dt.timedelta(days=behind / 0.98565)
        if self._sun(self._midnight(day))[0] > DARK_ALT[0]:
            return ""
        return MONTHS[day.month - 1]

    def session(self, times) -> dict:
        """One light group's heights: from its frames' camera times. {} when they can't be known."""
        ts = sorted(t for t in times if t is not None)
        if self.missing or not ts:
            return {}
        alts = self.altitudes(ts)
        air = [airmass(a) for a in alts]
        if not all(math.isfinite(x) for x in air):           # below the horizon: the clock, the site or the target is wrong
            return {"altitude_below_horizon": True}
        best, when = self.night_best(ts[len(ts) // 2])
        best = max(best, max(alts))
        r1, r2 = (lambda v: round(v, 1)), (lambda v: round(v, 2))
        season = {} if self.moves else {"altitude_site_best_deg": r1(self._site_best),
                                        "altitude_site_best_month": self.best_month(ts[0])}
        return {"altitude_start_deg": r1(alts[0]), "altitude_end_deg": r1(alts[-1]), "altitude_highest_deg": r1(max(alts)),
                "altitude_lowest_deg": r1(min(alts)), "altitude_median_deg": r1(statistics.median(alts)),
                "airmass_start": r2(air[0]), "airmass_end": r2(air[-1]), "airmass_median": r2(statistics.median(air)),
                "altitude_night_best_deg": r1(best), "altitude_night_best_at": when.isoformat(timespec="minutes"),
                "altitude_first_at": ts[0].isoformat(timespec="minutes"),
                "altitude_last_at": ts[-1].isoformat(timespec="minutes"), **season}


def _position(out: Path, target: str) -> tuple[float | None, float | None, bool]:
    """Where the target is (J2000): the middle of the solved field or the comet's place from JPL Horizons
    (a comet's locate.json), else the middle of the first solved stack (its report.json), else the catalogue's object that the target's folder names; and whether it moves (a comet)."""
    try:
        sky = json.loads(layout.at(out, "locate.json").read_text(encoding="utf-8")).get("sky") or {}
    except (OSError, ValueError, AttributeError):
        sky = {}
    for a, d in (("field_centre_ra_deg", "field_centre_dec_deg"), ("ra_deg", "dec_deg")):
        ra, dec = _f(sky.get(a)), _f(sky.get(d))
        if math.isfinite(ra) and math.isfinite(dec):
            return ra, dec, True
    for rp in layout.reports(out / "stacks"):
        try:
            sky = json.loads(rp.read_text(encoding="utf-8")).get("sky") or {}
        except (OSError, ValueError, AttributeError):
            continue
        ra, dec = _f(sky.get("centre_ra_deg")), _f(sky.get("centre_dec_deg"))
        if math.isfinite(ra) and math.isfinite(dec):
            return ra, dec, False
    try:
        from . import skycat
        o = skycat.find(target)
    except Exception:  # noqa: BLE001 - no catalogue: no position
        o = None
    return (float(o.ra), float(o.dec), False) if o is not None else (None, None, False)


def first_light(out: Path) -> Path | None:
    """The file of a run folder's first light, from its manifest."""
    try:
        with open(layout.at(out, "manifest.csv"), newline="", encoding="utf-8") as fh:
            return next((Path(r["path"]) for r in csv.DictReader(fh) if r.get("cls") == "light" and r.get("path")), None)
    except (OSError, KeyError, csv.Error):
        return None


def clock_zone(out: Path, timezone: str | None) -> str:
    """The zone the frames' times are in: UTC for FITS files that give only DATE-OBS (#1353), else the site's."""
    from . import readers
    first = first_light(out)
    if first is not None and readers.frame_format(first) == "fits" and readers.fits_clock_is_utc(first):
        return "UTC"
    return str(timezone or "local")


def _shared_site() -> tuple[dict | None, bool]:
    """The shared site file's site, and whether it holds more than one."""
    try:
        data = _site.load_all()
        return _site.get(), sum(s.get("latitude") is not None for s in data["sites"]) > 1
    except Exception:  # noqa: BLE001 - a broken site file: no heights; the tools report the file elsewhere
        return None, False


def of_run(out: str | Path, target: str = "", site: dict | None | bool = True, clock_offset_s: float = 0.0) -> Track:
    """The Track of a run folder. target: the target folder's name; site: a site dict ("latitude",
    "longitude", "timezone"), None for none, True for the shared site file. Never raises for a missing piece."""
    out = Path(out)
    several = False
    if site is True:
        site, several = _shared_site()
    ra, dec, moves = _position(out, target)
    s = site if isinstance(site, dict) else {}
    lat, lon = _f(s.get("latitude")), _f(s.get("longitude"))
    known = math.isfinite(lat) and math.isfinite(lon)
    return Track(ra, dec, lat if known else None, lon if known else None, clock_zone(out, s.get("timezone")),
                 _f(s.get("elevation_m"), 0.0), float(clock_offset_s or 0.0), moves, str(s.get("name") or "") if several else "")


def moved(h: dict) -> str:
    """'rose from 18° to 35°', 'sank from 40° to 22°', 'stood between 38° and 41°': a session's heights in words."""
    a, b, hi, lo = (h[k] for k in ("altitude_start_deg", "altitude_end_deg", "altitude_highest_deg", "altitude_lowest_deg"))
    if hi - lo < 3:
        return f"stood about {h['altitude_median_deg']:.0f}° up"
    if hi <= max(a, b) + 1.5:
        return f"{'rose' if b > a else 'sank'} from {a:.0f}° to {b:.0f}°"
    return f"stood between {lo:.0f}° and {hi:.0f}°"


def air(h: dict) -> str:
    """'1.4 to 2.6 times as much air as straight up': the session's least and most air."""
    lo, hi = airmass(h["altitude_highest_deg"]), airmass(h["altitude_lowest_deg"])
    return (f"{hi:.1f} times" if hi - lo < 0.1 else f"{lo:.1f} to {hi:.1f} times") + " as much air as from straight up"
