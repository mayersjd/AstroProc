"""Checks of the HDR corona's rendering helpers on small synthetic images with known answers.

Each check_* function is one check; main() runs them all. Fast (a few seconds).

Run from the tool's folder:  python tests/render_check.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
from eclipseproc import render  # noqa: E402


def check_dynamic_range() -> None:
    """Brightest over faintest corona above the noise; noise around zero doesn't count."""
    rng = np.random.default_rng(1)
    h, w = 400, 600
    lum = np.zeros((h, w), np.float32)
    lum[:, :200] = 1000.0                       # bright inner corona
    lum[:, 200:500] = 2.0                       # faint outer corona, 40 sigma per pixel
    lum += rng.normal(0, 0.05, (h, w)).astype(np.float32)   # the band beyond 500 is noise around 0
    valid = np.ones((h, w), bool)
    dyn = render.dynamic_range(lum, valid)
    print(f"dynamic range {dyn:.1f} (true 500); old formula "
          f"{np.percentile(lum, 99.9) / max(np.percentile(lum, 1), 1e-12):.3g}")
    assert abs(dyn / 500.0 - 1) < 0.02, dyn
    assert render.dynamic_range(lum, np.zeros_like(valid)) == 0.0
    noise_only = rng.normal(0, 0.05, (h, w)).astype(np.float32)
    assert render.dynamic_range(noise_only, valid) == 0.0     # nothing above the noise


def check_radial_profile() -> None:
    """A corona that falls as r^-4, without noise: no rings are left once its radial profile is taken out. The profile
    was a staircase, a bin's value over 4 to 7 px, and left 0.6 % in rings (#1192). What changes slowly with distance
    draws no ring, so the check takes it off."""
    h, w, r_moon = 1300, 1800, 330.0
    c = (w / 2 + 20.3, h / 2 - 11.7)
    r = render.radius_map((h, w), c).astype(np.float32)
    e = np.log(1000 * (r_moon / np.maximum(r, 1.0)) ** 4).astype(np.float32)
    mean, spread = render.nrgf_profile(e, r > r_moon, r, r_moon, c)
    k = np.floor(2 * r).astype(int)                                  # half a pixel at a time
    n = np.maximum(np.bincount(k.ravel()), 1)
    line = (np.bincount(k.ravel(), (e - mean).ravel()) / n)[int(2.2 * r_moon):int(3.6 * r_moon)]      # 1.1 to 1.8 Moon radii
    slow = np.convolve(np.pad(line, 30, mode="reflect", reflect_type="odd"), np.ones(61) / 61, "valid")
    left = line - slow
    print(f"radial profile: rings of {100 * left.std():.3f} % rms left, {100 * np.abs(left).max():.3f} % at most")
    assert left.std() < 0.0005, left.std()
    assert mean.dtype == spread.dtype == np.float32 and mean.shape == e.shape


def check_profile_frame_edge() -> None:
    """The frame's edge cuts the circles round a Sun off its middle: the radial profile stays as smooth as the corona.
    The directions that are left change with distance, and so did their median: 3 %, 1.8 % after smoothing, in the first
    corona here. Weighting the smoothing by pixels bent the second one by 0.6 % (#1624)."""
    h, w, r_moon = 1155, 1734, 340.0
    c = (963.0, 671.0)
    yy, xx = np.indices((h, w), np.float32)
    r, a = np.hypot(xx - c[0], yy - c[1]), np.arctan2(yy - c[1], xx - c[0])
    seen = (r > r_moon) & (np.hypot(xx - w / 2, yy - h / 2) < 0.51 * w)
    u = np.log(np.linspace(1.25, 2.2, 60))
    for what, fall in (("steeper in some directions", -5 + 0.5 * np.cos(2 * a) + 0.4 * np.sin(a)), ("the same all round", -5.0)):
        e = (fall * np.log(np.maximum(r, 0.9 * r_moon) / r_moon)).astype(np.float32)
        mean, _ = render.nrgf_profile(e, seen, r, r_moon, c)
        row = np.sort(np.stack([r[seen], mean[seen]]), axis=1)                 # both change only one way with distance
        line = np.interp(np.exp(u) * r_moon, row[0], row[1][::-1])
        bend = 100 * np.abs(line - np.polyval(np.polyfit(u, line, 4), u)).max()
        print(f"radial profile where the frame cuts the circles, a corona that falls {what}: bent by {bend:.3f} %")
        assert bend < 0.15, bend


