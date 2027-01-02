"""Mars across nights (#315): results of several nights put on the planet's longitude and combined.

Mars turns 15 degrees an hour, so one night's derotation (derotate.py) covers a few hours of its turn;
a face is seen again about 37 minutes later each night. `planetproc nights RUN RUN [...]` takes the
result folders of several nights (each a derotated result, or one stack's) and combines them where they
saw the same ground, with the disc's size, the tilt of the axis and the phase changing between nights:

1. read      each night's stack_linear.tif (background off), its disc (astrocore.scales.disc), its time,
             and the axis's direction in the picture that its derotation found (report.json's
             derotated.pole_deg; a night without one has it searched in step 4)
2. geometry  from the ephemeris (astrocore.planets): the central meridian (the longitude facing us),
             the tilt of the axis towards us and the Sun's direction (its latitude and how far round from
             the central meridian it is: the phase). Which side the Sun is on in the picture comes from the
             disc's own brightness (a mirrored picture swaps it)
3. lighting  each night's brightness as albedo times Minnaert's law, mu0^k mu^(k-1) (mu the cosine from
             the line of sight, mu0 from the Sun; k the night's limb darkening), so nights lit differently
             compare
4. place     on the target night (the biggest disc among those with an axis): each pixel of its disc as a
             latitude and longitude, looked up in each other night; the other night's axis and longitude
             nudged (a few degrees) where its details line up best with the target's
5. combine   the nights' albedo, each scaled to the target's on the ground both saw well, weighted by how
             squarely each saw and lit it (no weight near its limb or terminator); then lit as the target
             night was lit. Also a map of the planet: east longitude 0-360 across, latitude -90 to 90 up.
"""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

import cv2
import numpy as np

from . import _lucky  # noqa: F401  (astrocore found, or a clear error)
from . import combine_scales, derotate
from astrocore import disks, layout, planets
from astrocore import scales as S
from astrocore.lucky import sources

PLANETS = ("Mars",)          # a surface that stays put between nights (Jupiter's and Saturn's clouds don't)
GOOD = (0.15, 0.35)          # a pixel counts from 0 (seen or lit at a cosine of 0.15) to fully (0.35)
COARSE = 5.0            # the all-round search's detail: the disc's radius over this
POLE_STEP = 6.0              # the search for a night's axis: every POLE_STEP degrees, then finer
NUDGE = (3.0, 1.0)           # the nudge of a night's axis and longitude: +-NUDGE[0] deg in NUDGE[1] steps
K_DEFAULT = 0.8         # Minnaert's k for Mars when no night measured it
MIN_SHARED = 300             # pixels two nights must both see well to scale one to the other


# ------------------------------------------------------------------------------------ geometry
def view_to_body(shape, g: dict, pole_deg: float):
    """Each pixel of a disc (globe g, axis at pole_deg in the picture) as (inside, lam, lat, mu): lam
    the angle round the axis from the meridian facing us (rad, growing with the planet's turn, as in
    derotate.derotation_map), lat the latitude (rad), mu the cosine from the line of sight."""
    h, w = shape[:2]
    y, x = np.mgrid[0:h, 0:w].astype(np.float64)
    th = math.radians(pole_deg)
    n, e = (math.cos(th), math.sin(th)), (math.sin(th), -math.cos(th))
    dx, dyu = x - g["cx"], -(y - g["cy"])
    X = (dx * e[0] + dyu * e[1]) / g["R"]
    Y = (dx * n[0] + dyu * n[1]) / (g["R"] * g["q"])
    rho2 = X * X + Y * Y
    Z = np.sqrt(np.clip(1.0 - rho2, 0, 1))
    D = math.radians(g["tilt_deg"])
    xb, yb, zb = X, Y * math.cos(D) + Z * math.sin(D), -Y * math.sin(D) + Z * math.cos(D)
    return rho2 < 1.0, np.arctan2(xb, zb), np.arcsin(np.clip(yb, -1, 1)), Z


