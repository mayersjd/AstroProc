"""What a chart labels besides the NGC, IC and Messier objects (astrocore.fieldobjects): each kind at its known
place on a synthetic picture with sky coordinates. No internet: VizieR's and JPL's answers are short made-up ones
in their formats."""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import urllib.error
import urllib.parse

import numpy as np
import pytest

from astrocore import chart, fieldobjects as FO, gaia, skycat
from astrocore import site as site_file
from astrocore.platesolve import WCS

UTC = dt.timezone.utc
WHEN = dt.datetime(2022, 2, 20, 1, 0, tzinfo=UTC)
HEAD = "#\n#   VizieR\n\n{names}\n{units}\n{dashes}\n{rows}\n"
TABLES = {
    # Orion: Sh2-276 (Barnard's Loop, wider than the field), Sh2-281 is M 42 itself, Sh2-278 is a faint patch
    "VII/20/catalog": ("_RAJ2000\t_DEJ2000\tSh2\tDiam\tBright",
                       ["83.0\t-3.0\t 276\t1200\t2", "83.82\t-5.39\t 281\t  60\t3", "80.2\t-8.0\t 278\t  40\t1"]),
    "VII/220A/barnard": ("_RAJ2000\t_DEJ2000\tBarn\tDiam", ["85.25\t-2.46\t 33 \t  6.0", "84.0\t-7.5\t 999\t 30.0"]),
    "VII/7A/ldn": ("_RAJ2000\t_DEJ2000\tLDN\tArea\tOpacity\tBarn",
                   ["84.5\t-7.0\t1641\t 0.785\t4\t", "84.0\t-7.5\t1642\t 0.100\t5\t999"]),
    "V/84/main": ("_RAJ2000\t_DEJ2000\tPNG\tName\tIdents",
                  ["112.262\t+13.242\t205.1+14.2\tA 21         \tA55 16,A 21,Sh 2-274", "273.3\t-32.3\t000.0-06.8\tH 1-62\tAS 290"]),
    "V/84/diam": ("PNG\toDiam", ["205.1+14.2\t 615.0", "000.0-06.8\t 0.0"]),
}
JPL = {"signature": {"version": "1.1"}, "n_second_pass": 2,
       "fields_second": ["Object name", "Astrometric RA (hh:mm:ss)", "Astrometric Dec (dd mm'ss\")", "Dist. from center RA (\")",
                         "Dist. from center Dec (\")", "Dist. from center Norm (\")", "Visual magnitude (V)", "RA rate (\"/h)",
                         "Dec rate (\"/h)"],
       "data_second_pass": [["1025 Riema (A923 PG)", "05:26:27.96", "-07 28'30.3\"", "-8.E3", "-8.E3", "1.1E4", "15.9", "2.637E+01", "5.445E+01"],
                            ["C/2020 F3 (NEOWISE)", "05:40:00.00", "-04 00'00.0\"", "0", "0", "0", "9.2", "-3.E+01", "4.E+01"]]}