def check_enhanced_limb() -> None:
    """A smooth corona with no structure: the enhanced look has no bright ring along the black disk."""
    from eclipseproc.config import load_config
    hs = load_config()["hdr"]
    rng = np.random.default_rng(2)
    h, w, c, rm = 900, 900, (450.0, 450.0), 200.0
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot(xx - c[0], yy - c[1])
    # steep power-law falloff; data reaches a little inside the disk, as near the contacts
    lum = 1000 * (np.maximum(r, 0.96 * rm) / rm) ** -4.0 * (1 + rng.normal(0, 0.002, (h, w)))
    rgb = np.repeat(lum[..., None], 3, -1).astype(np.float32)
    y = render.look_enhanced(rgb, r > 0.96 * rm, c, rm, hs).mean(axis=-1)

    def ring(a, b):
        return float(y[(r >= rm + a) & (r < rm + b)].mean())
    near, beyond = ring(0, 4), ring(10, 40)
    print(f"enhanced look of a smooth corona: {near:.3f} within 4 px of the disk, {beyond:.3f} at 10-40 px")
    assert abs(near - beyond) < 0.05, (near, beyond)


def check_edge_fade() -> None:
    """An image circle off the Sun's centre, noisier toward its rim: the corona fades out gradually
    in every direction, and is fully faded before the data ends."""
    import cv2
    from eclipseproc.config import load_config
    hs = load_config()["hdr"]
    rng = np.random.default_rng(4)
    h, w, c, rm = 800, 1100, (600.0, 400.0), 100.0
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot(xx - c[0], yy - c[1])
    lum = 50 * (np.maximum(r, rm) / rm) ** -3.0 + rng.normal(0, 0.002, (h, w))
    d_circle = 420 - np.hypot(xx - 520, yy - 420)                 # image circle, 80 px off the Sun
    rim = (d_circle >= 0) & (d_circle < 40)
    k = 1 + 3 * (1 - d_circle / 40)                                # noise grows toward the rim
    lum = np.where(rim, lum + rng.normal(0, 1, (h, w)) * 0.02 * k ** 2 - (rng.random((h, w)) < 0.02) * 0.5, lum)
    valid = (d_circle >= 0) & (r > rm)
    alpha = render.quality_map(lum.astype(np.float32), valid, rm, hs, center=c)["alpha"]
    radii = np.arange(int(1.2 * rm), 900)
    widths = []
    for a in np.radians(np.arange(0, 360, 2)):
        x = (c[0] + radii * np.cos(a)).astype(int)
        y = (c[1] + radii * np.sin(a)).astype(int)
        inside = (x >= 0) & (x < w) & (y >= 0) & (y < h)
        prof = np.zeros(radii.size, np.float32)
        prof[inside] = alpha[y[inside], x[inside]]
        widths.append(radii[np.argmax(prof < 0.1)] - radii[np.argmax(prof < 0.9)])
    dist = cv2.distanceTransform(valid.astype(np.uint8), cv2.DIST_L2, 5)
    at_edge = float(alpha[valid & (dist < 10) & (r > 1.5 * rm)].max())
    print(f"edge fade: from 90% to 10% over {min(widths)}-{max(widths)} px (0.1 lunar radii = {0.1 * rm:.0f} px); "
          f"largest alpha within 10 px of the data's edge {at_edge:.3f}")
    assert min(widths) >= 0.1 * rm, widths     # no hard edge in any direction
    assert at_edge < 0.05, at_edge             # the noisy rim is faded out


