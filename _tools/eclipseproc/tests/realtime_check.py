"""The real-time eclipse video (eclipseproc/realtime.py, #1016) on made-up eclipses with known answers.

Without arguments, its parts, at Dallas on 2024 April 8:
  * the schedule: from before first contact to after last, never backwards, second to third contact at its true
    length, the partial phases at the speed asked for; a partial eclipse has no real-time part;
  * the glare: contact pictures made from the light past the Moon's real limb, a known spread and a clock 1.7 s
    wrong give back both, and pictures that don't fit the limb's light give nothing;
  * the pictures: totality has no light but the corona and doesn't flicker; Baily's beads lie where the Moon's real
    limb lets the Sun through, on both sides; neighbouring frames never jump;
  * every frame says whether it is interpolated;
  * videos written at the same time are the same files as one after another, in the same order (#1202).

With --video, the timelapse stage end to end on timelapse_check's eclipse, in a folder with accents in its
name: one MP4 whose frames match its schedule and are counted as interpolated or photographed.

Run from the eclipseproc folder:  python tests/realtime_check.py [--video]
"""
from __future__ import annotations

import datetime as dt
import functools
import io
import math
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
import eclipseproc  # noqa: E402,F401  (finds astrocore)
from astrocore import lunarlimb  # noqa: E402
from astrocore import sunmoon as ephem  # noqa: E402
from eclipseproc import realtime as rt  # noqa: E402
from eclipseproc import timelapse as tl  # noqa: E402
from eclipseproc.config import load_config  # noqa: E402
from astrocore import layout  # noqa: E402

UTC = dt.timezone.utc
SITE = {"lat": 32.7767, "lon": -96.797, "h": 131.0}
W, H, R = 960, 540, 97.2
BAD = 0


def check(ok, what):
    global BAD
    BAD += not ok
    print(("ok   " if ok else "FAIL ") + what)


def make_sky():
    mean = ephem.local_circumstances(dt.datetime(2024, 4, 8, 12, tzinfo=UTC), SITE["lat"], SITE["lon"], SITE["h"])
    contacts = {k: mean[k] for k in ("C1", "C2", "C3", "C4", "max")}
    cam = {"mirrored": False, "psi0_deg": 21.0, "drift_deg_per_h": 0.4, "t0": contacts["C1"]}
    q = ephem.circumstances(contacts["max"], SITE["lat"], SITE["lon"], SITE["h"])["parallactic_deg"]
    view = tl.View(cam, "zenith-fixed", q, SITE, dt.timedelta(0), -5, contacts, R, (W / 2, H / 2))
    return rt.Sky(view, rt.contacts_now(view, contacts, "total"))


def schedule_check(sky):
    k = sky.contacts
    f = rt.schedule(k, 24, 60, 60)
    t = [x for x, _s in f]
    d = np.diff([x.timestamp() for x in t])
    check(t[0] < k["C1"] and t[-1] > k["C4"] and d.min() > 0, "from before first contact to after last, always forwards")
    true = (k["C3"] - k["C2"]).total_seconds()
    shown = sum(k["C2"] <= x < k["C3"] for x in t) / 24
    check(abs(shown - true) < 0.1, f"totality lasts {shown:.2f} s in the video, {true:.2f} s in the sky")
    lo, hi = k["C2"] - dt.timedelta(seconds=59.5), k["C3"] + dt.timedelta(seconds=59.5)
    check(all(abs(s - 1) < 0.02 for x, s in f if lo < x < hi), "real time from a minute before to a minute after")
    check(abs(d[:500].max() * 24 - 60) < 1e-6 and len(f) / 24 < 11 * 60, f"partial phases 60 times faster; {len(f) / 24 / 60:.1f} min in all")
    check(np.max(np.abs(np.diff(np.log(d)))) < 0.15, "the clock changes speed gradually")
    whole = rt.schedule(k, 2, 1, 60)
    check(abs(len(whole) / 2 - (k["C4"] - k["C1"]).total_seconds() - 2 * rt.EDGE_S) < 2, "speed 1: the whole eclipse in real time")
    part = rt.schedule({**k, "C2": None, "C3": None}, 24, 60, 60)
    check(len({round(s, 6) for _t, s in part}) == 1, "a partial eclipse runs at one speed")
    ft = rt.filter_times(k, [k["C2"] - dt.timedelta(seconds=9), k["C3"] + dt.timedelta(seconds=1)])
    check([round(abs((a - b).total_seconds())) for a, b in zip(ft, (k["C2"], k["C3"]), strict=True)] == [9, 9],
          "the filter comes off with the first contact photograph, and goes on as long after third contact")


