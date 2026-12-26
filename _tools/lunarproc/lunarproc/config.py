"""Settings: defaults, JSON config files and command-line overrides.

Precedence (lowest to highest): DEFAULTS < --config file < command-line options (--set ...). Config
files are nested {"section": {"key": value}}. Unknown keys are errors; keys starting with "_" are
ignored (comments). `lunarproc init-config my.json` writes every setting with its default.

The gear (pixel size, focal length, mirroring, filters) is not a setting: it comes only from the
shared gear file (AstroProc's Gear tab).

This module must stay free of heavy imports: `lunarproc info` uses it.
"""
from __future__ import annotations

import copy
from pathlib import Path

from astrocore.limits import either, needs, span, unless
from astrocore.lucky import discconfig as _dc

DEFAULTS: dict = {
    "general": {
        "root": None,                  # the photo library; normally given with --root
        "output_dir": "_processed",    # shared output folder (a name under the library, or an absolute path)
        "targets": ["Moon", "Lunar", "Luna", "Mond", "Lune"],   # folder names (words) that hold Moon captures
        "skip_dirs": ["_processed", "_tools", "pipp_*", "AS_P*", "logs", "Temp", "RS_*", "WJ_*"],  # folders never searched
        "calibration_dirs": ["Cameras"],   # folders of darks, bias and flats (searched as well)
        "work_dir": None,              # folder for the frame crops while a capture is stacked (default: system temp)
        "workers": 0,                  # captures processed side by side: 0 = as many as the processor and free
                                       # memory allow, leaving some of both, at most 8
        "review": False,               # pause at the review point (same as run --review)
        "review_points": ["scan"],     # where a review pauses: after the catalogue is made
        "site_lat": None,              # observing site, degrees north: gives the Moon's size, libration and drift
                                       # as seen from there (about 2 % and 1 degree from Earth's centre)
        "site_name": "",               # a saved site (AstroProc's Site tab) to use for this run; "" = automatic
        "site_lon": None,              # observing site, degrees east (west negative)
        "site_h": 0.0,                 # observing site's height, metres
        "eclipse_frames": "handoff",   # a capture taken during a lunar eclipse: 'handoff' (not processed here,
                                       # a warning points to eclipseproc) | 'process' (stacked anyway)
    },
    "burst": copy.deepcopy(_dc.SHARED["burst"]),
    "calibration": copy.deepcopy(_dc.SHARED["calibration"]),
    "stack": copy.deepcopy(_dc.SHARED["stack"]),
    "finish": {
        "sharpen": "auto",             # 'auto' (the blur measured at the lit limb undone, as far as the noise
                                       # allows) | 'none'
        "sharpen_strength": 1.0,       # multiplier on the sharpening (1 = the measured blur undone)
        "sharpen_cut": 0.5,            # how far past the blur the finest detail is kept (higher = crisper, grainier)
        "noise_k": 2.0,                # how strictly noisy detail is left unsharpened (higher = smoother)
        "terminator_lift": 0.5,        # the stretch: how far the dim ground near the terminator is brought up
                                       # towards the bright limb (0 = as it is, 1 = all of the disc evenly bright);
                                       # the craters' own shading is kept
        "contrast": 0.5,               # crater and mare detail (local contrast); 0 = none
        "gamma": 1.0,                  # 1 = linear; more brightens the mid-tones
        "colour": "neutral",           # a colour capture: 'neutral' (grey, as the Moon looks) | 'natural' (its faint
                                       # true colour, balanced) | 'mineral' (that colour raised by finish.saturation:
                                       # the "mineral Moon") | 'as-shot' (the camera's colour)
        "saturation": 3.0,             # how much 'mineral' raises the colour (1 = as natural)
        "colour_smooth_px": "auto",    # the colour smoothed over this many px (colour noise), or 'auto' (from
                                       # finish.saturation)
        "orientation": "lunar",        # 'lunar' (the Moon's north up, from its axis) | 'celestial' (north up, east
                                       # left) | 'as-shot'. North comes from finish.camera_pa_deg, else the disc's
                                       # drift (tracking off), else where the lit side lies (any phase but full)
        "camera_pa_deg": None,         # the position angle of the frame's up direction (deg from north through
                                       # east), when known; leave empty to measure it
        "margin": 0.08,                # space around a whole disc in the finished picture (share of its diameter)
        "reference": "",               # a reference file made with `lunarproc fit` from pictures finished by hand:
                                       # each kind of light starts from its settings there (those set here win)
    },
    "labels": {
        "count": 12,                   # how many named features near the terminator report.json lists, the largest
                                       # first (0 = none): the ones the Sun has just risen or is about to set on
        "sun_max_deg": 10.0,           # a feature counts while the Sun stands no higher than this over it (deg)
        "picture": False,              # also write final_labels.jpg: the finished picture with those features named
                                       # (a whole disc turned to the Moon's or the sky's north)
    },
    "mosaic": copy.deepcopy(_dc.SHARED["mosaic"]),
    "earthshine": {
        "enabled": True,               # a run merges a crescent's bracketed exposures into one picture that shows
                                       # the earthlit part and the sunlit crescent together (earthshine_processed-*)
        "max_gap_min": 10.0,           # a capture starting more than this after the one before starts a new set
        "min_exposure_ratio": 2.0,     # the longest exposure of a set is at least this many times the shortest
        "max_illuminated": 0.4,        # only a crescent this lit or less (0.4 = 40 % of the disc)
    },
    "colour_sets": {
        "enabled": True,               # a mono camera's captures through red, green and blue (and luminance or
                                       # IR-pass) filters, one after another, combined into a colour picture
        "max_gap_min": 15.0,           # a capture starting more than this after the one before starts a new set
        "rotate": True,                # the channels may be turned against each other (field rotation)
        "local_align": True,           # what is left between the channels after that (each stack's own small
                                       # warp) taken out too, so crater rims don't come out coloured
        "lum_weight": 1.0,             # with a luminance (L or IR): its share of the brightness (1 = all of it,
                                       # 0 = RGB's own)
        "colour": "mineral",           # a colour set's colour: 'mineral' | 'natural' (finish.colour is for colour
                                       # cameras; a colour set is shot for its colour)
    },
}

