"""Per-frame row banding removal (stack.deband_rows)."""
import numpy as np

from astrocore.stack import deband_rows


def _frame(banding: float, seed: int = 1, h: int = 600, w: int = 900):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w]
    sky = 0.05 + 0.02 * xx / w + 0.01 * np.exp(-((xx - w / 2) ** 2 + (yy - h / 2) ** 2) / 5e4)
    rows = rng.normal(0, banding, h)[:, None] * (1 + 0.5 * np.sin(xx / w * 3)) if banding else 0
    img = sky + rng.normal(0, 0.004, (h, w)) + rows
    for _ in range(150):
        y, x = rng.integers(5, h - 5), rng.integers(5, w - 5)
        img[y - 2:y + 3, x - 2:x + 3] += 0.3
    return img.astype(np.float32), sky


def _row_spread(img, sky):
    return float(np.std(np.median((img - sky)[:, 50:-50], axis=1)))


def test_banding_removed():
    img, sky = _frame(0.0015)
    mask = np.ones(img.shape, bool)
    out, ratio = deband_rows(img, mask)
    assert ratio > 3
    assert _row_spread(out, sky) < 0.4 * _row_spread(img, sky)
    # the sky's own level and gradient are kept
    assert abs(float(np.median(out - img))) < 2e-4
    assert abs(float(np.median((out - img)[:, :100])) - float(np.median((out - img)[:, -100:]))) < 3e-4


def test_clean_frame_untouched():
    img, _ = _frame(0.0)
    out, ratio = deband_rows(img, np.ones(img.shape, bool))
    assert ratio < 1.5
    assert out is img


def test_mask_kept_zero():
    img, _ = _frame(0.0015)
    mask = np.ones(img.shape, bool)
    mask[:, :60] = False
    img[~mask] = 0
    out, _ = deband_rows(img, mask)
    assert np.all(out[~mask] == 0)


def test_tiny_frame_skipped():
    img = np.zeros((40, 40), np.float32)
    out, ratio = deband_rows(img, None)
    assert out is img and ratio == 0.0


def _dip_beside_stars(width: float, frames: int = 24, h: int = 800, w: int = 1760):
    """What the correction leaves along the rows of the 25 brightest stars, averaged over undithered frames with
    known row offsets, in units of one frame's noise. The stars have faint outskirts, as real ones have."""
    rng = np.random.default_rng(4)
    r, noise = 60, 12.0
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    core = width / 2 / np.sqrt(2 ** (1 / 2.8) - 1)
    psf = ((1 + (xx ** 2 + yy ** 2) / core ** 2) ** -2.8).astype(np.float32)
    light, stars = np.zeros((h, w), np.float32), []
    for _ in range(160):
        y, x = int(rng.integers(r, h - r)), int(rng.integers(r, w - r))
        peak = min(4000.0, 15 * (rng.pareto(0.7) + 0.5))
        light[y - r:y + r + 1, x - r:x + r + 1] += peak * psf
        stars.append((peak, y, x))
    left = np.zeros((h, w))
    for _ in range(frames):
        rows = rng.normal(0, 1.6, (h, 1)).astype(np.float32)
        img = 100 + light + rows + rng.normal(0, noise, (h, w)).astype(np.float32)
        left += deband_rows(img, None)[0] - img + rows
    left /= frames * noise
    near = [left[y - 2:y + 3, max(0, x - 110):x + 110].mean() - left[max(0, y - 25):y + 26, max(0, x - 110):x + 110].mean()
            for _, y, x in sorted(stars, reverse=True)[:25]]
    return float(np.mean(near))


def test_no_dark_rows_beside_stars():
    """#1020: a star's faint outskirts counted as its rows' offset, so the sky beside it came out too dark: by 0.007
    to 0.012 of a frame's noise here, which a stack of 41 undithered frames turns into 0.18 of its own."""
    for width in (3.0, 5.5, 12.0):
        assert abs(_dip_beside_stars(width)) < 0.003, (width, _dip_beside_stars(width))


def _nebula(banding: float, h: int = 800, w: int = 1200):
    """A bright nebula with dark lanes and sharp edges, on sky; its rows' own offsets."""
    rng = np.random.default_rng(6)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    glow = np.clip(1.2 - ((xx - 600) / 330) ** 2 - ((yy - 400) / 200) ** 2, 0, 1)
    glow *= np.clip(0.5 + 1.5 * np.sin(xx / 47) * np.cos(yy / 31 + xx / 90), 0, 1)
    sky = 500 + 700 * glow
    noise = np.sqrt(sky + 16)
    rows = rng.normal(0, banding, (h, 1)).astype(np.float32)
    return (sky + noise * rng.standard_normal((h, w)) + rows).astype(np.float32), sky, rows


def test_a_nebulas_edges_are_no_banding():
    """#1493: the nebula's own light was taken out of the rows it lies in, as streaks along eighths of a row."""
    img, sky, _ = _nebula(0)
    out, ratio = deband_rows(img, None)
    assert out is img and ratio < 1.3


def test_banding_goes_and_the_nebula_stays():
    img, sky, rows = _nebula(5.0)
    out, ratio = deband_rows(img, None)
    assert ratio > 2
    wrong = (img - out) - rows                               # what was taken out against what should have been
    wrong -= wrong.mean()
    assert wrong.std() < 0.45 * rows.std() and np.abs(wrong).max() < 6 * rows.std()
