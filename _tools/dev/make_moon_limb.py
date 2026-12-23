#!/usr/bin/env python3
"""Make the data of astrocore/lunarlimb.py.

  python dev/make_moon_limb.py LDEM_16.IMG      moon_limb.xz, from NASA's LOLA elevation map
  python dev/make_moon_limb.py --positions      eclipse_moon.csv, from JPL Horizons (needs the internet)

The map (33 MB, 16 pixels per degree, public domain) is at
https://imbrium.mit.edu/DATA/LOLA_GDR/CYLINDRICAL/IMG/LDEM_16.IMG. Only the strip that can be on the Moon's
limb during a solar eclipse is kept (astrocore/lunarlimb.py), in steps of 20 m.

eclipse_moon.csv holds, for the middle of every solar eclipse from 1980 to 2060, how far JPL Horizons puts the Moon
from where sunmoon does, both relative to the Sun (arcseconds east and north, from the Earth's centre).
"""
from __future__ import annotations

import datetime as dt
import math
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "astrocore"))
from astrocore import lunarlimb  # noqa: E402
from astrocore import sunmoon as sm  # noqa: E402

SCALE_M = 0.5               # metres per count (LDEM_16.LBL: SCALING_FACTOR)


YEARS = (1980, 2060)


def eclipses() -> list[dt.datetime]:
    """The middle of every solar eclipse in YEARS, to the minute: each new Moon tried in turn."""
    new, month = dt.datetime(2000, 1, 6, 18, 14, tzinfo=dt.timezone.utc), 29.530588853
    k0, k1 = (round((dt.datetime(y, 1, 1, tzinfo=dt.timezone.utc) - new).days / month) for y in (YEARS[0], YEARS[1] + 1))
    out = []
    for k in range(k0, k1 + 1):
        e = sm.solar_eclipse(new + dt.timedelta(days=k * month, hours=-18), hours=36)     # within 14 h of the mean
        if e["type"] and YEARS[0] <= e["max"].year <= YEARS[1]:
            out.append(e["max"].replace(second=0, microsecond=0))
    return out


def horizons(body: int, times: list[dt.datetime]) -> list[tuple[float, float]]:
    """Apparent right ascension and declination (degrees), geocentric."""
    q = {"format": "text", "COMMAND": f"'{body}'", "OBJ_DATA": "NO", "MAKE_EPHEM": "YES", "EPHEM_TYPE": "OBSERVER",
         "CENTER": "'500@399'", "TLIST": " ".join(f"'{sm.julian_day(t):.6f}'" for t in times), "QUANTITIES": "'2'",
         "ANG_FORMAT": "DEG", "EXTRA_PREC": "YES", "CSV_FORMAT": "YES"}
    url = "https://ssd.jpl.nasa.gov/api/horizons.api?" + urllib.parse.urlencode(q)
    with urllib.request.urlopen(url, timeout=60) as r:
        text = r.read().decode()
    rows = text.split("$$SOE")[1].split("$$EOE")[0].strip().splitlines()
    return [(float(c[3]), float(c[4])) for c in (x.split(",") for x in rows)]


def positions() -> int:
    times, lines = eclipses(), []
    for k in range(0, len(times), 30):
        part = times[k:k + 30]
        for t, s, m in zip(part, horizons(10, part), horizons(301, part), strict=True):
            g = sm.geocentric(t)
            cd = math.cos(math.radians(m[1]))
            e = ((m[0] - s[0]) - (g["moon"][0] - g["sun"][0]) + 180) % 360 - 180
            n = (m[1] - s[1]) - (g["moon"][1] - g["sun"][1])
            lines.append(f"{t.isoformat(timespec='minutes')},{e * cd * 3600:.2f},{n * 3600:.2f}")
    head = "# middle of the eclipse (UTC), arcseconds east, arcseconds north; dev/make_moon_limb.py --positions\n"
    lunarlimb.POSITIONS.write_text(head + "\n".join(lines) + "\n", encoding="ascii", newline="\n")
    print(f"{lunarlimb.POSITIONS.name}: {len(lines)} eclipses")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    if argv[0] == "--positions":
        return positions()
    dn = np.fromfile(argv[0], "<i2")
    if dn.size != 2880 * 5760:
        print(f"{argv[0]}: not LDEM_16.IMG ({dn.size} samples, expected {2880 * 5760})")
        return 2
    blob = lunarlimb.encode(dn.reshape(2880, 5760).astype(np.float32) * SCALE_M)
    lunarlimb.DATA.write_bytes(blob)
    print(f"{lunarlimb.DATA.name}: {len(blob) / 1e6:.2f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
