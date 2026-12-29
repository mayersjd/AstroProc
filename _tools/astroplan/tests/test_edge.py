"""The Moon's real edge in the eclipse plans (astroplan/edge.py): against the 2024 eclipse as it was photographed,
and at the limits of the path, where the edges disagree. The rule that matters: the plan never says to take the
eclipse glasses off while any of the Sun can show, by the real edge or by a smooth one."""
import datetime as dt
import sys
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import astroplan  # noqa: E402,F401  (finds astrocore)
from astroplan import edge as E, eclipses as EC, shoot as SH  # noqa: E402
from astroplan.config import DEFAULTS  # noqa: E402
from astrocore import lunarlimb as LL, sunmoon as SM  # noqa: E402

UTC = dt.timezone.utc
DAY24, DAY27, DAY23 = dt.date(2024, 4, 8), dt.date(2027, 8, 2), dt.date(2023, 10, 14)
CADIZ = (36.527, -6.289)
# along the meridian of Dallas, close to the limits of 2024's path; and south of Luxor in 2027
ONLY_SMOOTH = (DAY24, 33.39, -96.797)       # 58 s of totality for a smooth Moon, sunlight in a valley all the time
ONLY_REAL = (DAY24, 30.9962, -96.797)       # none for a smooth Moon, 22 s with the real edge
SHORT = (DAY27, 24.419, 32.64)              # 29 s for a smooth Moon, 17 s with the real edge


@lru_cache
def _lc(day, lat, lon):
    return SM.local_circumstances(dt.datetime(day.year, day.month, day.day, tzinfo=UTC), lat, lon)


@lru_cache
def _plan(day, lat, lon):
    return SH.make_plan(day, {"lat": lat, "lon": lon, "h": 0.0}, 8.0, 100, "test", dict(DEFAULTS["shoot"]), UTC)


def _step(plan, words):
    return next((s for s in plan.steps if words in s.action), None)


def test_2024_as_photographed():
    """SunSketcher's phones photographed the 2024 eclipse all along the path. Against times worked out for a round
    Moon, second contact came 0.4 to 1.0 s early on average and third contact 2.0 to 2.1 s (Emslie et al. 2026,
    table 3; their predictions are good to about 1 s). The real edge gives the same shift."""
    path = [(28.708, -100.499), (31.2, -98.4), (35.2, -93.5), (37.73, -89.22), (39.657, -85.960), (42.13, -80.09),
            (44.5, -73.2), (45.9, -69.5)]
    off = []
    for lat, lon in path:
        lc = _lc(DAY24, lat, lon)
        e = E.contacts(lc, lat, lon)
        assert e.kind == "real"
        off.append([(e.c2 - lc["C2"]).total_seconds(), (e.c3 - lc["C3"]).total_seconds()])
    c2, c3 = np.mean(off, axis=0)
    assert c2 == pytest.approx(-0.6, abs=0.8) and c3 == pytest.approx(-2.0, abs=0.8)


def test_cadiz_2027_has_the_glasses_back_on_in_time():
    """With a smooth Moon's third contact, the plan had the glasses back on about 7 s after the Sun was back."""
    p = _plan(DAY27, *CADIZ)
    assert p.moon_edge == "real" and p.eclipse_type == "total"
    assert 6 < (p.contacts_smooth["C3"] - p.contacts["C3"]).total_seconds() < 8
    on = _step(p, "GLASSES BACK ON")
    assert 5 <= (p.contacts["C3"] - on.t).total_seconds() < 6
    assert _step(p, "FILTER BACK ON").t == p.contacts["C3"] + dt.timedelta(seconds=15)
    assert p.contacts["C2"] <= _step(p, "glasses off, look").t
    assert any("with the Moon's real edge" in f for f in p.facts) and any("6.9 s sooner" in f for f in p.facts)


@pytest.mark.parametrize("day, lat, lon", [(DAY27, *CADIZ), (DAY27, 25.687, 32.64), (DAY24, 32.7767, -96.797),
                                           (DAY24, 31.0152, -96.797), ONLY_SMOOTH, ONLY_REAL, SHORT,
                                           (DAY27, 36.7407, -6.289), (DAY27, 36.7467, -6.289)])
def test_never_glasses_off_outside_totality(day, lat, lon):
    p = _plan(day, lat, lon)
    off, on = _step(p, "glasses off, look"), _step(p, "GLASSES BACK ON")
    assert (off is None) == (on is None)
    if off is None:
        text = " ".join(p.warnings)
        assert "ON THE LIMIT OF TOTALITY" in text or "too short" in text
        assert _step(p, "glasses off") is None
        return
    # what the paper says, to the second: any sunlight between those times?
    for t in (off.t.replace(microsecond=0), on.t.replace(microsecond=0) + dt.timedelta(seconds=E.EYES_S)):
        c = LL.circumstances(t, lat, lon)
        assert c["sep_deg"] <= c["sd_moon_umbral_deg"] - c["sd_sun_deg"] + 1e-6          # a smooth Moon
        assert LL.exposed(c, LL.profile(t, lat, lon)).max() <= 2e-6                      # the real edge


