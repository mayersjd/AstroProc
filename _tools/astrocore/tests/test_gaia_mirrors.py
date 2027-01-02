"""Gaia download: VizieR's mirrors and the archives are tried in turn, an offline run stops asking, a wide field is covered
without gaps, and a field once downloaded isn't downloaded again."""
import math
import random
import re
import threading
import urllib.error
import urllib.parse
import urllib.request

import pytest

from astrocore import gaia

ANSWER = "#\nRA_ICRS\tDE_ICRS\tGmag\tBP-RP\n" + "\n".join(f"83.7{i:02d}\t-5.4\t10.{i}\t0.8" for i in range(20))


class _Resp:
    def __init__(self, text): self.text = text
    def read(self): return self.text.encode()
    def __enter__(self): return self
    def __exit__(self, *a): return False


@pytest.fixture(autouse=True)
def fresh_run(monkeypatch):
    """Each test starts as a new run does: no server known to answer, none known to be down."""
    monkeypatch.setattr(gaia, "_OFFLINE", "")
    monkeypatch.setattr(gaia, "_ANSWERED", "")
    monkeypatch.setattr(gaia, "_DOWN", set())


def test_next_mirror_when_one_fails(monkeypatch, tmp_path):
    asked = []

    def fake(url, timeout=0):
        asked.append(url.split("/viz-bin")[0])
        if "unistra" in url:
            raise OSError("timed out")
        return _Resp(ANSWER)
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    r = gaia.fetch_catalog(83.8, -5.4, 0.5, 14, tmp_path)
    assert r["ok"] and "harvard" in r["source"] and len(asked) == 2
    assert gaia.fetch_catalog(83.8, -5.4, 0.5, 14, tmp_path)["source"].startswith("cache")


def test_the_server_that_answered_is_asked_first(monkeypatch):
    """#1800: otherwise every picture waits for the dead ones again."""
    last, dead = gaia.SERVERS[-1], gaia.SERVERS[0]
    monkeypatch.setattr(gaia, "_ANSWERED", last)
    monkeypatch.setattr(gaia, "_DOWN", {dead})
    order = gaia._servers()
    assert order[0] == last and order[-1] == dead and sorted(order) == sorted(gaia.SERVERS)


def test_offline_gives_up_once(monkeypatch, tmp_path):
    asked = []

    def fake(url, timeout=0):
        asked.append(url)
        raise OSError("no route")
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    r = gaia.fetch_catalog(83.8, -5.4, 0.5, 14, tmp_path)
    assert not r["ok"] and "firewall" in r["error"] and len(asked) == len(gaia.SERVERS)
    r2 = gaia.fetch_catalog(10.0, 41.0, 0.5, 14, tmp_path)
    assert not r2["ok"] and len(asked) == len(gaia.SERVERS)          # no new attempts


def test_a_servers_error_stays_on_one_line(monkeypatch, tmp_path):
    """A redirect that leads back to itself has a text of three lines, which broke up the log (#1778)."""
    def fake(url, timeout=0):
        raise urllib.error.HTTPError(url, 301, urllib.request.HTTPRedirectHandler.inf_msg + "Moved Permanently", None, None)
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    error = gaia.fetch_catalog(83.8, -5.4, 0.5, 14, tmp_path)["error"]
    assert "infinite loop. The last 30x" in error and "\n" not in error


def test_wide_field_asked_in_small_cones(monkeypatch, tmp_path):
    """A 200 mm field (radius ~3.5 degrees) is asked for in ~1-degree cones; duplicates merged."""
    asked = []

    def fake(url, timeout=0):
        asked.append(url)
        return _Resp(ANSWER)                 # every cone answers the same 20 stars
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    r = gaia.fetch_catalog(83.8, -5.4, 3.5, 12, tmp_path)
    assert r["ok"] and len(asked) > 5 and "cones" in r["source"]
    assert len(r["stars"]) == 20                                     # each star once
    assert all("c.rd=1.25" in u for u in asked)


# --------------------------------------------------------------------------- a stand-in for VizieR with a sky of its own

