"""Derotation (derotate.py): a turning planet's stacks turned back to one time, the axis found from the
stacks, combined, and the rotation timelapse; against a known answer (a textured globe rendered at
each time). `python -m pytest tests/test_derotate.py`."""
from __future__ import annotations

import datetime as dt
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from planetproc import config, derotate  # noqa: E402
from astrocore import scales as S  # noqa: E402
from astrocore.lucky import sources  # noqa: E402
from astrocore import layout  # noqa: E402

JUPITER_H = config.planet_profile(config.load_config(), "Jupiter")["rotation_period_h"]   # the period derotation uses

rng0 = np.random.default_rng(5)
SPOTS = [(rng0.uniform(-0.9, 0.9), rng0.uniform(-math.pi, math.pi), rng0.uniform(0.05, 0.12),
          rng0.choice([-1.0, 1.0])) for _ in range(60)]


def texture(lat, lon):
    """Belts and zones, and spots fixed on the globe (some bright, some dark)."""
    t = 0.72 + 0.12 * np.sin(lat * 7.0) + 0.05 * np.sin(lat * 19.0 + 0.7)
    for la, lo, size, sign in SPOTS:
        d = np.arccos(np.clip(np.sin(lat) * math.sin(la) + np.cos(lat) * math.cos(la) * np.cos(lon - lo), -1, 1))
        t = t + sign * 0.15 * np.exp(-(d / size) ** 2)
    return t


def render(n, cx, cy, R, pole_deg, tilt_deg, ratio, alpha_deg, h=None):
    """The globe at rotation angle alpha (deg; prograde about the pole), seen from the Earth: an
    orthographic picture (n x n, or h x n), limb-darkened."""
    h = h or n
    y, x = np.mgrid[0:h, 0:n].astype(np.float64)
    th = math.radians(pole_deg)
    nv, ev = (math.cos(th), math.sin(th)), (math.sin(th), -math.cos(th))
    D = math.radians(tilt_deg)
    q = math.sqrt((ratio * math.cos(D)) ** 2 + math.sin(D) ** 2)
    dx, dyu = x - cx, -(y - cy)
    X = (dx * ev[0] + dyu * ev[1]) / R
    Y = (dx * nv[0] + dyu * nv[1]) / (R * q)
    rho2 = X * X + Y * Y
    Z = np.sqrt(np.clip(1 - rho2, 0, 1))
    yb = Y * math.cos(D) + Z * math.sin(D)
    zb = -Y * math.sin(D) + Z * math.cos(D)
    lat = np.arcsin(np.clip(yb, -1, 1))
    lon = np.arctan2(X, zb) - math.radians(alpha_deg)
    img = np.where(rho2 < 1, texture(lat, lon) * np.clip(Z, 0, 1) ** 0.35, 0.0)
    return img.astype(np.float32)


def _stack(img, mid, sigma=1.2, noise=None):
    d = S.disc(img)
    return {"rec": {"id": f"t{mid}", "planet": "Jupiter"}, "res": {}, "image": img, "noise": noise, "disc": d,
            "sigma": sigma, "rel_noise": 0.01, "channels": 1, "mid": mid, "factor": 1.0,
            "matrix": S.scale_matrix((d["cx"], d["cy"]), (d["cx"], d["cy"]), 1.0)}


def test_derotation_map_turns_back_to_the_truth():
    n, R, pole, tilt, ratio = 220, 90.0, 70.0, 3.0, 0.935
    truth = render(n, 110.2, 109.7, R, pole, tilt, ratio, 0.0)
    later = render(n, 110.2, 109.7, R, pole, tilt, ratio, 14.0)
    d = S.disc(truth)
    g = derotate.globe(d, "Jupiter", 1.7e9)
    g.update(tilt_deg=tilt, q=math.sqrt((ratio * math.cos(math.radians(tilt))) ** 2 + math.sin(math.radians(tilt)) ** 2))
    g["limb_k"] = derotate.limb_darkening(truth, g, pole)
    assert abs(g["limb_k"] - 0.35) < 0.08, g["limb_k"]                      # the truth's mu^0.35
    mx, my, wt, limb = derotate.derotation_map(truth.shape, g, pole, -14.0)  # 14 degrees later -> back
    back = derotate.remap(later, np.eye(2, 3), mx, my) * limb
    inner = (wt > 0.95) & (S.disc_mask(truth.shape, d, grow=0.85) > 0.5)
    err = float(np.abs(back - truth)[inner].mean())
    err0 = float(np.abs(later - truth)[inner].mean())
    assert err < 0.012 and err < 0.2 * err0, (err, err0)
    # the part that turned into view since has no data: weight 0 there
    assert (wt[S.disc_mask(truth.shape, d, grow=0.98) > 0.5] < 0.05).mean() > 0.02


