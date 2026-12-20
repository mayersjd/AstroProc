"""Charts for a plan: altitudes through the best night, and the target's surroundings with
the fields of your gear setups."""
from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

from .sky import BRIGHT_STARS, D2R


def _font(size):
    from PIL import ImageFont
    for name in ("DejaVuSans.ttf", "arial.ttf", "Arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def altitude_chart(path: Path, n: dict, ps: dict, tzi, title: str, tgt=None) -> str:
    """Altitude of the target and the Moon through the night; sky shaded by the Sun's height."""
    from PIL import Image, ImageDraw
    W, H, L, R, T, B = 1100, 520, 60, 20, 40, 50
    img = Image.new("RGB", (W, H), (10, 12, 20))
    d = ImageDraw.Draw(img)
    s = [x for x in n["samples"] if x["sun"] < 0] or n["samples"]
    ta, tb = s[0]["t"] - dt.timedelta(hours=1), s[-1]["t"] + dt.timedelta(hours=1)
    span = (tb - ta).total_seconds()

    def X(t):
        return L + (W - L - R) * (t - ta).total_seconds() / span

    def Y(a):
        return T + (H - T - B) * (1 - max(min(a, 90), 0) / 90)
    for x in n["samples"]:
        if ta <= x["t"] <= tb:
            c = _twilight_colour(x["sun"])
            d.rectangle([X(x["t"]), T, X(x["t"] + dt.timedelta(minutes=float(ps["step_min"]))), H - B], fill=c)
    f = _font(14)
    for a in range(0, 91, 15):
        d.line([L, Y(a), W - R, Y(a)], fill=(60, 60, 70))
        d.text((10, Y(a) - 8), f"{a}°", fill=(200, 200, 200), font=f)
    _hour_ticks(d, X, H - B, ta, tb, tzi, f)
    shown = [x for x in n["samples"] if ta <= x["t"] <= tb]
    has_horizon = any(x.get("horizon", 0) > 0 for x in shown)
    if has_horizon:         # the site's horizon in the target's direction: what it hides is greyed out (#211)
        edge = [(X(x["t"]), Y(x.get("horizon", 0))) for x in shown]
        d.polygon(edge + [(edge[-1][0], Y(0)), (edge[0][0], Y(0))], fill=(58, 54, 50))
        d.line(edge, fill=(140, 130, 115), width=2)
    d.line([L, Y(ps["min_altitude_deg"]), W - R, Y(ps["min_altitude_deg"])], fill=(150, 80, 80), width=1)
    _altitude_lines(d, n["samples"], ta, tb, X, Y)
    d.text((L, 10), _altitude_caption(n, ps, title, tgt, has_horizon), fill=(230, 230, 230), font=_font(16))
    img.save(path)
    return str(path)


def _twilight_colour(sun: float) -> tuple[int, int, int]:
    """The sky's shade for the Sun's height: night, astronomical, nautical and civil twilight, day."""
    return (10, 12, 20) if sun < -18 else (20, 26, 48) if sun < -12 else (36, 46, 80) if sun < -6 else \
        (70, 90, 130) if sun < 0 else (110, 130, 170)


def _hour_ticks(d, X, y0, ta, tb, tzi, f) -> None:
    """A tick and the local time at each whole hour between ta and tb."""
    t = ta.astimezone(tzi).replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)
    while t < tb:
        d.line([X(t), y0, X(t), y0 + 5], fill=(200, 200, 200))
        d.text((X(t) - 16, y0 + 8), t.strftime("%H:%M"), fill=(200, 200, 200), font=f)
        t += dt.timedelta(hours=1)


def _altitude_lines(d, samples: list[dict], ta, tb, X, Y) -> None:
    """The Moon's and the target's altitude: one line per stretch above the horizon."""
    for key, col, w_ in (("moon_alt", (170, 170, 170), 2), ("alt", (120, 255, 140), 3)):
        seg = []
        for x in samples + [None]:
            if x is not None and ta <= x["t"] <= tb and x[key] > 0:
                seg.append((X(x["t"]), Y(x[key])))
                continue
            if len(seg) > 1:
                d.line(seg, fill=col, width=w_)
            seg = []


