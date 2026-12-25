"""Unit tests of the finishing (post.py): the fitted sharpening filter, its noise limit, the limb,
colour alignment, odd inputs. `python -m pytest tests` (or `python tests/test_post.py` without pytest)."""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planetproc import config, post  # noqa: E402
from astrocore.lucky.imgutil import to_lum  # noqa: E402

N, R, BLUR = 256, 60.0, 3.0


def _planet(belts=True, rings=False, shift_r=(0.0, 0.0), shift_b=(0.0, 0.0), noise=0.004, seed=1):
    """A blurred, limb-darkened Jupiter-like disc (BGR float), with its half-stack noise image."""
    yy, xx = np.mgrid[0:N, 0:N].astype(np.float32)
    cx = cy = N / 2

    def disc(dx=0.0, dy=0.0):
        r = np.hypot(xx - cx - dx, (yy - cy - dy) * 1.07) / R          # a little oblate
        mu = np.sqrt(np.clip(1 - r * r, 0, 1))
        d = (r < 1) * (0.45 + 0.55 * mu)                                  # limb darkening
        if belts:
            d = d * (1 - 0.18 * (np.cos((yy - cy - dy) / R * 9.0) > 0.4))  # dark belts
        if rings:
            q = np.hypot((xx - cx - dx) / 1.0, (yy - cy - dy) / 0.32)
            ring = ((q > R * 1.35) & (q < R * 1.85)).astype(np.float32) * 0.8
            d = np.maximum(d, ring * ((yy - cy - dy) > 0) + ring * (r >= 1.0) * ((yy - cy - dy) <= 0))
        return cv2.GaussianBlur(d.astype(np.float32), (0, 0), BLUR)
    g = disc()
    img = np.dstack([disc(*shift_b) * 0.80, g, disc(*shift_r) * 0.95])
    rng = np.random.default_rng(seed)
    img = img + rng.normal(0, noise, img.shape).astype(np.float32)
    nimg = rng.normal(0, noise, img.shape).astype(np.float32)
    return np.clip(img, 0, None).astype(np.float32), nimg


def _cfg(**post_over):
    return config.load_config(None, {"post": post_over} if post_over else None)


def _run(img, nimg=None, planet="Jupiter", **over):
    cfg = _cfg(**over)
    out, rep = post.process(img.copy(), None if nimg is None else nimg.copy(),
                            config.planet_profile(cfg, planet), cfg, 1.0, lambda *a: None)
    return out, rep


def _radial(lum):
    m = lum > 0.5 * np.percentile(lum, 99.5)
    ys, xs = np.nonzero(m)
    cy, cx = (ys.min() + ys.max()) / 2, (xs.min() + xs.max()) / 2
    yy, xx = np.mgrid[0:lum.shape[0], 0:lum.shape[1]]
    r = np.hypot(xx - cx, (yy - cy) * 1.07)
    ri = np.round(r).astype(int)
    prof = np.bincount(ri.ravel(), lum.ravel()) / np.maximum(np.bincount(ri.ravel()), 1)
    edge = (np.hypot(0, (ys.max() - ys.min()) / 2 * 1.07) + (xs.max() - xs.min()) / 2) / 2
    return prof, edge


def test_settings_choices_help_and_old_values():
    st = {s["key"]: s for s in config.describe_settings()}
    assert st["post.sharpen"]["choices"] == ["auto", "none"]
    assert st["post.white_balance"]["choices"] == ["planet", "reference", "gray", "none"]
    assert st["post.sharpen_strength"].get("help")
    assert "post.look" not in st
    for old in ("both", "wavelet", "deconv"):                 # older settings files
        assert config.load_config(None, {"post": {"sharpen": old}})["post"]["sharpen"] == "auto"
    try:
        config.load_config(None, {"post": {"white_balance": "vivid"}})
    except ValueError as e:
        assert "post.white_balance" in str(e)
    else:
        raise AssertionError("white_balance=vivid is refused")


