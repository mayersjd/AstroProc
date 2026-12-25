"""The contact photographs in the stepping and smooth videos (#1014): contacts.contact_look and
_brightness_from_others, on a drawn second contact.

The scene: a corona, a bead on the upper left limb with its glare, and a photograph of them whose bright end is
saturated and whose faint end is lost in the dark, so the HDR has to fill in. The HDR's own Moon stands 5 px away.

  * outside the Moon the picture is the scene's within a few percent: no band next to the Moon, no step where the
    photograph gives way to the HDR;
  * the edge of the saturated part is soft;
  * the Moon is black away from the bead, with no crescent of the HDR's corona on it, and the glare fades on it;
  * a small bead beside the red chromosphere: the corona on the far side keeps its own colour and brightness (#1194);
  * a very short exposure, whose read noise is as bright as glare, with no bead: the Moon is black and its edge is
    the corona's, with no specks (#1195);
  * a frame matched to the HDR on its glare takes the brightness of the frames next to it.

Run from the eclipseproc folder:  python tests/contact_video_check.py
"""
from __future__ import annotations

import datetime as dt
import math
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import eclipseproc  # noqa: E402,F401  (finds astrocore)
from eclipseproc import contacts, render as rd  # noqa: E402
from eclipseproc import timelapse as tl  # noqa: E402
from eclipseproc.config import load_config  # noqa: E402

H, W, R = 540, 960, 105.0
yy, xx = np.indices((H, W), np.float32)
BAD = 0


def check(ok, what):
    global BAD
    BAD += not ok
    print(("ok   " if ok else "FAIL ") + what)


def fade_check() -> None:
    """The corona of the two videos fades where its data ends in each direction (#1102). The camera's frame cuts it
    1.35 Sun radii from the middle on the left; on the right it goes on to 2.6."""
    hs = load_config()["hdr"]
    cx, cy = W / 2, H / 2
    rr = np.hypot(xx - cx, yy - cy)
    hv = (rr > 1.05 * R) & (rr < 2.6 * R) & (xx > cx - 1.35 * R)
    hdr = np.where(hv[..., None], (3.0 * np.maximum(rr / R, 0.6) ** -3)[..., None], 0).astype(np.float32).repeat(3, -1)
    hole = ~hv & (rr < 1.25 * R)
    qm = rd.quality_map(hdr.mean(-1), hv, 1.05 * R, hs, center=(cx, cy))
    rep = type("Rep", (), {"info": lambda *_a: None})()
    at = lambda a, r: float(a[int(cy), int(cx + r * R)])  # noqa: E731
    auto = tl._corona_alpha(hv, hole, qm, rr, (cx, cy), R, 1.05 * R, {"corona_fade": "auto"}, rep)
    circle = tl._corona_alpha(hv, hole, qm, rr, (cx, cy), R, 1.05 * R, {"corona_fade": [1.05, 1.35]}, rep)
    check(at(auto, 1.8) > 0.2 and at(circle, 1.8) == 0, f"away from the cut the corona shows 1.8 Sun radii out ({at(auto, 1.8):.2f}; {at(circle, 1.8):.2f} on a circle)")
    ends = np.abs(np.diff(auto, axis=1))[:, :-1] * (np.abs(xx - (cx - 1.35 * R)) < 3)[:, :-2]
    check(ends.max() < 0.06, f"no edge where the frame cuts it (largest step {ends.max():.3f})")
    weak = {**qm, "alpha": np.where((rr > 1.05 * R) & (rr < 1.05 * R + 3), 0.05, qm["alpha"])}     # noise at the edge
    ring = tl._corona_alpha(hv, hole, weak, rr, (cx, cy), R, 1.05 * R, {"corona_fade": "auto"}, rep)
    check(ring[(rr > R) & (rr < 1.05 * R + 2.5) & (xx > cx)].min() > 0.9, "no dark line where the photographed corona begins")
    check(at(auto, 1.02) > 0.95, "next to the Sun it shows in full, the ring behind the HDR's Moon too")


def band_check() -> None:
    """The clean Sun that fills the Moon's edge in the partial phases matches the photograph beside it (#1015), when
    haze has dimmed the photograph's limb by a quarter against its middle."""
    s, r = 301, 130.0
    y, x = np.indices((s, s), np.float32)
    rs, c = np.hypot(x - 150, y - 150), (s - 1) / 2
    clean = np.where(rs < r, 1 - 0.6 * (1 - np.sqrt(np.clip(1 - (rs / r) ** 2, 0, 1))), 0).astype(np.float32)
    photo = clean * (1 - 0.25 * (rs / r) ** 2) + np.random.default_rng(2).normal(0, 0.01, clean.shape).astype(np.float32)
    band = 5.0
    for sep in (0.4, 1.0, 1.7):
        d = np.hypot(x - c - sep * r * 0.8, y - c - sep * r * 0.6) - 1.04 * r
        got = tl._match_beside(clean, photo, (d > band) & (d < 4 * band) & (rs < 0.98 * r), r)
        for name, part in (("limb", (rs > 0.8 * r) & (rs < 0.97 * r)), ("middle", rs < 0.5 * r)):
            sel = (d > 0) & (d < band) & part
            if sel.sum() < 60:
                continue
            before, after = clean[sel].mean() / photo[sel].mean(), got[sel].mean() / photo[sel].mean()
            check(abs(after - 1) < 0.03, f"separation {sep}, the {name}: the band {before:.3f} of the photograph beside it, now {after:.3f}")