class Sky:
    """Answers each query with the stars of its cone, as VizieR and the archives do. `down`: hosts that fail;
    `fail_once`: cones (by number) whose first request fails on every server; `errors`: hosts that answer with
    that HTTP error; `no_table`: mirrors without Gaia's table, which repeat the question and give no rows."""

    def __init__(self, stars, down=(), fail_once=(), errors=None, no_table=()):
        self.stars, self.down, self.fail_once = stars, down, set(fail_once)
        self.errors, self.no_table = errors or {}, no_table
        self.hosts, self.cones, self.failed, self.lock = [], [], set(), threading.Lock()

    def __call__(self, url, timeout=0):
        u = urllib.parse.urlparse(url)
        q = dict(urllib.parse.parse_qsl(u.query))
        archive = "QUERY" in q
        if archive:
            a, d, rad = re.search(r"CIRCLE\('ICRS', ([\d.]+), ([-\d.]+), ([\d.]+)\)", q["QUERY"]).groups()
            q = {"-c": f"{float(a):.5f} {float(d):+.5f}", "-c.rd": rad, "Gmag": "<" + q["QUERY"].split("phot_g_mean_mag < ")[1],
                 "-out.max": q["MAXREC"]}
        with self.lock:
            self.hosts.append(u.netloc)
            if q["-c"] not in self.cones:
                self.cones.append(q["-c"])
            n = self.cones.index(q["-c"])
            if n in self.fail_once and (n, u.netloc) not in self.failed:
                self.failed.add((n, u.netloc))
                raise OSError("busy")
        if any(d in u.netloc for d in self.down):
            raise OSError("no route")
        for host, code in self.errors.items():
            if host in u.netloc:
                raise urllib.error.HTTPError(url, code, "unavailable", {}, None)
        if any(h in u.netloc for h in self.no_table):
            return _Resp(f"#\n#INFO request={url}&-out=RA_ICRS,DE_ICRS\n#\n\n")
        ra, dec = map(float, q["-c"].split())
        rows = [s for s in self.stars if s[2] < float(q["Gmag"][1:])
                and gaia._separation(ra, dec, s[0], s[1]) <= float(q["-c.rd"])][:int(q["-out.max"])]
        if archive:                                     # more decimals than VizieR gives, as the archives send
            return _Resp("ra,dec,phot_g_mean_mag,bp_rp\r\n"
                         + "".join(f"{a + 4e-13!r},{d + 4e-13!r},{g + 4e-8!r},0.80000001\r\n" for a, d, g in rows))
        return _Resp("#\nRA_ICRS\tDE_ICRS\tGmag\tBP-RP\ndeg\tdeg\tmag\tmag\n"
                     + "\n".join(f"{a:.6f}\t{d:.6f}\t{g:.3f}\t0.8" for a, d, g in rows))


def sky_around(ra, dec, radius, n=1500, seed=1):
    """n stars spread evenly over a circle on the sky, G 5 to 14."""
    rnd = random.Random(seed)
    out = []
    for _ in range(n):
        rho = math.degrees(math.acos(1 - rnd.random() * (1 - math.cos(math.radians(radius)))))
        pa = rnd.random() * 2 * math.pi
        a, d = gaia._offset(ra, dec, rho * math.sin(pa), rho * math.cos(pa))
        out.append((round(a, 6), round(d, 6), round(rnd.uniform(5, 14), 3)))        # as the answers print them
    return out


def truth(stars, ra, dec, radius, mag):
    return sorted((g, a) for a, d, g in stars
                  if g < mag and gaia._separation(ra, dec, a, d) <= radius)


def found(r):
    assert r["ok"], r
    return [(s["g"], s["ra"]) for s in r["stars"]]


@pytest.mark.parametrize("ra, dec", [(150.0, 0.0), (150.0, 41.0), (359.5, 69.0), (150.0, 85.0), (20.0, 89.0), (0.1, -90.0)])
@pytest.mark.parametrize("radius", [0.4, 1.8, 2.5, 3.55, 6.0])
def test_every_star_of_the_circle_and_no_other(monkeypatch, ra, dec, radius):
    """No gap between the cones, at the poles (#943) and across RA 0 too, and nothing from outside."""
    stars = sky_around(ra, dec, radius + 2)
    monkeypatch.setattr(urllib.request, "urlopen", Sky(stars))
    assert sorted(found(gaia.fetch_catalog(ra, dec, radius, 12, None))) == truth(stars, ra, dec, radius, 12)


