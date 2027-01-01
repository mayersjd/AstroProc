"""Whether an earthshine stack shows the Moon, on discs with known answers. Fast.

The Moon's map, turned to a known libration and angle, must be found under scattered light, reflections and
noise, mirrored too (a star diagonal mirrors the picture). Reflections, scattered light and noise alone, which
have as much structure as the Moon, must not pass for it (#959). And without the Moon the pictures with the
earthshine Moon are left out, unless hdr.earthshine_check is off.

Run from the tool's folder:  python tests/moon_match_check.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  (no shared gear file)
from eclipseproc import moonmap, render  # noqa: E402
from eclipseproc.config import load_config  # noqa: E402
from astrocore import layout  # noqa: E402

N = 300                                      # the discs are this many pixels across
YY, XX = np.mgrid[0:N, 0:N].astype(np.float32)
U, V = (XX - (N - 1) / 2) / (N / 2), (YY - (N - 1) / 2) / (N / 2)
RHO = np.hypot(U, V)


def reflections(rng) -> np.ndarray:
    """Rings and soft-edged discs of light, as out-of-focus reflections are, with a spread of 1 on the disc."""
    q = np.zeros((N, N), np.float32)
    for _ in range(rng.integers(2, 6)):
        cx, cy = rng.uniform(-0.3 * N, 1.3 * N, 2)
        d = np.hypot(XX - cx, YY - cy) - rng.uniform(0.08, 0.65) * N
        ring = rng.random() < 0.6
        q += rng.uniform(0.3, 1) * (np.exp(-(d / rng.uniform(5, 28)) ** 2) if ring
                                    else 1 / (1 + np.exp(np.clip(d / rng.uniform(3, 22), -50, 50))))
    return q / q[RHO < moonmap.INNER].std()


def scattered(rng) -> np.ndarray:
    """The corona's scattered light: brighter toward the limb and to one side, far brighter than the Moon."""
    a = rng.uniform(0, 2 * np.pi)
    return 40 * (1 + 0.6 * RHO ** 4 + 0.3 * (U * np.cos(a) + V * np.sin(a)))


def moon(lon, lat, angle, mirrored=False) -> np.ndarray:
    f = moonmap.face(N, lon, lat, angle, mirrored)
    return f / f[RHO < moonmap.INNER].std()


def check_map() -> None:
    """Where things are on the map: Mare Crisium (dark) east of the middle, on the right with north up; the bright
    southern highlands at the bottom; and the libration brings the eastern limb into view."""
    f = moonmap.face(N)
    at = lambda im, x, y: float(im[int((0.5 - y / 2) * N) - 4:int((0.5 - y / 2) * N) + 5,  # noqa: E731
                                   int((0.5 + x / 2) * N) - 4:int((0.5 + x / 2) * N) + 5].mean())
    lon, lat = np.radians(59.1), np.radians(17.0)                # Mare Crisium's middle
    x, y = np.cos(lat) * np.sin(lon), np.sin(lat)
    print(f"map: Mare Crisium {at(f, x, y):.0f}, its mirror image {at(f, -x, y):.0f}, southern highlands "
          f"{at(f, 0.1, -0.6):.0f}")
    assert at(f, x, y) < 0.8 * at(f, 0.1, -0.6)
    west = np.cos(np.radians(10)) * np.sin(np.radians(23)), np.sin(np.radians(-10))   # Mare Cognitum, dark
    assert at(f, -west[0], west[1]) < 0.8 * at(f, *west)         # ... and the highlands as far to the east
    turned = moonmap.face(N, angle=90)                           # north to the right: east is at the bottom
    assert abs(at(turned, y, -x) - at(f, x, y)) < 6
    assert abs(at(moonmap.face(N, mirrored=True), -x, y) - at(f, x, y)) < 6
    nearer = np.cos(lat) * np.sin(lon - np.radians(7))           # the middle of the disc 7 degrees further east
    assert abs(at(moonmap.face(N, lon=7.0), nearer, y) - at(f, x, y)) < 10