class Net:
    """VizieR and JPL, answering from the tables above; `down` leaves some of them out."""

    def __init__(self, down=()):
        self.asked, self.down = [], down

    def __call__(self, url, timeout=None):
        u = urllib.parse.urlparse(url if isinstance(url, str) else url.full_url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        self.asked.append((u.netloc, q))
        if any(d in u.netloc for d in self.down):
            raise urllib.error.URLError("no internet")
        if "jpl" in u.netloc:
            return io.BytesIO(json.dumps(JPL).encode())
        names, rows = TABLES[q["-source"]]
        n = names.count("\t") + 1
        return io.BytesIO(HEAD.format(names=names, units="\t".join([" "] * n), dashes="\t".join(["---"] * n), rows="\n".join(rows)).encode())


@pytest.fixture(autouse=True)
def fresh_run(monkeypatch):
    """Each test starts as a new run does: no server known to answer or to be down."""
    monkeypatch.setattr(FO, "_FAILED", "")
    monkeypatch.setattr(gaia, "_OFFLINE", "")
    monkeypatch.setattr(gaia, "_ANSWERED", "")
    monkeypatch.setattr(gaia, "_DOWN", set())


@pytest.fixture
def net(monkeypatch):
    n = Net()
    monkeypatch.setattr("urllib.request.urlopen", n)
    return n


def _field(ra=83.0, dec=-6.0, scale=20.0, w=1500, h=1000, mirrored=False):
    s = scale / 3600
    return WCS(ra, dec, w / 2 + 0.5, h / 2 + 0.5, [[s if mirrored else -s, 0.0], [0.0, -s]]), (h, w)


def _by_name(objs):
    return {o["obj"].designation: o for o in objs}


# ---------------------------------------------------------------------------- each kind at its place
def test_every_kind_is_where_it_should_be(net, tmp_path):
    wcs, shape = _field()
    extra, notes = FO.gather(wcs, shape, FO.KINDS, tmp_path, WHEN)
    assert notes == []
    got = _by_name(FO.in_field(wcs, shape, extra))
    for name, ra, dec in (("Hatysa", 83.8583, -5.9099), ("Sh2-278", 80.2, -8.0), ("LDN 1641", 84.5, -7.0), ("B 999", 84.0, -7.5),
                          ("(1025) Riema", 81.6165, -7.4751), ("C/2020 F3 (NEOWISE)", 85.0, -4.0)):
        x, y = wcs.world2pix([[ra, dec]])[0]
        assert (got[name]["x"], got[name]["y"]) == (pytest.approx(x, abs=1.0), pytest.approx(y, abs=1.0)), name
    assert got["Sh2-278"]["maj_px"] == pytest.approx(120) and got["B 999"]["maj_px"] == pytest.approx(90)
    assert got["LDN 1641"]["maj_px"] == pytest.approx(180, abs=1)                # 0.785 square degrees: a circle 1 deg across
    assert "M 42" in got


def test_doubles_and_what_doesnt_fit_stay_out(net, tmp_path):
    wcs, shape = _field()
    got = _by_name(FO.in_field(wcs, shape, FO.gather(wcs, shape, FO.KINDS, tmp_path, WHEN)[0]))
    assert "Sh2-281" not in got                    # M 42 under another number
    assert "Sh2-276" not in got                    # Barnard's Loop: wider than the field, it would say nothing
    assert "LDN 1642" not in got                   # B 999 under another number
    assert not any(FO._skycat._sep(83, -6, o["obj"].ra, o["obj"].dec) > 10 for o in got.values())


def test_abell_and_a_mirrored_picture(net, tmp_path):
    for mirrored in (False, True):
        wcs, shape = _field(112.3, 13.2, 3.0, mirrored=mirrored)
        got = _by_name(FO.in_field(wcs, shape, FO.gather(wcs, shape, FO.KINDS, tmp_path)[0]))
        o = got["Abell 21"]
        assert o["maj_px"] == pytest.approx(615 / 3.0, abs=0.5)
        assert (o["x"] > shape[1] / 2) == (not mirrored)                       # west of the centre


def test_the_limit_keeps_the_notable(net, tmp_path):
    wcs, shape = _field()
    extra, _ = FO.gather(wcs, shape, FO.KINDS, tmp_path, WHEN)
    few = [o["obj"].designation for o in FO.in_field(wcs, shape, extra, max_objects=9)]
    assert few[0] in ("M 42", "M 43") and "(1025) Riema" in few and "Hatysa" in few and "LDN 1641" not in few


def test_each_kind_can_be_turned_off(net, tmp_path):
    wcs, shape = _field()
    for kind in FO.KINDS:
        extra, _ = FO.gather(wcs, shape, [k for k in FO.KINDS if k != kind], tmp_path, WHEN)
        assert {o.source for o in extra} == set(FO.KINDS) - {kind}
    net.asked.clear()
    assert FO.gather(wcs, shape, [], None, WHEN) == ([], []) and net.asked == []


def test_without_extras_the_chart_has_skycats_objects():
    wcs, shape = _field()
    assert {o["obj"].designation for o in FO.in_field(wcs, shape)} \
        == {o["obj"].designation for o in skycat.in_field(wcs, shape, min_size_px=4.0)}


# ---------------------------------------------------------------------------- the internet, or none
def test_lists_and_answers_are_kept(net, tmp_path):
    wcs, shape = _field()
    first = FO.gather(wcs, shape, FO.KINDS, tmp_path, WHEN)
    n = len(net.asked)
    net.down = ("",)                                                            # no internet from here on
    assert repr(FO.gather(wcs, shape, FO.KINDS, tmp_path, WHEN)) == repr(first) and len(net.asked) == n


def test_offline_leaves_them_out_with_a_note(monkeypatch, tmp_path):
    net = Net(down=("vizier", "jpl"))
    monkeypatch.setattr("urllib.request.urlopen", net)
    wcs, shape = _field()
    extra, notes = FO.gather(wcs, shape, FO.KINDS, tmp_path, WHEN)
    assert {o.source for o in extra} == {FO.STARS}                              # the star names come with astrocore
    assert len(notes) == 2 and "sharpless, barnard, ldn, abell not labelled" in notes[0] and "asteroids and comets" in notes[1]
    assert sum("vizier" in h for h, _ in net.asked) <= len(gaia.TABLE_MIRRORS)  # one table on each mirror, not all of them
    assert list(tmp_path.iterdir()) == []                                       # and no failure is kept


def test_a_mirror_without_gaia_has_the_lists(monkeypatch, tmp_path):
    """Only Beijing's mirror left: the charts get their nebulae, though it has no stars of Gaia's (#1731)."""
    net = Net(down=tuple(urllib.parse.urlparse(m).netloc for m in gaia.MIRRORS))
    monkeypatch.setattr("urllib.request.urlopen", net)
    objects, missing = FO.nebulae(tmp_path)
    assert {o.source for o in objects} == set(FO.NEBULAE) and missing == ""


def test_two_charts_wait_for_vizier_once(monkeypatch, tmp_path):
    """No server gives the lists: the run's next chart says so without asking again (#1732)."""
    net, said = Net(down=("vizier",)), []
    monkeypatch.setattr("urllib.request.urlopen", net)
    _, first = FO.nebulae(tmp_path, say=said.append)
    asked = len(net.asked)
    objects, again = FO.nebulae(tmp_path, say=said.append)
    assert objects == [] and again == first and "sharpless, barnard, ldn, abell not labelled" in again
    assert asked == len(gaia.TABLE_MIRRORS) == len(net.asked)
    assert len(said) == 1 and "nebula lists" in said[0]                         # said before the one wait


def test_no_wait_after_gaia_found_no_connection(net, monkeypatch, tmp_path):
    monkeypatch.setattr(gaia, "_OFFLINE", "no Gaia server could be reached")
    said = []
    _, why = FO.nebulae(tmp_path, say=said.append)
    assert net.asked == said == [] and "no Gaia server could be reached" in why


def test_a_list_kept_from_before_needs_no_server(net, monkeypatch, tmp_path):
    FO.nebulae(tmp_path, [FO.SHARPLESS])
    monkeypatch.setattr(FO, "_FAILED", "VizieR's table didn't come")
    objects, why = FO.nebulae(tmp_path, [FO.SHARPLESS, FO.BARNARD])
    assert {o.source for o in objects} == {FO.SHARPLESS} and why.startswith("barnard not labelled")


def test_a_server_that_is_down_is_asked_once(monkeypatch, tmp_path):
    """The first mirror fails for the first list; the other lists start with one that answered."""
    net = Net(down=("unistra",))
    monkeypatch.setattr("urllib.request.urlopen", net)
    assert FO.nebulae(tmp_path)[1] == ""
    assert sum("unistra" in h for h, _ in net.asked) == 1 and len(net.asked) == 6


def test_what_jpl_is_asked(net, tmp_path):
    wcs, shape = _field()
    FO.gather(wcs, shape, [FO.ASTEROIDS], tmp_path, WHEN, site={"latitude": 51.4769, "longitude": -0.0005}, mag=14.5)
    q = next(q for h, q in net.asked if "jpl" in h)
    assert q["obs-time"] == "2022-02-20_01:00:00" and q["vmag-lim"] == "14.5" and q["two-pass"] == "true"
    assert q["fov-ra-center"] in ("05-32-00", "05-31-59") and q["fov-dec-center"] in ("M06-00-00", "M06-00-10")
    assert float(q["fov-dec-hwidth"]) == pytest.approx(2.8, abs=0.1) and float(q["fov-ra-hwidth"]) == pytest.approx(4.2, abs=0.1)
    assert (q["lat"], q["lon"]) == ("51.5", "-0.0")                             # rounded: the site isn't needed any closer
    FO.gather(wcs, shape, [FO.ASTEROIDS], tmp_path, WHEN)
    assert net.asked[-1][1]["mpc-code"] == "000"                                # no site known: Greenwich


def test_no_time_and_too_wide(net, tmp_path):
    wcs, shape = _field()
    assert FO.gather(wcs, shape, [FO.COMETS], tmp_path, None, "two nights") == ([], ["comets not labelled: two nights"])
    wide, shape = _field(scale=120.0)
    assert "too wide" in FO.gather(wide, shape, [FO.COMETS], tmp_path, WHEN)[1][0]


# ---------------------------------------------------------------------------- the chart and the report
def test_chart_marks_and_report(net, tmp_path):
    from PIL import Image
    wcs, (h, w) = _field()
    extra, _ = FO.gather(wcs, (h, w), FO.KINDS, tmp_path, WHEN)
    c = chart.draw_chart(np.full((h, w, 3), 0.05), wcs, tmp_path / "chart.jpg", "Orion", max_width=750, extra=extra, note="as at 01:00")
    obj = {o["name"]: o for o in c["objects"]}
    r = obj["(1025) Riema"]
    x, y = wcs.world2pix([[81.6165, -7.4751]])[0]
    assert (r["x"], r["y"]) == (pytest.approx(x, abs=2.5), pytest.approx(y, abs=2.5))       # in the picture's own pixels
    assert r["type"] == "asteroid" and r["approximate"] is True and r["magnitude"] == 15.9 and r["motion_arcsec_h"] == 60.5
    assert obj["Hatysa"]["type"] == "star" and obj["Hatysa"]["note"] == "ι Ori"
    assert obj["LDN 1641"]["type"] == "dark nebula" and obj["LDN 1641"]["note"] == "opacity 4 of 6"
    json.dumps(c["objects"])
    im = np.asarray(Image.open(tmp_path / "chart.jpg").convert("RGB")).astype(int)
    px, py = int(r["x"] / 2), int(r["y"] / 2)
    near = im[py - 25:py + 26, px - 25:px + 26]
    assert ((near[..., 0] > 200) & (near[..., 2] < 150)).sum() > 20                          # an orange mark round the place


def test_labels_keep_clear_of_each_other():
    from PIL import Image, ImageDraw
    d = ImageDraw.Draw(Image.new("RGB", (800, 600)))
    font, taken = chart._font(16), []
    stars = [FO.FieldObject(f"Star number {i}", "*", 0, 0, source=FO.STARS) for i in range(3)]
    for i, o in enumerate(stars):
        chart._draw_object(d, {"obj": o, "x": 400 + 3 * i, "y": 300 + 3 * i, "maj_px": 0, "min_px": 0, "angle_deg": 0}, 800, 600, 16, font, taken)
    for i, a in enumerate(taken):
        assert not any(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3] for b in taken[:i])