@pytest.mark.parametrize("radius, move", [(0.46, 0.02), (3.62, 0.15)])
def test_a_moved_solve_downloads_nothing(monkeypatch, tmp_path, radius, move):
    """The same field plate-solved again, its centre and size a little different (#942): no request, and the
    stars are the ones a download would have given."""
    stars = sky_around(57.3, 23.9, radius + 2)
    sky = Sky(stars)
    monkeypatch.setattr(urllib.request, "urlopen", sky)
    gaia.fetch_catalog(57.3, 23.9, radius, 12, tmp_path)
    asked = len(sky.hosts)
    for x, y, r in ((0.00001, 0, radius), (move, 0, radius), (0, -move, radius), (0, 0, radius * 1.01), (0, 0, radius / 2)):
        ra, dec = gaia._offset(57.3, 23.9, x, y)
        again = gaia.fetch_catalog(ra, dec, r, 12, tmp_path)
        assert again["source"].startswith("cache") and len(sky.hosts) == asked
        assert again["stars"] == gaia.fetch_catalog(ra, dec, r, 12, None)["stars"]
        asked = len(sky.hosts)
    assert gaia.fetch_catalog(57.3, 23.9, radius, 11, tmp_path)["source"].startswith("cache")          # brighter only
    assert not gaia.fetch_catalog(57.3, 23.9, radius, 13, tmp_path)["source"].startswith("cache")      # fainter too
    ra, dec = gaia._offset(57.3, 23.9, radius, 0)
    assert not gaia.fetch_catalog(ra, dec, radius, 12, tmp_path)["source"].startswith("cache")         # half outside


def test_cache_files_from_before(monkeypatch, tmp_path):
    """A cache file that doesn't say what it covers still answers the request it was made for, and only that."""
    stars = sky_around(83.8, -5.4, 2)
    sky = Sky(stars)
    monkeypatch.setattr(urllib.request, "urlopen", sky)
    # the name earlier versions gave this request
    (tmp_path / "gaia_c5eb296c43a73f87.tsv").write_text(
        "RA_ICRS\tDE_ICRS\tGmag\tBP-RP\n" + "".join(f"{a:.6f}\t{d:.6f}\t{g:.3f}\t0.8\n" for a, d, g in stars), encoding="utf-8")
    r = gaia.fetch_catalog(83.8, -5.4, 0.5, 12, tmp_path)
    assert r["source"] == "cache gaia_c5eb296c43a73f87.tsv" and not sky.hosts
    assert sorted(found(r)) == truth(stars, 83.8, -5.4, 0.5, 12)
    assert not gaia.fetch_catalog(83.80001, -5.4, 0.5, 12, tmp_path)["source"].startswith("cache")


def test_damaged_cache_files_are_passed_over(monkeypatch, tmp_path):
    stars = sky_around(83.8, -5.4, 2)
    monkeypatch.setattr(urllib.request, "urlopen", Sky(stars))
    gaia.fetch_catalog(83.8, -5.4, 0.5, 12, tmp_path)
    (tmp_path / "gaia_a.tsv").write_text(gaia.COVERS + '{"ra": 83.8, "dec"', encoding="utf-8")
    (tmp_path / "gaia_b.tsv").write_text(gaia.COVERS + '{"ra": 83.8, "dec": -5.4, "radius": 0.51, "mag": 12}\n', encoding="utf-8")
    (tmp_path / "gaia_c.tsv").write_bytes(b"\xff\xfe\x00")
    r = gaia.fetch_catalog(83.8, -5.4, 0.5, 12, tmp_path)
    assert r["source"].startswith("cache") and sorted(found(r)) == truth(stars, 83.8, -5.4, 0.5, 12)