def red_limb_check(corona, hdr, hv, st, moon, tone_r, bead, past) -> None:
    """A photograph just before third contact (#1194): a bead with little glare, and 60 degrees of red chromosphere to
    either side of it. The photograph is good only on them, and their light isn't glare: carried on over the corona, it
    turned it pink."""
    d, ang = np.hypot(xx - moon[0], yy - moon[1]) - moon[2], np.arctan2(yy - moon[1], xx - moon[0])
    off = np.abs((ang - math.radians(225) + np.pi) % (2 * np.pi) - np.pi)
    arc = np.exp(-(d / 6.0) ** 2) * (off < math.radians(60)) * (d > -0.5)
    light = (12.0 * (1 + (bead / 3) ** 2) ** -1.25)[..., None] * np.array([1.0, 1.0, 1.1]) + arc[..., None] * np.array([26.0, 9.0, 12.0])
    scene = (corona * past[..., None] + light).astype(np.float32)
    lw = scene.mean(-1) * 0.006                                        # the corona itself is too faint to be used
    fr = (scene + np.random.default_rng(5).normal(0, 0.05, scene.shape)).astype(np.float32)
    w = tl._smooth01((lw - 0.01) / 0.04)
    y = contacts.contact_look(fr, hdr, hv, np.minimum(lw, 1).astype(np.float32), np.ones((H, W), np.float32), w, st, moon, tone_r)
    want = rd.apply_natural(corona.astype(np.float32), st["params"], tone_r) * st["alpha"][..., None]
    far = hv & (past > 0.99) & (bead > 1.5 * R) & (np.hypot(xx - W / 2, yy - H / 2) < 1.6 * R)
    got, true = y[far].mean(0), want[far].mean(0)
    hue = (got[0] / got[1]) / (true[0] / true[1])
    check(abs(hue - 1) < 0.05, f"a red limb and a small bead: the corona's red over green on the far side is {hue:.2f} of its own")
    check(abs(got.mean() / true.mean() - 1) < 0.05, f"...and it is {got.mean() / true.mean():.2f} as bright")


def short_exposure_check(corona, hdr, hv, st, moon, tone_r, past) -> None:
    """A photograph of 1/4000 s just after second contact (#1195): next to no light, and read noise that is a fifth of the
    inner corona once it is raised to the HDR's brightness, on faint glare that is real. Between the HDR's Moon and this
    one's, the HDR is filled in from the corona outside."""
    rng = np.random.default_rng(6)
    d = np.hypot(xx - moon[0] + 0.7 * R, yy - moon[1] + 0.7 * R)
    scene = corona * past[..., None] + (0.8 * np.exp(-d / (0.5 * R)))[..., None]
    fr = (scene + rng.normal(0, 1.8, scene.shape)).astype(np.float32)
    lw = np.maximum(fr.mean(-1), 0) * 0.0004
    hole = ~hv & (np.hypot(xx - W / 2, yy - H / 2) < 1.25 * R)
    full = np.where(hole[..., None], corona, hdr).astype(np.float32)
    state = {**st, "hdr_filled": hv | hole}
    y = contacts.contact_look(fr, full, hv, lw.astype(np.float32), np.ones((H, W), np.float32), tl._smooth01((lw - 0.01) / 0.04),
                              state, moon, tone_r) * 255
    want = rd.apply_natural((corona * past[..., None]).astype(np.float32), st["params"], tone_r) * st["alpha"][..., None] * 255
    face, edge = past == 0, (past > 0.99) & (np.hypot(xx - moon[0], yy - moon[1]) < moon[2] + 4)
    check(y[face].max() < 1, f"a very short exposure: the Moon is black ({y[face].max():.1f} of 255 at most)")
    off = np.abs(y - want)[edge]
    check(np.percentile(off, 99) < 16, f"...and its edge has no specks (99 % within {np.percentile(off, 99):.0f} of 255)")


