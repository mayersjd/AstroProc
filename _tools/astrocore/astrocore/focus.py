"""Focus and temperature trend (#233): star size against time and temperature through a night,
and how often to refocus.

A telescope's focus moves as it cools: the tube shrinks and the stars grow. The inventory measures
every frame's star size (FWHM) and, from the raw's metadata, the temperature the camera records
(a Canon's maker notes keep the camera's own temperature; a FITS header may keep the air's, the
focuser's or the sensor's: astrocore.frames, astrocore.readers). This module fits star size
against time and against that temperature for one light group, and turns the slope into advice:

  "the stars grew 0.42 px an hour (0.31 px per °C as it cooled): refocus about every 40 minutes,
   or each time the temperature drops 1.5 °C"
  "star size held within 6 % all night: one focus was enough"

The allowance is TOLERANCE of the group's sharp size (its 25th percentile): the time (or the
temperature change) the fitted line takes to grow by that much is the refocus interval. Frames
far softer than the rest (cloud, wind, a bump: above OUTLIER x the median) are left out of the
fits, and so are frames taken through cloud or haze (rows with "cloud", from astrocore.health) and a
temperature that barely moved. When the star size jumped once (a bump, a re-framing, a changed focus),
one level before and another after explains the sizes far better than a line alone: the jump is taken
out before the lines are fitted, so it isn't mistaken for a drift, and the advice names it.

A handful of scattered star sizes always fits some jump and some slope, so both must be clearer than chance
would make them, and the fewer the frames the clearer (STEP_F, TREND_Z).

`chart` draws the frames, the fitted line and the temperature on a second axis (Pillow), one panel per light
group; astrocore.health puts the result in session_health.json and .md and the chart beside them.
"""
from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

import numpy as np

FILE_CHART = "session_health_focus.png"

MIN_FRAMES = 8              # a group with fewer measured frames gets no trend
MIN_SPAN_S = 1800           # ... nor one shot over less than half an hour
OUTLIER = 1.5               # star size above this x the median: left out of the fits
SHARP_PCT = 25              # the group's sharp size: this percentile of its star sizes
TOLERANCE = 0.10            # refocus once the stars would grow this share of the sharp size
TREND_R = 0.5               # a fit counts with at least this correlation ...
TREND_Z = 2.6               # ... that is also this many standard errors from none (Fisher's z: 1 in 200 by chance)
MIN_TEMP_RANGE = 1.0        # °C the temperature must move for a fit against it
MIN_EVERY_MIN = 10          # the shortest interval suggested (a steeper drift: refocus often, or fix it)
STEP_FIT = 0.6              # a jump counts when it leaves at most this share of the line's squared error ...
STEP_F = 40.0               # ... and takes off this many times the error that is left per frame: the best of all the
#                             places for a jump passes 20 to 30 by chance in short groups, more when seeing drifts
STEP_SIDE = 3               # ... with at least this many frames on each side
MAX_PANELS = 4              # groups drawn in the chart (the largest)


def _fit(x: np.ndarray, y: np.ndarray) -> tuple[float, float, float]:
    """(slope, intercept, correlation) of a straight line of y on x; zeros when it can't be fitted."""
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 3 or np.ptp(x[ok]) <= 0 or np.std(y[ok]) <= 0:
        return 0.0, float(np.nanmedian(y)) if np.isfinite(y).any() else 0.0, 0.0
    b, a = np.polyfit(x[ok], y[ok], 1)
    return float(b), float(a), float(np.corrcoef(x[ok], y[ok])[0, 1])


def _trend(r: float, n: int) -> bool:
    """Whether a correlation r over n frames is a trend: strong enough, and too strong to be chance."""
    r = min(abs(r), 1 - 1e-12)
    return r >= TREND_R and n > 3 and math.atanh(r) * math.sqrt(n - 3) >= TREND_Z