def check_edge_circle() -> None:
    """The same off-centre image circle with hdr.edge_shape circle: inside the fade, alpha is the same
    within 0.01 all round at a given radius (with the default, data, it differs by direction), zero
    beyond the data's shortest reach, and hdr.edge_circle_radius caps that radius."""
    from eclipseproc.config import load_config
    hs = load_config()["hdr"]
    h, w, c, rm = 800, 1100, (600.0, 400.0), 100.0
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot(xx - c[0], yy - c[1])
    lum = (50 * (np.maximum(r, rm) / rm) ** -3.0).astype(np.float32)
    d_circle = 420 - np.hypot(xx - 520, yy - 420)                 # image circle, 80 px off the Sun
    valid = (d_circle >= 0) & (r > rm)
    reach = 420 - float(np.hypot(600 - 520, 400 - 420))           # the data's shortest reach from the Sun
    feather = hs["fade_edge"] * rm

    def spread(alpha, rad):
        import cv2
        a = np.radians(np.arange(0, 360, 1.0))
        x, y = (c[0] + rad * np.cos(a)).astype(np.float32), (c[1] + rad * np.sin(a)).astype(np.float32)
        v = cv2.remap(alpha, x[None], y[None], cv2.INTER_LINEAR)[0]
        return float(np.ptp(v)), float(v.mean())
    res = {}
    for shape, cap in (("data", 0.0), ("circle", 0.0), ("circle", 2.5)):
        alpha = render.quality_map(lum, valid, rm, dict(hs, edge_shape=shape, edge_circle_radius=cap),
                                   center=c)["alpha"]
        end = cap * rm if cap else reach
        res[(shape, cap)] = (spread(alpha, end - 0.5 * feather), float(alpha[r > end + 2].max()))
    (sp_d, _), _ = res[("data", 0.0)]
    (sp_c, lvl_c), beyond_c = res[("circle", 0.0)]
    (sp_k, lvl_k), beyond_k = res[("circle", 2.5)]
    print(f"edge circle: halfway into the fade alpha varies by {sp_c:.4f} around the Sun (level {lvl_c:.2f}; "
          f"{sp_d:.2f} with the data's edge), {beyond_c:.4f} beyond the shortest reach ({reach:.0f} px); "
          f"capped at 2.5 lunar radii: {sp_k:.4f} around, {beyond_k:.4f} beyond")
    assert sp_c < 0.01 and 0.2 < lvl_c < 0.8 and sp_d > 0.3 and beyond_c < 0.01, res
    assert sp_k < 0.01 and 0.2 < lvl_k < 0.8 and beyond_k < 0.01, res


def check_enhanced_noise() -> None:
    """A corona with 1 % correlated noise, one faint streamer and dark single-pixel specks: the
    enhanced look's grain drops by at least a third with the streamer's contrast kept, and the
    specks are gone."""
    import cv2
    from eclipseproc.config import load_config
    hs = load_config()["hdr"]
    rng = np.random.default_rng(5)
    h, w, c, rm = 900, 900, (450.0, 450.0), 150.0
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot(xx - c[0], yy - c[1])
    th = np.arctan2(yy - c[1], xx - c[0])
    shape = np.cos(th - 0.5) ** 40
    lum = 100 * (np.maximum(r, rm) / rm) ** -3.0 * (1 + 0.08 * shape)
    noise = cv2.GaussianBlur(rng.standard_normal((h, w)).astype(np.float32), (0, 0), 0.7) * 2.4
    lum = lum * (1 + 0.01 * noise)                     # 1 % noise, correlated over about a pixel
    specks = (rng.random((h, w)) < 0.001) & (r > 1.1 * rm)
    rgb = np.repeat(np.where(specks, lum * 0.2, lum)[..., None], 3, -1).astype(np.float32)
    valid = r > rm
    ring = (r > 1.5 * rm) & (r < 2.2 * rm)
    off = ring & (np.abs(np.cos(th - 0.5)) < 0.3)

    def measure(denoise):
        hs2 = dict(hs, enhanced_denoise=denoise)
        qm = render.quality_map(render.im.luminance(rgb), valid, rm, hs2, center=c)
        clean = render.reject_dark_specks(rgb, valid, qm["log_snr"])
        y = render.look_enhanced(clean, valid, c, rm, hs2, qm).mean(-1)
        band = y - cv2.GaussianBlur(y, (0, 0), 2)
        grain = 1.4826 * float(np.median(np.abs(band[off & ~specks])))
        contrast = float(y[ring & (shape > 0.5)].mean() - y[ring & (shape < 0.01)].mean())
        speck = float(np.median((cv2.medianBlur(y.astype(np.float32), 3) - y)[specks]))
        return grain, contrast, speck
    g0, c0, _ = measure(0.0)
    g1, c1, s1 = measure(hs["enhanced_denoise"])
    print(f"enhanced noise: grain {g0:.4f} -> {g1:.4f}, streamer contrast {c0:.4f} -> {c1:.4f}, "
          f"specks {s1:.3f} below their neighbours")
    assert g1 < 0.67 * g0, (g0, g1)
    assert c1 > 0.95 * c0, (c0, c1)
    assert s1 < 0.01, s1


