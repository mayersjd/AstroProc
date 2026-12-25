"""Jupiter's four large moons and their shadows, offline: where each stands beside or on the disc at a moment, and
whether it is in front of the planet, behind it or in its shadow.

The theory is L1.2 by V. Lainey, L. Duriez and A. Vienne (IMCCE), as Don Cross's Astronomy Engine has it (MIT
licence, data/ASTRONOMY-ENGINE-LICENSE.txt). Against JPL Horizons, 2000 to 2035, a moon comes within 0.05 arcsec plus
0.15 % of the size of its orbit, 0.8 arcsec at worst (tests/test_jupitermoons.py); the disc is 30 to 50 arcsec
across. Much of that is astrocore.planets' direction to Jupiter, which is a few arcminutes off and so tilts the view
of the orbits a little, not the theory.

  at(t)    the moons, their shadows on the disc and the disc's size, for the Earth's centre: seen from anywhere
           on the Earth, a moon moves by less than 0.01 arcsec against the planet

Offsets are in arcseconds from the disc's middle, x toward celestial east and y toward north (J2000).
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass

import numpy as np

from . import planets

NAMES = ("Io", "Europa", "Ganymede", "Callisto")
RADIUS_KM = {"Io": 1821.5, "Europa": 1560.8, "Ganymede": 2631.2, "Callisto": 2410.3}
EQUATOR_KM = planets.EQ_DIAMETER_KM["Jupiter"] / 2
BESIDE, IN_FRONT, BEHIND, IN_SHADOW = "beside", "in front", "behind", "in shadow"

# L1.2's terms: mu (au^3/day^2), the mean longitude's constant and rate, and the series (amplitude, phase, frequency per day)
# for the semi-major axis, the mean longitude, the eccentricity's and the inclination's vectors
MODEL = {
    "Io": {"mu": 2.82489428433814e-07, "al": (1.446213296021224, 3.5515522861824),
           "a": ((0.0028210960212903, 0.0, 0.0),),
           "l": ((-0.0001925258348666, 4.9369589722645, 0.01358483658305),
                (-9.70803596076e-05, 4.3188796477322, 0.01303413843243),
                (-8.988174165e-05, 1.9080016428617, 0.00305064867158),
                (-5.53101050262e-05, 1.4936156681569, 0.01293892891155),),
           "z": ((0.0041510849668155, 4.089939635545, -0.01290686414666),
                (0.0006260521444113, 1.446188898627, 3.5515522949802),
                (3.52747346169e-05, 2.1256287034578, 0.00012727416567),),
           "zeta": ((0.0003142172466014, 2.7964219722923, -0.002315096098),
                   (9.04169207946e-05, 1.0477061879627, -0.00056920638196),)},
    "Europa": {"mu": 2.82483274392893e-07, "al": (-0.3735263437471362, 1.76932271112347),
           "a": ((0.0044871037804314, 0.0, 0.0),
                (4.324367498e-07, 1.819645606291, 1.7822295777568),),
           "l": ((0.0008576433172936, 4.3188693178264, 0.01303413830805),
                (0.0004549582875086, 1.4936531751079, 0.01293892881962),
                (0.0003248939825174, 1.8196494533458, 1.7822295777568),
                (-0.0003074250079334, 4.9377037005911, 0.01358483286724),
                (0.0001982386144784, 1.907986905476, 0.00305101212869),
                (0.0001834063551804, 2.1402853388529, 0.00145009789338),
                (-0.0001434383188452, 5.622214036663, 0.89111478887838),
                (-7.71939140944e-05, 4.300272437235, 2.6733443704266),),
           "z": ((-0.0093589104136341, 4.0899396509039, -0.01290686414666),
                (0.0002988994545555, 5.9097265185595, 1.7693227079462),
                (0.000213903639035, 2.1256289300016, 0.00012727418407),
                (0.0001980963564781, 2.743516829265, 0.00067797343009),
                (0.0001210388158965, 5.5839943711203, 3.20566149e-05),
                (8.37042048393e-05, 1.6094538368039, -0.90402165808846),
                (8.23525166369e-05, 1.4461887708689, 3.5515522949802),),
           "zeta": ((0.0040404917832303, 1.0477063169425, -0.0005692064054),
                   (0.0002200421034564, 3.3368857864364, -0.00012491307307),
                   (0.0001662544744719, 2.4134862374711, 0.0),
                   (5.90282470983e-05, 5.9719930968366, -3.056160225e-05),)},
    "Ganymede": {"mu": 2.82498184184723e-07, "al": (0.2874089391143348, 0.878207923589328),
           "a": ((0.0071566594572575, 0.0, 0.0),
                (1.393029911e-06, 1.1586745884981, 2.6733443704266),),
           "l": ((0.0002310797886226, 2.1402987195942, 0.00145009784384),
                (-0.0001828635964118, 4.3188672736968, 0.01303413828263),
                (0.0001512378778204, 4.9373102372298, 0.01358483481252),
                (-0.0001163720969778, 4.300265986149, 2.6733443704266),
                (-9.55478069846e-05, 1.4936612842567, 0.01293892879857),
                (8.15246854464e-05, 5.6222137132535, 0.89111478887838),
                (-8.01219679602e-05, 1.2995922951532, 1.0034433456729),
                (-6.07017260182e-05, 0.64978769669238, 0.50172167043264),),
           "z": ((0.0014289811307319, 2.1256295942739, 0.00012727413029),
                (0.000771093122676, 5.5836330003496, 3.20643411e-05),
                (0.0005925911780766, 4.0899396636448, -0.01290686414666),
                (0.0002045597496146, 5.2713683670372, -0.12523544076106),
                (0.0001785118648258, 0.28743156721063, 0.8782079244252),
                (0.0001131999784893, 1.4462127277818, 3.5515522949802),
                (-6.5877816921e-05, 2.2702423990985, -1.7951364394537),
                (4.97058888328e-05, 5.9096792204858, 1.7693227129285),),
           "zeta": ((0.0015932721570848, 3.3368862796665, -0.00012491307058),
                   (0.0008533093128905, 2.4133881688166, 0.0),
                   (0.0003513347911037, 5.9720789850127, -3.056101771e-05),
                   (-0.0001441929255483, 1.0477061764435, -0.00056920632124),)},
    "Callisto": {"mu": 2.82492144889909e-07, "al": (-0.3620341291375704, 0.376486233433828),
           "a": ((0.0125879701715314, 0.0, 0.0),
                (3.595204947e-06, 0.64965776007116, 0.50172168165034),
                (2.7580210652e-06, 1.808423578151, 3.1750660413359),),
           "l": ((0.0005586040123824, 2.1404207189815, 0.00145009793231),
                (-0.0003805813868176, 2.7358844897853, 2.972965062e-05),
                (0.0002205152863262, 0.649796525964, 0.5017216724358),
                (0.0001877895151158, 1.8084787604005, 3.1750660413359),
                (7.66916975242e-05, 6.2720114319755, 1.3928364636651),
                (7.47056855106e-05, 1.2995916202344, 1.0034433456729),),
           "z": ((0.0073755808467977, 5.5836071576084, 3.206509914e-05),
                (0.0002065924169942, 5.9209831565786, 0.37648624194703),
                (0.0001589869764021, 0.28744006242623, 0.8782079244252),
                (-0.0001561131605348, 2.1257397865089, 0.00012727441285),
                (0.0001486043380971, 1.4462134301023, 3.5515522949802),
                (6.35073108731e-05, 5.9096803285954, 1.7693227129285),
                (5.99351698525e-05, 4.1125517584798, -2.7985797954589),
                (5.40660842731e-05, 5.5390350845569, 0.00286834082283),
                (-4.89596900866e-05, 4.6218149483338, -0.62695712529519),),
           "zeta": ((0.0038422977898495, 2.4133922085557, 0.0),
                   (0.0022453891791894, 5.9721736773277, -3.056125525e-05),
                   (-0.0002604479450559, 3.3368746306409, -0.00012491309972),
                   (3.3211214323e-05, 5.5604137742337, 0.00290037688507),)},
}
# from Jupiter's equator to the Earth's (J2000): the rows are the images of the axes
TO_EQUATOR = np.array([[0.999432765338654, -0.0336771074697641, 0.0],
                       [0.0303959428906285, 0.902057912352809, 0.430543388542295],
                       [-0.0144994559663353, -0.430299169409101, 0.902569881273754]]).T
DAYS_1950_TO_J2000 = 18262.5


def _sum(series, t: float, fn) -> float:
    return sum(a * fn(p + t * f) for a, p, f in series)


def jovicentric(name: str, days: float) -> np.ndarray:
    """A moon's place against Jupiter's middle in au (the Earth's equator, J2000), `days` of Terrestrial Time after J2000."""
    m, t = MODEL[name], days + DAYS_1950_TO_J2000
    a = _sum(m["a"], t, math.cos)
    lon = (m["al"][0] + t * m["al"][1] + _sum(m["l"], t, math.sin)) % (2 * math.pi)
    k, h = _sum(m["z"], t, math.cos), _sum(m["z"], t, math.sin)
    q, p = _sum(m["zeta"], t, math.cos), _sum(m["zeta"], t, math.sin)
    e = lon + k * math.sin(lon) - h * math.cos(lon)                          # Kepler's equation for a small eccentricity
    for _ in range(20):
        c, s = math.cos(e), math.sin(e)
        d = (lon - e + k * s - h * c) / (1 - k * c - h * s)
        e += d
        if abs(d) < 1e-12:
            break
    c, s = math.cos(e), math.sin(e)
    dl, psi = h * c - k * s, 1 / (1 + math.sqrt(1 - k * k - h * h))
    x, y = a * (c - k - psi * h * dl), a * (s - h + psi * k * dl)
    v = np.array([x * (1 - 2 * p * p) + y * 2 * p * q, x * 2 * p * q + y * (1 - 2 * q * q),
                  (q * y - x * p) * 2 * math.sqrt(1 - q * q - p * p)])
    return TO_EQUATOR @ v


@dataclass(frozen=True)
class Moon:
    name: str
    x: float                                # arcsec east and north of the disc's middle
    y: float
    state: str                              # BESIDE, IN_FRONT, BEHIND or IN_SHADOW (eclipsed, beside the disc)
    radius: float                           # arcsec
    shadow: tuple[float, float] | None      # where its shadow falls on the disc's near side (arcsec), if it does


@dataclass(frozen=True)
class View:
    moons: tuple[Moon, ...]
    equator: float                          # the disc's equatorial radius, arcsec
    pole_deg: float                         # position angle of Jupiter's north pole, from north through east
    distance_au: float


def _hit(origin, direction, pole) -> float | None:
    """How far along `direction` (a unit vector) from `origin` a line first meets Jupiter's flattened globe
    (negative: behind the origin), in equatorial radii; None when it misses."""
    stretch = 1 / planets.POLAR_RATIO["Jupiter"] - 1                         # the globe made round: stretched along its pole
    o, d = (v + stretch * np.dot(v, pole) * pole for v in (origin, direction))
    a, b, c = np.dot(d, d), np.dot(o, d), np.dot(o, o) - 1
    root = b * b - a * c
    return None if root < 0 else float((-b - math.sqrt(root)) / a)


def at(t: dt.datetime) -> View:
    """Jupiter's moons as seen at time t (aware, or UTC)."""
    days = planets.jd(t) - 2451545.0
    earth = planets.equatorial(planets.helio("Earth", days / 36525))
    lt = 0.0
    for _ in range(4):                                                       # the light left Jupiter earlier
        sun_to_jupiter = planets.equatorial(planets.helio("Jupiter", (days - lt) / 36525))
        to_jupiter = sun_to_jupiter - earth
        distance = float(np.linalg.norm(to_jupiter))
        lt = distance * planets.LIGHT_DAYS_PER_AU
    away, sunward = to_jupiter / distance, -sun_to_jupiter / np.linalg.norm(sun_to_jupiter)
    ra, de = math.atan2(away[1], away[0]), math.asin(away[2])
    east = np.array([-math.sin(ra), math.cos(ra), 0.0])
    north = np.array([-math.sin(de) * math.cos(ra), -math.sin(de) * math.sin(ra), math.cos(de)])
    p_ra, p_de = (math.radians(v) for v in planets.POLES["Jupiter"][:2])
    pole = np.array([math.cos(p_de) * math.cos(p_ra), math.cos(p_de) * math.sin(p_ra), math.sin(p_de)])
    unit = EQUATOR_KM / planets.AU_KM                                        # an equatorial radius in au
    arcsec = planets.ARCSEC_PER_RAD
    out = []
    when = days - lt + planets.TT_MINUS_UTC_S / 86400
    for name in NAMES:
        depth = 0.0
        for _ in range(3):                                                   # a moon beyond the planet: its light is older still
            v = jovicentric(name, when - depth * planets.LIGHT_DAYS_PER_AU)
            depth = float(np.dot(v, away))
        m = v / unit
        seen, lit = _hit(m, away, pole), _hit(m, -sunward, pole)
        shadow = None
        if seen is not None:
            state = IN_FRONT if seen > 0 else BEHIND
        else:
            state = IN_SHADOW if lit is not None and lit < 0 else BESIDE
        if lit is not None and lit > 0:
            s = m - lit * sunward
            flat = 1 / planets.POLAR_RATIO["Jupiter"] ** 2 - 1
            if np.dot(s + flat * np.dot(s, pole) * pole, away) < 0:          # on the side that faces us
                shadow = tuple(float(np.dot(s, u) * unit / distance * arcsec) for u in (east, north))
        k = arcsec / (distance + depth)
        out.append(Moon(name, float(np.dot(v, east) * k), float(np.dot(v, north) * k), state,
                        RADIUS_KM[name] / planets.AU_KM * k, shadow))
    return View(tuple(out), unit / distance * arcsec,
                math.degrees(math.atan2(float(np.dot(pole, east)), float(np.dot(pole, north)))) % 360, distance)
