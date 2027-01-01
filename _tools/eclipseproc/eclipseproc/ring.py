"""Stage 3 for an annular eclipse: the ring of fire and Baily's beads.

(For a total eclipse stage 3 is the HDR corona, hdr.py; a partial-only
eclipse has no stage 3 pictures.)

1. measure   every annularity and contact frame: calibrated, the Sun's and the
             Moon's limbs fitted, limb sharpness. The Moon's offset from the
             Sun's centre is fitted as a straight line in time (it crosses the
             Sun at a steady rate): its speed, the time of greatest eclipse and
             of the internal contacts (C2, C3) on the camera clock.
2. ring      frames around greatest eclipse, within the time the Moon moves
             `ring.max_motion_px` (full-resolution px) relative to the Sun, the
             sharpest `ring.max_frames` of them, aligned on the ring and
             stacked (exposure and haze weighted). Rendered as
               ring_natural   the ring as seen through the filter (limb darkened),
               ring_enhanced  limb darkening divided out and fine structure
                              (sunspots, faculae) brought out;
             the Moon black (scattered light inside it is subtracted), sky black.
3. beads     for each internal contact, the frames where the ring's thin side
             is closest to breaking: a strip of zoomed crops around the contact
             point (beads_C2, beads_C3) and the frame nearest the contact as a
             full picture (contact_C2, contact_C3).

Outputs in <session>/ring/: images (16-bit TIFF, JPEG, float TIFF of the
linear stack per hdr.outputs) and report.json (geometry for the composite).
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import cv2
import numpy as np

from astrocore import layout as _layout
from astrocore import disks
from astrocore import cvfiles
from astrocore.phaseshift import phase_correlate
from . import imaging as im
from . import smallfit as SF
from .composite import COLOURS, _cam_time
from astrocore.events import Reporter
from .sessions import resolve_calibration
from .workers import count as worker_count
from .workers import pool as worker_pool
from .workers import sensor_pixels


# --------------------------------------------------------------------------- pass 1: measure

def _measure(args) -> dict:
    from .hdr import load_calibrated
    row, cal, r_sun_half = args
    name = Path(row["path"]).name
    try:
        img, bad, meta = load_calibrated(row["path"], int(row["iso"]), float(row["exposure_s"]), cal)
    except Exception as e:  # noqa: BLE001 - an unreadable frame is left out
        return {"name": name, "ok": False, "note": f"read error {e}"}
    small = bool(r_sun_half) and 2 * r_sun_half < SF.SMALL_R_PX
    # a small Sun (#318): measured at full resolution and fitted whole (smallfit.py); else on the half-size picture
    lum = SF.mosaic_lum(img, meta["cfa"]) if small else im.luminance(im.superpixel_rgb(img, meta["cfa"]))
    k = 1.0 if small else 2.0                                    # this picture's px -> full-resolution px
    r_here = r_sun_half * 2 / k if r_sun_half else None
    rr = (0.8 * r_here, 1.25 * r_here) if r_here else None
    f = {"ok": False}
    for smooth in (1.0, 2.0, 3.5):
        f = disks.fit_discs(lum, r_sun_range=rr, moon_ratio_range=(0.80, 1.0), smooth=smooth)
        if f["ok"] and f.get("moon"):
            break
    if not f["ok"]:
        return {"name": name, "ok": False, "note": f.get("reason", "no fit")}
    if small and f.get("moon"):
        g = SF.refine(lum, f)
        if g["ok"]:
            f = {**f, "sun": g["sun"], "moon": g["moon"]}
    s, m = f["sun"], f.get("moon")
    # limb sharpness: steepest brightness change across the Sun's limb, relative to its level
    yy, xx = np.indices(lum.shape, dtype=np.float32)
    ds = np.hypot(xx - s["cx"], yy - s["cy"])
    band = np.abs(ds - s["r"]) < 4
    g = cv2.magnitude(cv2.Sobel(lum, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(lum, cv2.CV_32F, 0, 1, ksize=3))
    inside = (ds < 0.97 * s["r"])
    if m:
        inside &= np.hypot(xx - m["cx"], yy - m["cy"]) > m["r"] + 3
    lvl = float(np.percentile(lum[inside], 90)) if inside.sum() > 50 else float(lum.max())
    sharp = float(np.percentile(g[band], 90)) / max(lvl, 1e-9) if band.any() else 0.0
    return {"name": name, "ok": True, "path": row["path"], "iso": int(row["iso"]), "exp": float(row["exposure_s"]),
            "cls": row["cls"], "cam": row["_cam"].isoformat(), "level": lvl, "sharp": sharp,
            "sun": [k * s["cx"], k * s["cy"], k * s["r"]],              # full-resolution px
            "moon": [k * m["cx"], k * m["cy"], k * m["r"]] if m else None}


THIN_RING_PX = 1.0     # frames whose ring is thinner than this on its thin side don't set the Moon's motion


def _motion(meas: list[dict], t0) -> dict | None:
    """The Moon's offset from the Sun's centre as a straight line in time (robust)."""
    pts = [(( _cam_time(x["cam"]) - t0).total_seconds(), x["moon"][0] - x["sun"][0], x["moon"][1] - x["sun"][1],
            x["moon"][2], x["sun"][2]) for x in meas if x["ok"] and x["moon"]]
    if len(pts) < 3:
        return None
    a = np.array(pts)
    t, dx, dy = a[:, 0], a[:, 1], a[:, 2]
    # where the ring's thin side is under a pixel (at the contacts), the Moon's mountains and valleys decide
    # where its limb seems to be: left out of the line, as long as enough frames remain (#318)
    thin = np.median(a[:, 4]) - np.median(a[:, 3]) - np.hypot(dx, dy) < THIN_RING_PX
    use = ~thin if (~thin).sum() >= 3 else np.ones(len(a), bool)
    ok = use.copy()
    for _ in range(5):
        if ok.sum() < 3:
            break
        px = np.polyfit(t[ok], dx[ok], 1)
        py = np.polyfit(t[ok], dy[ok], 1)
        res = np.hypot(dx - np.polyval(px, t), dy - np.polyval(py, t))
        sc = 1.4826 * float(np.median(res[ok])) + 0.3
        ok = (res < 4 * sc) & use
    v = math.hypot(px[0], py[0])
    r_s, r_m = float(np.median(a[ok, 4])), float(np.median(a[ok, 3]))
    # greatest eclipse: least |offset|; internal contacts: |offset| = r_sun - r_moon
    tmin = -(px[0] * px[1] + py[0] * py[1]) / max(v * v, 1e-12)
    dmin = math.hypot(np.polyval(px, tmin), np.polyval(py, tmin))
    half = math.sqrt(max((r_s - r_m) ** 2 - dmin ** 2, 0.0)) / max(v, 1e-9)
    return {"px": px.tolist(), "py": py.tolist(), "speed_px_s": v, "t_max": tmin, "d_min_px": dmin,
            "t_c2": tmin - half if r_s > r_m + dmin else None, "t_c3": tmin + half if r_s > r_m + dmin else None,
            "r_sun": r_s, "r_moon": r_m, "used": int(ok.sum()), "rms_px": float(np.sqrt(np.mean(res[ok] ** 2)))}


# --------------------------------------------------------------------------- pass 2: images

def _load_rgb(x: dict, cal, full: bool) -> tuple[np.ndarray, float]:
    """Calibrated RGB per second of exposure (full resolution or 2x2 superpixels); scale."""
    from .hdr import load_calibrated
    img, _bad, meta = load_calibrated(x["path"], x["iso"], x["exp"], cal)
    rgb = im.demosaic_bilinear(img, meta["cfa"]) if full else im.superpixel_rgb(img, meta["cfa"])
    return (rgb / max(x["exp"], 1e-9)).astype(np.float32), (1.0 if full else 0.5)


def _crop(rgb: np.ndarray, cx: float, cy: float, half: int) -> np.ndarray:
    m = np.array([[1, 0, cx - half], [0, 1, cy - half]], np.float32)
    return cv2.warpAffine(rgb, m, (2 * half, 2 * half), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=0)


def _render(stack: np.ndarray, sun, moon, colour: str, enhanced: bool = False, strength: float = 1.0) -> np.ndarray:
    """Display RGB 0..1: the ring (or any filtered Sun) tinted, Moon and sky black."""
    lum = im.luminance(stack)
    h, w = lum.shape
    yy, xx = np.indices((h, w), dtype=np.float32)
    ds = np.hypot(xx - sun[0], yy - sun[1])
    dm = np.hypot(xx - moon[0], yy - moon[1]) if moon else np.full_like(ds, 1e9)
    rm = moon[2] if moon else 0.0
    # scattered light (haze, optics) lifts the Moon and the sky alike: subtract it
    deep = dm < 0.85 * rm
    pedestal = float(np.median(lum[deep])) if deep.sum() > 50 else float(np.median(lum[ds > 1.1 * sun[2]]))
    y = np.clip(lum - pedestal, 0, None)
    ring = (ds < 0.98 * sun[2]) & (dm > rm + 2)
    level = float(np.percentile(y[ring], 99)) if ring.sum() > 50 else float(y.max())
    x = y / max(level, 1e-12)
    if enhanced:
        # divide out limb darkening (I ~ 1 - u (1 - mu), fitted on the ring), then
        # bring out fine structure; scaled so the disc sits at mid-grey
        mu = np.sqrt(np.clip(1 - (ds / sun[2]) ** 2, 0, 1))
        sel = ring & (ds < 0.95 * sun[2])
        if sel.sum() > 200:
            A = np.column_stack([np.ones(sel.sum()), mu[sel]])
            c0, c1 = np.linalg.lstsq(A, x[sel], rcond=None)[0]
            model = np.clip(c0 + c1 * mu, 0.05, None)
        else:
            model = np.ones_like(x)
        flat = x / model
        det = flat - cv2.GaussianBlur(flat, (0, 0), max(2.0, 0.02 * sun[2]))
        x = np.clip(0.62 + 0.38 * (flat - 1) * 4 * strength + 2.5 * strength * det, 0, 1)
        x = np.where(ds < sun[2] + 1, x, 0)
        y8 = x
    else:
        y8 = np.clip(x, 0, 1) ** (1 / 2.2)
    # clean edges: Moon interior and sky beyond the limb black (soft, 1-2 px)
    a = np.clip((dm - (rm - 1.5)) / 2.0, 0, 1) if moon else 1.0
    a = a * np.clip((sun[2] + 2.5 - ds) / 2.0, 0, 1)
    tint = np.array(COLOURS.get(colour, COLOURS["orange"]), np.float32)
    return (np.clip(y8 * a, 0, 1)[..., None] * tint).astype(np.float32)


def _write(out: Path, stem: str, rgb01: np.ndarray, outputs: dict, q: int, linear: np.ndarray | None = None) -> list[str]:
    from .render import write_float, write_jpeg, write_tiff16
    files = []
    if outputs.get("tiff16", True):
        files.append(write_tiff16(_layout.beside(out, f"{stem}.tif", True), rgb01))
    if outputs.get("jpeg", True):
        files.append(write_jpeg(_layout.beside(out, f"{stem}.jpg", True), rgb01, q))
    if linear is not None and outputs.get("float32", False):
        files.append(write_float(_layout.beside(out, f"{stem}_linear.tif", True), linear))
    return files


def _label(img8: np.ndarray, text: str) -> None:
    h = img8.shape[0]
    s = max(0.4, h / 500)
    cv2.putText(img8, text, (int(8 * s), int(26 * s)), cv2.FONT_HERSHEY_SIMPLEX, 0.7 * s, (235, 235, 235),
                max(1, int(round(1.6 * s))), cv2.LINE_AA)


# --------------------------------------------------------------------------- driver

def _ring_window(ann: list[dict], mot: dict, rs: dict) -> list[dict]:
    """The annular frames to stack: those within ring.max_motion_px of Moon motion of greatest
    eclipse (at least the 3 nearest), the sharpest ring.max_frames of them."""
    t_lo, t_hi = min(x["t"] for x in ann), max(x["t"] for x in ann)
    t_ref = min(max(mot["t_max"], t_lo), t_hi)
    half_win = float(rs["max_motion_px"]) / 2 / max(mot["speed_px_s"], 1e-6)
    near = sorted(ann, key=lambda x: abs(x["t"] - t_ref))
    win = [x for x in near if abs(x["t"] - t_ref) <= half_win]
    if len(win) < 3:
        win = near[:3]
    return sorted(win, key=lambda x: -x["sharp"])[:int(rs["max_frames"])]


def _stack_ring(win: list[dict], cal, full: bool, half: int) -> tuple[np.ndarray, list[str]]:
    """The window's frames cropped round the Sun, lined up on the first by phase correlation,
    levelled for haze and averaged weighted by exposure. Returns the stack and the frames used."""
    num = den = ref_sm = None
    used = []
    for x in win:
        rgb, sc = _load_rgb(x, cal, full)
        c = _crop(rgb, x["sun"][0] * sc, x["sun"][1] * sc, half)
        lum = im.luminance(c)
        sm = cv2.GaussianBlur(lum, (0, 0), 1.0)
        if ref_sm is None:
            winh = cv2.createHanningWindow((sm.shape[1], sm.shape[0]), cv2.CV_32F)
            ref_sm = (sm * winh, winh, x["level"])
            dx = dy = 0.0
        else:
            (dx, dy), resp = phase_correlate(ref_sm[0], (sm * ref_sm[1]).astype(np.float32))
            if resp < 0.05 or math.hypot(dx, dy) > 0.05 * half:
                dx = dy = 0.0
        k = float(np.clip(x["level"] / ref_sm[2], 0.2, 5.0))           # haze between frames
        m = np.array([[1, 0, dx], [0, 1, dy]], np.float32)
        cw = cv2.warpAffine(c, m, (2 * half, 2 * half), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
        wt = x["exp"] / k
        num = cw * (wt / k) if num is None else num + cw * (wt / k)
        den = wt if den is None else den + wt
        used.append(x["name"])
    return (num / den).astype(np.float32), used


def _ring_discs(stack: np.ndarray, mot: dict, win: list[dict], half: int, scale_out: float) -> tuple[list, list]:
    """The Sun and the Moon in the ring stack: fitted, else from the first frame's measurements."""
    lum = im.luminance(stack)
    f = disks.fit_discs(lum, r_sun=mot["r_sun"] * scale_out, moon_ratio=mot["r_moon"] / mot["r_sun"], smooth=1.0)
    if f["ok"] and f.get("moon"):
        return [f["sun"]["cx"], f["sun"]["cy"], f["sun"]["r"]], [f["moon"]["cx"], f["moon"]["cy"], f["moon"]["r"]]
    d = [win[0]["moon"][i] - win[0]["sun"][i] for i in (0, 1)]          # from the measurements
    return ([half, half, mot["r_sun"] * scale_out],
            [half + d[0] * scale_out, half + d[1] * scale_out, mot["r_moon"] * scale_out])


