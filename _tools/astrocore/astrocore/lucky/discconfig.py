"""Settings for the Sun and Moon tools (solarproc, lunarproc): what their config.py modules share.

The settings sections both tools have as they are (burst, calibration, stack, mosaic) are here, in
SHARED, with their comments and choices; each tool keeps its own general and finish sections (with the
comments its settings form shows), the choices and checks of its own options, and any section only it
has. Loading, checking, the non-default settings, the site and the targets are here too. Standard library only: the tools' `info` imports their config.py, which imports this.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from astrocore.limits import needs, span, unless

# The settings both tools share, as they are, with the comments their settings forms show
# (describe_settings reads them from this file). A tool's DEFAULTS takes a copy of each section.
SHARED: dict = {
    "burst": {
        "max_gap_s": 8.0,              # still files further apart than this start a new capture
        "min_frames": 1,               # fewer files than this in a group are left out (1: a single raw is a capture)
    },
    "calibration": {
        "use_darks": True,             # subtract a dark (or bias) of the same camera, size, gain and exposure
        "use_flats": True,             # divide by a flat of the same camera and frame size from the session
        "max_exposure_mismatch": 0.15,  # a dark's exposure within this share of the capture's
        "flat_max_days": 0.0,          # a flat from another session up to this many days away (0: same session only)
        "hot_pixel_sigma": 6.0,        # hot pixels in the dark (or the frames' median) this far above their neighbours
        "max_frames": 200,             # frames combined into a master dark or flat
    },
    "stack": {
        "keep_fraction": "auto",       # share of frames each alignment point keeps: 'auto' (by the frame count,
                                       # more when the seeing was even), or a share (0.5) or percentage (50)
        "preselect_fraction": 0.6,     # the globally best share kept for the ranking per alignment point
        "min_frames": 5,               # at least this many frames stacked (of a capture that has them)
        "max_frames": 1500,            # at most this many frames stacked per alignment point
        "local_align": "auto",         # alignment points over the disc (auto: when the disc is 60 px or more)
        "split_alignment": False,      # Bayer frames: alignment measured on half the pixels, stacked on the other
        "ap_size": "auto",             # alignment-point box in px, or 'auto'
        "drizzle": "auto",             # 1.0, 1.5, 2.0 or 'auto' (1: the camera's own resolution)
        "reference_frames": 25,        # the best frames averaged into the reference the others are aligned to
        "measure_workers": "auto",     # processes that measure one capture's frames (the slowest part of the
                                       # stack): 'auto' (as many as the processor and free memory allow; captures
                                       # processed side by side share them), or a number (1: this process only)
        "best_frames": 0,              # also write best_frames.ser: the best frames cropped and centred, in time
                                       # order with their timestamps, for other stackers. 0 = off; a share (0.25)
                                       # or percentage ("25%"), or a whole number of frames above 1 (500)
    },
    "mosaic": {
        "enabled": True,               # close-ups taken one after another assembled into a full-disc mosaic
        "max_gap_min": 15.0,           # panels starting more than this after the one before start a new mosaic
        "min_panels": 2,               # a mosaic needs at least this many close-ups
        "rotate": True,                # panels may be turned against each other (alt-az mounts, field rotation)
        "brightness": "gain_offset",   # 'gain_offset' | 'gradient' | 'none': how each panel is matched
        "blend": "multiband",          # 'multiband' | 'feather'
    },
}

# The choices of those settings, and of the general and finish settings both tools have.
SHARED_CHOICES: dict = {
    "general.eclipse_frames": ["handoff", "process"],
    "finish.sharpen": ["auto", "none"],
    "mosaic.brightness": ["gain_offset", "gradient", "none"],
    "mosaic.blend": ["multiband", "feather"],
    "stack.drizzle": ["auto", 1.0, 1.5, 2.0],
}

# The ranges that make sense for those settings, and the settings each one needs (astrocore.limits).
SHARED_RANGES: dict = {
    "calibration.max_exposure_mismatch": span(0, 1, 0.05), "calibration.flat_max_days": span(0, 365, 1, "days"),
    "stack.preselect_fraction": span(0.05, 1, 0.05),
    "finish.sharpen_strength": span(0, 3, 0.05), "finish.sharpen_cut": span(0.2, 1.2, 0.05),
    "finish.noise_k": span(0, 6, 0.1), "finish.gamma": span(0.6, 3, 0.05), "finish.margin": span(0, 0.5, 0.01),
    "finish.camera_pa_deg": span(-180, 360, 1, "deg"),
}
_SHARPENED = [unless("finish.sharpen", "none"), unless("finish.sharpen_strength", 0)]
SHARED_NEEDS: dict = {
    "calibration.max_exposure_mismatch": [needs("calibration.use_darks", True)],
    "calibration.flat_max_days": [needs("calibration.use_flats", True)],
    "finish.sharpen_strength": [unless("finish.sharpen", "none")],
    "finish.sharpen_cut": _SHARPENED, "finish.noise_k": _SHARPENED,
    **{f"mosaic.{k}": [needs("mosaic.enabled", True)] for k in SHARED["mosaic"] if k != "enabled"},
}


def section_needs(defaults: dict, section: str, switch: str = "enabled") -> dict:
    """Every other setting of a section needs its switch on."""
    return {f"{section}.{k}": [needs(f"{section}.{switch}", True)] for k in defaults[section] if k != switch}


def check(cfg: dict, choices: dict, non_negative=(), unit=(), more=None) -> None:
    """Raise ValueError for the first bad setting: a value not in `choices` (stack.drizzle may be any
    number), a `finish` key in `non_negative` below 0, one in `unit` outside 0-1, whatever `more(cfg)`
    raises, and a site with only one of latitude and longitude."""
    for key, allowed in choices.items():
        sec, name = key.split(".")
        v = cfg[sec][name]
        if v not in allowed and not (key == "stack.drizzle" and isinstance(v, (int, float))):
            raise ValueError(f"{key} must be one of {', '.join(map(str, allowed))}, got {v!r}")
    for k in non_negative:
        v = cfg["finish"][k]
        if not isinstance(v, (int, float)) or v < 0:
            raise ValueError(f"finish.{k} must be a number 0 or more, got {v!r}")
    for k in unit:
        if not 0 <= float(cfg["finish"][k]) <= 1:
            raise ValueError(f"finish.{k} must be between 0 and 1")
    best_frames(cfg["stack"].get("best_frames"))
    measure_workers(cfg["stack"].get("measure_workers"))
    if more:
        more(cfg)
    g = cfg["general"]
    if (g["site_lat"] is None) != (g["site_lon"] is None):
        raise ValueError("general.site_lat and general.site_lon go together: set both or neither")


def measure_workers(value) -> None:
    """ValueError unless stack.measure_workers is 'auto' (or unset) or a whole number 1 or more."""
    if value in (None, "", "auto"):
        return
    try:
        ok = not isinstance(value, bool) and float(value) == int(float(value)) and int(float(value)) >= 1
    except (TypeError, ValueError):
        ok = False
    if not ok:
        raise ValueError(f"stack.measure_workers must be 'auto' or a whole number 1 or more, got {value!r}")


def best_frames(value) -> tuple[str, float] | None:
    """stack.best_frames as ("share", 0-1] or ("count", frames), or None when off (0, null, "").
    A share is a number up to 1 (0.25) or a percentage with its sign ("25%"); a whole number above 1
    is a count of frames. ValueError for anything else."""
    if value in (None, "", 0, False):
        return None
    v = str(value).strip()
    try:
        f = float(v.rstrip("%").strip())
    except ValueError:
        raise ValueError(f"stack.best_frames must be 0 (off), a share (0.25), a percentage (\"25%\") or a number "
                         f"of frames (500), got {value!r}") from None
    if v.endswith("%"):
        if not 0 < f <= 100:
            raise ValueError(f"stack.best_frames must be a percentage above 0 and at most 100, got {value!r}")
        return "share", f / 100.0
    if f == 0:
        return None
    if 0 < f <= 1:
        return "share", f
    if f > 1 and f == int(f):
        return "count", int(f)
    raise ValueError(f"stack.best_frames must be 0 (off), a share (0.25), a percentage (\"25%\") or a whole number "
                     f"of frames (500), got {value!r}")


def load_config(defaults: dict, check_fn, path: str | Path | None = None, overrides: dict | None = None) -> dict:
    """DEFAULTS < the config file < the overrides, the site filled from the shared site file when the
    settings have none, then `check_fn(cfg)`."""
    from astrocore.settings import merge as _merge
    cfg = copy.deepcopy(defaults)
    if path:
        with open(path, encoding="utf-8") as fh:
            cfg = _merge(cfg, json.load(fh))
    if overrides:
        cfg = _merge(cfg, overrides)
    from astrocore import site as _site
    # no site of its own: the shared site file (AstroProc's Site tab)
    _site.fill(cfg["general"], lat="site_lat", lon="site_lon", h="site_h", tz=None,
               name=cfg["general"].get("site_name"))
    check_fn(cfg)
    return cfg


def non_defaults(defaults: dict, cfg: dict) -> dict:
    """The settings that differ from DEFAULTS (the library root left out)."""
    out = {}
    for sec, items in cfg.items():
        for k, v in items.items():
            if defaults.get(sec, {}).get(k, object()) != v and k != "root":
                out.setdefault(sec, {})[k] = v
    return out


def site_of(cfg: dict) -> dict | None:
    g = cfg["general"]
    if g.get("site_lat") is None or g.get("site_lon") is None:
        return None
    return {"lat": float(g["site_lat"]), "lon": float(g["site_lon"]), "h": float(g.get("site_h") or 0.0)}


def targets_of(cfg: dict, body: str) -> dict:
    """The words of general.targets as one target, `body` (astrocore.lucky.captures)."""
    return {body: [t for t in cfg["general"]["targets"] if t.lower() != body.lower()]}


def describe_settings(defaults: dict, source: str | Path, choices: dict, ranges: dict | None = None,
                      needed: dict | None = None) -> list[dict]:
    """A tool's settings for a GUI form (astrocore.settings.describe_settings), with the help of the
    shared sections from this file and of the tool's own from `source`, its config.py."""
    from astrocore.settings import describe_settings as _describe
    return _describe(defaults, [Path(__file__), Path(source)], choices, None, ranges, needed)