def body_to_view(g: dict, pole_deg: float, lam, lat):
    """Where a point (lam, lat: view_to_body's) is in a picture of globe g: (x, y, mu); mu <= 0 on the
    far side."""
    th = math.radians(pole_deg)
    n, e = (math.cos(th), math.sin(th)), (math.sin(th), -math.cos(th))
    D = math.radians(g["tilt_deg"])
    xb, yb, zb = np.cos(lat) * np.sin(lam), np.sin(lat), np.cos(lat) * np.cos(lam)
    X, Y, Z = xb, yb * math.cos(D) - zb * math.sin(D), yb * math.sin(D) + zb * math.cos(D)
    sx = g["cx"] + g["R"] * (X * e[0] + g["q"] * Y * n[0])
    sy = g["cy"] - g["R"] * (X * e[1] + g["q"] * Y * n[1])
    return sx.astype(np.float32), sy.astype(np.float32), Z


def sun_geometry(planet: str, t: dt.datetime) -> dict:
    """The Sun seen from the planet: its latitude (deg), how far round the axis it is from the meridian
    facing the Earth (deg, the sign as the planet turns, before the picture's mirroring is known) and the
    phase angle (deg)."""
    T = (planets.jd(t) - 2451545.0) / 36525.0
    hx, hy, hz = planets.helio(planet, T)
    co, so = math.cos(planets.OBLIQUITY), math.sin(planets.OBLIQUITY)
    sun = -np.array([hx, hy * co - hz * so, hy * so + hz * co])
    earth = -np.array(planets.geocentric(planet, t))
    sun, earth = sun / np.linalg.norm(sun), earth / np.linalg.norm(earth)
    ra, de = (math.radians(v) for v in planets.POLES[planet])
    n = np.array([math.cos(de) * math.cos(ra), math.cos(de) * math.sin(ra), math.sin(de)])
    a, b = earth - n * (n @ earth), sun - n * (n @ sun)
    off = math.degrees(math.atan2(float(n @ np.cross(a, b)), float(a @ b)))
    return {"lat_deg": math.degrees(math.asin(float(n @ sun))), "off_deg": off,
            "phase_deg": math.degrees(math.acos(float(np.clip(earth @ sun, -1, 1))))}


def _smooth(c):
    t = np.clip((c - GOOD[0]) / (GOOD[1] - GOOD[0]), 0, 1)
    return t * t * (3 - 2 * t)


def lighting(lam, lat, mu, sun: dict, sign: float, k: float):
    """(Minnaert's factor mu0^k mu^(k-1), how well lit and seen 0..1, mu0) at points (lam, lat) seen at mu
    (the factor kept above a floor, for dividing by)."""
    ls, lo = math.radians(sun["lat_deg"]), sign * math.radians(sun["off_deg"])
    mu0 = np.cos(lat) * math.cos(ls) * np.cos(lam - lo) + np.sin(lat) * math.sin(ls)
    f = np.clip(mu0, 1e-3, 1) ** k * np.clip(mu, 1e-3, 1) ** (k - 1)
    return f, _smooth(mu0) * _smooth(mu), mu0


