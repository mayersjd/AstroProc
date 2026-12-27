"""Session health report: what happened during a night or a capture, as a timeline.

The tools already measure every frame: star count, star size, elongation and sky level (the
inventory), the drift and the stars' brightness (registration), a lucky-imaging capture's
sharpness, brightness and position. Rejecting frames on those numbers says *which* frames were
bad; this module says *what happened*, in time order and in plain words:

  "star count fell 45 % and the sky rose 1.8x from 02:10 to 02:40: cloud or haze"
  "stars elongated from 02:14 to 02:31 (up to 1.9): trailing, wind or a cable snag"
  "star size fell for the first 50 minutes, then settled: the optics were still cooling"
  "frames drifted one way all night (85 px) and were never dithered: dither next time"
  "the stars were 1.3x as wide and 28 % dimmer when the target was lowest (it sank from 41° to 17° ...):
   the thicker air there is enough to explain it, so don't take it for the focus or cloud"

It is rule-based, from the grading limits that exist (star size 1.5x, elongation 1.6 or 1.3x,
star count, sky 2.5x) and a few of its own (below), and it changes nothing: the findings are only
reported. Three kinds of session:

  night    deepskyproc and cometproc: the lights of one night, per light group (same optics, ISO
           and exposure), from manifest.csv; after registration also the drift and the stars'
           brightness (deepskyproc's stacks\\<group>\\report.json, cometproc's locate.json)
  capture  planetproc, solarproc, lunarproc: one video or burst, from its frames' grades,
           brightness above the sky, position in the frame and whether the target was found
  eclipse  eclipseproc: the eclipse's lights, from manifest.csv (cloud from the Sun's brightness per
           second of exposure in the filtered partial phases; gaps)

A finding has the calibration check's shape (astrocore.calcheck): {"kind", "level" ("info"),
"group", "message", numbers}, plus "start" and "end" (clock times, or m:ss into a capture),
"t_start" and "t_end" (seconds from the session's first frame) and "frames". `write` puts the
report in session_health.json (structured, for AstroProc and the optional AI layer) and
session_health.md (to read), beside the tool's other outputs of that stage.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
from pathlib import Path

import numpy as np

from . import focus as _focus
from . import targetheight
from .events import clean, write_json
from .values import finite_float as _f

FILE_JSON = "session_health.json"
FILE_MD = "session_health.md"
FORMAT = 1

MIN_FRAMES = 6              # a group with fewer frames gets no timeline
MIN_RUN = 3                 # an event lasts at least this many frames (after smoothing)
STAR_DROP = 0.6             # star count below 60 % of the group's clear level (a 40 % fall)
SKY_RISE = 1.5              # sky 1.5x its dark level ...
SKY_REJECT = 2.5            # ... (the inventory rejects at inventory.reject_background_ratio, 2.5x)
TRANSPARENCY_DROP = 0.7     # the stars' brightness below 70 % of the clearest frames' (registration)
FWHM_RISE = 1.5             # star size this much above the group's sharp level (inventory.reject_fwhm_ratio)
ELONG_MIN = 1.6             # elongation above this ... (inventory.reject_elongation)
ELONG_RATIO = 1.3           # ... or 1.3x the group's usual, whichever is larger (reject_elongation_ratio)
COOLING_RATIO = 1.2         # the first frames' star size this much above the settled size ...
COOLING_MIN_S = 600         # ... falling over at least 10 minutes: the optics were cooling
FOCUS_DRIFT = 0.2           # star size up 20 % steadily over the night ...
FOCUS_MIN_S = 3600          # ... of at least an hour ...
TREND_R = 0.6               # ... with this correlation against time at least
GAP_MIN_S = 300             # no frames for at least 5 minutes ...
GAP_CADENCE = 5             # ... and 5x the usual time between frames
ECLIPSE_GAP_MIN_S = 1200    # an eclipse's partial phases are shot minutes apart: 20 minutes
DRIFT_MIN_PX = 20           # frames moved at least this far one way (full-resolution pixels)
DITHER_PX = 3.0             # scatter about a steady drift below this: not dithered
JUMP_PX = 25.0              # a step between frames this large (and 6x the usual): re-framed or bumped
LEVEL_DROP = 0.7            # a capture's target (or the eclipse's Sun) below 70 % of its usual brightness
CORONA_DROP = 0.8           # an exposure run of totality below 80 % of the clearest run's corona
AIR_CHANGE = 1.25           # the least and the most air of a group's frames differ this much before the height counts
AIR_LOSS = 0.25             # magnitudes lost for each air mass near sea level (Schaefer 2013: 0.23 on the best nights ...
AIR_LOSS_MOST = 0.4         # ... about 0.4 on average ones)
SEEING_POWER = 0.6          # star size grows as the air mass to this power (Kolmogorov turbulence)
SEEING_MOST = 5.0           # the largest part of the star size (arcsec, straight up) put down to the seeing: a poor night's
SIZE_CHANGE = 1.1           # star size at the most air 10 % above that at the least: worth explaining
DIM_CHANGE = 0.9            # the stars' brightness 10 % below
QUALITY_DROP = 0.75         # a capture's sharpness grade below 75 % of its usual, for a stretch
QUALITY_TREND = 0.25        # sharpness changing 25 % steadily through a capture
CAPTURE_DRIFT = 0.1         # a capture's target moving a tenth of the frame or more
JUMP_SETTLE = 15            # a jump counts when the target stays this many frames at its new place
JUMPS_LISTED = 3            # more jumps in a capture than this make one line that counts them


# ============================================================================ small helpers
def _time(text) -> dt.datetime | None:
    if isinstance(text, dt.datetime):
        return text
    if not text:
        return None
    try:
        return dt.datetime.fromisoformat(str(text))
    except ValueError:
        pass
    import re        # Python 3.10 reads only 3 or 6 digits of a second's fraction
    try:
        return dt.datetime.fromisoformat(re.sub(r"\.(\d+)", lambda m: "." + (m.group(1) + "000000")[:6], str(text), count=1))
    except ValueError:
        return None


def smooth(v: np.ndarray, width: int) -> np.ndarray:
    """Running median over `width` frames (odd), ignoring missing values (NaN stays NaN where all are)."""
    v = np.asarray(v, float)
    n, h = len(v), max(0, width // 2)
    out = np.full(n, np.nan)
    for i in range(n):
        w = v[max(0, i - h):i + h + 1]
        w = w[np.isfinite(w)]
        if w.size:
            out[i] = float(np.median(w))
    return out


def window(n: int) -> int:
    """The smoothing width for n frames: 3 for short series, up to 9 (odd)."""
    w = int(max(3, min(9, n // 12)))
    return w if w % 2 else w + 1


def runs(mask, min_run: int = MIN_RUN) -> list[tuple[int, int]]:
    """Index runs (first, last) where `mask` is true for at least min_run frames in a row."""
    out, start = [], None
    m = list(bool(x) for x in mask) + [False]
    for i, x in enumerate(m):
        if x and start is None:
            start = i
        elif not x and start is not None:
            if i - start >= min_run:
                out.append((start, i - 1))
            start = None
    return out


def _overlap(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] <= b[1] and b[0] <= a[1]


def _pct(v, q) -> float:
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    return float(np.percentile(v, q)) if v.size else float("nan")


def duration(seconds: float) -> str:
    """'12 min', '1.5 h', '40 s'."""
    s = abs(float(seconds))
    if s < 90:
        return f"{s:.0f} s"
    if s < 5400:
        return f"{s / 60:.0f} min"
    return f"{s / 3600:.1f} h"


def direction(dx: float, dy: float) -> str:
    """Where a movement (image x right, y down) points: 'the top-right', 'the left' ..."""
    a = math.degrees(math.atan2(-dy, dx)) % 360          # 0 = right, 90 = up
    names = ("right", "top-right", "top", "top-left", "left", "bottom-left", "bottom", "bottom-right")
    return "the " + names[int(((a + 22.5) % 360) // 45)]


def trend(t: np.ndarray, v: np.ndarray) -> tuple[float, float]:
    """(change over the span as a share of the median, correlation) of a straight-line fit of v on t."""
    ok = np.isfinite(t) & np.isfinite(v)
    if ok.sum() < MIN_FRAMES or np.ptp(t[ok]) <= 0 or np.std(v[ok]) <= 0:
        return 0.0, 0.0
    tt, vv = t[ok], v[ok]
    slope = float(np.polyfit(tt, vv, 1)[0])
    r = float(np.corrcoef(tt, vv)[0, 1])
    return slope * float(np.ptp(tt)) / max(float(np.median(vv)), 1e-12), r


class Clock:
    """Time labels for a session: clock times for a night ("02:10"), m:ss into a capture ("1:05")."""

    def __init__(self, start: dt.datetime | None = None, seconds: bool = False):
        self.start, self.seconds = start, seconds

    def label(self, t: float) -> str:
        if self.start is not None:
            return (self.start + dt.timedelta(seconds=float(t))).strftime("%H:%M:%S" if self.seconds else "%H:%M")
        t = max(0.0, float(t))
        return f"{int(t // 60)}:{int(round(t % 60)):02d}" if t < 3600 else f"{t / 3600:.1f} h"


def finding(kind: str, message: str, group: str = "", t: np.ndarray | None = None, span=None,
            clock: Clock | None = None, **numbers) -> dict:
    f = {"kind": kind, "level": "info", "group": group, "message": message}
    if t is not None and span is not None:
        i0, i1 = span
        f.update(t_start=round(float(t[i0]), 1), t_end=round(float(t[i1]), 1), frames=int(i1 - i0 + 1))
        if clock is not None:
            f.update(start=clock.label(t[i0]), end=clock.label(t[i1]))
    f.update({k: (round(v, 3) if isinstance(v, float) else v) for k, v in numbers.items()})
    return f


def _when(t, span, clock: Clock, n: int) -> str:
    """'from 02:10 to 02:40' / 'from 04:50 to the end' / 'from the start to 21:30'."""
    i0, i1 = span
    a = "the start" if i0 == 0 else clock.label(t[i0])
    b = "the end" if i1 == n - 1 else clock.label(t[i1])
    if i0 == 0 and i1 == n - 1:
        return "all session"
    return f"from {a} to {b}"


# ============================================================================ nights (deep sky, comets)
class _Night:
    """One light group's timeline as night_findings reads it: the times, the measurements raw and
    smoothed, and their clear levels. When the target's height is known and changed enough (`air`), `level`
    has the measurements with the height's own part taken out."""

    def __init__(self, t, col, sm, clear, group, clock, alt=None, scale=None):
        self.t, self.col, self.sm, self.group, self.clock = t, col, sm, group, clock
        self.n = len(t)
        self.base_s, self.base_f, self.base_e, self.base_k = (clear["stars"], clear["fwhm_px"], clear["elongation"],
                                                              clear["sky"])
        self.base_t = _pct(col["transparency"], 80)
        self.alt = np.full(self.n, np.nan) if alt is None else alt
        self.air = np.array([targetheight.airmass(a) for a in self.alt])
        self.level = None
        ok = np.isfinite(self.air)
        if ok.all() and self.air.max() >= AIR_CHANGE * self.air.min():
            self.dim = 10 ** (-0.4 * AIR_LOSS * (self.air - self.air.min()))
            self.swell = self._swelling(scale)
            self.level = {"stars": col["stars"] / self.dim, "transparency": col["transparency"] / self.dim,
                          "fwhm": col["fwhm"] / self.swell}

    def _swelling(self, scale) -> np.ndarray:
        """How much larger the air alone can make each frame's stars than those through the least air. Only the
        seeing's part of a star grows with the air, and that part is at most SEEING_MOST straight up, so the
        wide stars of a short lens hardly change. Ones when the image scale isn't known."""
        size = self.base_f * _f(scale)
        if not size > 0:
            return np.ones(self.n)
        x0 = float(self.air.min())
        part = min(1.0, SEEING_MOST * x0 ** SEEING_POWER / size) ** 2
        return np.sqrt(1 - part + part * (self.air / x0) ** (2 * SEEING_POWER))

    def beyond_height(self, k, test, pct) -> np.ndarray:
        """Where a measurement still meets the test once the height's part is out of it (all frames when the
        height isn't known): test(smoothed values, their clear level, the `pct` percentile)."""
        if self.level is None:
            return np.ones(self.n, bool)
        v = smooth(self.level[k], window(self.n))
        return np.isfinite(v) & test(v, _pct(self.level[k], pct))

    def mask(self, k, test):
        v = self.sm[k]
        return np.isfinite(v) & test(v)

    def peak(self, k, span, worst):
        v = self.sm[k][span[0]:span[1] + 1]
        v = v[np.isfinite(v)]
        return float(worst(v)) if v.size else float("nan")

    def when(self, sp) -> str:
        return _when(self.t, sp, self.clock, self.n)

    def finding(self, kind, msg, sp, **numbers) -> dict:
        return finding(kind, msg, self.group, self.t, sp, self.clock, **numbers)


