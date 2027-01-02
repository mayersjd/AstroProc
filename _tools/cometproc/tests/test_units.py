"""Unit tests: comet detection, star matching guided by the comet, the path fit, the ephemeris."""
import datetime as dt
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cometproc import comet, ephem  # noqa: E402
from cometproc import register as reg  # noqa: E402
from tests.synthetic_check import SAMPLE_HORIZONS  # noqa: E402


def _field(rng, h=400, w=600, comet_at=(300.0, 200.0), comet_amp=400.0, star_amp=0.0, star_at=(120.0, 100.0)):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    img = rng.normal(200.0, 4.0, (h, w))
    if comet_amp:
        r = np.hypot(xx - comet_at[0], yy - comet_at[1])
        img += comet_amp * 3.0 / (r + 3.0)                      # coma: ~1/r
    if star_amp:
        r = np.hypot(xx - star_at[0], yy - star_at[1])
        img += star_amp * np.exp(-0.5 * (r / 1.2) ** 2) + 0.05 * star_amp * (2.0 / (r + 2.0)) ** 3  # star + glare
    return img.astype(np.float32)


def test_detect_finds_coma_not_star():
    rng = np.random.default_rng(3)
    img = _field(rng, star_amp=30000.0)
    d = comet.detect(img)
    assert d["found"] and not d["star_like"]
    assert math.hypot(d["x"] - 300, d["y"] - 200) < 2.0
    assert d["slope"] > comet.STAR_SLOPE


def test_detect_flags_lone_bright_star():
    rng = np.random.default_rng(4)
    img = _field(rng, comet_amp=0.0, star_amp=40000.0, star_at=(300.0, 200.0))
    d = comet.detect(img)
    assert (not d["found"]) or d["star_like"]


def _wide_coma(star_at=None, core_clip=None):
    """A bright comet whose coma spans hundreds of pixels, with a saturated star inside it (or a saturated
    core of its own): the image and its saturated pixels."""
    rng = np.random.default_rng(12)
    yy, xx = np.mgrid[0:900, 0:1200].astype(np.float64)
    r = np.hypot(xx - 600, yy - 450)
    img = 200.0 + 4000.0 * 6.0 / (r + 6.0) + rng.normal(0, 4, r.shape)
    if star_at:
        img += 60000.0 * np.exp(-0.5 * (np.hypot(xx - star_at[0], yy - star_at[1]) / 1.2) ** 2)
    clip = core_clip or 30000.0
    return np.minimum(img, clip).astype(np.float32), img >= clip


def test_a_saturated_star_in_the_coma_is_not_its_core():
    """The star's distance was taken for the size of the comet's saturated core, its profile was then
    measured from there on, and the comet passed for a star (#1378)."""
    img, sat = _wide_coma(star_at=(760.0, 520.0))
    assert sat.any()
    d = comet.detect(img, sat=sat)
    assert d["found"] and not d["star_like"] and math.hypot(d["x"] - 600, d["y"] - 450) < 1.0
    assert -1.3 < d["slope"] < -0.7
    assert comet.saturated_core(sat, d["x"], d["y"], d["r_half"], d["r_coma"]) == (0, 0.0)


def test_the_comets_own_saturated_core_is_measured():
    img, sat = _wide_coma(star_at=(760.0, 520.0), core_clip=2200.0)
    d = comet.detect(img, sat=sat)
    n, r = comet.saturated_core(sat, d["x"], d["y"], d["r_half"], d["r_coma"])
    # 4000 * 6 / (r + 6) = 2000 at r = 6
    assert 80 < n < 150 and 5.5 < r < 8.0
    assert not d["star_like"] and math.hypot(d["x"] - 600, d["y"] - 450) < 1.0


def _rich_field(comet_amp):
    """Twelve stars that each stand out more than the comet does (when there is one)."""
    rng = np.random.default_rng(21)
    yy, xx = np.mgrid[0:800, 0:1100].astype(np.float64)
    img = 200.0 + rng.normal(0, 4, xx.shape)
    if comet_amp:
        img += comet_amp * 5.0 / (np.hypot(xx - 550, yy - 400) + 5.0)
    for k in range(12):
        a = 2 * math.pi * k / 12
        r = np.hypot(xx - (550 + 400 * math.cos(a)), yy - (400 + 300 * math.sin(a)))
        img += 50000.0 * np.exp(-0.5 * (r / 3.0) ** 2) + 3000.0 * (3.0 / (r + 3.0)) ** 3
    return img.astype(np.float32)