def test_a_cache_that_cannot_be_written(monkeypatch, tmp_path):
    """The stars are still used when the cache folder can't be made (a file is in its place)."""
    monkeypatch.setattr(urllib.request, "urlopen", Sky(sky_around(83.8, -5.4, 2)))
    (tmp_path / "cache").write_text("in the way", encoding="utf-8")
    assert gaia.fetch_catalog(83.8, -5.4, 0.5, 12, tmp_path / "cache")["ok"]


def test_a_cut_off_answer_is_not_reused_for_another_field(monkeypatch, tmp_path):
    """VizieR stops at MAX_ROWS stars: such an answer isn't all of the field, so it doesn't stand in for others."""
    monkeypatch.setattr(gaia, "MAX_ROWS", 50)
    monkeypatch.setattr(urllib.request, "urlopen", Sky(sky_around(83.8, -5.4, 2)))
    gaia.fetch_catalog(83.8, -5.4, 0.5, 14, tmp_path)
    assert gaia.fetch_catalog(83.8, -5.4, 0.5, 14, tmp_path)["source"].startswith("cache")
    assert not gaia.fetch_catalog(83.8, -5.4, 0.4, 14, tmp_path)["source"].startswith("cache")


def test_a_server_that_fails_is_not_asked_for_every_cone(monkeypatch):
    sky = Sky(sky_around(150, 30, 5), down=("unistra",))
    monkeypatch.setattr(urllib.request, "urlopen", sky)
    r = gaia.fetch_catalog(150, 30, 3.55, 12, None)
    assert r["ok"] and len(sky.cones) == 19
    assert sum("unistra" in h for h in sky.hosts) <= gaia.AT_ONCE       # the cones already under way
    assert len(sky.hosts) <= 19 + gaia.AT_ONCE


def test_cones_are_asked_for_side_by_side(monkeypatch):
    """AT_ONCE cones at a time, no more: each request waits until that many are under way."""
    sky, now, most, lock = Sky(sky_around(150, 30, 5)), [0], [0], threading.Lock()
    together = threading.Barrier(gaia.AT_ONCE)

    def slow(url, timeout=0):
        with lock:
            now[0] += 1
            most[0] = max(most[0], now[0])
        try:
            if together.n_waiting or not together.broken:
                try:
                    together.wait(timeout=2)
                except threading.BrokenBarrierError:
                    pass                              # the last few cones: fewer than AT_ONCE are left
            return sky(url)
        finally:
            with lock:
                now[0] -= 1
    monkeypatch.setattr(urllib.request, "urlopen", slow)
    assert gaia.fetch_catalog(150, 30, 3.55, 12, None)["ok"]
    assert most[0] == gaia.AT_ONCE


def test_a_cone_that_fails_once_is_asked_for_again(monkeypatch):
    stars = sky_around(150, 30, 5)
    monkeypatch.setattr(urllib.request, "urlopen", Sky(stars, fail_once=(9, 18)))
    assert sorted(found(gaia.fetch_catalog(150, 30, 3.55, 12, None))) == truth(stars, 150, 30, 3.55, 12)


def test_offline_wide_field_stops_early(monkeypatch):
    sky = Sky([], down=("",))
    monkeypatch.setattr(urllib.request, "urlopen", sky)
    r = gaia.fetch_catalog(150, 30, 3.55, 12, None)
    assert not r["ok"] and "firewall" in r["error"]
    assert len(sky.hosts) <= 2 * gaia.AT_ONCE * len(gaia.SERVERS) < 19 * len(gaia.SERVERS)