@pytest.mark.parametrize("day, lat, lon", [ONLY_SMOOTH, ONLY_REAL])
def test_on_the_limit_the_filter_stays_on(day, lat, lon):
    p = _plan(day, lat, lon)
    assert p.eclipse_type == "partial" and "C2" not in p.contacts and "C3" not in p.contacts
    assert all(s.filter == "on" for s in p.steps)
    assert "ON THE LIMIT OF TOTALITY" in p.warnings[0]


def test_short_totality_keeps_the_glasses_on():
    p = _plan(*SHORT)
    assert p.eclipse_type == "total" and "too short" in p.warnings[0]
    assert _step(p, "KEEP YOUR GLASSES ON") and not _step(p, "GLASSES BACK ON")


def test_ring_uses_the_real_edge_and_keeps_the_filter():
    p = _plan(DAY23, 35.0844, -106.6504)
    assert p.eclipse_type == "annular" and p.moon_edge == "real"
    assert all(s.filter == "on" for s in p.steps)
    assert p.contacts["C2"] > p.contacts_smooth["C2"] and p.contacts["C3"] < p.contacts_smooth["C3"]


def test_beads_are_where_the_plan_puts_its_burst():
    e = E.contacts(_lc(DAY27, *CADIZ), *CADIZ)
    assert 3 <= e.beads_before_s <= 20 and 3 <= e.beads_after_s <= 20
    for contact, way, s in ((e.c2, -1, e.beads_before_s), (e.c3, 1, e.beads_after_s)):
        lit = LL.exposed(LL.circumstances(contact + dt.timedelta(seconds=way * s), *CADIZ),
                         LL.profile(contact, *CADIZ)) > 0
        assert E._spots(lit) >= E.BEAD_SPOTS and lit.mean() * 360 <= E.BEAD_ARC_DEG
    burst = _step(_plan(DAY27, *CADIZ), "burst until totality")
    assert (e.c2 - burst.t).total_seconds() == pytest.approx(e.beads_before_s + SH.BURST_LEAD_S)


def test_spots():
    assert E._spots(np.array([0, 1, 1, 0, 1, 0], bool)) == 2
    assert E._spots(np.array([1, 0, 0, 1], bool)) == 1          # round the end
    assert E._spots(np.zeros(4, bool)) == 0


def test_a_smooth_moon_outside_the_years_of_the_edge(monkeypatch):
    monkeypatch.setattr(E, "covered", lambda t: False)
    p = SH.make_plan(DAY27, {"lat": CADIZ[0], "lon": CADIZ[1], "h": 0.0}, 8.0, 100, "test", dict(DEFAULTS["shoot"]),
                     ZoneInfo("Europe/Madrid"))
    assert p.moon_edge == "smooth" and not p.contacts_smooth
    assert any("for a smooth Moon" in w for w in p.warnings)
    assert E.EYES_S <= (p.contacts["C3"] - _step(p, "GLASSES BACK ON").t).total_seconds() < E.EYES_S + 1


def test_covered():
    assert E.covered(dt.datetime(2027, 8, 2, 10, tzinfo=UTC))
    assert not E.covered(dt.datetime(2063, 8, 24, 1, tzinfo=UTC))


def _listed(lat, lon, day=DAY24):
    """An eclipse as the list has it before the real edge, from the offline positions."""
    lc = _lc(day, lat, lon)
    times = {k: lc[k] for k in ("C1", "C2", "C3", "C4") if lc[k]}
    mins = (lc["C3"] - lc["C2"]).total_seconds() / 60 if lc["C2"] else None
    return {"type": lc["type"], "greatest": lc["max"], "times": times, "magnitude": lc["magnitude"],
            "obscuration": lc["obscuration"], "duration_min": mins, "visible": True,
            "local": {"greatest": {"sun_alt": 50.0}}}


def test_the_list_of_eclipses_has_the_real_length():
    loc = _listed(32.7767, -96.797)
    before = loc["duration_min"]
    EC._real_edge(loc, 32.7767, -96.797, 131.0)
    assert loc["moon_edge"] == "real" and loc["duration_min"] < before
    line = EC._describe_solar({"type": "total", "greatest": loc["greatest"], "local": loc}, UTC)
    assert "totality 3 min 4" in line
    edge = _listed(*ONLY_SMOOTH[1:])
    EC._real_edge(edge, *ONLY_SMOOTH[1:], 0.0)
    assert edge["moon_edge"] == "smooth"
    assert "decide whether there is any totality" in EC._describe_solar(
        {"type": "total", "greatest": edge["greatest"], "local": edge}, UTC)
    far = _listed(40.7128, -74.0060)
    EC._real_edge(far, 40.7128, -74.0060, 0.0)
    assert "edge_note" not in far and far["duration_min"] is None