def check_natural_local_contrast() -> None:
    """A smooth corona with one faint streamer: the natural look's local contrast makes the streamer
    stand out more, keeps the brightness at each distance, and draws no halo at the black disk."""
    from eclipseproc.config import load_config
    hs = load_config()["hdr"]
    rng = np.random.default_rng(6)
    h, w, c, rm = 900, 900, (450.0, 450.0), 150.0
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot(xx - c[0], yy - c[1])
    shape = np.cos(np.arctan2(yy - c[1], xx - c[0]) - 0.5) ** 400          # a narrow streamer, about 7 degrees
    lum = 100 * (np.maximum(r, rm) / rm) ** -3.0 * (1 + 0.05 * shape) * (1 + rng.normal(0, 0.002, (h, w)))
    rgb = np.repeat(lum[..., None], 3, -1).astype(np.float32)
    valid = r > rm
    ring = (r > 1.3 * rm) & (r < 2.0 * rm)

    def look(amount):
        hs2 = dict(hs, natural_local_contrast=amount)
        qm = render.quality_map(render.im.luminance(rgb), valid, rm, hs2, center=c)
        gain = render.natural_local_contrast(rgb, valid, c, rm, hs2, qm)
        return render.look_natural(rgb, valid, hs2, c, rm, qm, gain=gain).mean(-1)
    y0, y1 = look(0.0), look(hs["natural_local_contrast"])
    con = [float(y[ring & (shape > 0.5)].mean() - y[ring & (shape < 0.01)].mean()) for y in (y0, y1)]
    level = [float(y[ring].mean()) for y in (y0, y1)]

    def edge(y):
        return float(y[(r >= rm) & (r < rm + 4)].mean() - y[(r >= rm + 10) & (r < rm + 40)].mean())
    print(f"natural local contrast: streamer contrast {con[0]:.4f} -> {con[1]:.4f}, mean level "
          f"{level[0]:.4f} -> {level[1]:.4f}, limb step {edge(y0):.4f} -> {edge(y1):.4f}")
    assert con[1] > 1.25 * con[0], con
    assert abs(level[1] / level[0] - 1) < 0.02, level
    assert abs(edge(y1) - edge(y0)) < 0.02, (edge(y0), edge(y1))