# ------------------------------------------------------------------------------------ the nights
def _when(rep: dict) -> dt.datetime:
    t = (rep.get("derotated") or {}).get("time_utc")
    if t:
        return dt.datetime.strptime(t[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc)
    start = rep.get("start_utc")
    if not start:
        raise ValueError("its report.json has no time (start_utc)")
    t0 = dt.datetime.strptime(str(start)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc)
    return t0 + dt.timedelta(seconds=float(rep.get("duration_s") or 0) / 2.0)


def read_night(folder) -> dict:
    """A result folder: its stack (background off), disc, globe, time, central meridian, the Sun, and
    the axis and limb darkening its derotation found (None when it wasn't derotated)."""
    folder = Path(folder)
    try:
        rep = json.loads(layout.at(folder, "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"{folder}: no readable report.json ({e})") from None
    planet = rep.get("planet")
    if planet not in PLANETS:
        raise ValueError(f"{folder}: {planet or 'an unknown planet'}: nights combines Mars only (the other "
                         "planets' cloud features move between nights)")
    a = sources._imread(str(layout.at(folder, (rep.get("linear") or {}).get("stack") or "stack_linear.tif")))
    if a is None:
        raise ValueError(f"{folder}: no stack_linear.tif")
    a = np.asarray(a, np.float32)
    if a.dtype != np.float32 or a.max() > 1.5:
        a = a / (65535.0 if a.max() > 255 else 255.0)
    d = S.disc(a)
    if d is None:
        raise ValueError(f"{folder}: no disc found in the stack")
    # the outline's ellipse leans to the lit side when Mars shows a phase; the limb's arc doesn't
    limb = disks.fit_limb(_lum(a), r_range=(0.4 * d["major"], 0.6 * d["major"]))
    if limb.get("ok"):
        r = float(limb["r"])
        d = dict(d, cx=float(limb["cx"]), cy=float(limb["cy"]), major=2 * r, minor=2 * r, diameter=2 * r)
    when = _when(rep)
    der = rep.get("derotated") or {}
    return {"folder": folder, "name": folder.name, "planet": planet, "image": combine_scales._bg(a, d), "disc": d,
            "when": when, "globe": derotate.globe(d, planet, when.timestamp()),
            "cm": planets.central_meridian(planet, when, "longitude"), "sun": sun_geometry(planet, when),
            "pole": der.get("pole_deg"), "k": der.get("limb_darkening_k")}


def _lum(img):
    return img.mean(axis=2) if img.ndim == 3 else img


def sun_side(night: dict) -> float:
    """+1 or -1: the side the Sun is on in the night's picture, the one whose lighting matches its
    disc's brightness best (a mirrored picture swaps it). +1 when the phase is too small to tell."""
    if abs(night["sun"]["off_deg"]) < 5.0:
        return 1.0
    g, img = night["globe"], night["image"]
    inside, lam, lat, mu = view_to_body(img.shape, g, night["pole"])
    lum = cv2.GaussianBlur(_lum(img), (0, 0), max(1.0, g["R"] / 10))
    best = (-2.0, 1.0)
    for sign in (1.0, -1.0):
        f, _w, _mu0 = lighting(lam, lat, mu, night["sun"], sign, night["k"])
        m = inside & (mu > 0.2)
        c = float(np.corrcoef(f[m], lum[m])[0, 1]) if m.sum() > 50 else -1.0
        best = max(best, (c, sign))
    return best[1]


def albedo_on(tgt: dict, night: dict, pole: float, dcm: float = 0.0):
    """The night's albedo (brightness over its lighting) at each pixel of the target's disc, and how much
    it counts there (0..1): (albedo, weight)."""
    inside, lam, lat, _mu = tgt["_body"]
    lam_s = lam + math.radians(night["cm"] + dcm - tgt["cm"])
    sx, sy, mu_s = body_to_view(night["globe"], pole, lam_s, lat)
    val = derotate.remap(night["image"], np.eye(2, 3), sx, sy)
    f, w, _mu0 = lighting(lam_s, lat, mu_s, night["sun"], night["side"], night["k"])
    w = np.where(inside & (mu_s > 0), w, 0.0).astype(np.float32)
    ff = f[..., None] if val.ndim == 3 else f
    return (val / ff).astype(np.float32), w


def _detail(img, w, R, scale=20.0):
    """The fine detail of an albedo picture where it is well seen (w > 0.5): the picture less its own
    blur, the blur taken over the well-seen part only, so what lies beyond (the far side, the night)
    doesn't leak in."""
    m = (w > 0.5).astype(np.float32)
    lum = _lum(img) * m
    s = max(1.0, R / scale)
    low = cv2.GaussianBlur(lum, (0, 0), s) / np.maximum(cv2.GaussianBlur(m, (0, 0), s), 1e-3)
    return (lum - low) * m


def _match(tgt: dict, night: dict, pole: float, dcm: float, ref, scale=20.0) -> float:
    """How well the night's details line up with the target's (their correlation where both see well),
    at that axis and longitude nudge."""
    a, w = albedo_on(tgt, night, pole, dcm)
    both = (w > 0.5) & (tgt["_w"] > 0.5)
    if both.sum() < MIN_SHARED:
        return -1.0
    d = _detail(a, w, tgt["globe"]["R"], scale)[both]
    r = ref[both]
    return float(np.corrcoef(d, r)[0, 1])


def place(tgt: dict, night: dict) -> dict:
    """The night's axis (searched all round when its derotation didn't find one) and longitude, nudged
    to where its details line up best with the target's: {"pole", "dcm", "score", "pole_from"}."""
    ref = _detail(tgt["_albedo"], tgt["_w"], tgt["globe"]["R"])
    if night["pole"] is None:            # all round on coarse detail (a broad peak), then finer
        coarse = _detail(tgt["_albedo"], tgt["_w"], tgt["globe"]["R"], COARSE)
        start = max(((_match(tgt, night, p, 0.0, coarse, COARSE), p) for p in np.arange(0.0, 360.0, POLE_STEP)))[1]
        start = max(((_match(tgt, night, start + d, 0.0, ref), start + d)
                     for d in np.arange(-POLE_STEP, POLE_STEP + 1e-9, NUDGE[1])))[1]
        how = "searched: the night wasn't derotated"
    else:
        start, how = float(night["pole"]), "from its derotation"
    best = (-2.0, start, 0.0)
    span = np.arange(-NUDGE[0], NUDGE[0] + 1e-9, NUDGE[1])
    for dp in span:
        for dc in span:
            best = max(best, (_match(tgt, night, start + dp, dc, ref), start + dp, dc))
    return {"pole": best[1] % 360.0, "dcm": best[2], "score": round(best[0], 3), "pole_from": how}


def _prepare(nights: list[dict]) -> dict:
    """Each night's limb darkening and Sun side; the target (the biggest disc among nights with an
    axis) with its own albedo and body grid."""
    with_axis = [n for n in nights if n["pole"] is not None]
    if not with_axis:
        raise ValueError("none of the results was derotated, so no night's axis is known: run them with "
                         "derotation (two or more stacks a night, some minutes apart)")
    known = [float(n["k"]) for n in nights if n["k"]]
    for n in nights:          # a night not derotated takes the others' limb darkening (its phase spoils a fit)
        n["k"] = float(n["k"]) if n["k"] else (float(np.median(known)) if known else K_DEFAULT)
        n["side"] = sun_side(n) if n["pole"] is not None else 1.0
    tgt = max(with_axis, key=lambda n: n["disc"]["diameter"])
    tgt["_body"] = view_to_body(tgt["image"].shape, tgt["globe"], tgt["pole"])
    tgt["_albedo"], tgt["_w"] = albedo_on(tgt, tgt, tgt["pole"])
    return tgt


def _gain(tgt: dict, a, w) -> float | None:
    both = (w > 0.9) & (tgt["_w"] > 0.9)
    if both.sum() < MIN_SHARED:
        return None
    lt, ls = _lum(tgt["_albedo"])[both], _lum(a)[both]
    ok = ls > 1e-6
    return float(np.median(lt[ok] / ls[ok])) if ok.sum() >= MIN_SHARED else None


def combine(nights: list[dict], log=print) -> tuple[np.ndarray, dict, dict]:
    """The nights combined on the target night's picture, lit as it was: (picture, target, report)."""
    if len(nights) < 2:
        raise ValueError("nights needs results from two or more nights")
    tgt = _prepare(nights)
    acc = tgt["_albedo"] * _expand(tgt["_w"], tgt["_albedo"])
    wsum = tgt["_w"].copy()
    rep = {"target": tgt["name"], "nights": []}
    for n in nights:
        if n is tgt:
            line = {"pole_deg": round(float(tgt["pole"]), 1), "pole_from": "from its derotation", "gain": 1.0}
        else:
            pl = place(tgt, n)
            if n["pole"] is None:            # its axis now known: which side the Sun is on, then placed again
                n["pole"] = pl["pole"]
                n["side"] = sun_side(n)
                pl = dict(place(tgt, n), pole_from=pl["pole_from"])
            a, w = albedo_on(tgt, n, pl["pole"], pl["dcm"])
            g = _gain(tgt, a, w)
            if g is None:
                log(f"    {n['name']}: too little ground in common with {tgt['name']}: left out")
                rep["nights"].append(_line(n, {"used": False, "why": "too little ground in common"}))
                continue
            acc += a * g * _expand(w, a)
            wsum += w
            line = {"pole_deg": round(pl["pole"], 1), "pole_from": pl["pole_from"], "longitude_nudge_deg": pl["dcm"],
                    "match": pl["score"], "gain": round(g, 4), "share": round(float(w[tgt["_body"][0]].mean()), 3)}
        rep["nights"].append(_line(n, dict(line, used=True)))
        log(f"    {n['name']}: CM {n['cm']:.0f}, phase {n['sun']['phase_deg']:.0f} deg, axis {line['pole_deg']:.0f} "
            f"deg, {line['pole_from']}")
    albedo = acc / _expand(np.maximum(wsum, 1e-6), acc)
    inside, lam, lat, mu = tgt["_body"]
    f, _w, mu0 = lighting(lam, lat, mu, tgt["sun"], tgt["side"], tgt["k"])
    lit = albedo * _expand(np.where(mu0 > 0, f, 0.0), albedo)        # the night side stays dark
    keep = _expand(inside & (wsum > 1e-3), lit)
    picture = np.where(keep, lit, tgt["image"]).astype(np.float32)
    rep["coverage"] = round(float((wsum[inside] > 0.5).mean()), 3)
    tgt["_albedo_all"], tgt["_wsum"] = albedo, wsum
    return picture, tgt, rep


def _expand(w, like):
    return w[..., None] if like.ndim == 3 else w


def _line(n: dict, extra: dict) -> dict:
    return {"name": n["name"], "time_utc": n["when"].strftime("%Y-%m-%dT%H:%M:%SZ"), "central_meridian": round(n["cm"], 1),
            "disc_px": round(n["disc"]["diameter"], 1), "axis_tilt_deg": round(n["globe"]["tilt_deg"], 2),
            "phase_deg": round(n["sun"]["phase_deg"], 1), "limb_darkening_k": round(n["k"], 3), **extra}


def planet_map(nights: list[dict], tgt: dict, rep: dict) -> np.ndarray:
    """The used nights' albedo on a map: east longitude 0-360 across, latitude -90 (bottom) to 90 (top),
    at the target disc's scale. Unseen ground is 0."""
    width = int(round(math.pi * tgt["disc"]["diameter"]))
    height = width // 2
    lon_e = (np.arange(width) + 0.5) * 2 * math.pi / width
    lat = math.pi / 2 - (np.arange(height) + 0.5) * math.pi / height
    LON, LAT = np.meshgrid(lon_e, lat)
    lon_w = (2 * math.pi - LON) % (2 * math.pi)
    lines = {ln["name"]: ln for ln in rep["nights"]}
    acc, wsum = None, np.zeros((height, width), np.float32)
    for n in nights:
        ln = lines.get(n["name"]) or {}
        if not ln.get("used"):
            continue
        lam = math.radians(n["cm"] + ln.get("longitude_nudge_deg", 0.0)) - lon_w
        sx, sy, mu = body_to_view(n["globe"], ln["pole_deg"], lam, LAT)
        val = derotate.remap(n["image"], np.eye(2, 3), sx, sy)
        f, w, _mu0 = lighting(lam, LAT, mu, n["sun"], n["side"], n["k"])
        w = np.where(mu > 0, w, 0.0).astype(np.float32)
        a = val / _expand(f, val) * ln["gain"]
        acc = a * _expand(w, a) if acc is None else acc + a * _expand(w, a)
        wsum += w
    return (acc / _expand(np.maximum(wsum, 1e-6), acc) * _expand(wsum > 1e-3, acc)).astype(np.float32)


def run(folders: list, cfg: dict, out: Path, log=print) -> dict:
    """The command's work: the nights read, combined and written to `out` (the picture finished as any
    planetproc result, beside the map). Returns the result (report.json's content)."""
    from types import SimpleNamespace

    from . import __version__, pipeline
    from .events import TOOL
    from astrocore.lucky.imgutil import to_uint8
    nights = [read_night(f) for f in folders]
    picture, tgt, rep = combine(nights, log)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    result = {"tool": TOOL, "version": __version__, "command": "nights", "planet": tgt["planet"],
              "start_utc": tgt["when"].strftime("%Y-%m-%dT%H:%M:%SZ"), "duration_s": 0, "output": str(out),
              "warnings": [], "nights": rep,
              "central_meridian": {"at_utc": tgt["when"].strftime("%Y-%m-%dT%H:%M:%SZ"), "longitude": round(tgt["cm"], 1)}}
    left = [ln["name"] for ln in rep["nights"] if not ln.get("used")]
    if left:
        result["warnings"].append("left out (too little ground in common with the target night): " + ", ".join(left))
    pipeline.write_outputs(result, out, picture, None, 1.0, None, None, None, cfg, tgt["planet"], False,
                           SimpleNamespace(log=log))
    mp = planet_map(nights, tgt, rep)
    sources.imwrite(layout.to(out, "map_linear.tif"), mp)
    seen = mp[mp > 0]
    top = float(np.percentile(seen, 99.5)) if seen.size else 1.0
    sources.imwrite(layout.to(out, "map.png"), to_uint8(np.clip(mp / max(top, 1e-9), 0, 1)))
    result["map"] = {"picture": "map.png", "linear": "map_linear.tif", "longitude": "east, 0-360 left to right",
                     "latitude": "90 (top) to -90", "seen_share": round(float((mp > 0).mean()), 3)}
    layout.to(out, "report.json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    return result