def night_findings(rows: list[dict], group: str, clock: Clock, limits: dict | None = None,
                   scale: float | None = None) -> tuple[list[dict], dict]:
    """The timeline of one light group. rows: {"t" (s from the session's start), "stars", "fwhm",
    "elong", "sky", and after registration "transparency" (1 = the clearest), "x", "y" (where the
    stars were on the sensor against the reference, full-resolution px), "rotation" (degrees), and
    "alt" (the target's height, degrees; targetheight)}, sorted by time. scale: arcsec per pixel. Returns (findings, the group's clear levels)."""
    lim = {"fwhm": FWHM_RISE, "elong": ELONG_MIN, "elong_ratio": ELONG_RATIO, **(limits or {})}
    n = len(rows)
    t = np.array([r["t"] for r in rows], float)
    col = {k: np.array([_f(r.get(k)) for r in rows]) for k in ("stars", "fwhm", "elong", "sky", "transparency")}
    w = window(n)
    sm = {k: smooth(v, w) for k, v in col.items()}
    clear = {"stars": _pct(col["stars"], 80), "fwhm_px": _pct(col["fwhm"], 25),
             "elongation": _pct(col["elong"], 50), "sky": _pct(col["sky"][col["sky"] > 0], 20)}
    out: list[dict] = []
    if n < MIN_FRAMES:
        return out, clear

    nt = _Night(t, col, sm, clear, group, clock, np.array([_f(r.get("alt")) for r in rows]), scale)
    m_stars, r_sky, r_tr, r_fw, r_el = _night_runs(nt, lim)
    used: set[tuple[str, tuple[int, int]]] = set()
    events = [_star_event(nt, sp, r_sky, r_tr, r_el, r_fw, used) for sp in runs(m_stars)]
    events += _sky_events(nt, r_sky, used) + _haze_events(nt, r_tr, used)
    events += _trailing_events(nt, r_el, used) + _soft_events(nt, r_fw, used)
    events.sort(key=lambda e: e[0])
    out += [e for _i, e in events]
    busy = [(f["t_start"], f["t_end"]) for f in out if "t_start" in f]
    _cooling(nt, out, busy)
    out += _height(nt) + _focus_drift(nt, busy) + _uneven(nt, rows)
    # drift and dithering (after registration)
    out += drift_findings(rows, group, clock, t)
    return out, clear


def _night_runs(nt: _Night, lim: dict):
    """The frames with too few stars, and the runs of a bright sky, dimmed stars, swollen stars and
    elongated stars, each against the group's clear level."""
    n = nt.n
    base_s, base_f, base_e, base_k, base_t = nt.base_s, nt.base_f, nt.base_e, nt.base_k, nt.base_t
    m_stars = nt.mask("stars", lambda v: v < STAR_DROP * base_s) if base_s > 0 else np.zeros(n, bool)
    m_sky = nt.mask("sky", lambda v: v > SKY_RISE * base_k) if base_k > 0 else np.zeros(n, bool)
    m_tr = nt.mask("transparency", lambda v: v < TRANSPARENCY_DROP * base_t) if base_t > 0 else np.zeros(n, bool)
    m_fw = nt.mask("fwhm", lambda v: v > lim["fwhm"] * base_f) if base_f > 0 else np.zeros(n, bool)
    m_stars &= nt.beyond_height("stars", lambda v, b: v < STAR_DROP * b, 80)
    m_tr &= nt.beyond_height("transparency", lambda v, b: v < TRANSPARENCY_DROP * b, 80)
    m_fw &= nt.beyond_height("fwhm", lambda v, b: v > lim["fwhm"] * b, 25)
    e_lim = max(lim["elong"], lim["elong_ratio"] * base_e) if math.isfinite(base_e) else lim["elong"]
    m_el = nt.mask("elong", lambda v: v > e_lim)
    return m_stars, runs(m_sky), runs(m_tr), runs(m_fw), runs(m_el)


