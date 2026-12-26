"""Settings: defaults, JSON config files and command-line overrides.

Precedence (lowest to highest): DEFAULTS < --config file < command-line options (--set ...). Config
files are nested {"section": {"key": value}}. Unknown keys are errors; keys starting with "_" are
ignored (comments). `solarproc init-config my.json` writes every setting with its default.

The gear (pixel size, focal length, mirroring, filters) is not a setting: it comes only from the
shared gear file (AstroProc's Gear tab).

This module must stay free of heavy imports: `solarproc info` uses it.
"""
from __future__ import annotations

import copy
from pathlib import Path

from astrocore.limits import needs, span
from astrocore.lucky import discconfig as _dc

DEFAULTS: dict = {
    "general": {
        "root": None,                  # the photo library; normally given with --root
        "output_dir": "_processed",    # shared output folder (a name under the library, or an absolute path)
        "targets": ["Sun", "Solar", "Sonne", "Soleil"],   # folder names (words) that hold Sun captures
        "skip_dirs": ["_processed", "_tools", "pipp_*", "AS_P*", "logs", "Temp", "RS_*", "WJ_*"],  # folders never searched
        "calibration_dirs": ["Cameras"],   # folders of darks, bias and flats (searched as well)
        "work_dir": None,              # folder for the frame crops while a capture is stacked (default: system temp)
        "workers": 0,                  # captures processed side by side: 0 = as many as the processor and free
                                       # memory allow, leaving some of both, at most 8
        "review": False,               # pause at the review point (same as run --review)
        "review_points": ["scan"],     # where a review pauses: after the catalogue is made
        "site_lat": None,              # observing site, degrees north: narrows the eclipse check to the eclipse
                                       # as seen there, and gives the Sun's size from there
        "site_name": "",               # a saved site (AstroProc's Site tab) to use for this run; "" = automatic
        "site_lon": None,              # observing site, degrees east (west negative)
        "site_h": 0.0,                 # observing site's height, metres
        "eclipse_frames": "handoff",   # a capture taken during a solar eclipse: 'handoff' (not processed here,
                                       # a warning points to eclipseproc) | 'process' (stacked anyway, the Moon's
                                       # disc left out of the stack and the limb fit)
    },
    "burst": copy.deepcopy(_dc.SHARED["burst"]),
    "calibration": copy.deepcopy(_dc.SHARED["calibration"]),
    "stack": copy.deepcopy(_dc.SHARED["stack"]),
    "finish": {
        "sharpen": "auto",             # 'auto' (the blur measured at the limb undone, as far as the noise allows) | 'none'
        "sharpen_strength": 1.0,       # multiplier on the sharpening (1 = the measured blur undone)
        "sharpen_cut": 0.5,            # how far past the blur the finest detail is kept (higher = crisper, grainier)
        "noise_k": 2.0,                # how strictly noisy detail is left unsharpened (higher = smoother)
        "flatten_limb": 0.0,           # limb darkening divided out: 0 = the Sun as it looks (darker limb), 1 = an
                                       # evenly lit disc (more contrast for spots and faculae near the limb)
        "contrast": 1.0,               # sunspot, facula and granulation contrast (local contrast); 0 = none
        "gamma": 1.0,                  # 1 = linear; more brightens the mid-tones
        "colour": "neutral",           # 'neutral' (grey, as white light is) | 'solar' (a warm yellow tint) |
                                       # 'as-shot' (the camera's colour)
        "orientation": "solar",        # 'solar' (the Sun's north up, from the P angle) | 'celestial' (north up,
                                       # east left) | 'as-shot'. North comes from finish.camera_pa_deg, else the
                                       # disc's drift (tracking off); when neither is known, as shot
        "camera_pa_deg": None,         # the position angle of the frame's up direction (deg from north through
                                       # east), when known; leave empty to measure it from the drift
        "margin": 0.08,                # space around a whole disc in the finished picture (share of its diameter)
        "reference": "",               # a reference file made with `solarproc fit` from pictures finished by hand:
                                       # each kind of light starts from its settings there (those set here win)
        "sunspots": True,              # count the sunspots and their groups (a relative sunspot number), where
                                       # each group lies on the Sun, and a picture with the groups numbered
    },
    "narrowband": {
        "enabled": True,               # an H-alpha or Ca-K capture (the gear setup's filter, or its colour) gets its own
                                       # finish: the disc and the prominences stretched apart and joined at the limb
        "flatten_limb": 0.5,           # the disc's limb darkening divided out (0 = as it looks, 1 = evenly lit)
        "contrast": 1.5,               # the chromosphere's detail (filaments, plage, spicules); 0 = none
        "gamma": 1.0,                  # more brightens the mid-tones, of the disc and the prominences alike
        "prominence_extent": 0.15,     # how far beyond the limb the prominences are looked for (share of the radius)
        "prominence_level": "auto",    # how bright the brightest prominence comes out, as a share of the disc's white
                                       # (0..1), or 'auto' (0.6)
        "colour": "colour",            # 'colour' (the light's own: H-alpha red-orange, Ca-K violet) | 'grey' |
                                       # 'as-shot' (a colour camera's)
        "inverted": True,              # also write final_inverted: the disc turned negative, the prominences as they are
    },
    "mosaic": copy.deepcopy(_dc.SHARED["mosaic"]),
    "timelapse": {
        "enabled": True,               # a run turns a session's whole-disc captures into an aligned time-lapse
                                       # (timelapse_processed-*: timelapse.gif and its frames)
        "max_gap_min": 30.0,           # a capture starting more than this after the one before starts a new session
        "min_captures": 3,             # a session needs at least this many captures
        "fps": 4.0,                    # timelapse.gif's frames per second
        "days": True,                  # a run also turns whole-disc captures on several days, one a day, into a
                                       # time-lapse of the Sun's rotation (rotation_processed-*), from pictures
                                       # turned to the Sun's north (finish.orientation solar)
        "days_max_gap": 3,             # a day more than this many days after the one before starts a new series
        "days_min": 3,                 # a series across days needs at least this many days
    },
}