def spread(d):
    return 700.0 * (1 + (d / 0.11) ** 2) ** -1.1


def shots(sky, wrong_s, scramble=False):
    """Contact pictures as the camera would give them, stamped by a clock `wrong_s` fast."""
    out, size, r, at = [], (360, 520), 110.0, (262.0, 171.0)
    yy, xx = np.indices(size, np.float32)
    rng = np.random.default_rng(3)
    k = sky.contacts
    for name, s in [("C2", x) for x in (-8, -6.5, -5, -3.5, -2, -0.5, 1, 4)] + [("C3", x) for x in (-4, -1, 0.5)]:
        t = k[name] + dt.timedelta(seconds=s)
        c, limb = sky.at(t), sky.limb(t)
        f = rt.light(c, limb) * (math.exp(rng.normal(0, 2.5)) if scramble else 1)
        north = np.linalg.inv(rt.display_matrix(sky.view.cam, t, "north", 0.0))
        a = np.radians(limb.pa)
        px = np.array(at)[:, None] + north @ np.stack([-np.sin(a), -np.cos(a)]) * r
        pic = np.where(np.hypot(xx - at[0], yy - at[1]) < r, 40.0, 900.0).astype(np.float32)
        lit = np.flatnonzero(f > 1e-9)
        for p in np.array_split(lit, 30) if lit.size else []:
            if p.size:
                x, y = (px[:, p] * f[p]).sum(1) / f[p].sum()
                pic += f[p].sum() * spread(np.hypot(xx - x, yy - y) / r).astype(np.float32)
        pic = np.minimum(pic * rng.normal(1, 0.02, size), 4e5).astype(np.float32)
        out.append({"t": t + dt.timedelta(seconds=wrong_s), "pic": pic, "seen": pic < 3.6e5, "moon": (*at, r), "north": north})
    return out


def glare_check(sky):
    for wrong in (1.7, -2.4):
        got = rt.measure_glare(shots(sky, wrong), sky)
        check(abs(got["clock_s"] + wrong) <= 0.3, f"a clock {wrong:+.1f} s wrong is found ({-got['clock_s']:+.1f} s)")
        if got["spread"] is not None:
            err = np.abs(got["spread"][3:7] / spread(np.array(rt.RINGS[3:7])) - 1)
            check(err.max() < 0.25, f"the glare's spread comes back within 25 % (worst {err.max() * 100:.0f} %)")
    check(rt.measure_glare(shots(sky, 0.0, scramble=True), sky)["spread"] is None, "pictures that don't fit the limb's light are not used")
    check(rt.measure_glare(shots(sky, 0.0)[:2], sky)["spread"] is None, "two pictures are too few")


def make_scene(sky):
    yy, xx = np.indices((H, W), np.float32)
    rr = np.hypot(xx - W / 2, yy - H / 2) / R
    cor = np.where((rr > 1.0) & (xx > 60), 3.0 * np.maximum(rr, 1) ** -6, 0)
    cor = cor * np.random.default_rng(5).normal(1, 0.003, cor.shape)
    hdr = np.repeat(cor[..., None], 3, -1).astype(np.float32)
    hs = load_config()["hdr"]
    c = sky.at(sky.contacts["max"])
    layer = rt.corona_layer(hdr, hs, (W / 2, H / 2), R, c["sd_moon_deg"] * 3600 * c["scale"])
    n = 2 * int(1.1 * R) + 1
    y, x = np.indices((n, n), np.float32)
    d = np.hypot(x - (n - 1) / 2, y - (n - 1) / 2)
    sun = (0.9 * np.clip(R - d + 0.5, 0, 1)).astype(np.float32)
    return rt.Scene((W, H), sky, sun, (1, 0.6, 0.16), layer, rt.Glare(None, layer["near"]))