def _overlapping(runs, sp) -> list:
    """The runs that overlap the run sp."""
    return [r for r in runs if _overlap(r, sp)]


def _star_event(nt: _Night, sp, r_sky, r_tr, r_el, r_fw, used) -> tuple[int, dict]:
    """One run of too few stars, named by what came with it: elongated stars, a bright sky or dimmed
    stars, swollen stars, or nothing else. The runs it explains go into used."""
    fall = 1 - nt.peak("stars", sp, np.min) / nt.base_s
    sky, tr, el, fw = (_overlapping(runs, sp) for runs in (r_sky, r_tr, r_el, r_fw))
    when = nt.when(sp)
    if el:
        used.update(("elong", r) for r in el)
        e = nt.peak("elong", sp, np.max)
        msg = (f"stars elongated (up to {e:.2f}, usually {nt.base_e:.2f}) and {fall:.0%} fewer were found {when}: "
               "trailing, wind or a cable snag")
        return sp[0], nt.finding("trailing", msg, sp, elongation_max=e, star_fall=fall)
    if sky or tr:
        used.update([("sky", r) for r in sky] + [("transparency", r) for r in tr])
        return sp[0], _cloud(nt, sp, fall, when, sky, tr)
    if fw:
        used.update(("fwhm", r) for r in fw)
        g = nt.peak("fwhm", sp, np.max) / nt.base_f
        msg = (f"stars swelled {g:.1f}x and {fall:.0%} fewer were found {when}: the focus slipped, dew on the "
               "optics, or poor seeing")
        return sp[0], nt.finding("soft", msg, sp, fwhm_rise=g, star_fall=fall)
    known = np.isfinite(nt.air).all()                  # the height's own part is out of these frames already
    msg = (f"star count fell {fall:.0%} {when}, with the sky unchanged: thin high cloud"
           + (" or dew on the optics" if known else ", dew on the optics, or the target sinking low"))
    return sp[0], nt.finding("fewer_stars", msg, sp, star_fall=fall)


def _cloud(nt: _Night, sp, fall, when, sky, tr) -> dict:
    """Fewer stars with a brighter sky or dimmer stars: cloud or haze."""
    bits = [f"star count fell {fall:.0%}"]
    nums = {"star_fall": fall}
    if sky:
        rise = nt.peak("sky", sp, np.max) / nt.base_k
        bits.append(f"the sky rose {rise:.1f}x")
        nums["sky_rise"] = rise
    if tr:
        dim = 1 - nt.peak("transparency", sp, np.min) / nt.base_t
        bits.append(f"the stars dimmed {dim:.0%}")
        nums["dimming"] = dim
    msg = " and ".join([", ".join(bits[:-1]), bits[-1]] if len(bits) > 2 else bits) + f" {when}: cloud or haze"
    return nt.finding("cloud", msg, sp, **nums)


def _sky_events(nt: _Night, r_sky, used) -> list[tuple[int, dict]]:
    """Runs of a brighter sky that no star-count drop explained."""
    events = []
    for sp in r_sky:
        if ("sky", sp) in used:
            continue
        rise = nt.peak("sky", sp, np.max) / nt.base_k
        why = ("dawn, the Moon rising, or a light nearby" if sp[1] == nt.n - 1 else
               "the Moon, a light nearby, or cloud lit by the town" if sp[0] > 0 else
               "twilight not yet over, or the Moon setting")
        msg = (f"the sky brightened {rise:.1f}x {nt.when(sp)}: {why}"
               + (" (frames above 2.5x are rejected)" if rise > SKY_REJECT else ""))
        events.append((sp[0], nt.finding("sky", msg, sp, sky_rise=rise)))
    return events


def _haze_events(nt: _Night, r_tr, used) -> list[tuple[int, dict]]:
    """Runs of dimmer stars with the star count holding."""
    events = []
    for sp in r_tr:
        if ("transparency", sp) in used:
            continue
        dim = 1 - nt.peak("transparency", sp, np.min) / nt.base_t
        msg = f"the stars dimmed {dim:.0%} {nt.when(sp)}, the star count holding: thin cloud or haze"
        events.append((sp[0], nt.finding("haze", msg, sp, dimming=dim)))
    return events


def _trailing_events(nt: _Night, r_el, used) -> list[tuple[int, dict]]:
    """Runs of elongated stars with the star count holding."""
    events = []
    for sp in r_el:
        if ("elong", sp) in used:
            continue
        e = nt.peak("elong", sp, np.max)
        msg = (f"stars elongated {nt.when(sp)} (up to {e:.2f}, usually {nt.base_e:.2f}): trailing, wind "
               "or a cable snag")
        events.append((sp[0], nt.finding("trailing", msg, sp, elongation_max=e)))
    return events


def _soft_events(nt: _Night, r_fw, used) -> list[tuple[int, dict]]:
    """Runs of swollen stars with the star count holding."""
    events = []
    for sp in r_fw:
        if ("fwhm", sp) in used:
            continue
        g = nt.peak("fwhm", sp, np.max) / nt.base_f
        msg = f"star size up {g:.1f}x {nt.when(sp)}: the seeing worsened, the focus slipped, or dew"
        events.append((sp[0], nt.finding("soft", msg, sp, fwhm_rise=g)))
    return events


