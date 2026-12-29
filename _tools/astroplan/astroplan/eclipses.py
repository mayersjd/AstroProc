"""Lunar and solar eclipses: when, what kind, and how they look from your site.

1. Candidates come from the Moon's position at each new and full Moon (the low-precision series in
   sky.py). The search keeps candidates less than 1.7 degrees from the ecliptic and works offline.
2. Each candidate is then worked out from JPL Horizons' Sun and Moon (minute steps; cached):
   * lunar: the Earth's umbra and penumbra (Chauvenet's 2% enlargement of the shadow radii), the Moon's
     path through them, the contact times P1 U1 U2 greatest U3 U4 P4, umbral and penumbral
     magnitudes, and the Moon's altitude at your site at each contact;
   * solar: seen from your site (topocentric), the first and last contact, the greatest eclipse
     with its magnitude (fraction of the Sun's diameter covered) and obscuration (of its area),
     totality or annularity if you are inside the path, and the Sun's altitude at each; and seen
     from the Earth's centre, whether the eclipse is partial everywhere or central (total or
     annular) somewhere.
Without the internet the candidates are listed as possible eclipses to check later.
"""
from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

from . import events as EV
from . import sky

AU_KM = 149597870.7
R_EARTH, R_SUN, R_MOON = 6378.137, 696000.0, 1737.4
LIMIT_DEG = 1.7                      # |Moon's ecliptic latitude| at syzygy beyond which nothing happens
EPS = math.radians(23.4393)


def ecliptic(ra: float, dec: float) -> tuple[float, float]:
    a, d = math.radians(ra), math.radians(dec)
    lam = math.degrees(math.atan2(math.sin(a) * math.cos(EPS) + math.tan(d) * math.sin(EPS), math.cos(a))) % 360
    beta = math.degrees(math.asin(math.sin(d) * math.cos(EPS) - math.cos(d) * math.sin(EPS) * math.sin(a)))
    return lam, beta


def candidates(start: dt.datetime, end: dt.datetime) -> list[dict]:
    """New and full Moons between start and end with the Moon near the ecliptic, in UT: Horizons is asked round them,
    and takes the times as UT (#1466)."""
    start, end = start.astimezone(dt.timezone.utc), end.astimezone(dt.timezone.utc)
    out = []
    t = start
    seen = set()
    while t < end:
        ph = EV.next_phases(t)
        for name in ("new", "full"):
            x = ph[name]
            if x > end or x < start or any(abs((x - y).total_seconds()) < 5 * 86400 for y in seen):
                continue
            seen.add(x)
            mr, md, _ = sky.moon_radec(x)
            beta = ecliptic(mr, md)[1]
            if abs(beta) < LIMIT_DEG:
                out.append({"kind": "solar" if name == "new" else "lunar", "syzygy": x, "beta": beta})
        t = min(ph["new"], ph["full"]) + dt.timedelta(days=2)
    return sorted(out, key=lambda c: c["syzygy"])


# --------------------------------------------------------------------------- geometry helpers

def _crossings(ts, f) -> list[tuple[dt.datetime, int]]:
    """Times where f changes sign (linear interpolation); +1 = going in (f falls through 0), -1 = out."""
    out = []
    for k in range(1, len(f)):
        a, b = f[k - 1], f[k]
        if (a > 0) != (b > 0) and math.isfinite(a) and math.isfinite(b):
            u = a / (a - b)
            t = ts[k - 1] + (ts[k] - ts[k - 1]) * u
            out.append((t, 1 if b < 0 else -1))
    return out


def _minimum(ts, f) -> tuple[int, dt.datetime, float]:
    k = min(range(len(f)), key=lambda i: f[i])
    if 0 < k < len(f) - 1:                          # parabola through the three samples
        a, b, c = f[k - 1], f[k], f[k + 1]
        den = a - 2 * b + c
        if den > 0:
            u = 0.5 * (a - c) / den
            step = ts[k + 1] - ts[k]
            return k, ts[k] + step * u, b - 0.25 * (a - c) * u
    return k, ts[k], f[k]


