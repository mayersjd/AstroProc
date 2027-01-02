"""The whole solar eclipse in one video, with totality (or the ring of fire) in real time (#1016).

Every frame is drawn, at the moment its clock shows, from what the photographs recorded:

  * through the solar filter, the clean Sun built from the partial phases;
  * without it, the HDR corona with its prominences, held still while the Moon crosses it, so changing
    exposures can't make it pulse;
  * the Moon with its real limb (astrocore.lunarlimb), where the ephemeris puts it;
  * Baily's beads and the diamond ring: the sunlight that gets past that limb, with the glare the contact
    photographs show around it.

The clock runs fast through the partial phases (`timelapse.realtime_partial_speed`) and at its true speed from
`timelapse.realtime_pad_s` before second contact to as long after third. A line on the picture says of every
frame whether a photograph was taken at that moment or the frame is interpolated.
"""
from __future__ import annotations

import bisect
import datetime as dt
import math
from pathlib import Path

import cv2
import numpy as np

from astrocore import layout as _layout
from astrocore import lunarlimb
from . import imaging as im
from . import render as rd
from .composite import display_matrix

ARCSEC = 3600.0
SUN_TAIL = 0.14             # arcsec (100 km): the Sun's brightness falls by e over this much outside its edge
LIMB_LEVEL = 0.4            # the Sun's brightness at its edge, with the middle of the disc at 1
CORONA_AT_1_1 = 1.3e-6      # the corona's brightness 1.1 solar radii out, with the middle of the disc at 1
RINGS = (0.10, 0.14, 0.2, 0.28, 0.4, 0.56, 0.8, 1.1, 1.5)      # distances (Moon radii) at which the glare is measured
GLARE = (2.8, 0.15, 1.2)    # without contact photographs: glare = a (1 + (d / b)^2)^-c, in the brightness of the corona
                            # 1.1 solar radii out per unit of light, b in Moon radii (a small telescope's)
SEEING = 3.0                # arcsec: how soft the Moon's edge and the beads are drawn (Gaussian sigma)
FILL_FROM = 3.5             # px: the last pixels of the photographed corona, replaced with the ring inside them
CLOCK_REACH_S = 6.0         # the contact photographs may move the clock by this much at most
EDGE_S = 90.0               # eclipse seconds shown before first contact and after last
RAMP_S = 3.0                # video seconds over which the clock changes speed
FILTER_S = 1.5              # video seconds for taking the solar filter off, or putting it on
STILL_S = 0.25              # eclipse seconds a picture stands when nothing but the Moon's slow drift changes it


# --------------------------------------------------------------------------- the light past the Moon's limb

def light(c: dict, limb: lunarlimb.Limb) -> np.ndarray:
    """Sunlight past the Moon's limb at each of its position angles: brightness (middle of the disc = 1) times
    area (square arcsec). Limb darkening inside the Sun's edge, a steep fall outside it."""
    step = math.radians(limb.pa[1] - limb.pa[0])
    out = 10 * SUN_TAIL
    e = lunarlimb.exposed(c, limb) * ARCSEC + out
    e = np.where(np.isfinite(e), e, 0).clip(0)
    lit = np.flatnonzero(e)
    total = np.zeros(e.size)
    if lit.size:
        r = c["sd_sun_deg"] * ARCSEC
        # finely spaced near the Sun's edge, where the brightness changes most
        u = np.linspace(0, 1, 48)[None] ** 2 * e[lit, None]          # down from the light's outer edge
        depth = u - out
        mu = np.sqrt(np.clip(1 - (1 - np.clip(depth, 0, r) / r) ** 2, 0, 1))
        b = np.where(depth > 0, LIMB_LEVEL + (1 - LIMB_LEVEL) * mu, LIMB_LEVEL * np.exp(np.minimum(depth, 0) / SUN_TAIL))
        total[lit] = (0.5 * (b[:, 1:] + b[:, :-1]) * np.diff(u, axis=1)).sum(1) * step * limb.radius[lit] * ARCSEC
    return total


class Sky:
    """The Sun and the Moon over the site, in video pixels."""

    def __init__(self, view, contacts: dict, clock_s: float = 0.0):
        self.view, self.site = view, (view.site["lat"], view.site["lon"], view.site["h"])
        self.contacts, self.clock_s = contacts, clock_s
        self._limbs: dict = {}

    def limb(self, t) -> lunarlimb.Limb:
        """The limb as seen near time t: worked out every 10 minutes, and at the internal contacts."""
        c2, c3 = self.contacts.get("C2"), self.contacts.get("C3")
        key = round(t.timestamp() / 600)
        when = dt.datetime.fromtimestamp(key * 600, dt.timezone.utc)
        for name, c in (("C2", c2), ("C3", c3)):
            if c is not None and abs((t - c).total_seconds()) < 200:
                if key != name and abs((t - c).total_seconds()) < abs((t - when).total_seconds()) + 1:
                    key, when = name, c
        if key not in self._limbs:
            self._limbs[key] = lunarlimb.profile(when, *self.site)
        return self._limbs[key]

    def at(self, t) -> dict:
        """circumstances, plus the Moon's centre from the Sun's ("moon", video px) and the video px per arcsec."""
        c = lunarlimb.circumstances(t, *self.site)
        c["scale"] = self.view.r_out / (c["sd_sun_deg"] * ARCSEC)
        c["moon"] = self.to_video(t, c["pa_deg"]) * c["sep_deg"] * ARCSEC * c["scale"]
        return c

    def to_video(self, t, pa_deg) -> np.ndarray:
        """Unit vector(s) (x right, y down) in the video toward position angle(s) on the sky."""
        a = np.radians(pa_deg)
        m = self.view.D(t) @ np.linalg.inv(display_matrix(self.view.cam, t, "north", 0.0))
        return m @ np.stack([-np.sin(a), -np.cos(a)])


