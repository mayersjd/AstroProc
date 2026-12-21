"""Small discs (#318, a short lens), the pieces: how much blur the disc fits use, how large the composites draw
a small disc, and a camera drift kept only when it stands out of the Moon directions' scatter. The whole
composite with a 60 px Sun is composite_check.py --small.

Run from the repository root:  python tests/small_disc_check.py
"""
from __future__ import annotations

import datetime as dt
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import eclipseproc  # noqa: E402,F401  (finds astrocore)
from eclipseproc import composite as C  # noqa: E402


def main() -> int:
    # blur: as before on a large disc, at most a tenth of a small disc's radius
    assert C.smoothings(115) == (1.5, 3.0, 5.0), C.smoothings(115)
    assert C.smoothings(30) == (1.5, 3.0) and C.smoothings(15) == (1.5,) and C.smoothings(6) == (1.0,)
    # drawn size: composite.disk_radius_px unless that enlarges the disc more than 2.5 times (60 px at least)
    assert C.display_radius(200, 115) == 200 and C.display_radius(200, 40) == 100
    assert C.display_radius(200, 14) == 60 and C.display_radius(50, 14) == 50
    # the camera angle: a drift kept only when it is at least twice its standard error
    t0 = dt.datetime(2024, 4, 8, 17, 0, tzinfo=dt.timezone.utc)

    def phases(drift, noise):
        out = []
        for k, (h, n) in enumerate(zip((0.0, 0.5, 1.0, 1.5), noise, strict=True)):
            psi = math.radians(30 + drift * h + n)
            pa = math.radians(40 + 20 * k)                       # where the Moon is on the sky
            sx, sy = -math.sin(pa), math.cos(pa)                 # display: east left, y up
            a = math.atan2(sy, sx) + psi                          # in the picture, y up
            out.append({"t_utc": t0 + dt.timedelta(hours=h), "pa_sky": 40 + 20 * k,
                        "moon_vec": (math.cos(a), -math.sin(a))})
        return out
    steady = C._fit_angle(phases(0.6, (0.8, -0.9, 0.7, -0.6)), False)
    assert steady["drift_deg_per_h"] == 0.0 and abs(steady["psi0_deg"] - 30.45) < 0.5, steady
    turning = C._fit_angle(phases(3.0, (0.05, -0.04, 0.03, -0.05)), False)
    assert abs(turning["drift_deg_per_h"] - 3.0) < 0.2 and abs(turning["psi0_deg"] - 30) < 0.2, turning
    print("small disc check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