def test_transfer_is_the_fitted_shape():
    sig = 5.0
    t = post.sharpen_transfer(sig, post.FIT["strength"], post.FIT["cut"])
    f = np.linspace(0, 0.5, 501)
    g = t(f)
    assert abs(g[0] - 1.0) < 1e-6                              # brightness and large scales unchanged
    peak = f[int(np.argmax(g))]
    assert 8.0 < g.max() < 14.0, g.max()                       # about ten times...
    assert 1.1 * sig < 1.0 / peak < 1.6 * sig, 1.0 / peak      # ...at periods of ~1.3 sigma
    assert t(np.array([0.45]))[0] < 0.1                        # nothing finer than the blur let through
    w = np.zeros(len(post._F_CENTERS))
    assert post.sharpen_transfer(sig, 1.4, 0.75, w)(f).max() <= 1.0 + 1e-6   # no signal: no boost


def test_radial_filter_identity_and_blur():
    img, _ = _planet()
    lum = to_lum(img)
    same = post.radial_filter(lum, lambda f: np.ones_like(f))
    assert np.abs(same - lum).max() < 1e-4
    low = post.radial_filter(lum, lambda f: np.exp(-(f / 0.05) ** 2))
    assert low.std() < lum.std()


def test_no_halo_outside_the_limb():
    """Plain limb-darkened disc: outside the limb the brightness only falls and never goes below
    black, and the rim inside the limb stays modest."""
    img, nimg = _planet(belts=False)
    out, rep = _run(img, nimg)
    prof, edge = _radial(to_lum(out))
    sky = prof[int(edge + 1):int(edge + 8 * BLUR)]
    assert np.max(np.diff(sky)) < 0.01 * prof.max(), np.round(sky, 3)
    assert sky.min() >= -1e-6
    inside = prof[int(edge * 0.5):int(edge)]
    assert inside.max() < 1.25 * prof[int(edge * 0.5)], np.round(inside, 3)


def _rim(out):
    """How much brighter (share) the band just inside the limb (2 blur sigmas) comes out than the
    disc just inside that: above 0, a bright rim."""
    lum = to_lum(out)
    m = post.disc_mask(lum, rel=0.12, dilate=0)
    ys, xs = np.nonzero(m)
    cy, cx = ys.mean(), xs.mean()
    yy, xx = np.mgrid[0:lum.shape[0], 0:lum.shape[1]]
    d = np.hypot(xx - cx, yy - cy) - np.sqrt(m.sum() / np.pi)
    band = max(lum[(d >= a) & (d < a + 0.5)].mean() for a in np.arange(-2 * BLUR, 0, 0.5))
    inner = max(lum[(d >= a) & (d < a + 0.5)].mean() for a in np.arange(-4.7 * BLUR, -2 * BLUR, 0.5))
    return band / inner - 1


def test_no_bright_rim_inside_the_limb():
    """Sharpening the limb's step rings; its first lobe, just inside the limb, is held to the stack's
    brightest nearby value (#313)."""
    img, nimg = _planet(belts=False)
    cfg = _cfg(sharpen_strength=3.0)                       # (hard: at the usual strength there is hardly a rim)
    out, rep = post.process(img.copy(), nimg.copy(), config.planet_profile(cfg, "Jupiter"), cfg, 1.0,
                            lambda *a: None, planet="Jupiter")
    assert rep["sharpen"]["peak_gain"] > 5
    assert _rim(out) < 0.0, _rim(out)
    keep = post._hold_rim
    post._hold_rim = lambda new, old, sd, sig: new          # without the hold: a bright rim
    try:
        out, _ = post.process(img.copy(), nimg.copy(), config.planet_profile(cfg, "Jupiter"), cfg, 1.0,
                              lambda *a: None, planet="Jupiter")
    finally:
        post._hold_rim = keep
    assert _rim(out) > 0.0, _rim(out)


