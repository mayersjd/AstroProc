"""A flat carries no colour, however faintly it was exposed (#1037)."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import calibrate as C  # noqa: E402

CFA = [[0, 1], [3, 2]]
META = {"black": [0.0] * 4, "white": 4095.0, "cfa": CFA, "clip": 4095.0}


def _frames(levels, noise, shape=(600, 900), n=12):
    """Flat frames whose colours have these levels (red, green, blue), all with the same vignetting."""
    yy, xx = np.mgrid[-1:1:shape[0] * 1j, -1:1:shape[1] * 1j]
    shade = 1 - 0.35 * (xx ** 2 + yy ** 2)
    rng = np.random.default_rng(3)
    mosaic = np.empty(shape)
    for colour, places in C.channel_slices(CFA).items():
        for at in places:
            mosaic[at] = shade[at] * levels[{0: 0, 1: 1, 3: 1, 2: 2}[colour]]
    return shade, [(mosaic + rng.normal(0, noise, shape)).astype(np.float32) for _ in range(n)]


@pytest.mark.parametrize("levels, noise", [((400, 1000, 700), 20), ((15, 60, 50), 9)], ids=["bright", "faint"])
def test_a_flat_has_no_colour(levels, noise):
    """The faint flat's red came out 38 % lower than its green, so the lights divided by it were too red."""
    shade, frames = _frames(levels, noise)
    master, _info = C.combine([str(i) for i in range(len(frames))], 3.0, normalise=True,
                              read=lambda p: (frames[int(p.name)], META))
    red, green, blue = (np.mean([np.mean(master[at] / shade[at]) for at in places])
                        for places in (C.channel_slices(CFA)[0], C.channel_slices(CFA)[1] + C.channel_slices(CFA)[3],
                                       C.channel_slices(CFA)[2]))
    assert red / green == pytest.approx(1, abs=0.01) and blue / green == pytest.approx(1, abs=0.01), (red, green, blue)
    assert np.percentile(C._cells(master[::2, ::2]), 95) == pytest.approx(1, abs=0.01)


def test_flats_made_before_are_made_again():
    """Only the flats' cache key changes: biases and darks stay as they are."""
    import hashlib
    old = lambda kind: hashlib.sha1(f"1|{kind}|3.0|".encode()).hexdigest()[:12]        # noqa: E731
    assert C.master_key("flat", [], {"clip_sigma": 3.0}) != old("flat")
    assert all(C.master_key(k, [], {"clip_sigma": 3.0}) == old(k) for k in ("bias", "dark"))