def _deg(x: float) -> float:
    return math.degrees(x)


def _overlap(r1: float, r2: float, d: float) -> float:
    """Area of overlap of two circles (radii r1, r2, centres d apart)."""
    if d >= r1 + r2:
        return 0.0
    if d <= abs(r1 - r2):
        return math.pi * min(r1, r2) ** 2
    a = r1 * r1 * math.acos((d * d + r1 * r1 - r2 * r2) / (2 * d * r1))
    b = r2 * r2 * math.acos((d * d + r2 * r2 - r1 * r1) / (2 * d * r2))
    c = 0.5 * math.sqrt(max(0.0, (-d + r1 + r2) * (d + r1 - r2) * (d - r1 + r2) * (d + r1 + r2)))
    return a + b - c


def _pair(sun_rows, moon_rows):
    n = min(len(sun_rows), len(moon_rows))
    return [(sun_rows[k], moon_rows[k]) for k in range(n)]


# --------------------------------------------------------------------------- lunar

def lunar(sun_rows: list[dict], moon_rows: list[dict], lat: float, lon: float) -> dict | None:
    """A lunar eclipse from geocentric Sun and Moon tables (Horizons rows), or None."""
    pairs = _pair(sun_rows, moon_rows)
    ts = [m["time"] for _, m in pairs]
    d, ru, rp, sm = _shadow_sizes(pairs)
    k, tmax, dmin = _minimum(ts, d)
    r_u, r_p, s_m = ru[k], rp[k], sm[k]
    pen = (r_p + s_m - dmin) / (2 * s_m)
    umb = (r_u + s_m - dmin) / (2 * s_m)
    if pen <= 0:
        return None
    typ = "total" if umb >= 1 else "partial" if umb > 0 else "penumbral"
    times = _lunar_contacts(ts, d, ru, rp, sm, tmax)
    local = _lunar_local(moon_rows, times, lat, lon)
    seen = [n for n in ("P1", "U1", "U2", "greatest", "U3", "U4", "P4") if n in local and local[n]["moon_alt"] > 0]
    return {"kind": "lunar", "type": typ, "greatest": tmax, "times": times, "umbral_mag": umb, "penumbral_mag": pen,
            "duration_min": _lunar_duration(times, typ),
            "local": local, "visible_contacts": seen, "visible": bool(seen),
            "path": [(ts[i], m["ra"], m["dec"], (s["ra"] + 180) % 360, -s["dec"], ru[i], rp[i], sm[i])
                     for i, (s, m) in enumerate(pairs) if i % 5 == 0]}


def _shadow_sizes(pairs) -> tuple[list[float], list[float], list[float], list[float]]:
    """Per row: the Moon's distance from the shadow's centre, the umbra's and penumbra's radii (with
    the usual 2 % for the atmosphere) and the Moon's radius, in degrees."""
    d, ru, rp, sm = [], [], [], []
    for s, m in pairs:
        ds, dm = s["delta"] * AU_KM, m["delta"] * AU_KM
        pi_m, pi_s = _deg(math.asin(R_EARTH / dm)), _deg(math.asin(R_EARTH / ds))
        s_s, s_m = _deg(math.asin(R_SUN / ds)), _deg(math.asin(R_MOON / dm))
        d.append(sky.separation(m["ra"], m["dec"], (s["ra"] + 180) % 360, -s["dec"]))
        ru.append(1.02 * (0.998340 * pi_m - s_s + pi_s))
        rp.append(1.02 * (0.998340 * pi_m + s_s + pi_s))
        sm.append(s_m)
    return d, ru, rp, sm


def _lunar_contacts(ts, d, ru, rp, sm, tmax) -> dict:
    """The contacts: the Moon entering and leaving the penumbra (P1, P4) and the umbra (U1, U4), and
    totality's start and end (U2, U3), with greatest eclipse."""
    times = {"greatest": tmax}
    for names, f in ((("P1", "P4"), [d[i] - (rp[i] + sm[i]) for i in range(len(d))]),
                     (("U1", "U4"), [d[i] - (ru[i] + sm[i]) for i in range(len(d))]),
                     (("U2", "U3"), [d[i] - (ru[i] - sm[i]) for i in range(len(d))])):
        cr = _crossings(ts, f)
        ins = [t for t, s in cr if s == 1]
        outs = [t for t, s in cr if s == -1]
        if ins:
            times[names[0]] = ins[0]
        if outs:
            times[names[1]] = outs[-1]
    return times