def check_found() -> None:
    rng = np.random.default_rng(959)
    worst = 1.0
    for i in range(24):
        lon, lat, angle, mirrored = rng.uniform(-7, 7), rng.uniform(-1.5, 1.5), rng.uniform(0, 360), i % 4 == 3
        disc = moon(lon, lat, angle, mirrored) + reflections(rng) * 0.7 + scattered(rng) + rng.normal(0, 1.5, (N, N))
        m = moonmap.match(disc.astype(np.float32), lon, lat)
        worst = min(worst, m["correlation"] - m["next"])
        off = abs((m["north_deg"] - angle + 180) % 360 - 180)
        assert m["visible"] and m["mirrored"] == mirrored and off <= 6, (i, angle, mirrored, m)
    print(f"the Moon under reflections 0.7 times as strong: found 24 of 24, ahead of the next angle by {worst:.2f} or more")


def check_not_fooled() -> None:
    rng = np.random.default_rng(960)
    n, best = 300, []
    for i in range(n):
        disc = scattered(rng) + (reflections(rng) if i % 3 else ndimage.gaussian_filter(rng.normal(0, 60, (N, N)), rng.uniform(4, 40)))
        best.append(moonmap.match(disc.astype(np.float32), 2.0, 0.0))
    seen = sum(m["visible"] for m in best)
    print(f"no Moon, only reflections, scattered light or noise: taken for the Moon {seen} of {n} times "
          f"(correlation up to {max(m['correlation'] for m in best):.2f})")
    assert seen <= n // 100


def check_pictures() -> None:
    """Through render_all: which pictures are written, and what the log says."""
    h, w, c, rm = 500, 560, (275.0, 255.0), 150.0
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot(xx - c[0], yy - c[1])
    corona = np.repeat(((np.maximum(r, 0.9 * rm) / rm) ** -4.0)[..., None], 3, -1).astype(np.float32)
    rng = np.random.default_rng(961)
    pad = int(np.ceil(rm * 1.05)) - N // 2
    frame = lambda d: np.pad(d, ((pad, pad + 1), (pad, pad + 1)), mode="edge").astype(np.float32)  # noqa: E731
    withmoon, without = moon(2, 0, 30) + scattered(rng), reflections(rng) + scattered(rng)

    def run(disc, **over):
        said = []

        class Log:
            def info(self, text):
                said.append(("info", text))

            def warning(self, text):
                said.append(("warning", text))

        raw = frame(disc)
        layer = {"img": np.clip(raw / raw.max(), 0, 1), "half": raw.shape[0] // 2, "frames": 5, "snr": 40.0,
                 "coverage": 1.0, "frame_scales": [1.0], "raw": raw, "flattened": raw}
        keep, render.earthshine_layer = render.earthshine_layer, lambda *a: layer
        try:
            with tempfile.TemporaryDirectory() as td:
                hs = {**load_config()["hdr"], "contacts": False, "crop": "none", "looks": ["natural"], **over}
                geo = {"sun_center": c, "moon_mid": c, "r_moon": rm, "libration": (2.0, 0.0)}
                res = render.render_all(corona.copy(), r > rm - 3, geo, hs, Path(td), Log(), earthshine_src={"x": 1})
                names = sorted(p.name for p in Path(td).glob("*.jpg"))
                assert layout.at(Path(td), "earthshine_stack_float32.tif").exists()      # always, to look at
                assert cv2.imread(res["images"][0]) is not None
        finally:
            render.earthshine_layer = keep
        return names, res["earthshine"]["moon_match"], [x for x in said if "earthshine" in x[1]]

    both = ["corona_natural_black-moon.jpg", "corona_natural_earthshine.jpg"]
    names, m, said = run(withmoon)
    assert names == both and m["visible"] and abs(m["north_deg"] - 30) <= 3 and said[0][0] == "info", (names, m, said)
    names, m, said = run(without)
    assert names == both[:1] and not m["visible"] and "left out" in said[0][1], (names, m, said)
    names, m, said = run(without, moon=["earthshine"])           # asked for only that one: the black Moon instead
    assert names == both[:1], names
    names, m, said = run(without, earthshine_check=False)
    assert names == both and not m["visible"] and said[0][0] == "warning", (names, m, said)
    print("pictures: with the Moon both kinds; without it the black Moon only, or both with the check off")


if __name__ == "__main__":
    check_map()
    check_found()
    check_not_fooled()
    check_pictures()
    print("ALL MOON MATCH CHECKS PASSED")
