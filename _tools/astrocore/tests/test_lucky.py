"""astrocore.lucky: the lucky-imaging core (from planetproc). planetproc's own tests and
its synthetic check cover the stacker end to end; these check the pieces without planetproc."""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore.lucky import align, imgutil, stack  # noqa: E402

S = 96
SETTINGS = {"keep_fraction": "auto", "min_frames": 5, "max_frames": 400, "preselect_fraction": 0.8,
            "drizzle": 1.0, "local_align": "auto", "split_alignment": False, "reference_frames": 10,
            "ap_size": "auto"}


def _disc(cx, cy, r=18, size=S, blur=1.2):
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    rr = np.hypot(xx - cx, yy - cy)
    d = np.where(rr < r, 0.5 + 0.2 * np.sin(xx / 3.0) * np.cos(yy / 4.0), 0.0).astype(np.float32)
    return cv2.GaussianBlur(d, (0, 0), blur) + 0.03


def _frameset(n=40, seed=1, times=None):
    rng = np.random.default_rng(seed)
    crops = np.empty((n, S, S), np.uint16)
    shifts = rng.normal(0, 1.0, (n, 2))
    blur = 1.0 + np.abs(rng.normal(0, 0.5, n))
    for k in range(n):
        img = _disc(S / 2 + shifts[k, 0], S / 2 + shifts[k, 1], blur=blur[k]) + rng.normal(0, 0.01, (S, S))
        crops[k] = (np.clip(img, 0, 1) * 60000).astype(np.uint16)
    q = np.array([imgutil.gradient_energy(c.astype(np.float32) / 60000, None) for c in crops], np.float32)
    z = np.zeros(n, np.int32)
    return stack.FrameSet(path="synthetic", n=n, size=S, bayer=None, channels=1, max_value=65535,
                          crops=crops, x0=z, y0=z, ok=np.ones(n, bool), quality=q,
                          level=np.full(n, 0.5 * 60000, np.float32), saturated=np.zeros(n, np.float32),
                          diam_frames=np.full(n, 36.0, np.float32), diameter=36.0, extent=36.0,
                          times=times, frame_shape=(S, S))


