"""HDR stage check against a synthetic eclipse with known truth.

Scene (sky coordinates = raw pixel grid of an ideal, fixed camera):
  corona      radiance falling as r^-3.5 with streamers; pink prominences
  Moon        moves 0.5 px/s against the Sun; carries the real Moon's map in earthshine
Camera: drift + jitter, field rotation, RGGB mosaic with per-channel response,
vignetting (image circle), black level 2048, clipping at 15000, shot and
read noise, and per-run shutter errors (true exposure != nominal).

Checks: alignment vs true geometry, recovered exposure factors, linearity of
the merged radiance across radius (seams), the limb (no dark crescent),
earthshine, and that every output file exists.

With --small (#318) the same eclipse is shot through a short lens: the Moon 60 px across on a smaller
frame, everything on the sky scaled with it.

Run from the repository root:  python tests/hdr_check.py [--tripod] [--small]
"""
from __future__ import annotations

import csv
import io
import json
import math
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import _spawn  # noqa: E402  (stand-in readers in every worker)
from eclipseproc import frames as F  # noqa: E402
from eclipseproc import moonmap  # noqa: E402
from eclipseproc.calibrate import run_calibrate  # noqa: E402
from eclipseproc.config import load_config  # noqa: E402
from astrocore.events import Reporter  # noqa: E402
from eclipseproc.hdr import run_hdr  # noqa: E402
from astrocore import layout  # noqa: E402

# --small (or HDR_SMALL=1, which the workers inherit): a short lens (#318), the Moon 60 px across
if "--small" in sys.argv:
    __import__("os").environ["HDR_SMALL"] = "1"
SMALL = __import__("os").environ.get("HDR_SMALL") == "1"
K = 30.0 / 230.0 if SMALL else 1.0           # sizes on the sky, relative to the usual lens
H, W = (400, 600) if SMALL else (1200, 1800)
CFA = [[0, 1], [3, 2]]
BLACK, CLIP = 2048.0, 15000.0
SUN = np.array([310.0, 200.0]) if SMALL else np.array([930.0, 610.0])
RM = 230.0 * K                                  # Moon radius (px)
RS = 0.952 * RM
GAIN = np.array([0.8, 1.0, 0.6])             # camera response per R, G, B
C_INNER = 420000.0                           # ADU/s at the limb, ISO 100
MOON_V = np.array([0.5, -0.12]) * K              # px/s against the Sun
SKY = 3500.0                                 # ADU/s skylight, also in front of the Moon
ROT_RATE = 0.0025                            # deg/s field rotation
# --tripod (or HDR_TRIPOD=1, which the workers inherit): a fixed tripod (#317), the sky drifting 3.5 px/s
# across the frame (0.25 deg a minute at this scale) and turning with the parallactic angle, 15 deg an hour
if "--tripod" in sys.argv:
    __import__("os").environ["HDR_TRIPOD"] = "1"
TRIPOD = __import__("os").environ.get("HDR_TRIPOD") == "1"
DRIFT_V = tuple(v * K for v in ((3.0, -1.8) if TRIPOD else (0.18, 0.11)))
if TRIPOD:
    ROT_RATE = 0.0042
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
chan = np.zeros((H, W), int)
for dy in (0, 1):
    for dx in (0, 1):
        chan[dy::2, dx::2] = CFA[dy][dx]
cidx = np.where(chan == 3, 1, chan)
rr = np.hypot(xx - W / 2, yy - H / 2)
VIGNET = (np.clip((0.62 * W - rr) / (0.12 * W), 0, 1) ** 2 * (1 - 0.15 * (rr / (0.62 * W)) ** 2)).astype(np.float32)

FRAMES: dict = {}
FRAMES_TRANS: dict = {}
FRAMES_GRAD: dict = {}
FRAMES_KNEE: dict = {}                        # where the response starts to compress (fraction of full scale)
EARLY_KNEE_RUN = "R07"                        # one run compresses early, like the real 0.8 s run                        # per-run haze gradient across the sky (amplitude, direction)
GRAD = float(__import__("os").environ.get("HDR_GRAD", "0.08"))