def _ring_stack(cal, colour, full, good, hs, mot, out, rep, rs, t0):
    """Step 2: the ring stacked around greatest eclipse."""
    # ---- 2. the ring stack around greatest eclipse
    win = _ring_window([x for x in good if x["cls"] == "annular"], mot, rs)
    span = max(x["t"] for x in win) - min(x["t"] for x in win)
    smear = span * mot["speed_px_s"]
    if smear > float(rs["max_motion_px"]) + 1e-6:
        rep.info(f"ring: fewer than 3 frames within {rs['max_motion_px']} px of Moon motion; stacked the "
                 f"{len(win)} nearest to greatest eclipse (the Moon moves {smear:.1f} px between them)")
    scale_out = 1.0 if full else 0.5
    half = int(math.ceil(1.12 * mot["r_sun"] * scale_out))
    stack, used = _stack_ring(win, cal, full, half)
    sun, moon = _ring_discs(stack, mot, win, half, scale_out)
    q = int(hs["jpeg_quality"])
    images = []
    nat = _render(stack, sun, moon, colour)
    images += _write(out, "ring_natural", nat, hs["outputs"], q, linear=stack)
    enh = _render(stack, sun, moon, colour, enhanced=True, strength=float(rs["enhanced_strength"]))
    images += _write(out, "ring_enhanced", enh, hs["outputs"], q)
    t_ring = t0 + (min(_cam_time(x["cam"]) for x in win) - t0) + \
        (max(_cam_time(x["cam"]) for x in win) - min(_cam_time(x["cam"]) for x in win)) / 2
    rep.info(f"ring: {len(used)} frames stacked, taken over {span:.0f} s around greatest eclipse")
    return half, images, moon, q, scale_out, smear, span, sun, t_ring, used