def test_registration_is_sub_pixel():
    ref = _disc(S / 2, S / 2)
    for dx, dy in ((1.3, -0.7), (-2.45, 3.1)):
        m = np.float32([[1, 0, dx], [0, 1, dy]])
        img = cv2.warpAffine(ref, m, (S, S), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        sx, sy, q = align.register(ref, img)
        assert abs(sx - dx) < 0.08 and abs(sy - dy) < 0.08, (sx, sy, dx, dy)
        assert q > 4
        back = align.translate(img, sx, sy)
        assert np.abs(back - ref)[20:-20, 20:-20].mean() < 0.01


def test_stack_and_its_noise_image():
    fs = _frameset()
    res, info = stack.stack(fs, SETTINGS, log=lambda *a: None)
    assert info["frames_contributing"] >= 10 and info["rotation"] is None, info
    # aligned and scaled to the true disc, the stack is closer to it than its best single frame is
    truth = _disc(S / 2, S / 2, blur=1.0)

    def error(img):
        dx, dy, _ = align.register(truth, img)
        a = align.translate(img, dx, dy)[24:-24, 24:-24].ravel()
        t = truth[24:-24, 24:-24].ravel()
        k, c = np.polyfit(a, t, 1)
        return float(np.abs(k * a + c - t).mean())
    assert error(res["image"]) < 0.7 * error(res["best_frame"]), (error(res["image"]), error(res["best_frame"]))
    # the noise image is about as strong as one frame's noise over the frames stacked
    est = float(np.std(res["noise"][24:-24, 24:-24]))
    assert 0.3 * 0.01 / np.sqrt(info["frames_contributing"]) < est < 3 * 0.01 / np.sqrt(info["frames_contributing"])


def test_the_time_window_is_the_tools():
    fs = _frameset(times=np.arange(40) * 1.0)
    seen = {}

    def window(fs_, idx, log):
        seen["n"] = len(idx)
        return idx[:12], {"frames_in_window": 12}
    res, info = stack.stack(fs, SETTINGS, window, log=lambda *a: None)
    assert seen["n"] >= 30 and info["rotation"] == {"frames_in_window": 12}
    assert set(res["used"]) <= set(np.arange(40)[:40]) and info["frames_candidates"] == 12


def test_pool_and_saving(tmp_path):
    a = _frameset(seed=2)
    b = _frameset(n=30, seed=3)
    for f, d in ((a, tmp_path / "a"), (b, tmp_path / "b")):
        d.mkdir()
        mm = np.memmap(d / "crops.u16", dtype=np.uint16, mode="w+", shape=f.crops.shape)
        mm[:] = f.crops
        mm.flush()
        f.crops = mm
        stack.save_frameset(f, d)
    la, lb = stack.load_frameset(tmp_path / "a"), stack.load_frameset(tmp_path / "b")
    assert np.array_equal(np.asarray(la.crops), np.asarray(a.crops)) and la.diameter == a.diameter
    pool = stack.Pool([la, lb])
    assert pool.n == 70 and np.allclose(np.median(pool.quality[:40]), 1.0)
    assert np.array_equal(stack.prepare(pool, 45), stack.prepare(lb, 5))
    res, info = stack.stack(pool, SETTINGS, log=lambda *a: None)
    assert res is not None and info["frames_total"] == 70


def test_keep_share_and_hot_pixels():
    assert stack.keep_share("auto") is None and stack.keep_share(50) == stack.keep_share("50%") == 0.5
    raw = np.full((10, 10), 100, np.uint16)
    raw[4, 4] = 60000
    hot = np.zeros_like(raw, bool)
    hot[4, 4] = True
    assert imgutil.fix_hot_pixels(raw, hot, None)[4, 4] == 100
    m = imgutil.disc_mask(_disc(S / 2, S / 2), rel=0.15, dilate=0)
    assert abs(m.sum() - np.pi * 18 ** 2) < 0.15 * np.pi * 18 ** 2


# ---------------------------------------------------------------------------------------- 0.18
from astrocore.lucky import restore, sharpen  # noqa: E402


def _blurred_disc(sigma, size=160, r=50, rng=None):
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    rr = np.hypot(xx - size / 2, yy - size / 2)
    d = np.where(rr < r, 0.6, 0.0).astype(np.float32)
    out = cv2.GaussianBlur(d, (0, 0), sigma) + 0.02
    return out if rng is None else out + rng.normal(0, 0.003, out.shape).astype(np.float32)


def test_the_blur_measured_at_the_limb():
    for sigma in (1.5, 3.0):
        img = _blurred_disc(sigma)
        m = imgutil.disc_mask(img, rel=0.12, dilate=0)
        est = sharpen.estimate_psf_sigma(img, m)
        assert abs(est - sigma) < 0.25 * sigma, (sigma, est)


def test_sharpening_undoes_blur_and_holds_the_limb():
    img = _blurred_disc(2.0)
    t = sharpen.sharpen_transfer(2.0, 1.4, 0.75)
    assert t(np.array([0.0]))[0] == 1.0 and t(np.array([0.08]))[0] > 1.1
    out = sharpen.radial_filter(img, t)
    sd = sharpen.signed_distance(sharpen.target_region(img))
    held = sharpen.hold_limb(out, img, sd, 2.0)
    sky = sd < -3
    assert held[sky].min() >= img[sky].min() - 1e-6          # no dark moat outside the limb
    edge = lambda x: float(np.abs(np.diff(x[80, 20:60])).max())   # noqa: E731
    assert edge(held) > 1.2 * edge(img)                        # the limb is steeper


def test_diffraction_and_the_wiener_filter():
    fc = restore.diffraction_cutoff(90, 0.35)          # 90 mm at 0.35"/px
    assert 0.25 < fc < 0.3
    f = np.array([0.0, fc / 2, fc, 2 * fc])
    m = restore.diffraction_mtf(f, fc)
    assert m[0] == 1.0 and 0.35 < m[1] < 0.4 and m[2] == 0.0 and m[3] == 0.0
    centers = np.linspace(0.01, 0.49, 25)
    snr = 100.0 * np.exp(-centers / 0.05)
    h = np.exp(-(centers / 0.1) ** 2)
    g = restore.wiener_transfer(centers, snr, h, restore.supported_cutoff(centers, snr))
    assert g(0.05) > 1.0 and abs(g(0.45) - 1.0) < 1e-9       # boost where the signal is, none in the noise
    assert restore.supported_cutoff(centers, snr, fc=0.1) == 0.1


def test_the_blur_from_the_spectrum():
    centers = np.linspace(0.01, 0.49, 49)
    scene = 1e3 * centers ** -restore.SCENE_SLOPE
    h = np.exp(-(2 * np.pi * 1.5 * centers) ** 2 / 2)
    pn = np.full_like(centers, 1e-3)
    est = restore.blur_from_spectrum(centers, scene * h * h + pn, pn, 200.0)
    # anchored where the signal is least blurred: the coarsest ring of the anchor band
    k0 = int(np.argmax(centers >= restore.ANCHOR_F[0]))
    ok = (centers > centers[k0]) & (scene * h * h > 10 * pn)
    assert np.allclose(est[ok], (h / h[k0])[ok], rtol=0.02)


def test_a_frames_signal_is_told_from_its_noise():
    """signal_weight on frames of a blurred texture with noise: near 1 where the texture is far above the noise,
    near 0 where the blur left nothing, and the more noise, the sooner it falls. Shifts measured with it are
    nearer the truth than with every scale counting."""
    rng = np.random.default_rng(0)
    scene = cv2.GaussianBlur(rng.normal(size=(96, 96)).astype(np.float32), (0, 0), 2.5)
    scene /= scene.std()
    f = (np.arange(align.RINGS) + 0.5) * align.RING

    def frames(noise, n=12):
        return [scene + noise * rng.normal(size=scene.shape).astype(np.float32) for _ in range(n)]
    little, much = align.signal_weight(frames(0.2)), align.signal_weight(frames(2.0))
    assert little[f < 0.06].min() > 0.95 and little[f > 0.35].max() < 0.1, np.round(little, 2)
    assert much[(f > 0.08) & (f < 0.2)].mean() < 0.6 * little[(f > 0.08) & (f < 0.2)].mean()
    assert align.signal_weight(frames(0.2, 2)) is None
    assert align.signal_weight([rng.normal(size=(96, 96)) for _ in range(12)]) is None      # nothing but noise

    ref = np.mean(frames(2.0, 25), axis=0)
    off = {}
    for way, w in (("weighted", much), ("all scales", None)):
        reg = align.Registrar(ref, weight=w)
        off[way] = np.median([np.hypot(*(np.array(reg.shift(align.translate(x, dx, dy, border=cv2.BORDER_WRAP))[:2]) + (dx, dy)))
                              for x in frames(2.0, 40) for dx, dy in (rng.integers(-3, 4, 2),)])
    assert off["weighted"] < 0.8 * off["all scales"], off


def test_the_channels_offset():
    g = _blurred_disc(1.5)
    r = cv2.warpAffine(g, np.float32([[1, 0, 1.4], [0, 1, -0.6]]), g.shape[::-1], flags=cv2.INTER_CUBIC)
    dx, dy, how = align.rgb_shift(g, r, imgutil.disc_mask(g, rel=0.12, dilate=0))
    assert how in ("registered", "centroid") and abs(dx - 1.4) < 0.15 and abs(dy + 0.6) < 0.15


def test_the_channels_offset_from_their_outlines():
    """A channel whose brightness changes across the disc (here one side 15 % brighter, and darker
    towards the limb than green): its centroid moves by pixels, its outline doesn't (#313)."""
    yy, xx = np.mgrid[0:200, 0:200].astype(np.float32)

    def disc(cx, ld, grad):
        rr = np.hypot(xx - cx, yy - 100)
        mu = np.sqrt(np.clip(1 - (rr / 60) ** 2, 0, 1))
        d = np.where(rr < 60, (1 - ld * (1 - mu)) * (1 + grad * (xx - cx) / 60), 0).astype(np.float32)
        return cv2.GaussianBlur(d, (0, 0), 2.5) + 0.02
    g, r = disc(100.0, 0.5, 0.0), disc(100.7, 0.8, 0.15)
    box = (20, 180, 20, 180)
    dx, dy = align.outline_shift(g, r, box)
    assert abs(dx - 0.7) < 0.1 and abs(dy) < 0.1
    assert abs(align._centroid(r, box)[0] - align._centroid(g, box)[0] - 0.7) > 2   # what it replaces
    assert align.outline_shift(np.zeros((200, 200), np.float32), g, box) is None


def _banded_planet(d, blur, shifts, seed, up=3):
    """A flattened planet in B, G and R at a random turn: belts and spots three times as strong in blue as in
    red, limb darkening and blur that differ by colour, noise; blue and red moved by `shifts`."""
    n = int(d * 2.1)
    y, x = (np.mgrid[0:n * up, 0:n * up] + 0.5) / up - n / 2
    t = np.random.default_rng(seed)
    phase, amp, turn = t.uniform(0, 6, 6), t.uniform(0.03, 0.12, 6), t.uniform(0, 3)
    spots = t.uniform(-0.6, 0.6, (3, 2))
    out = []
    for c, (contrast, k, level) in enumerate(((1.6, 1.15, 0.7), (1.0, 1.0, 0.8), (0.55, 0.85, 0.75))):
        dx, dy = shifts[c]
        u = ((x - dx) * np.cos(turn) + (y - dy) * np.sin(turn)) / (d / 2)
        v = (-(x - dx) * np.sin(turn) + (y - dy) * np.cos(turn)) / (d / 2 * 0.935)
        tex = 1 + contrast * sum(a * np.sin((j + 1.5) * 2.2 * v + p + 0.3 * np.sin(3 * u + p))
                                 for j, (a, p) in enumerate(zip(amp, phase, strict=True)))
        for a, b in spots:
            tex = tex - 0.1 * contrast * np.exp(-((u - a) ** 2 + 4 * (v - b) ** 2) / 0.015)
        mu = np.sqrt(np.clip(1 - u * u - v * v, 0, 1))
        img = cv2.resize((level * mu ** k * tex).astype(np.float32), (n, n), interpolation=cv2.INTER_AREA)
        img = cv2.GaussianBlur(img, (0, 0), blur * (1.08, 1.0, 0.97)[c])
        out.append(img + cv2.GaussianBlur(t.normal(0, 0.006, (n, n)).astype(np.float32), (0, 0), 0.8))
    return np.dstack(out)


def test_the_channels_offset_on_a_flattened_planet_with_belts():
    """Red and blue moved up to 4 px opposite ways, as the air does it (#1052). Circles fitted to the
    outlines were off by several px on some of these."""
    rng = np.random.default_rng(0)
    for d, blur in ((25, 2.0), (60, 2.0), (74, 5.4), (100, 3.5)):
        off = []
        for seed in range(12):
            way, s = rng.uniform(0, 2 * np.pi), rng.uniform(0, 4)
            blue = np.array([np.cos(way), np.sin(way)]) * -s
            img = _banded_planet(d, blur, (blue, (0, 0), -0.8 * blue), seed)
            mask = imgutil.disc_mask(img[..., 1], rel=0.12, dilate=0)
            for c, true in ((0, blue), (2, -0.8 * blue)):
                dx, dy, how = align.rgb_shift(img[..., 1], img[..., c], mask)
                assert how in ("registered", "outline"), (d, seed, how)
                off.append(float(np.hypot(dx - true[0], dy - true[1])))
        assert np.median(off) < 0.4 and max(off) < 1.4, (d, blur, np.round(off, 2))


# ---------------------------------------------------------------------------------------- 0.19
# A close-up of the Sun's or Moon's surface, no limb: a texture larger than the crop, a vignette
# fixed to the sensor (it doesn't move with the texture), whole-frame jitter, a seeing warp that
# changes from frame to frame, varying blur and noise.
CS = 192                   # the crop
BIG = 288                  # the texture


def _texture(seed=5):
    rng = np.random.default_rng(seed)
    t = cv2.GaussianBlur(rng.normal(0, 1, (BIG, BIG)).astype(np.float32), (0, 0), 1.6)
    t = t / t.std()
    yy, xx = np.mgrid[0:BIG, 0:BIG].astype(np.float32)
    for _ in range(6):        # a few darker spots (sunspots, crater floors)
        cx, cy, r = rng.uniform(40, BIG - 40), rng.uniform(40, BIG - 40), rng.uniform(4, 9)
        t -= 2.5 * np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * r * r))
    return 0.5 + 0.06 * t