def corona(X, Y):
    """True radiance (ADU/s, ISO 100) per channel at sky coords, before the Moon."""
    r = np.hypot(X - SUN[0], Y - SUN[1])
    th = np.arctan2(Y - SUN[1], X - SUN[0])
    base = C_INNER * (np.maximum(r, RS) / RM) ** -3.5
    base *= 1 + 0.7 * np.cos(2 * th + 0.4) ** 12 + 0.35 * np.cos(7 * th) ** 6 + 0.15 * np.sin(23 * th) ** 2
    rgb = np.stack([base, base, base], -1)
    for a, s in ((0.5, 1.0), (2.3, 0.6), (4.0, 1.4)):
        px, py = SUN[0] + (RS + 12 * K) * np.cos(a), SUN[1] + (RS + 12 * K) * np.sin(a)
        p = 4 * C_INNER * s * np.exp(-((X - px) ** 2 + (Y - py) ** 2) / (2 * max(9 * K, 1.5) ** 2))
        rgb += np.stack([p * 1.8, p * 0.5, p * 0.7], -1)      # pink
    return rgb


MOON_FACE = moonmap.face(int(2 * RM) + 1, 2.0, -0.5, 40.0)              # the Moon's map, north 40 degrees clockwise


def earthshine(u, v):
    """Earth-lit Moon surface (moves with the Moon); u, v relative to its centre."""
    f = cv2.remap(MOON_FACE, np.asarray(u + RM, np.float32), np.asarray(v + RM, np.float32), cv2.INTER_LINEAR,
                  borderMode=cv2.BORDER_REPLICATE)
    return 140.0 * np.maximum(1 + 2.0 * (f / 150.0 - 1), 0.05)     # ADU/s; its contrast twice the map's


def geometry(t):
    d = np.array([12.0 * K + DRIFT_V[0] * t, -6.0 * K + DRIFT_V[1] * t]) + np.array([math.sin(t * 1.7), math.cos(t * 1.3)]) * 0.8 * K
    th = math.radians(ROT_RATE * t)
    c, s = math.cos(th), math.sin(th)
    # frame -> sky: rotate about the frame centre, then shift by d
    a = np.array([[c, -s, W / 2 - c * W / 2 + s * H / 2 + d[0]],
                  [s, c, H / 2 - s * W / 2 - c * H / 2 + d[1]], [0, 0, 1]])
    return a


def moon_pos(t):
    return SUN + np.array([-55.0, 20.0]) * K + MOON_V * t


def make_frame(kind, t, t_eff_true, seed, bead=False):
    rng = np.random.default_rng(seed)
    if kind == "bias":
        return (BLACK + rng.normal(0, 7, (H, W))).astype(np.float32)
    if kind == "flat":
        sig = 9000.0 * VIGNET * GAIN[cidx]
        return (BLACK + sig + rng.normal(0, np.sqrt(0.42 * sig + 49))).astype(np.float32)
    a = geometry(t)
    X = a[0, 0] * xx + a[0, 1] * yy + a[0, 2]
    Y = a[1, 0] * xx + a[1, 1] * yy + a[1, 2]
    rgb = corona(X, Y)
    m = moon_pos(t)
    inside = np.hypot(X - m[0], Y - m[1]) < RM
    es = earthshine(X - m[0], Y - m[1])
    # scattered coronal light over the Moon: brighter toward the limb and toward
    # the bright streamer side (what swamped the earthshine in the real data)
    rho = np.hypot(X - m[0], Y - m[1]) / RM
    thm = np.arctan2(Y - m[1], X - m[0])
    glow = 600.0 * rho ** 2 * (1 + 0.6 * np.cos(2 * thm + 0.4))
    rgb = np.where(inside[..., None], (es + glow)[..., None], rgb) + SKY
    if bead:
        ang = math.atan2(SUN[1] - m[1], SUN[0] - m[0]) + math.pi
        bx, by = m[0] + RM * math.cos(ang), m[1] + RM * math.sin(ang)
        b = 300 * C_INNER * np.exp(-((X - bx) ** 2 + (Y - by) ** 2) / (2 * max(6 * K, 1.2) ** 2))
        rgb = rgb + b[..., None]
    trans = FRAMES_TRANS.get(seed, 1.0)                    # haze: brightness varies frame to frame
    if seed in FRAMES_GRAD:                                 # ...and across the sky, differently in each run
        ga, gphi = FRAMES_GRAD[seed]
        trans = trans * (1 + ga * ((X - SUN[0]) * math.cos(gphi) + (Y - SUN[1]) * math.sin(gphi)) / W)[
            np.arange(H)[:, None], np.arange(W)[None, :]]
    sig = rgb[np.arange(H)[:, None], np.arange(W)[None, :], cidx] * GAIN[cidx] * t_eff_true * trans * VIGNET
    raw_sig = sig + rng.normal(0, 1, (H, W)) * np.sqrt(0.42 * np.maximum(sig, 0) + 49)
    # soft knee: the response compresses above 75% of full scale before clipping,
    # which creates seams at each run's saturation edge unless the merge tapers
    full_scale = CLIP - BLACK
    knee = FRAMES_KNEE.get(seed, 0.75) * full_scale
    over = np.maximum(raw_sig - knee, 0)
    raw_sig = np.where(raw_sig > knee, knee + over / (1 + over / (0.5 * full_scale)), raw_sig)
    return np.minimum(BLACK + raw_sig, CLIP).astype(np.float32)