def test_a_blurred_globe_is_derotated_right_up_to_its_limb():
    """Three globes 12 degrees apart, blurred by 2 to 6 px, the outer two half as much again (#992). The globe's
    size, blur and limb darkening come from a fit that knows the blur, and the combined picture is within 0.05
    of the truth's brightness at every pixel of the limb: no dark or bright arc. The outline's globe left arcs
    of 0.12 and more."""
    n, R, pole, tilt, ratio = 224, 80.0, 70.0, 3.0, 0.935
    prof = config.planet_profile(config.load_config(), "Jupiter")
    y, x = np.mgrid[0:n, 0:n]
    r = np.hypot(x - n / 2, y - n / 2) / R
    for sigma in (2.0, 4.0, 6.0):
        st = []
        for a, b in ((-12.0, 1.5 * sigma), (0.0, sigma), (12.0, 1.5 * sigma)):
            img = cv2.GaussianBlur(render(n, n / 2, n / 2, R, pole, tilt, ratio, a), (0, 0), b)
            st.append(dict(_stack(img, 1.7e9 + a / 360.0 * JUPITER_H * 3600, sigma=b), matrix=np.eye(2, 3), turn=-a))
        tgt = st[1]
        g = derotate.globe(tgt["disc"], "Jupiter", tgt["mid"])
        g["tilt_deg"] = tilt
        g = derotate.fit_globe(g, tgt["image"], "Jupiter", tgt["mid"])
        assert abs(g["R"] / R - 1) < 0.01 and abs(g["blur"] - sigma) < 0.5 and abs(g["limb_k"] - 0.35) < 0.08, g
        derotate.gains(tgt, st, g, pole)
        img, _n, _i = derotate.at_time(st, g, pole, tgt["mid"], prof, "Jupiter", 0.1, tgt["image"].shape)
        e = np.abs(img - tgt["image"])
        assert e[r > 0.85].max() < 0.05 and e[r < 0.7].mean() < 0.015, (sigma, e[r > 0.85].max(), e[r < 0.7].mean())


def test_a_planet_with_a_phase_keeps_its_outline():
    """Part of the edge is the terminator then, which the limb fit can't tell from the limb."""
    t = dt.datetime(2022, 8, 9, tzinfo=dt.timezone.utc).timestamp()              # Mars at a phase angle of 46 deg
    img = cv2.GaussianBlur(render(224, 112, 112, 80.0, 90.0, 0.0, 1.0, 0.0), (0, 0), 4.0)
    g = derotate.globe(S.disc(img), "Mars", t)
    out = derotate.fit_globe(g, img, "Mars", t)
    assert out["R"] == g["R"] and out["blur"] == 0.0 and out["limb_k"] > 0


def test_jupiter_and_saturn_turn_with_the_periods_the_guide_names():
    """Jupiter turns with System II (9 h 55 m 40.632 s), the clouds and the Great Red Spot that derotation lines
    up, as derotate.py and the guide say; the setting was System III's 9.925 h (#166). Saturn's is the interior's
    10 h 33 m 38 s from ring seismology."""
    cfg = config.load_config()
    jupiter = config.planet_profile(cfg, "Jupiter")["rotation_period_h"]
    saturn = config.planet_profile(cfg, "Saturn")["rotation_period_h"]
    assert abs(jupiter - (9 + 55 / 60 + 40.632 / 3600)) < 0.001, jupiter
    assert abs(saturn - (10 + 33 / 60 + 38 / 3600)) < 0.001, saturn