def _beads_at(key: str, tc: float, side: list[dict], mot: dict, n_b: int, cal, colour, full: bool, half: int,
              hs: dict, out: Path, q: int, scale_out: float, t0) -> dict:
    """Baily's beads at one internal contact: the frames nearest it, the nearest written whole and
    each zoomed on the contact point in a strip. Returns the report's entry for it."""
    # gap on the thin side: Sun radius - (offset + Moon radius), from the motion model
    for x in side:
        d = math.hypot(np.polyval(mot["px"], x["t"]), np.polyval(mot["py"], x["t"]))
        x["gap"] = mot["r_sun"] - d - mot["r_moon"]
    pick = sorted(side, key=lambda x: abs(x["t"] - tc))[:n_b]
    pick.sort(key=lambda x: x["t"])
    crops, files = [], []
    zoom_half = int(max(24, 0.22 * mot["r_sun"] * scale_out))
    for x in pick:
        rgb, sc = _load_rgb(x, cal, full)
        c = _crop(rgb, x["sun"][0] * sc, x["sun"][1] * sc, half)
        s_ = [half, half, x["sun"][2] * sc]
        m_ = [half + (x["moon"][0] - x["sun"][0]) * sc, half + (x["moon"][1] - x["sun"][1]) * sc,
              x["moon"][2] * sc] if x["moon"] else None
        img = _render(c, s_, m_, colour)
        if x is min(pick, key=lambda y: abs(y["t"] - tc)):
            files += _write(out, f"contact_{key}", img, hs["outputs"], q)
        crops.append(_contact_zoom(img, s_, m_, half, zoom_half, f"{key} {x['t'] - tc:+.0f} s"))
    if crops:
        strip = np.hstack([np.pad(c_, ((4, 4), (4, 4), (0, 0))) for c_ in crops])
        p = _layout.beside(out, f"beads_{key}.jpg", True)
        cvfiles.imwrite(p, strip, [cv2.IMWRITE_JPEG_QUALITY, q])
        files.append(str(p))
    return {"contact_cam": (t0 + _td(tc)).isoformat(timespec="milliseconds"),
            "frames": [x["name"] for x in pick], "seconds_from_contact": [round(x["t"] - tc, 1) for x in pick],
            "thin_side_gap_px": [round(x["gap"], 2) for x in pick], "files": files}


