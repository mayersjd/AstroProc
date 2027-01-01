"""Stage 4: partial-phase composites.

  1. Clock: the camera's clock is set from the totality frames: their middle
     is matched to mid-totality computed for the observing site. It is then
     refined from the partial phases themselves (the Sun-Moon separation
     measured in each phase against the ephemeris).
  2. Phases: evenly spaced times between first contact and totality, and
     between totality and last contact. Around each, the frames within a
     short window are aligned on the Sun's disc and stacked (the partial
     frames are dim through the solar filter).
  3. Discs: the Sun's and the Moon's limbs are fitted in each stack (disks.py).
  4. Orientation: the direction from the Sun to the Moon measured in the
     images is compared with the ephemeris position angle, which gives the
     camera's angle on the sky (and whether the image is mirrored). Each
     phase is then turned so the zenith is up, as it looked at that moment
     (or north up, or left as the camera saw it).
  5. Layouts:
       sky  the suns follow the Sun's real track across the sky as seen from
            the site (altitude/azimuth), evenly spaced along it, totality in
            the middle
       arc  the suns on an arc around the totality corona, in time order
  The HDR corona (natural look) from stage 3 sits at totality.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import math
from pathlib import Path

import cv2
import numpy as np

from astrocore import layout as _layout
from astrocore import disks
from astrocore import cvfiles
from astrocore import sunmoon as ephem
from astrocore.phaseshift import phase_correlate
from . import imaging as im
from . import smallfit as SF
from .clockzone import camera_zone_hours, known_zone_hours, label_zone_hours, zone_text
from astrocore.events import Reporter
from astrocore.values import to_float as _to_float
from .sessions import resolve_calibration, resolve_hdr, resolve_ring
from .workers import count as worker_count
from .workers import pool as worker_pool
from .workers import sensor_pixels

COLOURS = {"orange": (1.0, 0.60, 0.16), "yellow": (1.0, 0.86, 0.45), "white": (1.0, 1.0, 1.0)}


def _cam_time(ts: str) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None


def local_time(t_utc: dt.datetime, gen: dict, zone_h: float) -> dt.datetime:
    """Local clock time for labels: general.timezone (an IANA name, daylight saving included, or an offset) if set and
    known, else UTC + zone_h (the camera clock's zone)."""
    known = known_zone_hours(gen, t_utc)
    return (t_utc + dt.timedelta(hours=zone_h if known is None else known)).replace(tzinfo=None)


def _as_utc(naive: dt.datetime, offset: dt.timedelta) -> dt.datetime:
    """Camera clock reading -> true UTC, where offset = camera reading - true UTC."""
    return (naive - offset).replace(tzinfo=dt.timezone.utc)


# --------------------------------------------------------------------------- stacking one phase

def _drawn_crescent(shape, sun, r: float, moon) -> np.ndarray:
    """The Sun drawn at sun (x, y) with radius r and a limb-darkened disc, the Moon (x and y from the Sun's
    centre, radius) cut out of it: what a frame of that moment shows."""
    yy, xx = np.indices(shape, dtype=np.float32)
    ds = np.hypot(xx - sun[0], yy - sun[1])
    disc = 1 - LIMB_DARKENING * (1 - np.sqrt(np.clip(1 - (ds / r) ** 2, 0, 1)))
    dm = np.hypot(xx - sun[0] - moon[0], yy - sun[1] - moon[1])
    return (disc * np.clip(r - ds + 0.5, 0, 1) * np.clip(dm - moon[2] + 0.5, 0, 1)).astype(np.float32)


def _refine_sun(sm: np.ndarray, at: np.ndarray, r: float, moon, blur: float) -> np.ndarray | None:
    """The Sun's centre to a fraction of a pixel, from a start within a few pixels: the drawn crescent fitted to
    the frame by least squares for its shift, its brightness and a brightness slope across it (thin cloud)."""
    start = at
    for _ in range(8):
        d = cv2.GaussianBlur(_drawn_crescent(sm.shape, at, r, moon), (0, 0), blur)
        y0, x0 = max(0, int(at[1] - 1.2 * r)), max(0, int(at[0] - 1.2 * r))
        box = (slice(y0, int(at[1] + 1.2 * r) + 2), slice(x0, int(at[0] + 1.2 * r) + 2))
        gy, gx = np.gradient(d[box])
        d_, v = d[box].ravel(), sm[box].ravel()
        yy, xx = np.indices(gx.shape, dtype=np.float32)
        u, w = (xx.ravel() + x0 - at[0]) / r, (yy.ravel() + y0 - at[1]) / r
        a = np.stack([d_, np.ones_like(d_), gx.ravel(), gy.ravel(), d_ * u, d_ * w], axis=1).astype(np.float64)
        co = np.linalg.lstsq(a.T @ a, a.T @ v.astype(np.float64), rcond=None)[0]
        if co[0] <= 0:
            return None
        step = np.clip(-co[2:4] / co[0], -1.0, 1.0)
        at = at + step
        if math.hypot(*(at - start)) > 4.0:
            return None
        if math.hypot(*step) < 0.005:
            break
    return at


def _sun_in_frame(lum: np.ndarray, r_sun: float, moon) -> tuple[float, float] | None:
    """The Sun's centre in one frame, from a drawn crescent whose Moon is where it was at that moment (moon: x
    and y from the Sun's centre, and radius, px): found by phase correlation, then placed by least squares.
    None when they don't match.

    Frames lined up with one another instead follow the Moon: its edge is sharper than the Sun's limb and has
    more contrast, so a stack was sharp on the moving Moon and smeared on the Sun (#1078)."""
    f = max(1, min(4, int(r_sun / 25)))
    h, w = lum.shape[0] // f * f, lum.shape[1] // f * f
    sm = cv2.resize(cv2.GaussianBlur(lum[:h, :w], (0, 0), min(3.0, r_sun / 10.0)), (w // f, h // f),
                    interpolation=cv2.INTER_AREA)
    sm = sm - float(np.median(sm))
    win = cv2.createHanningWindow((sm.shape[1], sm.shape[0]), cv2.CV_32F)
    r, m = r_sun / f, [v / f for v in moon]
    blur = max(0.6, min(3.0, r_sun / 10.0) / f)
    at, resp = np.array([(sm.shape[1] - 1) / 2, (sm.shape[0] - 1) / 2]), 0.0
    for _ in range(2):                   # drawn in the middle first, then where it was found
        step, resp = phase_correlate(cv2.GaussianBlur(_drawn_crescent(sm.shape, at, r, m), (0, 0), blur), sm, win)
        at = at + step
    if resp < 0.05 or math.hypot(*step) > 2.0:
        return None
    at = _refine_sun(sm, at, r, m, blur)
    if at is None:
        return None
    return float(at[0] * f + (f - 1) / 2), float(at[1] * f + (f - 1) / 2)


def _sun_seen(shape, moon: dict, moon_w: list[tuple], edge: float = 3.0) -> np.ndarray:
    """For each pixel of a stack lined up on the Sun, the share of its frames (by weight) in which the Moon didn't
    cover it. moon: the Moon at the stack's middle (cx, cy, r); moon_w: each frame's Moon (x and y from the Sun's
    centre, radius) and weight; edge: how soft the Moon's edge is (px)."""
    pos = np.array([m[:2] for m, _w in moon_w], np.float64)
    pos = pos - (pos.min(axis=0) + pos.max(axis=0)) / 2 + [moon["cx"], moon["cy"]]
    yy, xx = np.indices(shape, dtype=np.float32)
    seen = np.zeros(shape, np.float32)
    for (x, y), (_m, w) in zip(pos, moon_w, strict=True):
        seen += np.float32(w) * np.clip((np.hypot(xx - np.float32(x), yy - np.float32(y)) - moon["r"]) / edge + 0.5, 0, 1)
    return seen / np.float32(sum(w for _m, w in moon_w))


def _refine_moon(lum: np.ndarray, fit: dict, moon_w: list[tuple]) -> None:
    """The fitted Moon placed to a fraction of a pixel in a stack lined up on the Sun: a drawn crescent, with the
    Moon's motion during the stack in it, fitted by least squares for the Moon's shift, the brightness and a
    brightness slope. It uses the whole disc, where the edge fit has only the smeared edge. Changes fit["moon"],
    unless the two are more than MOON_REFINE_MAX of the Sun's radius apart."""
    s, m = fit["sun"], fit["moon"]
    f = max(1, int(s["r"] / 150))                                    # a large disc's fit needs no full resolution
    h, w = lum.shape[0] // f * f, lum.shape[1] // f * f
    sm = cv2.resize(lum[:h, :w], (w // f, h // f), interpolation=cv2.INTER_AREA)
    small = lambda c: ((c[0] - (f - 1) / 2) / f, (c[1] - (f - 1) / 2) / f)       # noqa: E731
    sun, r = small((s["cx"], s["cy"])), s["r"] / f
    path = [((q[0] / f, q[1] / f, q[2] / f), wt) for q, wt in moon_w]
    disc = _drawn_crescent(sm.shape, sun, r, (9e9, 0.0, 1.0))
    yy, xx = np.indices(sm.shape, dtype=np.float32)
    u, v = (xx - sun[0]) / r, (yy - sun[1]) / r
    sel = np.hypot(u, v) < 1.1
    at = start = np.array(small((m["cx"], m["cy"])))

    def drawn(c):
        return cv2.GaussianBlur(disc * _sun_seen(sm.shape, {"cx": c[0], "cy": c[1], "r": m["r"] / f}, path,
                                                 edge=1.0), (0, 0), 0.8)[sel]
    for _ in range(10):
        d = drawn(at)
        gx, gy = (drawn(at + e) - drawn(at - e) for e in (np.array([0.5, 0.0]), np.array([0.0, 0.5])))
        a = np.stack([d, np.ones_like(d), gx, gy, d * u[sel], d * v[sel]], axis=1).astype(np.float64)
        co = np.linalg.lstsq(a.T @ a, a.T @ sm[sel].astype(np.float64), rcond=None)[0]
        if co[0] <= 0:
            return
        step = np.clip(co[2:4] / co[0], -2.0, 2.0)
        at = at + step
        if math.hypot(*(at - start)) > MOON_REFINE_MAX * r:
            return
        if math.hypot(*step) < 0.005:
            break
    m["cx"], m["cy"] = float(at[0] * f + (f - 1) / 2), float(at[1] * f + (f - 1) / 2)


def _uncover(stack: np.ndarray, fit: dict, moon_w: list[tuple]) -> np.ndarray:
    """Take the Moon's motion out of a stack lined up on the Sun. Near the Moon's edge a pixel showed the Sun in
    some frames and the Moon in others, so the stack darkens gradually over the distance the Moon moved. Dividing by
    the share of the frames (by weight) that saw the Sun there gives the Sun its full brightness up to the Moon's
    edge at the stack's middle, where that share is a half."""
    pos = np.array([m[:2] for m, _w in moon_w], np.float64)
    if np.ptp(pos, axis=0).max() < 1.0:
        return stack
    s, m = fit["sun"], fit["moon"]
    seen = _sun_seen(stack.shape[:2], m, moon_w)
    yy, xx = np.indices(stack.shape[:2], dtype=np.float32)
    inside = np.hypot(xx - s["cx"], yy - s["cy"]) < 1.02 * s["r"]
    base = np.median(stack[np.hypot(xx - s["cx"], yy - s["cy"]) > 1.05 * s["r"]], axis=0).astype(np.float32)   # sky
    k = np.where(inside & (seen < 1), 1 / np.maximum(seen, 0.4), 1.0).astype(np.float32)[..., None]
    return (stack - base) * k + base


def _stack_phase(args) -> dict:
    """Load the frames of one phase, align them on the Sun and stack them.

    Frames are aligned by phase correlation of the smoothed, downsampled image
    (the whole bright disc or crescent), which works even when single frames
    are too faint to fit (thin cloud); the discs are fitted on the stack.
    When the Moon's place in each frame is known (a last argument: x and y from
    the Sun's centre and radius, px, per frame), each is aligned on the Sun by a
    drawn crescent of its own moment instead (_sun_in_frame).
    Each frame is scaled to the first one's brightness (haze changes).
    """
    idx, rows, cal, r_sun, moon_ratio, half, *more = args
    moons = more[0] if more and more[0] else [None] * len(rows)
    ref, num, den = None, None, None
    used, times, notes, moon_w = [], [], [], []
    for row, moon in zip(rows, moons, strict=True):
        name = Path(row["path"]).name
        fr, why = _phase_frame(row, cal)
        if fr is None:
            notes.append(f"{name}: {why}")
            continue
        sun = _sun_in_frame(fr["lum"], r_sun, moon) if moon is not None else None
        h, w = fr["lum"].shape
        if ref is None:
            if moon is not None and sun is None:
                notes.append(f"{name}: the Sun not found; skipped")
                continue
            win = cv2.createHanningWindow((fr["small"].shape[1], fr["small"].shape[0]), cv2.CV_32F)
            ref = {"sm": (fr["small"] * win).astype(np.float32), "lvl": fr["level"], "win": win, "shape": (h, w),
                   "sun": sun}
            num, den = np.zeros((h, w, 3), np.float32), np.zeros((h, w), np.float32)
            dx = dy = 0.0
        elif (h, w) != ref["shape"]:
            continue
        else:
            dx, dy, resp = _frame_shift(ref, fr, moon, sun)
            if resp < 0.05:
                notes.append(f"{name}: alignment uncertain ({resp:.2f}); skipped")
                continue
        sc = float(np.clip(fr["level"] / ref["lvl"], 0.2, 5.0))
        m = np.array([[1, 0, dx], [0, 1, dy]], np.float32)       # reference coords -> this frame
        flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
        rw = cv2.warpAffine(fr["rgb"], m, (w, h), flags=flags)
        gw = cv2.warpAffine(fr["good"], m, (w, h), flags=flags) > 0.999
        wt = float(row["exposure_s"]) / sc * gw                  # weight ~ signal (exposure, haze)
        num += wt[..., None] * rw / sc
        den += wt
        used.append(name)
        times.append(row["_cam"])
        moon_w.append((moon, float(row["exposure_s"]) / sc))
    if not used:
        return {"idx": idx, "ok": False, "notes": notes}
    full = np.where(den[..., None] > 0, num / np.maximum(den, 1e-12)[..., None], 0).astype(np.float32)
    del num, den
    f = _fit_stack(im.luminance(full), r_sun, moon_ratio)
    if not f["ok"]:
        return {"idx": idx, "ok": False, "notes": notes + [f"stack: {f.get('reason')}"], "frames": used}
    stack = _crop_on_sun(full, f, half)
    if f.get("moon") is not None and moon_w[0][0] is not None:
        _refine_moon(im.luminance(stack), f, moon_w)
        stack = _uncover(stack, f, moon_w)
    return {"idx": idx, "ok": True, "stack": stack, "fit": f, "frames": used,
            "cam_time": min(times) + (max(times) - min(times)) / 2, "notes": notes}


ALIGN_DS = 4               # frames are lined up on pictures this many times smaller


def _phase_frame(row: dict, cal) -> tuple[dict | None, str]:
    """One frame of a phase for _stack_phase: its picture (per second of exposure), where its pixels are good, its
    luminance, a smoothed small copy to line it up by and its brightness; or (None, why it is left out)."""
    from .hdr import load_calibrated
    try:
        img, bad, meta = load_calibrated(row["path"], int(row["iso"]), float(row["exposure_s"]), cal)
    except Exception as e:  # noqa: BLE001 - an unreadable frame is skipped
        return None, f"read error {e}"
    rgb = (im.superpixel_rgb(img, meta["cfa"]) / max(float(row["exposure_s"]), 1e-9)).astype(np.float32)
    good = (~im.mask_to_rgb_grid(bad, full=False)[:rgb.shape[0], :rgb.shape[1]]).astype(np.float32)
    lum = im.luminance(rgb)
    h, w = lum.shape
    small = cv2.resize(cv2.GaussianBlur(lum, (0, 0), 3.0), (w // ALIGN_DS, h // ALIGN_DS), interpolation=cv2.INTER_AREA)
    small = small - float(np.median(small))
    level = float(np.percentile(small, 99.5))
    if level <= 0:
        return None, "no signal"
    return {"rgb": rgb, "good": good, "lum": lum, "small": small, "level": level}, ""


def _frame_shift(ref: dict, fr: dict, moon, sun) -> tuple[float, float, float]:
    """A frame's shift from the phase's first one (px), and how sure it is (0 to 1): by the Sun found in it where
    the Moon's place is known, else by phase correlation."""
    if moon is None:
        (dx, dy), resp = phase_correlate(ref["sm"], (fr["small"] * ref["win"]).astype(np.float32))
        return dx * ALIGN_DS, dy * ALIGN_DS, resp
    if sun is None:
        return 0.0, 0.0, 0.0
    return sun[0] - ref["sun"][0], sun[1] - ref["sun"][1], 1.0


def _fit_stack(lum: np.ndarray, r_sun: float, moon_ratio) -> dict:
    """The discs fitted on a phase's stack: with more smoothing where it is faint, and whole where the Sun is
    small (smallfit.py, #318)."""
    f = {"ok": False}
    for smooth in smoothings(r_sun):
        f = disks.fit_discs(lum, r_sun=r_sun, moon_ratio=moon_ratio, smooth=smooth)
        if f["ok"]:
            break
    if f["ok"] and 2 * r_sun < SF.SMALL_R_PX and f.get("moon"):
        g = SF.refine(lum, f)
        if g["ok"]:
            f["sun"].update(g["sun"])
            f["moon"].update(g["moon"])
    return f


def _crop_on_sun(full: np.ndarray, f: dict, half: int) -> np.ndarray:
    """The stack cropped to 2 x half px with the Sun in its middle; the fit f is moved to the crop's coordinates."""
    s, mo = f["sun"], f.get("moon")
    m = np.array([[1, 0, s["cx"] - half], [0, 1, s["cy"] - half]], np.float32)
    stack = cv2.warpAffine(full, m, (2 * half, 2 * half), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    if mo is not None:
        mo["cx"] += half - s["cx"]
        mo["cy"] += half - s["cy"]
    s["cx"], s["cy"] = float(half), float(half)
    return stack


MOON_REFINE_MAX = 0.06     # the whole-disc fit may move the Moon this far from the edge fit (Sun radii)
DARK_NOISE = 0.02          # a phase with no known Moon has its dark side cleaned when the noise is over this part
                           # of the Sun's brightness
MOON_MAX_ANGLE_DEG = 3.0   # the Moon is placed from the ephemeris only with the camera's angle known this well
FIRST_STACK_FRAMES = 25   # a phase's first stack, for its discs: more would only smear the Moon further
PHASE_SNR = 100.0         # a phase is stacked from enough frames for this signal-to-noise, up to faint_max_frames
LIMB_DARKENING = 0.6       # of the drawn Sun that frames are lined up on (visible light, linear law)
MAX_ENLARGE = 2.5          # a phase is drawn at most this many times its own size ...
MIN_DISPLAY_R = 60.0       # ... but at least this radius (px), so its label stays readable


def display_radius(wanted: float, r_sun: float) -> float:
    """The Sun's radius in the composites: composite.disk_radius_px, unless the stacks' discs (r_sun, px) are so
    small (a short lens) that they would be enlarged more than MAX_ENLARGE times, which only blurs them."""
    return min(wanted, max(MIN_DISPLAY_R, MAX_ENLARGE * r_sun))


def smoothings(r_sun: float, steps=(1.5, 3.0, 5.0)) -> tuple[float, ...]:
    """The blurs (px) tried in turn when fitting the discs, more for faint stacks: up to a tenth of the Sun's
    radius (a 5 px blur on a 15 px disc, from a short lens, smears its Moon's edge away and pulls its limb in),
    each once."""
    cap = max(1.0, r_sun / 10.0)
    return tuple(dict.fromkeys(min(s, cap) for s in steps))


def _measure_radius(rows, cal, r_prior: float, n: int = 6) -> float | None:
    """The Sun's radius (superpixel units) from frames spread over the eclipse."""
    from .hdr import load_calibrated
    pick = [rows[int(i * (len(rows) - 1) / max(n - 1, 1))] for i in range(n)] if rows else []
    rs = []
    for row in pick:
        try:
            img, _bad, meta = load_calibrated(row["path"], int(row["iso"]), float(row["exposure_s"]), cal)
        except Exception:  # noqa: BLE001
            continue
        lum = im.luminance(im.superpixel_rgb(img, meta["cfa"]))
        f = disks.fit_discs(lum, r_sun_range=(0.85 * r_prior, 1.15 * r_prior), smooth=min(3.0, max(1.0, r_prior / 10.0)))
        if f["ok"] and f["sun"]["span_deg"] > 150:
            rs.append(f["sun"]["r"])
    return float(np.median(rs)) if rs else None


# --------------------------------------------------------------------------- geometry

def _angle_y_up(vx, vy_down) -> float:
    return math.degrees(math.atan2(-vy_down, vx))


def _wrap(a):
    return (a + 180.0) % 360.0 - 180.0


# Whether the image is mirrored (a diagonal or an erecting prism) is clear from the eclipse only
# when the wrong fit is both this many times and this many degrees worse than the right one. The
# Moon crossing near the Sun's centre (a central total or annular eclipse) moves along nearly a
# straight line through it, and a mirrored straight line looks like a turned one: there the two
# fits differ by a fraction of a degree, and the gear setup's Mirrored box decides instead.
MIRROR_RATIO = 3.0
MIRROR_MIN_DEG = 2.0


ALTAZ_RATIO = 0.7      # a fixed tripod (#317) is taken when its fit's residual is at most this times the drift's
ALTAZ_MIN_TURN = 3.0   # ...and the sky turned at least this many degrees between the phases


def _fit_angle(use: list[dict], mirrored: bool) -> dict:
    """The camera's angle psi from each phase's measured and predicted Moon direction, two ways:

      tracked   psi = a + b * hours (a mount following the sky; b, a slow field rotation from imperfect
                polar alignment, only when at least twice its standard error);
      altaz     psi = a - q (a + q mirrored): a fixed tripod, the camera level, so the sky turns in the
                picture with the parallactic angle q (#317). Tried when every phase has its q
                (p["q"]) and the sky turned at least ALTAZ_MIN_TURN degrees; used when its residual is
                at most ALTAZ_RATIO times the tracked fit's.
    """
    t0 = use[0]["t_utc"]
    hours, diffs = [], []
    for p in use:
        pa = math.radians(p["pa_sky"])
        dx, dy = -math.sin(pa), math.cos(pa)          # display: east is left
        if mirrored:
            dx = -dx
        sky_ang = math.degrees(math.atan2(dy, dx))
        img_ang = _angle_y_up(*p["moon_vec"])
        diffs.append(_wrap(img_ang - sky_ang))
        hours.append((p["t_utc"] - t0).total_seconds() / 3600)
    d = np.unwrap(np.radians(diffs))
    h = np.array(hours)
    a, b = float(np.mean(d)), 0.0
    if len(use) >= 4 and np.ptp(h) > 0.5:
        b1, a1 = np.polyfit(h, d, 1)
        s = math.sqrt(float(np.sum((d - (a1 + b1 * h)) ** 2)) / (len(h) - 2))
        se_b = s / math.sqrt(float(np.sum((h - h.mean()) ** 2)))
        if abs(b1) >= 2 * se_b:          # a drift beyond the scatter (a small disc's Moon directions scatter by a
            a, b = float(a1), float(b1)  # degree or so): else the angle is taken as steady
    res = np.degrees(d - (a + b * h))
    out = {"mirrored": mirrored, "psi0_deg": float(np.degrees(a)) % 360, "drift_deg_per_h": float(np.degrees(b)),
           "rms_deg": float(np.sqrt(np.mean(res ** 2))), "t0": t0,
           "residuals_deg": [round(float(x), 2) for x in res], "mount": "tracked"}
    if len(use) >= 4 and all(p.get("q") is not None for p in use):
        q = np.unwrap(np.radians([p["q"] for p in use]))
        if math.degrees(float(np.ptp(q))) >= ALTAZ_MIN_TURN:
            sign = 1.0 if mirrored else -1.0
            a2 = float(np.mean(d - sign * q))
            res2 = np.degrees(d - (a2 + sign * q))
            rms2 = float(np.sqrt(np.mean(res2 ** 2)))
            out["rms_tracked_deg"] = round(out["rms_deg"], 3)
            out["rms_altaz_deg"] = round(rms2, 3)
            if rms2 <= ALTAZ_RATIO * out["rms_deg"]:
                turn = math.degrees(sign * float(q[-1] - q[0])) / max(float(h[-1] - h[0]), 1e-9)
                out.update(psi0_deg=float(np.degrees(a2 + sign * q[0])) % 360, drift_deg_per_h=turn,
                           rms_deg=rms2, residuals_deg=[round(float(x), 2) for x in res2], mount="altaz",
                           q0_deg=float(math.degrees(q[0])))
    return out


def solve_camera_angle(phases: list[dict], setup_mirrored: bool | None = None, site: dict | None = None,
                       body: str = "sun") -> dict | None:
    """Camera angle psi (deg) with image_y_up_angle = psi + sky_display_angle (mirrored or not).

    Sky display: north up, east left (as seen). Fits psi = a + b * hours, so a
    slow field rotation (imperfect polar alignment) is allowed for, when the
    drift b is at least twice its standard error (else psi is steady).

    Both ways are fitted. The better one is used when it is clearly better (MIRROR_RATIO and
    MIRROR_MIN_DEG); otherwise the gear setup's mirrored flag decides (setup_mirrored; None: no
    setup, the better fit is used). result["mirroring"] says which and how clearly.

    With the site, a fixed tripod's turning sky is tried too (_fit_angle); the result then keeps the
    site and the body ("sun" or "moon") so that _psi_at can follow the parallactic angle.
    """
    use = [p for p in phases if p.get("moon_vec") is not None and p.get("pa_sky") is not None]
    if len(use) < 2:
        return None
    fits = {m: _fit_angle(use, m) for m in (False, True)}
    better = min(fits, key=lambda m: fits[m]["rms_deg"])
    good, bad = fits[better]["rms_deg"], fits[not better]["rms_deg"]
    clear = bad >= MIRROR_RATIO * good and bad - good >= MIRROR_MIN_DEG
    if clear:
        chosen, how = better, "measured"
    elif setup_mirrored is not None:
        chosen, how = bool(setup_mirrored), "gear setup"
    else:
        chosen, how = better, "better fit (unclear)"
    out = fits[chosen]
    out["mirroring"] = {"used": chosen, "from": how, "clear": clear, "measured": better if clear else None,
                        "setup_mirrored": setup_mirrored,
                        "rms_not_mirrored_deg": round(fits[False]["rms_deg"], 3),
                        "rms_mirrored_deg": round(fits[True]["rms_deg"], 3)}
    if out["mount"] == "altaz":
        if site is None:                  # no way to follow the sky's turn later: the tracked fit stands
            return {**_fit_angle([{k: v for k, v in p.items() if k != "q"} for p in use], chosen),
                    "mirroring": out["mirroring"]}
        out.update(site={k: site[k] for k in ("lat", "lon", "h")}, body=body)
    return out


def setup_mirrored(session_out: Path) -> bool | None:
    """The gear setup's Mirrored box (from gear.json), or None when no setup was matched."""
    from .gearcheck import read
    g = read(session_out)
    return bool(g.get("mirrored")) if g.get("setup") else None


def mirroring_text(cam: dict) -> str:
    """One line for the log: what the eclipse says about mirroring, and what was used."""
    mi = cam.get("mirroring") or {}
    fits = f"fit residual {mi.get('rms_not_mirrored_deg', 0):.2f} deg not mirrored, {mi.get('rms_mirrored_deg', 0):.2f} mirrored"
    if mi.get("from") == "measured":
        return f"the image is {'' if mi['used'] else 'not '}mirrored ({fits})"
    if mi.get("from") == "gear setup":
        return (f"the eclipse can't tell whether the image is mirrored ({fits}); the gear setup says it is"
                f"{'' if mi['used'] else ' not'}")
    return (f"the eclipse can't tell whether the image is mirrored ({fits}) and no gear setup says; "
            f"taken as {'' if mi.get('used') else 'not '}mirrored")


def parallactic(body: str, t_utc, site: dict) -> float:
    """The parallactic angle of the Sun or the Moon at the site, degrees."""
    if body == "moon":
        return ephem.moon_sky(t_utc, site["lat"], site["lon"], site["h"])["parallactic_deg"]
    return ephem.circumstances(t_utc, site["lat"], site["lon"], site["h"])["parallactic_deg"]


def _psi_at(cam: dict | None, t_utc) -> float:
    if cam is None:
        return 0.0
    if cam.get("mount") == "altaz":       # a fixed tripod: the sky turns with the parallactic angle (#317)
        dq = _wrap(parallactic(cam.get("body", "sun"), t_utc, cam["site"]) - cam["q0_deg"])
        return cam["psi0_deg"] + (dq if cam["mirrored"] else -dq)
    return cam["psi0_deg"] + cam["drift_deg_per_h"] * (t_utc - cam["t0"]).total_seconds() / 3600


def display_matrix(cam: dict | None, t_utc, mode: str, q_deg: float) -> np.ndarray:
    """2x2 matrix taking image vectors (x right, y down) to output vectors (x right, y down)."""
    f = np.diag([1.0, -1.0])                                   # y down <-> y up
    if mode == "camera" or cam is None:
        return np.eye(2)
    psi = math.radians(_psi_at(cam, t_utc))
    rot = lambda a: np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])  # noqa: E731
    to_sky = rot(-psi)                                          # image(y up) -> sky display
    if cam["mirrored"]:
        to_sky = np.diag([-1.0, 1.0]) @ to_sky
    extra = rot(-math.radians(q_deg)) if mode == "zenith" else np.eye(2)
    return f @ extra @ to_sky @ f


# --------------------------------------------------------------------------- clock

MIN_CLOCK_PHASES = 5     # phases with a usable Moon fit that a refinement of the clock needs


def solve_clock(phases: list[dict], site: dict, offset0: dt.timedelta, span_s: float = 240.0) -> tuple[dt.timedelta, float]:
    """Refine camera offset so the measured Sun-Moon separations match the ephemeris.

    Robust: phases far off at the starting offset (a wrong Moon fit) are left
    out, and the rest are combined with a Huber loss, so one bad fit cannot
    drag the clock (a squared loss let a single 0.06-radius outlier move it 15 s).
    A shift smaller than twice its own standard error (_clock_error_s) is not
    made: the starting offset stands. Nor is any shift from fewer than MIN_CLOCK_PHASES phases with
    a Moon fit (a short lens's 4 phases moved a right clock by 47 s on one platform, #318).
    """
    use = [p for p in phases if p.get("sep_rs") is not None]
    if len(use) < MIN_CLOCK_PHASES:
        return offset0, float("nan")

    def resid(ds):
        off = offset0 + dt.timedelta(seconds=ds)
        e = []
        for p in use:
            c = ephem.circumstances(_as_utc(p["cam_time"], off), site["lat"], site["lon"], site["h"])
            e.append(p["sep_rs"] - c["sep_deg"] / c["sd_sun_deg"])
        return np.array(e)

    # outliers: residual far beyond the others' spread at the best coarse offset
    grid = np.arange(-span_s, span_s + 1, 5.0)
    med_abs = [float(np.median(np.abs(resid(g)))) for g in grid]
    g0 = float(grid[int(np.argmin(med_abs))])
    r0 = resid(g0)
    mad = 1.4826 * float(np.median(np.abs(r0 - np.median(r0)))) + 1e-4
    keep = np.abs(r0 - np.median(r0)) < max(5 * mad, 0.02)
    for p, k in zip(use, keep, strict=True):
        p["clock_outlier"] = not bool(k)
    use = [p for p, k in zip(use, keep, strict=True) if k]
    if len(use) < MIN_CLOCK_PHASES:
        return offset0, float("nan")
    delta = 0.01

    def cost(ds):
        r = np.abs(resid(ds))
        return float(np.mean(np.where(r < delta, 0.5 * r * r, delta * (r - 0.5 * delta))))

    costs = [cost(g) for g in grid]
    g0 = float(grid[int(np.argmin(costs))])
    fine = np.arange(g0 - 6, g0 + 6.01, 0.5)
    cf = [cost(g) for g in fine]
    i = int(np.argmin(cf))
    best = float(fine[i])
    if 0 < i < len(fine) - 1:                                   # parabolic refinement
        y0, y1, y2 = cf[i - 1], cf[i], cf[i + 1]
        den = y0 - 2 * y1 + y2
        if den > 0:
            best += 0.5 * 0.5 * (y0 - y2) / den
    r_best = resid(best)
    rms = float(np.sqrt(np.mean(r_best ** 2)))
    if abs(best) < 2 * _clock_error_s(resid, best, rms, len(use)):
        best = 0.0                      # a shift within the Moon fits' own scatter: the starting clock stands
    return offset0 + dt.timedelta(seconds=best), rms


def _clock_error_s(resid, best: float, rms: float, n: int) -> float:
    """The standard error (s) of solve_clock's shift: the separations' scatter (rms, Sun radii) over how fast the
    separation changes (Sun radii per second, measured at the best shift), over the square root of the phases.
    On a small disc (a short lens) each Moon fit is a few tenths of a pixel off, which is tens of seconds of the
    Moon's motion, so a shift of a few seconds there is noise."""
    slope = (resid(best + 2.0) - resid(best - 2.0)) / 4.0
    rate = float(np.sqrt(np.mean(slope ** 2)))
    return float("inf") if rate <= 0 else rms / rate / math.sqrt(max(n, 1))


# --------------------------------------------------------------------------- rendering

def _least_sun(rows: list[dict]):
    """Camera time when the frames show the least Sun (greatest eclipse, partial only):
    vertex of a parabola through the lit area of the darkest frames."""
    pts = [(r["_cam"], _f(r.get("lit_area"), float("nan"))) for r in rows]
    pts = [(t, a) for t, a in pts if a == a and a > 0]
    if len(pts) < 5:
        return None
    t0 = pts[0][0]
    t = np.array([(x - t0).total_seconds() for x, _ in pts])
    a = np.array([y for _, y in pts])
    k = int(np.argmin(a))
    sel = np.abs(t - t[k]) <= max(1800.0, 0.25 * np.ptp(t))
    if sel.sum() >= 5:
        c = np.polyfit(t[sel], a[sel], 2)
        if c[0] > 0:
            tv = float(np.clip(-c[1] / (2 * c[0]), t[sel].min(), t[sel].max()))
            return t0 + dt.timedelta(seconds=tv)
    return pts[k][0]


_f = _to_float          # a number, or the default (nan) if it can't be read: astrocore.values


def _lit_part(lum: np.ndarray, sky: float, centre: float, outside: np.ndarray, r_sun: float) -> np.ndarray:
    """0..1 per pixel: 0 where the Sun's disc is dark, for a phase whose Moon isn't known. In a faint stack the
    dark side holds nothing but noise, which the display stretch would show as bright grain (#1066). Told from
    the blurred brightness: the Sun's limb is at least a third as bright as its middle, the Moon has no light.
    All 1 when the noise is too low to show."""
    noise = 1.4826 * float(np.median(np.abs(lum[outside] - sky))) if outside.any() else 0.0
    if noise < DARK_NOISE * centre:
        return np.ones_like(lum)
    blur = cv2.GaussianBlur(lum, (0, 0), max(1.0, r_sun / 60.0))
    x = np.clip(((blur - sky) / max(centre, 1e-12) - 0.08) / 0.12, 0, 1)
    return x * x * (3 - 2 * x)


def _phase_image(stack: np.ndarray, fit: dict, colour: str) -> np.ndarray:
    """Display-ready RGB (0..1) of one phase: limb-darkened disc, Moon black, sky black."""
    lum = im.luminance(stack)
    s, m = fit["sun"], fit.get("moon")
    h, w = lum.shape
    yy, xx = np.indices((h, w), dtype=np.float32)
    ds = np.hypot(xx - s["cx"], yy - s["cy"])
    alpha = np.clip(s["r"] - ds + 0.5, 0, 1)
    if m is not None:
        dm = np.hypot(xx - m["cx"], yy - m["cy"])
        alpha *= np.clip(dm - m["r"] + 0.5, 0, 1)
    outside = ds > 1.05 * s["r"]
    sky = float(np.median(lum[outside])) if outside.any() else 0.0
    core = (ds < 0.5 * s["r"]) & (alpha > 0.99)
    if not core.any():
        core = alpha > 0.99
    centre = float(np.percentile(lum[core], 90)) - sky if core.any() else 1.0
    if m is None:
        alpha *= _lit_part(lum, sky, centre, outside, s["r"])
    x = np.clip((lum - sky) / max(centre, 1e-12), 0, 1.2) * 0.95
    y = np.clip(x, 0, 1) ** (1 / 2.2) * alpha
    tint = np.array(COLOURS.get(colour, COLOURS["orange"]), np.float32)
    return (y[..., None] * tint).astype(np.float32)


def _place(canvas: np.ndarray, img: np.ndarray, centre_src, centre_dst, mat: np.ndarray, scale: float) -> None:
    """Warp img (rotated/mirrored by mat, scaled) so centre_src lands on centre_dst; lighten-blend."""
    a = mat * scale
    t = np.array(centre_dst, np.float64) - a @ np.array(centre_src, np.float64)
    m = np.hstack([a, t[:, None]]).astype(np.float32)
    src = img
    if scale < 0.8:                                             # avoid aliasing when shrinking
        src = cv2.GaussianBlur(img, (0, 0), 0.45 / scale)
    out = cv2.warpAffine(src, m, (canvas.shape[1], canvas.shape[0]), flags=cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    np.maximum(canvas, out, out=canvas)


def _label(canvas, text, xy, size_px):
    scale = size_px / 30.0
    th = max(1, int(round(scale * 1.6)))
    (tw, tht), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, th)
    org = (int(xy[0] - tw / 2), int(xy[1] + tht / 2))
    img8 = np.zeros(canvas.shape[:2], np.uint8)
    cv2.putText(img8, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, 255, th, cv2.LINE_AA)
    a = img8.astype(np.float32) / 255 * 0.55
    np.maximum(canvas, a[..., None] * np.ones(3, np.float32), out=canvas)


def _sky_positions(times, site, gaps_px, body: str = "sun") -> tuple[np.ndarray, dict]:
    """Canvas positions along the Sun's (or the Moon's) real track (evenly spaced, given gaps)."""
    t_first, t_last = times[0], times[-1]
    n = max(30, int((t_last - t_first).total_seconds() / 60) + 1)
    dense_t = [t_first + (t_last - t_first) * k / (n - 1) for k in range(n)]
    if body == "moon":
        altaz = [ephem.moon_sky(t, site["lat"], site["lon"], site["h"]) for t in dense_t]
        alt = np.array([c["alt"] for c in altaz])
        az = np.array([c["az"] for c in altaz])
    else:
        altaz = [ephem.circumstances(t, site["lat"], site["lon"], site["h"]) for t in dense_t]
        alt = np.array([c["sun_alt"] for c in altaz])
        az = np.array([c["sun_az"] for c in altaz])
    mid = len(alt) // 2
    x = (az - az[mid]) * math.cos(math.radians(alt[mid]))     # facing the Sun: west (larger azimuth) right
    y = alt - alt[mid]
    seg = np.hypot(np.diff(x), np.diff(y))
    s = np.concatenate([[0], np.cumsum(seg)])
    total_px = float(np.sum(gaps_px))
    k = total_px / max(s[-1], 1e-9)                              # px per degree of the (compressed) track
    targets = np.concatenate([[0], np.cumsum(gaps_px)]) / k
    px = np.interp(targets, s, x) * k
    py = -np.interp(targets, s, y) * k                          # image y down
    info = {"track_deg": float(s[-1]), "alt_range": [float(alt.min()), float(alt.max())],
            "az_range": [float(az.min()), float(az.max())], "compression": float(k)}
    return np.column_stack([px, py]), info


# --------------------------------------------------------------------------- driver

def _read_summary(session_out) -> dict:
    try:
        return json.loads(_layout.at(session_out, "summary.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _ring_report(etype, session_out):
    """The ring-of-fire stage's report.json, for an annular eclipse whose ring stage ran."""
    if etype == "annular" and resolve_ring(session_out) is not None:
        try:
            return json.loads((resolve_ring(session_out) / "report.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
    return None


def _eclipse_middle(etype, ring_rep, centre_rows, partial):
    """Camera time of the eclipse's middle: totality's middle, the ring stage's greatest eclipse, the annular
    frames' middle, or (partial only) when the frames show least Sun; and where it came from."""
    if etype == "annular" and ring_rep and (ring_rep.get("camera_times") or {}).get("greatest"):
        return _cam_time(ring_rep["camera_times"]["greatest"]), "from the ring of fire's greatest eclipse"
    if centre_rows:
        cam_mid = centre_rows[0]["_cam"] + (centre_rows[-1]["_cam"] - centre_rows[0]["_cam"]) / 2
        return cam_mid, f"from the {'totality' if etype == 'total' else 'annularity'} frames"
    if etype == "partial":
        return _least_sun(partial), "from when the frames show the least Sun (partial eclipse)"
    return None, ""


def _site_circumstances(site, cam_mid, partial, etype, rep):
    """The eclipse at the observing site: (site, local circumstances, contacts, the site left out or None)."""
    if not site:
        return site, None, {}, None
    day = (cam_mid or partial[len(partial) // 2]["_cam"]).date()
    start = dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc) - dt.timedelta(hours=14)
    lc = ephem.local_circumstances(start, site["lat"], site["lon"], site["h"], hours=52)
    contacts = {k: lc[k] for k in ("C1", "C2", "C3", "C4")}
    if etype in ("total", "annular") and lc["type"] != etype:
        # Totality or a ring of fire can't be photographed where it didn't happen: the site (often
        # home, with the trip to the eclipse not set) is wrong. Its clock fit, contacts, Moon
        # positions and sky orientation would all be wrong too, so go on as with no site.
        rep.warning(f"composite: the frames show a {etype} eclipse, but at the observing site "
                    f"({site['lat']:.3f}, {site['lon']:.3f}) it was {lc['type'] or 'not seen'}: the site is "
                    "probably not where you shot, so it is not used (camera times, the camera's view). "
                    "Set the real site in AstroProc's Site tab and pick it for the run (--site-name).")
        return None, None, {}, {"lat": site["lat"], "lon": site["lon"], "type_at_site": lc["type"]}
    if lc["type"] and lc["type"] != etype:
        rep.warning(f"composite: the frames were sorted as a {etype} eclipse, but at the site it is {lc['type']}")
    return site, lc, contacts, None


def _clock_offset(lc, cam_mid, etype, mid_note, cs):
    """The camera clock's offset from UTC (a first guess), where it came from, and how wide to search."""
    offset, clock_note, clock_span = None, "", 240.0
    if lc["max"] and cam_mid is not None:
        t_mid_true = (lc["C2"] + (lc["C3"] - lc["C2"]) / 2) if (etype == "total" and lc["C2"] and lc["C3"]) \
            else lc["max"]
        offset = cam_mid - t_mid_true.replace(tzinfo=None)
        clock_note = mid_note
        if etype == "partial":
            clock_span = 900.0                                   # a rough start: search wider
    elif cs.get("camera_utc_offset_hours") is not None:
        offset = dt.timedelta(hours=float(cs["camera_utc_offset_hours"]))
        clock_note = "from composite.camera_utc_offset_hours"
    if cs.get("camera_utc_offset_hours") is not None and offset is not None and lc["max"]:
        # a stated clock zone wins over the guess (it is only refined below)
        offset_h = dt.timedelta(hours=float(cs["camera_utc_offset_hours"]))
        if abs((offset - offset_h).total_seconds()) > 1800:
            offset, clock_note = offset_h, "from composite.camera_utc_offset_hours"
    return offset, clock_note, clock_span


def contact_clock(rows: list[dict], settings: dict) -> dt.timedelta | None:
    """How far the camera's clock is ahead of local time (clockzone.label_zone_hours), from the middle of the
    totality frames against mid-totality at the site: for the HDR stage's pictures, which are made before the
    composite refines the same clock from the partial phases (#1071). None without a site, or at one where the
    eclipse wasn't total."""
    from .gearcheck import _site
    site, totality = _site(settings), _timed([dict(r) for r in rows], "totality")
    if not site or len(totality) < 2:
        return None
    quiet = Reporter("eclipseproc", stream_human=io.StringIO())
    cam_mid, note = _eclipse_middle("total", None, totality, [])
    site, lc, _contacts, _ignored = _site_circumstances(site, cam_mid, totality, "total", quiet)
    if not site or not lc["C2"] or not lc["C3"]:
        return None
    offset, _note, _span = _clock_offset(lc, cam_mid, "total", note, settings["composite"])
    if offset is None:
        return None
    return offset - dt.timedelta(hours=label_zone_hours(offset, lc["max"], site, settings["general"], settings["composite"]))


DIRECTION_PHASES = 6             # partial phases that moon_direction measures: three before totality and three after
DIRECTION_FRAMES = 3             # frames of each
DIRECTION_MAX_DEG = 2.0          # their Moons must agree on the camera's angle this well


def moon_direction(session_out: Path, rows: list[dict], settings: dict, cal: tuple, t_mid: float) -> dict | None:
    """The way the Moon crosses the Sun in the picture, from the partial phases (#1686): each shows where the Moon stands
    beside the Sun, which gives the camera's angle on the sky, and the ephemeris says the rest. For the HDR stage,
    which compares it with what the totality frames themselves show (hdr.choose_direction). As align.limb_direction gives it: angle_deg (x right, y down) and
    rot_deg_s (the sky's turn in the picture) at t_mid, the middle of totality in the frames' own seconds. None without a
    site, or when the phases are too few or don't agree."""
    quiet = Reporter("eclipseproc", stream_human=io.StringIO())
    rows = [dict(r) for r in rows]
    partial, totality = _timed(rows, "partial"), _timed(rows, "totality")
    site = _site_of(settings["general"], quiet)
    if not site or len(partial) < 4 or not totality:
        return None
    cs = {**settings["composite"], "phases": DIRECTION_PHASES, "max_frames": DIRECTION_FRAMES, "faint_max_frames": DIRECTION_FRAMES}
    (note, span, _contacts, etype, lc, offset, _ring, after, before, site, _ignored, summ) = _eclipse_timeline(
        cs, partial, quiet, rows, session_out, site, totality)
    if not site or offset is None:
        return None
    groups, _n, _nb = _target_groups(cs, etype, partial, quiet, after, before)
    phases, _r_sun, _ratio = _stack_phases(cal, cs, groups, lc, offset, partial, quiet, site, summ)
    if not phases:
        return None
    cam, _clock, _mode, offset = _clock_and_angle(note, span, cs, etype, settings["general"], offset, phases, quiet, session_out, site)
    seen = sum(p.get("pa_sky") is not None and p.get("moon_vec") is not None and p.get("moon_from") != "ephemeris" for p in phases)
    if cam is None or seen < 4 or cam["rms_deg"] > DIRECTION_MAX_DEG:
        return None
    mid = _as_utc(totality[len(totality) // 2]["_cam"], offset)
    ends = [mid + dt.timedelta(seconds=s) for s in (-60, 60)]
    at = [moon_offset(cam, t, ephem.circumstances(t, site["lat"], site["lon"], site["h"])) for t in ends]
    turn = _wrap(_psi_at(cam, ends[1]) - _psi_at(cam, ends[0])) / 120                     # y up; the picture's y is down
    return {"clear": True, "angle_deg": math.degrees(math.atan2(at[1][1] - at[0][1], at[1][0] - at[0][0])), "rot_deg_s": -turn,
            "t0": t_mid, "phases": seen, "rms_deg": cam["rms_deg"]}


def _camera_clock(site, lc, cam_mid, etype, mid_note, cs, rep):
    """(site, offset, clock note, clock span); the site is dropped when the clock can't be set from it."""
    if not site:
        return site, None, "", 240.0
    offset, clock_note, clock_span = _clock_offset(lc, cam_mid, etype, mid_note, cs)
    if offset is None or not lc["max"]:
        rep.warning("composite: no eclipse at this site on this day, or no frames to set the camera clock; "
                    "set composite.camera_utc_offset_hours; continuing without the ephemeris")
        site = None
    return site, offset, clock_note, clock_span


def _segments(site, lc, etype, offset, partial, centre_rows, cam_mid):
    """The partial phases before and after the middle, in camera time: from the contacts with a site, else from
    the frames."""
    if site:
        t_c1, t_c4, t_max = lc["C1"], lc["C4"], lc["max"]
        t_c2, t_c3 = (lc["C2"], lc["C3"]) if etype != "partial" and lc["C2"] else (t_max, t_max)
        to_cam = lambda t: t.replace(tzinfo=None) + offset          # noqa: E731
        return (to_cam(t_c1), to_cam(t_c2)), (to_cam(t_c3), to_cam(t_c4))
    t_lo, t_hi = partial[0]["_cam"], partial[-1]["_cam"]
    if centre_rows:
        return (t_lo, centre_rows[0]["_cam"]), (centre_rows[-1]["_cam"], t_hi)
    mid = cam_mid if cam_mid and t_lo < cam_mid < t_hi else t_lo + (t_hi - t_lo) / 2
    return (t_lo, mid), (mid, t_hi)


def _eclipse_timeline(cs, partial, rep, rows, session_out, site, totality):
    """Step 1: the eclipse type, the camera clock and the eclipse's timeline (contacts, segments)."""
    summ = _read_summary(session_out)
    etype = summ.get("eclipse_type") or ("total" if totality else "partial")
    centre_rows = totality if etype == "total" else sorted(
        (r for r in rows if r.get("cls") == "annular" and r["_cam"] is not None), key=lambda r: r["_cam"])
    ring_rep = _ring_report(etype, session_out)
    cam_mid, mid_note = _eclipse_middle(etype, ring_rep, centre_rows, partial)
    site, lc, contacts, site_ignored = _site_circumstances(site, cam_mid, partial, etype, rep)
    site, offset, clock_note, clock_span = _camera_clock(site, lc, cam_mid, etype, mid_note, cs, rep)
    seg_before, seg_after = _segments(site, lc, etype, offset, partial, centre_rows, cam_mid)
    return clock_note, clock_span, contacts, etype, lc, offset, ring_rep, seg_after, seg_before, site, site_ignored, summ


def _phase_targets(cs: dict, n: int, partial_centre: bool, seg_before, seg_after) -> list:
    """The phases' target times (camera clock), spread over the stretch before the centre and the
    one after it; greatest eclipse last when it is a partial eclipse's centre."""
    nb, na = n // 2, n - n // 2
    f0, f1 = cs["sample_points"]
    fb, fa = np.linspace(f0, f1, nb), np.linspace(1 - f1, 1 - f0, na)
    if partial_centre:                       # greatest eclipse is the centre: phases evenly up to it
        fb, fa = np.linspace(f0, 1, nb + 1)[:-1], np.linspace(0, 1 - f0, na + 1)[1:]
    targets = [seg_before[0] + (seg_before[1] - seg_before[0]) * f for f in fb] + \
              [seg_after[0] + (seg_after[1] - seg_after[0]) * f for f in fa]
    if partial_centre:
        targets.append(seg_before[1])        # index n: greatest eclipse
    return targets


def _burst_of(partial: list[dict], t, gap_s: float) -> tuple[dt.datetime, dt.datetime]:
    """The first and last time of the run of frames nearest t: neighbours at most gap_s apart."""
    ts = [r["_cam"] for r in partial]                              # in time order
    i = j = min(range(len(ts)), key=lambda k: abs((ts[k] - t).total_seconds()))
    while i > 0 and (ts[i] - ts[i - 1]).total_seconds() <= gap_s:
        i -= 1
    while j < len(ts) - 1 and (ts[j + 1] - ts[j]).total_seconds() <= gap_s:
        j += 1
    return ts[i], ts[j]


def _in_window(partial: list[dict], t, win_s: float, nmax: int) -> list[dict]:
    """The nmax frames nearest t within a window of win_s round it. When that window is cut off by the end of a
    burst, or falls between two, it is moved to lie inside the nearest burst (or on the middle of a shorter
    one), so that it holds as many frames as the burst has to give (#1067)."""
    lo, hi = _burst_of(partial, t, win_s)
    half = dt.timedelta(seconds=win_s / 2)
    t = lo + (hi - lo) / 2 if hi - lo <= 2 * half else min(max(t, lo + half), hi - half)
    near = sorted(partial, key=lambda r: abs((r["_cam"] - t).total_seconds()))
    g = [r for r in near[:nmax] if abs(r["_cam"] - t) <= half]
    if len(g) < 2:
        # frames too far apart for the window: the nearest few, but only those within twice the window of the
        # nearest one, never frames minutes apart
        g = [r for r in near[:3] if abs(r["_cam"] - near[0]["_cam"]) <= 4 * half]
    return sorted(g, key=lambda r: r["_cam"])


def _phase_frames(partial: list[dict], t, cs: dict, _f) -> tuple[list[dict], int]:
    """The frames to stack for the phase at time t: those within composite.stack_window_s, at most max_frames; for
    faint frames (thin cloud, short exposures) as many more, over a longer window, as bring the noise down to a
    hundredth of the Sun's brightness. Returns them and 1 when more were taken, else 0."""
    win_s, nmax = float(cs["stack_window_s"]), int(cs["max_frames"])
    g = _in_window(partial, t, win_s, nmax)
    snr = [_f(r.get("peak_snr"), float("nan")) for r in g]
    snr = [x for x in snr if x == x and x > 0]
    want = math.ceil((PHASE_SNR / float(np.median(snr))) ** 2) if snr else nmax
    if want <= nmax:
        return g, 0
    more = _in_window(partial, t, max(win_s, float(cs["faint_window_s"])),
                      max(nmax, min(want, int(cs["faint_max_frames"]))))
    return (more, 1) if len(more) > len(g) else (g, 0)


def _middle(rows: list, n: int) -> list:
    """The n middle ones of a phase's frames (in time order)."""
    k = max(0, (len(rows) - n) // 2)
    return rows[k:k + n]


def _target_groups(cs, etype, partial, rep, seg_after, seg_before):
    """Step 2: the phases' target times (camera clock) and the frames grouped round them."""
    from .hdr import _f
    # ---- 2. target times (camera clock)
    n = int(cs["phases"])
    nb = n // 2
    partial_centre = etype == "partial" and cs["centre"] != "none"
    targets = _phase_targets(cs, n, partial_centre, seg_before, seg_after)
    cam_lo, cam_hi = partial[0]["_cam"], partial[-1]["_cam"]
    targets = [min(max(t, cam_lo), cam_hi) for t in targets]
    groups, widened = [], 0
    for t in targets:
        g, wide = _phase_frames(partial, t, cs, _f)
        widened += wide
        paths = {r["path"] for r in g}
        if any(len(paths & {r["path"] for r in h}) > len(paths) / 2 for h in groups):
            g = []                                              # the same burst as an earlier phase: once only
        groups.append(g)
    if partial_centre:                       # a phase from the same frames as the centre is left out
        centre_set = {r["path"] for r in groups[-1]}
        for i in range(len(groups) - 1):
            if {r["path"] for r in groups[i]} & centre_set:
                groups[i] = []
    if widened:
        rep.info(f"{widened} phase(s) with faint frames (thin cloud, or a short exposure); stacking more frames there")
    return groups, n, nb


def _sun_radius(cal, lc: dict, partial: list[dict], site, summ: dict) -> tuple[float, float | None]:
    """The Sun's radius (full resolution, half-size pixels) measured from the partial frames, from a
    first guess: the inventory's Moon size over the Moon/Sun ratio at greatest eclipse, else its Sun
    size, else a fraction of the frame. Returns it and that ratio (None without a site)."""
    r_moon_full = (summ.get("plate_scale") or {}).get("moon_radius_px")
    ratio_ms = None
    if site:
        cmid = ephem.circumstances(lc["max"], site["lat"], site["lon"], site["h"])
        ratio_ms = cmid["sd_moon_umbral_deg"] / cmid["sd_sun_deg"]
    r_sun_full = (summ.get("plate_scale") or {}).get("sun_radius_px")     # measured in the inventory
    r_prior = (float(r_moon_full) / (ratio_ms or 1.05) / 2) if r_moon_full else (
        float(r_sun_full) / 2 if r_sun_full else min(int(partial[0].get("height", 0) or 3000), 3000) / 7)
    return _measure_radius(partial, cal, r_prior) or r_prior, ratio_ms


def _phase_entry(res: dict, site, offset, rep) -> dict:
    """A stacked phase with its Sun and Moon fit; a Moon edge far from where the ephemeris puts it
    (noise on a nearly full disc) is dropped."""
    fit = res["fit"]
    if site and fit.get("moon"):
        # a Moon edge far from where the ephemeris puts it is noise on a nearly full disc
        c = ephem.circumstances(_as_utc(res["cam_time"], offset), site["lat"], site["lon"], site["h"])
        s_, m_ = fit["sun"], fit["moon"]
        sep = math.hypot(m_["cx"] - s_["cx"], m_["cy"] - s_["cy"]) / s_["r"]
        if abs(sep - c["sep_deg"] / c["sd_sun_deg"]) > 0.08:
            rep.info(f"phase {res['idx'] + 1}: Moon edge fit disagrees with the ephemeris; ignored")
            fit["moon"] = None
    s, m = fit["sun"], fit.get("moon")
    return {"idx": res["idx"], "cam_time": res["cam_time"], "frames": res["frames"], "fit": fit, "stack": res["stack"],
            "moon_vec": (m["cx"] - s["cx"], m["cy"] - s["cy"]) if m else None,
            "sep_rs": (math.hypot(m["cx"] - s["cx"], m["cy"] - s["cy"]) / s["r"]) if m else None}


def _stack_phases(cal, cs, groups, lc, offset, partial, rep, site, summ):
    """Step 3: the Sun's radius, then each phase stacked and its Sun and Moon fitted."""
    # ---- 3. the Sun's radius, then stack each phase
    r_sun, ratio_ms = _sun_radius(cal, lc, partial, site, summ)
    rep.info(f"the Sun's radius: {r_sun * 2:.1f} px (full resolution)")
    half = int(math.ceil(1.12 * r_sun))
    jobs = []
    for i, g in enumerate(groups):
        if not g:
            continue
        mr = None
        if site:
            c = ephem.circumstances(_as_utc(g[0]["_cam"], offset), site["lat"], site["lon"], site["h"])
            mr = c["sd_moon_deg"] / c["sd_sun_deg"]
        jobs.append((i, g, cal, r_sun, mr, half))
    workers = worker_count("phase", sensor_pixels(partial), cs.get("workers"), len(jobs), rep)
    results = []
    with worker_pool(max_workers=workers) as pool:
        for k, res in enumerate(pool.map(_stack_phase, jobs)):
            results.append(res)
            rep.progress(k + 1, len(jobs), f"phase {k + 1}: {len(res.get('frames') or [])} frames stacked"
                         + ("" if res["ok"] else " (discs not found)"), every_s=0)
    phases = []
    for res in results:
        if not res["ok"]:
            rep.warning(f"phase {res['idx'] + 1}: no usable frames near the chosen time; skipped")
            continue
        phases.append(_phase_entry(res, site, offset, rep))
    return phases, r_sun, ratio_ms


def moon_offset(cam: dict, t_utc, c: dict) -> tuple[float, float]:
    """The Moon's centre from the Sun's in the picture (x right, y down), in Sun radii, at the time t_utc:
    the ephemeris (c, from sunmoon.circumstances) turned by the camera's angle."""
    pa, sep = math.radians(c["pa_deg"]), c["sep_deg"] / c["sd_sun_deg"]
    x, y = -math.sin(pa) * sep, math.cos(pa) * sep               # north up, east left
    if cam["mirrored"]:
        x = -x
    psi = math.radians(_psi_at(cam, t_utc))
    return x * math.cos(psi) - y * math.sin(psi), -(x * math.sin(psi) + y * math.cos(psi))


def moons_of(rows: list[dict], cam: dict, site: dict, utc, r_sun: float) -> list[tuple] | None:
    """Each frame's Moon in the picture (x and y from the Sun's centre, and radius, px) from the ephemeris; None
    without the site or the camera's angle, or when the Moon is off the Sun's disc in one of them."""
    if not site or cam is None:
        return None
    out = []
    for r in rows:
        t = utc(r)
        c = ephem.circumstances(t, site["lat"], site["lon"], site["h"])
        if c["sep_deg"] >= c["sd_sun_deg"] + c["sd_moon_deg"]:
            return None
        dx, dy = moon_offset(cam, t, c)
        out.append((dx * r_sun, dy * r_sun, r_sun * c["sd_moon_deg"] / c["sd_sun_deg"]))
    return out


def _path_from_fits(phases: list[dict]):
    """The Moon's path past the Sun (camera time -> x and y, px) through the phases' measured Moons, for when no
    ephemeris is at hand: a parabola in each direction, or None from fewer than 4 of them."""
    use = [p for p in phases if p.get("moon_vec") is not None]
    if len(use) < 4:
        return None
    t0 = use[0]["cam_time"]
    h = np.array([(p["cam_time"] - t0).total_seconds() / 3600 for p in use])
    v = np.array([p["moon_vec"] for p in use])
    if np.ptp(h) < 0.1:
        return None
    co = [np.polyfit(h, v[:, k], 2 if len(use) >= 5 else 1) for k in (0, 1)]
    return lambda t: np.array([np.polyval(c, (t - t0).total_seconds() / 3600) for c in co])


def _frame_moons(p: dict, rows: list[dict], cam, site, offset, path) -> list[tuple] | None:
    """The Moon in each of a phase's frames: the phase's own Moon at the stack's time, moved along its path (the
    ephemeris's, else the one through the fits)."""
    m, s = p["fit"].get("moon"), p["fit"]["sun"]
    if m is None:
        return None
    if site and cam is not None:
        def at(t):
            u = _as_utc(t, offset)
            return np.array(moon_offset(cam, u, ephem.circumstances(u, site["lat"], site["lon"], site["h"]))) * s["r"]
    elif path is not None:
        at = path
    else:
        return None
    mid = at(p["cam_time"])
    return [(*(np.array([m["cx"] - s["cx"], m["cy"] - s["cy"]]) + at(r["_cam"]) - mid), m["r"]) for r in rows]


def _restack(phases: list[dict], groups, cal, cam, cs: dict, offset, partial, r_sun: float, half: int,
             rep, site) -> list[dict]:
    """Every phase of two or more frames stacked again, each frame now lined up on the Sun with the Moon where it
    was at that moment, and its discs fitted again. Returns the phases, measured afresh, for the clock and the
    camera's angle to be solved again: on the first stacks, smeared along the Moon's motion, a fit can be tens of
    pixels off. A phase that can't be stacked again keeps its first stack."""
    path = _path_from_fits(phases)
    jobs, which = [], []
    for p in phases:
        rows = groups[p["idx"]]
        moons = _frame_moons(p, rows, cam, site, offset, path) if len(rows) > 1 else None
        if moons is None:
            continue
        s = p["fit"]["sun"]
        jobs.append((p["idx"], rows, cal, r_sun, p["fit"]["moon"]["r"] / s["r"], half, moons))
        which.append(p)
    if not jobs:
        return phases
    again = {}
    workers = worker_count("phase", sensor_pixels(partial), cs.get("workers"), len(jobs), rep)
    with worker_pool(max_workers=workers) as pool:
        for k, (p, res) in enumerate(zip(which, pool.map(_stack_phase, jobs), strict=True)):
            rep.progress(k + 1, len(jobs), "stacking on the Sun", every_s=2)
            if not res["ok"] or len(res["frames"]) < len(p["frames"]) / 2:
                continue                                          # the first stack stands
            if not site and not res["fit"].get("moon"):
                res["fit"]["moon"] = dict(p["fit"]["moon"])       # with no ephemeris, the first fit is all there is
            again[p["idx"]] = {**_phase_entry(res, site, offset, rep), "on_sun": True}
    return [again.get(p["idx"], p) for p in phases]


def _moons_from_ephemeris(phases: list[dict], cam, site, clock_known: bool, rep) -> None:
    """Give each phase whose Moon wasn't found, or was found in the wrong place, the Moon of the ephemeris.
    Needs the camera's clock and its angle on the sky; without them the phase stays as photographed."""
    doubtful = sum(bool(p.get("clock_outlier")) for p in phases)
    usable = site and cam is not None and clock_known and cam["rms_deg"] <= MOON_MAX_ANGLE_DEG
    placed = 0
    for p in phases:
        if p["fit"].get("moon"):
            p["moon_from"] = "fit"
            continue
        p["moon_from"] = None
        if not usable:
            continue
        c = ephem.circumstances(p["t_utc"], site["lat"], site["lon"], site["h"])
        if c["sep_deg"] >= c["sd_sun_deg"] + c["sd_moon_deg"]:
            continue                                               # before first contact or after last
        s, (dx, dy) = p["fit"]["sun"], moon_offset(cam, p["t_utc"], c)
        p["fit"]["moon"] = {"cx": s["cx"] + dx * s["r"], "cy": s["cy"] + dy * s["r"],
                            "r": s["r"] * c["sd_moon_deg"] / c["sd_sun_deg"]}
        p["moon_from"] = "ephemeris"
        placed += 1
    if placed:
        rep.info(f"{placed} phase(s) whose Moon could not be measured well: placed from the ephemeris")
    elif doubtful:
        rep.info(f"{doubtful} phase(s) with a doubtful Moon fit; their Moon is shown as photographed")


def _clock_and_angle(clock_note, clock_span, cs, etype, gen, offset, phases, rep, session_out, site):
    """Step 4: the clock refined from the Moon's positions, the camera angle solved, and the Moons that
    weren't measured well placed from the ephemeris."""
    # ---- 4. refine the clock, solve the camera angle
    clock, clock_known = {}, False
    for p in phases:
        p.pop("clock_outlier", None)
        if p.get("moon_from") == "ephemeris":                      # placed by an earlier solution
            p["fit"]["moon"] = p["moon_vec"] = None
    if site:
        offset1, rms = solve_clock(phases, site, offset, span_s=clock_span)
        t_mid = _as_utc(phases[len(phases) // 2]["cam_time"], offset1)
        tz_h = camera_zone_hours(offset1, t_mid, site, gen, cs)
        clock = {"camera_minus_utc_s": round(offset1.total_seconds(), 1), "assumed_zone_hours": tz_h,
                 "label_zone_hours": label_zone_hours(offset1, t_mid, site, gen, cs),
                 "camera_clock_error_s": round(offset1.total_seconds() - tz_h * 3600, 1),
                 "refined_by_s": round((offset1 - offset).total_seconds(), 1),
                 "separation_rms_sun_radii": None if math.isnan(rms) else round(rms, 4), "source": clock_note}
        offset = offset1
        # known within seconds: refined, or set from totality or the ring (not from a rounded setting)
        clock_known = not math.isnan(rms) or (etype != "partial" and not clock_note.startswith("from composite"))
        err = clock["camera_clock_error_s"]
        rep.info(f"camera clock: {abs(err) // 60:.0f} min {abs(err) % 60:.0f} s {'fast' if err > 0 else 'slow'} "
                 f"({zone_text(tz_h)} zone assumed)")
        for p in phases:
            p["t_utc"] = _as_utc(p["cam_time"], offset)
            c = ephem.circumstances(p["t_utc"], site["lat"], site["lon"], site["h"])
            p.update(pa_sky=c["pa_deg"], q=c["parallactic_deg"], alt=c["sun_alt"], az=c["sun_az"],
                     sep_model=c["sep_deg"] / c["sd_sun_deg"])
    for p in phases:
        if p.get("clock_outlier"):      # a wrong Moon fit
            p["fit"]["moon"] = None
            p["moon_vec"] = None
    cam = solve_camera_angle(phases, setup_mirrored(session_out), site) if site else None
    mode = cs["orientation"] if cam else "camera"
    if site and cam is None:
        rep.warning("composite: too few phases show the Moon to find the camera's angle; using the camera's view")
    if cam:
        how = ("on a fixed tripod: the sky turns in the picture by" if cam["mount"] == "altaz" else "drift")
        rep.info(f"camera angle on the sky {cam['psi0_deg']:.1f} deg"
                 f"{' (mirrored)' if cam['mirrored'] else ''}, {how} {cam['drift_deg_per_h']:+.2f} deg/h, "
                 f"fit residual {cam['rms_deg']:.2f} deg")
        rep.info("composite: " + mirroring_text(cam))
    _moons_from_ephemeris(phases, cam, site, clock_known, rep)
    return cam, clock, mode, offset


def _corona_centre(hdr_dir: Path, cam, contacts: dict, cs: dict, mode, ratio_ms, site) -> dict:
    """The HDR stage's natural corona as the centre, its edge faded on a circle so it doesn't end in a
    rectangle, turned for mid-totality."""
    hrep = json.loads(_layout.beside(hdr_dir, "report.json").read_text(encoding="utf-8"))
    geo = hrep["geometry"]
    crop = hrep.get("outputs", {}).get("crop") or [0, 0, 0, 0]
    img = cvfiles.imread(_layout.beside(hdr_dir, "corona_natural_black-moon.tif"))
    if img is None:
        raise OSError("corona_natural_black-moon.tif not found")
    img = img[..., ::-1].astype(np.float32) / 65535.0
    cx, cy = geo["moon_mid"][0] - crop[2], geo["moon_mid"][1] - crop[0]
    r_sun_cor = geo["r_moon"] / (ratio_ms or 1.05)
    t_mid = (contacts["C2"] + (contacts["C3"] - contacts["C2"]) / 2) if site else None
    q_mid = ephem.circumstances(t_mid, site["lat"], site["lon"], site["h"])["parallactic_deg"] if site else 0.0
    # soft circular edge, so the corona fades out instead of ending in a rectangle
    fade_r = float(cs["corona_clearance"]) * r_sun_cor
    yy_, xx_ = np.indices(img.shape[:2], dtype=np.float32)
    rr_ = np.hypot(xx_ - cx, yy_ - cy) / fade_r
    img *= np.clip((1.0 - rr_) / 0.25, 0, 1)[..., None] ** 1.5
    del yy_, xx_, rr_
    return {"img": img, "centre": (cx, cy), "r_sun": r_sun_cor, "kind": "corona", "label": None,
            "mat": display_matrix(cam, t_mid, mode, q_mid), "t_utc": t_mid}


def _ring_centre(rdir, ring_rep, cam, clock: dict, mode, offset, site) -> dict:
    """The ring stage's ring of fire as the centre, labelled with its time."""
    if ring_rep is None or rdir is None:
        raise OSError("no ring stage result (run the hdr stage)")
    img = cvfiles.imread(_layout.beside(rdir, "ring_natural.tif"))
    if img is None:
        raise OSError("ring_natural.tif not found")
    img = img[..., ::-1].astype(np.float32) / 65535.0
    g = ring_rep["geometry"]
    t_cam = _cam_time(ring_rep["ring"]["cam_time"])
    t_r = _as_utc(t_cam, offset) if site else None
    q_r = ephem.circumstances(t_r, site["lat"], site["lon"], site["h"])["parallactic_deg"] if site else 0.0
    lab = ((t_r + dt.timedelta(hours=clock.get("label_zone_hours", 0))) if site else t_cam).strftime("%H:%M")
    return {"img": img, "centre": (g["sun"][0], g["sun"][1]), "r_sun": g["sun"][2], "kind": "ring",
            "label": lab, "mat": display_matrix(cam, t_r, mode, q_r), "t_utc": t_r}


def _centre_image(cam, clock, contacts, cs, etype, mode, n, offset, phases, ratio_ms, rep, ring_rep, session_out,
                  site):
    """Step 6: the centre image: the HDR corona (total), the ring of fire (annular) or greatest eclipse
    (partial)."""
    # ---- 6. the centre: HDR corona (total), ring of fire (annular), greatest eclipse (partial)
    corona = None
    hdr_dir = resolve_hdr(session_out)
    want_centre = cs["centre"] in ("auto", "corona")
    if want_centre and etype == "total" and hdr_dir is not None:
        try:
            corona = _corona_centre(hdr_dir, cam, contacts, cs, mode, ratio_ms, site)
        except (OSError, KeyError, ValueError, TypeError) as e:
            rep.warning(f"composite: HDR corona not usable ({e}); leaving the centre empty")
    elif want_centre and etype == "total":
        rep.warning("composite: no HDR result found; run the hdr stage for the corona in the centre")
    elif want_centre and etype == "annular":
        try:
            corona = _ring_centre(resolve_ring(session_out), ring_rep, cam, clock, mode, offset, site)
        except (OSError, KeyError, ValueError, TypeError) as e:
            rep.warning(f"composite: ring of fire not usable ({e}); leaving the centre empty")
    elif want_centre and etype == "partial":
        mx = [p for p in phases if p["idx"] == n]
        if mx:
            p = mx[0]
            phases.remove(p)
            corona = {"img": p["img"], "centre": (p["fit"]["sun"]["cx"], p["fit"]["sun"]["cy"]),
                      "r_sun": p["fit"]["sun"]["r"], "kind": "greatest", "label": p["label"], "mat": p["mat"],
                      "t_utc": p.get("t_utc"), "phase": p}
    return corona


def _layout_gaps(elems: list[dict], corona, cs: dict, R: float) -> tuple[list[float], bool]:
    """(the gap between each pair of neighbours, whether the corona needs extra room)."""
    gap = 2 * R * float(cs["spacing"])
    clear = R * float(cs["corona_clearance"]) + R * float(cs["spacing"])
    big = corona is not None and corona["kind"] == "corona"     # only the corona needs extra room
    gaps = [clear if big and (a.get("corona") or b.get("corona")) else gap
            for a, b in zip(elems[:-1], elems[1:], strict=True)]
    return gaps, big


def _arc_positions(elems: list[dict], cs: dict, R: float) -> tuple[np.ndarray, list, float]:
    """(positions, outward direction of each ring sun, ring radius) of the arc: the phases on a ring
    with the corona at its centre."""
    gap = 2 * R * float(cs["spacing"])
    ring = [e for e in elems if not e.get("corona")]
    rho = max(float(cs["arc_radius"]) * R, (len(ring) - 1) * gap / math.radians(300))
    dth = gap / rho
    span = dth * (len(ring) - 1)
    ang = [math.pi / 2 + span / 2 - k * dth for k in range(len(ring))]
    pts = iter([(rho * math.cos(a), -rho * math.sin(a)) for a in ang])
    pos = np.array([(0.0, 0.0) if e.get("corona") else next(pts) for e in elems])
    return pos, [(math.cos(a), -math.sin(a)) for a in ang], rho


def _label_spots(elems: list[dict], pos, layout: str, corona, R: float, radial: list) -> list:
    """Label positions: below each sun on the track; outside the ring on the arc."""
    out_dir = iter(radial)
    label_xy = []
    for e, (x, y) in zip(elems, pos, strict=True):
        if e.get("corona"):
            label_xy.append(None if not corona.get("label") else
                            ((x, y + 1.3 * R) if layout == "sky" else (x, y + 1.35 * R)))
        elif layout == "arc":
            ux, uy = next(out_dir)
            label_xy.append((x + ux * 1.55 * R, y + uy * 1.55 * R))
        else:
            label_xy.append((x, y + 1.3 * R))
    return label_xy


def _layout_frame(elems: list[dict], pos, label_xy: list, cs: dict, R: float, big: bool
                  ) -> tuple[float, float, int, int]:
    """(left, top, width, height) of the picture that holds every sun and label with a margin."""
    ext = []
    for e, (x, y), lxy in zip(elems, pos, label_xy, strict=True):
        rr = (float(cs["corona_clearance"]) + 0.1 if e.get("corona") and big else 1.15) * R
        box = [x - rr, y - rr, x + rr, y + rr]
        if cs["labels"] and lxy is not None:
            box = [min(box[0], lxy[0] - 0.7 * R), min(box[1], lxy[1] - 0.3 * R),
                   max(box[2], lxy[0] + 0.7 * R), max(box[3], lxy[1] + 0.3 * R)]
        ext.append(box)
    ext = np.array(ext)
    margin = 0.6 * R
    x0, y0 = ext[:, 0].min() - margin, ext[:, 1].min() - margin
    wpx, hpx = int(math.ceil(ext[:, 2].max() + margin - x0)), int(math.ceil(ext[:, 3].max() + margin - y0))
    return x0, y0, wpx, hpx


def _draw_layout(canvas: np.ndarray, elems: list[dict], pos, label_xy: list, corona, cs: dict, R: float,
                 x0: float, y0: float) -> None:
    """Place each sun (and the corona) and its label on the canvas."""
    for e, (x, y), lxy in zip(elems, pos, label_xy, strict=True):
        dst = (x - x0, y - y0)
        if e.get("corona"):
            _place(canvas, corona["img"], corona["centre"], dst, corona["mat"], R / corona["r_sun"])
            if cs["labels"] and lxy is not None:
                _label(canvas, corona["label"], (lxy[0] - x0, lxy[1] - y0), 0.32 * R)
        else:
            sc = R / e["fit"]["sun"]["r"]
            _place(canvas, e["img"], (e["fit"]["sun"]["cx"], e["fit"]["sun"]["cy"]), dst, e["mat"], sc)
            if cs["labels"]:
                _label(canvas, e["label"], (lxy[0] - x0, lxy[1] - y0), 0.32 * R)


def _layouts(R, corona, cs, nb, out, phases, rep, site):
    """Step 7: the layouts (arc, grid and the others chosen)."""
    # ---- 7. layouts
    from .render import write_jpeg, write_tiff16
    before = [p for p in phases if p["idx"] < nb]
    after = [p for p in phases if p["idx"] >= nb]
    elems = before + ([{"corona": True}] if corona else []) + after
    files = []
    layouts_done = {}
    for layout in cs["layouts"]:
        if layout == "sky" and not site:
            rep.warning("composite: the sky layout needs the observing site; skipped")
            continue
        gaps, big = _layout_gaps(elems, corona, cs, R)
        if layout == "sky":
            times = [e["t_utc"] if not e.get("corona") else corona["t_utc"] for e in elems]
            pos, track = _sky_positions(times, site, gaps)
            layouts_done["sky"] = track
            radial = []
        else:
            pos, radial, rho = _arc_positions(elems, cs, R)
            layouts_done["arc"] = {"radius_sun_radii": rho / R}
        label_xy = _label_spots(elems, pos, layout, corona, R, radial)
        x0, y0, wpx, hpx = _layout_frame(elems, pos, label_xy, cs, R, big)
        canvas = np.zeros((hpx, wpx, 3), np.float32)
        _draw_layout(canvas, elems, pos, label_xy, corona, cs, R, x0, y0)
        base = _layout.beside(out, f"phases_{layout}.tif", True)
        files.append(write_tiff16(base.with_suffix(".tif"), canvas))
        files.append(write_jpeg(base.with_suffix(".jpg"), canvas, cs["jpeg_quality"]))
        rep.info(f"{layout} layout: {len(elems)} images, {wpx} x {hpx} px")
    return files, layouts_done


def _site_of(gen: dict, rep):
    """The observing site from the general settings, or None (with a warning on what that loses)."""
    if gen.get("site_lat") is not None and gen.get("site_lon") is not None:
        return {"lat": float(gen["site_lat"]), "lon": float(gen["site_lon"]), "h": float(gen.get("site_height_m") or 0.0)}
    rep.warning("composite: no observing site set (general.site_lat / site_lon); the Sun's sky track, "
                "the camera clock check and zenith-up orientation are not available")
    return None


def _phase_files(p: dict, cam, mode, colour, local_t, out: Path, cs: dict) -> None:
    """A phase's image, oriented for the display and labelled with its local time, written alone
    (TIFF and JPEG) in composite/phases."""
    from .render import write_jpeg, write_tiff16
    p["img"] = _phase_image(p["stack"], p["fit"], colour)
    p["mat"] = display_matrix(cam, p.get("t_utc"), mode, p.get("q", 0.0))
    p["label"] = local_t.strftime("%H:%M")
    hh = p["img"].shape[0] // 2
    o = np.zeros_like(p["img"])
    _place(o, p["img"], (p["fit"]["sun"]["cx"], p["fit"]["sun"]["cy"]), (hh, hh), p["mat"], 1.0)
    base = _layout.beside(out, f"phases/phase_{p['idx'] + 1:02d}_{local_t.strftime('%H%M%S')}.tif", True)
    write_tiff16(base.with_suffix(".tif"), o)
    write_jpeg(base.with_suffix(".jpg"), o, cs["jpeg_quality"])
    p["file"] = str(base.with_suffix(".tif"))


def _phase_report(p: dict, local_t, site) -> dict:
    """A phase's line in report.json."""
    f = p["fit"]
    d = {"phase": p["idx"] + 1, "frames": p["frames"], "camera_time": p["cam_time"].isoformat(timespec="seconds"),
         "local_time": local_t.isoformat(timespec="seconds"), "file": p.get("file"),
         "sun_px": [round(f["sun"]["cx"], 2), round(f["sun"]["cy"], 2), round(f["sun"]["r"], 2)],
         "moon_px": [round(f["moon"]["cx"], 2), round(f["moon"]["cy"], 2), round(f["moon"]["r"], 2)] if f.get("moon") else None,
         "moon_from": p.get("moon_from"), "aligned_on_sun": bool(p.get("on_sun")), "lit_snr": round(f.get("lit_snr", 0), 1), "clock_outlier": bool(p.get("clock_outlier", False))}
    if site:
        d.update(utc=p["t_utc"].isoformat(timespec="seconds"), sun_alt=round(p["alt"], 2), sun_az=round(p["az"], 2),
                 separation_measured=None if p["sep_rs"] is None else round(p["sep_rs"], 4),
                 separation_ephemeris=round(p["sep_model"], 4), position_angle_sky=round(p["pa_sky"], 2),
                 parallactic_angle=round(p["q"], 2))
    return d


def _timed(rows: list[dict], cls: str) -> list[dict]:
    """The manifest's frames of one class with a camera time, in time order (each row gets its
    camera time as "_cam")."""
    for r in rows:
        r["_cam"] = _cam_time(r.get("timestamp", ""))
    return sorted((r for r in rows if r.get("cls") == cls and r["_cam"] is not None), key=lambda r: r["_cam"])


def _eclipse_report(contacts: dict, lc, cam) -> dict:
    """The report's contact times, greatest eclipse and camera angle."""
    return {"contacts_utc": {k: (v.isoformat(timespec="seconds") if v else None) for k, v in contacts.items()},
            "greatest_eclipse": None if not lc or not lc["max"] else
            {"utc": lc["max"].isoformat(timespec="seconds"), "magnitude": round(lc["magnitude"], 4),
             "obscuration": round(lc["obscuration"], 4)},
            "camera_angle": None if cam is None else {**{k: v for k, v in cam.items() if k != "t0"},
                                                     "t0": cam["t0"].isoformat()}}


def run_composite(session_out: Path, settings: dict, reporter: Reporter | None = None) -> dict:
    from .hdr import read_rows
    rep = reporter or Reporter("eclipseproc")
    cs, gen = settings["composite"], settings["general"]
    out = _layout.at(session_out, "composite")
    out.mkdir(parents=True, exist_ok=True)
    rows = read_rows(_layout.at(session_out, "manifest.csv"))
    partial, totality = _timed(rows, "partial"), _timed(rows, "totality")
    if len(partial) < 4:
        rep.warning("composite: fewer than 4 partial-phase frames with timestamps; nothing to do")
        return {"status": "nothing"}
    cal_dir = resolve_calibration(session_out)
    if cal_dir is None:
        rep.error("composite: no calibration; run the calibrate stage first")
        return {"status": "error"}
    cal = (cal_dir, settings["calibrate"]["flat_iso_match"], float(settings["hdr"]["min_flat"]),
           settings["calibrate"]["dark_exposure_tolerance"])
    site = _site_of(gen, rep)

    (clock_note, clock_span, contacts, etype, lc, offset, ring_rep, seg_after, seg_before, site, site_ignored,
     summ) = _eclipse_timeline(cs, partial, rep, rows, session_out, site, totality)

    groups, n, nb = _target_groups(cs, etype, partial, rep, seg_after, seg_before)

    first = [_middle(g, FIRST_STACK_FRAMES) for g in groups]
    phases, r_sun, ratio_ms = _stack_phases(cal, cs, first, lc, offset, partial, rep, site, summ)
    if not phases:
        rep.error("composite: no phase could be measured")
        return {"status": "error"}

    solve = lambda ps, say: _clock_and_angle(clock_note, clock_span, cs, etype, gen, offset, ps, say, session_out, site)  # noqa: E731
    cam, _clock, _mode, offset1 = solve(phases, Reporter("eclipseproc", stream_human=io.StringIO()))
    # each phase stacked again on the Sun itself, and the clock and the camera's angle from those
    phases = _restack(phases, groups, cal, cam, cs, offset1, partial, r_sun, int(math.ceil(1.12 * r_sun)), rep, site)
    cam, clock, mode, offset = solve(phases, rep)

    # ---- 5. images of each phase, oriented
    colour = cs["colour"]
    R = display_radius(float(cs["disk_radius_px"]), r_sun)
    if R < float(cs["disk_radius_px"]):
        rep.info(f"composite: the discs are small, so each is drawn {2 * R:.0f} px across instead of "
                 f"{2 * float(cs['disk_radius_px']):.0f} (composite.disk_radius_px), which would only blur them")
    tz_h = clock.get("label_zone_hours", 0)
    local = lambda p: (p["t_utc"] + dt.timedelta(hours=tz_h)) if site else p["cam_time"]   # noqa: E731
    for p in phases:
        _phase_files(p, cam, mode, colour, local(p), out, cs)

    corona = _centre_image(cam, clock, contacts, cs, etype, mode, n, offset, phases, ratio_ms, rep, ring_rep,
                           session_out, site)

    files, layouts_done = _layouts(R, corona, cs, nb, out, phases, rep, site)

    # ---- 8. report
    if corona is not None and corona.get("phase"):
        phases = sorted(phases + [corona["phase"]], key=lambda p: p["idx"])   # greatest eclipse: listed too
    report = {"status": "ok", "eclipse_type": etype, "centre": None if corona is None else corona["kind"],
              "phases": [_phase_report(p, local(p), site) for p in phases], "sun_radius_px_full": round(r_sun * 2, 2),
              "site": site, "site_ignored": site_ignored, "clock": clock, "orientation": mode,
              **_eclipse_report(contacts, lc, cam), "layouts": layouts_done, "images": files}
    _layout.beside(out, "report.json", True).write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return report