def _vignette():
    """Strong, off-centre and ringed, like an uneven solar filter's."""
    yy, xx = np.mgrid[0:CS, 0:CS].astype(np.float32)
    r2 = ((xx - CS * 0.3) ** 2 + (yy - CS * 0.4) ** 2) / CS ** 2
    rings = 1 + 0.15 * np.cos(np.hypot(xx - 60, yy - 80) / 9)
    return ((1.0 - 0.9 * r2) * rings).astype(np.float32)


def _warp(rng, amp):
    """A smooth random displacement field (px), about amp rms."""
    g = rng.normal(0, 1, (2, 5, 5)).astype(np.float32)
    f = np.stack([cv2.resize(c, (CS, CS), interpolation=cv2.INTER_CUBIC) for c in g])
    return amp * f / (f.std() + 1e-9)


def _closeup_frames(n=50, seed=11, jitter=4.0, warp=1.0):
    rng = np.random.default_rng(seed)
    tex = _texture()
    vig = _vignette()
    yy, xx = np.mgrid[0:CS, 0:CS].astype(np.float32)
    o = (BIG - CS) / 2
    frames, truth = [], []
    for k in range(n):
        sx, sy = rng.normal(0, jitter, 2)
        w = _warp(rng, warp)
        blur = 0.7 + abs(rng.normal(0, 0.6))
        img = cv2.remap(cv2.GaussianBlur(tex, (0, 0), blur), (xx + o + sx + w[0]).astype(np.float32),
                        (yy + o + sy + w[1]).astype(np.float32), cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
        img = img * vig + rng.normal(0, 0.006, (CS, CS)).astype(np.float32)
        frames.append((k, (np.clip(img, 0, 1) * 60000).astype(np.uint16)))
        truth.append((sx, sy))
    sharp = cv2.GaussianBlur(tex, (0, 0), 0.7)[int(o):int(o) + CS, int(o):int(o) + CS] * vig
    return frames, np.array(truth), sharp


def _error(img, truth, border=28):
    dx, dy, _ = align.register(truth, img, highpass=stack.SURFACE_HIGHPASS_PX)
    a = align.translate(img, dx, dy)[border:-border, border:-border].ravel()
    t = truth[border:-border, border:-border].ravel()
    k, c = np.polyfit(a, t, 1)
    return float(np.abs(k * a + c - t).mean())


def test_registration_on_surface_detail():
    """Under a ringed vignette fixed to the sensor, the high-passed frames lock onto the texture
    to a tenth of a pixel. (The partial whitening alone already keeps a plain correlation off the
    vignette: high-passing gains little there, 0.05 against 0.07 px; it matters for which patches
    have texture, the alignment points.)"""
    rng = np.random.default_rng(2)
    tex, vig = _texture(), _vignette()
    yy, xx = np.mgrid[0:CS, 0:CS].astype(np.float32)
    o = (BIG - CS) / 2

    def shot(dx, dy):
        img = cv2.remap(tex, (xx + o + dx).astype(np.float32), (yy + o + dy).astype(np.float32), cv2.INTER_CUBIC)
        return img * vig + rng.normal(0, 0.006, (CS, CS)).astype(np.float32)
    ref = shot(0, 0)
    errs = {None: [], stack.SURFACE_HIGHPASS_PX: []}
    for dx, dy in ((3.3, -2.1), (-6.4, 4.7), (1.2, 7.9), (-9.0, -3.0)):
        img = shot(dx, dy)
        for hp in errs:
            sx, sy, _ = align.register(ref, img, highpass=hp)      # img(x) = ref(x + d): measures -d
            errs[hp].append(np.hypot(sx + dx, sy + dy))
    assert max(errs[stack.SURFACE_HIGHPASS_PX]) < 0.1, errs
    assert np.mean(errs[stack.SURFACE_HIGHPASS_PX]) <= np.mean(errs[None]) + 0.005, errs


def test_stacking_a_closeup(tmp_path):
    frames, _shifts, truth = _closeup_frames(warp=2.0)
    fs = stack.extract_surface(frames, len(frames), tmp_path, max_value=65535)
    assert fs.surface and fs.size == CS and fs.ok.all() and (fs.quality > 0).all()
    res, info = stack.stack(fs, SETTINGS, log=lambda *a: None)
    assert info["surface"] and info["alignment_points"] >= 16 and info["uncovered_border_px"] > 0, info
    glob, ginfo = stack.stack(fs, dict(SETTINGS, local_align=False), log=lambda *a: None)
    assert ginfo["alignment_points"] == 0
    e_local, e_glob, e_best = _error(res["image"], truth), _error(glob["image"], truth), _error(res["best_frame"], truth)
    # the stack beats its best frame, and the alignment points (each part of the frame aligned on
    # its own) beat aligning the frame as one
    assert e_local < 0.7 * e_best, (e_local, e_best)
    assert e_local < 0.92 * e_glob, (e_local, e_glob)      # 0.75-0.90 over five other seeds
    # the sharper frames grade higher: the grade follows the blur, not the brightness
    frames2, _, _ = _closeup_frames(n=6, seed=3, jitter=0.0, warp=0.0)
    soft = [(k, cv2.GaussianBlur(f, (0, 0), 2.0)) for k, f in frames2]
    a = stack.extract_surface(frames2, 6, tmp_path / "a")
    b = stack.extract_surface(soft, 6, tmp_path / "b")
    assert (a.quality > 2 * b.quality).all()


def test_frame_kind_and_saving_a_closeup(tmp_path):
    assert imgutil.frame_kind(_disc(S / 2, S / 2)) == "disc"
    frames, _, _ = _closeup_frames(n=5)
    lum = frames[0][1].astype(np.float32) / 60000
    assert imgutil.frame_kind(lum) == "surface"
    term = lum.copy()
    term[:, : CS // 3] *= 0.02                             # a terminator's shadow across it
    assert imgutil.frame_kind(term) == "surface"
    yy, xx = np.mgrid[0:CS, 0:CS].astype(np.float32)
    arc = np.where(np.hypot(xx - CS * 1.4, yy - CS / 2) < CS, lum, 0.0).astype(np.float32)   # the limb's arc
    assert imgutil.frame_kind(arc) == "surface"
    fs = stack.extract_surface(frames, 5, tmp_path)
    stack.save_frameset(fs, tmp_path)
    back = stack.load_frameset(tmp_path)
    assert back.surface and np.array_equal(np.asarray(back.crops), np.asarray(fs.crops))
    try:
        stack.Pool([back, _frameset()])
    except ValueError:
        pass
    else:
        raise AssertionError("a close-up pooled with a disc")


def _saved(f, d):
    d.mkdir()
    mm = np.memmap(d / "crops.u16", dtype=np.uint16, mode="w+", shape=f.crops.shape)
    mm[:] = f.crops
    mm.flush()
    f.crops = mm
    stack.save_frameset(f, d)
    return stack.load_frameset(d)


def test_how_many_processes_measure_the_frames(monkeypatch):
    from astrocore import resources
    free = [64e9]
    monkeypatch.setattr(resources, "available_ram", lambda: free[0])
    monkeypatch.setattr(resources, "total_ram", lambda: 64e9)
    monkeypatch.setattr(stack.os, "cpu_count", lambda: 6)
    assert stack.measure_workers(3, 50) == 3 and stack.measure_workers("2", 5000) == 2
    assert stack.measure_workers(0, 5000) == 1
    assert stack.measure_workers("auto", stack.MEASURE_MIN_FRAMES - 1) == 1      # a short capture: here
    assert stack.measure_workers("auto", 5000) == 5                                # one thread is left
    monkeypatch.setattr(stack.os, "cpu_count", lambda: 32)
    assert stack.measure_workers(None, 5000) == 28
    assert stack.measure_workers(None, 300) == 12                                 # no more than there are chunks
    free[0] = 10e9                                                                # 7 GB of it may be used
    assert stack.measure_workers(None, 5000, side=2200) == int(7e9 // stack.measure_bytes(2200)) < 28
    monkeypatch.setattr(stack, "MEASURE_SHARE", 3)                                 # one of several captures
    assert stack.measure_workers("auto", 5000) == 3 and stack.measure_workers(6, 5000) == 6


def _darker(fs, k, seed=5):
    """The same frames at 1/k of the exposure on a camera whose read noise dominates: the disc k times
    fainter, the noise the same."""
    rng = np.random.default_rng(seed)
    clean = np.stack([cv2.GaussianBlur(c.astype(np.float32), (0, 0), 1.0) for c in fs.crops]) / k
    fs.crops = np.clip(clean + rng.normal(0, 600, clean.shape), 0, 65535).astype(np.uint16)
    fs.level = fs.level / k
    return fs


@pytest.mark.parametrize("local", [False, True])
def test_captures_of_different_exposures_are_pooled(local, monkeypatch):
    """One capture at half the other's exposure (#982): its frames are used, at the other's brightness, and
    weigh less by their noise; the stack is no noisier than the better capture's alone."""
    monkeypatch.setattr(stack, "LOCAL_ALIGN_MIN_PX", 20)                   # alignment points on this small disc too
    bright, dark = _frameset(n=60, seed=2), _darker(_frameset(n=60, seed=3), 2.0)
    pool = stack.Pool([bright, dark])
    assert pool.scale == pytest.approx([1.0, 2.0]) and pool.weight[0] == 1.0
    assert 0.15 < pool.weight[1] < 0.35, pool.weight                       # 1/4: twice the noise
    a, b = stack.prepare(pool, 3), stack.prepare(pool, 63)
    assert np.percentile(b, 99) == pytest.approx(np.percentile(a, 99), rel=0.1)
    s = {**SETTINGS, "local_align": local, "keep_fraction": 0.5}
    res, info = stack.stack(pool, s, log=lambda *a: None)
    used = np.bincount(pool.member_of[res["used"]], minlength=2)
    assert used.min() >= 10 and info["abnormal_frames_rejected"] <= 3, (used, info)
    alone, _ = stack.stack(_frameset(n=60, seed=2), s, log=lambda *a: None)
    core = np.s_[S // 2 - 10:S // 2 + 10, S // 2 - 10:S // 2 + 10]
    assert res["noise"][core].std() < 1.15 * alone["noise"][core].std()


def test_a_capture_too_noisy_to_add_is_left_out(monkeypatch):
    """#1054: a capture at an eighth of the exposure (weight about 1/64) would add under a twentieth of the pool's
    weight: it is left out, and the pooled stack is the clean capture's alone, not worse."""
    monkeypatch.setattr(stack, "LOCAL_ALIGN_MIN_PX", 20)
    said = []
    pool = stack.Pool([_frameset(n=60, seed=2), _darker(_frameset(n=60, seed=3), 8.0)])
    assert pool.weight[1] < 0.05, pool.weight
    s = {**SETTINGS, "keep_fraction": 0.5}
    res, info = stack.stack(pool, s, log=said.append)
    alone, _ = stack.stack(_frameset(n=60, seed=2), s, log=lambda *a: None)
    assert info["pool_left_out"] == [1] and any("left out" in x for x in said), (info, said)
    assert np.bincount(pool.member_of[res["used"]], minlength=2)[1] == 0
    assert np.abs(res["image"] - alone["image"]).max() < 1e-4


def test_the_reference_comes_from_the_cleaner_captures():
    """#1054: the frames every frame is aligned to come from captures with at least half the best weight."""
    pool = stack.Pool([_frameset(n=40, seed=2), _darker(_frameset(n=40, seed=3), 2.0), _frameset(n=40, seed=4)])
    order = np.arange(pool.n)[::-1]                                         # the noisy capture's frames in the middle
    got = stack._reference_order(pool, order)
    assert set(pool.member_of[got]) == {0, 2} and list(got) == [i for i in order if pool.member_of[i] != 1]


def test_equal_captures_weigh_the_same():
    pool = stack.Pool([_frameset(seed=2), _frameset(seed=3)])
    assert pool.scale == pytest.approx([1, 1]) and pool.weight == pytest.approx([1, 1], abs=0.1)


def test_frames_go_to_a_worker_by_their_file(tmp_path):
    import pickle
    a = _saved(_frameset(seed=2), tmp_path / "a")
    b = _saved(_frameset(n=30, seed=3), tmp_path / "b")
    for fs in (a, stack.Pool([a, b])):
        p = stack._portable(fs)
        sent = pickle.dumps(p)
        assert len(sent) < fs.crops[0].nbytes * 4                      # the frames aren't in it
        back = pickle.loads(sent)
        for i in (0, fs.n - 1):
            assert np.array_equal(stack.prepare(back, i), stack.prepare(fs, i))
    assert stack._portable(_frameset()) is None                          # frames in memory: not sent


def test_measuring_in_worker_processes_changes_nothing(tmp_path, monkeypatch):
    started = []
    from astrocore import workers
    real = workers.pool
    monkeypatch.setattr(workers, "pool", lambda **k: started.append(k["max_workers"]) or real(**k))
    pool = stack.Pool([_saved(_frameset(seed=2), tmp_path / "a"), _saved(_frameset(n=30, seed=3), tmp_path / "b")])
    one, i1 = stack.stack(pool, {**SETTINGS, "measure_workers": 1}, log=lambda *a: None)
    two, i2 = stack.stack(pool, {**SETTINGS, "measure_workers": 2}, log=lambda *a: None)
    assert np.array_equal(one["image"], two["image"]) and np.array_equal(one["used"], two["used"])
    assert i1["frames_contributing"] == i2["frames_contributing"] and started == [2]


def test_a_colour_disc_measured_split_in_worker_processes(tmp_path, monkeypatch):
    from astrocore import workers
    from astrocore.lucky import sources, synthetic
    truth = synthetic.sun(200, 240, 110, 100, 70, seed=1)
    frames, _b, _s = synthetic.capture(truth, 40, seed=2, drift_px=(0.6, -0.3), bayer="RGGB")
    sources.write_ser(tmp_path / "sun.ser", frames, bayer="RGGB")
    fs, st = stack.extract_disc(sources.open_source(tmp_path / "sun.ser"), tmp_path / "work")
    assert st["status"] == "ok"
    started = []
    real = workers.pool
    monkeypatch.setattr(workers, "pool", lambda **k: started.append(k["max_workers"]) or real(**k))
    sc = {**SETTINGS, "split_alignment": True, "local_align": True}
    one, _ = stack.stack(fs, {**sc, "measure_workers": 1}, log=lambda *a: None)
    two, info = stack.stack(fs, {**sc, "measure_workers": 2}, log=lambda *a: None)
    assert info["split_alignment"] and started == [2] and np.array_equal(one["image"], two["image"]), info


def test_a_bad_number_of_measuring_processes_is_named():
    import pytest
    from astrocore.lucky import discconfig
    for ok in ("auto", None, 1, 4, "3"):
        discconfig.measure_workers(ok)
    for bad in (0, -2, 1.5, "many", True):
        with pytest.raises(ValueError, match="measure_workers"):
            discconfig.measure_workers(bad)


def _points_on_a_disc(size, diameter, ap):
    """Alignment points as stack._ap_grid lays them out over a disc with detail everywhere."""
    half, c = ap // 2, (size - 1) / 2
    grid = range(half, size - half + 1, half)
    return [(x, y) for y in grid for x in grid if np.hypot(x - c, y - c) < 0.48 * diameter - half / 2]


def test_the_points_weights_add_up_as_full_size_maps_would():
    size, ap = 300, 42
    pts = _points_on_a_disc(size, 220, ap)
    del pts[7], pts[30]                                       # gaps, as where a disc has no detail
    values = np.random.default_rng(977).normal(0, 2, len(pts)).astype(np.float32)
    yy, xx = np.mgrid[0:size, 0:size + 20].astype(np.float64)
    want = sum(v * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * (ap / 2) ** 2))
               for v, (x, y) in zip(values, pts, strict=True))
    got = stack._PointMaps((size, size + 20), pts, ap / 2).spread(values)
    assert got.dtype == np.float32 and got.shape == want.shape
    assert np.abs(got - want).max() < 1e-6 * np.abs(want).max()


def test_a_large_disc_needs_no_map_for_each_point():
    import tracemalloc
    size = 2184                                               # a disc 1,900 px across and its margin
    pts = _points_on_a_disc(size, 1900, 96)
    assert len(pts) > 1000
    tracemalloc.start()
    out = stack._PointMaps((size, size), pts, 48.0).spread(np.ones(len(pts)))
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert out[size // 2, size // 2] > 1 and peak < 25 * size * size, peak / size ** 2      # a map each: 4,400 bytes