def test_star_names_are_the_iaus():
    names = {o.name: o for o in FO.star_names()}
    assert len(names) > 400 and names["Sirius"].mag == pytest.approx(-1.45) and names["Sirius"].note == "α CMa"
    assert (names["Vega"].ra, names["Vega"].dec) == (pytest.approx(279.235, abs=0.01), pytest.approx(38.784, abs=0.01))
    assert chart._plain("Búna") == "Buna"


# ---------------------------------------------------------------------------- when the frames were taken
def _run(root, nights, stamps):
    combined = root / "combined_processed-x" / "optics"
    combined.mkdir(parents=True)
    (combined / "report.json").write_text(json.dumps({"stacks": [{"night": n, "group": "g"} for n in nights]}), encoding="utf-8")
    for n in nights:
        d = root / f"{n}_processed-20260101-0000_v1.0.0"
        d.mkdir()
        with open(d / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["path", "timestamp", "cls", "group"])
            w.writeheader()
            w.writerows({"path": f"C:/x/{i}.CR2", "timestamp": f"{n}T{t}", "cls": c, "group": "g"} for i, (t, c) in enumerate(stamps))
    return combined


def test_middle_of_one_night_and_of_several(tmp_path, monkeypatch):
    p = tmp_path / "astro_site.json"
    monkeypatch.setattr(site_file, "default_path", lambda: p)
    site_file.save_all([{"name": "Royal Observatory, Greenwich", "latitude": 51.4769, "longitude": -0.0005, "elevation_m": 46.0,
                         "timezone": "UTC-5"}], None, p)
    stamps = [("20:00:00", "light"), ("22:00:00", "light"), ("23:30:00", "dark")]
    when, why, site = FO.middle_of(_run(tmp_path / "a", ["2026-01-10"], stamps))
    assert when == dt.datetime(2026, 1, 11, 2, 0, tzinfo=UTC) and why == "" and site["latitude"] == pytest.approx(51.4769)
    when, why, _ = FO.middle_of(_run(tmp_path / "b", ["2026-01-10", "2026-01-12"], stamps))
    assert when is None and "2 nights" in why
    assert FO.middle_of(tmp_path / "nothing")[0] is None
