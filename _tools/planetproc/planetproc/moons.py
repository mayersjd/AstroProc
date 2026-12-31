"""Jupiter's moons and their shadows in a result (#1293): which moon is which, on an extra labelled picture, and what
they say of the picture's orientation and the capture's clock.

astrocore.jupitermoons says where each moon and each shadow should be at the capture's middle. That says nothing yet
about the picture: which way up it is, whether it is mirrored and whether the clock was right aren't known. So the
prediction is laid over what the picture shows, and only what is found there gets a label:

  - bright spots beside the disc (`spots`) are matched with the moons for each way the picture can lie. The disc's flattening
    gives the axis; which end is north, and mirrored or not, are what is tried (`match`);
  - a predicted shadow counts when the disc is dark there (`darkness`);
  - when nothing fits at the capture's time but two or more moons fit a whole number of hours away, the clock is wrong
    (a time zone or daylight saving), and the report says by how much instead of labelling.
"""
from __future__ import annotations

import datetime as dt
import math

import cv2
import numpy as np

from . import _lucky  # noqa: F401 - astrocore found and new enough, or a clear error
from . import ephem, gearcheck
from astrocore import jupitermoons as JM
from astrocore import dither
from astrocore.lucky.imgutil import to_lum

FILE = "moons_labelled.jpg"
SPOT_SIGMAS = 6.0          # a spot beside the disc stands this far above the sky's noise
MAX_SPOTS = 12
CLEAR = 1.12               # spots are looked for from this many disc radii out (the disc's own glow ends about there)
AXIS_OFF_DEG = 8.0         # the disc's outline gives its axis to about this
NEAR = 0.10                # the first match: a moon within this share of the disc's radius plus NEAR_ANGLE of its distance
FIT = 0.06                 # after turning the prediction to fit: this share of the radius ...
FIT_FAR = 0.008            # ... plus this share of the moon's distance (the image scale and the ephemeris)
ONE_FIT = 0.02             # a moon on its own: its distance from the disc within this share of the radius plus a pixel ...
ONE_TURN_DEG = 4.0         # ... and its direction this near the disc's own axis
DARK = 0.08                # a shadow: the disc is this much darker there than around it
DARK_ALONE = 0.15          # ... and when no moon says which way the picture lies, this much, and twice any other way
CLOCK_HOURS = 12


def disc_of(lum) -> dict | None:
    """Jupiter's disc in a stack: {"cx", "cy", "R" (equatorial radius), "axis" (the direction of its rotation axis, one end
    of it, degrees counter-clockwise from the picture's right), "blur"}; None when it isn't a whole disc."""
    fit = gearcheck.fit_disc(lum, ephem.POLAR_RATIO["Jupiter"])
    if fit is None:
        return None
    a = np.asarray(lum, np.float32)
    a = a - float(np.percentile(a, 5))
    sm = cv2.GaussianBlur(a, (0, 0), 1.0)
    n, lab, st, _ = cv2.connectedComponentsWithStats((sm > 0.3 * float(np.percentile(sm, 99.7))).astype(np.uint8))
    ys, xs = np.nonzero(lab == 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA])))
    if xs.min() == 0 or ys.min() == 0 or xs.max() == a.shape[1] - 1 or ys.max() == a.shape[0] - 1:
        return None                                    # cut off by the frame: its middle and size aren't known
    _, V = np.linalg.eigh(np.cov(np.vstack([xs, -ys]).astype(np.float64)))
    return {"cx": 0.5 * float(xs.min() + xs.max()), "cy": 0.5 * float(ys.min() + ys.max()), "R": 0.5 * fit["diameter_px"],
            "axis": math.degrees(math.atan2(V[1, 0], V[0, 0])) % 180.0, "blur": max(1.0, float(fit["blur_sigma_px"]))}


def spots(lum, disc: dict) -> list[tuple[float, float, float]]:
    """Bright spots beside the disc: (x, y, height in sigmas), the brightest first."""
    a = np.asarray(lum, np.float32)
    s = float(np.clip(0.7 * disc["blur"], 1.0, 4.0))
    band = cv2.GaussianBlur(a, (0, 0), s) - cv2.GaussianBlur(a, (0, 0), 4 * s)
    yy, xx = np.mgrid[:a.shape[0], :a.shape[1]].astype(np.float32)
    out = np.hypot(xx - disc["cx"], yy - disc["cy"]) > CLEAR * disc["R"] + 3 * disc["blur"]
    if out.sum() < 100:
        return []
    v = band[out]
    noise = 1.4826 * float(np.median(np.abs(v - np.median(v)))) + 1e-12
    k = 2 * int(math.ceil(2 * s)) + 1
    top = (band == cv2.dilate(band, np.ones((k, k), np.uint8))) & out & (band > SPOT_SIGMAS * noise)
    edge = k // 2 + 1
    found = [(float(x), float(y), float(band[y, x] / noise)) for y, x in zip(*np.nonzero(top), strict=True)
             if edge <= x < a.shape[1] - edge and edge <= y < a.shape[0] - edge]
    return sorted(found, key=lambda p: -p[2])[:MAX_SPOTS]