def picture_check(sky):
    sc, k = make_scene(sky), sky.contacts
    yy, xx = np.indices((H, W), np.float32)
    seen, face = [], []
    for u in np.linspace(0.04, 0.96, 12):
        t = k["C2"] + (k["C3"] - k["C2"]) * float(u)
        g = sc.open(t).astype(np.float32).mean(-1)
        c = sky.at(t)
        mx, my = np.array((W / 2, H / 2)) + c["moon"]
        d = np.hypot(xx - mx, yy - my)
        rm = c["sd_moon_deg"] * 3600 * c["scale"]
        face.append(g[d < rm - 2].max())
        rr = np.hypot(xx - W / 2, yy - H / 2) / R
        seen.append(g[(rr > 1.2) & (rr < 1.6)].mean())
    check(max(face) <= 2, f"the Moon is black in totality (brightest pixel {max(face):.0f} of 255)")
    check(np.ptp(seen) / np.mean(seen) < 0.002, f"the corona doesn't flicker ({np.ptp(seen) / np.mean(seen) * 100:.2f} %)")
    beads = []
    for name, s in (("C2", -0.8), ("C3", 0.8)):
        t = k[name] + dt.timedelta(seconds=s)
        g = sc.open(t).astype(np.float32).min(-1)
        c, limb = sky.at(t), sky.limb(t)
        f = rt.light(c, limb)
        centre = np.array((W / 2, H / 2)) + c["moon"]
        p = centre[:, None] + sky.to_video(t, limb.pa) * (limb.radius * 3600 * c["scale"])
        v = g[np.rint(p[1]).astype(int), np.rint(p[0]).astype(int)]
        white = v > 250
        lit = f > 0.02 * f.max()
        far = np.array([np.min(np.abs((limb.pa[lit] - a + 180) % 360 - 180)) for a in limb.pa[white]])
        check(white.any() and far.max() < 3, f"{name}: the beads lie where the limb lets the Sun through (within {far.max() if far.size else math.nan:.1f} deg)")
        runs = np.count_nonzero(np.diff(white.astype(int)) == 1)
        most = np.count_nonzero(np.diff((f > 1e-5 * f.max()).astype(int)) == 1)
        beads.append(runs)
        check(1 <= runs <= most, f"{name}: {runs} separate beads, no more than the limb has gaps ({most})")
    check(max(beads) >= 2, "beads, not one bright spot")
    for name in ("C2", "C3"):
        fr = [sc.open(k[name] + dt.timedelta(seconds=float(s))).astype(np.float32).mean() for s in np.arange(-6, 6, 1 / 24)]
        step = np.abs(np.diff(fr))
        check(step.max() < 1.5, f"{name}: no jump between neighbouring frames (largest change {step.max():.2f} of 255)")
    a, b = (sc.filtered(k["C1"] + dt.timedelta(seconds=s)).astype(np.float32).sum() for s in (-20, 400))
    check(b < 0.995 * a, "after first contact the Moon covers a part of the Sun")


