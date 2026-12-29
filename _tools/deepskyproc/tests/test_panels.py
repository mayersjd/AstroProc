"""A mosaic's panels placed, matched and blended (#1309), on skies with a known answer."""
import math

import numpy as np
import pytest
from deepskyproc import panels                     # (first: importing deepskyproc finds astrocore beside it)

from astrocore.events import Reporter
from astrocore.platesolve import WCS

H, W, SCALE = 500, 760, 4.0                         # px, and arcseconds per pixel


class Log(Reporter):
    def __init__(self):
        super().__init__("deepskyproc")
        self.said, self.warned = [], []

    def info(self, m, *a, **k):
        self.said.append(m)

    def warning(self, m, *a, **k):
        self.warned.append(m)


def sky(n, seed=1, half=1.6):
    """Stars within half degrees of a middle: RA, Dec, light."""
    rng = np.random.default_rng(seed)
    dec = 40 + rng.uniform(-half, half, n)
    ra = 80 + rng.uniform(-half, half, n) / math.cos(math.radians(40))
    return np.column_stack([ra, dec]), 10 ** rng.uniform(-1.7, 0.6, n)


def cloud(rd):
    """A nebula over the middle of the mosaic, larger than any overlap."""
    x, y = (rd[..., 0] - 80) * math.cos(math.radians(40)), rd[..., 1] - 40
    return 0.05 * np.exp(-(x ** 2 + y ** 2) / (2 * 0.35 ** 2))


def camera(ra, dec, angle=0.0, bend=0.0, mirrored=False):
    s, a = SCALE / 3600, math.radians(angle)
    cd = -s * np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    if mirrored:
        cd[:, 0] *= -1
    k = bend / (W / 2) ** 3                         # px at the edge, growing with the cube
    sip = {"order": 3, "a": [[3, 0, k], [1, 2, k]], "b": [[0, 3, k], [2, 1, k]]} if bend else None
    return WCS(ra, dec, W / 2 + 0.5, H / 2 + 0.5, cd, sip)


def shot(name, wcs, stars, light, *, gain=1.0, slope=(0.0, 0.0), noise=0.002, seed=0, nebula=True, solved=True, falloff=0.0):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    img = cloud(wcs.pix2world(np.column_stack([xx.ravel(), yy.ravel()])).reshape(H, W, 2)) if nebula else np.zeros((H, W))
    at = wcs.world2pix(stars)
    for (x, y), f in zip(at, light, strict=True):
        i, j = int(round(y)), int(round(x))
        if -8 < i < H + 8 and -8 < j < W + 8:
            sl = np.s_[max(0, i - 8):max(0, i + 9), max(0, j - 8):max(0, j + 9)]
            if yy[sl].size:
                img[sl] += f * np.exp(-((yy[sl] - y) ** 2 + (xx[sl] - x) ** 2) / (2 * 1.4 ** 2))
    img *= 1 - falloff * xx / W
    img = img * gain + 0.1 + slope[0] * (xx / W - 0.5) + slope[1] * (yy / H - 0.5)
    img = img + np.random.default_rng(seed).normal(0, noise, (H, W))
    return panels.Panel(name, np.dstack([img] * 3).astype(np.float32), np.ones((H, W), bool), np.ones((H, W), np.float32),
                        SCALE, wcs if solved else None, 1 / noise ** 2, {})


def four(stars, light, solved, **k):
    """2 x 2 panels with 15 % in common, each turned a little."""
    dx, dy = 0.85 * W * SCALE / 3600 / math.cos(math.radians(40)), 0.85 * H * SCALE / 3600
    out = []
    for n, (i, j) in enumerate(((0, 0), (0, 1), (1, 0), (1, 1))):
        w = camera(80 + (i - 0.5) * dx, 40 + (j - 0.5) * dy, angle=[0, 1.5, -2, 3][n], **k.get("camera", {}))
        out.append(shot(f"panel {n + 1}", w, stars, light, gain=[1, 0.8, 1.25, 1.1][n], slope=[(0, 0), (0.02, 0.01), (-0.01, 0.02), (0.015, 0)][n],
                        noise=0.002, seed=n, solved=solved, **{a: b for a, b in k.items() if a != "camera"}))
    return out