# --------------------------------------------------------------------------- servers that aren't VizieR's (#1731)
@pytest.mark.parametrize("server", gaia.SERVERS)
@pytest.mark.parametrize("ra, dec, radius", [(150.0, -30.0, 0.5), (0.2, 41.0, 3.0)])
def test_every_server_alone_gives_the_same_stars(monkeypatch, server, ra, dec, radius):
    """Whichever one is left, its stars are the ones that VizieR gives, to the last decimal."""
    stars = sky_around(ra, dec, radius + 2)
    host = urllib.parse.urlparse(server).netloc
    monkeypatch.setattr(urllib.request, "urlopen", Sky(stars))
    vizier = gaia.fetch_catalog(ra, dec, radius, 12, None)["stars"]
    monkeypatch.setattr(gaia, "_ANSWERED", "")
    monkeypatch.setattr(urllib.request, "urlopen", Sky(stars, errors={
        urllib.parse.urlparse(s).netloc: 503 for s in gaia.SERVERS if s != server}))
    r = gaia.fetch_catalog(ra, dec, radius, 12, None)
    assert host in r["source"] and r["stars"] == vizier and len(vizier) > 20


def test_all_of_vizier_out_of_service(monkeypatch, tmp_path):
    """An outage of every VizieR server: the archives answer, and the answer is kept like any other."""
    stars = sky_around(83.8, -5.4, 2)
    sky = Sky(stars, errors={"vizier": 404})
    monkeypatch.setattr(urllib.request, "urlopen", sky)
    r = gaia.fetch_catalog(83.8, -5.4, 0.5, 12, tmp_path)
    assert sorted(found(r)) == truth(stars, 83.8, -5.4, 0.5, 12) and "vizier" not in r["source"]
    asked = len(sky.hosts)
    again = gaia.fetch_catalog(83.8, -5.4, 0.49, 12, tmp_path)
    assert again["source"].startswith("cache") and len(sky.hosts) == asked


def test_a_mirror_without_gaias_table_is_passed_over(monkeypatch):
    """Its answer repeats the question, column names and all, and has no rows."""
    stars = sky_around(83.8, -5.4, 2)
    sky = Sky(stars, no_table=("unistra", "harvard"))
    monkeypatch.setattr(urllib.request, "urlopen", sky)
    assert sorted(found(gaia.fetch_catalog(83.8, -5.4, 0.5, 12, None))) == truth(stars, 83.8, -5.4, 0.5, 12)
    assert len(sky.hosts) == 3


@pytest.mark.parametrize("sky", [Sky([], errors={"unistra": 404}, down=("",)), Sky([], errors={"": 503}), Sky([], no_table=("",))])
def test_no_firewall_advice_when_a_server_answered(monkeypatch, sky):
    """An error from one server shows that the computer gets through, also when the others don't answer."""
    if sky.errors.get("unistra"):
        sky.down = tuple(urllib.parse.urlparse(s).netloc for s in gaia.SERVERS if "unistra" not in s)
    monkeypatch.setattr(urllib.request, "urlopen", sky)
    error = gaia.fetch_catalog(83.8, -5.4, 0.5, 12, None)["error"]
    assert "firewall" not in error and "try again later" in error and "vizier.cds.unistra.fr" in error


def test_the_setup_check_asks_the_same_servers(monkeypatch):
    """doctor.py runs without astrocore, so it has its own list: the same servers in the same order."""
    from pathlib import Path
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    import doctor

    def hosts(urls):
        return [urllib.parse.urlparse(u).netloc for u in urls]
    rows = {s.key: hosts(s.urls) for s in doctor.SERVICES}
    assert rows["gaia-deepskyproc"] == rows["gaia-cometproc"] == hosts(gaia.SERVERS)
    assert rows["vizier"] == hosts(gaia.TABLE_MIRRORS)


def test_an_archives_star_without_a_colour():
    text = gaia._as_vizier("ra,dec,phot_g_mean_mag,bp_rp\r\n83.8,-5.4,7.8,\r\n83.9,-5.3,null,0.5\r\n84.0,-5.2,9.1,-0.25\r\n")
    a, b = gaia.parse_vizier(text)                       # the one without a magnitude is left out
    assert (a["ra"], a["g"]) == (83.8, 7.8) and math.isnan(a["bprp"]) and b["bprp"] == -0.25
    assert gaia._has_table(gaia._as_vizier("ra,dec,phot_g_mean_mag,bp_rp\r\n"))          # a cone without stars is an answer
    assert not gaia._has_table(gaia._as_vizier("<html><body>busy</body></html>"))     # a page isn't
