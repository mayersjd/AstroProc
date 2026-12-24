"""The planet in an upright video: only its crop is turned, and everything measured is the same (#1082)."""
import struct

import cv2
import numpy as np
import pytest

from planetproc import config, stack  # first: it finds astrocore
from planetproc.pipeline import sources

W, H, N = 480, 320, 60
# the rotation matrix of a track header (tkhd) for a video to be turned clockwise by so many degrees (ISO 14496-12)
MATRIX = {0: (1, 0, 0, 1), 90: (0, 1, -1, 0), 180: (-1, 0, 0, -1), 270: (0, -1, 1, 0)}


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    """A banded planet that drifts through a noisy sky, and is covered for a few frames."""
    path = tmp_path_factory.mktemp("video") / "planet.mp4"
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 30.0, (W, H))
    assert out.isOpened()
    rng = np.random.default_rng(7)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    for i in range(N):
        x, y = 150 + 3 * i, 120 + i
        r = np.hypot(xx - x, yy - y)
        disc = np.clip(34 - r, 0, 1) * (150 + 40 * np.sin((yy - y) / 5) + 0.6 * (xx - x))
        fr = np.dstack([disc * c for c in (0.7, 0.9, 1.0)]) * (0 if 30 <= i < 34 else 1)
        fr += 12 + rng.normal(0, 3, (H, W, 3))
        out.write(np.clip(cv2.GaussianBlur(fr, (0, 0), 1.0 + 0.02 * i), 0, 255).astype(np.uint8))
    out.release()
    return path


def _turned(src, dst, degrees):
    data = bytearray(src.read_bytes())
    at = data.index(b"tkhd") + 4
    at += (4 + 32 + 16) if data[at] == 1 else (4 + 20 + 16)
    a, b, c, d = (v * 65536 for v in MATRIX[degrees])
    data[at:at + 36] = struct.pack(">9i", a, b, 0, c, d, 0, 0, 0, 1 << 30)
    dst.write_bytes(data)
    return dst


@pytest.mark.parametrize("degrees", [0, 90, 180, 270])
def test_the_planet_is_the_same_as_in_turned_frames(clip, tmp_path, degrees):
    path = _turned(clip, tmp_path / "upright.mp4", degrees)
    cfg = config.load_config(None, {})
    got = []
    for name, how in (("whole", {"threads": 1}), ("view", {"turned_views": True, "threads": 3})):
        src = sources.open_source(path, **how)
        fs, status = stack.extract(src, tmp_path / name, cfg, lambda *_a: None)
        assert status["status"] == "ok" and fs.info["frames_detected"] >= N - 4
        look = stack.crop_in_a_few_frames(sources.open_source(path, **how), cfg["detect"])
        got.append((fs, look))
    (a, look_a), (b, look_b) = got
    for k in ("crops", "x0", "y0", "ok", "quality", "level", "saturated", "diam_frames"):
        assert np.array_equal(getattr(a, k), getattr(b, k)), k
    assert (a.size, a.diameter, a.extent, a.frame_shape, look_a) == (b.size, b.diameter, b.extent, b.frame_shape, look_b)
