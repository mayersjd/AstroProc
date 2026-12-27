"""Light curves of filters and cameras (#1284)."""
import json
import math

import pytest

from astrocore import curves as C
from astrocore import gear

DATA = json.loads((C.DATA / "light_curves.json").read_text(encoding="utf-8"))
NEBULA, LAMPS = C.NEBULA_LINES.values(), [n for nms in C.LAMP_LINES.values() for n in nms]


def listed(name):
    return gear.from_database("filters", name)


# the charts mark these lines themselves: a light-pollution filter passes the nebulae's and blocks the lamps'
@pytest.mark.parametrize("key", ["optolong-l-pro", "optolong-cls", "optolong-cls-ccd", "optolong-uhc",
                                 "astronomik-cls", "astronomik-cls-ccd", "astronomik-uhc", "astronomik-uhc-e"])
def test_a_chart_passes_the_nebula_lines_and_blocks_the_lamps(key):
    c = C.filter_curve({"name": "x", "curve": key})
    assert all(c.at(n) > 0.85 for n in NEBULA), key
    assert all(c.at(n) < 0.12 for n in LAMPS), key


def test_dual_band_from_its_chart():
    c = C.filter_curve({"name": "x", "curve": "optolong-l-enhance"})
    assert min(c.at(486.13), c.at(500.68), c.at(656.28)) > 0.8 and max(c.at(n) for n in LAMPS) < 0.02
    assert c.at(671.64) < 0.02 and c.at(400) == 0


def test_every_chart_is_whole_and_says_where_it_is_from():
    for key, f in DATA["filters"].items():
        assert f["source"].startswith("https://") and f["how"], key
        assert all(0 <= p <= 100 for p in f["percent"]) and max(f["percent"]) > 85, key
        assert f["from_nm"] <= 460 and f["from_nm"] + len(f["percent"]) > 695, key


def test_worked_out_bands():
    c = C.filter_curve({"name": "Ha", "kind": "h-alpha", "centre_nm": 656.3, "bandwidth_nm": 7.0})
    assert c.at(656.3) == pytest.approx(C.PEAK) and c.at(656.3 + 3.5) == pytest.approx(C.PEAK / 2)
    assert c.at(589) < 0.001 and "worked out" in c.how and "assumed" in c.how
    two = C.filter_curve(listed('Antlia ALP-T Ha/OIII 5 nm 1.25"'))
    assert two.at(656.3) == pytest.approx(0.90, abs=0.001) and two.at(500.7) == pytest.approx(0.82, abs=0.001)
    assert "assumed" not in two.how


def test_a_worked_out_band_passes_as_much_as_the_makers_chart():
    """The H-alpha band of the L-eNhance, 10 nm wide by its maker, worked out and as its chart draws it."""
    chart = C.filter_curve({"name": "x", "curve": "optolong-l-enhance"})
    made = C.filter_curve({"name": "x", "bands_nm": [[656.3, 10, 0.93]]})
    a, b = (sum(c.at(n) for n in range(630, 685)) for c in (chart, made))
    assert b == pytest.approx(a, rel=0.15)


def test_no_curve_is_said_not_guessed():
    assert C.filter_curve({"name": "Mystery filter", "kind": "light-pollution"}) is None
    assert C.filter_curve({"name": "x", "bands_nm": [[656.3]]}) is None
    assert C.filter_curve({"name": "x", "curve": "no such curve"}) is None


def test_an_entry_from_before_curves_is_found_by_its_name():
    old = {"name": 'Optolong L-Pro 1.25"', "kind": "light-pollution"}
    assert C.filter_curve(old).at(589.3) < 0.05
    assert C.filter_curve({**old, "name": 'Optolong L-Pro 1.25" (2)'}).source == C.filter_curve(old).source


def test_neutral_density_is_flat():
    c = C.filter_curve({"name": "ND", "kind": "nd", "od": 0.9})
    assert c.at(400) == c.at(700) == pytest.approx(10 ** -0.9)


def test_every_curve_the_gear_list_names_is_there():
    for f in C._built_in()["filters"].values():
        if f.get("curve"):
            assert f["curve"] in DATA["filters"], f["name"]
        if f.get("bands_nm"):
            assert C.filter_curve(f) is not None, f["name"]
    assert set(DATA["cameras"]) <= set(C._built_in()["cameras"])


