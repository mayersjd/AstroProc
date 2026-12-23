"""Peak memory of the steps that hold whole frames (#328): the previews and finding hot pixels without a dark.
Numbers are bytes per pixel on top of the input, measured with tracemalloc (numpy reports its arrays to it)."""
import tempfile
import tracemalloc
from pathlib import Path

import numpy as np

from astrocore import calibrate as C
from astrocore import render

RS = {"gradient_degree": 2, "stf_target": 0.25, "stf_shadows_mad": 2.8, "colour_saturation": 1.2,
      "hdr_strength": 1.0}


def _sky(h, w, seed=0):
    rng = np.random.default_rng(seed)
    rgb = (0.01 + 0.002 * (np.arange(w) / w)[None, :, None] + rng.normal(0, 0.001, (h, w, 3))).astype(np.float32)
    for _ in range(300):
        y, x = rng.integers(10, h - 10), rng.integers(10, w - 10)
        rgb[y - 2:y + 3, x - 2:x + 3] += rng.uniform(0.05, 0.5)
    return rgb


def _peak(fn):
    tracemalloc.start()
    try:
        out = fn()
        return out, tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def test_previews_peak():
    """The previews held about 80 bytes a pixel on top of the stack (112 on frames under 2400 px wide, where
    the background is evaluated at full size); now about 54."""
    for h, w in ((1200, 2000), (900, 3000)):
        rgb = _sky(h, w)
        with tempfile.TemporaryDirectory() as td:
            out, peak = _peak(lambda rgb=rgb, h=h, w=w, td=td: render.previews(rgb, np.ones((h, w), bool), RS,
                                                                               Path(td), "x"))
            assert len(out["images"]) == 3
        print(f"previews {w} px wide: {peak / (h * w):.0f} bytes a pixel")
        assert peak / (h * w) < 60, peak / (h * w)


def test_stretches_match_their_formulas():
    """The in-place stretches give exactly what the plain formulas give."""
    rgb = _sky(200, 300, seed=3)
    valid = np.ones(rgb.shape[:2], bool)
    lum = rgb.mean(axis=2)
    med, mad, v = render._stats(lum, valid)
    c0 = med - 2.8 * mad
    white = float(np.percentile(v, 99.995))
    x = np.clip((rgb - c0) / max(white - c0, 1e-12), 0, 1)
    x0 = (med - c0) / max(white - c0, 1e-12)
    m = float(np.clip(x0 * (0.25 - 1) / (2 * 0.25 * x0 - 0.25 - x0), 1e-6, 0.999))
    np.testing.assert_array_equal(render.stretch_stf(rgb, valid, 0.25, 2.8), render.mtf(m, x).astype(np.float32))
    s = render.saturate(rgb.copy(), 1.3)
    ref = np.clip(rgb.mean(axis=2, keepdims=True) + 1.3 * (rgb - rgb.mean(axis=2, keepdims=True)), 0, 1)
    np.testing.assert_array_equal(s, ref)
    a = rgb.copy()
    assert render.saturate(a, 1.3, inplace=True) is a


def test_hot_from_lights_peak(monkeypatch):
    """15 lights were held twice (the list and its stack); now once, with the median taken in bands."""
    h, w, n = 400, 600, 15
    hot = [(101, 203), (250, 451)]

    def fake_read(path):
        i = int(Path(path).stem)
        rng = np.random.default_rng(i)
        m = rng.normal(100.0, 3.0, (h, w)).astype(np.float32)
        sy, sx = rng.integers(20, h - 20), rng.integers(20, w - 20)
        m[sy, sx] += 500                                     # a star, somewhere else in each frame
        for y, x in hot:
            m[y, x] += 400
        return m, {}

    monkeypatch.setattr(C._frames, "read_mosaic", fake_read)
    paths = [f"{i}.raw" for i in range(n)]
    found, peak = _peak(lambda: C.hot_from_lights(paths, lambda m, meta: m, [[0, 1], [3, 2]], 5.0, n=n))
    frame = h * w * 4
    print(f"hot_from_lights: {peak / frame:.1f} frames held at once for {n} lights")
    assert all(found[y, x] for y, x in hot)
    assert found.sum() <= 4, found.sum()
    assert peak / frame < n + 5, peak / frame


def test_hot_from_lights_spills_large_stacks(monkeypatch):
    """When the lights' stack is large next to the free memory it goes to a temporary file: the same hot
    pixels, about four frames held in memory (not nineteen), and the file is gone afterwards."""
    h, w, n = 300, 400, 12

    def fake_read(path):
        rng = np.random.default_rng(int(Path(path).stem))
        m = rng.normal(100.0, 3.0, (h, w)).astype(np.float32)
        m[77, 150] += 400
        m[rng.integers(20, h - 20), rng.integers(20, w - 20)] += 500
        return m, {}

    monkeypatch.setattr(C._frames, "read_mosaic", fake_read)
    paths = [f"{i}.raw" for i in range(n)]
    args = (paths, lambda m, meta: m, [[0, 1], [3, 2]], 5.0)
    in_memory = C.hot_from_lights(*args, n=n)
    made = []
    real = C._frames_buffer

    def spill_always(shape, dtype, avail=None):
        buf, spill = real(shape, dtype, avail=1.0)
        made.append(spill.name)
        return buf, spill

    monkeypatch.setattr(C, "_frames_buffer", spill_always)
    spilled, peak = _peak(lambda: C.hot_from_lights(*args, n=n))
    np.testing.assert_array_equal(spilled, in_memory)
    assert in_memory[77, 150]
    assert made and not Path(made[0]).exists()
    print(f"hot_from_lights spilled: {peak / (h * w * 4):.1f} frames held in memory")
    assert peak / (h * w * 4) < 5, peak / (h * w * 4)