def place(x: float, y: float, view: JM.View, disc: dict, north_end: float, mirrored: bool) -> tuple[float, float]:
    """Where a point (arcsec east and north of the disc's middle) falls in the picture, when Jupiter's north pole points
    to `north_end` (degrees counter-clockwise from the right)."""
    turn = math.degrees(math.atan2(x, y)) - view.pole_deg            # from the pole, north through east
    a = math.radians(north_end + (-turn if mirrored else turn))
    r = math.hypot(x, y) * disc["R"] / view.equator
    return disc["cx"] + r * math.cos(a), disc["cy"] - r * math.sin(a)


def _inside(p, shape, edge=3) -> bool:
    return edge <= p[0] < shape[1] - edge and edge <= p[1] < shape[0] - edge


def _pairs(view, disc, end, mirrored, found, shape, limit) -> tuple[list, int]:
    """([(moon, spot, distance)], how many moons should be in the frame): each moon with its nearest free spot."""
    out, due, free = [], 0, list(found)
    for m in view.moons:
        p = place(m.x, m.y, view, disc, end, mirrored)
        if m.state != JM.BESIDE or not _inside(p, shape):
            continue
        if math.hypot(m.x, m.y) < CLEAR * view.equator * 1.05:       # in the disc's glow
            continue
        due += 1
        near = min(free, key=lambda s: math.hypot(s[0] - p[0], s[1] - p[1]), default=None)
        if near is not None and math.hypot(near[0] - p[0], near[1] - p[1]) <= limit(math.hypot(m.x, m.y) * disc["R"] / view.equator):
            out.append((m, near, math.hypot(near[0] - p[0], near[1] - p[1])))
            free.remove(near)
    return out, due


def match(view: JM.View, disc: dict, found: list, shape, mirrored: bool) -> dict | None:
    """The way the picture lies, for one handedness, in which the most moons fall on spots: {"end" (degrees), "moons": [(moon,
    spot)], "due", "rms" (px)}; None when none does."""
    R = disc["R"]
    best = None
    for start in (disc["axis"], disc["axis"] + 180.0):
        first, due = _pairs(view, disc, start, mirrored, found, shape,
                            lambda r: NEAR * R + r * math.sin(math.radians(AXIS_OFF_DEG)))
        # each moon's spot suggests a turn; the one that brings the most moons onto spots is kept
        for m, s, _ in first:
            p = place(m.x, m.y, view, disc, start, mirrored)
            off = math.degrees(math.atan2(-(s[1] - disc["cy"]), s[0] - disc["cx"]) - math.atan2(-(p[1] - disc["cy"]), p[0] - disc["cx"]))
            end = start + (off + 180) % 360 - 180
            pairs, _ = _pairs(view, disc, end, mirrored, found, shape, lambda r: FIT * R + FIT_FAR * r + 1.0)
            if not pairs:
                continue
            rms = math.sqrt(sum(d * d for *_, d in pairs) / len(pairs))
            if best is None or (len(pairs), -rms) > (len(best["moons"]), -best["rms"]):
                best = {"end": end % 360, "moons": [(m2, s2) for m2, s2, _ in pairs], "due": due, "rms": rms,
                        "turn": abs((off + 180) % 360 - 180), "R": R}
    return best


def _sure(b: dict | None, found: list) -> bool:
    """Whether a match can't well be chance: two moons; or one that is alone both in the picture and in the prediction,
    at the right distance and in line with the disc's own axis."""
    if b is None or len(b["moons"]) >= 2:
        return b is not None
    return len(found) == 1 and b["due"] == 1 and b["rms"] <= ONE_FIT * b["R"] + 1.0 and b["turn"] <= ONE_TURN_DEG