def _contact_zoom(img, s_, m_, half: int, zoom_half: int, label: str) -> np.ndarray:
    """A frame zoomed on the contact point, where the Moon's limb meets the Sun's: 360 px, 8-bit
    BGR, labelled."""
    d = np.array([m_[0] - half, m_[1] - half]) if m_ else np.array([1.0, 0.0])
    u = d / max(np.linalg.norm(d), 1e-9)
    px_, py_ = half + u[0] * s_[2], half + u[1] * s_[2]
    z = _crop(img, px_, py_, zoom_half)
    z = z * (0.95 / max(float(np.percentile(z.max(-1), 99.7)), 1e-6))     # the limb is dimmer than the disc
    z8 = (cv2.resize(z, (360, 360), interpolation=cv2.INTER_CUBIC) * 255 + 0.5).clip(0, 255).astype(np.uint8)
    z8 = np.ascontiguousarray(z8[..., ::-1])
    _label(z8, label)
    return z8


def _camera_times(mot: dict, t0) -> dict:
    """Greatest eclipse and the internal contacts on the camera's clock."""
    def at(t):
        return (t0 + _td(t)).isoformat(timespec="milliseconds") if t is not None else None
    return {"greatest": at(mot["t_max"]), "C2": at(mot["t_c2"]), "C3": at(mot["t_c3"]),
            "clock": "camera clock, not corrected"}