def test_a_comet_is_found_among_many_brighter_stars():
    """Only the five strongest objects were looked at (#1379)."""
    d = comet.detect(_rich_field(500.0))
    assert d["found"] and not d["star_like"]
    assert math.hypot(d["x"] - 550, d["y"] - 400) < 2.0
    assert sum(c["star_like"] for c in d["candidates"]) >= 5      # stars came first


def test_many_bright_stars_without_a_comet_stay_star_like():
    assert comet.detect(_rich_field(0.0))["star_like"]


def _trailed(img, length, angle_deg):
    """Smear an image along a line (a trailed exposure)."""
    from scipy import ndimage
    k = np.zeros((int(length) * 2 + 3,) * 2)
    c = k.shape[0] // 2
    for t in np.linspace(-length / 2, length / 2, int(length * 3)):
        k[int(round(c + t * math.sin(math.radians(angle_deg)))), int(round(c + t * math.cos(math.radians(angle_deg))))] += 1
    return ndimage.convolve(img, k / k.sum())


def _source(seed, kind, amp, length, angle_deg=75.0, tail=0.0):
    from scipy import ndimage
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:400, 0:400].astype(np.float64)
    r = np.hypot(xx - 200, yy - 200)
    if kind == "star":
        img = amp * np.exp(-0.5 * (r / 1.2) ** 2) + 0.1 * amp * (2 / (r + 2)) ** 2.5
    else:
        a = math.radians(30)
        along = (xx - 200) * math.cos(a) + (yy - 200) * math.sin(a)
        perp = -(xx - 200) * math.sin(a) + (yy - 200) * math.cos(a)
        img = amp * 10 / (r + 1.5) * np.exp(-r / 12.0) + tail * amp * 2 * (along > 0) * \
            np.exp(-perp ** 2 / (2 * (2 + 0.08 * np.clip(along, 0, None)) ** 2)) * np.exp(-np.clip(along, 0, None) / 100)
        img = ndimage.gaussian_filter(img, 1.2)
    img = _trailed(img, length, angle_deg) if length else img
    return (img + 100 + rng.normal(0, 5, img.shape)).astype(np.float32)


def test_trailed_star_is_star_like():
    """A trailed star whose small halo fades like a coma: narrow across its trail."""
    img = _source(67, "star", 600.0, 26)
    d = comet.detect(img)
    assert d["found"] and d["star_like"] and d["cross"] < comet.CROSS_MIN
    old = comet.CROSS_MIN
    try:                                       # without the check it passed for a coma
        comet.CROSS_MIN = -1.0
        assert not comet.detect(img)["star_like"]
    finally:
        comet.CROSS_MIN = old


@pytest.mark.parametrize("amp,length,angle", [(8.0, 0, 0.0), (8.0, 12, 30.0), (12.0, 0, 0.0)])
def test_small_faint_comet_stays_comet_like(amp, length, angle):
    """A small, faint coma elongated by its tail (and trailing) is checked across its long axis,
    and passes: a coma is extended every way."""
    d = comet.detect(_source(3, "comet", amp, length, angle, tail=1.0))
    assert d["found"] and not d["star_like"]
    assert math.isfinite(d["cross"]) and d["cross"] >= comet.CROSS_MIN
def test_guided_shift_cache_not_stale():
    """Star lists made and freed one after another (as when nights follow each other in one run)
    can get the same id: the cached FFT of an earlier list must not be used for a later one."""
    wrong = 0
    for i in range(40):
        rng = np.random.default_rng(i)
        x, y = rng.uniform(20, 580, 60), rng.uniform(20, 380, 60)
        src = reg._st({"x": x.tolist(), "y": y.tolist(), "peak": [100.0] * 60, "count": 60})
        dst = reg._st({"x": (x + 7).tolist(), "y": (y - 4).tolist(), "peak": [100.0] * 60, "count": 60})
        m, n, rms = reg.guided_shift(src, dst, (400, 600), np.array([7.0, -4.0]), 30, 3.0, 3)
        wrong += not (m is not None and abs(m[0, 2] - 7) < 0.5 and abs(m[1, 2] + 4) < 0.5)
        del src, dst
    assert wrong == 0


