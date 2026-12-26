"""Which pixels of the star stack are stars, to be left out of the comet stack."""
import numpy as np

from cometproc.stack import star_mask

H, W = 1000, 1400
YY, XX = np.mgrid[0:H, 0:W].astype(np.float32)
CX, CY, CUT = 700.0, 500.0, 120.0                    # the comet, and the circle left out of every frame


def _star(x, y, peak, sigma=3.0, glow=0.004):
    r = np.hypot(XX - x, YY - y)
    return peak * (np.exp(-0.5 * (r / sigma) ** 2) + glow * (1 + (r / 8.0) ** 2) ** -1.25)


def _stack(stars, coma=4000.0, clip=20000.0):
    rng = np.random.default_rng(9)
    img = rng.normal(0, 2.0, (H, W)) + coma * 30.0 / (np.hypot(XX - CX, YY - CY) + 30.0) * \
        np.exp(-np.hypot(XX - CX, YY - CY) / 150.0)
    for s in stars:
        img = img + _star(*s)
    img = np.minimum(img, clip).astype(np.float32)
    if coma:
        img[np.hypot(XX - CX, YY - CY) < CUT] = 0.0   # the comet was left out of every frame here
    return np.repeat(img[..., None], 3, axis=2)


FIELD = [(200, 150, 500.0), (1200, 800, 3000.0), (300, 850, 60.0)]
IN_COMA = [(860, 420, 9000.0), (560, 640, 1500.0), (880, 610, 400.0)]


def test_stars_inside_a_bright_coma_are_masked():
    """The coma round the cut-out was one object with the stars in it, too large for a star (#1386)."""
    m, n = star_mask(_stack(FIELD + IN_COMA), np.ones((H, W), bool), 2)
    for x, y, peak in FIELD + IN_COMA:
        r = 3.0 * np.sqrt(2 * np.log(peak / 20.0))    # where the star's own image falls to 10 x the noise
        assert m[np.hypot(XX - x, YY - y) < r].mean() > 0.97, (x, y)
    # ... and the coma itself is not
    away = np.ones((H, W), bool)
    for x, y, _ in FIELD + IN_COMA:
        away &= np.hypot(XX - x, YY - y) > 60
    ring = away & (np.hypot(XX - CX, YY - CY) > CUT + 10) & (np.hypot(XX - CX, YY - CY) < 260)
    assert m[ring].mean() < 0.05


def test_a_coma_without_stars_leaves_no_mask():
    m, n = star_mask(_stack([]), np.ones((H, W), bool), 2)
    assert m[np.hypot(XX - CX, YY - CY) > CUT + 10].mean() < 0.02


def test_a_very_bright_star_is_masked_with_its_glow():
    """With its glow it covers more than an ordinary star may."""
    x, y = 300, 300
    img = _stack([(x, y, 400000.0)], coma=0.0)
    img += 300.0 * (np.exp(-0.5 * ((YY - y) / 2.0) ** 2) * np.exp(-np.abs(XX - x) / 60.0))[..., None]   # spikes
    m, n = star_mask(img, np.ones((H, W), bool), 2)
    assert m[np.hypot(XX - x, YY - y) < 40].all()
    assert m.mean() < 0.06
