"""astroplan's settings: defaults (the comment after each one is its help line in AstroProc),
loading config files, and describing the settings for a GUI."""
from __future__ import annotations

import copy
from pathlib import Path

DEFAULTS = {
    "general": {
        "output_dirname": "_processed",  # results folder in the photo library (plans go to its _plans\ folder)
        "timeout_s": 30,              # wait this long for JPL Horizons (s)
    },
    "site": {
        "latitude": None,             # observing site, degrees north (south is negative)
        "name": "",                   # a saved site (AstroProc's Site tab) to use for this run; "" = automatic
        "longitude": None,            # degrees east (west is negative)
        "elevation_m": 0.0,           # height above sea level (m)
        "timezone": "local",          # times in the plans: "local" (this computer's), an IANA name such as
                                      # "America/New_York", or a fixed offset such as "UTC-5"
        "horizon": [],                # what blocks the sky at the site, [[azimuth, altitude], ...] in degrees
                                      # (azimuth from north through east): a target below it counts as hidden;
                                      # empty = the saved site's profile (AstroProc's Site tab), else flat
    },
    "gear": {                         # the setups themselves are in the shared gear file (AstroProc's Gear tab)
        "use": [],                    # which of your gear setups to compare (names); empty = all of them
    },
    "plan": {
        "targets": [],                # watch list: the targets `run` plans, e.g. ["C/2023 A3", "M 42", "Jupiter"]
        "days": 14,                   # nights to plan
        "step_min": 20,               # time step through each night
        "min_altitude_deg": 20,       # a target counts as observable above this
        "darkness": "auto",           # "astronomical" (Sun below -18), "nautical" (-12), "civil" (-6); "auto":
                                      # civil for the Moon and planets, nautical for comets brighter than
                                      # magnitude 5, else astronomical
        "max_trail_px": 1.5,          # longest exposure of a moving target: it may move this much against the stars...
        "seeing_arcsec": 3.0,         # ... or half the seeing, whichever is more
        "neighbour_deg": 5,           # list bright stars and planets within this distance (at least 2.5 fields)
        "check_planets": True,        # ask Horizons for the planets too (bright neighbours)
        "best_nights": 3,             # how many nights plan.txt describes
    },
    "sky": {                          # astroplan sky: what's up on a night (or at one time), ranked for your gear
        "kinds": ["planet", "moon", "deep sky", "comet", "asteroid"],  # which kinds of target to list
        "min_altitude_deg": 20,       # a target counts as up above this
        "step_min": 15,               # time step through the night
        "session_hours": 3,           # a night is rated by a target's best this-many hours (height x Moon)
        "limit": 40,                  # how many targets sky.txt lists (sky.csv has all that are up)
        "per_kind": 6,                # ... and how many of each kind in its 'By kind' lines
        "map_labels": 25,             # how many of the best targets sky_map.png marks
        "deepsky_max_mag": 10.0,      # NGC/IC objects brighter than this (and big enough) are listed; every
                                      # Messier and named object is listed anyway
        "deepsky_min_size_arcmin": 3.0,  # ... and at least this large
        "comet_max_mag": 13.0,        # comets brighter than this tonight are listed
        "asteroid_max_mag": 11.0,     # asteroids brighter than this tonight are listed
        "conjunction_deg": 3.0,       # planets, the Moon and bright comets closer than this are a close pair
        "meteor_min_zhr": 5,          # meteor showers with at least this ZHR are listed
        "eclipse_months": 12,         # list lunar and solar eclipses this many months ahead (0 = none;
                                      # worked out with JPL Horizons, cached)
    },
    "highlights": {                   # astroplan highlights: the weeks ahead's close pairs, oppositions, elongations ...
        "days": 45,                   # how many days ahead (1 to 120)
        "kinds": ["close pair", "opposition", "greatest elongation", "meteor shower", "eclipse", "comet"],  # which
                                      # kinds of event to list
        "close_pair_deg": 3.0,        # the Moon and the planets closer than this (degrees) are a close pair
        "comet_max_mag": 8.0,         # comets forecast brighter than this at their brightest are listed
        "min_altitude_deg": 10,       # an event counts as seen when its body is this high in the dark (twilight for
                                      # Mercury and Venus)
    },
    "eclipse_path": {                 # astroplan path: a solar eclipse's path over the Earth, and places compared
        "step_min": 10,               # how many minutes apart the points along the centre line are (1 to 60)
    },
    "moon": {                         # astroplan moon: when a feature of the Moon is well lit, and what is lit tonight
        "nights": 60,                 # how many nights ahead to look for a feature (1 to 400)
        "sun_min_deg": 1.0,           # a feature counts as well lit with the Sun at least this high over it...
        "sun_max_deg": 10.0,          # ... and at most this high (lower: longer shadows, a shorter time)
        "min_altitude_deg": 15,       # the Moon counts as up above this
        "darkness": "civil",          # how dark the sky has to be: "civil" (Sun below -6), "nautical" (-12) or
                                      # "astronomical" (-18)
        "count": 12,                  # how many features on tonight's day-night line are listed, the largest first
    },
    "print": {                        # the page to print that plan and shoot write (plan.pdf, shoot.pdf)
        "paper": "a4",                # "a4" or "letter" (US Letter)
        "coordinates": False,         # true puts your site's coordinates on it; without, only its name
    },
    "shoot": {                        # astroplan shoot: a shooting plan for one eclipse (F. Espenak's exposures)
        "iso": 100,                   # ISO for the exposures
        "f_ratio": None,              # focal ratio; None = the gear setup's focal length / aperture
        "filter_nd": 5.0,             # the solar filter's optical density (5.0 for viewing film; 3.8-4.0 photo film)
        "bracket_stops": 1,           # whole stops either side of each exposure
        "fastest_shutter_s": 0.00025, # the camera's fastest shutter (1/4000 s)
        "clock_offset": "",           # the camera clock against true time, e.g. "+6m17s" (camera fast) or "-45s"
        "setup_min": 15,              # set up this long before the eclipse begins (min)
        "partial_every_min": 5,       # a partial-phase frame every this many minutes
        "lunar_every_min": 10,        # a lunar eclipse frame every this many minutes
        "filter_off_before_s": 60,    # total eclipse: the camera's filter comes off this long before C2 (s)
        "filter_on_after_s": 15,      # ... and goes back on this long after C3 (s)
        "edge_s": 10,                 # totality: chromosphere and prominences this long after C2 / before C3 (s)
        "frame_overhead_s": 1.0,      # time between frames of a bracket (s), for fitting brackets into totality
        "danjon": 2,                  # expected brightness of a total lunar eclipse, Danjon L (0 dark - 4 bright)
        "max_trail_px": 1.5,          # lunar eclipse: longest exposure lets the Moon move this many pixels
    },
    "frame": {                        # astroplan frame: each gear setup's field over a colour sky image
        "survey": "auto",             # sky image: "auto" (DSS2 colour for most fields, Mellinger's panorama
                                      # from 8 deg), or one of "panstarrs" (hips2fits only), "dss", "mellinger"
        "angle_deg": 0.0,             # camera angle: where the top of the frame points, degrees from north
                                      # through east (0: north up; 90: east up)
        "panels": "1x1",              # mosaic of the chosen setup: columns x rows ("3x2"), or "auto" to cover
                                      # the target's catalogue size
        "overlap_pct": 15,            # mosaic panels overlap by this share of a panel
        "filter": "",                 # also show what this filter does to the target's colours: a name from your
                                      # gear or the built-in list; empty: none
        "margin": 1.3,                # the sky image reaches this many times past the largest field
        "image_px": 1200,             # the sky image's size to download (pixels on a side)
        "labels": True,               # circle and name catalogue objects and bright stars (checks orientation)
        "timeout_s": 60,              # wait this long for the sky image (s)
        "endpoints": [],              # hips2fits servers (the backup) to try in turn; empty = CDS's two
        "fallback": True,             # NASA's SkyView is asked first; when it gives no image, try CDS's hips2fits
    },
    "weather": {                      # the night's forecast from Open-Meteo, in sky, plan, weather and the Planner
        "enabled": False,             # true asks Open-Meteo for it: your position goes there, rounded to 0.1 degree;
                                      # the service is free for non-commercial use only
        "units": "metric",            # "metric" (Celsius, km/h) or "us" (Fahrenheit, mph)
        "clear_pct": 25,              # an hour counts as clear with this much cloud or less (%)
        "dew_spread_c": 2.5,          # dew is likely when the air is this close to its dew point (Celsius degrees)
        "gust_ms": 8.0,               # gusts are mentioned from this speed (m/s)
        "refresh_hours": 3,           # ask again when the forecast kept is older than this
        "timeout_s": 15,              # wait this long for the service (s)
    },
    "catalogs": {                     # comet and asteroid orbits from JPL's Small-Body Database
        "refresh_hours": 24,          # download the lists again when they are older than this
        "comet_max_q_au": 8.0,        # comets with perihelion inside this distance (with a magnitude law)
        "asteroid_max_h": 11.0,       # asteroids and dwarf planets brighter than this absolute magnitude H
        "timeout_s": 60,              # wait this long for JPL (s)
    },
}