def test_one_filter_in_several_sizes_has_one_curve():
    """The sizes share a curve by its key, and every curve is used."""
    filters = C._built_in()["filters"]
    for what in ("Optolong L-Pro", "Optolong CLS", "Astronomik CLS", "Astronomik UHC", "Optolong L-eNhance"):
        sizes = [filters[n] for n in (f'{what} 1.25"', f'{what} 2"', f"{what} Canon EOS clip") if n in filters]
        assert len(sizes) >= 2 and len({f["curve"] for f in sizes}) == 1, what
        assert len({f["size"] for f in sizes}) == len(sizes), what
    assert {f["curve"] for f in filters.values() if f.get("curve")} == set(DATA["filters"])


def test_narrowband_filters_can_be_worked_out():
    """Each says its bands, or that it has no numbers: a new entry isn't left without a curve by oversight."""
    for f in C._built_in()["filters"].values():
        if f["kind"] == "narrowband" and C.filter_curve(f) is None:
            assert "no curve" in f.get("note", ""), f["name"]


def test_cameras_measured_typical_and_none():
    m = C.camera_response("Canon EOS 600D")
    assert m.measured and m.how == "measured" and max(m.green) == 1.0
    t = C.camera_response("Canon EOS 20D")
    assert not t.measured and t.how.startswith("typical")
    # the colours are in their places: blue, green and red peak in this order
    peak = [t.from_nm + t.step_nm * getattr(t, c).index(max(getattr(t, c)))
            for c in ("blue", "green", "red")]
    assert 440 <= peak[0] <= 480 and 510 <= peak[1] <= 550 and 580 <= peak[2] <= 620
    assert "deepest red" in C.camera_response("ZWO ASI533MC Pro").how
    assert C.camera_response("Canon EOS 60Da") is None and C.camera_response("ZWO ASI1600MM Pro", colour=False) is None


def test_the_typical_curve_is_close_to_a_measured_camera():
    """What a filter leaves of white light, by the typical Canon curve and by each measured Canon's own."""
    lp = [C.filter_curve(listed('Optolong L-Pro 1.25"'))]
    typ = C.passed(lambda nm: 1.0, C.camera_response("Canon EOS 20D"), lp)
    for name in (n for n in DATA["cameras"] if n.startswith("Canon")):
        own = C.passed(lambda nm: 1.0, C.camera_response(name), lp)
        assert all(abs(a - b) < 0.05 for a, b in zip(typ, own, strict=True)), (name, typ, own)


def test_recorded_light():
    r = C.camera_response("Canon EOS 600D")
    lp = [C.filter_curve(listed('Optolong L-Pro 1.25"'))]
    assert C.recorded([(656.28, 1.0)], r).rgb == pytest.approx(r.at(656.28))
    assert C.recorded([(656.28, 1.0), (589.0, 5.0)], r, lp).rgb[0] == pytest.approx(
        sum(s * lp[0].at(n) * r.at(n)[0] for n, s in ((656.28, 1.0), (589.0, 5.0))))
    ha, na, star = (C.passed(s, r, lp)[0] for s in ([(656.28, 1.0)], [(589.0, 1.0)], lambda nm: 1.0))
    assert ha > 0.9 and na < 0.05 and na < star < ha
    # two filters multiply; a curve that ends early leaves its light out and says so
    nd = C.filter_curve({"name": "ND", "kind": "nd", "transmission": 0.5})
    assert C.passed([(656.28, 1.0)], r, [*lp, nd])[0] == pytest.approx(ha / 2)
    cls = [C.filter_curve({"name": "CLS", "curve": "optolong-cls"})]
    assert 0.97 < C.recorded(lambda nm: 1.0, r, cls).covered < 1 and C.recorded(lambda nm: 1.0, r).covered == 1
    assert C.passed([(300.0, 1.0)], r, lp) == (None, None, None)


def test_the_gear_file_takes_the_new_fields():
    g = {"version": 1, "filters": [{"name": "a", "curve": "optolong-uhc", "bands_nm": [[656.3, 7], [500.7, 7, 0.9]]}]}
    assert gear.file_problems(g) == {"errors": [], "unknown": []}
    g["filters"][0]["bands_nm"] = [[656.3]]
    assert "a list of bands" in gear.file_problems(g)["errors"][0]


def test_wavelength_lines_are_in_order_and_visible():
    assert all(380 < n < 720 and math.isfinite(n) for n in [*NEBULA, *LAMPS])