def limb_check():
    """The ring the video's Moon uncovers (#1073): coloured noise in the corona's first pixels past the Moon isn't
    carried inward, a prominence is, and the brightness goes on as the corona's does."""
    yy, xx = np.indices((H, W), np.float32)
    d, a = np.hypot(xx - W / 2, yy - H / 2), np.degrees(np.arctan2(yy - H / 2, xx - W / 2))
    rng = np.random.default_rng(8)
    start = 1.05 * R + 2 * np.cos(np.radians(2 * a))                      # where the photographs begin
    lum = 3.0 * np.maximum(d / R, 0.5) ** -6
    pic = np.repeat(lum[..., None], 3, -1)
    pink = np.exp(-(((a - 40 + 180) % 360 - 180) / 2.5) ** 2 / 2) * (d < 1.15 * R)
    pic *= 1 + pink[..., None] * np.array([3.0, 0.0, 0.6])
    truth = pic.copy()
    noisy = (d >= start) & (d < start + 2.5)
    pic[noisy] *= rng.uniform(0, 2.5, (int(noisy.sum()), 3))
    good = d >= start
    pic[~good] = 0
    out = rt.fill_inward(pic.astype(np.float32), good, (W / 2, H / 2), 1.05 * R)
    ring = (d > 0.99 * R) & (d < start + 2.5)
    colour = lambda p: np.ptp(p, axis=-1) / np.maximum(p.mean(-1), 1e-9)  # noqa: E731
    plain, prom = ring & (pink < 0.01), ring & (np.abs((a - 40 + 180) % 360 - 180) < 1)
    check(np.percentile(colour(out)[plain], 99) < 0.05, "the uncovered ring next to the Moon has the corona's colour "
          f"(99 % of it within {np.percentile(colour(out)[plain], 99):.3f} of grey)")
    red = out[prom][:, 0].mean() / out[prom][:, 1].mean()
    check(red > 2.5, f"a prominence is carried on inward, red over green {red:.1f} (4 in the scene)")
    err = np.abs(out[plain].mean(-1) / truth[plain].mean(-1) - 1)
    check(np.percentile(err, 95) < 0.12, f"its brightness is within 12 % of the corona's (95 % of it within {np.percentile(err, 95) * 100:.0f} %)")
    far = d > start + 12
    check(np.array_equal(out[far], pic[far].astype(np.float32)), "the corona further out isn't touched")


def words_check(sky):
    t0 = sky.contacts["C1"] + dt.timedelta(minutes=5)
    sec = lambda s: t0 + dt.timedelta(seconds=s)               # noqa: E731
    p = rt.Photos([sec(0), sec(1.5), sec(3), sec(300)])
    for s, step, at, text in ((-9, 2.5, False, "INTERPOLATED: before the first photograph"), (1.0, 2.5, True, "PHOTOGRAPHED MOMENT"),
                              (0.75, 1 / 24, False, "INTERPOLATED between photographs 1.5 s apart"), (1.5, 1 / 24, True, "INTERPOLATED between photographs 1.5 s apart"),
                              (150, 2.5, False, "INTERPOLATED: no photograph for 4 min 57 s"), (400, 2.5, False, "INTERPOLATED: after the last photograph")):
        got = p.say(sec(s), step)
        check(got == (at, text), f"{s:6} s, {step:.2f} s a frame: {got[1]}")
    # beads are named only while the picture is drawn without the solar filter (#1074)
    k, named = sky.contacts, {True: 0, False: 0}
    for name in ("C2", "C3"):
        for s in np.arange(-30, 30.1, 0.5):
            t = k[name] + dt.timedelta(seconds=float(s))
            for filtered in (True, False):
                named[filtered] += "diamond" in rt.phase_text(sky, t, sky.at(t), "total", filtered)
    check(named[True] == 0 and named[False] >= 40, f"beads and diamond ring named {named[True]} times through a filter, {named[False]} without")
    img = np.zeros((H, W, 3), np.uint8)
    info = {"time": "", "phase": "", "speed": "", "ticks": [], "marks": [], "now": 0, "photo": p.say(sec(150), 2.5)}
    check(rt.draw_text(img, sky, info, "none").any(), "the mark on interpolated frames stays when the other text is off")