def _stars(rng, n=40, shape=(800, 1200)):
    xy = np.column_stack([rng.uniform(20, shape[1] - 20, n), rng.uniform(20, shape[0] - 20, n)])
    return xy, rng.uniform(20, 300, n)


def _st(xy, peak):
    return {"x": xy[:, 0].copy(), "y": xy[:, 1].copy(), "peak": peak.copy(), "count": len(xy)}


@pytest.mark.parametrize("rot", [0.0, 3.0])
def test_guided_shift_recovers_motion(rot):
    rng = np.random.default_rng(5)
    shape = (800, 1200)
    xy, pk = _stars(rng, shape=shape)
    c = np.array([600.0, 400.0])
    th = math.radians(rot)
    A = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]])
    d = np.array([37.3, -21.6])
    xy2 = (xy - c) @ A.T + c + d + rng.normal(0, 0.1, xy.shape)
    inside = (xy2[:, 0] > 5) & (xy2[:, 0] < shape[1] - 5) & (xy2[:, 1] > 5) & (xy2[:, 1] < shape[0] - 5)
    src, dst = _st(xy, pk), _st(xy2[inside], pk[inside])
    reg._FFT_CACHE.clear()
    rots = (0.0,) if rot == 0 else tuple(np.arange(-6, 6.01, 1.5))
    m, pairs, rms = reg.guided_shift(src, dst, shape, d + np.array([5.0, -4.0]), 25.0, 3.0, 4, centre=c,
                                     rotations=rots)
    assert m is not None and pairs >= 0.8 * inside.sum()
    test = np.array([[100.0, 100.0], [1100.0, 700.0]])
    want = (test - c) @ A.T + c + d
    got = test @ m[:, :2].T + m[:, 2]
    assert np.max(np.hypot(*(got - want).T)) < 0.5
    assert rms < 0.5


def test_phase_shift_translation():
    rng = np.random.default_rng(6)
    shape = (600, 900)
    xy, pk = _stars(rng, 30, shape)
    d = np.array([-14.2, 9.7])
    src, dst = _st(xy, pk), _st(xy + d, pk)
    m, pairs, _ = reg.phase_shift(src, dst, shape, 3.0, 4)
    assert m is not None and pairs >= 25
    assert np.allclose(m[:, 2], d, atol=0.2)


def test_fit_track_rejects_outliers():
    rng = np.random.default_rng(7)
    t = np.linspace(0, 60, 40)
    xy = np.column_stack([100 + 0.8 * t + 0.002 * t ** 2, 50 - 0.3 * t]) + rng.normal(0, 0.2, (40, 2))
    xy[[5, 22]] += [[15, -9], [-20, 12]]                          # two frames on wrong stars
    cx, cy, use, deg = reg.fit_track(t, xy, 2, 3.0)
    assert not use[5] and not use[22] and use.sum() == 38
    assert abs(np.polyval(np.polyder(cx), 30) - (0.8 + 0.004 * 30)) < 0.02
    assert deg == 2


def test_drop_sensor_artifacts():
    rng = np.random.default_rng(8)
    st, paths = {}, []
    for i in range(12):
        xy, pk = _stars(rng, 20)
        xy = np.vstack([xy, [[333.0, 444.0]]])                    # a warm pixel in every frame
        st[f"f{i}"] = _st(xy, np.append(pk, 50))
        paths.append(f"f{i}")
    assert reg.drop_sensor_artifacts(st, paths) >= 12
    assert all(not np.any(np.hypot(st[p]["x"] - 333, st[p]["y"] - 444) < 0.5) for p in paths)


def test_remove_fixed_pattern_even_when_it_outnumbers_moving_stars():
    fixed = np.column_stack([np.arange(20) * 10.0, np.full(20, 100.0)])
    st = {}
    for i in range(12):
        moving = np.array([[30, 40], [90, 80], [200, 60]]) + [2 * i, 0]
        xy = np.vstack([moving, fixed])
        st[str(i)] = _st(xy, np.ones(len(xy)))
    assert reg.drop_sensor_artifacts(st, list(st)) == 12 * len(fixed)
    assert all(s["count"] == 3 and (s["y"] < 100).all() for s in st.values())