def _lunar_local(moon_rows: list[dict], times: dict, lat: float, lon: float) -> dict:
    """The Moon's altitude (with parallax and refraction) and azimuth, and the Sun's altitude, at
    each contact from the site."""
    local = {}
    for name, t in times.items():
        m = _interp(moon_rows, t)
        alt, az = sky.alt_az(m["ra"], m["dec"], lat, lon, t, refract=False)
        alt -= _deg(math.asin(R_EARTH / (m["delta"] * AU_KM))) * math.cos(math.radians(alt))   # parallax
        alt += sky.refraction(alt)
        local[name] = {"moon_alt": alt, "moon_az": az, "sun_alt": sky.sun_alt(t, lat, lon)}
    return local


def _lunar_duration(times: dict, typ: str) -> float | None:
    """How long the eclipse's main phase lasts (totality, the partial or the penumbral phase), in
    minutes, when both its contacts are known."""
    phases = {"total": ("U2", "U3"), "partial": ("U1", "U4"), "penumbral": ("P1", "P4")}[typ]
    return ((times[phases[1]] - times[phases[0]]).total_seconds() / 60
            if phases[0] in times and phases[1] in times else None)


def _interp(rows: list[dict], t: dt.datetime) -> dict:
    from astrocore import horizons
    return horizons.at(rows, t)


# --------------------------------------------------------------------------- solar

def _solar_sizes(pairs: list) -> tuple[list[float], list[float], list[float]]:
    """The Sun-Moon separation and the Sun's and Moon's radii (degrees) at each paired row."""
    d, ss, sm = [], [], []
    for s, m in pairs:
        d.append(sky.separation(m["ra"], m["dec"], s["ra"], s["dec"]))
        ss.append(_deg(math.asin(R_SUN / (s["delta"] * AU_KM))))
        sm.append(_deg(math.asin(R_MOON / (m["delta"] * AU_KM))))
    return d, ss, sm


def _solar_contacts(ts: list, d: list[float], ss: list[float], sm: list[float], tmax) -> dict:
    """The contact times C1 to C4 that the tables cross, with the greatest eclipse."""
    times = {"greatest": tmax}
    for names, f in ((("C1", "C4"), [d[i] - (ss[i] + sm[i]) for i in range(len(d))]),
                     (("C2", "C3"), [d[i] - abs(sm[i] - ss[i]) for i in range(len(d))])):
        cr = _crossings(ts, f)
        ins = [t for t, s_ in cr if s_ == 1]
        outs = [t for t, s_ in cr if s_ == -1]
        if ins:
            times[names[0]] = ins[0]
        if outs:
            times[names[1]] = outs[-1]
    return times


def _solar_local(sun_rows: list[dict], times: dict, lat: float, lon: float) -> tuple[dict, list[str]]:
    """The Sun's altitude and azimuth at each contact, and the contacts with the Sun up."""
    local = {}
    for name, t in times.items():
        s = _interp(sun_rows, t)
        alt, az = sky.alt_az(s["ra"], s["dec"], lat, lon, t)
        local[name] = {"sun_alt": alt, "sun_az": az}
    seen = [n for n in ("C1", "C2", "greatest", "C3", "C4") if n in local and local[n]["sun_alt"] > 0]
    return local, seen


def _solar_duration(times: dict) -> float | None:
    """Minutes from C2 to C3, or None when the eclipse is not central."""
    return (times["C3"] - times["C2"]).total_seconds() / 60 if "C2" in times and "C3" in times else None