def _night(pole, tilt, ratio, turns, R=80.0, n=200, noise=0.0, seed=1):
    rng = np.random.default_rng(seed)
    out = []
    for k, a in enumerate(turns):
        img = render(n, n / 2 + 0.3 * k, n / 2 - 0.2 * k, R, pole, tilt, ratio, a)
        img = cv2.GaussianBlur(img, (0, 0), 1.0)
        nz = None
        if noise:
            img = img + rng.normal(0, noise, img.shape).astype(np.float32)
            nz = rng.normal(0, noise, img.shape).astype(np.float32)
        out.append(_stack(img, 1.7e9 + a / 360.0 * JUPITER_H * 3600, noise=nz))
    return out


def test_the_axis_is_found_from_the_stacks():
    """Jupiter: the outline gives the axis's line, the stacks which end; a round planet (Mars-like,
    tilted): the direction from the stacks alone."""
    prof = config.planet_profile(config.load_config(), "Jupiter")
    for pole, tilt, ratio, planet, tol in ((70.0, 3.0, 0.935, "Jupiter", 3.0), (200.0, 18.0, 1.0, "Mars", 8.0)):
        st = _night(pole, tilt, ratio, (-12.0, 0.0, 12.0))
        tgt = st[1]
        for s in st:
            s["turn"] = (tgt["mid"] - s["mid"]) / (JUPITER_H * 3600) * 360.0
        g = derotate.globe(tgt["disc"], planet, tgt["mid"])
        g["tilt_deg"] = tilt
        D = math.radians(tilt)
        g["q"] = math.sqrt((ratio * math.cos(D)) ** 2 + math.sin(D) ** 2)
        g["polar_ratio"] = ratio
        g["limb_k"] = derotate.limb_darkening(tgt["image"], g, pole)
        fit = derotate.find_pole(tgt, [st[0], st[2]], g, planet, prof)
        err = abs((fit["pole_deg"] - pole + 180) % 360 - 180)
        assert fit["found"] and err < tol, (planet, fit, pole)


def test_derotated_stacks_combine_nearer_the_truth():
    """Three noisy stacks 12 degrees apart, derotated to the middle one's time and combined: nearer the
    truth than the middle stack alone, and much nearer than combining them without derotation."""
    pole, tilt, ratio = 70.0, 3.0, 0.935
    cfg = config.load_config()
    prof = config.planet_profile(cfg, "Jupiter")
    st = _night(pole, tilt, ratio, (-12.0, 0.0, 12.0), noise=0.04)
    tgt = st[1]
    truth = cv2.GaussianBlur(render(200, 100.3, 99.8, 80.0, pole, tilt, ratio, 0.0), (0, 0), 1.0)
    g = derotate.globe(tgt["disc"], "Jupiter", tgt["mid"])
    g.update(tilt_deg=tilt, q=math.sqrt((ratio * math.cos(math.radians(tilt))) ** 2 + math.sin(math.radians(tilt)) ** 2))
    g["limb_k"] = derotate.limb_darkening(tgt["image"], g, pole)
    for s in st:
        s["turn"] = derotate.turn_deg(prof, tgt["mid"] - s["mid"], "Jupiter")
        s["factor"] = 1.0
        s["matrix"] = S.scale_matrix((s["disc"]["cx"], s["disc"]["cy"]), (tgt["disc"]["cx"], tgt["disc"]["cy"]), 1.0)
    derotate.gains(tgt, st, g, pole)
    img, _noise, info = derotate.at_time(st, g, pole, tgt["mid"], prof, "Jupiter", 0.1, tgt["image"].shape)
    inner = S.disc_mask(truth.shape, tgt["disc"], grow=0.8) > 0.5

    def err(a):
        return float(np.sqrt(((cv2.GaussianBlur(a, (0, 0), 1.0) - cv2.GaussianBlur(truth, (0, 0), 1.0))[inner] ** 2).mean()))
    plain = (st[0]["image"] + st[1]["image"] + st[2]["image"]) / 3
    e_one, e_der, e_plain = err(tgt["image"]), err(img), err(plain)
    assert e_der < 0.8 * e_one and e_der < 0.6 * e_plain, (e_der, e_one, e_plain)
    assert [round(i["turn_deg"]) for i in info] == [12, 0, -12], info


# ------------------------------------------------------------------------------- through a run
SETTINGS = """[ZWO ASI224MC]
FrameType=Light
Colour Space=RAW16
Gain=300
Exposure=5.0000ms
StartCapture={start}
FrameCount={n}
"""