# settings with a fixed set of values (a GUI shows a list to pick from)
CHOICES = {
    "plan.darkness": ["auto", "astronomical", "nautical", "civil"],
    "shoot.danjon": [0, 1, 2, 3, 4],
    "moon.darkness": ["civil", "nautical", "astronomical"],
    "print.paper": ["a4", "letter"],
    "weather.units": ["metric", "us"],
    "frame.survey": ["auto", "panstarrs", "dss", "mellinger"],
}


def limits() -> tuple[dict, dict]:
    """(ranges, needs): the values that make sense for a setting, and the settings it needs to do anything
    (astrocore.limits' tables)."""
    from astrocore.limits import either, needs, span, unless
    ranges = {
        "plan.min_altitude_deg": span(0, 80, 5, "deg"), "sky.min_altitude_deg": span(0, 80, 5, "deg"),
        "frame.angle_deg": span(-360, 360, 5, "deg"), "frame.overlap_pct": span(0, 60, 5, "%"),
        "frame.margin": span(1, 4, 0.1),
        "moon.nights": span(1, 400, 1), "moon.min_altitude_deg": span(0, 80, 5, "deg"),
        "moon.sun_min_deg": span(-1, 20, 0.5, "deg"), "moon.sun_max_deg": span(1, 45, 1, "deg"),
        "moon.count": span(1, 40, 1), "eclipse_path.step_min": span(1, 60, 1, "min"),
        "weather.clear_pct": span(0, 100, 5, "%"), "weather.dew_spread_c": span(0, 10, 0.5), "weather.gust_ms": span(0, 40, 1, "m/s"),
        "weather.refresh_hours": span(1, 24, 1),
    }

    def listed(kind):
        return [needs("sky.kinds", kind, [])]                                   # (an empty list is all kinds)
    return ranges, {
        "sky.deepsky_max_mag": listed("deep sky"), "sky.deepsky_min_size_arcmin": listed("deep sky"),
        "sky.comet_max_mag": listed("comet"), "sky.asteroid_max_mag": listed("asteroid"),
        **{f"weather.{k}": [needs("weather.enabled", True)] for k in DEFAULTS["weather"] if k != "enabled"},
        "frame.overlap_pct": [unless("frame.panels", "1x1")],
        "frame.endpoints": [either(needs("frame.fallback", True), needs("frame.survey", "panstarrs"))],
    }