def main() -> int:
    fade_check()
    band_check()
    hs = load_config()["hdr"]
    cx, cy = W / 2, H / 2
    rr = np.hypot(xx - cx, yy - cy)
    corona = np.repeat((3.0 * np.maximum(rr / R, 0.6) ** -6)[..., None], 3, -1).astype(np.float32) * [1.0, 1.0, 1.02]
    hdr_moon, moon = (cx, cy, R * 1.04), (cx + 4, cy + 3, R * 1.04)
    hv = (np.hypot(xx - hdr_moon[0], yy - hdr_moon[1]) > hdr_moon[2] + 1) & (rr < 2.4 * R)
    hdr = np.where(hv[..., None], corona, 0).astype(np.float32)
    params = rd.natural_params(hdr, hv, hs, (cx, cy), hdr_moon[2])
    alpha = np.clip((2.2 * R - rr) / (0.8 * R), 0, 1).astype(np.float32)
    st = {"hdr_max": float(np.percentile(hdr[hv], 99.9)), "params": params, "alpha": alpha, "r_moon": hdr_moon[2]}
    a = math.radians(225)
    bead = np.hypot(xx - moon[0] - moon[2] * math.cos(a), yy - moon[1] - moon[2] * math.sin(a))
    past = np.clip(np.hypot(xx - moon[0], yy - moon[1]) - moon[2] + 0.5, 0, 1)
    rng = np.random.default_rng(4)
    tone_r = np.maximum(rr, hdr_moon[2] + 1)
    for name, strength in (("a small bead", 3e2), ("a diamond ring", 6e3)):
        light = (strength * (1 + (bead / 4) ** 2) ** -1.25)[..., None] * np.array([1.0, 0.95, 0.9])
        scene = (corona * past[..., None] + light).astype(np.float32)
        lw = scene.mean(-1) * 0.02                                     # clipped at 50, faint below 0.5
        fr = np.minimum(scene, 50.0) + rng.normal(0, 0.03, scene.shape)
        w = tl._smooth01((lw - 0.01) / 0.04)
        y = contacts.contact_look(fr.astype(np.float32), hdr, hv, np.minimum(lw, 1).astype(np.float32),
                             np.ones((H, W), np.float32), w, st, moon, tone_r)
        want = rd.apply_natural(scene, params, tone_r) * alpha[..., None]
        soft = lambda v: cv2.GaussianBlur(v.astype(np.float32).mean(-1), (0, 0), 1.5)  # noqa: E731
        off = np.abs(soft(y) - soft(want))
        ring = (past > 0.99) & (np.hypot(xx - moon[0], yy - moon[1]) > moon[2] + 3) & (rr < 1.9 * R) & (lw < 0.6)
        check(np.percentile(off[ring], 99) < 0.06, f"{name}: outside the Moon, the scene within {np.percentile(off[ring], 99):.3f} (99 % of it)")
        near = ring & (np.hypot(xx - moon[0], yy - moon[1]) < moon[2] + 9) & (bead > 0.6 * R)
        check(off[near].max() < 0.06, f"{name}: no band beside the Moon (largest difference {off[near].max():.3f})")
        lum = y.mean(-1)
        face = np.hypot(xx - moon[0], yy - moon[1]) < moon[2] - 2
        check(lum[face & (bead > 0.95 * R)].max() < 0.01, f"{name}: the Moon is black away from the bead ({lum[face & (bead > 0.95 * R)].max():.3f})")
        if strength > 1e3:
            step = np.abs(np.diff(lum, axis=1))[:, :-1]
            edge = (lum[:, :-2] < 0.98) & (np.hypot(xx - moon[0], yy - moon[1])[:, :-2] < moon[2] - 3)
            check(step[edge].max() < 0.25, f"{name}: the saturated part's edge is soft on the Moon (largest step {step[edge].max():.2f})")
            check(lum[bead < 3].min() > 0.98, f"{name}: the bead is white")
    red_limb_check(corona, hdr, hv, st, moon, tone_r, bead, past)
    short_exposure_check(corona, hdr, hv, st, moon, tone_r, past)
    t0 = dt.datetime(2024, 4, 8, 18, 40, tzinfo=dt.timezone.utc)
    items = [{"key": f"{kind[0]}{s}", "kind": kind, "t": t0 + dt.timedelta(seconds=s)} for kind, s in
             (("contact", -8), ("contact", -2), ("totality", 5), ("totality", 10), ("totality", 15))]
    done = {"c-8": {"k": 0.02}, "c-2": {"k": 0.9}, "t5": {"k": 1.0}, "t10": {"k": 1.1}, "t15": {"k": 0.95}}
    got = [tl._brightness_from_others(x, items, done) for x in items]
    check(got == [1.0, None, None, None, None], f"only the frame matched on its glare takes its neighbours' brightness ({got})")
    print("contact video: " + (f"{BAD} FAILED" if BAD else "all passed"))
    return 1 if BAD else 0


if __name__ == "__main__":
    raise SystemExit(main())