def test_an_axis_is_found_after_a_small_turn_but_not_from_belts_alone(monkeypatch):
    """After 3 degrees of rotation the unturned stacks match almost as well as the derotated ones, but turned
    the other way they are clearly worse, which gives the axis (#991). Belts alone look the same turned
    either way: no axis, whatever the rotation."""
    prof = config.planet_profile(config.load_config(), "Jupiter")
    few = SPOTS[:8]
    for spots, turn in ((few, 3.0), ([], 3.0), ([], 12.0)):
        monkeypatch.setattr(sys.modules[__name__], "SPOTS", spots)
        for seed in (0, 1):
            st = _night(70.0, 3.0, 0.935, (-turn, 0.0))
            rng = np.random.default_rng(seed)
            for s in st:
                s["image"] = cv2.GaussianBlur(s["image"] + rng.normal(0, 0.01, s["image"].shape).astype(np.float32),
                                              (0, 0), 3.0)
                s["disc"] = S.disc(s["image"])
            tgt = st[1]
            st[0].update(turn=turn, matrix=S.scale_matrix((st[0]["disc"]["cx"], st[0]["disc"]["cy"]),
                                                          (tgt["disc"]["cx"], tgt["disc"]["cy"]), 1.0))
            g = derotate.globe(tgt["disc"], "Jupiter", tgt["mid"])
            g.update(tilt_deg=3.0, limb_k=derotate.limb_darkening(tgt["image"], g, 70.0))
            fit = derotate.find_pole(tgt, [st[0]], g, "Jupiter", prof)
            assert fit["found"] is bool(spots), (len(spots), turn, seed, fit)
            assert not spots or abs(fit["pole_deg"] - 70.0) < 3, fit


def _turned_night():
    """A night's three noisy stacks 12 degrees of the planet's turn apart, the camera turned by 35 degrees for
    the first and by -60 for the last."""
    st = _night(70.0, 3.0, 0.935, (-12.0, 0.0, 12.0), noise=0.02)
    for s, cam in ((st[0], 35.0), (st[2], -60.0)):
        M = S.scale_matrix((100, 100), (100, 100), 1.0, cam)
        s["image"], s["noise"] = S.warp(s["image"], M, (200, 200)), S.warp(s["noise"], M, (200, 200))
        s["disc"] = S.disc(s["image"])
    return st


def test_a_turned_camera_is_undone_before_derotating():
    """The camera turned between the stacks (#978): each is turned back by its detail, then derotated, and
    lines up with the target."""
    prof = config.planet_profile(config.load_config(), "Jupiter")
    st = _turned_night()
    tgt = st[1]
    for s in st:
        s["turn"] = (tgt["mid"] - s["mid"]) / (JUPITER_H * 3600) * 360.0
        s["matrix"] = S.scale_matrix((s["disc"]["cx"], s["disc"]["cy"]), (tgt["disc"]["cx"], tgt["disc"]["cy"]),
                                     tgt["disc"]["diameter"] / s["disc"]["diameter"])
    derotate.turn_like_target(tgt, st, lambda *a: None)
    assert abs(st[0]["camera_turn_deg"] + 35) < 3 and abs(st[2]["camera_turn_deg"] - 60) < 3, \
        [s["camera_turn_deg"] for s in st]
    g = derotate.globe(tgt["disc"], "Jupiter", tgt["mid"])
    g.update(tilt_deg=3.0, limb_k=derotate.limb_darkening(tgt["image"], g, 70.0))
    fit = derotate.find_pole(tgt, [st[0], st[2]], g, "Jupiter", prof)
    assert fit["found"] and abs(fit["pole_deg"] - 70) < 4, fit
    assert derotate.refine(tgt, st, g, fit["pole_deg"]) == []
    assert min(s["match"] for s in st) > 0.9, [s["match"] for s in st]
    assert abs(st[0]["camera_turn_deg"] + 35) < 1.5 and abs(st[2]["camera_turn_deg"] - 60) < 1.5
    # and a stack of something else is named, not blended
    other = dict(st[0], image=np.rot90(_night(160.0, 3.0, 0.935, (90.0,))[0]["image"]).copy())
    assert derotate.refine(tgt, [tgt, dict(other, matrix=np.eye(2, 3), rec={"id": "other"})], g, 70.0)[0][0] == "other"