def _sse(x: np.ndarray, y: np.ndarray) -> float:
    """The squared error left by a straight line of y on x."""
    dx, dy = x - x.mean(), y - y.mean()
    sxx = float(dx @ dx)
    return float(dy @ dy) - (float(dx @ dy) ** 2 / sxx if sxx > 0 else 0.0)


def step(t: np.ndarray, fw: np.ndarray, use: np.ndarray, least: float) -> dict | None:
    """The one jump in star size that explains the frames in `use` better than a line does, or None: {"i" (the
    first frame after it), "t", "from_px", "to_px", "jump", "r" (the correlation of size with time within the two
    parts)}. The size may drift at one rate before and after the jump. least: the smallest jump (px) that counts."""
    idx = np.flatnonzero(use)
    x, y = t[idx] - t[idx].mean(), fw[idx]
    if len(idx) < 2 * STEP_SIDE + 1:
        return None
    best = None
    for k in range(STEP_SIDE, len(idx) - STEP_SIDE + 1):
        a, b = slice(None, k), slice(k, None)
        dx = np.concatenate([x[a] - x[a].mean(), x[b] - x[b].mean()])
        dy = np.concatenate([y[a] - y[a].mean(), y[b] - y[b].mean()])
        sxx = float(dx @ dx)
        rate = float(dx @ dy) / sxx if sxx > 0 else 0.0
        err = float(dy @ dy) - rate * float(dx @ dy)
        if best is None or err < best[0]:
            jump = float((y[b].mean() - y[a].mean()) - rate * (x[b].mean() - x[a].mean()))
            syy = float(dy @ dy)
            best = (err, k, jump, rate * math.sqrt(sxx / syy) if syy > 0 else 0.0)
    err, k, jump, within = best
    line = _sse(x, y)
    if abs(jump) < least or err > STEP_FIT * line or (line - err) * (len(idx) - 3) < STEP_F * err:
        return None
    return {"i": int(idx[k]), "t": round(float(t[idx[k]]), 1), "jump": jump, "r": within,
            "from_px": round(float(np.median(y[:k])), 3), "to_px": round(float(np.median(y[k:])), 3)}


def _round_min(m: float) -> int:
    """A refocus interval in whole minutes: to 5 minutes, to 15 past an hour."""
    step = 15 if m >= 60 else 5
    return int(max(MIN_EVERY_MIN, step * round(m / step)))


def _span(seconds: float) -> str:
    m = seconds / 60
    return f"{m:.0f} minutes" if m < 90 else f"{m / 60:.1f} hours"


def _usable(t: np.ndarray, fw: np.ndarray, clear: np.ndarray) -> tuple[np.ndarray, float, np.ndarray] | None:
    """The measured frames, their median star size and the frames kept for the fits; None when too few."""
    meas = np.isfinite(t) & np.isfinite(fw) & (fw > 0)
    if meas.sum() < MIN_FRAMES or np.ptp(t[meas]) < MIN_SPAN_S:
        return None
    med = float(np.median(fw[meas]))
    use = meas & (fw <= OUTLIER * med) & clear
    if use.sum() < MIN_FRAMES:
        return None
    return meas, med, use