def _altitude_caption(n: dict, ps: dict, title: str, tgt, has_horizon: bool) -> str:
    """The chart's title line, with what each colour shows."""
    what = "target" if tgt is None else {"comet": "comet", "asteroid": "asteroid", "planet": "planet",
                                         "moon": "Moon"}.get(tgt.kind, "object")
    return (f"{title}: night of {n['date']}  (green: {what}, grey: Moon {n['moon_illum'] * 100:.0f}% lit; "
            f"red: {ps['min_altitude_deg']:.0f}° limit" + ("; brown: your horizon" if has_horizon else "") + ")")


SETUP_COLOURS = [(255, 90, 90), (90, 200, 255), (255, 210, 90), (200, 130, 255), (120, 255, 200), (255, 150, 200)]


def _chart_radius(n: dict, ranking: list[dict], tgt) -> tuple[float, float]:
    """How far from the target the chart reaches (degrees), and the target's catalogue size (0: none)."""
    widest = max(math.hypot(*r["setup"].field_deg) for r in ranking)
    size_deg = (tgt.maj_arcmin / 60) if tgt is not None and math.isfinite(getattr(tgt, "maj_arcmin", float("nan"))) else 0
    rad = max(1.5 * widest, 1.5 * size_deg, 0.3,
              min(1.2 * max([x["sep_deg"] for x in n["neighbours"]] + [0]), 3 * widest))
    return rad, size_deg


def _projector(ra0: float, dec0: float, k: float, S: int):
    """The chart's projection about (ra0, dec0) in radians: (ra, dec) in degrees to a pixel, None behind."""
    def P(ra, dec):
        ra, dec = ra * D2R, dec * D2R
        c = math.sin(dec0) * math.sin(dec) + math.cos(dec0) * math.cos(dec) * math.cos(ra - ra0)
        if c <= 0:
            return None
        xi = math.cos(dec) * math.sin(ra - ra0) / c
        eta = (math.cos(dec0) * math.sin(dec) - math.sin(dec0) * math.cos(dec) * math.cos(ra - ra0)) / c
        return S / 2 - k * xi, S / 2 - k * eta                 # east left, north up
    return P


def _draw_sky(d, P, S: int, n: dict, ns: list[dict], moving: bool, fs) -> None:
    """Bright stars, planets and the Moon, and a moving target's path over the planned nights."""
    _draw_bright_stars(d, P, S, fs)
    _draw_bodies(d, P, n["neighbours"], fs)
    if moving:
        _draw_path(d, P, ns)


def _draw_bright_stars(d, P, S: int, fs) -> None:
    """The bright stars on the chart, sized by magnitude and named."""
    for name, sra, sdec, smag in BRIGHT_STARS:
        p = P(sra, sdec)
        if p and 0 <= p[0] < S and 0 <= p[1] < S:
            r = max(2.0, 7 - 2 * smag)
            d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=(235, 235, 255))
            d.text((p[0] + r + 3, p[1] - 7), name, fill=(200, 200, 230), font=fs)


def _draw_bodies(d, P, neighbours: list[dict], fs) -> None:
    """The planets and the Moon near the target, ringed and named."""
    for nb in neighbours:
        if nb["kind"] in ("planet", "moon"):
            p = P(nb["ra"], nb["dec"])
            if p:
                r = 9 if nb["kind"] == "moon" else 6
                d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], outline=(255, 200, 90), width=2)
                d.text((p[0] + r + 3, p[1] - 7), nb["name"], fill=(255, 200, 90), font=fs)


def _draw_path(d, P, ns: list[dict]) -> None:
    """A moving target's path over the planned nights, a dot a night."""
    path_pts = [P(x["ra"], x["dec"]) for x in ns]
    path_pts = [p for p in path_pts if p]
    if len(path_pts) > 1:
        d.line(path_pts, fill=(90, 200, 120), width=1)
        for p in path_pts:
            d.ellipse([p[0] - 2, p[1] - 2, p[0] + 2, p[1] + 2], fill=(90, 200, 120))


def _draw_outline(d, k: float, S: int, tgt, size_deg: float) -> None:
    """The deep-sky object's catalogue outline: an ellipse at its position angle."""
    a_ = k * math.tan(size_deg / 2 * D2R)
    b_ = k * math.tan((tgt.min_arcmin / 60 if math.isfinite(tgt.min_arcmin) else size_deg) / 2 * D2R)
    pa = (tgt.pa_deg if math.isfinite(tgt.pa_deg) else 0.0) * D2R
    pts = []
    for i in range(73):
        u = 2 * math.pi * i / 72
        x, y = a_ * math.cos(u), b_ * math.sin(u)            # along / across the major axis
        # major axis at PA east of north: north up, east left on the chart
        pts.append((S / 2 - (x * math.sin(pa) + y * math.cos(pa)), S / 2 - (x * math.cos(pa) - y * math.sin(pa))))
    d.line(pts, fill=(120, 255, 140), width=2)