def _bailys_beads(cal, colour, full, good, half, hs, images, meas, moon, mot, out, q, rs, scale_out, smear, span,
                  sun, t0, t_ring, used):
    """Step 3: Baily's beads at the internal contacts; the report."""
    # ---- 3. Baily's beads at the internal contacts
    beads = {}
    n_b = int(rs["bead_frames"])
    for key, tc in (("C2", mot["t_c2"]), ("C3", mot["t_c3"])):
        if tc is None or n_b <= 0:
            continue
        side = [x for x in good if abs(x["t"] - tc) <= 60]
        if not side:
            continue
        beads[key] = _beads_at(key, tc, side, mot, n_b, cal, colour, full, half, hs, out, q, scale_out, t0)
        images += [f_ for f_ in beads[key]["files"] if f_.lower().endswith((".jpg", ".jpeg"))]

    report = {
        "status": "ok", "eclipse_type": "annular",
        "frames_measured": len(meas), "frames_fitted": len(good),
        "notes": [f"{x['name']}: {x.get('note')}" for x in meas if not x["ok"]],
        "motion": {k: mot[k] for k in ("speed_px_s", "d_min_px", "r_sun", "r_moon", "used", "rms_px")},
        "camera_times": _camera_times(mot, t0),
        "ring": {"frames": used, "cam_time": t_ring.isoformat(timespec="milliseconds"),
                 "span_s": round(span, 1), "moon_motion_px": round(smear, 2),
                 "resolution": "full" if full else "half"},
        # where the Sun and the Moon are in the ring images (for the composite's centre)
        "geometry": {"sun": [round(v, 2) for v in sun], "moon": [round(v, 2) for v in moon],
                     "image": "ring_natural.tif", "size": [2 * half, 2 * half]},
        "beads": beads,
        "outputs": {"ring": str(out), "images": [p for p in images if p.lower().endswith((".jpg", ".jpeg"))],
                    "files": images},
    }
    _layout.beside(out, "report.json", True).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def _ephemeris_moon(mot: dict, settings: dict, cand: list[dict], rep) -> dict:
    """A small ring (#318): the Moon's radius from the Sun's measured one and the two bodies' apparent sizes at
    the site, and the contact times from it. The ring is then a pixel or two wide, and the contacts fall where
    the Moon's offset reaches the radii's difference: 0.1 px of error in the measured Moon is about 9 s at a
    short lens's speed, where the sizes' ratio is known to far better. Unchanged without a site."""
    import datetime as dt

    from astrocore import sunmoon as ephem

    from .gearcheck import _site
    site = _site(settings)
    if not site or not cand:
        return mot
    day = cand[len(cand) // 2]["_cam"].date()
    start = dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc) - dt.timedelta(hours=14)
    lc = ephem.local_circumstances(start, site["lat"], site["lon"], site["h"], hours=52)
    if lc.get("type") != "annular" or lc.get("max") is None:
        return mot
    c = ephem.circumstances(lc["max"], site["lat"], site["lon"], site["h"])
    ratio = c["sd_moon_umbral_deg"] / c["sd_sun_deg"]
    r_s = mot["r_sun"]
    r_m = r_s * ratio
    v = max(mot["speed_px_s"], 1e-9)
    half = math.sqrt(max((r_s - r_m) ** 2 - mot["d_min_px"] ** 2, 0.0)) / v
    inside = r_s > r_m + mot["d_min_px"]
    rep.info(f"ring: a small Sun ({r_s:.1f} px): the Moon's radius from the sizes at the site ({r_m:.2f} px; "
             f"measured {mot['r_moon']:.2f} px)")
    return {**mot, "r_moon": r_m, "r_moon_measured": mot["r_moon"], "moon_from": "ephemeris ratio at the site",
            "t_c2": mot["t_max"] - half if inside else None, "t_c3": mot["t_max"] + half if inside else None}