# keys of older settings files that are no longer used: the gear comes only from the
# shared gear file (AstroProc's Gear tab)
LEGACY_KEYS = {"gear": ("setups", "source", "file")}
IGNORED: list[str] = []
SKY_KINDS = ["planet", "moon", "deep sky", "comet", "asteroid"]



def merge(base: dict, extra: dict, path: str = "") -> dict:
    from astrocore.settings import merge as _merge
    return _merge(base, extra, path)


def strip_legacy(user: dict, where: str) -> dict:
    out = dict(user)
    for sec, keys in LEGACY_KEYS.items():
        if isinstance(out.get(sec), dict):
            kept = dict(out[sec])
            for k in keys:
                if k in kept:
                    if kept.pop(k) not in (None, [], "", "auto") and f"{where}: {sec}.{k}" not in IGNORED:
                        IGNORED.append(f"{where}: {sec}.{k}")
            out[sec] = kept
    return out


def load_config(path: str | Path | None = None, overrides: dict | None = None) -> dict:
    import json
    from astrocore.settings import load_config as _load
    from astrocore.settings import merge as _merge
    user: dict = {}
    if path:
        with open(path, encoding="utf-8") as fh:
            user = strip_legacy(json.load(fh), Path(path).name)
    cfg = _load(DEFAULTS, None, user or None)
    if overrides:
        cfg = _merge(cfg, strip_legacy(overrides, "options"))
    from astrocore import site as _site
    name = cfg["site"].get("name")
    used = _site.fill(cfg["site"], name=name)               # no site of its own: the shared site file (AstroProc's Site tab)
    if used is not None and (name or not cfg["site"].get("horizon")):
        cfg["site"]["horizon"] = used.get("horizon") or []  # the saved site's horizon goes with it (#211)
    check(cfg)
    return cfg