def together_check():
    rng = np.random.default_rng(1202)
    pictures = rng.integers(0, 255, (12, 90, 160, 3), np.uint8)
    said = {}
    with tempfile.TemporaryDirectory() as td:
        def videos(folder):
            def write(name, shift, tick):
                sink = tl.VideoSink(folder / f"{name}.mp4", (160, 90), 12, folder / f"{name}.gif", 80, 6)
                for i in range(12):
                    sink.write(np.roll(pictures[i], shift, axis=1))
                    tick()
                return [str(folder / f"{name}.mp4"), *sink.close()], {"frames": 12}, f"{name} written"
            return [tl.Video(n, 12, functools.partial(write, n, k)) for k, n in enumerate(("stepping", "smooth", "realtime"))]
        for workers in (1, 3):
            folder = Path(td) / str(workers)
            folder.mkdir()
            log = io.StringIO()
            files, stats = tl.write_videos(videos(folder), (160, 90), workers, tl.Reporter("t", stream_human=log))
            said[workers] = [(Path(f).name, Path(f).read_bytes()) for f in files], list(stats), log.getvalue().splitlines()
    check(said[1][:2] == said[3][:2], "three videos at once: the same files, in the same order, as one after another")
    # (one video can be written before the others' last frames, so the line may stand after its "written", #1651)
    written = [ln for ln in said[3][2] if ln.endswith(" written")]
    progress = [ln for ln in said[3][2] if "/36" in ln]
    check(progress == ["  writing the videos (stepping, smooth, realtime) 36/36"]
          and written == ["stepping written", "smooth written", "realtime written"], f"one line of progress for them all ({said[3][2]})")


def video_check():
    import cv2

    import _spawn
    import timelapse_check as T
    from eclipseproc import frames as F
    from eclipseproc.calibrate import run_calibrate
    from eclipseproc.composite import run_composite
    F.read_mosaic = T.fake_read_mosaic
    with tempfile.TemporaryDirectory() as td:
        home = Path(td) / "Éclipse ß 日食"
        home.mkdir()
        sess, _tot = T.build(home)
        _spawn.share((sys.modules["timelapse_check"], "FR"))
        settings = load_config(overrides={
            "calibrate": {"workers": 2}, "composite": {"workers": 2},
            "general": {"site_lat": T.T.LAT, "site_lon": T.T.LON, "site_height_m": T.T.HGT},
            "timelapse": {"versions": ["realtime"], "width": W, "height": H, "fps": 6, "realtime_partial_speed": 300,
                          "realtime_pad_s": 20, "workers": 2}})
        quiet = tl.Reporter("t", stream_human=io.StringIO())
        run_calibrate(layout.at(sess, "manifest.csv"), sess, settings, reporter=quiet)
        run_composite(sess, settings, reporter=quiet)
        log = io.StringIO()
        rep = tl.run_timelapse(sess, settings, reporter=tl.Reporter("t", stream_human=log))
        print("  | " + "\n  | ".join(x for x in log.getvalue().splitlines() if "/" not in x))
        v = rep["videos"].get("realtime", {})
        check([Path(f).name for f in rep["files"]] == ["eclipse_realtime.mp4"], "one MP4 and nothing else")
        cap = cv2.VideoCapture(str(layout.at(sess, "timelapse/eclipse_realtime.mp4")))
        n, bright = 0, []
        while True:
            ok, f = cap.read()
            if not ok:
                break
            n += 1
            bright.append(float(f[60:440].mean()))
        cap.release()
        check(v and abs(n - v["frames"]) <= 1, f"{n} frames, {v.get('frames')} planned")
        check(v and v["interpolated_frames"] + v["photographed_moments"] == v["frames"] and v["interpolated_frames"] > 0
              and v["photographed_moments"] > 0, f"{v.get('interpolated_frames')} interpolated, {v.get('photographed_moments')} at a photograph")
        check(len(bright) > 100 and min(bright[2:-2]) > 0.05, "no empty frame")


def main() -> int:
    if "--video" in sys.argv:
        video_check()
    else:
        sky = make_sky()
        assert lunarlimb.DATA.exists()
        schedule_check(sky)
        glare_check(sky)
        picture_check(sky)
        limb_check()
        words_check(sky)
        together_check()
    print("real-time video: " + (f"{BAD} FAILED" if BAD else "all passed"))
    return 1 if BAD else 0


if __name__ == "__main__":
    raise SystemExit(main())
