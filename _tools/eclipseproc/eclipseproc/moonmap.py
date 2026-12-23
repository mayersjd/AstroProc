"""Is the Moon's surface visible in an earthshine stack? (#959)

During totality the Moon's face is lit only by light from the Earth, and the long exposures that could show it
also hold reflections of the bright corona inside the lens or telescope, and light scattered by haze. A
stack's own contrast can't tell these from the Moon. So the disc is compared with a map of the Moon, turned
to the libration of that day, at every angle the camera can have: the maria give one clear best angle, and
other structure matches no angle much better than the rest.

data/moon_map.png: the Moon's brightness, 1 degree per pixel, simple cylindrical, north up, longitude 0 in the
middle; NASA's Scientific Visualization Studio, CGI Moon Kit, from the LRO LROC WAC colour mosaic
(NASA/GSFC/Arizona State University). See DATA-CREDITS.md.
"""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

N = 96                        # the disc is compared at this many pixels across
INNER = 0.85                  # of the Moon's radius: nearer the limb the corona's light takes over
STEP = 3                      # degrees between the angles tried
APART = 15                    # degrees: a match this far off, or mirrored, is another match
MIN_MATCH = 0.40              # smallest correlation at the best angle
MIN_LEAD = 0.12               # ... and by how much it must beat every other angle
MAP = Path(__file__).resolve().parent / "data" / "moon_map.png"


@lru_cache(None)
def _map() -> np.ndarray:
    m = cv2.imdecode(np.frombuffer(MAP.read_bytes(), np.uint8), cv2.IMREAD_GRAYSCALE).astype(np.float32)
    return np.hstack([m[:, -2:], m, m[:, :2]])               # wraps round at longitude 180


def face(n: int, lon: float = 0.0, lat: float = 0.0, angle: float = 0.0, mirrored: bool = False) -> np.ndarray:
    """The Moon's disc n pixels across, as brightness 0 to 255: its centre at selenographic longitude `lon`
    and latitude `lat` (the libration), its north `angle` degrees clockwise from up. Outside the disc: 0."""
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    x, y = (xx - (n - 1) / 2) / (n / 2), -(yy - (n - 1) / 2) / (n / 2)
    if mirrored:
        x = -x
    a = math.radians(angle)
    x, y = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
    rr = x * x + y * y
    z = np.sqrt(np.clip(1 - rr, 0, 1))
    b = math.radians(lat)
    la = np.degrees(np.arcsin(np.clip(y * math.cos(b) + z * math.sin(b), -1, 1)))
    lo = np.degrees(np.arctan2(x, z * math.cos(b) - y * math.sin(b))) + lon
    out = cv2.remap(_map(), ((lo + 180) % 360 + 1.5).astype(np.float32), np.clip(89.5 - la, 0, 179).astype(np.float32),
                    cv2.INTER_LINEAR)
    return np.where(rr <= 1, out, 0).astype(np.float32)


@lru_cache(None)
def _glow() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The disc's inner part, and the scattered light's shapes there with their least-squares inverse: the
    same model earthshine_layer takes out of the stack (a radial profile and three angular harmonics)."""
    yy, xx = np.mgrid[0:N, 0:N]
    u, v = (xx - (N - 1) / 2) / (N / 2), (yy - (N - 1) / 2) / (N / 2)
    rho, th = np.hypot(u, v), np.arctan2(v, u)
    w = rho < INNER
    cols = [rho ** p for p in range(5)]
    for m in (1, 2, 3):
        for q in range(3):
            cols += [np.cos(m * th) * rho ** (q + 1), np.sin(m * th) * rho ** (q + 1)]
    a = np.stack([c[w] for c in cols], -1)
    return w, a, np.linalg.pinv(a)


def _pattern(disc: np.ndarray) -> np.ndarray:
    """The structure of a disc without the scattered light, as a unit vector."""
    w, a, inv = _glow()
    v = disc[w].astype(np.float64)
    v = v - a @ (inv @ v)
    return v / max(float(np.sqrt((v * v).sum())), 1e-30)


@lru_cache(4)
def _faces(lon: float, lat: float) -> tuple[list, np.ndarray]:
    keys = [(ang, mir) for mir in (False, True) for ang in range(0, 360, STEP)]
    return keys, np.stack([_pattern(face(N, lon, lat, ang, mir)) for ang, mir in keys])


def match(disc: np.ndarray, lon: float = 0.0, lat: float = 0.0) -> dict:
    """How well a picture of the disc (square, the Moon filling it exactly) matches the Moon's map: the best
    correlation over all angles, with the angle, the best at any other angle ("next"), and whether that
    makes the Moon's surface "visible"."""
    n = disc.shape[0]
    small = cv2.resize(disc.astype(np.float32), (N, N), interpolation=cv2.INTER_AREA if n > N else cv2.INTER_LINEAR)
    keys, faces = _faces(round(lon, 1), round(lat, 1))
    c = faces @ _pattern(small)
    i = int(np.argmax(c))
    ang, mir = keys[i]
    other = [c[j] for j, (a, m) in enumerate(keys) if m != mir or min(abs(a - ang), 360 - abs(a - ang)) > APART]
    best, nxt = float(c[i]), float(max(other))
    return {"correlation": round(best, 3), "next": round(nxt, 3), "north_deg": ang, "mirrored": mir,
            "visible": bool(best >= MIN_MATCH and best - nxt >= MIN_LEAD)}