def darkness(lum, p, radius: float, blur: float) -> tuple[float, tuple[float, float]]:
    """How much darker the disc is at p than in a ring around it (a share), at the darkest place within reach, and where."""
    r = max(radius, 0.8 * blur, 1.5)
    reach = int(math.ceil(0.6 * r + 2))
    a = cv2.GaussianBlur(np.asarray(lum, np.float32), (0, 0), max(0.5 * r, 0.8))
    x0, y0 = int(round(p[0])), int(round(p[1]))
    if not _inside((x0, y0), a.shape, reach + int(3 * r) + 2):
        return 0.0, (float(x0), float(y0))
    sub = a[y0 - reach:y0 + reach + 1, x0 - reach:x0 + reach + 1]
    j, i = np.unravel_index(int(np.argmin(sub)), sub.shape)
    x, y = x0 - reach + i, y0 - reach + j
    ring = [a[int(round(y + 2.6 * r * math.sin(t))), int(round(x + 2.6 * r * math.cos(t)))] for t in np.linspace(0, 2 * math.pi, 16, endpoint=False)]
    return float(1 - a[y, x] / max(float(np.median(ring)), 1e-9)), (float(x), float(y))


def _shadows(lum, view, disc, end, mirrored) -> list[tuple[JM.Moon, float, tuple[float, float]]]:
    k = disc["R"] / view.equator
    return [(m, *darkness(lum, place(*m.shadow, view, disc, end, mirrored), m.radius * k, disc["blur"])) for m in view.moons if m.shadow]


def _expected(view) -> dict:
    """The report's lists of the moons and their shadows where the ephemeris puts them, none seen yet."""
    where = lambda name, x, y: {"name": name, "x_arcsec": round(x, 1), "y_arcsec": round(y, 1), "seen": False}      # noqa: E731
    return {"moons": [{"name": m.name, "where": m.state, **where(m.name, m.x, m.y)} for m in view.moons],
            "shadows": [where(m.name, *m.shadow) for m in view.moons if m.shadow]}


def _seen(rep: dict, lum, view, disc: dict, b: dict, mir: bool) -> list:
    """Write what the match found into the report's lists. Returns the marks for `picture`: (label, place, radius, kind)."""
    r_of = lambda m: m.radius * disc["R"] / view.equator                                                            # noqa: E731
    marks = []
    for m, s in b["moons"]:
        next(r for r in rep["moons"] if r["name"] == m.name).update(seen=True, x_px=round(s[0], 1), y_px=round(s[1], 1))
        marks.append((m.name, s[:2], r_of(m), "moon"))
    for m, dark, p in _shadows(lum, view, disc, b["end"], mir):
        if dark >= DARK:
            next(r for r in rep["shadows"] if r["name"] == m.name).update(seen=True, x_px=p[0], y_px=p[1], darker_by=round(dark, 2))
            marks.append((f"{m.name}'s shadow", p, r_of(m), "shadow"))
    for m in view.moons:                                # in front of the disc a moon hardly shows: its place, not a sighting
        if m.state == JM.IN_FRONT:
            marks.append((f"{m.name}, in front", place(m.x, m.y, view, disc, b["end"], mir), r_of(m), "front"))
    return marks


def find(stack, when: dt.datetime) -> dict:
    """What the moons show in a stack of Jupiter taken at `when` (aware): the report, with "_" keys for `picture`."""
    view = JM.at(when)
    rep: dict = {"time_utc": when.astimezone(dt.timezone.utc).isoformat(timespec="seconds"), "checked": False, **_expected(view)}
    lum = to_lum(np.asarray(stack, np.float32)) if stack.ndim == 3 else np.asarray(stack, np.float32)
    disc = disc_of(lum)
    if disc is None:
        return dict(rep, text="Jupiter's moons aren't labelled: the whole disc isn't in the picture.")
    found = spots(lum, disc)
    ways = {mir: match(view, disc, found, lum.shape, mir) for mir in (False, True)}
    best = _best(ways, found) or _by_shadows(lum, view, disc)
    if best is None:
        return dict(rep, **_not_found(view, disc, found, lum.shape, when))
    mir, b = best
    rep["checked"] = True
    marks = _seen(rep, lum, view, disc, b, mir)
    other = ways[not mir]
    both = _sure(other, found) and len(other["moons"]) >= len(b["moons"]) and other["rms"] <= 1.5 * max(b["rms"], 1.0)
    north = (b["end"] - (-view.pole_deg if mir else view.pole_deg)) % 360
    rep["orientation"] = {"north_deg_ccw_from_up": round((north - 90) % 360, 1),
                          "mirrored": "can't be told" if both or b.get("by_shadow") else mir, "fit_px": round(b["rms"], 2)}
    rep["text"] = _sentence(rep, view)
    rep["alone"] = len(b["moons"]) == 1 and not any(r["seen"] for r in rep["shadows"])
    if rep["alone"]:
        rep["text"] += " With one moon to go by, its name rests on the capture's clock being right."
    if mir and not both and not b.get("by_shadow"):
        rep["warning"] = ("the moons fit only a mirrored picture: if the telescope or a diagonal mirrors it, mark the setup as mirrored "
                          "in AstroProc's Gear tab")
    return dict(rep, _marks=marks, _disc=disc, _north=north, _mirrored=mir)