def _cooling(nt: _Night, out: list[dict], busy: list) -> None:
    """Cooling: star size falling over the first part of the night, then settling. Put first in out."""
    t, n, fw = nt.t, nt.n, nt.sm["fwhm"]
    half = fw[n // 2:]
    settled = float(np.nanmedian(half)) if np.isfinite(half).any() else float("nan")
    if not (math.isfinite(settled) and settled > 0 and math.isfinite(fw[0]) and fw[0] >= COOLING_RATIO * settled):
        return
    if not nt.beyond_height("fwhm", lambda v, _b: v >= COOLING_RATIO * np.nanmedian(v[n // 2:]), 25)[0]:
        return                                               # the target rose out of thick air
    k = next((i for i in range(n) if math.isfinite(fw[i]) and fw[i] <= 1.05 * settled), None)
    if k is not None and k >= MIN_RUN and k <= 0.6 * n and t[k] - t[0] >= COOLING_MIN_S:
        msg = (f"star size fell from {fw[0]:.1f} to {settled:.1f} px over the first {duration(t[k] - t[0])}, "
               "then settled: the optics were still cooling (set the telescope out an hour earlier, or "
               "refocus once it has settled)")
        out.insert(0, nt.finding("cooling", msg, (0, k), fwhm_start=float(fw[0]), fwhm_settled=settled))
        busy.append((t[0], t[k]))


def _uneven(nt: _Night, rows: list[dict]) -> list[dict]:
    """A group whose usual accepted frame is much softer or longer than its best ones: every other limit is
    relative to the group's median, and so misses it."""
    from . import stack as _stack
    ok = np.array([r.get("cls", "light") == "light" for r in rows], bool)
    un = _stack.unevenness(nt.col["fwhm"][ok], nt.col["elong"][ok])
    if un is None or un["ratio"] < _stack.UNEVEN:
        return []
    msg = (f"half the frames are much poorer than the best ones: stars {un['fwhm']:.1f} px across with an elongation of "
           f"{un['elong']:.2f}, against {un['best_fwhm']:.1f} px and {un['best_elong']:.2f} in the best quarter. The optics "
           "can do better: look at the wind, the tracking and the focus")
    return [nt.finding("uneven", msg, (0, nt.n - 1), **un)]


def _height(nt: _Night) -> list[dict]:
    """Star size or brightness that changed along with the target's height, by no more than the air explains."""
    if nt.level is None:
        return []
    low, high = nt.air >= np.percentile(nt.air, 75), nt.air <= np.percentile(nt.air, 25)

    def change(v) -> tuple[float, float]:
        """(the value through the most air over that through the least, its correlation with the air)"""
        ok = np.isfinite(v)
        if ok.sum() < MIN_FRAMES or not (ok & low).any() or not (ok & high).any() or np.std(v[ok]) <= 0:
            return float("nan"), 0.0
        return (float(np.median(v[ok & low]) / max(np.median(v[ok & high]), 1e-12)),
                float(np.corrcoef(nt.air[ok], v[ok])[0, 1]))

    grew, r_size = change(nt.col["fwhm"])
    dim, r_dim = change(nt.col["transparency"])
    size = grew >= SIZE_CHANGE and r_size >= TREND_R and grew <= 1.05 * change(nt.swell)[0]
    more = float(np.median(nt.air[low]) - np.median(nt.air[high]))
    dimmed = dim <= DIM_CHANGE and r_dim <= -TREND_R and dim >= 0.95 * 10 ** (-0.4 * AIR_LOSS_MOST * more)
    if not (size or dimmed):
        return []
    h = {"altitude_start_deg": nt.alt[0], "altitude_end_deg": nt.alt[-1], "altitude_highest_deg": nt.alt.max(),
         "altitude_lowest_deg": nt.alt.min(), "altitude_median_deg": float(np.median(nt.alt))}
    bits = ([f"the stars were {grew:.1f}x as wide"] if size else []) + ([f"{1 - dim:.0%} dimmer"] if dimmed else [])
    what = (" and ".join(bits) if size else "the stars were " + bits[0]) + " when the target was lowest"
    not_for = " or ".join((["the focus"] if size else []) + (["cloud"] if dimmed else []))
    why = f": the thicker air there is enough to explain it, so don't take it for {not_for}"
    f = nt.finding("height", f"{what} (it {targetheight.moved(h)}, its light crossing {targetheight.air(h)}){why}",
                   (0, nt.n - 1), **({"fwhm_rise": grew} if size else {}), **({"dimming": 1 - dim} if dimmed else {}),
                   **{k: float(v) for k, v in h.items()})
    f["log"] = what + why                                    # no heights in the log: it goes into bug reports
    return [f]


def _focus_drift(nt: _Night, busy: list) -> list[dict]:
    """Focus drift: star size rising steadily, away from the events found before."""
    t, n, col = nt.t, nt.n, nt.col
    keep = np.array([not any(a <= x <= b for a, b in busy) for x in t])
    if keep.sum() < MIN_FRAMES or np.ptp(t[keep]) < FOCUS_MIN_S:
        return []
    rise, r = trend(t[keep], col["fwhm"][keep])
    if not (rise >= FOCUS_DRIFT and r >= TREND_R):
        return []
    beyond = ""
    if nt.level is not None:
        left, r_left = trend(t[keep], nt.level["fwhm"][keep])
        if not (left >= FOCUS_DRIFT and r_left >= TREND_R):
            return []                                    # the target sank into thicker air (_height says so)
        beyond = ", more than the target's height explains" if left < rise else ""
    v = col["fwhm"][keep]
    if _focus.step(t, col["fwhm"], keep & np.isfinite(col["fwhm"]), FOCUS_DRIFT / 2 * float(np.nanmedian(v))):
        return []                                        # one jump, not a drift: the focus section names it
    msg = (f"star size grew steadily, {rise:.0%} over {duration(np.ptp(t[keep]))}{beyond}: the focus drifting as the "
           "telescope cools; refocus every hour or so, or after the temperature drops a degree or two")
    return [nt.finding("focus_drift", msg, (int(np.argmax(keep)), n - 1 - int(np.argmax(keep[::-1]))),
                       rise=rise, correlation=r, fwhm_first=_pct(v[:max(3, len(v) // 5)], 50),
                       fwhm_last=_pct(v[-max(3, len(v) // 5):], 50))]


def _jump_findings(xs: np.ndarray, ys: np.ndarray, rot: np.ndarray, tt: np.ndarray, group: str,
                   clock: Clock) -> tuple[list[dict], list[int]]:
    """(findings, frame indices) for each jump on the sensor much bigger than the usual step between
    frames: a meridian flip when the field turned round, else re-framed or bumped."""
    out = []
    steps = np.hypot(np.diff(xs), np.diff(ys))
    usual = float(np.median(steps)) if steps.size else 0.0
    cuts = [i + 1 for i, s in enumerate(steps) if s > max(JUMP_PX, 6 * usual)]
    for c in cuts:
        turn = abs(((rot[c] - rot[c - 1]) + 180) % 360 - 180)
        what = "a meridian flip" if turn > 150 else "re-framed, or the mount was bumped"
        out.append(finding("jump", f"the frames jumped {steps[c - 1]:.0f} px at {clock.label(tt[c])}: {what}",
                           group, tt, (c, c), clock, px=float(steps[c - 1]), rotation_deg=float(turn)))
    return out, cuts


def _stretch_finding(xs: np.ndarray, ys: np.ndarray, tt: np.ndarray, a: int, b: int, group: str,
                     clock: Clock) -> dict | None:
    """Drift, no dithering or dithering over frames a to b - 1, from a straight-line fit of where the
    stars sat: None when the stretch has no time span or fits none of the three."""
    sx, sy, st = xs[a:b], ys[a:b], tt[a:b]
    if np.ptp(st) <= 0:
        return None
    px = np.polyfit(st, sx, 1)
    py = np.polyfit(st, sy, 1)
    span = float(np.ptp(st))
    dx, dy = float(px[0] * span), float(py[0] * span)
    net = math.hypot(dx, dy)
    scatter = float(np.sqrt(np.mean((sx - np.polyval(px, st)) ** 2 + (sy - np.polyval(py, st)) ** 2)))
    whole = "all session" if (a == 0 and b == len(xs)) else f"from {clock.label(st[0])} to {clock.label(st[-1])}"
    if scatter <= DITHER_PX and net >= DRIFT_MIN_PX:
        rate = net / span * 3600
        msg = (f"the stars drifted one way {whole}: {net:.0f} px toward {direction(dx, dy)} of the frame over "
               f"{duration(span)} (about {rate:.0f} px an hour), never dithered: dither by 10-20 px every few frames "
               "next time, so the sensor's fixed pattern can be measured and no walking noise or streaks are left")
        return finding("drift", msg, group, tt, (a, b - 1), clock, drift_px=net, px_per_hour=rate,
                       scatter_px=scatter)
    if scatter <= DITHER_PX:
        msg = (f"the frames hardly moved on the sensor ({net:.0f} px {whole}): dither by 10-20 px every few frames "
               "next time, or the sensor's fixed pattern stays in the stack")
        return finding("no_dither", msg, group, tt, (a, b - 1), clock, drift_px=net, scatter_px=scatter)
    if scatter >= 2 * DITHER_PX:
        msg = f"the frames were dithered (about {scatter:.0f} px around a {net:.0f} px drift {whole}): good"
        return finding("dithered", msg, group, tt, (a, b - 1), clock, drift_px=net, scatter_px=scatter)
    return None


def drift_findings(rows: list[dict], group: str, clock: Clock, t: np.ndarray) -> list[dict]:
    """How the stars moved on the sensor through the night: jumps (re-framed, a meridian flip, a
    bump), a steady drift without dithering, or dithering."""
    have = [i for i, r in enumerate(rows) if math.isfinite(_f(r.get("x"))) and math.isfinite(_f(r.get("y")))]
    if len(have) < MIN_FRAMES:
        return []
    xs = np.array([_f(rows[i]["x"]) for i in have])
    ys = np.array([_f(rows[i]["y"]) for i in have])
    rot = np.array([_f(rows[i].get("rotation"), 0.0) for i in have])
    tt = t[have]
    out, cuts = _jump_findings(xs, ys, rot, tt, group, clock)
    # the longest stretch between jumps decides drift against dithering
    bounds = [0] + cuts + [len(xs)]
    a, b = max(zip(bounds[:-1], bounds[1:], strict=True), key=lambda ab: ab[1] - ab[0])
    if b - a < MIN_FRAMES:
        return out
    f = _stretch_finding(xs, ys, tt, a, b, group, clock)
    if f is not None:
        out.append(f)
    return out


def gap_findings(t: np.ndarray, clock: Clock, group: str = "", min_s: float = GAP_MIN_S) -> list[dict]:
    """Stretches with no frames: 'no frames from 01:12 to 01:48 (36 min)'."""
    t = np.sort(np.asarray(t, float))
    if t.size < MIN_FRAMES:
        return []
    d = np.diff(t)
    usual = float(np.median(d)) if d.size else 0.0
    out = []
    for i, g in enumerate(d):
        if g >= max(min_s, GAP_CADENCE * usual):
            out.append(finding("gap", f"no frames from {clock.label(t[i])} to {clock.label(t[i + 1])} "
                                      f"({duration(g)}): cloud, a break, or the capture stopped", group,
                               t, (i, i + 1), clock, seconds=float(g)))
    return out


def night_rows(out: Path, track: targetheight.Track | None = None) -> tuple[list[dict], dt.datetime | None, dict]:
    """The lights of a night (light and reject rows of manifest.csv), with what registration adds:
    deepskyproc's stacks\\*\\report.json frames, cometproc's locate.json frame_list. track: the target's heights."""
    out = Path(out)
    try:
        with open(out / "manifest.csv", newline="", encoding="utf-8") as fh:
            man = list(csv.DictReader(fh))
    except OSError:
        return [], None, {}
    lights = _night_lights(man)
    if not lights:
        return [], None, {}
    t0 = min(_time(r["timestamp"]) for r in lights)
    reg = registration(out)
    rows = [_light_row(r, t0, reg, track) for r in lights]
    counts = {"lights": sum(r["cls"] == "light" for r in lights), "rejected": sum(r["cls"] == "reject" for r in lights),
              "registered": sum(1 for r in rows if "x" in r)}
    return sorted(rows, key=lambda r: r["t"]), t0, counts


def _night_lights(man: list[dict]) -> list[dict]:
    """The manifest's lights and rejected lights with a time (not the 'darks' that caught light,
    which the inventory rejects too)."""
    return [r for r in man if r.get("cls") in ("light", "reject") and _time(r.get("timestamp"))
            and "not used as a dark" not in (r.get("notes") or "")]


def _light_row(r: dict, t0: dt.datetime, reg: dict, track: targetheight.Track | None = None) -> dict:
    """One light's row: its manifest numbers, seconds since the night's first light, its registration and,
    with a track, the target's height."""
    name = Path(r["path"]).name
    if track is not None and not track.missing:
        reg = {**reg, name: {**reg.get(name, {}), "alt": track.altitude(_time(r["timestamp"]))}}
    return {"name": name, "group": r.get("group") or "", "cls": r.get("cls"),
            "t": (_time(r["timestamp"]) - t0).total_seconds(),
            "stars": _f(r.get("stars")), "fwhm": _f(r.get("fwhm_px")), "elong": _f(r.get("elong")),
            "sky": _f(r.get("sky")), "temp": _f(r.get("temperature_c")), **reg.get(name, {})}


def _registered_frames(out: Path) -> list[dict]:
    """registration: the frames the stacks' reports and locate.json (comet runs) list, each with its
    path, transform m and brightness scale k; files that don't read are skipped."""
    frames: list[dict] = []
    for rp in sorted((out / "stacks").glob("*/report.json")):
        try:
            frames += json.loads(rp.read_text(encoding="utf-8")).get("frames") or []
        except (OSError, ValueError):
            pass
    lj = out / "locate.json"
    if lj.is_file():
        try:
            for f in json.loads(lj.read_text(encoding="utf-8")).get("frame_list") or []:
                frames.append({"path": f.get("path"), "m": f.get("m_star"), "k": f.get("k")})
        except (OSError, ValueError):
            pass
    return frames


def _frame_pose(f: dict) -> dict:
    """registration: one frame's shift (x, y), rotation and brightness (1/k, not yet scaled to the
    clearest), each left out when the frame doesn't give it."""
    m, k = f.get("m"), _f(f.get("k"))
    d: dict = {}
    if m is not None:
        try:
            m = np.asarray(m, float)
            # m maps a frame onto the reference: a star at p in the frame is at p + t there,
            # so the stars sat at -t on the sensor, relative to the reference
            d.update(x=-float(m[0][2]), y=-float(m[1][2]),
                     rotation=math.degrees(math.atan2(float(m[1][0]), float(m[0][0]))))
        except (TypeError, ValueError, IndexError):
            pass
    if math.isfinite(k) and k > 0:
        d["transparency"] = 1.0 / k
    return d


def registration(out: Path) -> dict[str, dict]:
    """Per frame name: transparency (1/k, the brightness scale to the reference, as a share of the
    clearest), x, y (the stars' shift on the sensor against the reference) and rotation."""
    res: dict[str, dict] = {}
    for f in _registered_frames(Path(out)):
        d = _frame_pose(f)
        if f.get("path"):
            res[Path(str(f["path"])).name] = d
    tr = [d["transparency"] for d in res.values() if "transparency" in d]
    if tr:
        top = _pct(tr, 90)
        for d in res.values():
            if "transparency" in d:
                d["transparency"] = d["transparency"] / top
    return res


def night_report(out: Path, tool: str, stage: str, title: str = "", settings: dict | None = None,
                 track: targetheight.Track | None = None) -> dict:
    """The session health report of a night's run folder (deepskyproc, cometproc), from its
    manifest.csv and, once registered, the stacks' reports or locate.json. track: the target's heights
    (astrocore.targetheight), which tell a low target from cloud and a focus that drifted."""
    rows, t0, counts = night_rows(out, track)
    inv = (settings or {}).get("inventory", {})
    limits = {"fwhm": _f(inv.get("reject_fwhm_ratio"), FWHM_RISE), "elong": _f(inv.get("reject_elongation"), ELONG_MIN),
              "elong_ratio": _f(inv.get("reject_elongation_ratio"), ELONG_RATIO)}
    clock = Clock(t0)
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["group"], []).append(r)
    scales = _scales(out, by) if track is not None and not track.missing else {}
    findings, groups = _group_health(by, clock, limits, scales)
    findings += gap_findings(np.array([r["t"] for r in rows]), clock)
    findings.sort(key=lambda f: f.get("t_start", 0))
    span = rows[-1]["t"] if rows else 0.0
    trends = _night_trends(by, findings, scales)
    rep = report(tool, stage, "night", title, findings, groups, {
        "start": t0.isoformat() if t0 else None,
        "end": (t0 + dt.timedelta(seconds=span)).isoformat() if t0 else None,
        "duration_s": round(span, 1), **counts},
        basis=("the inventory's numbers per frame (star count, star size, elongation, sky level)"
               + ("; the registration's drift and the stars' brightness" if counts.get("registered") else
                  "; the drift and the stars' brightness are added once the frames are registered")))
    if trends:
        rep["focus"] = clean(trends)
    if track is not None and rows:
        rep["height_note"] = _height_note(track, rows)
    return rep


def _height_note(track: targetheight.Track, rows: list[dict]) -> str:
    """What the report's findings know of the target's height."""
    if track.missing:
        return f"The target's height isn't in this report: {track.missing}."
    if any(r["alt"] < 0 for r in rows):
        return ("The target's height isn't in this report: by the camera's clock and the saved site it was below the "
                "horizon, so check the clock, its time zone and the site.")
    where = f" from the site \"{track.site_name}\"" if track.site_name else ""
    return f"The target's height is worked out from the frames' times and its place in the sky{where}."


def _scales(out: Path, by: dict) -> dict[str, float | None]:
    """Each light group's image scale (arcsec per pixel): measured, else the gear's; None when unknown."""
    from . import advisor, gearframes
    gear = gearframes.read(out)
    return {g: advisor._scale_of(gear, g) for g in by}


def _group_health(by: dict[str, list[dict]], clock, limits: dict, scales: dict) -> tuple[list[dict], list[dict]]:
    """Each light group's findings and summary row, the largest group first."""
    findings, groups = [], []
    for g, rs in sorted(by.items(), key=lambda kv: -len(kv[1])):
        f, clear = night_findings(rs, g, clock, limits, scales.get(g))
        findings += f
        groups.append({"group": g, "frames": len(rs), "rejected": sum(r["cls"] == "reject" for r in rs),
                       "start": clock.label(rs[0]["t"]), "end": clock.label(rs[-1]["t"]),
                       "clear": {k: (round(v, 3) if math.isfinite(v) else None) for k, v in clear.items()}})
    return findings, groups


def _night_trends(by: dict[str, list[dict]], findings: list[dict], scales: dict) -> list[dict]:
    """Focus and temperature trends (#233) from each group's accepted lights, the largest group first. Frames
    in a stretch of cloud or haze are marked, and don't count: haze swells the stars too."""
    trends = []
    for g, rs in sorted(by.items(), key=lambda kv: -len(kv[1])):
        hazy = [(f["t_start"], f["t_end"]) for f in findings
                if f["group"] == g and f["kind"] in ("cloud", "haze") and "t_start" in f]
        kept = [{**r, "cloud": any(a - 0.1 <= r["t"] <= b + 0.1 for a, b in hazy)} for r in rs if r["cls"] == "light"]
        tr = _focus.analyse(kept, g)
        if tr:
            trends.append(_without_height(tr, kept, g, scales.get(g)))
    return trends


def _without_height(tr: dict, rows: list[dict], group: str, scale) -> dict:
    """A trend that asks for refocusing, judged again without the part of the stars' growth that the target's
    sinking explains: the interval and the advice follow what is left. The chart keeps the measured sizes."""
    if not tr.get("refocus_every_min"):
        return tr
    col = {k: np.array([_f(r.get(k)) for r in rows]) for k in ("stars", "fwhm", "elong", "sky", "transparency")}
    nt = _Night(np.array([r["t"] for r in rows]), col, {}, {"stars": 0.0, "fwhm_px": _pct(col["fwhm"], 25),
                "elongation": 0.0, "sky": 0.0}, group, None, np.array([_f(r.get("alt")) for r in rows]), scale)
    if nt.level is None or not nt.swell.max() > 1:
        return tr
    left = _focus.analyse([{**r, "fwhm": float(v)} for r, v in zip(rows, nt.level["fwhm"], strict=True)], group)
    if left is None or left["px_per_hour"] >= tr["px_per_hour"]:
        return tr                                            # the target was rising: the growth isn't the air's
    out = {k: v for k, v in tr.items() if k not in ("refocus_every_min", "refocus_every_c")}
    out.update({k: left[k] for k in ("refocus_every_min", "refocus_every_c", "steady") if k in left})
    out["px_per_hour_without_height"] = left["px_per_hour"]
    if left.get("refocus_every_min"):
        out["advice"] = f"with the part that the target's sinking explains taken out, {left['advice']}"
    else:
        out["advice"] = (f"the stars grew {tr['px_per_hour']:.2f} px an hour while the target sank, no more than the thicker "
                         "air explains: one focus was enough")
    return out


# ============================================================================ lucky-imaging captures
def _typical(fs, ok) -> np.ndarray:
    """Which found frames look like the rest of the capture (lucky.stack.typical_frames): something
    else taken for the target in a few frames has another size or brightness, and its place isn't the
    target's. All of them when the frameset can't say."""
    idx = np.flatnonzero(ok)
    out = np.ones(len(ok), bool)
    if idx.size < MIN_FRAMES or getattr(fs, "level", None) is None or \
            (not getattr(fs, "surface", False) and getattr(fs, "diam_frames", None) is None):
        return out
    from .lucky.stack import typical_frames
    out[idx] = typical_frames(fs, idx)
    return out


def capture_report(fs, tool: str, title: str = "", times=None, fps: float | None = None) -> dict:
    """The session health report of one capture (planetproc, solarproc, lunarproc) from its
    FrameSet: each frame's grade (sharpness), brightness above the sky, position in the frame and
    whether the target was found. `times` (seconds, one per frame) when the frameset has none."""
    n = int(fs.n)
    tm = fs.times if getattr(fs, "times", None) is not None else times
    if tm is not None and len(tm) >= n and np.isfinite(np.asarray(tm[:n], float)).all():
        t = np.asarray(tm[:n], float)
        t = t - t[0]
    else:
        t = np.arange(n, dtype=float) / float(fps or 30.0)
    ok = np.asarray(fs.ok[:n], bool)
    q = np.where(ok, np.asarray(fs.quality[:n], float), np.nan)
    lv = np.where(ok, np.asarray(fs.level[:n], float), np.nan)
    placed = ok & _typical(fs, ok)            # the frames the stacker would take for the target
    x = np.where(placed, np.asarray(fs.x0[:n], float), np.nan)
    y = np.where(placed, np.asarray(fs.y0[:n], float), np.nan)
    frame = tuple(getattr(fs, "frame_shape", ()) or ())
    findings = capture_findings(t, ok, q, lv, x, y, frame[:2] if len(frame) >= 2 else None,
                                surface=bool(getattr(fs, "surface", False)))
    return report(tool, "stack", "capture", title, findings, [], {
        "frames": n, "found": int(ok.sum()), "duration_s": round(float(t[-1]) if n else 0.0, 2)},
        basis="each frame's sharpness grade, brightness, position in the frame and whether the target was found")


def _capture_sky_findings(t, quality, level, w: int, clock: Clock) -> list[dict]:
    """Cloud (the target dimmed), seeing that worsened for a while, and a steady rise or fall in
    sharpness through a capture, from the brightness and sharpness smoothed over `w` frames."""
    n = len(t)
    out: list[dict] = []
    lvs, qs = smooth(level, w), smooth(quality, w)
    base_l, base_q = _pct(lvs, 80), _pct(qs, 50)
    r_cloud = runs(np.isfinite(lvs) & (lvs < LEVEL_DROP * base_l), max(MIN_RUN, w)) if base_l > 0 else []
    for sp in r_cloud:
        dim = 1 - float(np.nanmin(lvs[sp[0]:sp[1] + 1])) / base_l
        msg = (f"the target dimmed {dim:.0%} {_when(t, sp, clock, n)}: cloud passing (those frames grade lower, "
               "so few of them are kept)")
        out.append(finding("cloud", msg, "", t, sp, clock, dimming=dim))
    if base_q > 0:
        for sp in runs(np.isfinite(qs) & (qs < QUALITY_DROP * base_q), max(MIN_RUN, w)):
            if any(_overlap(sp, c) for c in r_cloud):
                continue
            fall = 1 - float(np.nanmin(qs[sp[0]:sp[1] + 1])) / base_q
            msg = f"sharpness fell {fall:.0%} {_when(t, sp, clock, n)}: the seeing worsened for a while"
            out.append(finding("seeing", msg, "", t, sp, clock, sharpness_fall=fall))
        ch, r = trend(t, quality)
        if abs(ch) >= QUALITY_TREND and abs(r) >= 0.5 * TREND_R:
            word = "fell" if ch < 0 else "rose"
            why = ("the seeing worsened, or the target sank lower" if ch < 0 else
                   "the seeing improved, or the target rose higher")
            msg = f"sharpness {word} steadily, {abs(ch):.0%} through the capture ({duration(t[-1])}): {why}"
            out.append(finding("seeing_trend", msg, "", t, (0, n - 1), clock, change=ch, correlation=r))
    return out


def _jumps(gx, gy, gt, steps, big: float, clock: Clock) -> list[dict]:
    """The target's jumps that it stays after: the median place over JUMP_SETTLE frames on each side
    of a big step moved as far too. A step there and straight back (a reflection, a bright edge or a
    gap in cloud taken for the target in a few frames) moves neither median. More than JUMPS_LISTED
    of them make one line that counts them."""
    k = JUMP_SETTLE
    found, last = [], -k
    for i in np.flatnonzero(steps > big):
        if i < last + k:
            continue
        lo, hi = max(0, i + 1 - k), min(len(gx), i + 1 + k)
        moved = math.hypot(float(np.median(gx[i + 1:hi]) - np.median(gx[lo:i + 1])),
                           float(np.median(gy[i + 1:hi]) - np.median(gy[lo:i + 1])))
        if moved > big:
            found.append((int(i) + 1, moved))
            last = int(i)
    if len(found) <= JUMPS_LISTED:
        return [finding("jump", f"the target jumped {s:.0f} px at {clock.label(gt[j])}: the mount was nudged or "
                                "re-centred", "", gt, (j, j), clock, px=float(s)) for j, s in found]
    a, b = found[0][0], found[-1][0]
    return [finding("jump", f"the target jumped {len(found)} times between {clock.label(gt[a])} and "
                            f"{clock.label(gt[b])}: wind, or a loose mount?", "", gt, (a, b), clock,
                    jumps=len(found), px=float(max(s for _j, s in found)))]


def _capture_motion_findings(t, x, y, frame, clock: Clock) -> list[dict]:
    """Jumps of the target in the frame (the mount nudged or re-centred) and a drift across it over a
    capture (tracking or polar alignment)."""
    out: list[dict] = []
    good = np.isfinite(x) & np.isfinite(y)
    if good.sum() >= MIN_FRAMES and np.ptp(t[good]) > 0:
        gx, gy, gt = x[good], y[good], t[good]
        steps = np.hypot(np.diff(gx), np.diff(gy))
        usual = float(np.median(steps)) if steps.size else 0.0
        size = float(min(frame))
        out += _jumps(gx, gy, gt, steps, max(0.05 * size, 8 * usual, 10.0), clock)
        dx, dy = float(gx[-1] - gx[0]), float(gy[-1] - gy[0])
        net = math.hypot(dx, dy)
        if net >= CAPTURE_DRIFT * size:
            rate = net / max(float(np.ptp(gt)), 1e-9) * 60
            msg = (f"the target drifted {net:.0f} px toward {direction(dx, dy)} of the frame in "
                   f"{duration(np.ptp(gt))} (about {rate:.0f} px a minute): tracking or polar alignment; "
                   "a longer capture would lose it off the edge")
            out.append(finding("drift", msg, "", gt, (0, len(gt) - 1), clock, drift_px=net, px_per_minute=rate,
                               frame_px=size))
    return out


def capture_findings(t, ok, quality, level, x, y, frame=None, surface: bool = False) -> list[dict]:
    """The timeline of a capture (seconds from its start); see capture_report."""
    n = len(t)
    clock = Clock(None)
    out: list[dict] = []
    if n < MIN_FRAMES:
        return out
    w = int(max(5, min(51, n // 20))) | 1
    lost_min = max(MIN_RUN, int(0.02 * n))
    for sp in runs(~np.asarray(ok, bool), lost_min):
        msg = (f"the target was not found in {sp[1] - sp[0] + 1} frames {_when(t, sp, clock, n)}: it left the "
               "frame, or cloud covered it")
        out.append(finding("lost", msg, "", t, sp, clock))
    out += _capture_sky_findings(t, quality, level, w, clock)
    if not surface and frame:
        out += _capture_motion_findings(t, x, y, frame, clock)
    out.sort(key=lambda f: f.get("t_start", 0))
    return out


# ============================================================================ eclipses
def _corona_findings(runs_: list[dict], t0: dt.datetime, clock: Clock) -> list[dict]:
    """Thin cloud during totality, from the corona's brightness in each exposure run: a stretch of runs below
    CORONA_DROP of the clearest one's."""
    runs_ = sorted((r for r in runs_ if _time(r.get("start")) and _time(r.get("end")) and _f(r.get("level"), 0) > 0),
                   key=lambda r: _time(r["start"]))
    if len(runs_) < 2:
        return []
    at = Clock(clock.start, seconds=True)
    lv = np.array([_f(r["level"]) for r in runs_])
    lv = lv / lv.max()
    ts = np.array([[(_time(r[k]) - t0).total_seconds() for k in ("start", "end")] for r in runs_])
    out = []
    for i0, i1 in runs(lv < CORONA_DROP, 1):
        dim = 1 - float(lv[i0:i1 + 1].min())
        t = np.array([ts[i0, 0], ts[i1, 1]])
        msg = (f"the corona was up to {dim:.0%} dimmer for its exposure in totality from {at.label(t[0])} to "
               f"{at.label(t[1])}: thin cloud or haze (the HDR picture evens the runs out, but those have more noise)")
        out.append({**finding("cloud", msg, "", t, (0, 1), at, dimming=dim),
                    "frames": int(sum(int(_f(r.get("frames"), 0)) for r in runs_[i0:i1 + 1]))})
    return out


def _eclipse_lights(out: Path) -> list[dict]:
    """The manifest's light frames with a time, in time order."""
    try:
        with open(out / "manifest.csv", newline="", encoding="utf-8") as fh:
            man = list(csv.DictReader(fh))
    except OSError:
        man = []
    return sorted((r for r in man if r.get("cls") in ("partial", "contact", "totality", "annular", "lunar")
                   and _time(r.get("timestamp"))), key=lambda r: _time(r["timestamp"]))


def _eclipse_cloud(part: list[dict], t0: dt.datetime, clock: "Clock") -> list[dict]:
    """Cloud from the Sun's brightness per second of exposure in the filtered partial phases."""
    if len(part) < MIN_FRAMES:
        return []
    tp = np.array([(_time(r["timestamp"]) - t0).total_seconds() for r in part])
    lv = np.array([(_f(r.get("p99_9")) - _f(r.get("black"), 0.0))
                   / (_f(r.get("exposure_s")) * max(_f(r.get("iso"), 100.0), 1.0)) for r in part])
    s = smooth(lv, 3)
    base = _pct(s, 80)
    out = []
    if base > 0:
        for sp in runs(np.isfinite(s) & (s < LEVEL_DROP * base)):
            dim = 1 - float(np.nanmin(s[sp[0]:sp[1] + 1])) / base
            msg = (f"the Sun dimmed {dim:.0%} for its exposure {_when(tp, sp, clock, len(tp))}: cloud or haze "
                   "passing (a partial-phase frame there may look soft or uneven)")
            out.append(finding("cloud", msg, "", tp, sp, clock, dimming=dim))
    return out


def _eclipse_basis(corona: bool, total: bool) -> str:
    basis = "each light's time and the Sun's brightness per second of exposure (filtered partial phases)"
    if corona:
        basis += ", and the corona's brightness in each exposure run of totality"
    elif total:
        basis += "; totality is added after the HDR stage has compared its exposures"
    return basis


def eclipse_report(out: Path, tool: str = "eclipseproc", title: str = "", corona: list[dict] | None = None,
                   clock_ahead_s: float | None = None) -> dict:
    """The session health report of an eclipse session (eclipseproc's manifest.csv): cloud from the
    Sun's brightness per second of exposure in the filtered partial phases, and gaps. (No drift: the
    manifest has the bright region's centre, which moves with the phase as the crescent changes, not
    the disc's.)

    corona: once the HDR stage has compared them, totality's exposure runs, each with its first and last frame's
    time ("start", "end"), its frames, and the corona's brightness per second of exposure in it against the other
    runs ("level"). Without it the report says that totality wasn't looked at (#1075).

    clock_ahead_s: how far the camera's clock was ahead of local time, when that is known: the report's times are then
    corrected, as in the tool's other outputs, and it says so. Without it they are the camera's, and it says that (#1197)."""
    lights = _eclipse_lights(Path(out))
    if not lights:
        return report(tool, "inventory", "eclipse", title, [], [], {"frames": 0}, basis="no light frames")
    t0 = _time(lights[0]["timestamp"])
    began = t0 - dt.timedelta(seconds=float(clock_ahead_s or 0.0))        # t0 on the right clock, for what is shown
    clock = Clock(began)
    t_all = np.array([(_time(r["timestamp"]) - t0).total_seconds() for r in lights])
    findings = gap_findings(t_all, clock, min_s=ECLIPSE_GAP_MIN_S)
    part = [r for r in lights if r.get("cls") in ("partial", "annular")
            and _f(r.get("sat_frac"), 1.0) < 0.001 and _f(r.get("exposure_s")) > 0]
    findings += _eclipse_cloud(part, t0, clock)
    findings += _corona_findings(corona or [], t0, clock)
    findings.sort(key=lambda f: f.get("t_start", 0))
    span = float(t_all[-1])
    total = any(r.get("cls") == "totality" for r in lights)
    basis = _eclipse_basis(bool(corona), total)
    known = {} if clock_ahead_s is None else {"camera_clock_ahead_s": round(float(clock_ahead_s), 1)}
    return report(tool, "inventory", "eclipse", title, findings, [], {
        "start": began.isoformat(), "end": (began + dt.timedelta(seconds=span)).isoformat(), "duration_s": round(span, 1),
        "frames": len(lights), "partial_frames_measured": len(part), **known},
        basis=basis)


# ============================================================================ report and files
def report(tool: str, stage: str, kind: str, title: str, findings: list[dict], groups: list[dict],
           session: dict, basis: str = "") -> dict:
    notable = [f for f in findings if f["kind"] != "dithered"]
    if notable:
        summary = f"{len(notable)} thing{'s' if len(notable) > 1 else ''} worth knowing, in time order."
    else:
        summary = {"night": "A steady night: nothing in the frames' numbers points to cloud, trailing, soft "
                            "stars or drift.",
                   "capture": "A steady capture: no cloud, lost frames, seeing change or drift worth noting.",
                   "eclipse": "Nothing in the frames' numbers points to cloud or gaps."}.get(kind, "Nothing found.")
    return clean({"format": FORMAT, "tool": tool, "stage": stage, "kind": kind, "title": title, "session": session,
                  "groups": groups, "findings": findings, "summary": summary, "basis": basis})


def markdown(rep: dict) -> str:
    """session_health.md: the report to read."""
    s = rep.get("session") or {}
    lines = [f"# Session health: {rep.get('title') or rep.get('kind')}", ""]
    line = _session_line(rep["kind"], s)
    if line is not None:
        lines.append(line)
    lines += ["", rep["summary"], ""]
    if rep["findings"]:
        lines += _timeline(rep["findings"], rep.get("groups") or [])
    if rep.get("groups"):
        lines += _groups_table(rep["groups"])
    if rep.get("height_note"):
        lines += [rep["height_note"], ""]
    if rep.get("focus"):
        lines += _focus.markdown(rep["focus"], _focus.FILE_CHART if rep.get("focus_chart") else None)
    lines += [f"From {rep.get('basis')}." if rep.get("basis") else "",
              "Rule-based (astrocore.health); it only reports: no result changes. The same findings are in "
              f"{FILE_JSON}.", ""]
    return "\n".join(lines)


def _session_line(kind: str, s: dict) -> str | None:
    """The report's line about the session: the night, the capture or the eclipse; None for other kinds."""
    if kind == "night" and s.get("start"):
        return (f"**Night:** {str(s['start'])[:16].replace('T', ' ')} to {str(s.get('end') or '')[11:16]} "
                f"({duration(s.get('duration_s') or 0)}), {s.get('lights', 0) + s.get('rejected', 0)} lights, "
                f"{s.get('rejected', 0)} rejected.")
    if kind == "capture":
        return (f"**Capture:** {s.get('frames', 0)} frames over {duration(s.get('duration_s') or 0)}, the target "
                f"found in {s.get('found', 0)}.")
    if kind == "eclipse" and s.get("start"):
        return (f"**Session:** {str(s['start'])[:16].replace('T', ' ')} to {str(s.get('end') or '')[11:16]} "
                f"({duration(s.get('duration_s') or 0)}), {s.get('frames', 0)} lights. {_clock_note(s)}")
    return None


def _clock_note(s: dict) -> str:
    """Whose clock an eclipse report's times are on: local time, corrected for the camera's, or the camera's own."""
    ahead = s.get("camera_clock_ahead_s")
    if ahead is None:
        return "Times are the camera's own."
    sec = int(round(abs(ahead)))
    if sec < 2:
        return "Times are local; the camera's clock was right."
    off = " ".join(p for p in (f"{sec // 3600} h" if sec >= 3600 else "", f"{sec % 3600 // 60} min" if sec >= 60 else "",
                               f"{sec % 60} s" if sec % 60 else "") if p)
    return f"Times are local, corrected for the camera's clock, which was {off} {'fast' if ahead > 0 else 'slow'}."


def _timeline(findings: list[dict], groups: list[dict]) -> list[str]:
    """The Timeline section: each finding with when it happened, and its group when there are several."""
    lines = ["## Timeline", ""]
    for f in findings:
        when = f.get("start", "")
        if f.get("end") and f.get("end") != when:
            when += f"–{f['end']}"
        grp = f" ({f['group']})" if f.get("group") and len(groups) > 1 else ""
        lines.append(f"- **{when}**{grp} {f['message']}" if when else f"- {f['message']}{grp}")
    lines.append("")
    return lines


def _groups_table(groups: list[dict]) -> list[str]:
    """The table of each group's clear-sky level."""
    lines = ["## The clear-sky level of each group", "",
             "| group | frames | rejected | from | to | stars | star size (px) | elongation | sky |",
             "|---|---|---|---|---|---|---|---|---|"]
    for g in groups:
        c = g.get("clear") or {}
        lines.append(f"| {g['group']} | {g['frames']} | {g['rejected']} | {g['start']} | {g['end']} | "
                     f"{_clear_cell(c, 'stars', '.0f')} | {_clear_cell(c, 'fwhm_px', '.2f')} | "
                     f"{_clear_cell(c, 'elongation', '.2f')} | {_clear_cell(c, 'sky', '.4f')} |")
    lines.append("")
    return lines


def _clear_cell(c: dict, k: str, fmt: str) -> str:
    """One clear-sky value for the table, or a dash when there is none."""
    return format(c[k], fmt) if c.get(k) is not None else "–"


def write(out_dir: Path, rep: dict) -> dict:
    """Write session_health.json and .md into out_dir; returns their paths (the outputs)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    chart = None
    if rep.get("focus"):            # the focus and temperature chart (#233); a report without it still stands
        try:
            chart = _focus.chart(out_dir / _focus.FILE_CHART, rep["focus"], (rep.get("session") or {}).get("start"))
        except Exception:  # noqa: BLE001 - a chart must not stop the report
            chart = None
        rep["focus_chart"] = _focus.FILE_CHART if chart else None
    write_json(out_dir / FILE_JSON, rep)
    (out_dir / FILE_MD).write_text(markdown(rep), encoding="utf-8")
    out = {"session_health": str(out_dir / FILE_MD), "session_health_json": str(out_dir / FILE_JSON)}
    if chart:
        out["session_health_focus_chart"] = chart
    return out


def log(rep: dict, reporter, prefix: str = "") -> None:
    """One info line for the log, with each finding (the readable output and AstroProc's log)."""
    if reporter is None:
        return
    f = rep.get("findings") or []
    reporter.info(f"{prefix}session health: {rep['summary']}" + (f" ({FILE_MD})" if f else ""))
    multi = len(rep.get("groups") or []) > 1
    for x in f:
        when = x.get("start", "")
        if x.get("end") and x["end"] != when:
            when += f"-{x['end']}"
        reporter.info(f"  {when + ' ' if when else ''}{x.get('log') or x['message']}{_group_tag(x, multi)}")
    for tr in rep.get("focus") or []:
        reporter.info(f"  focus: {tr['advice']}{_group_tag(tr, multi)}")


def _group_tag(item: dict, multi: bool) -> str:
    """The light group's name after a log line, when the night has more than one group."""
    return f" [{item['group']}]" if item.get("group") and multi else ""


def night(out: Path, tool: str, stage: str, reporter=None, title: str = "", settings: dict | None = None,
          track: targetheight.Track | None = None) -> dict:
    """Build, write and log a night's report (deepskyproc, cometproc). track: as in night_report. Never fails a run: on an
    error it logs a note and returns {}."""
    try:
        rep = night_report(out, tool, stage, title, settings, track)
        if not rep["session"].get("lights") and not rep["session"].get("rejected"):
            return {}
        paths = write(out, rep)
        log(rep, reporter, f"{title}: " if title else "")
        return {**rep, "outputs": paths}
    except Exception as e:  # noqa: BLE001 - a report must not stop processing
        if reporter is not None:
            reporter.info(f"session health not written ({type(e).__name__}: {e})")
        return {}