def _capture(folder: Path, hhmm: str, alpha: float, n=40, R=40.0, pole=70.0):
    rng = np.random.default_rng(int(hhmm))
    base = render(320, 160, 120, R, pole, 3.0, 0.935, alpha, h=240)
    col = np.dstack([base * b for b in (0.62, 0.72, 0.85)])

    def frames():
        for _ in range(n):
            img = cv2.GaussianBlur(np.roll(col, (int(rng.integers(-3, 4)), int(rng.integers(-3, 4))), (0, 1)),
                                   (0, 0), float(rng.uniform(0.7, 1.6)))
            img = np.clip(img + rng.normal(0, 0.02, img.shape), 0, 1)
            raw = np.zeros(img.shape[:2], np.float32)
            raw[0::2, 0::2], raw[0::2, 1::2] = img[0::2, 0::2, 2], img[0::2, 1::2, 1]
            raw[1::2, 0::2], raw[1::2, 1::2] = img[1::2, 0::2, 1], img[1::2, 1::2, 0]
            yield (raw * 60000).astype(np.uint16)
    name = f"2026-01-10-{hhmm}_0_.ser"
    t0 = sources.parse_iso_utc(f"2026-01-10T{hhmm[:2]}:{hhmm[2:]}:00")
    sources.write_ser(folder / name, frames(), bayer="RGGB", instrument="ZWO ASI224MC", times=t0 + np.arange(n) / 15.0)
    (folder / name.replace(".ser", ".CameraSettings.txt")).write_text(
        SETTINGS.format(start=f"2026-01-10T{hhmm[:2]}:{hhmm[2:]}:00.0000000Z", n=n))


def test_run_writes_a_derotated_result_and_a_timelapse():
    import test_combine as TC
    tmp = Path(tempfile.mkdtemp(prefix="planetproc_derotate_"))
    try:
        lib = tmp / "Astrophotography"
        night = lib / "Jupiter" / "2026-01-10"
        for hhmm, mins in (("0300", 0), ("0315", 15), ("0330", 30)):
            _capture(night, hhmm, alpha=mins * 360.0 / (JUPITER_H * 60))
        r, ev = TC._run("run", "--root", lib, "--json")
        assert r.returncode == 0, r.stderr[-2000:]
        out = lib / "_processed" / "Jupiter" / "2026-01-10"
        found = sorted(out.glob("combined_0300-0330_derotated_processed-*"))
        msgs = [e.get("message", "") for e in ev if e["event"] == "message"]
        assert len(found) == 1, (sorted(p.name for p in out.iterdir()), msgs[-12:])
        rep = json.loads(layout.at(found[0], "report.json").read_text())
        assert rep["status"] == "ok", (rep.get("reason"), rep.get("traceback"))
        dr = rep["derotated"]
        assert abs((dr["pole_deg"] - 70.0 + 180) % 360 - 180) < 4, dr
        turns = [s["turn_deg"] for s in dr["stacks"]]
        assert np.allclose(np.diff(turns), -15 * 360 / (JUPITER_H * 60), atol=0.2) and min(abs(t) for t in turns) < 0.5, turns
        assert rep["central_meridian"]["at_utc"] == dr["time_utc"]   # at the time derotated to
        tl = rep["timelapse"]
        assert tl["frames"] == 7 and layout.at(found[0], "timelapse.gif").exists(), tl
        turned = (tl["central_meridian_to"]["system_II"] - tl["central_meridian_from"]["system_II"]) % 360
        assert abs(turned - tl["turn_deg"]) < 1.5, (tl, turned)
        frames = sorted(layout.at(found[0], "timelapse").glob("frame_*.png"))
        assert len(frames) == tl["frames"]
        from PIL import Image
        with Image.open(layout.at(found[0], "timelapse.gif")) as im:
            assert im.n_frames == tl["frames"]
        assert "rotation timelapse" in layout.at(lib / "_processed", "index.html").read_text(encoding="utf-8")
        assert [e for e in ev if e["event"] == "run_done"][0]["status"] == "ok"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_no_stacks_are_put_together_when_it_is_off():
    recs = [({"id": h, "planet": "Jupiter", "start_utc": f"2026-01-10T03:{h}:00Z", "duration_s": 30, "output": f"/x/{h}"},
             {"status": "ok", "linear": {"stack": "s.tif"}}) for h in ("00", "15")]
    ids = {on: [[r["id"] for r, _res in g] for g in derotate.candidates(recs, config.load_config(None, {"derotate": {"enabled": on}}))]
           for on in (True, False)}
    assert ids == {True: [["00", "15"]], False: []}