def _best(ways: dict, found: list):
    """(mirrored, match) with the most moons; the plain picture when the mirrored one is no better."""
    sure = {mir: b for mir, b in ways.items() if _sure(b, found)}
    if not sure:
        return None
    if False in sure and (True not in sure or len(sure[False]["moons"]) >= len(sure[True]["moons"])):
        clear = True in sure and len(sure[True]["moons"]) == len(sure[False]["moons"]) and sure[False]["rms"] > 2.5 * max(sure[True]["rms"], 0.7)
        return (True, sure[True]) if clear else (False, sure[False])
    return True, sure[True]


def _by_shadows(lum, view, disc):
    """The way the picture lies from the shadows alone: the one end of the axis where every predicted shadow is dark, and
    clearly darker than for the other end."""
    if not any(m.shadow for m in view.moons):
        return None
    got = []
    for end in (disc["axis"], disc["axis"] + 180.0):
        got.append((min(d for _m, d, _p in _shadows(lum, view, disc, end, False)), end))
    (d1, end), (d2, _) = sorted(got, reverse=True)
    if d1 < DARK_ALONE or d1 < 2 * max(d2, 0.0):
        return None
    return False, {"end": end % 360, "moons": [], "due": 0, "rms": 0.0, "by_shadow": True}


def _not_found(view, disc, found, shape, when) -> dict:
    """Why nothing is labelled, and whether the moons fit another whole hour."""
    fits = []
    for h in range(-CLOCK_HOURS, CLOCK_HOURS + 1):
        if h and len(found) >= 2:
            v = JM.at(when + dt.timedelta(hours=h))
            for mir in (False, True):
                b = match(v, disc, found, shape, mir)
                if b is not None and len(b["moons"]) >= 2 and len(b["moons"]) == b["due"]:
                    fits.append((-len(b["moons"]), b["rms"], abs(h), h))
    if fits:
        h = min(fits)[3]
        return {"clock_off_h": h, "warning": f"Jupiter's moons don't fit the capture's time, but they do fit {abs(h)} "
                f"hour{'s' if abs(h) > 1 else ''} {'later' if h > 0 else 'earlier'}: check the camera's or computer's clock and its time zone",
                "text": "Jupiter's moons aren't labelled: they aren't where the capture's time puts them."}
    due = any(m.state == JM.BESIDE and _inside(place(m.x, m.y, view, disc, disc["axis"], False), shape) for m in view.moons)
    return {"text": "None of Jupiter's moons was found in the picture" + (": those near enough are too faint in this exposure." if due and not found
                    else ", so none is labelled.")}


def _sentence(rep: dict, view) -> str:
    seen = [r["name"] for r in rep["moons"] if r["seen"]]
    dark = [f"{r['name']}'s shadow" for r in rep["shadows"] if r["seen"]]
    front = [f"{m.name} in front of the disc" for m in view.moons if m.state == JM.IN_FRONT]
    things = seen + dark
    text = f"In the picture: {_and(things)}." if things else ""
    if front:
        text += f" By the ephemeris, {_and(front)}."
    hidden = [f"{r['name']} {'behind Jupiter' if r['where'] == JM.BEHIND else 'in its shadow'}" for r in rep["moons"]
              if r["where"] in (JM.BEHIND, JM.IN_SHADOW)]
    return (text + (f" Not visible: {_and(hidden)}." if hidden else "")).strip()


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


# ------------------------------------------------------------------------------------------ the labelled picture
COLOURS = {"moon": (110, 210, 255), "shadow": (235, 235, 235), "front": (190, 190, 190)}