def check(cfg: dict) -> None:
    """Problems a JSON schema can't see: sky kinds, and gear.use against your gear setups."""
    _check_horizon(cfg)
    from .highlights import KINDS as HL_KINDS
    bad = [k for k in cfg.get("highlights", {}).get("kinds") or [] if k not in HL_KINDS]
    if bad:
        raise ValueError(f"highlights.kinds: unknown {', '.join(map(str, bad))} (choose from {', '.join(HL_KINDS)})")
    bad = [k for k in cfg["sky"]["kinds"] if k not in SKY_KINDS]
    if bad:
        raise ValueError(f"sky.kinds: unknown {', '.join(map(str, bad))} (choose from {', '.join(SKY_KINDS)})")
    if cfg["frame"]["survey"] not in CHOICES["frame.survey"]:
        raise ValueError(f"frame.survey: '{cfg['frame']['survey']}' (choose from {', '.join(CHOICES['frame.survey'])})")
    _check_moon(cfg["moon"])
    if cfg["print"]["paper"] not in CHOICES["print.paper"]:
        raise ValueError(f"print.paper: '{cfg['print']['paper']}' (choose from {', '.join(CHOICES['print.paper'])})")
    if cfg["weather"]["units"] not in CHOICES["weather.units"]:
        raise ValueError(f"weather.units: '{cfg['weather']['units']}' (choose from {', '.join(CHOICES['weather.units'])})")
    if float(cfg["weather"]["refresh_hours"]) < 1:                # be polite to a free service
        raise ValueError("weather.refresh_hours must be 1 or more")
    if not 1 <= float(cfg["eclipse_path"]["step_min"]) <= 60:
        raise ValueError("eclipse_path.step_min must be 1 to 60")
    from .framing import parse_panels
    parse_panels(cfg["frame"]["panels"])
    _check_gear_use(cfg)


def _check_moon(ms: dict) -> None:
    if ms["darkness"] not in CHOICES["moon.darkness"]:
        raise ValueError(f"moon.darkness: '{ms['darkness']}' (choose from {', '.join(CHOICES['moon.darkness'])})")
    if not float(ms["sun_min_deg"]) < float(ms["sun_max_deg"]):
        raise ValueError("moon.sun_min_deg must be less than moon.sun_max_deg")
    if not 1 <= float(ms["nights"]) <= 400:
        raise ValueError("moon.nights must be 1 to 400")


def _check_horizon(cfg: dict) -> None:
    """site.horizon read and checked, and stored in its normal form ([] for none)."""
    from astrocore import site as _site
    try:
        hz = _site.normalise_horizon(cfg["site"].get("horizon"))
    except ValueError as e:
        raise ValueError(f"site.horizon: {e}") from None
    problems = _site.horizon_problems(hz)
    if problems:
        raise ValueError("site.horizon: " + "; ".join(problems))
    cfg["site"]["horizon"] = hz or []


def _check_gear_use(cfg: dict) -> None:
    """gear.use as a list, each name one of your gear setups."""
    use = cfg["gear"]["use"]
    if isinstance(use, str):
        cfg["gear"]["use"] = use = [use] if use else []
    if not use:
        return
    from . import gear as G
    names = {s.name for s in G.all_setups(cfg, retired=True)}
    missing = [u for u in use if u not in names]
    if missing:
        raise ValueError(f"gear.use names setups that don't exist: {', '.join(missing)} "
                         f"(your setups: {', '.join(sorted(names)) or 'none yet'})")


def write_default_config(path: str | Path) -> None:
    from astrocore.settings import write_default_config as _write
    _write(DEFAULTS, path)


def describe_settings() -> list[dict]:
    """Flat list of settings with types, defaults, a help line and (for some) the allowed values, for
    a GUI to build a form (help from the comments in this file)."""
    from astrocore.settings import describe_settings as _describe
    return _describe(copy.deepcopy(DEFAULTS), [Path(__file__)], CHOICES, None, *limits())