def star_errors(img, cover, info, stars, light):
    """How far the mosaic's stars are from where its own plate solve puts them, and their light."""
    from scipy.spatial import cKDTree

    from astrocore import stars as S
    st = S.detect(img.mean(axis=2), sigma=8, max_stars=4000, valid=cover)
    xy = info["wcs"].world2pix(stars)
    d, _ = cKDTree(np.column_stack([st["x"], st["y"]])).query(xy)
    inside = (xy[:, 0] > 12) & (xy[:, 1] > 12) & (xy[:, 0] < img.shape[1] - 12) & (xy[:, 1] < img.shape[0] - 12)
    inside[inside] = cover[np.round(xy[inside, 1]).astype(int), np.round(xy[inside, 0]).astype(int)]
    near, _ = cKDTree(xy).query(xy, k=2)
    use = inside & (light > 0.3) & (near[:, 1] > 12)
    return d[use]


@pytest.mark.parametrize("count, bend", [(9000, 0.0), (900, 0.0), (4000, 6.0)])
def test_solved_panels_make_one_even_picture(count, bend):
    """Rich and sparse fields, and a lens that moves the panels' edges by 6 px: every star once, at its place, and no step
    where panels of different brightness and background slope meet, across a nebula that lies over all of them."""
    stars, light = sky(count)
    log = Log()
    ps = four(stars, light, True, camera={"bend": bend})
    img, cover, _depth, info = panels.assemble(ps, "550mm", log)
    err = star_errors(img, cover, info, stars, light)
    assert len(err) > 10 and np.median(err) < 0.3 and np.mean(err < 1.0) > 0.95, (len(err), np.median(err), np.sort(err)[-5:])
    assert max(s["step"] for s in info["seams"]) < 0.01, info["seams"]
    assert [w for w in log.warned if "hardly any star" not in w] == []
    assert len(info["overlaps"]) >= (1 if count < 1000 else 4) and all(r["rms_px"] < 0.6 for r in info["overlaps"])


@pytest.mark.parametrize("count, nebula, mirrored, bend", [(9000, True, False, 0), (4000, False, False, 0), (4000, True, True, 0),
                                                           (9000, True, False, 4)])
def test_panels_without_a_plate_solve_are_placed_by_their_stars(count, nebula, mirrored, bend):
    """No plate solve at all: the shape is right, which the stars' true places show after one turn and shift. 600 stars
    without a nebula is the field where a search by texture was wrong by 1400 px without a sign. In the last case the lens
    moves the panels' edges by 4 px, which only the stars that they share can show."""
    stars, light = sky(count, seed=3)
    log = Log()
    ps = four(stars, light, False, nebula=nebula, camera={"mirrored": mirrored, "bend": bend})
    img, cover, _depth, info = panels.assemble(ps, "550mm", log)
    assert info["wcs"] is None and {p["placed_by"] for p in info["panels"]} == {"stars"}
    from scipy.spatial import cKDTree

    from astrocore import stars as S
    st = S.detect(img.mean(axis=2), sigma=8, max_stars=4000, valid=cover)
    found = np.column_stack([st["x"], st["y"]])[np.argsort(-st["flux"])]
    want = camera(80, 40, mirrored=mirrored).world2pix(stars[np.argsort(-light)])          # the same map, but for its angle
    r = S.match(_list(found[:200]), _list(want[:500]), n_bright=500, tol_px=2.0, min_matches=10, scale_range=(0.95, 1.05))
    assert r["ok"], r
    d, _ = cKDTree(want).query(S.apply(r["m"], found[:300]))
    assert np.mean(d < 1.5) > 0.95 and np.median(d) < 0.5, np.sort(d)[-20:]