def _temperature_fit(res: dict, has_t: np.ndarray, temp: np.ndarray, hours: np.ndarray, fw: np.ndarray,
                     allow: float) -> float | None:
    """Fill the trend against temperature into res; the degrees between refocuses, or None."""
    every_c = None
    if has_t.sum() >= MIN_FRAMES and np.ptp(temp[has_t]) >= MIN_TEMP_RANGE:
        b_c, a_c, r_c = _fit(temp[has_t], fw[has_t])
        rate, _, _ = _fit(hours[has_t], temp[has_t])
        res.update(temp_start=round(float(np.median(temp[has_t][:max(3, has_t.sum() // 8)])), 1),
                   temp_end=round(float(np.median(temp[has_t][-max(3, has_t.sum() // 8):])), 1),
                   temp_min=round(float(np.min(temp[has_t])), 1), temp_max=round(float(np.max(temp[has_t])), 1),
                   c_per_hour=round(rate, 3), px_per_c=round(b_c, 4), r_temp=round(r_c, 3),
                   fit_temp=[round(a_c, 4), round(b_c, 4)])
        if _trend(r_c, int(has_t.sum())) and abs(b_c) > 0:
            every_c = allow / abs(b_c)
    elif has_t.sum() >= MIN_FRAMES:
        res.update(temp_min=round(float(np.min(temp[has_t])), 1), temp_max=round(float(np.max(temp[has_t])), 1))
    res["temperature"] = bool(has_t.sum() >= MIN_FRAMES)
    return every_c


def _refocus_advice(res: dict, b_t: float, every_c: float | None, growth: float, sharp: float,
                    span_s: float) -> None:
    """The advice when the stars grew fast enough to need refocusing during the night."""
    if every_c is not None:
        res["refocus_every_c"] = round(max(0.5, every_c), 1) if every_c < 10 else round(every_c)
    how = f"refocus about every {res['refocus_every_min']} minutes"
    if "refocus_every_c" in res:
        how += f", or each time the temperature changes {res['refocus_every_c']:g} °C"
    cool = ""
    if every_c is not None:
        cool = (f" ({abs(res['px_per_c']):.2f} px per °C as it "
                f"{'cooled' if res['temp_end'] < res['temp_start'] else 'warmed'})")
    res["advice"] = (f"the stars grew {b_t:.2f} px an hour{cool}, {growth / sharp:.0%} over {_span(span_s)}: "
                     f"{how} to keep them within {TOLERANCE:.0%} of their sharpest ({sharp:.1f} px)")
    res["steady"] = False


def _steady_advice(res: dict, grew: bool, growth: float, sharp: float, span_s: float, fw_used: np.ndarray) -> None:
    """The advice when one focus lasted the night. grew: whether the stars grew at all, too slowly to matter."""
    spread = (float(np.percentile(fw_used, 90)) - sharp) / sharp
    if grew:
        res["advice"] = (f"the stars grew slowly, {growth / sharp:.0%} over {_span(span_s)}: one focus at the "
                         "start lasted the night")
    else:
        res["advice"] = (f"no steady growth in star size over {_span(span_s)} (it varied {spread:.0%}, the "
                         "seeing more than the focus): one focus was enough")
    res["steady"] = True


def _step_note(res: dict, st: dict) -> None:
    """The jump in the advice: on its own when nothing drifted, else after the drift."""
    grew = "grew" if st["jump"] > 0 else "shrank"
    what = (f"the stars {grew} at once from {st['from_px']:.1f} to {st['to_px']:.1f} px, {_span(st['t'])} into the "
            "session")
    if res["steady"]:
        res["advice"] = (f"{what}, and held their size before and after: not a slow drift but one change, such as a "
                         "bump, a re-framing or a touched focuser" + ("; check the focus after each of those"
                                                                     if st["jump"] > 0 else ""))
    else:
        res["advice"] += f"; besides that, {what}"


def _temperature_note(res: dict) -> None:
    """Say when the trend could not be set against temperature."""
    if not res["temperature"]:
        res["advice"] += "; the files record no temperature, so the trend is against time only"
    elif "px_per_c" not in res:
        res["advice"] += "; the temperature barely moved"


def analyse(rows: list[dict], group: str = "") -> dict | None:
    """The trend of one light group. rows: {"t" (s from the session's start), "fwhm" (px), "temp" (°C,
    NaN when the file records none), "cls", "cloud" (true: taken through cloud or haze)}, in time order. None when there are too few frames."""
    t = np.array([float(r.get("t", float("nan"))) for r in rows], float)
    fw = np.array([float(r.get("fwhm", float("nan"))) for r in rows], float)
    temp = np.array([float(r.get("temp", float("nan"))) for r in rows], float)
    kept = _usable(t, fw, np.array([not r.get("cloud") for r in rows], bool))
    if kept is None:
        return None
    meas, med, use = kept
    sharp = float(np.percentile(fw[use], SHARP_PCT))
    allow = TOLERANCE * sharp
    hours = t / 3600.0
    raw, jump = fw, step(t, fw, use, allow)
    if jump:                                             # the drift is what is left without the jump
        fw = fw - np.where(np.arange(len(fw)) >= jump["i"], jump["jump"], 0.0)
    b_t, a_t, r_t = _fit(hours[use], fw[use])
    span_s = float(np.ptp(t[use]))
    res: dict = {"group": group, "frames": int(use.sum()), "left_out": int(meas.sum() - use.sum()),
                 "span_s": round(span_s, 1), "sharp_px": round(sharp, 3), "median_px": round(med, 3),
                 "px_per_hour": round(b_t, 4), "r_time": round(r_t, 3), "fit_time": [round(a_t, 4), round(b_t, 4)]}

    # against temperature, when the files record one and it moved
    every_c = _temperature_fit(res, use & np.isfinite(temp), temp, hours, fw, allow)

    # how often to refocus
    growth = b_t * span_s / 3600.0                       # px over the night, from the fit
    n = int(use.sum())
    grew = b_t > 0 and _trend(r_t, n) and (not jump or _trend(jump["r"], n - 1))   # after a jump: within its parts too
    every_min = 60.0 * allow / b_t if grew else None
    if every_min is not None and every_min * 60 < span_s:
        res["refocus_every_min"] = _round_min(every_min)
        _refocus_advice(res, b_t, every_c, growth, sharp, span_s)
    else:
        _steady_advice(res, grew, growth, sharp, span_s, fw[use])
    if jump:
        res["step"] = {k: jump[k] for k in ("t", "from_px", "to_px")} | {"jump_px": round(jump["jump"], 3)}
        _step_note(res, jump)
    _temperature_note(res)
    res["points"] = [[round(float(t[i]), 1), round(float(raw[i]), 3),
                      round(float(temp[i]), 1) if math.isfinite(temp[i]) else None, bool(use[i])]
                     for i in range(len(rows)) if meas[i]]
    return res


# ============================================================================ the chart
def _font(size: int):
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size=size)
    except TypeError:                                    # Pillow older than 10.1
        return ImageFont.load_default()


def _nice(lo: float, hi: float, n: int = 5) -> list[float]:
    """Round axis ticks between lo and hi."""
    span = max(hi - lo, 1e-9)
    raw = span / n
    mag = 10 ** math.floor(math.log10(raw))
    step = min((s * mag for s in (1, 2, 2.5, 5, 10)), key=lambda s: abs(span / s - n))
    first = math.ceil(lo / step) * step
    out, v = [], first
    while v <= hi + 1e-9:
        out.append(round(v, 6))
        v += step
    return out


def chart(path: Path, trends: list[dict], start: str | None = None) -> str | None:
    """session_health_focus.png: one panel per group (the largest MAX_PANELS): each frame's star size (dots;
    left out: hollow), the fitted line, the sharp size + TOLERANCE (dashed), the temperature (orange line,
    right axis). start: the session's first frame (ISO) for clock times, else hours in. Returns the path."""
    from PIL import Image, ImageDraw
    trends = [x for x in trends if x and x.get("points")][:MAX_PANELS]
    if not trends:
        return None
    t0 = None
    if start:
        try:
            t0 = dt.datetime.fromisoformat(str(start))
        except ValueError:
            t0 = None
    img = Image.new("RGB", (_CHART_W, _CHART_PH * len(trends)), (14, 16, 24))
    d = ImageDraw.Draw(img)
    fonts = (_font(14), _font(12))
    for k, tr in enumerate(trends):
        _focus_panel(d, k * _CHART_PH, tr, t0, fonts)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return str(path)


_CHART_W, _CHART_PH, _CHART_L, _CHART_R, _CHART_T, _CHART_B = 1000, 300, 64, 64, 34, 36   # size, panel, margins
_GREY, _WHITE, _DIM, _BLUE, _ORANGE = (70, 72, 84), (225, 225, 230), (120, 122, 135), (120, 190, 255), (255, 165, 70)


def _focus_panel(d, y0: int, tr: dict, t0, fonts) -> None:
    """One group's panel, its top at y0: star sizes, the fitted line, the allowance and the temperature."""
    W, PH, L, R, T, B = _CHART_W, _CHART_PH, _CHART_L, _CHART_R, _CHART_T, _CHART_B
    f, fs = fonts
    pts = tr["points"]
    ts = np.array([p[0] for p in pts], float)
    fw = np.array([p[1] for p in pts], float)
    tc = np.array([p[2] if p[2] is not None else np.nan for p in pts], float)
    used = np.array([p[3] for p in pts], bool)
    ta, tb = float(ts.min()), float(ts.max())
    tb = tb if tb > ta else ta + 1
    flo = min(float(fw[used].min()), tr["sharp_px"]) * 0.9
    fhi = max(float(fw[used].max()), tr["sharp_px"] * (1 + TOLERANCE)) * 1.08
    fhi = min(fhi, float(fw.max()) * 1.05) if fhi < float(fw.max()) else fhi

    def X(t):
        return L + (W - L - R) * (t - ta) / (tb - ta)

    def Y(v):
        return y0 + T + (PH - T - B) * (1 - (min(max(v, flo), fhi) - flo) / (fhi - flo))
    title = f"{tr['group'] or 'lights'}: star size (blue, px)" + (", temperature (orange, °C)" if
                                                                    np.isfinite(tc).any() else "")
    d.text((L, y0 + 8), title, fill=_WHITE, font=f)
    for v in _nice(flo, fhi):
        d.line([L, Y(v), W - R, Y(v)], fill=_GREY)
        d.text((8, Y(v) - 7), f"{v:g}", fill=_BLUE, font=fs)
    _focus_time_ticks(d, X, ta, tb, t0, y0, fs)
    d.rectangle([L, y0 + T, W - R, y0 + PH - B], outline=_DIM)
    if np.isfinite(tc).any():
        _focus_temperature(d, X, ts, tc, y0, fs)
    _focus_marks(d, X, Y, tr["sharp_px"] * (1 + TOLERANCE), ts, fw, used)
    # the fitted line against time
    a_t, b_t = tr["fit_time"]
    jump = tr.get("step")
    parts = [(ta, tb, 0.0)] if not jump else [(ta, jump["t"], 0.0), (jump["t"], tb, jump["jump_px"])]
    for x0, x1, up in parts:
        d.line([X(x0), Y(a_t + up + b_t * x0 / 3600), X(x1), Y(a_t + up + b_t * x1 / 3600)], fill=_WHITE, width=2)
    note = (f"refocus about every {tr['refocus_every_min']} min" if tr.get("refocus_every_min")
            else f"one jump, {_span(jump['t'])} in" if jump else "one focus was enough")
    d.text((W - R - 8 - 7 * len(note), y0 + 8), note, fill=_WHITE, font=f)


def _focus_marks(d, X, Y, lim: float, ts, fw, used) -> None:
    """The allowance (sharp size + TOLERANCE) as a dashed line, and each frame's star size as a dot
    (hollow when left out)."""
    L, R, W = _CHART_L, _CHART_R, _CHART_W
    x = L
    while x < W - R:
        d.line([x, Y(lim), min(x + 8, W - R), Y(lim)], fill=_DIM)
        x += 14
    for a, b, u in zip(ts, fw, used, strict=True):
        cx, cy = X(a), Y(b)
        if u:
            d.ellipse([cx - 2.5, cy - 2.5, cx + 2.5, cy + 2.5], fill=_BLUE)
        else:
            d.ellipse([cx - 3, cy - 3, cx + 3, cy + 3], outline=_DIM)


def _focus_time_ticks(d, X, ta: float, tb: float, t0, y0: int, fs) -> None:
    """Time ticks along a panel's bottom: whole hours (clock times when the start is known)."""
    PH, B = _CHART_PH, _CHART_B
    hstep = 3600.0 if tb - ta > 2 * 3600 else 1800.0
    if t0 is not None:
        first = t0 + dt.timedelta(seconds=ta)
        nxt = first.replace(minute=0, second=0, microsecond=0)
        while (nxt - t0).total_seconds() < ta:
            nxt += dt.timedelta(seconds=hstep)
        tick = (nxt - t0).total_seconds()
    else:
        tick = math.ceil(ta / hstep) * hstep
    while tick <= tb:
        x = X(tick)
        d.line([x, y0 + PH - B, x, y0 + PH - B + 5], fill=_WHITE)
        lab = (t0 + dt.timedelta(seconds=tick)).strftime("%H:%M") if t0 is not None else f"{tick / 3600:g} h"
        d.text((x - 16, y0 + PH - B + 8), lab, fill=_WHITE, font=fs)
        tick += hstep


def _focus_temperature(d, X, ts, tc, y0: int, fs) -> None:
    """The temperature on a panel's right axis (orange)."""
    W, PH, R, T, B = _CHART_W, _CHART_PH, _CHART_R, _CHART_T, _CHART_B
    tlo, thi = float(np.nanmin(tc)), float(np.nanmax(tc))
    if thi - tlo < 2:
        mid = (thi + tlo) / 2
        tlo, thi = mid - 1, mid + 1

    def YT(v):
        return y0 + T + (PH - T - B) * (1 - (v - tlo) / (thi - tlo))
    for v in _nice(tlo, thi, 4):
        d.text((W - R + 6, YT(v) - 7), f"{v:g}°", fill=_ORANGE, font=fs)
    seg = [(X(a), YT(b)) for a, b in zip(ts, tc, strict=True) if math.isfinite(b)]
    if len(seg) > 1:
        d.line(seg, fill=_ORANGE, width=2)


def _trend_row(tr: dict) -> str:
    """One group's row of the focus and temperature table."""
    temp = (f"{tr['temp_start']:g} → {tr['temp_end']:g}" if "temp_start" in tr else
            f"{tr['temp_min']:g}–{tr['temp_max']:g}" if "temp_min" in tr else "–")
    every = []
    if tr.get("refocus_every_min"):
        every.append(f"{tr['refocus_every_min']} min")
    if tr.get("refocus_every_c"):
        every.append(f"{tr['refocus_every_c']:g} °C")
    return (f"| {tr['group']} | {tr['frames']} | {tr['sharp_px']:.2f} | {tr['px_per_hour']:+.2f} | {temp} | "
            f"{format(tr['px_per_c'], '+.2f') if 'px_per_c' in tr else '–'} | "
            f"{' or '.join(every) if every else 'after the jump' if tr.get('step') else 'not needed'} |")


def markdown(trends: list[dict], chart_name: str | None = FILE_CHART) -> list[str]:
    """The "Focus and temperature" section of session_health.md."""
    trends = [x for x in trends if x]
    if not trends:
        return []
    lines = ["## Focus and temperature", ""]
    if chart_name:
        lines += [f"![Star size and temperature through the night]({chart_name})", ""]
    many = len(trends) > 1
    for tr in trends:
        lines.append(f"- {('**' + tr['group'] + '** ') if many and tr.get('group') else ''}{tr['advice'][0].upper()}"
                     f"{tr['advice'][1:]}.")
    lines += ["", "| group | frames | sharp (px) | px per hour | temperature (°C) | px per °C | refocus |",
              "|---|---|---|---|---|---|---|"]
    lines += [_trend_row(tr) for tr in trends]
    lines += ["", f"Refocus intervals keep the fitted star size within {TOLERANCE:.0%} of the group's sharp size "
              f"(its {SHARP_PCT}th percentile); frames above {OUTLIER}x the median, or taken through cloud or haze, "
              "are left out of the fits. "
              "A camera's own temperature (a DSLR's) runs warmer than the air while it shoots, so it follows the "
              "night only loosely.", ""]
    return lines