def test_drifting_stars_cross_the_same_sensor_position_at_different_times():
    sky = np.array([[20.0, 40.0], [24.0, 40.0], [80.0, 90.0]])
    st = {}
    for i in range(45):
        moving = sky + [i / 8, 0] if i != 22 else sky[:0]  # a single cloudy frame
        xy = np.vstack([moving, [[100.0, 120.0]]])
        if i in (17, 18):
            xy = xy[:0]  # frames with no detections at all
        st[str(i)] = _st(xy, np.ones(len(xy)))
    assert reg.drop_sensor_artifacts(st, list(st)) == len(st) - 2
    for i, stars in enumerate(st.values()):
        assert stars["count"] == (0 if i in (17, 18, 22) else 3)
        assert (stars["y"] < 120).all()


def test_local_matches_keep_both_sides_of_a_gap_in_a_slow_track():
    sky = np.array([[20.0, 40.0], [40.0, 60.0], [80.0, 90.0]])
    st = {}
    for i in range(24):
        moving = sky + [i * 0.05, 0] if i not in (9, 10) else sky[:0]
        xy = np.vstack([moving, [[100.0, 120.0]]])
        st[str(i)] = _st(xy, np.ones(len(xy)))
    assert reg.drop_sensor_artifacts(st, list(st)) == len(st)
    assert all(s["count"] == (0 if i in (9, 10) else 3) for i, s in enumerate(st.values()))


@pytest.mark.parametrize("drift", [0.0, 0.8, 1.6])
@pytest.mark.parametrize("n_warm", [0, 12, 60])
def test_a_guided_field_that_moves_by_less_than_two_pixels_keeps_its_stars(drift, n_warm):
    """Nearly every star was dropped as a sensor fault, and the frames couldn't be aligned (#1592)."""
    rng = np.random.default_rng(3)
    sky, peaks = _stars(rng, 70)
    warm = rng.uniform(20, 380, (n_warm, 2))
    st, n = {}, 14
    for i in range(n):
        there = rng.random(70) < 0.9
        noise, blips = rng.normal(0, 0.12, sky.shape), rng.uniform(0, 400, (8, 2))
        at = np.vstack([(sky + noise + [drift * i / (n - 1), 0.4 * drift * np.sin(i)])[there], warm + rng.normal(0, 0.05, warm.shape), blips])
        st[str(i)] = _st(at, np.concatenate([peaks[there], np.full(n_warm + 8, np.median(peaks) / 4)]))
    is_warm = lambda s: np.array([len(warm) and np.hypot(*(warm - p).T).min() < 0.5 for p in zip(s["x"], s["y"], strict=True)])    # noqa: E731
    before = sum(s["count"] for s in st.values())
    dropped = reg.drop_sensor_artifacts(st, list(st))
    kept_warm = sum(int(is_warm(s).sum()) for s in st.values())
    assert abs(before - dropped - sum(s["count"] for s in st.values())) == 0
    assert dropped - (n * n_warm - kept_warm) <= 0.01 * n * 70, "stars are kept"
    if drift > 1:
        assert kept_warm <= 0.05 * n * n_warm, "and warm pixels aren't, where the motion tells them apart"


def test_a_lone_fixed_detection_is_not_a_star_field():
    st = {str(i): _st(np.array([[333.0, 444.0]]), np.array([50.0])) for i in range(12)}
    assert reg.drop_sensor_artifacts(st, list(st)) == 12
    assert all(s["count"] == 0 for s in st.values())


def test_centroid_noise_is_not_a_common_drift():
    """A few stars happen to shift between halves, in different directions."""
    rng = np.random.default_rng(8)
    sky = np.indices((15, 10)).reshape(2, -1).T * 40.0
    st = {str(i): _st(sky + rng.normal(0, 0.02, sky.shape), np.ones(len(sky))) for i in range(8)}
    assert reg.drop_sensor_artifacts(st, list(st)) == 0
    assert all(s["count"] == len(sky) for s in st.values())