def _list(xy):
    return {"x": xy[:, 0], "y": xy[:, 1], "count": len(xy)}


def test_a_panel_that_cannot_be_placed_is_left_out_by_name():
    stars, light = sky(6000, seed=4)
    far, dim = sky(6000, seed=9)
    ps = four(stars, light, False)[:2] + [shot("panel 3", camera(80, 40), far, dim, solved=False)]
    log = Log()
    *_, info = panels.assemble(ps, "550mm", log)
    assert {p["name"] for p in info["panels"]} == {"panel 1", "panel 2"}
    assert any("left out of the mosaic: panel 3 couldn't be placed" in m for m in log.warned), log.warned


def test_two_panels_with_nothing_in_common_make_no_mosaic():
    ps = [shot("panel 1", camera(80, 40), *sky(1200, seed=4), solved=False), shot("panel 2", camera(80, 40), *sky(1200, seed=9), solved=False)]
    with pytest.raises(panels.NoPlace, match="no mosaic: panel . couldn't be placed"):
        panels.assemble(ps, "550mm", Log())


def lights(places, folder=""):
    from astrocore.frames import Frame
    out = []
    for n, (ra, dec) in enumerate(places):
        f = Frame(path=f"{folder}/light_{n}.fits")
        f.ra_deg, f.dec_deg, f.field_deg = ra, dec, 1.0
        out.append(f)
    return out


def test_frames_are_sorted_into_panels_by_where_they_point():
    from astrocore import pointings
    dithered = [(359.99, 10.0), (0.01, 10.01), (359.98, 9.99)]                      # (across RA 0 h)
    beside = [(0.9, 10.0), (0.91, 10.02)]
    assert sorted(len(p) for p in pointings.panels(lights(dithered + beside))) == [2, 3]
    assert len(pointings.panels(lights(dithered))) == 1


def test_raw_files_are_sorted_into_panels_by_their_folders_names():
    from astrocore import pointings
    raws = lights([(math.nan, math.nan)] * 2, "M 31/Panel 1") + lights([(math.nan, math.nan)], "M 31/Panel 2")
    assert [len(p) for p in pointings.panels(raws)] == [2, 1]
    assert len(pointings.panels(raws + lights([(math.nan, math.nan)], "M 31"))) == 1          # (not all say)


@pytest.mark.parametrize(("header", "want"), [
    ({"OBJCTRA": "18 02 57", "OBJCTDEC": "-24 21 03", "RA": 1.0, "DEC": 2.0}, (270.7375, -24.35083)),
    ({"RA": 270.7375, "DEC": -24.35083}, (270.7375, -24.35083)),
    ({"RA": 0.0, "DEC": 0.0}, None), ({}, None), ({"RA": "?", "DEC": 3}, None)])
def test_where_a_header_says_its_frame_points(header, want):
    from astrocore import pointings
    got = pointings.of_header(header)
    assert (got.get("ra_deg"), got.get("dec_deg")) == (want or (None, None))


def test_a_flat_that_does_not_fit_its_panel_is_said():
    stars, light = sky(2500, seed=5)
    dx = 0.7 * W * SCALE / 3600 / math.cos(math.radians(40))
    a = shot("panel 1", camera(80, 40), stars, light, seed=1)
    log = Log()
    panels.assemble([a, shot("panel 2", camera(80 + dx, 40), stars, light, seed=2, falloff=0.6)], "550mm", log)
    assert any("a flat may not fit its panel" in m for m in log.warned), log.warned
    log = Log()
    b = shot("panel 1", camera(80, 40), stars, light, seed=1)
    panels.assemble([b, shot("panel 2", camera(80 + dx, 40), stars, light, seed=2)], "550mm", log)
    assert not log.warned