def check_natural_white_point() -> None:
    """A corona with a bright chromosphere ring and a prominence (from the shortest runs), scaled by
    0.85 and 1.15 as an uncertain exposure factor would: with hdr.natural_white_cap the natural look
    of the corona beyond 1.05 lunar radii changes by under 1 %, and by over three times as much without
    it. A
    corona with no bright limb keeps its old white point."""
    from eclipseproc.config import load_config
    hs = load_config()["hdr"]
    h, w, c, rm = 800, 800, (400.0, 400.0), 130.0
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot(xx - c[0], yy - c[1])
    corona = 100 * (np.maximum(r, rm) / rm) ** -3.0
    limb = 4000 * ((r > rm) & (r < 1.03 * rm)) + 6000 * (np.hypot(xx - c[0], yy - (c[1] - 1.06 * rm)) < 6)
    valid = r > rm
    out = (r > 1.05 * rm) & (r < 2.5 * rm) & (limb == 0)

    def look(scale, cap):
        rgb = np.repeat((corona + scale * limb)[..., None], 3, -1).astype(np.float32)
        hs2 = dict(hs, natural_white_cap=cap, natural_local_contrast=0.0)
        return render.look_natural(rgb, valid, hs2, c, rm).mean(-1)
    change = {}
    for cap in (hs["natural_white_cap"], 0.0):
        ys = [look(s_, cap) for s_ in (0.85, 1.0, 1.15)]
        change[cap] = max(float(np.abs(y[out] / ys[1][out] - 1).max()) for y in ys)
    plain = [render.look_natural(np.repeat(corona[..., None], 3, -1).astype(np.float32), valid,
                                 dict(hs, natural_white_cap=cap, natural_local_contrast=0.0), c, rm) for cap in
             (hs["natural_white_cap"], 0.0)]
    same = float(np.abs(plain[0].astype(np.float32) - plain[1]).max())
    print(f"natural white point: corona changes {change[hs['natural_white_cap']]:.2%} with the cap, "
          f"{change[0.0]:.2%} without, as the bright limb scales by 15 %; plain corona differs by {same:.4f}")
    assert change[hs["natural_white_cap"]] < 0.01 and change[0.0] > 3 * change[hs["natural_white_cap"]], change
    assert same < 1e-6, same


def check_moon_disk() -> None:
    """hdr.moon_disk: the Sun's radius from the ephemeris, and a prominence whose base lies under the
    Moon's edge is hidden by "moon" and shown by "prominences" and "sun", with the corona elsewhere
    untouched by "prominences"."""
    from eclipseproc import hdr
    from eclipseproc.config import load_config
    st = load_config()
    summary = {"plate_scale": {"apparent_radius_arcsec": 1007.81},
               "time_span": {"first": "2024-04-08T18:00:00"}}
    r_sun = hdr.sun_radius_px(1000.0, summary, st)
    # the Sun's apparent radius that day: 959.63 arcsec at 1 au over its distance, about 1.0015 au,
    # so about 958.2 arcsec (no site is set here; the site changes it by under 0.01 arcsec)
    print(f"Sun's radius for a Moon of 1000 px: {r_sun:.1f} px (about {1000 * 958.2 / 1007.81:.1f})")
    assert r_sun is not None and abs(r_sun - 1000 * 958.2 / 1007.81) < 0.5, r_sun
    assert hdr.sun_radius_px(1000.0, {}, st) is None

    h, w, c, rm, rs = 600, 600, (300.0, 300.0), 200.0, 190.0
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot(xx - c[0], yy - c[1])
    th = np.degrees(np.arctan2(yy - c[1], xx - c[0]))
    img = np.repeat(np.clip(1.5 - r / 300.0, 0, 1)[..., None], 3, -1).astype(np.float32)
    ratio = np.ones_like(img)
    prom = (np.abs(th - 30) < 4) & (r >= rs) & (r < rm + 12)
    ratio[prom, 0] = 1.6                                     # red
    # data under the Moon's edge only on one side (as from the frames near one contact)
    cov = (r >= rm) | ((r >= rs + 2) & (np.abs(th - 20) < 60))
    out = {}
    for mode in ("moon", "sun", "prominences"):
        rad = rm if mode == "moon" else render.disk_radius(cov, ratio, c, rm, rs, mode)
        out[mode] = render.moon_black(img, c, rad).mean(-1)
    base = prom & (r < rm - 2) & (r > rs + 4)
    print(f"moon disk: prominence base shown {out['moon'][base].mean():.2f} (moon), "
          f"{out['sun'][base].mean():.2f} (sun), {out['prominences'][base].mean():.2f} (prominences)")
    assert out["moon"][base].max() == 0.0
    assert out["sun"][base].mean() > 0.3 and out["prominences"][base].mean() > 0.3
    away = np.abs(((th - 30) + 180) % 360 - 180) > 20
    assert np.allclose(out["prominences"][away], out["moon"][away], atol=1e-4)
    assert out["sun"][(r < rs - 1)].max() == 0.0                # never inside the solar limb