def test_ephemeris_table_and_interpolation():
    rows = ephem.parse(SAMPLE_HORIZONS)
    assert len(rows) == 2 and rows[0]["time"].tzinfo is not None
    mid = rows[0]["time"] + (rows[1]["time"] - rows[0]["time"]) / 2
    r = ephem.at(rows, mid)
    assert r["ra"] == pytest.approx((rows[0]["ra"] + rows[1]["ra"]) / 2, abs=1e-6)
    mo = ephem.motion({"ra_rate": 60.0, "dec_rate": 0.0})
    assert mo["speed_arcsec_min"] == pytest.approx(1.0) and mo["pa_deg"] == pytest.approx(90.0)
    assert ephem.designation_from_name("C-2023 A3 Tsuchinshan-ATLAS") == "C/2023 A3"
    assert ephem.designation_from_name("Orion Nebula") is None
    u = ephem.to_utc(dt.datetime(2023, 1, 20, 21, 0), "America/New_York")
    assert u.hour == 2 and u.day == 21


def test_phase_shift_starts_from_no_shift_at_an_odd_size(monkeypatch):
    """#1077: the same stars twice, on a picture whose padded lengths are odd: the correlation's starting point
    (before the stars refine it) is no shift, not half a pixel."""
    rng = np.random.default_rng(8)
    shape = (135, 125)
    xy, pk = _stars(rng, 12, shape)
    seen = []
    monkeypatch.setattr(reg, "refine", lambda s, d, m0, tol, k: (seen.append(m0) or (m0, len(s), 0.0)))
    reg.phase_shift(_st(xy, pk), _st(xy, pk), shape, 3.0, 4)
    assert seen and np.abs(seen[0][:, 2]).max() < 0.05, seen[0]


def test_a_mono_camera_s_filters_are_told_apart_and_said():
    """#1307: a comet night through several filters: one warning that the picture is grey, and none for one filter."""
    from astrocore.frames import Frame
    from cometproc import inventory

    def said(*filters):
        fs = [Frame(path=f"{i}.fits", cls="light", auto_class="light", filter=f) for i, f in enumerate(filters)]
        return [w for w in inventory._comet_warnings(fs, {f.path: {} for f in fs}) if "filters" in w]
    assert said("L", "L") == [] == said("", "")
    (w,) = said("G", "R", "G", "B")
    assert "3 filters (B, G, R)" in w and "one grey picture" in w


def test_frames_are_compared_through_one_aperture():
    """One comet under an even sky, whose middle comes out a pixel smaller in some frames: none is faint (#1681). Cloud still is."""
    from astrocore.frames import Frame
    from cometproc import inventory as I
    from cometproc.config import DEFAULTS
    yy, xx = np.mgrid[0:300, 0:300].astype(np.float32)
    def picture(x, y, light=1.0, seed=0):
        r = np.hypot(xx - x, yy - y)
        return light * (900 * np.exp(-0.5 * (r / 1.0) ** 2) + 400 / (1 + r / 4)) + 1000 + np.random.default_rng(seed).normal(0, 4, r.shape)
    frames, comets = [], {}
    for i in range(12):
        m = comet.measure(picture(150 + i / 12, 150 - i / 17, 0.3 if i == 11 else 1.0, i).astype(np.float32), 150, 150)
        f = Frame(path=f"{i}.fits", sky=1000.0, stars=50, elong=1.1)
        f.auto_class = "light"
        frames.append(f)
        comets[f.path] = {**m, "found": True, "r_half": 2 * m["r_half"]}
    steps = {c["r_half"] for c in comets.values()}
    assert len(steps) > 1, steps                                       # (what the fault needs)
    flux = [c["flux"] for c in comets.values()]
    assert min(flux[:11]) < 0.75 * max(flux[:11]), flux
    I.grade({"a": frames}, comets, DEFAULTS["inventory"])
    flux = [c["flux"] for c in comets.values()]
    assert min(flux[:11]) > 0.97 * max(flux[:11]), flux
    assert [f.auto_class for f in frames] == ["light"] * 11 + ["reject"] and "comet faint" in frames[11].quality