def test_detail_increases():
    img, nimg = _planet()
    crop = slice(N // 2 - 30, N // 2 + 30)
    col = to_lum(img)[crop, crop].mean(axis=1)
    c0 = float(col.std() / col.mean())
    out, rep = _run(img, nimg)
    h, w = out.shape[:2]
    sub = to_lum(out)[h // 2 - 30:h // 2 + 30, w // 2 - 30:w // 2 + 30].mean(axis=1)
    assert float(sub.std() / sub.mean()) > 1.5 * c0
    assert rep["sharpen"]["peak_gain"] > 3
    soft, rep2 = _run(img, nimg, sharpen_strength=0.3)
    assert rep2["sharpen"]["peak_gain"] < rep["sharpen"]["peak_gain"]
    none, rep3 = _run(img, nimg, sharpen="none")
    assert "sharpen" not in rep3


def test_noisy_stack_is_sharpened_less():
    clean, n1 = _planet(noise=0.002)
    noisy, n2 = _planet(noise=0.03)
    _, r1 = _run(clean, n1)
    out, r2 = _run(noisy, n2)
    assert r2["sharpen"]["peak_gain"] < 0.7 * r1["sharpen"]["peak_gain"], (r1["sharpen"], r2["sharpen"])
    _, r3 = _run(noisy, n2, denoise=2.0)
    assert r3["sharpen"]["peak_gain"] <= r2["sharpen"]["peak_gain"]
    lum = to_lum(out)
    h, w = lum.shape
    c = lum[h // 2 - 15:h // 2 + 15, w // 2 - 15:w // 2 + 15]
    fine = c - cv2.GaussianBlur(c, (0, 0), 1.0)
    assert fine.std() / c.mean() < 0.02, fine.std() / c.mean()   # the noise does not come out as grain


def test_grain_is_held_to_the_references():
    """Noise the half-stack noise image does not show (shared by both halves) is still kept from
    coming out as grain: the finished picture's `grain` and `fine` stay at the reference's limits."""
    img, _ = _planet(noise=0.0)
    rng = np.random.default_rng(5)
    shared = cv2.GaussianBlur(rng.normal(0, 0.05, img.shape).astype(np.float32), (0, 0), 1.2)
    img = np.clip(img + shared * (img > 0.1), 0, None)
    quiet = rng.normal(0, 0.0005, img.shape).astype(np.float32)        # what the halves' difference shows
    cfg = _cfg()

    def run(x, n):                                                       # as the pipeline calls it
        return post.process(x.copy(), n.copy(), config.planet_profile(cfg, "Jupiter"), cfg, 1.0,
                            lambda *a: None, planet="Jupiter")
    out, rep = run(img, quiet)
    g = rep["grain"]
    assert g["grain"]["measured"] > g["grain"]["limit"], g
    assert g["grain"]["reached"] <= 1.05 * g["grain"]["limit"], g
    assert g["fine"]["reached"] <= 1.05 * g["fine"]["limit"], g
    assert g["noise_limit_factor"] > 1.0
    orig = post.GRAIN_ALLOW, post.FINE_ALLOW
    post.GRAIN_ALLOW = post.FINE_ALLOW = 1e6
    try:
        raw, rep0 = run(img, quiet)
    finally:
        post.GRAIN_ALLOW, post.FINE_ALLOW = orig
    assert rep["sharpen"]["peak_gain"] < rep0["sharpen"]["peak_gain"]

    def speckle(x):
        lum = to_lum(x)
        h, w = lum.shape
        c = lum[h // 2 - 20:h // 2 + 20, w // 2 - 20:w // 2 + 20]
        return float((c - cv2.GaussianBlur(c, (0, 0), 2.0)).std() / c.mean())
    assert speckle(out) < 0.7 * speckle(raw), (speckle(out), speckle(raw))
    clean, nimg = _planet(noise=0.001)                                   # a clean stack is left alone
    _, rep2 = run(clean, nimg)
    assert "noise_limit_factor" not in rep2.get("grain", {}), rep2.get("grain")


def test_the_blur_is_read_right_on_a_planet_that_fades_to_its_limb():
    """Discs with Jupiter's limb darkening (mu^0.9) and a known blur (#980): read within 15 % or 0.3 px, where
    the brightness across the limb gives 3.7 to 5.7 px for all of them. A flat disc, a phase, a planet with rings
    and one without a name fall back on that."""
    y, x = np.mgrid[0:380, 0:380].astype(np.float64)
    for d in (74.0, 159.0):
        rr = ((x - 190) / (d / 2)) ** 2 + ((y - 190) / (d / 2 * 0.9351)) ** 2
        sharp = np.where(rr < 1, np.clip(1 - rr, 0, 1) ** 0.45, 0).astype(np.float32)
        for sigma in (1.0, 2.0, 3.0, 5.0, 8.0):
            img = cv2.GaussianBlur(sharp, (0, 0), sigma)
            mask = post.disc_mask(img, rel=0.12, dilate=0)
            got, how = post.disc_blur(img, mask, "Jupiter")
            assert how == "disc" and abs(got - sigma) < max(0.15 * sigma, 0.35), (d, sigma, got)
            assert 3.0 < post.disc_blur(img, mask)[0] < 6.0
        assert post.disc_blur(img, mask, "Saturn")[1] == post.disc_blur(img, mask, "Mars", 45.0)[1] == "limb"
        flat = cv2.GaussianBlur((rr < 1).astype(np.float32), (0, 0), 2.0)
        assert post.disc_blur(flat, post.disc_mask(flat, rel=0.12, dilate=0), "Jupiter")[1] == "limb"


def test_the_blur_of_a_soft_disc_does_not_jump():
    """A disc blurred by more than a tenth of its size hides its limb darkening from the fit, not its blur (#1191):
    whatever the noise makes of the darkening, the blur is read within 10 %. The same disc overexposed, with a
    flat top, still falls back on the brightness across the limb."""
    y, x = np.mgrid[0:300, 0:300].astype(np.float64)
    rr = ((x - 150) / 46.0) ** 2 + ((y - 150) / (46.0 * 0.9351)) ** 2
    sharp = np.where(rr < 1, np.clip(1 - rr, 0, 1) ** 0.05, 0).astype(np.float32)
    img = cv2.GaussianBlur(sharp, (0, 0), 12.0)
    fades = []
    for seed in range(6):
        noisy = img + np.random.default_rng(seed).normal(0, 0.002 * img.max(), img.shape).astype(np.float32)
        got, how = post.disc_blur(noisy, post.disc_mask(noisy, rel=0.12, dilate=0), "Jupiter")
        assert how == "disc" and abs(got / 12.0 - 1) < 0.1, (seed, got, how)
        fades.append(post.gearcheck.fit_disc(noisy, 0.9351)["limb_k"])
    assert min(fades) < post.FLAT_DISC_K, fades                            # it reads as a flat disc's
    clipped = cv2.GaussianBlur(np.minimum(cv2.GaussianBlur(sharp, (0, 0), 4.0), 0.5), (0, 0), 1.0)
    assert post.disc_blur(clipped, post.disc_mask(clipped, rel=0.12, dilate=0), "Jupiter")[1] == "limb"


def test_the_seeing_is_read_right_through_a_stars_wings():
    """Banded planets blurred by a star's real shape, a core with wide wings (#1056): the reported seeing is the
    core's width within 20 %, where the finish's own measure, a plain Gaussian, reads 1.2 to 1.7 times too much. The
    three Gaussians that stand for the shape follow the Moffat profile they are made from."""
    from planetproc import gearcheck
    r = np.linspace(0, 12, 200)
    a2 = 2 * np.log(2) / (2 ** (1 / 2.5) - 1)                      # (as wide at half the peak as sigma = 1)
    mix = sum(share / f ** 2 * np.exp(-0.5 * (r / f) ** 2) for f, share in gearcheck.WINGS)
    assert np.abs(mix / mix[0] - (1 + r ** 2 / a2) ** -2.5).max() < 0.01
    y, x = np.mgrid[0:300, 0:300].astype(np.float64)
    for d in (46.0, 74.0, 159.0):
        u, v = (x - 150) / (d / 2), (y - 150) / (d / 2)
        mu2 = np.clip(1 - u ** 2 - (v / 0.9351) ** 2, 0, 1)
        sharp = (mu2 ** 0.45 * (1 + 0.08 * np.sin(7 * v + 1) + 0.05 * np.sin(13 * v))).astype(np.float32)
        for sigma in (2.0, 3.0, 5.0):
            img = gearcheck.seeing_blur(sharp, sigma, wings=True)
            got, plain = post.seeing_sigma(img, "Jupiter"), gearcheck.fit_disc(img, 0.9351)["blur_sigma_px"]
            assert abs(got / sigma - 1) < 0.2 and 1.2 < plain / sigma < 1.7, (d, sigma, got, plain)
    img, nimg = _planet()
    cfg = _cfg()
    _, rep = post.process(img, nimg, config.planet_profile(cfg, "Jupiter"), cfg, 1.0, lambda *a: None, planet="Jupiter")
    assert rep["psf_from"] == "disc" and 0.5 < rep["seeing_sigma_px"] < rep["psf_sigma_px"], rep
    assert "seeing_sigma_px" not in _run(img, nimg)[1]                       # an unnamed planet: no disc fitted


def test_a_noisy_stack_is_not_sharpened_into_mottling():
    """The stack's own noise, sharpened, stays within NOISE_SHOWN of the belts' contrast (#980): a noisy stack
    is sharpened less at the scales where its noise is, a clean one as before."""
    cfg = _cfg()
    for noise, held in ((0.02, True), (0.001, False)):
        img, nimg = _planet(noise=noise)
        _out, rep = post.process(img, nimg, config.planet_profile(cfg, "Jupiter"), cfg, 1.0, lambda *a: None, planet="Jupiter")
        n = rep["grain"]["noise"]
        assert (n["measured"] > n["limit"]) is held, (noise, rep["grain"])
        assert n.get("reached", n["measured"]) <= 1.05 * n["limit"], (noise, rep["grain"])


def test_real_fine_detail_is_not_limited_as_grain():
    """A clean disc with more fine structure than the reference, none of it finer than the telescope resolves
    (#1190), keeps the boost its noise allows: `fine` over its limit doesn't tighten the noise limit. It does where
    the noise image was estimated from the sky, and a noisy stack with the same structure is still limited."""
    cfg = _cfg()
    yy, xx = np.mgrid[0:N, 0:N].astype(np.float32)
    detail = 1 + 0.05 * np.sin(2 * np.pi * yy / 16.0) * np.sin(2 * np.pi * xx / 21.0)

    def run(noise, **kw):
        img, nimg = _planet(noise=noise)
        return post.process((img * detail[..., None]).astype(np.float32), nimg, config.planet_profile(cfg, "Jupiter"),
                            cfg, 1.0, lambda *a: None, planet="Jupiter", **kw)[1]
    rep = run(0.0005)
    g = rep["grain"]
    assert g["fine"]["measured"] > 1.05 * g["fine"]["limit"] and g["fine"]["held"] is False, g
    assert g["grain"]["measured"] < g["grain"]["limit"] and g["noise"]["measured"] < g["noise"]["limit"], g
    assert "noise_limit_factor" not in g, g
    held = run(0.0005, noise_estimated=True)
    assert held["grain"]["noise_limit_factor"] > 10 and "held" not in held["grain"]["fine"], held["grain"]
    assert sum(held["sharpen"]["signal_weight"]) < sum(rep["sharpen"]["signal_weight"]) - 0.5, (held["sharpen"], rep["sharpen"])
    noisy = run(0.03)["grain"]
    assert noisy["noise_limit_factor"] > 1 and noisy["noise"]["reached"] <= 1.05 * noisy["noise"]["limit"], noisy


def test_no_grain_limit_on_an_overexposed_disc():
    """A flat-topped disc has no fine detail to hold grain off; the grain limit is skipped there, as the
    per-capture fit is, and the report says so."""
    img, _ = _planet(noise=0.0)
    rng = np.random.default_rng(5)
    shared = cv2.GaussianBlur(rng.normal(0, 0.05, img.shape).astype(np.float32), (0, 0), 1.2)
    img = np.clip(img + shared * (img > 0.1), 0, None)
    quiet = rng.normal(0, 0.0005, img.shape).astype(np.float32)
    cfg = _cfg()

    def run(x):
        return post.process(x.copy(), quiet.copy(), config.planet_profile(cfg, "Jupiter"), cfg, 1.0,
                            lambda *a: None, planet="Jupiter")
    _, rep = run(img)
    assert "noise_limit_factor" in rep["grain"], rep["grain"]
    _, rep = run(np.minimum(img, 0.45 * img.max()))                    # clipped, flat-topped
    assert "overexposed" in rep["note"] and rep["grain"] == {"skipped": "overexposed"}, rep.get("grain")


def test_brightness_is_linear_and_set():
    img, nimg = _planet()
    out, rep = _run(img, nimg)
    lum = to_lum(out)
    h, w = lum.shape
    assert abs(float(np.median(lum[h // 2 - 20:h // 2 + 20, w // 2 - 20:w // 2 + 20])) - post.FIT["brightness"]) < 0.12
    assert out.max() <= 1.0 and rep["stretch_gain"] > 0


def test_lossy_and_overexposed_are_sharpened_less():
    img, nimg = _planet()
    cfg = _cfg()
    _, base = post.process(img.copy(), nimg.copy(), config.planet_profile(cfg, "Jupiter"), cfg, 1.0, lambda *a: None)
    _, rep = post.process(img.copy(), nimg.copy(), config.planet_profile(cfg, "Jupiter"), cfg, 1.0,
                          lambda *a: None, lossy=True)
    assert "lossy" in rep["note"] and rep["sharpen"]["strength"] < base["sharpen"]["strength"]
    flat = np.minimum(img, 0.45 * img.max())                    # a clipped, flat-topped disc
    _, rep = _run(flat, nimg)
    assert "overexposed" in rep["note"] and rep["sharpen"]["strength"] < 0.5 * base["sharpen"]["strength"]


def test_overexposed_ring_takes_the_discs_colour():
    """Channels clipped at one level clip at different radii (the red and blue are fainter than the green
    here), leaving a coloured ring; the finish gives that band the disc's own colour and says the disc is
    overexposed."""
    img, nimg = _planet(noise=0.001)
    flat = np.minimum(img, 0.4 * img[..., 1].max())
    cfg = _cfg()

    def run():
        return post.process(flat.copy(), nimg.copy(), config.planet_profile(cfg, "Jupiter"), cfg, 1.0,
                            lambda *a: None, full_frame=True)
    lum = to_lum(flat)
    core = post.disc_mask(lum, rel=0.12, dilate=0) > 0
    band = post._clip_ring(flat, core, core.astype(np.uint8)) is not None
    assert band

    n = sum((flat[..., c] >= 0.97 * flat[..., c][core].max()).astype(int) for c in range(3))
    ring = core & (n > 0) & (n < 3)                                          # clipped in some channels only
    assert ring.sum() > 200

    def ring_colour_error(out, rep):
        y = np.maximum(to_lum(out), 1e-6)
        want = np.array(rep["wb_target"][::-1], np.float32)
        want = want / to_lum(want[None, None, :])[0, 0]
        return float(np.median(np.abs(out[ring] / y[ring][:, None] - want).max(axis=-1)))
    out, rep = run()
    assert rep["overexposed"] > 0.15 and rep["clip_ring"]["share_of_disc"] > 0, rep
    orig = post._clip_ring
    post._clip_ring = lambda *a: None
    try:
        raw, rep0 = run()
    finally:
        post._clip_ring = orig
    assert "clip_ring" not in rep0
    assert ring_colour_error(out, rep) < 0.5 * ring_colour_error(raw, rep0), \
        (ring_colour_error(out, rep), ring_colour_error(raw, rep0))


def test_an_overexposed_mars_keeps_one_colour():
    """An orange disc exposed until the red clips over most of it, the green further in and the blue in the
    middle (#984), in frames the seeing brightens and dims: no cyan middle and no green ring, one hue
    from the middle to the edge of the clipped part."""
    yy, xx = np.mgrid[0:N, 0:N].astype(np.float32)
    mu = np.sqrt(np.clip(1 - np.hypot(xx - N / 2, yy - N / 2) ** 2 / R ** 2, 0, 1))
    disc = cv2.GaussianBlur(mu, (0, 0), 20.0)
    mars = np.dstack([disc * k for k in (0.85, 1.19, 1.95)])
    img = np.mean([np.minimum(mars * g, 0.8) for g in np.linspace(0.85, 1.15, 13)], axis=0).astype(np.float32)
    middle = img[N // 2, N // 2]
    assert middle.min() > 0.9 * middle.max(), middle                        # hardly any colour left there
    cfg = _cfg()
    out, rep = post.process(img, None, config.planet_profile(cfg, "Mars"), cfg, 1.0, lambda *a: None,
                            full_frame=True, planet="Mars")
    red = [out[N // 2, N // 2 + d, 2] / out[N // 2, N // 2 + d, 1] for d in range(0, 46, 3)]
    assert rep["overexposed"] > 0.15 and min(red) > 1.2 and max(red) / min(red) < 1.12, np.round(red, 2)


def test_overexposed_is_said_plainly_once():
    from planetproc import pipeline
    res = {"warnings": []}
    pipeline._overexposed_warning(res, {"overexposed": 0.42})
    assert res["warnings"] == ["overexposed: 42% of the disc is at its brightest value; "
                               "detail there cannot be recovered"]
    res = {"warnings": ["overexposed: 30% of the disc is clipped; detail there cannot be recovered"]}
    pipeline._overexposed_warning(res, {"overexposed": 0.42})        # the frames already said so
    assert len(res["warnings"]) == 1
    res = {}
    pipeline._overexposed_warning(res, {})
    assert res["warnings"] == []


def test_rgb_alignment_finds_dispersion():
    img, nimg = _planet(shift_r=(0.0, 1.5), shift_b=(0.0, -1.2))
    _, rep = _run(img, nimg)
    sh = rep["rgb_shift_native_px"]
    assert abs(sh["R"][1] - 1.5) < 0.3 and abs(sh["B"][1] + 1.2) < 0.3, sh


def test_rgb_shift_falls_back_to_the_outline():
    """When the correlation disagrees with the discs' outlines (it can, on a small disc in a big
    smooth frame) the outlines are used."""
    img, _ = _planet(shift_r=(0.0, 0.8))
    mask = post.disc_mask(to_lum(img), rel=0.12, dilate=0)
    from astrocore.lucky import align as core_align       # rgb_shift's own Registrar
    orig = core_align.Registrar

    class Wrong:
        def __init__(self, ref):
            pass

        def shift(self, ch):
            return 0.0, -3.3, 50.0
    core_align.Registrar = Wrong
    try:
        dx, dy, how = post.rgb_shift(img[..., 1], img[..., 2], mask)
    finally:
        core_align.Registrar = orig
    assert how == "outline" and abs(dy - 0.8) < 0.2, (dx, dy, how)


def test_saturn_gap_stays_dark():
    img, nimg = _planet(belts=False, rings=True)
    out, _ = _run(img, nimg, planet="Saturn")
    assert np.isfinite(out).all() and out.max() <= 1.0


def test_mono_tiny_and_empty_images():
    img, nimg = _planet()
    out, _ = _run(to_lum(img), to_lum(nimg))
    assert out.ndim == 2 and np.isfinite(out).all()
    tiny = cv2.resize(img, (32, 32), interpolation=cv2.INTER_AREA)
    out, _ = _run(tiny, None)
    assert np.isfinite(out).all()
    out, _ = _run(np.zeros((64, 64, 3), np.float32) + 0.01, None)
    assert np.isfinite(out).all()


def test_no_noise_image_uses_the_stacks_own_floor():
    img, _ = _planet()
    out, rep = _run(img, None)
    assert rep.get("noise_from") == "stack" and np.isfinite(out).all()



def test_the_reference_style_gives_the_planets_true_colour():
    from planetproc import faithful
    img, nimg = _planet()
    for wb, want_from in (("planet", "true colour"), ("reference", None)):
        cfg = _cfg(white_balance=wb)
        out, rep = post.process(img.copy(), nimg.copy(), config.planet_profile(cfg, "Jupiter"), cfg, 1.0,
                                lambda *a: None, planet="Jupiter")
        if want_from:
            assert rep["wb_from"] == want_from and rep["wb_target"] == faithful.true_colour("Jupiter"), rep
            core = to_lum(out) > 0.5 * np.percentile(to_lum(out), 99)
            r, g, b = (float(np.median(out[..., c][core])) for c in (2, 1, 0))
            want = faithful.true_colour("Jupiter")
            assert abs(r / g - want[0]) < 0.06 and abs(b / g - want[2]) < 0.06, (r / g, b / g, want)
        else:
            assert rep["wb_from"] in ("reference", "planet profile"), rep
            assert rep["wb_target"] != faithful.true_colour("Jupiter")
    # a planet with no published colour keeps its profile's
    cfg = _cfg()
    _, rep = post.process(img.copy(), nimg.copy(), config.planet_profile(cfg, "Unknown"), cfg, 1.0,
                          lambda *a: None, planet="Pluto")
    assert rep.get("wb_from") in (None, "planet profile")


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


def test_every_setting_has_help():
    """The Settings tab's About column comes from each setting's help: none may be blank (#120)."""
    missing = [s["key"] for s in config.describe_settings() if not s.get("help")]
    assert not missing, missing


def test_retired_sigma_clip_still_loads():
    """stack.sigma_clip never did anything (#147): it is gone from the defaults, and an older settings file or
    --set that has it still loads, with the setting noted for a warning."""
    assert "sigma_clip" not in config.DEFAULTS["stack"]
    assert "stack.sigma_clip" not in {s["key"] for s in config.describe_settings()}
    config.RETIRED_SEEN.clear()
    cfg = config.load_config(None, {"stack": {"sigma_clip": 1.0, "min_frames": 30}})
    assert cfg["stack"]["min_frames"] == 30 and "sigma_clip" not in cfg["stack"]
    assert config.RETIRED_SEEN == ["stack.sigma_clip"]