def check_limb_noise() -> None:
    """Next to the black disk, two opposite stretches hold only noise and one spot no data (#958): the looks
    take the corona from just outside there, everything else and the linear file stay as they are."""
    import tempfile

    import cv2
    from eclipseproc.config import load_config
    rng = np.random.default_rng(958)
    h, w, c, rm = 1000, 1100, (540.0, 505.0), 330.0
    yy, xx = np.mgrid[0:h, 0:w]
    r, th = np.hypot(xx - c[0], yy - c[1]), np.degrees(np.arctan2(yy - c[1], xx - c[0]))
    colour = np.array([1.1, 1.0, 0.92], np.float32)
    truth = ((np.maximum(r, 0.9 * rm) / rm) ** -4.0 * (1 + 0.15 * np.cos(np.radians(3 * th))))[..., None] * colour
    good = (truth * (1 + rng.normal(0, 0.005, truth.shape))).astype(np.float32)
    rad = good.copy()
    off = np.minimum(np.abs((th - 120 + 180) % 360 - 180), np.abs((th + 60 + 180) % 360 - 180))   # from 120 and -60 deg
    noisy = (r < rm + 5 * np.sqrt(np.clip(1 - (off / 8) ** 2, 0, 1))) & (r >= rm - 3) & (off < 8)
    rad[noisy] = (truth * (0.6 + rng.normal(0, 0.8, truth.shape)))[noisy]
    gap = (r < rm + 3) & (r >= rm - 3) & (np.abs(th - 40) < 2)
    rad[gap] = 0
    out, did = render.fill_limb_noise(rad, c, rm)
    seen = (r >= rm)
    err = lambda a, m: np.abs(a[m] / truth[m] - 1)  # noqa: E731
    for name, m in (("noise", noisy & seen), ("no data", gap & seen)):
        print(f"limb {name}: {np.percentile(err(rad, m), 95) * 100:.0f}% off the true corona before, "
              f"{np.percentile(err(out, m), 95) * 100:.1f}% after (95th percentile)")
        assert np.percentile(err(out, m), 95) < 0.03 and err(out, m).max() < 0.06, name
    print(f"limb fill: {did['limb_deg']} deg, {did['depth_px']} px")
    assert 5 <= did["depth_px"] <= 9 and 25 < did["limb_deg"] < 45, did
    clean = (r > rm + 9) | ((off > 11) & (np.abs(th - 40) > 5))
    assert np.array_equal(out[clean], rad[clean])
    same, nothing = render.fill_limb_noise(good, c, rm)
    assert nothing is None and np.array_equal(same, good)
    grainy = (truth * (1 + rng.normal(0, 0.1, truth.shape))).astype(np.float32)      # as noisy all the way out
    assert render.fill_limb_noise(grainy, c, rm)[1] is None

    # through render_all: the pictures without marks, the linear file with the data as they were
    hs = {**load_config()["hdr"], "moon": ["black"], "contacts": False, "crop": "none"}

    class Log:
        lines: list = []

        def info(self, text):
            self.lines.append(text)
        warning = info

    def pictures(scene, valid):
        with tempfile.TemporaryDirectory() as td:
            res = render.render_all(scene.copy(), valid, {"sun_center": c, "moon_mid": c, "r_moon": rm}, hs, Path(td), Log())
            linear = cv2.imread(res["linear"], cv2.IMREAD_UNCHANGED)[..., ::-1]
            looks = {k: cv2.imread(f, cv2.IMREAD_UNCHANGED).astype(np.float32) / 65535 for f in res["images"]
                     for k in ("natural", "enhanced") if k in f and f.endswith(".tif")}
        return res, linear, looks

    _, _, ideal = pictures(good, r > rm - 3)              # the same corona without the noise
    assert not any("had only noise" in x for x in Log.lines), Log.lines
    res, linear, looks = pictures(rad, ~gap & (r > rm - 3))
    wb = np.array(res["white_balance"], np.float32)
    k = float(np.median((linear / np.where(rad == 0, 1, rad * wb))[(r > rm) & (r < 1.4 * rm) & ~noisy & ~gap]))
    m = noisy & seen
    assert np.allclose(linear[m], (rad * wb * k)[m], rtol=1e-4), "the linear file must keep the noise"
    assert any("had only noise" in x for x in Log.lines), Log.lines
    assert len(looks) == 2, res["images"]
    edge = (noisy | gap) & seen
    for name, img in looks.items():
        d = np.abs(img - ideal[name])[edge]
        print(f"{name} look in the stretches: {d.mean():.3f} from the same corona without noise, "
              f"{np.percentile(d, 99):.3f} at the 99th percentile")
        assert d.mean() < 0.05 and np.percentile(d, 99) < 0.15, name