def solar_local(sun_rows: list[dict], moon_rows: list[dict], lat: float, lon: float) -> dict | None:
    """The eclipse seen from the site, from topocentric Sun and Moon tables, or None."""
    pairs = _pair(sun_rows, moon_rows)
    ts = [m["time"] for _, m in pairs]
    d, ss, sm = _solar_sizes(pairs)
    k, tmax, dmin = _minimum(ts, d)
    s_s, s_m = ss[k], sm[k]
    if dmin >= s_s + s_m:
        return None
    mag = (s_s + s_m - dmin) / (2 * s_s)
    obsc = _overlap(s_s, s_m, max(dmin, 0.0)) / (math.pi * s_s ** 2)
    central = dmin < abs(s_m - s_s)
    typ = ("total" if s_m > s_s else "annular") if central else "partial"
    times = _solar_contacts(ts, d, ss, sm, tmax)
    local, seen = _solar_local(sun_rows, times, lat, lon)
    return {"type": typ, "greatest": tmax, "times": times, "magnitude": mag, "obscuration": obsc,
            "duration_min": _solar_duration(times),
            "local": local, "visible_contacts": seen, "visible": bool(seen),
            "path": [(ts[i], m["ra"], m["dec"], s["ra"], s["dec"], ss[i], sm[i])
                     for i, (s, m) in enumerate(pairs) if i % 3 == 0]}


def solar_global(sun_rows: list[dict], moon_rows: list[dict]) -> dict | None:
    """From the Earth's centre: is there an eclipse anywhere, and is it central (total/annular)?"""
    pairs = _pair(sun_rows, moon_rows)
    ts = [m["time"] for _, m in pairs]
    d = [sky.separation(m["ra"], m["dec"], s["ra"], s["dec"]) for s, m in pairs]
    k, tmax, dmin = _minimum(ts, d)
    s, m = pairs[k]
    ds, dm = s["delta"] * AU_KM, m["delta"] * AU_KM
    pi_m, pi_s = _deg(math.asin(R_EARTH / dm)), _deg(math.asin(R_EARTH / ds))
    s_s, s_m = _deg(math.asin(R_SUN / ds)), _deg(math.asin(R_MOON / dm))
    if dmin >= pi_m - pi_s + s_s + s_m:
        return None
    gamma = dmin / (pi_m - pi_s)                  # ~ the shadow axis' distance from the Earth's centre, in Earth radii
    if gamma < 0.997:
        # seen from under the Moon the Moon is ~1 Earth radius closer: compare its size there with the Sun's
        s_m_near = _deg(math.asin(R_MOON / (dm - R_EARTH * math.sqrt(max(0.0, 1 - gamma * gamma)))))
        typ = "total" if s_m_near > s_s and s_m > s_s * 0.995 else ("hybrid" if s_m_near > s_s else "annular")
    else:
        typ = "partial"
    return {"type": typ, "greatest": tmax, "gamma": gamma}


# --------------------------------------------------------------------------- all together

PAD_MIN = 10              # how much further on each side `prepare` asks for an eclipse


def find(start: dt.datetime, end: dt.datetime, site: dict, timeout_s: float = 30, cache_dir: Path | None = None,
         fetch=None, rep=None, pad_min: int = 0) -> list[dict]:
    """Eclipses between start and end, worked out for the site. `pad_min`: ask for this much more on each side, which a
    later search without a network then finds (`prepare`). Each: {"kind", "type", "greatest",
    "times", ..., "visible", "confirmed"}; unconfirmed candidates when Horizons can't be reached."""
    from astrocore import horizons

    from .prepare import no_network
    lat, lon = float(site["latitude"]), float(site["longitude"])
    out = []
    offline = False
    for c in candidates(start, end):
        half = dt.timedelta(hours=6, minutes=pad_min)
        t0, t1 = c["syzygy"] - half, c["syzygy"] + half
        step = 2 if c["kind"] == "lunar" else 1
        def q(cmd, topo):
            return horizons.query(cmd, t0, t1, site if topo else {}, step, timeout_s, cache_dir,  # noqa: B023 (used in this iteration)
                                  quantities="1,20", fetch=fetch, near_deg=0.0)  # noqa: B023
        sg, mg = q("10", False), q("301", False)
        if not (sg["ok"] and mg["ok"]):
            if rep and not offline:
                rep.warning(f"eclipses: {sg.get('error') or mg.get('error')}; possible eclipses are listed unconfirmed")
            offline, fetch = True, no_network          # no more waiting for it: kept answers still do for the rest
            out.append(_unconfirmed(c))
            continue
        e = _worked_out(c, sg["rows"], mg["rows"], q, lat, lon, float(site.get("elevation_m") or 0.0))
        if e:
            out.append(e)
    return out