CHOICES = {
    **_dc.SHARED_CHOICES,
    "finish.colour": ["neutral", "solar", "as-shot"],
    "narrowband.colour": ["colour", "grey", "as-shot"],
    "finish.orientation": ["solar", "celestial", "as-shot"],
}
# the ranges that make sense, and the settings each one needs to do anything (astrocore.limits)
RANGES = {
    **_dc.SHARED_RANGES,
    "finish.flatten_limb": span(0, 1, 0.05), "finish.contrast": span(0, 4, 0.1),
    "narrowband.flatten_limb": span(0, 1, 0.05), "narrowband.contrast": span(0, 4, 0.1),
    "narrowband.gamma": span(0.6, 3, 0.05), "narrowband.prominence_extent": span(0.02, 1, 0.01),
    "narrowband.prominence_level": span(0, 1, 0.05),
    "timelapse.fps": span(1, 30, 1, "frames/s"),
}
NEEDS = {
    **_dc.SHARED_NEEDS, **_dc.section_needs(DEFAULTS, "narrowband"), **_dc.section_needs(DEFAULTS, "timelapse"),
    **{f"timelapse.{k}": [needs("timelapse.enabled", True), needs("timelapse.days", True)]
       for k in ("days_max_gap", "days_min")},
}


def _narrowband_checks(cfg: dict) -> None:
    nb = cfg["narrowband"]
    for k in ("flatten_limb", "contrast", "gamma", "prominence_extent"):
        if not isinstance(nb[k], (int, float)) or isinstance(nb[k], bool) or nb[k] < 0:
            raise ValueError(f"narrowband.{k} must be a number 0 or more, got {nb[k]!r}")
    if nb["flatten_limb"] > 1:
        raise ValueError("narrowband.flatten_limb must be between 0 and 1")
    if nb["gamma"] <= 0 or not 0 < nb["prominence_extent"] <= 1:
        raise ValueError("narrowband.gamma must be above 0, and narrowband.prominence_extent above 0 and at most 1")
    lv = nb["prominence_level"]
    if lv != "auto" and (not isinstance(lv, (int, float)) or not 0 < lv <= 1):
        raise ValueError(f"narrowband.prominence_level must be 'auto' or above 0 and at most 1, got {lv!r}")


def _check(cfg: dict) -> None:
    _dc.check(cfg, CHOICES, non_negative=("flatten_limb", "contrast", "sharpen_strength"), unit=("flatten_limb",),
              more=_narrowband_checks)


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
    """The words of general.targets as one target, the Sun (astrocore.lucky.captures)."""
    return _dc.targets_of(cfg, "Sun")
