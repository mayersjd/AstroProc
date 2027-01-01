"""Combined results (combine.py, stack.Pool): a night's captures of one planet stacked together.
`python -m pytest tests/test_combine.py` (or `python tests/test_combine.py` without pytest)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planetproc import combine, combine_scales, config, post, stack  # noqa: E402
from astrocore import gearrecord  # noqa: E402
from astrocore.lucky import sources  # noqa: E402
from astrocore.lucky.disctool import release  # noqa: E402
from astrocore import layout  # noqa: E402

TOOL_DIR = Path(__file__).resolve().parents[1]
rng = np.random.default_rng(11)
SETTINGS = """[ZWO ASI224MC]
FrameType=Light
Colour Space=RAW16
Gain=300
Exposure=5.0000ms
StartCapture={start}
FrameCount={n}
"""


def _frames(n, r, h=240, w=320, noise=0.03, exposure=1.0, turn=0.0):
    """Banded discs; `turn`: the camera turned (deg)."""
    import cv2
    ct, st = np.cos(np.radians(turn)), np.sin(np.radians(turn))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    for _ in range(n):
        cx, cy = w / 2 + rng.normal(0, 3), h / 2 + rng.normal(0, 3)
        rr = np.hypot(xx - cx, yy - cy)
        v = ((yy - cy) * ct - (xx - cx) * st) / r                 # across the belts
        bands = 0.75 + 0.2 * np.sin(v * 4.0) + 0.1 * np.sin(v * 9.0 + 1.0)
        limb = np.sqrt(np.clip(1 - (rr / r) ** 2, 0, 1)) ** 0.4
        img = np.zeros((h, w, 3), np.float32)
        for c, b in enumerate((0.62, 0.72, 0.85)):
            img[..., c] = np.where(rr < r, b * bands * limb, 0)
        img = cv2.GaussianBlur(img, (0, 0), float(rng.uniform(3.0, 4.2)))
        img = np.clip(img * exposure + rng.normal(0, noise * np.sqrt(exposure), img.shape), 0, 1)
        raw = np.zeros((h, w), np.float32)
        raw[0::2, 0::2], raw[0::2, 1::2] = img[0::2, 0::2, 2], img[0::2, 1::2, 1]
        raw[1::2, 0::2], raw[1::2, 1::2] = img[1::2, 0::2, 1], img[1::2, 1::2, 0]
        yield (raw * 60000).astype(np.uint16)


def _capture(folder: Path, hhmm: str, n=50, r=26, timestamps=True, exposure=1.0, turn=0.0):
    """A SER capture of Jupiter starting at 03:hh:mm UTC on 2026-01-10 (15 frames a second)."""
    name = f"2026-01-10-{hhmm}_0_.ser"
    t0 = sources.parse_iso_utc(f"2026-01-10T{hhmm[:2]}:{hhmm[2:]}:00")
    times = t0 + np.arange(n) / 15.0 if timestamps else None
    sources.write_ser(folder / name, _frames(n, r, exposure=exposure, turn=turn), bayer="RGGB", instrument="ZWO ASI224MC", times=times)
    (folder / name.replace(".ser", ".CameraSettings.txt")).write_text(
        SETTINGS.format(start=f"2026-01-10T{hhmm[:2]}:{hhmm[2:]}:00.0000000Z", n=n))


def _run(*args, gear=None):
    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8", PLANETPROC_OFFLINE="1")
    env.setdefault("ASTRO_GEAR", str(Path(tempfile.gettempdir()) / "planetproc_no_gear.json"))
    if gear:
        env["ASTRO_GEAR"] = str(gear)
    r = subprocess.run([sys.executable, "-m", "planetproc", *map(str, args)], cwd=str(TOOL_DIR),
                       capture_output=True, text=True, encoding="utf-8", env=env, timeout=900)
    ev = [json.loads(x) for x in r.stdout.splitlines() if x.strip().startswith("{")]
    return r, ev


def test_candidates_group_by_night_camera_and_gap():
    cfg = config.load_config()

    def rec(i, start, dur=60, planet="Jupiter", cam="ZWO ASI224MC", night="2026-01-10"):
        return {"id": f"{planet}/{night}/c{i}", "planet": planet, "camera": cam, "start_utc": start,
                "duration_s": dur, "output": f"/out/{planet}/{night}/c{i}", "files": [f"c{i}.ser"]}
    recs = [rec(1, "2026-01-10T03:00:00Z"), rec(2, "2026-01-10T03:05:00Z"), rec(3, "2026-01-10T03:15:00Z"),
            rec(4, "2026-01-10T05:00:00Z"),                                      # 1h44 later: on its own
            rec(5, "2026-01-10T03:02:00Z", cam="phone"),                          # another camera
            rec(6, "2026-01-10T03:03:00Z", planet="Saturn")]
    groups = combine.candidates(recs, cfg)
    assert [[r["id"].split("/")[-1] for r in g] for g in groups] == [["c1", "c2", "c3"]], groups
    off = config.load_config(None, {"combine": {"enabled": False}})
    assert combine.candidates(recs, off) == []


def test_split_by_scale_and_exposure():
    cfg = config.load_config()

    def m(i, d, over=False, status="ok"):
        return ({"id": f"c{i}", "start_utc": f"2026-01-10T03:0{i}:00Z", "duration_s": 30, "output": f"/o/c{i}"},
                {"status": status, "_combine": {"diameter": d, "overexposed": over, "saturated": 0.0,
                                                "frames": ("RGGB", 1, 65535), "psf_sigma_native": 2.0,
                                                "lossy": False, "work": ""}})
    sets, left = combine.split([m(1, 70), m(2, 71), m(3, 140), m(4, 70.5, over=True), m(5, 70, status="failed")], cfg)
    assert [[r["id"] for r, _ in s] for s in sets] == [["c1", "c2"]], sets
    why = dict(left)
    assert "overexposed" in why["c4"] and "not processed" in why["c5"] and "image scale" in why["c3"], why
    base, rid = combine.base_folder(sets[0])
    assert base.name == "combined_0301-0302" and rid == "combined_0301-0302", (base, rid)


def test_a_capture_that_gave_no_frame_is_named():
    from types import SimpleNamespace as NS
    members = [({"id": f"c{i}"}, {}) for i in range(3)]
    pool = NS(member_of=np.repeat([0, 1, 2], 10))
    said = combine._unused(members, pool, np.array([8, 0, 0]), np.r_[np.arange(10), 12, 13])
    assert len(said) == 2 and "c1" in said[0] and "rotation" in said[0] and "c2" in said[1] and "differ" in said[1]


def test_a_capture_left_out_for_its_noise_is_named():
    from types import SimpleNamespace as NS
    members = [({"id": f"c{i}"}, {}) for i in range(2)]
    pool = NS(member_of=np.repeat([0, 1], 10), weight=np.array([1.0, 0.04]))
    said = combine._unused(members, pool, np.array([8, 0]), np.arange(20), [1])
    assert len(said) == 1 and "c1" in said[0] and "5.0 times as noisy" in said[0], said


def test_the_rotation_window_weighs_each_capture_by_its_noise():
    """#1054: three captures in a row weighing 0.33, 1 and 0.155, graded about alike against their own medians
    (the first a little lower): the window that fits two of them takes the first two, the clean one and its
    less noisy neighbour, not the last two as the grades alone would."""
    from types import SimpleNamespace as NS
    n = 30
    fs = NS(times=np.arange(3 * n, dtype=float), quality=np.repeat([0.98, 1.0, 1.0], n), diameter=40.0,
            member_of=np.repeat([0, 1, 2], n), weight=np.array([0.33, 1.0, 0.155]))
    cfg = {"stack": {"max_rotation_smear_px": 1.0}}
    prof = {"rotation_period_h": 2 * np.pi * 20 * (2 * n - 1) / 3600}           # a window of 2n - 1 s
    sel, info = stack._rotation_window(fs, np.arange(3 * n), cfg, prof, lambda *a: None)
    assert set(fs.member_of[sel]) == {0, 1}, (info, np.bincount(fs.member_of[sel]))


def test_pool_pads_and_keeps_the_bayer_phase():
    tmp = Path(tempfile.mkdtemp(prefix="planetproc_pool_"))
    try:
        sets = []
        for k, size in enumerate((40, 44)):
            n = 3
            d = tmp / f"w{k}"
            d.mkdir()
            mm = np.memmap(d / "crops.u16", dtype=np.uint16, mode="w+", shape=(n, size, size))
            pat = np.zeros((size, size), np.uint16)
            pat[0::2, 0::2], pat[0::2, 1::2], pat[1::2, 0::2], pat[1::2, 1::2] = 400, 300, 200, 100
            mm[:] = pat
            mm.flush()
            fs = stack.FrameSet(path=f"c{k}", n=n, size=size, bayer="RGGB", channels=1, max_value=65535, crops=mm,
                                x0=np.zeros(n, np.int32), y0=np.zeros(n, np.int32), ok=np.ones(n, bool),
                                quality=np.ones(n, np.float32), level=np.ones(n, np.float32) * 100,
                                saturated=np.zeros(n, np.float32), diam_frames=np.full(n, 20.0, np.float32),
                                diameter=20.0, extent=22.0, times=np.arange(n) + 100.0 * k, frame_shape=(100, 100))
            stack.save_frameset(fs, d)
            del mm
            fs.crops = None
            sets.append(stack.load_frameset(d))
        pool = stack.Pool(sets)
        assert pool.n == 6 and pool.size == 44 and list(pool.times[:3]) == [0, 1, 2]
        raw = pool.crops[1]                                   # from the 40 px capture, padded to 44
        assert raw.shape == (44, 44)
        assert raw[0, 0] == 400 and raw[0, 1] == 300 and raw[1, 0] == 200 and raw[1, 1] == 100, raw[:2, :2]
        assert raw[-1, -1] == 100 and raw[43, 0] == 200
        img = stack.prepare(pool, 1)
        assert img.shape == (44, 44, 3)
        for f in sets:
            release(f)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_run_writes_a_combined_result():
    tmp = Path(tempfile.mkdtemp(prefix="planetproc_combine_"))
    try:
        lib = tmp / "Astrophotography"
        night = lib / "Jupiter" / "2026-01-10"
        _capture(night, "0300")
        _capture(night, "0302", timestamps=False)                 # a capture without frame times (raw AVI-like)
        _capture(night, "0304", exposure=0.25)                    # a quarter of the others' exposure
        _capture(night, "0306", r=40)                             # through a Barlow: kept apart
        work = tmp / "work"                                       # not the system temp: other runs may use it
        work.mkdir()
        r, ev = _run("run", "--root", lib, "--json", "--set", f"general.work_dir={json.dumps(str(work))}")
        assert r.returncode == 0, r.stderr[-2000:]
        out = lib / "_processed" / "Jupiter" / "2026-01-10"
        comb = sorted(out.glob("combined_0300-0304_processed-*"))
        assert len(comb) == 1, sorted(p.name for p in out.iterdir())
        rep = json.loads(layout.at(comb[0], "report.json").read_text())
        assert rep["status"] == "ok" and rep["kind"] == "combined"
        assert rep["members"] == [f"Jupiter/2026-01-10/2026-01-10-{t}_0_" for t in ("0300", "0302", "0304")]
        used = [c["frames_used"] for c in rep["combined"]["captures"]]
        assert len(used) == 3 and all(u > 0 for u in used), used
        assert not [w for w in rep["warnings"] if "were used" in w], rep["warnings"]
        k, w = zip(*[(c["brightness_scale"], c["weight"]) for c in rep["combined"]["captures"]], strict=True)
        assert abs(k[2] / 4 - 1) < 0.1 and max(k[:2]) < 1.1 and w[2] < 0.5 < min(w[:2]), (k, w)
        assert layout.at(comb[0], "final.png").exists() and (comb[0] / "session.json").exists()
        cm = rep["central_meridian"]                              # in the middle of the combined captures
        assert set(cm) == {"at_utc", "system_I", "system_II"} and cm["at_utc"].startswith("2026-01-10T03:0"), cm
        singles = [json.loads(p.read_text()) for p in out.glob("2026-01-10-0*_processed-*/details/report.json")]
        assert len(singles) == 4 and all(s["status"] == "ok" and "_combine" not in s for s in singles)
        assert all(0 <= s["central_meridian"]["system_II"] < 360 for s in singles)
        assert all(s["stack"]["drizzle"] == 1.0 for s in singles), [s["stack"]["drizzle"] for s in singles]
        best_single = max(s["stack"]["frames_contributing"] for s in singles)
        assert rep["stack"]["frames_contributing"] > best_single, (rep["stack"], best_single)
        ss = [e["session"] for e in ev if e["event"] == "session_start"]
        assert "Jupiter/2026-01-10/combined_0300-0304" in ss, ss
        # the Barlow capture joins the one-scale combined result across image scales
        assert ss[-1] == "Jupiter/2026-01-10/combined_0300-0306_scales", ss
        assert any("0306" in e.get("message", "") and "image scale" in e.get("message", "") for e in ev
                   if e["event"] == "message")
        done = [e for e in ev if e["event"] == "run_done"][0]
        assert done["status"] == "ok"
        assert not list(work.iterdir()), f"frames left behind: {list(work.rglob('*'))}"
        index = layout.at(lib / "_processed", "index.html").read_text(encoding="utf-8")
        assert "combined_0300-0304" in index and f"CM I {cm['system_I']:.1f}°" in index
        # switched off: no combined result
        r, ev = _run("process", "--root", lib, "--json", "--set", "combine.enabled=false", "--planet", "Jupiter")
        assert r.returncode == 0 and len(sorted(out.glob("combined_0300-0304_processed-*"))) == 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _stack(id_, mid_min, diameter, sigma=2.0, channels=3, rel=0.01):
    return {"rec": {"id": id_, "planet": "Jupiter"}, "res": {}, "disc": {"diameter": diameter}, "sigma": sigma,
            "rel_noise": rel, "channels": channels, "mid": 1.7e9 + 60 * mid_min}


def test_choose_across_scales():
    """The finest image scale's least noisy stack is the target; stacks that turned too far from it, or
    are mono against colour, are left out; one image scale alone is not combined across scales."""
    cfg = config.load_config()
    st = [_stack("a", 0, 50), _stack("b", 2, 100, rel=0.02), _stack("c", 3, 101, rel=0.01),
          _stack("d", 40, 50), _stack("e", 1, 50, channels=1)]
    tgt, used, left = combine_scales.choose(st, cfg)
    assert tgt["rec"]["id"] == "c" and [s["rec"]["id"] for s in used] == ["a", "b", "c"], [s["rec"]["id"] for s in used]
    why = dict(left)
    assert "turned too far" in why["d"] and "mono" in why["e"], why
    assert used[0]["offset_px"] > 0 and tgt["offset_px"] == 0
    tgt, used, _ = combine_scales.choose([_stack("a", 0, 100), _stack("b", 1, 101)], cfg)
    assert tgt is None and used == []


def test_a_stack_that_doesnt_line_up_is_left_out():
    """Two stacks of one planet that show different belts are not blended by their outlines (#978)."""
    from astrocore import scales as S
    out = []
    for k, (belts, r) in enumerate(((9.0, 60.0), (4.0, 30.0))):
        n = int(r * 3)
        y, x = np.mgrid[0:n, 0:n] - n / 2
        rr = np.hypot(x, y) / r
        img = np.where(rr < 1, (0.7 + 0.2 * np.sin(y / r * belts + 2.0 * k)) * np.sqrt(np.clip(1 - rr ** 2, 0, 1)), 0)
        a = np.dstack([img.astype(np.float32)] * 3)
        out.append({"rec": {"id": f"s{k}"}, "image": a, "noise": None, "disc": S.disc(a), "sigma": 1.5})
    _w, kept, left = combine_scales.on_target_grid(out[0], out, log=lambda *a: None)
    assert [s["rec"]["id"] for s in kept] == ["s0"] and left[0][0] == "s1" and "line up" in left[0][1], left
    result = {"warnings": []}
    combine_scales.warn_left_out(result, left, type("P", (), {"log": staticmethod(lambda *a: None)}))
    assert result["warnings"][0].startswith("s1 was left out")


def _shifted_colours(folder, id_, r, shifts, minute):
    """A result folder with a banded disc of radius r whose red and blue lie `shifts` (x, y px) off green."""
    import cv2
    n = int(r * 3.4)
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    out = []
    for dx, dy in (shifts["B"], (0.0, 0.0), shifts["R"]):
        u, v = (xx - n / 2 - dx) / r, (yy - n / 2 - dy) / r
        rr = np.hypot(u, v)
        img = np.where(rr < 1, (0.7 + 0.2 * np.sin(v * 9 + 0.8 * np.sin(u * 4))) * np.sqrt(np.clip(1 - rr ** 2, 0, 1)), 0)
        out.append(cv2.GaussianBlur(img.astype(np.float32), (0, 0), r / 30))
    rng = np.random.default_rng(int(r))
    noise = rng.normal(0, 0.002, (n, n, 3)).astype(np.float32)
    d = Path(folder) / id_
    d.mkdir()
    sources.imwrite(d / "stack_linear.tif", (np.clip(np.dstack(out) * 0.8 + 0.02 + noise, 0, 1) * 65535).astype(np.uint16))
    sources.imwrite(d / "noise_linear.tif", noise)
    return ({"id": id_, "planet": "Jupiter", "start_utc": f"2026-01-10T03:0{minute}:00Z", "duration_s": 30},
            {"output": str(d), "status": "ok", "linear": {"stack": "stack_linear.tif", "noise": "noise_linear.tif",
                                                          "scale": 1.5}, "post": {"psf_sigma_px": r / 30}})


def _colours_apart(img):
    """How far red and blue lie from green (px)."""
    m = combine_scales.disc_mask(img[..., 1], rel=0.12, dilate=0)
    return [float(np.hypot(*post.rgb_shift(img[..., 1], img[..., c], m)[:2])) for c in (2, 0)]


def test_colours_are_lined_up_before_stacks_are_combined():
    """Two stacks at two image scales whose red and blue lie on opposite sides of green (#979): each is
    lined up first, so the combined channels fit; blended as they are, they are further apart in one of the
    stacks than any one shift can undo. The target's shift is kept for the dispersion report."""
    tmp = Path(tempfile.mkdtemp(prefix="planetproc_colours_"))
    try:
        fine = {"R": (1.2, -2.4), "B": (-1.4, 3.0)}
        g = [_shifted_colours(tmp, "fine", 90, fine, 0),
             _shifted_colours(tmp, "coarse", 45, {"R": (-0.6, 2.0), "B": (0.7, -2.5)}, 2)]
        st = combine_scales.measure(g)
        for s in st:
            assert max(_colours_apart(s["image"])) < 0.5, (s["rec"]["id"], _colours_apart(s["image"]))
        tgt = st[0]
        for name, (dx, dy) in fine.items():                        # native px: the stack is at 1.5x
            assert np.allclose(np.array(tgt["rgb_shift"][name]) * 1.5, (dx, dy), atol=0.6), tgt["rgb_shift"]
        window, kept, left = combine_scales.on_target_grid(tgt, st, log=lambda *a: None)
        assert len(kept) == 2 and not left, left
        ws, _summary = combine_scales.weights(tgt, kept, window)
        from astrocore import scales as S
        assert max(_colours_apart(S.combine([s["warped"] for s in kept], ws))) < 0.5
        assert max(max(_colours_apart(s["image"])) for s in combine_scales.measure(g, align=False)) > 2
        # the finish reports what was taken out before, for the dispersion, and doesn't line up again
        cfg = config.load_config()
        off = np.roll(tgt["image"], 3, axis=0)
        img = np.dstack([off[..., 0], tgt["image"][..., 1], tgt["image"][..., 2]])
        for before, moved in ((tgt["rgb_shift"], False), (None, True)):
            _f, rep = post.process(img, None, config.planet_profile(cfg, "Jupiter"), cfg, 1.5, lambda *a: None,
                                   planet="Jupiter", optics={"rgb_shift_before": before})
            assert (rep["rgb_shift_native_px"] == tgt["rgb_shift"]) is not moved, rep["rgb_shift_native_px"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_run_combines_across_image_scales():
    """Captures through no Barlow and a 2x one, the camera turned by 30 degrees when it went in (#978): the
    stacks are put on the 2x one's grid, turned back and combined; the coarse stack adds nothing finer than its pixels. Switched off: no such result."""
    tmp = Path(tempfile.mkdtemp(prefix="planetproc_scales_"))
    try:
        lib = tmp / "Astrophotography"
        night = lib / "Jupiter" / "2026-01-10"
        _capture(night, "0300", n=60, r=26)
        _capture(night, "0301", n=60, r=26)
        _capture(night, "0302", n=60, r=52, turn=30.0)
        r, ev = _run("run", "--root", lib, "--json")
        assert r.returncode == 0, r.stderr[-2000:]
        out = lib / "_processed" / "Jupiter" / "2026-01-10"
        found = sorted(out.glob("combined_0300-0302_scales_processed-*"))
        assert len(found) == 1, sorted(p.name for p in out.iterdir())
        rep = json.loads(layout.at(found[0], "report.json").read_text())
        assert rep["status"] == "ok" and rep["kind"] == "combined", rep.get("reason")
        cs = rep["combined_scales"]
        assert cs["target"] == "Jupiter/2026-01-10/2026-01-10-0302_0_", cs["target"]
        ids = [s["id"] for s in cs["stacks"]]
        assert ids == ["Jupiter/2026-01-10/combined_0300-0301", "Jupiter/2026-01-10/2026-01-10-0302_0_"], ids
        coarse, fine = cs["stacks"]
        assert abs(coarse["factor"] - 2.0) < 0.1 and fine["factor"] == 1.0, coarse
        assert coarse["share_fine"] < 0.05 and fine["share_fine"] > 0.95, cs["stacks"]
        assert 0.8 < coarse["gain"][0] < 1.25 and coarse["registered"] and coarse["match"] > 0.9
        assert abs(abs(coarse["rotation_deg"]) - 30.0) < 1.0, coarse
        for f in ("final.png", "stack_linear.tif", "noise_linear.tif", "session.json"):
            assert layout.at(found[0], f).exists(), f
        assert rep["members"] == ids
        assert set(fine["rgb_shift_native_px"]) >= {"R", "B"} and "rgb_shift_before" not in rep
        assert rep["linear"]["rgb_shift_before"] == fine["rgb_shift_native_px"], rep["linear"]
        a = sources._imread(str(layout.at(found[0], "stack_linear.tif")))
        t = sources._imread(str(layout.at(Path(fine["output"]), "stack_linear.tif")))
        assert a.shape == t.shape
        assert [e for e in ev if e["event"] == "run_done"][0]["status"] == "ok"
        r, ev = _run("process", "--root", lib, "--json", "--set", "combine.across_scales=false")
        assert r.returncode == 0 and len(sorted(out.glob("combined_0300-0302_scales_processed-*"))) == 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _synthetic_check():
    """This folder's synthetic_check.py under a name of its own: other tools' tests have a
    synthetic_check too, and a pytest run from the tools folder (_tools) imports them all."""
    import importlib.util
    here = Path(__file__).resolve().parent
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    spec = importlib.util.spec_from_file_location("planetproc_synthetic_check", here / "synthetic_check.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod

def test_run_with_a_gear_setup():
    """With a gear file the captures match a setup; the combined result carries their gear record
    (the run once failed on it: KeyError 'how' when reporting the combined result's gear)."""
    GEAR = _synthetic_check().GEAR
    tmp = Path(tempfile.mkdtemp(prefix="planetproc_combine_gear_"))
    try:
        lib = tmp / "Astrophotography"
        night = lib / "Jupiter" / "2026-01-10"
        _capture(night, "0300")
        _capture(night, "0302")
        gfile = tmp / "gear.json"
        gfile.write_text(json.dumps(GEAR))
        r, ev = _run("run", "--root", lib, "--json", "--gear-confirmed", gear=gfile)
        assert r.returncode == 0, (r.returncode, r.stderr[-2000:])
        comb = sorted((lib / "_processed" / "Jupiter" / "2026-01-10").glob("combined_0300-0302_processed-*"))
        assert len(comb) == 1
        rep = json.loads(layout.at(comb[0], "report.json").read_text())
        assert rep["gear"]["format"] == gearrecord.FORMAT and rep["gear"]["tool"] == "planetproc"     # the one layout (#335)
        rep["gear"] = gearrecord.capture(rep["gear"])
        assert rep["status"] == "ok" and rep["gear"]["setup"] and "how" in rep["gear"], rep.get("gear")
        sess = json.loads((comb[0] / "session.json").read_text())
        assert gearrecord.capture(sess["gear"])["setup"] == rep["gear"]["setup"]
        msgs = [e.get("message", "") for e in ev if e["event"] == "message"]
        assert any(m.startswith("Jupiter/2026-01-10/combined_0300-0302: gear: '") for m in msgs), msgs[-5:]
        assert [e for e in ev if e["event"] == "run_done"][0]["status"] == "ok"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    import traceback
    bad = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        try:
            fn()
            print("ok  ", name)
        except Exception:  # noqa: BLE001
            bad += 1
            print("FAIL", name)
            traceback.print_exc()
    print("ALL OK" if not bad else f"{bad} FAILED")
    sys.exit(1 if bad else 0)