def _real_edge(loc: dict, lat: float, lon: float, h: float) -> None:
    """Puts second and third contact, and how long totality or the ring lasts, right for the Moon's real edge
    (`loc` from solar_local, changed in place), where that is known. `moon_edge` says which edge they are for;
    `edge_note` that the two edges differ about there being any totality, or a whole ring."""
    from astrocore import sunmoon

    from . import edge as E
    loc["moon_edge"] = "smooth"
    if (loc["type"] == "partial" and loc["magnitude"] < E.NEAR) or not E.covered(loc["greatest"]):
        return
    lc = sunmoon.local_circumstances(loc["greatest"] - dt.timedelta(hours=6), lat, lon, h, hours=12.0)
    e = E.contacts(lc, lat, lon, h)
    if e.kind != "real":
        return
    if not e.safe_c2:
        if loc["type"] != "partial" or e.c2:
            loc["edge_note"] = ("on the limit of the path: mountains on the Moon's edge decide whether there is "
                                + ("a whole ring" if loc["type"] == "annular" else "any totality"))
        return
    loc["moon_edge"] = "real"
    loc["times"].update(C2=e.c2, C3=e.c3)
    loc["duration_min"] = e.seconds / 60


def _worked_out(c: dict, sun: list, moon: list, q, lat: float, lon: float, h: float = 0.0) -> dict | None:
    """A candidate eclipse worked out from the Sun's and Moon's geocentric positions (`q` fetches the
    site's own for a solar one); None when there is none."""
    if c["kind"] == "lunar":
        e = lunar(sun, moon, lat, lon)
        if not e:
            return None
        e["confirmed"] = True
        return e
    g = solar_global(sun, moon)
    if not g:
        return None
    st, mt = q("10", True), q("301", True)
    known = st["ok"] and mt["ok"]                    # without the site's own positions, what it sees isn't known
    loc = solar_local(st["rows"], mt["rows"], lat, lon) if known else None
    if loc:
        _real_edge(loc, lat, lon, h)
    return {"kind": "solar", "type": g["type"], "greatest": g["greatest"], "gamma": g["gamma"], "confirmed": True,
            "local": loc, "visible": bool(loc and loc["visible"]) if known else None}


def _unconfirmed(c: dict) -> dict:
    return {"kind": c["kind"], "type": "possible", "greatest": c["syzygy"], "confirmed": False, "visible": None,
            "beta": c["beta"]}


def describe(e: dict, tzi) -> str:
    """One or two lines for sky.txt / eclipses.txt."""
    day = e["greatest"].astimezone(tzi).strftime("%Y-%m-%d")
    if not e["confirmed"]:
        return f"{day}: possible {e['kind']} eclipse (the Moon {abs(e['beta']):.1f}° from the ecliptic; needs " \
               "internet to work out)"
    if e["kind"] == "lunar":
        return _describe_lunar(e, tzi, day)
    return _describe_solar(e, tzi)


