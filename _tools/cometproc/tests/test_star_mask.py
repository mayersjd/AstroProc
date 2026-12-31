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


def test_a_sky_that_brightens_towards_a_corner_is_no_star():
    """The whole corner was taken for stars, and left out of every frame of the comet's stack (#1580)."""
    img = _stack(FIELD, coma=0.0)
    img += (120.0 * np.exp((XX - W) / 250.0 + (YY - H) / 250.0))[..., None]                 # up to 60 x the noise
    m, n = star_mask(img, np.ones((H, W), bool), 6)
    away = np.ones((H, W), bool)
    for x, y, _ in FIELD:
        away &= np.hypot(XX - x, YY - y) > 40
    assert m[away].mean() < 0.002 and not m[-150:, -150:].any()
    assert all(m[y, x] for x, y, _ in FIELD)


def test_noisy_edges_of_the_cut_out_are_no_stars():
    """Few frames cover the edge of where the comet was left out: its noise there is higher (#1580)."""
    rng = np.random.default_rng(4)
    img = _stack(FIELD)
    far = np.hypot(XX - CX, YY - CY)
    depth = np.clip((far - CUT) / 120.0, 0.05, 1.0)
    img += np.where(far > CUT, rng.normal(0, 2.0, (H, W)) * np.sqrt(1 / depth - 1), 0)[..., None].astype(np.float32)
    m, n = star_mask(img, np.ones((H, W), bool), 6, depth)
    assert m[(far > CUT + 6) & (far < 300)].mean() < 0.01
    assert all(m[y, x] for x, y, _ in FIELD)


def test_a_gas_tail_is_no_star_and_the_stars_in_it_are():
    """A narrow bright tail is far wider than the stars of the same picture (#1580)."""
    stars = [(150 + 170 * i, 100 + 110 * (i % 3), 800.0) for i in range(8)]
    in_tail = [(500, 700, 900.0), (1000, 706, 2500.0)]
    img = _stack(stars + in_tail, coma=0.0)
    img += (60.0 * np.exp(-0.5 * ((YY - 700) / 14.0) ** 2))[..., None]                        # 33 px wide, across the picture
    m, n = star_mask(img, np.ones((H, W), bool), 2)
    tail = np.abs(YY - 700) < 14
    for x, y, _ in in_tail:
        assert m[np.hypot(XX - x, YY - y) < 6].all()
        tail &= np.hypot(XX - x, YY - y) > 100               # (a little of it goes with each bright star)
    assert m[tail].mean() < 0.02                             # it was all of it
    assert all(m[y, x] for x, y, _ in stars)


def test_a_star_on_a_streak_along_the_edge_is_kept():
    """A streak along the rows is a sensor's, but it may touch a star: that star was dropped with it (#1580)."""
    img = _stack(FIELD + [(400, H - 22, 700.0)], coma=0.0)
    img[H - 14:H - 6, 100:900] += 15.0
    m, n = star_mask(img, np.ones((H, W), bool), 2)
    assert m[np.hypot(XX - 400, YY - (H - 22)) < 6].all()