# --------------------------------------------------------------------------- the glare, from the contact photographs

def _ring_levels(pic: np.ndarray, moon, bead, seen: np.ndarray) -> np.ndarray:
    """Median brightness on the Moon's dark face at each of RINGS from the bead (nan: too few pixels)."""
    yy, xx = np.indices(pic.shape, np.float32)
    dark = (np.hypot(xx - moon[0], yy - moon[1]) < 0.93 * moon[2]) & seen
    d = np.hypot(xx - bead[0], yy - bead[1]) / moon[2]
    out = np.full(len(RINGS), np.nan)
    for k, r in enumerate(RINGS):
        q = dark & (d > r / 1.15) & (d < r * 1.15)
        if q.sum() >= 40:
            out[k] = float(np.median(pic[q]))
    return out


def measure_glare(shots: list[dict], sky: Sky) -> dict:
    """How the Sun's light spreads in the contact photographs, and what they say about the clock.

    shots: each photograph's "t" (UTC by the clock so far), "pic" (small brightness picture per second of
    exposure), "seen" (its pixels not saturated), "moon" (x, y, radius in it) and "north" (sky -> picture matrix).
    The Moon's dark face shows nothing but scattered light, so there the picture is the light past the limb times
    a spread that depends on the distance alone. The light changes tenfold in a second or two, so
    the clock for which the spread comes out the same in every photograph is found to a fraction of a second.
    Returns {"clock_s", "spread" (per ring, or None), "scatter", "used"}."""
    none = {"clock_s": 0.0, "spread": None, "scatter": None, "used": 0}
    if len(shots) < 3:
        return none
    levels = []
    for s in shots:
        c = sky.at(s["t"])
        w = light(c, sky.limb(s["t"]))
        a = np.radians(sky.limb(s["t"]).pa)
        if w.max() <= 0:                                             # by the clock so far, none: where the edges are closest
            e = lunarlimb.exposed(c, sky.limb(s["t"]))
            w = np.exp(np.clip((e - e.max()) * ARCSEC / 0.5, -50, 0))
        v = s["north"] @ np.stack([-np.sin(a), -np.cos(a)]) @ (w / w.sum())
        bead = (s["moon"][0] + v[0] * s["moon"][2], s["moon"][1] + v[1] * s["moon"][2])
        levels.append(_ring_levels(s["pic"], s["moon"], bead, s["seen"]))
    lev = np.array(levels)
    with np.errstate(all="ignore"):
        base = np.maximum(np.nanmin(lev, axis=0), 0)                 # the corona's own scattered light
        net = np.where((lev > 3 * base) & (lev > 0), lev - base, np.nan)
    use = np.isfinite(net).sum(1) >= 2
    if use.sum() < 3:
        return none
    best = None
    for shift in np.arange(-CLOCK_REACH_S, CLOCK_REACH_S + 0.01, 0.1):
        total = np.array([light(sky.at(s["t"] + dt.timedelta(seconds=float(shift))), sky.limb(s["t"])).sum() if u else 0
                          for s, u in zip(shots, use, strict=True)])
        if (total[use] <= 0).any():
            continue
        ratio = np.log(net[use] / total[use, None])
        spread = np.array([np.median(x[np.isfinite(x)]) if np.isfinite(x).any() else np.nan for x in ratio.T])
        off = np.array([np.median(x[np.isfinite(x)]) for x in np.abs(ratio - spread)])
        score = float(np.sqrt(np.mean(np.square(off))))
        if best is None or score < best[0]:
            best = (score, float(shift), spread)
    if best is None or best[0] > 0.7 or abs(best[1]) > CLOCK_REACH_S - 0.15:          # no clock makes them agree
        return none
    return {"clock_s": round(best[1], 2), "spread": np.exp(best[2]), "scatter": round(best[0], 3), "used": int(use.sum())}


class Glare:
    """Scattered light per unit of light past the limb, at a distance in Moon radii (HDR brightness units)."""

    def __init__(self, spread, unit: float):
        if spread is None:
            a, b, c = GLARE
            self.y = np.log(a * unit * (1 + (np.array(RINGS) / b) ** 2) ** -c)
        else:
            y = np.log(np.asarray(spread, np.float64))
            ok = np.isfinite(y)
            self.y = np.interp(np.log(RINGS), np.log(np.array(RINGS)[ok]), y[ok])
            self.y = np.minimum.accumulate(self.y)                   # never brighter further out
        self.x = np.log(RINGS)

    def __call__(self, d: np.ndarray) -> np.ndarray:
        x = np.log(np.maximum(d, 0.02))
        y = np.interp(x, self.x, self.y)
        y = np.where(x > self.x[-1], self.y[-1] - 2 * (x - self.x[-1]), y)       # as the inverse square beyond
        return np.exp(np.where(x < self.x[0], self.y[0] - 1.2 * (x - self.x[0]), y))


# --------------------------------------------------------------------------- drawing