def fake_read_mosaic(path):
    p = FRAMES[Path(path).name]
    img = make_frame(p["kind"], p.get("t", 0.0), p.get("t_true", 0.0), p["seed"], p.get("bead", False))
    return img, {"black": [BLACK] * 4, "white": 16383.0, "cfa": CFA, "shape": (H, W)}


# in shooting order; the 4 s run (mid-sequence, like the real 1 s ISO 800 run) is
# overexposed even inside the Moon, so it cannot be placed by the Moon's limb
# the 2 s run saturates over part of the Moon's face (scattered light), like the
# real 1 s ISO 800 run: the earthshine stack must not show where frames drop out
LADDER = [(1 / 4000, 1.00), (1 / 1000, 1.06), (1 / 250, 0.95), (1 / 60, 1.00), (4.0, 1.00),
          (1 / 15, 1.12), (1 / 4, 0.92), (1.0, 1.04), (2.0, 0.97)]


def build_session(tmp: Path) -> Path:
    rows, seed = [], 0

    def add(kind, cls, n, exp, t0=0.0, dt=1.4, run="", factor=1.0, bead=False, iso=100):
        nonlocal seed
        for i in range(n):
            seed += 1
            name = f"{kind}_{seed:04d}.CR2"
            t = t0 + i * dt
            FRAMES[name] = {"kind": kind, "t": t, "t_true": exp * iso / 100 * factor, "seed": seed, "bead": bead}
            if cls == "totality":
                FRAMES_TRANS[seed] = float(np.random.default_rng(1000 + seed).uniform(0.85, 1.15))
                rg = np.random.default_rng(5000 + int(run[1:]))
                FRAMES_GRAD[seed] = (GRAD * float(rg.uniform(0.5, 1.0)), float(rg.uniform(0, 2 * math.pi)))
                if run == EARLY_KNEE_RUN:
                    FRAMES_KNEE[seed] = 0.45
            rows.append({"path": str(tmp / name), "cls": cls, "auto_class": cls, "iso": iso, "exposure_s": exp,
                         "t_rel_s": t, "run": run, "timestamp": f"2024-04-08T15:{36 + int(t // 60):02d}:{int(t % 60):02d}",
                         "sharpness": 1.0 + (i % 3), "width": W, "height": H,
                         "sat_frac": 0.01 * math.pi * RM ** 2 / (W * H) if bead else 0.0})
    add("bias", "bias", 12, 1 / 4000, t0=-1000)
    add("flat", "flat", 12, 1 / 640, t0=-900)
    add("light", "contact", 3, 1 / 250, t0=-6, dt=1.0, run="R00", bead=True)
    t = 4.0
    for i, (exp, fac) in enumerate(LADDER):
        add("light", "totality", 5, exp, t0=t, run=f"R{i + 1:02d}", factor=fac)
        t += 5 * 1.4 + 2.0
    add("light", "contact", 3, 1 / 250, t0=t + 3, dt=1.0, run="R99", bead=True)
    keys = ["path", "cls", "auto_class", "iso", "exposure_s", "t_rel_s", "run", "timestamp", "sharpness",
            "width", "height", "sat_frac"]
    with open(tmp / "manifest.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    (tmp / "summary.json").write_text(json.dumps({"plate_scale": {"moon_radius_px": RM}}))
    return tmp


def _diamond_rings(rep: dict) -> dict:
    """How far (raw px) the bead in each finished diamond-ring picture (#1103) is from its true place."""
    a_ref = geometry(FRAMES[rep["alignment"]["ref_frame"]]["t"])        # the output grid (the reference frame) -> sky
    y0, _y1, x0, _x1 = rep["outputs"]["crop"]
    read = lambda f: cv2.imread(f, cv2.IMREAD_UNCHANGED).astype(np.float32).min(axis=-1) / 65535       # noqa: E731
    natural = read(next(f for f in rep["outputs"]["images"] if f.endswith("corona_natural_black-moon.tif")))
    natural_small = lambda shape: cv2.resize(natural, shape[::-1], interpolation=cv2.INTER_AREA)       # noqa: E731
    out = {}
    for name, d in rep["outputs"]["diamond_ring"].items():
        m = moon_pos(d["t_s"])
        ang = math.atan2(SUN[1] - m[1], SUN[0] - m[0]) + math.pi
        want = np.linalg.inv(a_ref) @ [m[0] + RM * math.cos(ang), m[1] + RM * math.sin(ang), 1.0]
        pic = read(next(f for f in d["files"] if f.endswith(".tif")))
        k = 2.0 if rep["resolution"] == "full" else 1.0                   # the pictures are made on half-size pixels
        at = (want[0] - x0 + 0.5) / k - 0.5, (want[1] - y0 + 0.5) / k - 0.5
        py, px = np.indices(pic.shape, np.float32)
        near = np.hypot(px - at[0], py - at[1]) < max(0.4 * RM, 14.0) / k  # (the inner corona is white too)
        ys, xs = np.nonzero(near & (pic > 0.985) & (natural_small(pic.shape) < 0.93))
        got = (xs.mean() + 0.5) * k - 0.5 + x0, (ys.mean() + 0.5) * k - 0.5 + y0
        out[name] = float(math.hypot(got[0] - want[0], got[1] - want[1]))
    return out


def main() -> int:
    F.read_mosaic = fake_read_mosaic
    quiet = Reporter("t", stream_human=io.StringIO())
    with tempfile.TemporaryDirectory() as td:
        sess = build_session(Path(td))
        me = sys.modules[__name__]
        _spawn.share(*((me, n) for n in ("FRAMES", "FRAMES_TRANS", "FRAMES_GRAD", "FRAMES_KNEE")))
        import os as _os
        extra = json.loads(_os.environ.get("HDR_EXTRA", "{}"))
        settings = load_config(overrides={"calibrate": {"workers": 2}, "hdr": {"workers": 2, "keep_work": True, **extra}})
        run_calibrate(layout.at(sess, "manifest.csv"), sess, settings, reporter=quiet)
        log = io.StringIO()
        rep = run_hdr(sess, settings, reporter=Reporter("t", stream_human=log))
        print(log.getvalue().strip().replace("\n", "\n  | "))
        al = rep["alignment"]
        print("alignment methods:", al["methods"], " ref run:", al["ref_run"])
        print(f"moon velocity {np.round(al['moon_velocity_px_s'], 3)} px/s (work grid; true {MOON_V} full / 2),"
              f" rotation rate {al['rotation_rate_deg_s']:.4f} deg/s (true {ROT_RATE})")

        # --- exposure factors vs truth (relative to the reference run)
        k = rep["exposure_factors"]["factor"]
        ref = al["ref_run"]
        # each run is scaled to its middle frame's haze; runs that could not be
        # normalised (all scales 1) carry their frames' mean weighted haze
        fbw = rep["frame_brightness_within_runs"]
        true_k = {}
        for i, (_, fac) in enumerate(LADDER):
            key = f"{i + 1:02d}"
            seeds = sorted(v["seed"] for v in FRAMES.values() if v["kind"] == "light"
                           and abs(v["t_true"] - LADDER[i][0] * fac) < 1e-12 and v["seed"] in FRAMES_TRANS)
            tr = [FRAMES_TRANS[sd] for sd in seeds]
            haze = tr[len(tr) // 2] if any(abs(x - 1) > 1e-6 for x in fbw.get(key, [])) else float(np.mean(tr))
            true_k[key] = fac * haze
        errs = {key: k[key] / k[ref] / (true_k[key] / true_k[ref]) - 1 for key in k}
        print("pair ratios:", rep["exposure_factors"]["pair_ratio"])
        print("exposure factor errors:", {key: f"{v * 100:+.1f}%" for key, v in sorted(errs.items())})
        # a run with no usable overlap (the 4 s run is clipped wherever its
        # neighbour has signal) keeps its neighbour's correction: not checked
        unmeasured = {b for pair, v in rep["exposure_factors"]["pair_ratio"].items()
                      if v[2].startswith("nominal: no usable") for b in [pair.split("->")[1]]}
        assert "05" in unmeasured and len(unmeasured) <= 2, unmeasured
        # with haze gradients a run's factor depends on where its overlap lies
        # (the gain fields absorb that; the radiance check below is what counts)
        assert max(abs(v) for key, v in errs.items() if key not in unmeasured) < 0.03 + GRAD, errs

        # --- alignment accuracy vs truth: where ref-grid points land in each frame
        ref_name = al["ref_frame"]
        a_ref = geometry(FRAMES[ref_name]["t"])
        pts = np.array([[SUN[0] + 1.5 * RM * math.cos(q), SUN[1] + 1.5 * RM * math.sin(q), 1] for q in np.linspace(0, 6.2, 16)])
        pts_ref = (np.linalg.inv(a_ref) @ pts.T)              # sky -> ref frame pixels
        # read the maps actually used from the work files (report has methods; recompute from stacks instead)
        # radiance check covers alignment quality end to end; here we check the Moon track speed
        # every frame's placement (frames.json: reference grid -> frame) against the true geometry
        fm = json.loads(layout.at(sess, "hdr/frames.json").read_text())
        errs_px = {}
        for f in fm["frames"]:
            true = np.linalg.inv(geometry(FRAMES[f["file"]]["t"])) @ pts.T
            used = np.asarray(f["m"]) @ pts_ref
            errs_px.setdefault(f["run"], []).append(float(np.sqrt(np.mean(np.sum((used[:2] - true[:2]) ** 2, 0)))))
        all_err = [e for v in errs_px.values() for e in v]
        print("placement error vs truth by run (px):", {k: round(max(v), 2) for k, v in sorted(errs_px.items())})
        # on a tripod the runs' links come from frames tens of pixels apart: each frame within 4 px. Through
        # a short lens the shortest run's corona is a few faint pixels, so its links are as loose (the
        # radiance check below is what shows whether that matters)
        lim_med, lim_max = (0.8, 4.0) if TRIPOD or SMALL else (0.5, 2.5)
        print(f"placement error median {np.median(all_err):.2f} px, largest {max(all_err):.2f} px "
              f"(limits {lim_med}, {lim_max})")
        assert np.median(all_err) < lim_med and max(all_err) < lim_max, errs_px
        v = np.array(al["moon_velocity_px_s"]) * 2           # work grid is half resolution here
        assert np.allclose(v, MOON_V, atol=0.08), v
        # map is ref->frame: opposite sense. How closely the rate can be measured depends on the image (#1050): the
        # frames are placed to about lim_med px, at the corona's structure about 1.5 Moon radii from the middle,
        # over the frames' time span, so the rate is known to about lim_med / (1.5 RM span) radians a second.
        # Full size that is 0.0009 deg/s, under the 0.0012 asked. Through a short lens (a Moon 30 px across) it is
        # 0.011 deg/s, four times the rate itself: the whole sequence turns the corona by a fifth of a pixel, and the
        # measured rate swings with the noise (0.0009 to 0.0027 deg/s in runs that differed only in the earthshine's
        # texture). There the frames' placement, checked above, is what the merge needs, and the rate isn't checked.
        ts_light = [f["t"] for f in FRAMES.values() if f["kind"] == "light"]
        span = max(ts_light) - min(ts_light)
        rot_known = math.degrees(lim_med / (1.5 * RM * span))
        print(f"rotation rate known to about {rot_known:.4f} deg/s from the placement and the image's size")
        if rot_known < ROT_RATE:
            assert abs(al["rotation_rate_deg_s"] + ROT_RATE) < max(0.0012, rot_known), al["rotation_rate_deg_s"]

        # --- linear radiance vs truth (sky coords -> ref frame grid)
        from eclipseproc.cli import tool_info
        (listed,) = [f for e in tool_info()["linear_files"] for f in e["files"]]
        lin = cv2.imread(str(sess / listed), cv2.IMREAD_UNCHANGED)[..., ::-1]
        geo = rep["geometry"]
        # the float file is cropped; find the crop offset by matching the full radiance grid size
        full = np.zeros((H, W, 3), np.float32)
        oy = ox = None
        work = layout.at(sess, "hdr/_work")
        oy, _, ox, _ = rep["outputs"]["crop"]
        full[oy:oy + lin.shape[0], ox:ox + lin.shape[1]] = lin
        inv = a_ref
        Xr = inv[0, 0] * xx + inv[0, 1] * yy + inv[0, 2]
        Yr = inv[1, 0] * xx + inv[1, 1] * yy + inv[1, 2]
        truth = corona(Xr, Yr).mean(axis=-1) + SKY   # WB makes the corona neutral; compare luminance
        lum = 0.25 * full[..., 0] + 0.5 * full[..., 1] + 0.25 * full[..., 2]
        rs = np.hypot(Xr - SUN[0], Yr - SUN[1])
        moon_mid = np.array(geo["moon_mid"])
        rmoon = np.hypot(xx - moon_mid[0], yy - moon_mid[1])
        prom = np.zeros_like(rs, bool)
        for a_, _ in ((0.5, 1.0), (2.3, 0.6), (4.0, 1.4)):
            prom |= np.hypot(Xr - (SUN[0] + (RS + 12 * K) * math.cos(a_)), Yr - (SUN[1] + (RS + 12 * K) * math.sin(a_))) < 40 * K
        ok = (lum > 0) & (rmoon > RM + 8 * K + (1 if SMALL else 0)) & ~prom & (VIGNET > 0.3)
        ratio = lum[ok] / truth[ok]
        scale = np.median(ratio)
        # seams: steps between runs show in the high-pass of log(radiance / truth);
        # a smooth gradient shared by all runs cannot be detected (and is not a seam)
        lr = np.where(ok, np.log(np.maximum(lum, 1e-9) / truth), 0).astype(np.float32)
        wv = ok.astype(np.float32)
        smooth = cv2.GaussianBlur(lr * wv, (0, 0), 60) / np.maximum(cv2.GaussianBlur(wv, (0, 0), 60), 1e-6)
        hpr = lr - smooth
        if SMALL:        # a few pixels' noise would read as seams; a seam between runs is longer than that
            hpr = cv2.GaussianBlur(hpr * wv, (0, 0), 2.0) / np.maximum(cv2.GaussianBlur(wv, (0, 0), 2.0), 1e-6)
        far = cv2.GaussianBlur(wv, (0, 0), 60) > 0.9                      # away from the coverage edge
        print("radiance / truth by distance from the Sun (normalised):")
        worst = 0.0
        for lo, hi in ((1.0, 1.1), (1.1, 1.3), (1.3, 1.7), (1.7, 2.2), (2.2, 3.0)):
            sel = ok & (rs >= lo * RM) & (rs < hi * RM)
            if sel.sum() < (40 if SMALL else 200):
                continue
            q = np.median(lum[sel] / truth[sel]) / scale
            scat = np.std(np.log(lum[sel] / truth[sel]))
            selh = sel & far
            seam = float(np.std(hpr[selh])) if selh.sum() > (40 if SMALL else 200) else 0.0
            worst = max(worst, abs(q - 1))
            worst_scatter = max(locals().get("worst_scatter", 0.0), seam)
            print(f"  {lo:.1f}-{hi:.1f} R: {q:.3f}  (pixel scatter {scat * 100:.1f}%, "
                  f"small-scale {seam * 100:.2f}%, {sel.sum()} px)")
        # seam map for inspection
        if __import__("os").environ.get("HDR_SEAMS"):
            cv2.imwrite(__import__("os").environ["HDR_SEAMS"], np.clip(128 + hpr * 2000 * far, 0, 255).astype(np.uint8))
        print("gain fields:", rep.get("gain_fields"))
        print("linearity knees:", {k_: v_["knee"] for k_, v_ in rep.get("linearity", {}).items()})
        assert worst < 0.06, worst                  # no dark crescent at the limb, no offsets
        # no seams between exposure runs (noise floor ~0.2%); through a short lens the streamers are a few
        # pixels apart, and the small-scale residual is about 0.5% without any seam
        assert worst_scatter < (0.006 if SMALL else 0.003), worst_scatter

        # --- structure sharpness: streamer contrast preserved (alignment blur would wash it out)
        sel = ok & (rs > 1.3 * RM) & (rs < 1.8 * RM)
        corr = np.corrcoef(np.log(lum[sel]), np.log(truth[sel]))[0, 1]
        print(f"log-radiance correlation with truth at 1.3-1.8 R: {corr:.4f}")
        assert corr > 0.97

        # --- outputs
        files = rep["outputs"]["images"]
        names = sorted(Path(f).name for f in files)
        print("images:", names)
        assert len(files) == 12, names
        print("frame methods:", al["methods"], "time-placed runs:", al.get("time_placed_runs"))
        assert any(m.startswith("time") for m in al["methods"]), al["methods"]   # the 4 s run
        print("earthshine:", rep["outputs"].get("earthshine"))
        print("contacts:", {k: [Path(x).name for x in v] for k, v in rep["outputs"].get("contacts", {}).items()})
        es = rep["outputs"].get("earthshine", {})
        found = es.get("moon_match") or {}
        print("moon match:", found)
        if SMALL:        # a Moon 60 px across: little contrast, but the Moon's face is still recognised
            assert 0 < es.get("contrast_to_noise", 0) < 5, es
            assert found.get("visible") and not found["mirrored"] and abs(found["north_deg"] - 40) <= 6, found
        else:
            assert es.get("contrast_to_noise", 0) > 5, es
            assert found["visible"] and not found["mirrored"] and abs(found["north_deg"] - 40) <= 6, found
        # earthshine vs the true lunar pattern, after removing the same smooth
        # glow model from the truth (it absorbs some large-scale pattern too)
        fl = cv2.imread(rep["outputs"]["earthshine"]["flattened"], cv2.IMREAD_UNCHANGED)[..., 1]
        half = fl.shape[0] // 2
        jj, ii = np.meshgrid(np.arange(fl.shape[1]) - half, np.arange(fl.shape[0]) - half)
        rgeo = rep["geometry"]["r_moon"]
        rho, th = np.hypot(jj, ii) / rgeo, np.arctan2(ii, jj)
        tr = earthshine(jj.astype(np.float32), ii.astype(np.float32))
        cols = [rho ** p_ for p_ in range(5)] + [f_(m_ * th) * rho ** (q_ + 1) for m_ in (1, 2, 3)
                                                 for q_ in range(3) for f_ in (np.cos, np.sin)]
        dsk = rho < 0.9
        a_ = np.column_stack([c_[dsk] for c_ in cols])
        tr_flat = tr[dsk] - a_ @ np.linalg.lstsq(a_, tr[dsk], rcond=None)[0]
        es_corr = float(np.corrcoef(fl[dsk], tr_flat)[0, 1])
        # sharp artefacts (frames dropping out) show in the residual's fine structure
        resid = np.zeros_like(fl)
        k_ = np.polyfit(tr_flat, fl[dsk], 1)
        resid[dsk] = fl[dsk] - np.polyval(k_, tr_flat)
        fine = resid - cv2.GaussianBlur(resid, (0, 0), 6)
        pix_noise = float(np.std((fl - cv2.GaussianBlur(fl, (0, 0), 1.0))[dsk]))
        es_art = float(np.std(cv2.GaussianBlur(fine, (0, 0), 2.0)[rho < 0.85]))
        print(f"earthshine: correlation with the true pattern {es_corr:.3f}; "
              f"fine-scale residual {es_art:.2f} vs pixel noise {pix_noise:.2f}")
        # a Moon 60 px across: the stack's detail contrast/noise is about 1.3 (asserted above), so noise limits
        # its match with the truth (0.89 measured; the full-size check's is 0.97)
        assert es_corr > (0.85 if SMALL else 0.9), es_corr
        assert len(rep["outputs"].get("contacts", {})) == 2
        ring_errors = _diamond_rings(rep)
        print("diamond rings: the bead", {k: f"{v:.1f} px off" for k, v in ring_errors.items()})
        assert set(ring_errors) == {"C2", "C3"} and max(ring_errors.values()) < max(0.03 * RM, 3.0), ring_errors
        # the folder to keep the results in: --keep DIR (dev/compare_runs.py check) or the first argument that
        # isn't an option (--tripod is one, and was once taken for a folder name)
        loose = [a for a in sys.argv[1:] if not a.startswith("--")]
        keep = (Path(sys.argv[sys.argv.index("--keep") + 1]) if "--keep" in sys.argv
                else Path(loose[0]) if loose else None)
        if keep:
            import shutil
            shutil.copytree(sess / "finished", keep, dirs_exist_ok=True, ignore=shutil.ignore_patterns("_work"))
    print("hdr check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