def _describe_lunar(e: dict, tzi, day: str) -> str:
    """describe() for a worked-out lunar eclipse."""
    hm = sky.hm
    t, loc = e["times"], e["local"]
    what = {"total": "total", "partial": "partial", "penumbral": "penumbral"}[e["type"]]
    span = {"total": ("U2", "U3"), "partial": ("U1", "U4"), "penumbral": ("P1", "P4")}[e["type"]]
    s = (f"{day}: {what} lunar eclipse (umbral magnitude {e['umbral_mag']:.2f}); "
         f"{'totality' if e['type'] == 'total' else 'eclipse'} {hm(t.get(span[0]), tzi)}-{hm(t.get(span[1]), tzi)}, "
         f"greatest {hm(e['greatest'], tzi)}")
    g = loc["greatest"]
    if e["visible"]:
        s += (f"; Moon {g['moon_alt']:.0f} deg up towards {sky.compass(g['moon_az'])} at greatest"
              if g["moon_alt"] > 0 else "; the Moon is below your horizon at greatest")
        hidden = [n for n in ("P1", "U1", "U2", "U3", "U4", "P4") if n in loc and n not in e["visible_contacts"]]
        if hidden:
            s += f" (below the horizon at {', '.join(hidden)})"
    else:
        s += "; not visible from your site (the Moon is down)"
    return s


def _min_s(minutes: float) -> str:
    """A length of time in minutes and whole seconds, never longer than it is."""
    s = int(minutes * 60)
    return f"{s // 60} min {s % 60:02d} s"


def _describe_solar(e: dict, tzi) -> str:
    """describe() for a worked-out solar eclipse."""
    hm = sky.hm
    loc = e["local"]
    where = {"total": "total somewhere on Earth", "annular": "annular somewhere on Earth",
             "hybrid": "hybrid (total/annular) somewhere on Earth", "partial": "partial only"}[e["type"]]
    s = f"{e['greatest'].astimezone(tzi).strftime('%Y-%m-%d')}: solar eclipse, {where}; "
    if e.get("visible", False) is None:
        return s + "what your site sees of it needs internet to work out"
    if not loc:
        return s + "not seen from your site"
    if not loc["visible"]:
        return s + "from your site the Sun is below the horizon during it"
    t = loc["times"]
    s += (f"from your site {loc['type']}, magnitude {loc['magnitude']:.2f} ({loc['obscuration'] * 100:.0f}% of the Sun "
          f"covered) at {hm(loc['greatest'], tzi)}, Sun {loc['local']['greatest']['sun_alt']:.0f} deg up; "
          f"{hm(t.get('C1'), tzi)}-{hm(t.get('C4'), tzi)}")
    if loc.get("duration_min"):
        s += f"; {'totality' if loc['type'] == 'total' else 'annularity'} {_min_s(loc['duration_min'])}"
    if loc.get("edge_note"):
        s += f"; {loc['edge_note']}"
    s += ". Never look at the Sun without a proper solar filter."
    return s


def _from_shadow(path_: list[tuple], t) -> tuple[float, float]:
    """How far east and north of the shadow's middle the Moon is at a moment, in degrees. The shadow moves among the
    stars too, by about the Sun's 2.5' an hour, so its place at that moment counts, not at greatest eclipse."""
    at = [(p[0] - t).total_seconds() for p in path_]
    east = [((p[1] - p[3] + 180) % 360 - 180) * math.cos(math.radians((p[2] + p[4]) / 2)) for p in path_]
    i = min(max(sum(a < 0 for a in at), 1), len(at) - 1)
    f = -at[i - 1] / (at[i] - at[i - 1])
    north = [p[2] - p[4] for p in path_]
    return east[i - 1] + f * (east[i] - east[i - 1]), north[i - 1] + f * (north[i] - north[i - 1])