def check_contact_look() -> None:
    """Contact frames at two exposures 40 times apart, with a red prominence and a bead: in the short one the
    Moon and sky are dark and grey, not coloured noise (#960), and the inner corona shows; in both, what is
    far above the noise keeps its colour, and in the long one its brightness too."""
    rng = np.random.default_rng(960)
    h, w, c, rm = 700, 800, (400.0, 350.0), 180.0
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot(xx - c[0], yy - c[1])
    corona = np.where(r < rm, 0.0, 1200.0 * (np.maximum(r, rm) / rm) ** -6.0)
    prom = np.hypot(xx - c[0], yy - (c[1] - rm - 3)) < 7
    bead = np.hypot(xx - c[0] - rm, yy - c[1]) < 2.5
    scene = np.repeat(corona[..., None], 3, -1)
    scene[prom] = (9000.0, 3000.0, 3600.0)
    scene[bead] = 40000.0
    wb = np.array([2.2, 1.0, 1.4])                             # white balance raises the noise of red and blue
    lift = 1 + 1.5 * (r / r.max()) ** 2                        # and the flat raises it toward the corners

    def old(rgb):
        lc = render.im.luminance(np.maximum(rgb, 0))
        l0 = np.percentile(lc, 70)
        y = np.arcsinh(lc / l0) / np.arcsinh(max(np.percentile(lc, 99.99), 10 * l0) / l0)
        return render.colorize(np.maximum(rgb, 0), np.clip(y, 0, 1))
    moon, sky = r < 0.9 * rm, r > 1.9 * rm
    core, near = np.hypot(xx - c[0], yy - (c[1] - rm - 3)) < 4, (r > 1.02 * rm) & (r < 1.06 * rm)
    for name, t in (("short", 1 / 40), ("long", 1.0)):
        rgb = (scene * t + rng.normal(0, 8, scene.shape) * wb * lift[..., None]).astype(np.float32)
        new, before = render.contact_look(rgb), old(rgb)
        noise = {k: (float(p_[moon].std()), float((p_[sky].max(-1) - p_[sky].min(-1)).mean()))
                 for k, p_ in (("before", before), ("now", new))}
        red = float(np.median(new[core][:, 0] / new[core][:, 1]))
        print(f"contact picture, {name} exposure: spread on the Moon {noise['before'][0]:.3f} -> {noise['now'][0]:.3f}, "
              f"colour of the sky {noise['before'][1]:.3f} -> {noise['now'][1]:.3f}; corona at the limb "
              f"{new[near].mean():.2f}, prominence red/green {red:.2f} (true 3)")
        assert noise["now"][0] < 0.03 and noise["now"][1] < 0.03, (name, noise)
        assert new[near].mean() > new[moon].mean() + 0.2, name
        assert abs(red / 3 - 1) < 0.1, (name, red)
        if name == "long":
            assert np.abs(new - before)[core | near].max() < 0.02
            assert np.abs(new - before)[np.hypot(xx - c[0] - rm, yy - c[1]) < 1.5].max() < 0.02
        else:
            assert noise["before"][0] > 0.1, "the scene should show the fault with the old stretch"


def main() -> int:
    checks = [(n, f) for n, f in sorted(globals().items()) if n.startswith("check_") and callable(f)]
    for name, fn in checks:
        fn()
        print(f"{name}: ok")
    print(f"render checks passed ({len(checks)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