class Scene:
    """Draws the eclipse at any moment: `filtered` as through a solar filter, `open` without one (BGR, uint8)."""

    def __init__(self, size, sky: Sky, sun: np.ndarray, colour, corona: dict | None, glare: Glare | None):
        self.W, self.H = size
        self.sky, self.corona, self.glare = sky, corona, glare
        self.c = np.array(sky.view.c, np.float64)
        self.sigma = max(SEEING * sky.view.r_out / 960.0, 0.6)
        self.sun = (sun[..., None] * np.asarray(colour, np.float32)[::-1] * 255).astype(np.float32)
        self.S = sun.shape[0]
        # the Moon's soft edge, in the pictures' tones: how much of the Sun is left x sigmas outside it
        x = np.linspace(-4, 4, 801)
        self.soft = np.array([0.5 * (1 + math.erf(v / math.sqrt(2))) for v in x], np.float32) ** (1 / 2.2)
        self.q = 4                                                   # the glare is smooth: drawn at a quarter of the size
        self.spread_r = None

    def _edge(self, t, c, x0, y0, w, h) -> np.ndarray:
        """Distance (px) outside the Moon's real limb for each pixel of a window."""
        limb = self.sky.limb(t)
        mx, my = self.c + c["moon"]
        yy, xx = np.indices((h, w), np.float32)
        dx, dy = xx + np.float32(x0 - mx), yy + np.float32(y0 - my)
        m = np.linalg.inv(np.stack([self.sky.to_video(t, 90.0), self.sky.to_video(t, 0.0)], 1)).astype(np.float32)
        d, pa = cv2.cartToPolar(m[1, 0] * dx + m[1, 1] * dy, m[0, 0] * dx + m[0, 1] * dy, angleInDegrees=True)
        r = (limb.radius * ARCSEC * c["scale"]).astype(np.float32)
        return d - r[(pa * (r.size / 360.0)).astype(np.int32) % r.size]

    def filtered(self, t) -> np.ndarray:
        c = self.sky.at(t)
        x0, y0 = (int(round(v - (self.S - 1) / 2)) for v in self.c)
        e = self._edge(t, c, x0, y0, self.S, self.S)
        a = self.soft[(np.clip(e / self.sigma, -4, 4) * 100 + 400.5).astype(np.int32)]
        out = np.zeros((self.H, self.W, 3), np.uint8)
        ya, xa = max(0, y0), max(0, x0)
        yb, xb = min(self.H, y0 + self.S), min(self.W, x0 + self.S)
        out[ya:yb, xa:xb] = (self.sun * a[..., None] + 0.5).clip(0, 255)[ya - y0:yb - y0, xa - x0:xb - x0]
        return out

    def open(self, t) -> np.ndarray:
        c = self.sky.at(t)
        r = c["sd_moon_deg"] * ARCSEC * c["scale"]
        mx, my = self.c + c["moon"]
        out = self.corona["picture"].copy()
        x0, y0 = max(0, int(mx - r - 4)), max(0, int(my - r - 4))
        x1, y1 = min(self.W, int(mx + r + 4) + 1), min(self.H, int(my + r + 4) + 1)
        out[y0:y1, x0:x1] *= np.clip(self._edge(t, c, x0, y0, x1 - x0, y1 - y0) + 0.5, 0, 1)[..., None]
        limb = self.sky.limb(t)
        f = light(c, limb)
        if f.sum() > 1e-6:
            out = self._sunlight(out, t, c, limb, f, r)
        # half a grey level of noise hides the steps of 8 bits in the smooth parts, always the same so that it stands still
        return (out + self.corona["dither"]).clip(0, 255).astype(np.uint8)

    def _scattered(self, x, y, w, r) -> np.ndarray:
        """The glare of a few dozen lights (video px, strengths w), a quarter of the size."""
        q = self.q
        h, k = self.H // q, self.W // q
        if self.spread_r is None or abs(self.spread_r - r) > 0.5:    # the spread round one light, to be moved about
            yy, xx = np.indices((2 * h + 5, 2 * k + 5), np.float32)
            self.spread = self.glare(np.hypot(xx - k - 2, yy - h - 2) * q / r).astype(np.float32)
            self.spread_r = r
        g = np.zeros((h, k), np.float32)
        for xi, yi, wi in zip(x, y, w, strict=True):
            at = (2 * (k + 2) - (xi - (q - 1) / 2) / q + (k - 1) / 2 - (k + 2), 2 * (h + 2) - (yi - (q - 1) / 2) / q + (h - 1) / 2 - (h + 2))
            g += float(wi) * cv2.getRectSubPix(self.spread, (k, h), at)
        return g

    def _sunlight(self, out, t, c, limb, f, r) -> np.ndarray:
        cor = self.corona
        lit = np.flatnonzero(f > f.max() * 1e-6)
        u = self.sky.to_video(t, limb.pa[lit])
        px = (self.c + c["moon"])[:, None] + u * (limb.radius[lit] * ARCSEC * c["scale"] + 0.3)
        parts = np.array_split(np.arange(lit.size), min(max(1, lit.size // 25), 36))      # the limb's light, gathered
        w = [f[lit[p]].sum() for p in parts]
        x, y = np.array([(px[:, p] * f[lit[p]]).sum(1) / v for p, v in zip(parts, w, strict=True)]).T
        g = self._scattered(x, y, w, r)
        y_g = (1 - np.exp(-g / cor["glare_white"])) ** (1 / 1.6)
        y_g = cv2.resize(y_g, (self.W, self.H), interpolation=cv2.INTER_CUBIC).clip(0, 1)
        # the light itself: spots as sharp as the seeing, far brighter than white
        ix, iy = np.floor(px).astype(int)
        fx, fy = px - np.floor(px)
        m = int(6 * self.sigma) + 4
        xa, ya = max(0, ix.min() - m), max(0, iy.min() - m)
        xb, yb = min(self.W, ix.max() + m), min(self.H, iy.max() + m)
        spot = np.zeros((yb - ya, xb - xa), np.float32)
        amount = f[lit] * c["scale"] ** 2 * cor["sun"]
        for dy, wy in ((0, 1 - fy), (1, fy)):
            for dx, wx in ((0, 1 - fx), (1, fx)):
                i, j = iy + dy - ya, ix + dx - xa
                ok = (i >= 0) & (j >= 0) & (i < spot.shape[0]) & (j < spot.shape[1])
                np.add.at(spot, (i[ok], j[ok]), (amount * wx * wy)[ok])
        core = cv2.GaussianBlur(spot, (0, 0), self.sigma)
        y_g[ya:yb, xa:xb] = 1 - (1 - y_g[ya:yb, xa:xb]) * np.exp(-core / cor["glare_white"])
        warm = (0.90, 0.97, 1.0)                                     # faint glare a little warm, white where bright
        keep = cv2.merge([1 - y_g * (v + (1 - v) * y_g) for v in warm])
        return 255 - cv2.multiply(255 - out, keep)


# --------------------------------------------------------------------------- the clock

def schedule(contacts: dict, fps: float, speed: float, pad_s: float) -> list[tuple[dt.datetime, float]]:
    """Every video frame's moment and the clock's speed there: fast through the partial phases, true from pad_s
    before second contact to pad_s after third, the change spread over a few seconds. A partial eclipse
    slows down around its maximum instead."""
    c1, c4 = contacts["C1"], contacts["C4"]
    t0 = c1 - dt.timedelta(seconds=EDGE_S)
    end = (c4 - t0).total_seconds() + EDGE_S
    if contacts.get("C2") and contacts.get("C3"):
        a = (contacts["C2"] - t0).total_seconds() - pad_s
        b = (contacts["C3"] - t0).total_seconds() + pad_s
    else:
        a = b = None                                                 # nothing to slow down for
    speed = max(1.0, float(speed))
    k = math.log(speed) / (RAMP_S * fps)                             # the speed's change per frame, as a logarithm

    def rate(s):
        if a is None or speed <= 1:
            return speed
        far = a - s if s < a else s - b if s > b else 0.0
        return min(speed, 1 + far * k * fps)                         # so that the ramp takes RAMP_S at either end
    out, s = [], 0.0
    while s <= end:
        v = rate(s)
        if a is not None and s < a and s + v / fps > a:              # land on the start of real time
            v = max((a - s) * fps, 1.0)
        out.append((t0 + dt.timedelta(seconds=s), v))
        s += v / fps
    return out


def filter_times(contacts: dict, photos: list[dt.datetime]) -> tuple[dt.datetime, dt.datetime] | None:
    """When the solar filter comes off before second contact and goes back on after third: with the first and
    last contact photograph when they are 4 to 30 s outside totality, else as long as on the other side, or 9 s."""
    c2, c3 = contacts.get("C2"), contacts.get("C3")
    if not (c2 and c3):
        return None
    before = max((c2 - min(photos)).total_seconds(), 0) if photos else 0
    after = max((max(photos) - c3).total_seconds(), 0) if photos else 0
    good = [v for v in (before, after) if 4 <= v <= 30]
    alt = good[0] if good else 9.0
    before, after = (v if 4 <= v <= 30 else alt for v in (before, after))
    return c2 - dt.timedelta(seconds=before), c3 + dt.timedelta(seconds=after)


# --------------------------------------------------------------------------- what the picture says about itself

def span_text(s: float) -> str:
    s = int(round(s))
    return f"{s} s" if s < 60 else f"{s // 60} min" + (f" {s % 60} s" if s % 60 and s < 600 else "")


class Photos:
    """The photographs' times, and what to say about a frame drawn for a moment."""

    def __init__(self, times: list[dt.datetime]):
        self.t = sorted(times)

    def say(self, t, step_s: float) -> tuple[bool, str]:
        """(taken at this moment, text). step_s: eclipse seconds between video frames."""
        if not self.t:
            return False, "INTERPOLATED"
        k = bisect.bisect_left(self.t, t)
        near = [x for x in (self.t[k - 1] if k else None, self.t[k] if k < len(self.t) else None) if x is not None]
        at = min(abs((x - t).total_seconds()) for x in near) <= max(step_s / 2, 0.05)
        if len(near) < 2:
            return at, "PHOTOGRAPHED MOMENT" if at else f"INTERPOLATED: {'before the first' if k == 0 else 'after the last'} photograph"
        gap = (near[1] - near[0]).total_seconds()
        if at and gap <= 2 * step_s:
            return True, "PHOTOGRAPHED MOMENT"
        if gap <= 8:
            return at, f"INTERPOLATED between photographs {gap:.1f} s apart"
        if at:
            return True, "PHOTOGRAPHED MOMENT"
        return False, f"INTERPOLATED: no photograph for {span_text(gap)}"


def phase_text(sky: Sky, t, c: dict, etype: str, filtered: bool = False) -> str:
    """The line that says what part of the eclipse is shown. filtered: the picture is drawn as through the solar
    filter, where a total eclipse's beads and diamond ring don't show, only a thin crescent (#1074)."""
    from .timelapse import obscuration
    k = sky.contacts
    names = {"C1": "First contact (C1)", "C2": "Second contact (C2)", "C3": "Third contact (C3)", "C4": "Last contact (C4)"}
    for name, text in names.items():
        near = 60 if name in ("C1", "C4") else 1.5
        if k.get(name) and abs((t - k[name]).total_seconds()) <= near:
            return text
    if t < k["C1"] or t > k["C4"]:
        return "Before the eclipse" if t < k["C1"] else "After the eclipse"
    if k.get("C2") and k.get("C3"):
        if k["C2"] < t < k["C3"]:
            s, tot = (t - k["C2"]).total_seconds(), (k["C3"] - k["C2"]).total_seconds()
            what = "Totality" if etype == "total" else "Ring of fire"
            return f"{what}  {int(s // 60)}:{int(s % 60):02d} of {int(tot // 60)}:{int(tot % 60):02d}"
        if 0 < (k["C2"] - t).total_seconds() <= 12 or 0 < (t - k["C3"]).total_seconds() <= 12:
            if etype != "total":
                return "Baily's beads"
            if not filtered:
                return "Baily's beads and diamond ring"
    ob = obscuration(c["sep_deg"], c["sd_sun_deg"], c["sd_moon_deg"])
    return f"Partial eclipse  {min(ob, 0.999) * 100:.{1 if ob > 0.99 else 0}f}% covered"


def draw_text(img8, sky: Sky, info: dict, mode: str) -> np.ndarray:
    """Time, phase and speed, the eclipse's line with its photographs, and the mark on interpolated frames.
    The mark stays when the other text is switched off."""
    from .timelapse import _text
    H, W = img8.shape[:2]
    s = H / 1080.0
    x = int(36 * s)
    if mode != "none":
        _text(img8, info["time"], (x, int(64 * s)), 1.25 * s)
    if mode == "time+phase":
        _text(img8, info["phase"], (x, int(116 * s)), 0.9 * s)
        _text(img8, info["speed"], (x, int(160 * s)), 0.7 * s, colour=(190, 190, 190))
        a, b = int(36 * s), W - int(36 * s)
        y = H - int(80 * s)
        cv2.line(img8, (a, y), (b, y), (90, 90, 90), max(1, int(2 * s)), cv2.LINE_AA)
        for u in info["ticks"]:
            cv2.line(img8, (int(a + u * (b - a)), y - int(5 * s)), (int(a + u * (b - a)), y + int(5 * s)), (150, 150, 150), 1)
        for name, u in info["marks"]:
            p = int(a + u * (b - a))
            cv2.line(img8, (p, y - int(12 * s)), (p, y + int(12 * s)), (235, 235, 235), max(1, int(2 * s)), cv2.LINE_AA)
            _text(img8, name, (p - int((34 if name == "C2" else -2 if name == "C3" else 14) * s), y - int(20 * s)), 0.55 * s, colour=(200, 200, 200))
        cv2.circle(img8, (int(a + info["now"] * (b - a)), y), int(8 * s), (255, 255, 255), -1, cv2.LINE_AA)
    at, text = info["photo"]
    amber = (60, 180, 255)
    y = H - int(28 * s)
    cv2.circle(img8, (x + int(9 * s), y - int(10 * s)), int(9 * s), (255, 255, 255) if at else amber, -1 if at else max(1, int(2 * s)), cv2.LINE_AA)
    _text(img8, text, (x + int(30 * s), y), 0.95 * s, colour=(255, 255, 255) if text.startswith("PHOTO") else amber)
    return img8


# --------------------------------------------------------------------------- the stage

def sharp_limb(sun: np.ndarray, r_sun: float) -> np.ndarray:
    """The clean Sun with its edge as bright as limb darkening leaves it. The clean Sun is an average of many
    photographs, whose seeing and small misplacements dim its last few pixels, and a thin crescent has no others."""
    c = (sun.shape[0] - 1) / 2
    yy, xx = np.indices(sun.shape, np.float32)
    rr = np.hypot(xx - c, yy - c) / r_sun
    edges = np.arange(0.80, 1.0 + 1.5 / r_sun, 1.0 / r_sun)
    mid = 0.5 * (edges[1:] + edges[:-1])
    prof = np.array([np.median(sun[(rr >= a) & (rr < b)]) for a, b in zip(edges[:-1], edges[1:], strict=True)])
    dark = (LIMB_LEVEL + (1 - LIMB_LEVEL) * np.sqrt(np.clip(1 - np.minimum(mid, 1) ** 2, 0, 1))) ** (1 / 2.2)
    inner = mid < 0.86
    want = dark * float(np.median(prof[inner] / dark[inner]))
    gain = np.clip(want / np.maximum(prof, 1e-3), 1.0, 6.0) ** rd._smooth01((mid - 0.86) / 0.06)
    return sun * np.interp(rr, mid, gain, left=1.0).astype(np.float32)


def fill_inward(pic: np.ndarray, good: np.ndarray, centre, r_moon: float) -> np.ndarray:
    """The corona carried on inward from where its photographs end, over the ring the video's Moon uncovers.

    Each direction takes the colour and brightness of a band 3.5 to 7.5 px outside the last photographed pixel, evened
    out over a degree or two, and goes on getting brighter inward at the corona's own rate. The last pixels
    themselves are the noisiest, seen by a few short exposures alone; carried inward one by one they were coloured
    streaks, which the moving Moon showed as specks along its edge (#1073)."""
    from scipy.ndimage import gaussian_filter1d, median_filter
    n = max(720, int(2 * math.pi * r_moon))
    th = np.arange(n) * 2 * np.pi / n
    d = np.arange(0.85 * r_moon, 1.3 * r_moon + 14, 0.5)
    mx = (centre[0] + np.outer(np.cos(th), d)).astype(np.float32)
    my = (centre[1] + np.outer(np.sin(th), d)).astype(np.float32)
    ok = cv2.remap(good.astype(np.float32), mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0) > 0.99
    pol = cv2.remap(pic.astype(np.float32), mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    bad = np.where(ok[:, ::-1].all(1), 0, ok.shape[1] - np.argmin(ok[:, ::-1], axis=1))  # photographed all the way out from here
    edge = np.minimum(d[np.minimum(bad, d.size - 1)], 1.3 * r_moon)

    def band(a, b):
        w = ((d[None] >= edge[:, None] + a) & (d[None] < edge[:, None] + b) & ok).astype(np.float32)[..., None]
        return (pol * w).sum(1) / np.maximum(w.sum(1), 1e-6)
    even = lambda v, k: gaussian_filter1d(median_filter(v, size=(max(3, int(k * n / 360)) | 1, 1), mode="wrap"),  # noqa: E731
                                          0.3 * n / 360, axis=0, mode="wrap")
    base, far = even(band(FILL_FROM, FILL_FROM + 4), 1.5), even(band(FILL_FROM + 4, FILL_FROM + 8), 4.0)
    rate = np.log(np.maximum(im.luminance(even(band(FILL_FROM, FILL_FROM + 4), 4.0)[None])[0], 1e-9) /
                  np.maximum(im.luminance(far[None])[0], 1e-9)) / 4.0
    rate = np.clip(rate, 0.0, 0.05)
    yy, xx = np.nonzero(np.hypot(*(np.indices(good.shape, np.float32)[::-1] - np.float32([[[centre[0]]], [[centre[1]]]]))) < 1.3 * r_moon + 8)
    r = np.hypot(xx - centre[0], yy - centre[1])
    a = np.arctan2(yy - centre[1], xx - centre[0]) % (2 * np.pi) * n / (2 * np.pi)
    at = lambda v: np.interp(a, np.arange(n + 1), np.append(v, v[0]))  # noqa: E731
    start = at(edge) + FILL_FROM
    use = np.clip(start - r, 0, 1)[:, None]
    fill = np.stack([at(base[:, c]) for c in range(3)], -1) * np.exp(at(rate) * np.clip(start + 2 - r, 0, 0.15 * r_moon))[:, None]
    out = pic.astype(np.float32).copy()
    out[yy, xx] = (1 - use) * out[yy, xx] + use * fill
    return out


def filled_ring(hole: np.ndarray) -> np.ndarray:
    """Where fill_inward draws the corona, for the fade that shows it: the ring no photograph shows (hole) and the
    last photographed pixels round it, whose noise would otherwise fade them to a dark line at the Moon's edge."""
    k = 2 * int(math.ceil(FILL_FROM)) + 1
    return cv2.dilate(hole.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))) > 0


def corona_layer(hdr_v: np.ndarray, hs: dict, centre, r_sun: float, r_moon: float) -> dict:
    """The HDR corona as a picture for every frame (BGR 0..255), and the brightness of white and of the Sun."""
    H, W = hdr_v.shape[:2]
    lum = im.luminance(hdr_v)
    hv = cv2.erode((lum > 0).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    rr = rd.radius_map((H, W), centre).astype(np.float32)
    params = rd.natural_params(hdr_v, hv, hs, centre, r_moon)
    qm = rd.quality_map(lum, hv, r_moon, hs, center=centre)
    alpha = taper(hv & (qm["quality"] > 0.4), centre, r_sun) * rd._smooth01(qm["alpha"] * 2)
    # next to the Sun the Moon can uncover places no photograph shows: the nearest corona fills them
    hole = ~hv & (rr < 1.25 * r_moon)
    filled = fill_inward(hdr_v, hv, centre, r_moon) if hole.any() and hv.any() else hdr_v.copy()
    alpha = np.where(filled_ring(hole), 1.0, alpha).astype(np.float32)
    # (the tone curve treats what lies nearer than the Moon's edge differently, with a step there: past it all round)
    pic = rd.apply_natural(filled, params, np.maximum(rr, r_moon + 1)) * alpha[..., None]
    ring = hv & (rr > 1.07 * r_sun) & (rr < 1.13 * r_sun)
    near = float(np.median(lum[ring])) if ring.any() else float(np.median(lum[hv]))
    noise = np.random.default_rng(1).uniform(0.0, 1.0, (H, W, 1)).astype(np.float32)
    return {"picture": np.clip(pic, 0, 1)[..., ::-1].astype(np.float32) * 255, "dither": np.where(pic.max(-1, keepdims=True) > 0, noise, 0.5 * noise + 0.25),
            "white": float(params["lmax"]), "glare_white": 7 * float(params["lmax"]), "sun": near / CORONA_AT_1_1, "near": near}


def taper(good: np.ndarray, centre, r_sun: float) -> np.ndarray:
    """How strongly the corona is shown: full next to the Sun, less further out, gone where the data ends in that
    direction. The end follows the data smoothly, so a straight edge of the camera's frame doesn't show as one."""
    from scipy.ndimage import gaussian_filter1d, minimum_filter1d
    H, W = good.shape
    ang = np.radians(np.arange(0, 360, 0.5))
    d = np.arange(1.15 * r_sun, math.hypot(H, W) / 2, 2.0)
    x = np.rint(centre[0] + np.outer(np.cos(ang), d)).astype(int)
    y = np.rint(centre[1] + np.outer(np.sin(ang), d)).astype(int)
    ok = (x >= 0) & (y >= 0) & (x < W) & (y < H)
    v = np.zeros(ok.shape, bool)
    v[ok] = good[y[ok], x[ok]]
    end = d[np.where(v.all(1), d.size - 1, np.argmin(v, axis=1))]
    end = gaussian_filter1d(minimum_filter1d(end, 25, mode="wrap"), 14, mode="wrap")
    yy, xx = np.indices((H, W), np.float32)
    rr, pa = cv2.cartToPolar(xx - centre[0], yy - centre[1], angleInDegrees=True)
    e = np.interp(pa.ravel(), np.arange(0, 360.5, 0.5), np.append(end, end[0])).reshape(H, W)
    u = np.clip((rr - 1.05 * r_sun) / np.maximum(e - 1.05 * r_sun, 1), 0, 1)
    return ((1 - u) ** 1.3 * (1 + 0.6 * u)).clip(0, 1).astype(np.float32)


def contact_shots(contact, cal, view, utc, r_sun_sp: float, requested: int = 0, rep=None) -> list[dict]:
    """The contact photographs with the Moon found in them, as measure_glare wants them."""
    from .hdr import _f
    from .contacts import contact_moons, contact_pictures
    got = list(zip(contact, contact_pictures(contact, cal, requested, rep), strict=True))
    got = [(r, p) for r, p in got if p is not None]
    if not got:
        return []
    size = []
    for r, (_p, f) in got:
        c = lunarlimb.circumstances(utc(r), view.site["lat"], view.site["lon"], view.site["h"])
        size.append(r_sun_sp * c["sd_moon_deg"] / c["sd_sun_deg"] / f)
    t0 = utc(got[0][0])
    moons = contact_moons([p for _r, (p, _f_) in got], [(utc(r) - t0).total_seconds() for r, _p in got], size)
    out = []
    for (r, (pic, _f2)), m in zip(got, moons, strict=True):
        if m is None:
            continue
        t = utc(r)
        out.append({"t": t, "pic": pic / (_f(r["exposure_s"]) * _f(r["iso"], 100) / 100.0), "seen": pic < 0.9 * pic.max(),
                    "moon": m, "north": np.linalg.inv(display_matrix(view.cam, t, "north", 0.0))})
        # `seen`: a picture without anything saturated only loses its brightest few pixels to this
    return out


def hdr_unit(shots: list[dict], hdr_v: np.ndarray, sky: Sky) -> float | None:
    """The factor from the contact photographs' brightness to the HDR's: the corona 1.1 to 1.5 Moon radii out, in the
    photographs with the least glare."""
    lum = im.luminance(hdr_v)
    found = []
    for s in shots:
        c = sky.at(s["t"])
        r_v = c["sd_moon_deg"] * ARCSEC * c["scale"]
        z = s["moon"][2] / r_v                                       # picture px per video px
        m = s["north"] @ np.linalg.inv(np.stack([sky.to_video(s["t"], 270.0), -sky.to_video(s["t"], 0.0)], 1)) * z
        moon_v = np.array(sky.view.c) + c["moon"]
        a = np.hstack([m, (np.array(s["moon"][:2]) - m @ moon_v)[:, None]]).astype(np.float32)
        size = (hdr_v.shape[1], hdr_v.shape[0])
        pic = cv2.warpAffine(s["pic"].astype(np.float32), a, size, flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderValue=0)
        rr = rd.radius_map(lum.shape, moon_v) / r_v
        ring = (rr > 1.1) & (rr < 1.5) & (lum > 0) & (pic > 0)
        face = rr < 0.8
        if ring.sum() > 500:
            found.append((float(np.median(pic[face])) / float(np.median(pic[ring])), float(np.median(lum[ring] / pic[ring]))))
    if not found:
        return None
    found.sort()
    return float(np.median([k for _glare, k in found[:5]]))


def contacts_now(view, contacts: dict, etype: str) -> dict:
    """The contacts with the Moon's real place and limb."""
    site = (view.site["lat"], view.site["lon"], view.site["h"])
    day = contacts["C1"] - dt.timedelta(hours=6)
    mean = lunarlimb.sm.local_circumstances(day, *site, hours=24)
    exact = lunarlimb.contacts(day, *site, mean=mean)
    out = {"max": exact["max"], "C2": None, "C3": None}
    late = (exact["max"] - mean["max"]).total_seconds()              # the outer contacts move with the middle
    for k in ("C1", "C4"):
        out[k] = mean[k] + dt.timedelta(seconds=late)
    if etype != "partial":
        out["C2"], out["C3"] = exact["C2"], exact["C3"]
    return out


def prepare(ctx: dict, ts: dict, hs: dict, out: Path, rep):
    """The video, ready to be drawn and written (timelapse.Video), or None when it can't be made. ctx: what
    run_timelapse worked out (see its call)."""
    from .timelapse import Video, VideoSink
    view, etype, contacts = ctx["view"], ctx["etype"], ctx["contacts"]
    k, why = _real_contacts(ctx)
    if why:
        rep.warning(f"timelapse: {why}")
        return None
    # the camera's clock was set by the middle of totality as the smooth Moon has it: now the real one's
    clock = 0.0
    if k["C2"] and contacts.get("C2") and contacts.get("C3"):
        clock = ((k["C2"] - contacts["C2"]) + (k["C3"] - contacts["C3"])).total_seconds() / 2
    sky = Sky(view, k, clock)
    glare, corona, seen = None, None, {"clock_s": 0.0, "spread": None, "scatter": None, "used": 0}
    H, W = int(ts["height"]), int(ts["width"])
    if etype == "total":
        glare, corona, seen = _totality_light(ctx, hs, sky, clock, rep)
        clock += seen["clock_s"]
    rep.info("contacts with the Moon's real limb: " + ", ".join(f"{n} {view.local(k[n]):%H:%M:%S}" for n in ("C1", "C2", "C3", "C4") if k[n]))
    photos = [t + dt.timedelta(seconds=clock) for t in ctx["photos"]]
    off_on = filter_times(k, [ctx["utc"](r) + dt.timedelta(seconds=clock) for r in ctx["contact"]]) if etype == "total" else None
    scene = Scene((W, H), sky, sharp_limb(ctx["sun"], view.r_out), ctx["colour"], corona, glare)
    fps = int(ts["fps"])
    frames = schedule(k, fps, float(ts["realtime_partial_speed"]), float(ts["realtime_pad_s"]))
    said = {"contacts_utc": {a: b.isoformat(timespec="milliseconds") if b else None for a, b in k.items()},
            "clock_moved_s": round(clock, 2), "glare": {"photographs": seen["used"], "scatter": seen["scatter"]}}

    def write(tick):
        path = _layout.beside(out, "eclipse_realtime.mp4", True)
        sink = VideoSink(path, (W, H), fps, None, 0, 1, _layout.beside(out, "frames_realtime") if ts["frame_images"] else None)
        n = _write(scene, sky, frames, Photos(photos), photos, off_on, sink, view, etype, ts["overlay"], fps, tick)
        sink.close()
        real = [s for _t, s in frames if s <= 1.0001]
        report = {"frames": len(frames), "seconds": round(len(frames) / fps, 1), "real_time_seconds": round(len(real) / fps, 1),
                  "interpolated_frames": n["interpolated"], "photographed_moments": n["photo"], "codec": sink.codec, **said}
        return [str(path)], report, (
            f"realtime: {len(frames)} frames ({len(frames) / fps / 60:.1f} min), {report['real_time_seconds']:.0f} s of it in real "
            f"time; {n['interpolated']} frames interpolated and marked; MP4 {sink.codec}")
    return Video("realtime", len(frames), write)


def _real_contacts(ctx: dict) -> tuple[dict | None, str]:
    """(the contacts with the Moon's real limb, "") for the video, or (None, why it can't be made)."""
    view, etype, contacts = ctx["view"], ctx["etype"], ctx["contacts"]
    if not (view.site and view.cam and contacts.get("C1") and contacts.get("C4")):
        return None, "the real-time video needs the observing site and the camera's clock; it is left out"
    if etype == "total" and ctx["hdr"] is None:
        return None, "the real-time video needs the HDR corona; it is left out"
    k = contacts_now(view, contacts, etype)
    if etype != "partial" and not (k["C2"] and k["C3"]):
        return None, ("from this site the Moon's real limb never lets totality (or a whole ring) begin; "
                      "the real-time video is left out")
    return k, ""


def _totality_light(ctx: dict, hs: dict, sky, clock: float, rep) -> tuple:
    """What a total eclipse's video draws around the Sun: (the glare, the corona, what the contact photographs
    said of the glare and the camera's clock)."""
    view = ctx["view"]
    shots = contact_shots(ctx["contact"], ctx["cal"], view, lambda r: ctx["utc"](r) + dt.timedelta(seconds=clock),
                          ctx["r_sun_sp"], hs.get("workers", 0), rep)
    seen = measure_glare(shots, sky)
    c = sky.at(sky.contacts["max"])
    corona = corona_layer(ctx["hdr"], hs, view.c, view.r_out, c["sd_moon_deg"] * ARCSEC * c["scale"])
    unit = hdr_unit(shots, ctx["hdr"], sky) if seen["spread"] is not None else None
    glare = Glare(None if unit is None else seen["spread"] * unit, corona["near"])
    rep.info("glare measured on " + f"{seen['used']} contact photographs; they set the clock {seen['clock_s']:+.1f} s" if unit is not None
             else "too few contact photographs to measure their glare: a typical one is drawn")
    return glare, corona, seen


def _open(t, off_on) -> float:
    """How far the solar filter is off at t: 0 on, 1 off, between them while the pictures dissolve."""
    if off_on is None:
        return 0.0
    a, b = off_on
    half = dt.timedelta(seconds=FILTER_S / 2)
    return min(max((t - (a - half)) / (2 * half), 0), 1) * min(max(((b + half) - t) / (2 * half), 0), 1)


def _light(scene, t, open_: float):
    """The scene at t with the filter this far off (_open)."""
    if open_ <= 0:
        return scene.filtered(t)
    if open_ >= 1:
        return scene.open(t)
    return cv2.addWeighted(scene.filtered(t), 1 - open_, scene.open(t), open_, 0)


def _speed_text(speed: float, off_on, open_: float) -> str:
    """The video's label for its speed and, at a total eclipse, the solar filter."""
    text = "Real time" if speed < 1.05 else f"{speed:.0f}x speed"
    if off_on is None:
        return text
    return text + (", without solar filter" if open_ >= 0.5 else ", through a solar filter")


def _write(scene, sky, frames, says: Photos, photos, off_on, sink, view, etype, overlay, fps, tick) -> dict:
    """Draw every frame, or the last one again while nothing on it changes, and hand it to the video."""
    k = sky.contacts
    t0, t1 = frames[0][0], frames[-1][0]
    span = (t1 - t0).total_seconds()
    at = lambda t: (t - t0).total_seconds() / span                   # noqa: E731  (place on the eclipse's line)
    ticks = sorted({round(at(t), 3) for t in photos if t0 <= t <= t1})
    marks = [(n, at(k[n])) for n in ("C1", "C2", "C3", "C4") if k.get(n)]
    count = {"interpolated": 0, "photo": 0}
    drawn = base = last = None
    for t, speed in frames:
        open_ = _open(t, off_on)
        # Close to the contacts the light changes from frame to frame; elsewhere only the Moon drifts
        busy = speed > 1.001 or 0 < open_ < 1 or any(k.get(n) and abs((t - k[n]).total_seconds()) < 16 for n in ("C2", "C3"))
        key = ("t", t) if busy else ("still", int((t - t0).total_seconds() / STILL_S))
        if key != drawn:
            base = _light(scene, t, open_)
            drawn = key
        photo = says.say(t, speed / fps)
        count["photo" if photo[0] else "interpolated"] += 1
        info = {"time": view.local(t).strftime("%H:%M:%S"), "phase": phase_text(sky, t, sky.at(t), etype, open_ < 0.5), "photo": photo,
                "speed": _speed_text(speed, off_on, open_),
                "ticks": ticks, "marks": marks, "now": at(t)}
        words = (key, info["time"], info["phase"], info["speed"], photo)
        if words != last or busy:
            shown = draw_text(base.copy(), sky, info, overlay)
            last = words
        sink.write(shown)
        tick()
    return count