def test_a_cut_combined_result_gives_way_to_its_captures():
    """The rotation limit left more than a tenth of the good frames out of a night's combined result: its
    captures are derotated instead, however little the planet turned. A result that lost none, or a few, stays."""
    recs = [({"id": i, "planet": "Jupiter", "start_utc": "2026-01-10T03:00:00Z", "duration_s": 30, "output": f"/x/{i}"},
             {"status": "ok", "linear": {"stack": "s.tif"}}) for i in ("a", "b")]
    pooled = {"id": "ab", "members": ["a", "b"], "start_utc": "2026-01-10T03:00:00Z", "duration_s": 200}

    def of(inside, status="ok"):
        rot = {} if inside is None else {"frames_in_window": inside}
        res = {"status": status, "linear": {"stack": "s.tif"}, "stack": {"frames_valid": 1000, "rotation": rot}}
        units, cut = derotate.units(recs, [(pooled, res, None)])
        return [r["id"] for r, _res in units], cut
    assert of(None) == (["ab"], set()) and of(950) == (["ab"], set())
    assert of(600) == (["a", "b"], {"a", "b"}) and of(600, "nothing") == (["a", "b"], {"a", "b"})

    cfg = config.load_config()                       # 3 degrees: less than one blur of 6 px at the disc's centre
    for cut, wanted in ((set(), False), ({"t0.0"}, False), ({"t0.0", "other"}, False), (None, True)):
        st = [dict(s, sigma=6.0) for s in _night(70.0, 3.0, 0.935, (-3.0, 0.0))]
        cut = {s["rec"]["id"] for s in st} if cut is None else cut
        assert (derotate.choose(st, cfg, cut)[0] is not None) is wanted, cut


@pytest.mark.thorough         # each push: test_a_cut_combined_result_gives_way_to_its_captures
def test_run_derotates_what_the_rotation_limit_left_out():
    """Three captures within 3 minutes: the planet turns less than one blur, but more than the combined result
    allows, so that one leaves frames out and the derotated result holds all three captures. With a
    limit that lets every frame in, there is none."""
    import test_combine as TC
    tmp = Path(tempfile.mkdtemp(prefix="planetproc_cut_"))
    try:
        lib = tmp / "Astrophotography"
        for m in (0, 1, 3):
            _capture(lib / "Jupiter" / "2026-01-10", f"030{m}", alpha=m * 360.0 / (JUPITER_H * 60))
        r, _ev = TC._run("run", "--root", lib, "--json")
        assert r.returncode == 0, r.stderr[-2000:]
        out = lib / "_processed" / "Jupiter" / "2026-01-10"
        pooled = json.loads(next(out.glob("combined_0300-0303_processed-*/details/report.json")).read_text())
        used = [c["frames_used"] for c in pooled["combined"]["captures"]]
        assert min(used) == 0 < max(used), used
        rep = json.loads(next(out.glob("combined_0300-0303_derotated_processed-*/details/report.json")).read_text())
        assert rep["status"] == "ok" and len(rep["members"]) == 3, (rep.get("reason"), rep.get("members"))
        dr = rep["derotated"]
        assert abs((dr["pole_deg"] - 70.0 + 180) % 360 - 180) < 8, dr
        assert max(abs(math.radians(s["turn_deg"])) for s in dr["stacks"]) * dr["globe_px"] / 2 < dr["blur_sigma_px"], dr
        assert rep["timelapse"]["frames"] == 0
        r, _ev = TC._run("process", "--root", lib, "--json", "--set", "combine.max_rotation_blur=3")
        assert r.returncode == 0, r.stderr[-2000:]
        assert len(list(out.glob("combined_0300-0303_processed-*"))) == 2
        assert len(list(out.glob("combined_0300-0303_derotated_processed-*"))) == 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