def picture(stack, final, corner: tuple[float, float], final_scale: float, found: dict, path=None, width: int = 900) -> np.ndarray:
    """The whole frame, brightened so that the moons show, with the finished disc in its place, the labels, and north and
    east. corner: where the finished picture's top left lies in the stack."""
    disc, marks = found["_disc"], found["_marks"]
    a = np.asarray(stack, np.float32)
    a = np.dstack([a] * 3) if a.ndim == 2 else a
    sky = np.percentile(a.reshape(-1, 3), 20, axis=0)
    faint = max((float(np.max(to_lum(a)[max(int(y) - 2, 0):int(y) + 3, max(int(x) - 2, 0):int(x) + 3])) - float(sky.mean())
                 for _n, (x, y), _r, kind in marks if kind == "moon"), default=float(np.percentile(a, 99.5)))
    base = np.clip((a - sky) / max(faint, 1e-6), 0, 1) ** 0.6 * 0.9
    f = final if final.ndim == 3 else np.dstack([final] * 3)
    f = cv2.resize(f, None, fx=1 / final_scale, fy=1 / final_scale, interpolation=cv2.INTER_AREA) if final_scale != 1 else f
    over = cv2.warpAffine(f.astype(np.float32), np.float32([[1, 0, corner[0]], [0, 1, corner[1]]]), (a.shape[1], a.shape[0]))
    yy, xx = np.mgrid[:a.shape[0], :a.shape[1]].astype(np.float32)
    w = np.clip((1.02 * disc["R"] + disc["blur"] - np.hypot(xx - disc["cx"], yy - disc["cy"])) / max(disc["blur"], 1.0) + 1, 0, 1)[..., None]
    img = over * w + base * (1 - w)
    # the part of the frame with the disc and everything labelled
    pad = 0.6 * disc["R"] + 12
    xs, ys = [disc["cx"] - disc["R"], disc["cx"] + disc["R"]], [disc["cy"] - disc["R"], disc["cy"] + disc["R"]]
    for _n, (x, y), r, _k in marks:
        xs += [x - r, x + r]
        ys += [y - r, y + r]
    x0, x1 = int(max(min(xs) - pad, 0)), int(min(max(xs) + pad, a.shape[1]))
    y0, y1 = int(max(min(ys) - pad, 0)), int(min(max(ys) + pad, a.shape[0]))
    k = max(1.0, width / (x1 - x0))
    out = dither.to_uint8(cv2.resize(img[y0:y1, x0:x1], None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC))
    rows: list[int] = []
    for name, (x, y), r, kind in marks:
        c = (int(round((x - x0 + 0.5) * k)), int(round((y - y0 + 0.5) * k)))
        rr = int(round(max(1.6 * r * k, 9)))
        cv2.circle(out, c, rr, COLOURS[kind], 1, cv2.LINE_AA)
        (tw, _), _ = cv2.getTextSize(name, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        tx = c[0] + rr + 5 if c[0] + rr + 5 + tw < out.shape[1] else c[0] - rr - 5 - tw
        ty = min(max(c[1] - 6, 14), out.shape[0] - 6)
        if kind != "moon":                             # on the disc: the name beside it, at the end of a line
            tx = int(round((disc["cx"] + 1.18 * disc["R"] - x0) * k))
            tx = tx if tx + tw < out.shape[1] else int(round((disc["cx"] - 1.18 * disc["R"] - x0) * k)) - tw
            while any(abs(ty - u) < 18 for u in rows):
                ty += 18
            rows.append(ty)
            end = tx - 4 if tx > c[0] else tx + tw + 4
            cv2.line(out, (c[0] + (rr if end > c[0] else -rr), c[1]), (end, ty - 5), COLOURS[kind], 1, cv2.LINE_AA)
        for colour, thick in (((0, 0, 0), 3), (COLOURS[kind], 1)):
            cv2.putText(out, name, (max(tx, 2), ty), cv2.FONT_HERSHEY_SIMPLEX, 0.5, colour, thick, cv2.LINE_AA)
    _compass(out, found, [((x - x0) * k, (y - y0) * k) for _n, (x, y), _r, _k in marks])
    if path is not None:
        from astrocore.lucky.sources import imwrite
        imwrite(path, out)
    return out


def _compass(out, found, marks) -> None:
    """North and east, in the corner that is furthest from any label."""
    h, w = out.shape[:2]
    c = max(((46, h - 46), (w - 46, h - 46), (46, 46), (w - 46, 46)), key=lambda q: min(math.hypot(q[0] - x, q[1] - y) for x, y in marks))
    for name, ang, n in (("N", found["_north"], 28), ("E", found["_north"] + (-90 if found["_mirrored"] else 90), 20)):
        a = math.radians(ang)
        tip = (int(round(c[0] + n * math.cos(a))), int(round(c[1] - n * math.sin(a))))
        cv2.arrowedLine(out, c, tip, (200, 200, 200), 1, cv2.LINE_AA, tipLength=0.25)
        at = (int(round(c[0] + (n + 10) * math.cos(a) - 5)), int(round(c[1] - (n + 10) * math.sin(a) + 5)))
        cv2.putText(out, name, at, cv2.FONT_HERSHEY_SIMPLEX, 0.45, (200, 200, 200), 1, cv2.LINE_AA)