CHOICES = {
    **_dc.SHARED_CHOICES,
    "finish.colour": ["neutral", "natural", "mineral", "as-shot"],
    "finish.orientation": ["lunar", "celestial", "as-shot"],
    "colour_sets.colour": ["mineral", "natural"],
}
# the ranges that make sense, and the settings each one needs to do anything (astrocore.limits)
RANGES = {
    **_dc.SHARED_RANGES,
    "finish.terminator_lift": span(0, 1, 0.05), "finish.contrast": span(0, 3, 0.1), "finish.saturation": span(0, 8, 0.1),
    "finish.colour_smooth_px": span(0, 30, 0.5, "px"),
    "labels.count": span(0, 60, 1, "features"), "labels.sun_max_deg": span(1, 45, 1, "deg"),
    "earthshine.min_exposure_ratio": span(1, 1000, 1), "earthshine.max_illuminated": span(0, 1, 0.05),
    "colour_sets.lum_weight": span(0, 1, 0.05),
}
_SETS = needs("colour_sets.enabled", True)
_LABELLED = [unless("labels.count", 0)]
NEEDS = {
    **_dc.SHARED_NEEDS, **_dc.section_needs(DEFAULTS, "earthshine"), **_dc.section_needs(DEFAULTS, "colour_sets"),
    "finish.saturation": [either(needs("finish.colour", "mineral"), _SETS),
                          either(needs("finish.colour", "mineral"), needs("colour_sets.colour", "mineral"))],
    "finish.colour_smooth_px": [either(needs("finish.colour", "natural", "mineral"), _SETS)],
    "labels.sun_max_deg": _LABELLED, "labels.picture": _LABELLED,
}


def _colour_checks(cfg: dict) -> None:
    cs = cfg["finish"]["colour_smooth_px"]
    if cs != "auto" and (not isinstance(cs, (int, float)) or cs < 0):
        raise ValueError(f"finish.colour_smooth_px must be 'auto' or a number 0 or more, got {cs!r}")
    ec = cfg["earthshine"]
    if not isinstance(ec["min_exposure_ratio"], (int, float)) or ec["min_exposure_ratio"] < 1:
        raise ValueError(f"earthshine.min_exposure_ratio must be 1 or more, got {ec['min_exposure_ratio']!r}")
    if not isinstance(ec["max_illuminated"], (int, float)) or not 0 <= ec["max_illuminated"] <= 1:
        raise ValueError(f"earthshine.max_illuminated must be between 0 and 1, got {ec['max_illuminated']!r}")
    lb = cfg["labels"]
    if not isinstance(lb["count"], int) or isinstance(lb["count"], bool) or lb["count"] < 0:
        raise ValueError(f"labels.count must be a whole number 0 or more, got {lb['count']!r}")
    if not isinstance(lb["sun_max_deg"], (int, float)) or not 0 < lb["sun_max_deg"] <= 90:
        raise ValueError(f"labels.sun_max_deg must be above 0 and at most 90, got {lb['sun_max_deg']!r}")
    lw = cfg["colour_sets"]["lum_weight"]
    if not isinstance(lw, (int, float)) or not 0 <= lw <= 1:
        raise ValueError(f"colour_sets.lum_weight must be between 0 and 1, got {lw!r}")


def _check(cfg: dict) -> None:
    _dc.check(cfg, CHOICES, non_negative=("terminator_lift", "contrast", "sharpen_strength", "saturation"),
              unit=("terminator_lift",), more=_colour_checks)


def load_config(path: str | Path | None = None, overrides: dict | None = None) -> dict:
    return _dc.load_config(DEFAULTS, _check, path, overrides)


def write_default_config(path: str | Path) -> Path:
    from astrocore.settings import write_default_config as _write
    _write(DEFAULTS, path)
    return Path(path)


def non_defaults(cfg: dict) -> dict:
    return _dc.non_defaults(DEFAULTS, cfg)


def describe_settings() -> list[dict]:
    """Flat list of settings with types, defaults, a help line (the comment after each setting, here or,
    for the shared sections, in astrocore.lucky.discconfig) and the allowed values, for a GUI to build a
    form: astrocore.settings'."""
    return _dc.describe_settings(DEFAULTS, __file__, CHOICES, RANGES, NEEDS)


def site_of(cfg: dict) -> dict | None:
    return _dc.site_of(cfg)


def targets_of(cfg: dict) -> dict:
    """The words of general.targets as one target, the Moon (astrocore.lucky.captures)."""
    return _dc.targets_of(cfg, "Moon")
