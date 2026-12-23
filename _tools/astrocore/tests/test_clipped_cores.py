"""Star cores that are clipped in every frame are filled bright, not dark (#1041)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore.stack import fill_clipped  # noqa: E402


def _field(stars, shape=(900, 1200), clip=1500.0):
    """A dim sky with Gaussian stars, their clipped middles without a value (0), as the stacker leaves them."""
    yy, xx = np.mgrid[0:shape[0], 0:shape[1]].astype(np.float32)
    light = np.random.default_rng(0).normal(5, 1, shape).astype(np.float32)
    for y, x, peak in stars:
        light += peak * np.exp(-((yy - y) ** 2 + (xx - x) ** 2) / 2 / 2.5 ** 2)
    stack = np.stack([0.4 * light, light, 1.2 * light], axis=-1).astype(np.float32)
    clipped = light > clip
    stack[clipped] = 0
    return stack, ~clipped, clipped


def test_a_lone_bright_star_gets_no_hole():
    """The 99.99th percentile of this field is under a fifth of the star's rim."""
    stack, have, clipped = _field([(450, 600, 9000)])
    rim = stack[have].max(axis=0)
    assert np.percentile(stack[have], 99.99, axis=0)[1] < 0.2 * rim[1]
    before = stack.copy()
    fill_clipped(stack, have, clipped)
    assert clipped.sum() > 10 and (stack[clipped] >= rim).all()
    assert np.array_equal(stack[have], before[have])


def test_many_bright_stars_and_none():
    rng = np.random.default_rng(1)
    stack, have, clipped = _field([(*rng.uniform(20, 880, 2), 9000) for _ in range(60)])
    rim = stack[have].max(axis=0)
    fill_clipped(stack, have, clipped)
    assert (stack[clipped] >= 0.99 * rim).all()
    stack, have, clipped = _field([])
    before = stack.copy()
    fill_clipped(stack, have, clipped)
    assert np.array_equal(stack, before)