def _sun_prior(session_out: Path) -> float | None:
    """The Sun's radius in half-size pixels: the inventory's, or from its Moon (annular: the Moon is about
    6 % smaller), or None."""
    summ = {}
    if _layout.at(session_out, "summary.json").exists():
        summ = json.loads(_layout.at(session_out, "summary.json").read_text(encoding="utf-8"))
    ps = summ.get("plate_scale") or {}
    if ps.get("sun_radius_px"):                                        # measured on the Sun (a small Moon, #318)
        return ps["sun_radius_px"] / 2
    r_moon_prior = ps.get("moon_radius_px")
    return r_moon_prior / 2 / 0.94 if r_moon_prior else None           # annular: Moon ~6% smaller


def _measure_all(cand: list[dict], cal, r_sun_half, workers: int, rep) -> list[dict]:
    """Every annularity and contact frame's Sun and Moon measured, in parallel."""
    meas = []
    rep.info(f"ring: measuring {len(cand)} annularity and contact frames")
    with worker_pool(max_workers=workers) as pool:
        for i, x in enumerate(pool.map(_measure, [(r, cal, r_sun_half) for r in cand])):
            meas.append(x)
            rep.progress(i + 1, len(cand), "measured", every_s=2)
    return meas


def run_ring(session_out: Path, settings: dict, reporter: Reporter | None = None) -> dict:
    from .hdr import read_rows
    rep = reporter or Reporter("eclipseproc")
    rs, hs = settings["ring"], settings["hdr"]
    colour = rs["colour"] or settings["composite"]["colour"]
    full = hs["resolution"] == "full"
    out = _layout.at(session_out, "ring")
    out.mkdir(parents=True, exist_ok=True)
    rows = read_rows(_layout.at(session_out, "manifest.csv"))
    for r in rows:
        r["_cam"] = _cam_time(r.get("timestamp", ""))
    cand = sorted((r for r in rows if r.get("cls") in ("annular", "contact") and r["_cam"] is not None),
                  key=lambda r: r["_cam"])
    if not any(r["cls"] == "annular" for r in cand):
        rep.warning("ring: no annular frames in the manifest; nothing to do")
        return {"status": "nothing"}
    cal_dir = resolve_calibration(session_out)
    if cal_dir is None:
        rep.error("ring: no calibration; run the calibrate stage first")
        return {"status": "error"}
    cal = (cal_dir, settings["calibrate"]["flat_iso_match"], float(hs["min_flat"]),
           settings["calibrate"]["dark_exposure_tolerance"])
    r_sun_half = _sun_prior(session_out)
    workers = worker_count("moon", sensor_pixels(cand), hs["workers"], len(cand), rep)

    # ---- 1. measure
    meas = _measure_all(cand, cal, r_sun_half, workers, rep)
    good = [x for x in meas if x["ok"] and x["moon"]]
    t0 = cand[0]["_cam"]
    mot = _motion(good, t0)
    if mot is None:
        rep.error("ring: the Moon could not be fitted in enough frames")
        return {"status": "error", "measured": len(meas)}
    for x in meas:
        x["t"] = (_cam_time(x["cam"]) - t0).total_seconds() if x["ok"] else None
    if r_sun_half and 2 * r_sun_half < SF.SMALL_R_PX:
        mot = _ephemeris_moon(mot, settings, cand, rep)
    rep.info(f"ring: Moon {mot['r_moon']:.1f} px, Sun {mot['r_sun']:.1f} px (full resolution), moving "
             f"{mot['speed_px_s']:.3f} px/s across the Sun (fit rms {mot['rms_px']:.2f} px over {mot['used']} frames)")

    (half, images, moon, q, scale_out, smear, span, sun, t_ring, used) = _ring_stack(
            cal, colour, full, good, hs, mot, out, rep, rs, t0)

    report = _bailys_beads(cal, colour, full, good, half, hs, images, meas, moon, mot, out, q, rs, scale_out,
                           smear, span, sun, t0, t_ring, used)
    return report


def _td(s: float):
    import datetime as dt
    return dt.timedelta(seconds=float(s))