def _draw_fields(d, k: float, S: int, ranking: list[dict]) -> None:
    """Every setup's field around the target, the best suited drawn last, on top, and thickest."""
    for i, rk in enumerate(reversed(ranking)):
        j = len(ranking) - 1 - i
        col = SETUP_COLOURS[j % len(SETUP_COLOURS)]
        fw, fh = rk["setup"].field_deg
        hw, hh = k * math.tan(fw / 2 * D2R), k * math.tan(fh / 2 * D2R)
        d.rectangle([S / 2 - hw, S / 2 - hh, S / 2 + hw, S / 2 + hh], outline=col, width=3 if j == 0 else 1)


def _draw_scale(d, k: float, S: int, rad: float, f) -> None:
    """A scale bar (1°, 15' or 6') and the north and east marks."""
    deg = 1.0 if rad > 1.2 else (0.25 if rad > 0.35 else 0.1)
    one = k * math.tan(deg * D2R)
    d.line([30, S - 30, 30 + one, S - 30], fill=(220, 220, 220), width=2)
    d.text((30, S - 52), f"{deg:g}°" if deg >= 1 else f"{deg * 60:.0f}'", fill=(220, 220, 220), font=f)
    d.text((S / 2 - 6, 8), "N", fill=(230, 230, 230), font=f)
    d.text((8, S / 2 - 8), "E", fill=(230, 230, 230), font=f)


def _draw_key(d, n: dict, ns: list[dict], ranking: list[dict], title: str, moving: bool, comet: bool,
              f, fs) -> None:
    """The title, the setups' fields and fit in their colours, and what green and blue mean."""
    d.text((30, 30), f"{title}, night of {n['date']}", fill=(230, 230, 230), font=f)
    y = 52
    for j, rk in enumerate(ranking[:6]):
        fw, fh = rk["setup"].field_deg
        d.text((30, y), f"{rk['setup'].name} ({fw:.2f} x {fh:.2f}°, fit {rk['score'] * 100:.0f}%)",
               fill=SETUP_COLOURS[j % len(SETUP_COLOURS)], font=fs)
        y += 16
    legend = "green: the target" + (" and its path over the plan" if moving and len(ns) > 1 else "")
    if comet:
        legend += "; blue: away from the Sun"
    d.text((30, y + 2), legend, fill=(180, 180, 190), font=fs)


def field_chart(path: Path, n: dict, ns: list[dict], ranking: list[dict], title: str, tgt=None) -> str:
    """The target's surroundings, north up and east left: bright stars, planets, the Moon, a moving
    target's path over the planned nights, a deep-sky object's catalogue outline, and every gear
    setup's field around the target (the best suited in red)."""
    from PIL import Image, ImageDraw
    S = 900
    img = Image.new("RGB", (S, S), (8, 10, 18))
    d = ImageDraw.Draw(img)
    rad, size_deg = _chart_radius(n, ranking, tgt)
    k = (S / 2 - 30) / math.tan(rad * D2R)
    P = _projector(n["ra"] * D2R, n["dec"] * D2R, k, S)
    f, fs = _font(15), _font(12)
    moving = tgt is None or tgt.moving
    comet = moving and (tgt is None or tgt.kind == "comet")       # a comet: its tail points away from the Sun
    _draw_sky(d, P, S, n, ns, moving, fs)
    if size_deg > 0:
        _draw_outline(d, k, S, tgt, size_deg)
    _draw_fields(d, k, S, ranking)
    d.ellipse([S / 2 - 4, S / 2 - 4, S / 2 + 4, S / 2 + 4], fill=(120, 255, 140))
    if comet and n.get("psang") is not None and math.isfinite(n["psang"]):
        a = n["psang"] * D2R                                     # the ion tail points away from the Sun
        L = 0.25 * S
        d.line([S / 2, S / 2, S / 2 - L * math.sin(a), S / 2 - L * math.cos(a)], fill=(120, 170, 255), width=2)
    _draw_scale(d, k, S, rad, f)
    _draw_key(d, n, ns, ranking, title, moving, comet, f, fs)
    img.save(path)
    return str(path)