def chart(path: Path, e: dict, tzi) -> str | None:
    """A sketch of the eclipse: the Moon's path through the Earth's shadow (lunar) or across the Sun
    as seen from the site (solar), north up and east left, with the contact times."""
    if not e.get("confirmed"):
        return None
    from PIL import Image, ImageDraw
    from .charts import _font
    W, H = 900, 700
    img = Image.new("RGB", (W, H), (8, 10, 18))
    d = ImageDraw.Draw(img)
    f, fs = _font(16), _font(13)
    if e["kind"] == "lunar":
        path_ = e["path"]
        ru, rp, sm = min(path_, key=lambda r: abs((r[0] - e["greatest"]).total_seconds()))[5:]
        scale = (min(W, H) / 2 - 40) / (rp + 2.5 * sm)

        def P(off):
            return W / 2 - off[0] * scale, H / 2 - off[1] * scale
        cx, cy = W / 2, H / 2
        d.ellipse([cx - rp * scale, cy - rp * scale, cx + rp * scale, cy + rp * scale], fill=(40, 40, 55))
        d.ellipse([cx - ru * scale, cy - ru * scale, cx + ru * scale, cy + ru * scale], fill=(90, 30, 25))
        pts = [P(_from_shadow(path_, p[0])) for p in path_]
        d.line(pts, fill=(160, 160, 170), width=1)
        k = 0
        for name in ("P1", "U1", "U2", "greatest", "U3", "U4", "P4"):
            t = e["times"].get(name)
            if t is None:
                continue
            x, y = P(_from_shadow(path_, t))
            r = sm * scale
            seen = name in e["visible_contacts"]
            d.ellipse([x - r, y - r, x + r, y + r], outline=(230, 230, 230) if seen else (110, 110, 110), width=2)
            ly = y + r + 4 if k % 2 == 0 else y - r - 20          # labels below and above in turn
            d.text((x - 24, ly), f"{name} {sky.hm(t, tzi)}", fill=(230, 230, 230) if seen else (120, 120, 120), font=fs)
            k += 1
        title = f"{e['type'].capitalize()} lunar eclipse, {e['greatest'].astimezone(tzi):%Y-%m-%d}"
        note = "dark red: umbra, grey: penumbra; grey Moons: below your horizon"
    else:
        loc = e.get("local")
        if not loc:
            return None
        path_ = loc["path"]
        k = min(range(len(path_)), key=lambda i: abs((path_[i][0] - loc["greatest"]).total_seconds()))
        _, _, _, ra0, dec0, ss, sm = path_[k]
        scale = (min(W, H) / 2 - 40) / (3.2 * ss)

        def P(ra, dec):
            x = ((ra - ra0 + 180) % 360 - 180) * math.cos(math.radians(dec0))
            return W / 2 - x * scale, H / 2 - (dec - dec0) * scale
        cx, cy = W / 2, H / 2
        d.ellipse([cx - ss * scale, cy - ss * scale, cx + ss * scale, cy + ss * scale], fill=(250, 210, 90))
        for name in ("C1", "greatest", "C4"):
            t = loc["times"].get(name)
            if t is None:
                continue
            p = min(path_, key=lambda r: abs((r[0] - t).total_seconds()))
            # the Moon relative to the Sun at that moment, drawn around the Sun's position at greatest
            x0, y0 = P(p[3], p[4])
            x1, y1 = P(p[1], p[2])
            x, y = cx + (x1 - x0), cy + (y1 - y0)
            r = p[6] * scale
            if name == "greatest":
                d.ellipse([x - r, y - r, x + r, y + r], fill=(20, 22, 30), outline=(200, 200, 210))
            else:
                d.ellipse([x - r, y - r, x + r, y + r], outline=(150, 150, 160), width=1)
            d.text((x - 30, y + r + 4), f"{name} {sky.hm(t, tzi)}", fill=(230, 230, 230), font=fs)
        title = (f"Solar eclipse {e['greatest'].astimezone(tzi):%Y-%m-%d} from your site: {loc['type']}, "
                 f"{loc['obscuration'] * 100:.0f}% covered")
        note = "the Moon at first contact, greatest eclipse and last contact; use a solar filter"
    d.text((20, 14), title, fill=(235, 235, 235), font=f)
    d.text((20, H - 26), note + "; north up, east left", fill=(170, 170, 180), font=fs)
    img.save(path)
    return str(path)


def jsonable(e: dict, tzi) -> dict:
    def conv(v):
        if isinstance(v, dt.datetime):
            return v.astimezone(tzi).isoformat()
        if isinstance(v, dict):
            return {k: conv(x) for k, x in v.items() if k != "path"}
        if isinstance(v, list):
            return [conv(x) for x in v]
        return v
    return {k: conv(v) for k, v in e.items() if k != "path"}
