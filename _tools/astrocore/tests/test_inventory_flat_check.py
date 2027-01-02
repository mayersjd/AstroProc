"""astrocore.inventory.flat_check: which flat explains the lights' vignetting, when the lights carry a
camera offset that their header doesn't state (#56)."""
from types import SimpleNamespace

import numpy as np

from astrocore import inventory as I

H, W = 60, 90
FULL = 65535.0
OFFSET, SKY = 500.0, 170.0           # ADU: a camera offset well above a dark sky, as NINA writes it


def _vignetting():
    yy, xx = np.mgrid[:H, :W]
    rr = np.hypot(xx - W / 2, yy - H / 2) / (np.hypot(W, H) / 2)
    return (np.cos(np.clip(rr * 0.9, 0, 1.4)) ** 4).astype(np.float32)


def _night(seed=3):
    """Light thumbnails (fractions of full scale, the offset still in them, no PEDESTAL to take it out),
    the right flat, a flat from another setup, and the lights' dark at that exposure."""
    rng = np.random.default_rng(seed)
    vig = _vignetting()
    xx = np.mgrid[:H, :W][1] / W
    gradient = 1.0 + 0.05 * xx                         # light pollution: the plane absorbs it
    lights = []
    for _ in range(6):
        lum = (SKY * vig * gradient + OFFSET + rng.normal(0, 2.0, (H, W))) / FULL
        lights.append(np.repeat(lum[..., None], 3, axis=2).astype(np.float32))
    dark = ((OFFSET + rng.normal(0, 1.0, (H, W))) / FULL).astype(np.float32)
    other = np.clip(1.0 - 0.6 * (xx - 0.5) ** 2 * 4, 0.3, 1.0).astype(np.float32)   # a different falloff
    return lights, vig / vig.max(), other, dark


def _set(id_):
    return SimpleNamespace(id=id_, files=[])


def _scores(lights_under):
    lights, right, other, dark = _night()
    flat_r, flat_o, d = _set("flat right"), _set("flat other"), _set("dark 120s")
    # the cache holds what _lowres would read: each flat normalised, and the lights' dark in their units
    cache = {(flat_r.id, ""): right, (flat_o.id, ""): other, ("lights", d.id): dark}
    return I.flat_check(lights, [(flat_r, None), (flat_o, None)], 3, cache,
                        d if lights_under else None)


def test_the_offset_hides_the_vignetting_unless_the_lights_dark_comes_out_first():
    before = _scores(lights_under=False)
    # #56 as it was: the 500 ADU offset dilutes 170 ADU of vignetted sky, and no flat fits best
    assert before["none"] < before["flat right"]
    after = _scores(lights_under=True)
    assert after["flat right"] < after["flat other"] < after["none"]
    assert after["flat right"] < 0.2 * after["none"]


def test_no_dark_or_bias_for_the_lights_leaves_the_scores_as_they_were():
    lights, right, _, _ = _night()
    flat_r = _set("flat right")
    a = I.flat_check(lights, [(flat_r, None)], 3, {(flat_r.id, ""): right})
    b = I.flat_check(lights, [(flat_r, None)], 3, {(flat_r.id, ""): right}, None)
    assert a == b
    # a dark that can't be read (or is another size) is skipped, not subtracted
    d = _set("dark unreadable")
    c = I.flat_check(lights, [(flat_r, None)], 3, {(flat_r.id, ""): right, ("lights", d.id): None}, d)
    assert c == a


def test_a_flat_is_questioned_only_when_the_lights_are_clearly_flatter_without_it():
    """On a target that fills the frame, no flat explains the background: with and without the flat it is as uneven (#1780)."""
    flat = I.CL.CalSet("flat right", "flat", "Cam", 100, 1.0, date="2026-01-01")

    def notes(none, with_flat):
        out = []
        assert I._best_flat({}, out, [flat], {"none": none, flat.id: with_flat}, "2026-01-01") is flat
        return out
    assert notes(0.1211, 0.1218) == [] and notes(0.05, 0.01) == []
    assert "CHECK flat" in notes(0.01, 0.02)[0]