def test_frames_buffer_choice():
    """In memory while the stack is up to a quarter of the free memory, or when that is unknown."""
    buf, spill = C._frames_buffer((4, 10, 10), np.float32, avail=1e6)
    assert spill is None and not isinstance(buf, np.memmap)
    buf, spill = C._frames_buffer((4, 10, 10), np.float32, avail=100.0)
    assert spill is not None and isinstance(buf, np.memmap)
    C._drop_buffer(buf, spill)


def test_finish_steps_peak():
    """The finish's own steps (shared by deepskyproc and cometproc) on a large frame: the noise reduction held
    about 200 bytes a pixel, the sky model 108 (216 at degree 4) and the stretch 105; now under 90, 40 (70)
    and 70. The clean sky held about 88; now under 60."""
    from astrocore import finish as F
    h, w = 1200, 2000
    rgb, valid, n = _sky(h, w), np.ones((h, w), bool), h * w
    before = rgb.mean(axis=2).astype(np.float32)
    fs = {"shadows_mad": 2.8, "sky_level": 0.12, "saturation": 1.3, "hdr_scale": 0.01, "hdr_strength": 0.6}
    for what, fn, limit in (("denoise", lambda: F.denoise_builtin(rgb, valid, 1.0, 1.5), 90),
                            ("sky model", lambda: F.background_builtin(rgb, valid, 2, 32), 40),
                            ("sky model, degree 4", lambda: F.background_builtin(rgb, valid, 4, 32), 70),
                            ("stretch", lambda: F.stretch_natural(rgb, valid, 0.001, fs), 70),
                            ("hdr", lambda: F.hdr_compress(rgb, valid, 0.001, fs), 45),
                            # the clean sky for the pictures held about 88 bytes a pixel; now about 52 (#328)
                            ("clean sky", lambda: F.clean_background(rgb, valid, 0.001, {}), 60),
                            ("clean sky, stars told from noise",
                             lambda: F.clean_background(rgb, valid, 0.001, {}, before), 60)):
        _, peak = _peak(fn)
        assert peak / n < limit, (what, peak / n)


def test_sky_model_in_bands_is_the_whole_frame_fit():
    """The sky model, made a band of rows at a time, is the polynomial over the whole frame, to the bit."""
    from astrocore import finish as F
    rng = np.random.default_rng(3)
    for h, w, degree in ((F.MODEL_ROWS * 2 + 37, 301, 2), (130, 90, 4), (F.MODEL_ROWS, 64, 1)):
        cks = [rng.normal(size=(degree + 1) * (degree + 2) // 2) for _ in range(3)]
        yy, xx = np.mgrid[0:h, 0:w]
        full = F._poly(yy.astype(np.float32), xx.astype(np.float32), h, w, degree)
        want = np.stack([(full @ ck).astype(np.float32) for ck in cks], axis=-1)
        got = np.empty((h, w, 3), np.float32)
        F._fill_model(got, cks, degree)
        assert got.tobytes() == want.tobytes()


def _colour_stretch_as_written(rgb, lum_new, lum_old, saturation, keep_colour=None):
    """colour_stretch as its formulas read, each step a new array (as it was before #328)."""
    ratio = rgb / np.maximum(lum_old, 1e-12)[..., None]
    t = np.clip((lum_new - 0.6) / 0.4, 0, 1)[..., None] ** 2
    if keep_colour is not None:
        t = t * (1 - keep_colour[..., None])
    ratio = ratio * (1 - t) + t
    if isinstance(saturation, np.ndarray) and saturation.ndim == 2:
        saturation = saturation[..., None]
    out = lum_new[..., None] * ratio
    mean = out.mean(axis=2, keepdims=True)
    out = mean + saturation * (out - mean)
    mx = out.max(axis=2, keepdims=True)
    out = np.where(mx > 1, out / np.maximum(mx, 1e-12), out)
    return np.clip(out, 0, 1).astype(np.float32)


def test_colour_stretch_in_place_matches_its_formulas():
    """Working in one frame's memory changes no number, whatever mix of 32- and 64-bit inputs it gets."""
    from astrocore import finish as F
    rng = np.random.default_rng(5)
    h, w = 60, 80
    for dt_rgb, dt_new, dt_old in ((np.float32,) * 3, (np.float32, np.float64, np.float32),
                                   (np.float64, np.float32, np.float32), (np.float32, np.float32, np.float64)):
        rgb = rng.uniform(0, 0.4, (h, w, 3)).astype(dt_rgb)
        lum_new = rng.uniform(0, 1.3, (h, w)).astype(dt_new)
        lum_old = rgb.mean(axis=2).astype(dt_old)
        for sat in (1.0, 1.3, np.float64(1.2), rng.uniform(0, 2, (h, w)).astype(np.float32)):
            for keep in (None, rng.uniform(0, 1, (h, w)).astype(np.float32)):
                got = F.colour_stretch(rgb, lum_new, lum_old, sat, keep_colour=keep)
                want = _colour_stretch_as_written(rgb, lum_new, lum_old, sat, keep_colour=keep)
                assert got.dtype == want.dtype and got.tobytes() == want.tobytes()
