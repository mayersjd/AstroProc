"""The framing view with a filter (#1285): the estimate against targets whose spectrum is known, what is told apart,
the words, and what the view isn't for."""
import json

import numpy as np
import pytest
from PIL import Image
from test_frame import Rep, _settings, sky_stand_in

from astrocore import curves as C
from astrocore import gear as shared
from astroplan import filterview as V
from astroplan import framing as F
from astroplan import targets as T

CANON = {"name": "Canon EOS 600D", "kind": "dslr", "colour": True}
LIGHT_POLLUTION = ('Optolong L-Pro 2"', 'Optolong CLS 2"', 'Optolong UHC 2"', 'Astronomik CLS-CCD 2"', 'Astronomik UHC-E 2"')
DUAL = ('Optolong L-eNhance 2"', 'Optolong L-eXtreme 2"', 'ZWO Duo-Band 2"')


def listed(name):
    return shared.from_database("filters", name)


def nebula(oxygen, nitrogen, sulphur):
    """Lines of a nebula: O III 5007 against H-beta, N II 6583 and both S II against H-alpha (hydrogen as Orion's)."""
    hb, ha = 100, 338
    return ((434.05, 47), (486.13, hb), (495.89, hb * oxygen / 3), (500.68, hb * oxygen), (654.80, ha * nitrogen / 3),
            (656.28, ha), (658.34, ha * nitrogen), (671.64, ha * sulphur / 2), (673.08, ha * sulphur / 2))


NEBULAE = [nebula(o, n, s) for o in (0.5, 3, 12) for n in (0.1, 0.4) for s in (0.03, 0.4)]


def off(spectra, name, assumed):
    """How far the assumed light's change is from each real spectrum's, at worst, in red, green and blue."""
    r, f = C.camera_response("Canon EOS 600D"), [C.filter_curve(listed(name))]
    s = V.study(listed(name), CANON, assumed)
    mine = s["nebula_rgb"] if assumed == V.LINES else s["starlight_rgb"]
    return [max(abs(C.passed(x, r, f)[i] - mine[i]) for x in spectra) for i in range(3)]


@pytest.mark.parametrize("name", LIGHT_POLLUTION)
def test_a_light_pollution_filters_change_is_close_for_any_nebula_and_star(name):
    """Nebulae from weak to very strong O III, with little or much N II and S II; stars from 3500 to 10000 K."""
    red, green, blue = off(NEBULAE, name, V.LINES)
    assert red < 0.02 and green < 0.04 and blue < 0.15
    assert max(off([lambda nm, k=k: V.starlight(nm, k) for k in (3500, 4500, 8000, 10000)], name, V.STARLIGHT)) < 0.08


@pytest.mark.parametrize("name", DUAL)
def test_a_dual_band_filters_change_is_rougher(name):
    """What it does to blue-green depends on how strong the nebula's O III is against its H-beta."""
    red, green, blue = off(NEBULAE, name, V.LINES)
    assert red < 0.15 and green < 0.30 and blue < 0.32
    assert max(off([lambda nm, k=k: V.starlight(nm, k) for k in (3500, 4500, 8000, 10000)], name, V.STARLIGHT)) < 0.08


def scene(size=240):
    """Light in three colours, as the camera records it: a wide nebula and small stars, apart."""
    r = C.camera_response("Canon EOS 600D")
    neb, star = np.array(C.recorded(nebula(2.0, 0.3, 0.1), r).rgb), np.array(C.recorded(lambda nm: V.starlight(nm, 7000), r).rgb)
    yy, xx = np.mgrid[:size, :size]
    cloud = 0.5 * np.exp(-((xx - size / 2) ** 2 + (yy - size / 2) ** 2) / (2 * (size / 7) ** 2))
    dots = sum(0.8 * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.2 ** 2)) for x, y in ((30, 30), (200, 40), (40, 205)))
    return cloud, dots, neb / neb.max(), star / star.max(), r


def test_the_picture_changes_as_the_spectra_say():
    """The recoloured picture of known light against the same light really passed through the filter."""
    cloud, dots, neb, star, r = scene()
    img = V._to_picture(cloud[..., None] * neb + dots[..., None] * star)
    s = V.study(listed('Astronomik CLS-CCD 2"'), CANON, V.LINES)
    before, after = V.recolour(img, s)
    f = [C.filter_curve(listed('Astronomik CLS-CCD 2"'))]
    true_neb = np.array(C.passed(nebula(2.0, 0.3, 0.1), r, f)) / s["nebula"]
    true_star = np.array(C.passed(lambda nm: V.starlight(nm, 7000), r, f)) / s["nebula"]
    a, b = V._to_light(before), V._to_light(after)
    sky_a, sky_b = a[5, 120], b[5, 120]                      # the glow alone, in a corner without anything
    assert sky_a == pytest.approx(sky_a.mean(), abs=0.004)   # neutral grey, and darker with the filter
    assert sky_b == pytest.approx(sky_a * s["sky"] / s["nebula"], abs=0.01)
    mid = (slice(112, 128), slice(112, 128))
    got = (b[mid] - sky_b).mean((0, 1)) / (a[mid] - sky_a).mean((0, 1))
    assert got == pytest.approx(true_neb, abs=0.12)
    got = (b[30, 30] - sky_b) / (a[30, 30] - sky_a)
    assert got == pytest.approx(true_star, abs=0.12)
    assert got.mean() < 0.6                                  # a star fades, the nebula doesn't


def test_a_wide_shape_is_no_star_and_a_small_target_is_spared():
    cloud, dots, neb, star, _r = scene()
    img = V._to_picture(cloud[..., None] * neb + dots[..., None] * star)
    stars = V._stars(img, V._to_light(img), 1000).mean(2)
    assert stars[100:140, 100:140].max() < 0.03 and stars[30, 30] > 0.4 and stars[40, 200] > 0.4
    tiny = V._to_picture(np.roll(dots, (90, 90), (0, 1))[..., None] * np.ones(3))    # (30, 30) moved to the middle
    light = V._to_light(tiny)
    assert V._stars(tiny, light, 1000)[120, 120].max() > 0.4 and V._stars(tiny, light, 4)[120, 120].max() == 0


def _light(name):
    return V.light_of(T.resolve(name))


def test_what_makes_a_targets_light():
    assert _light("M 42") == _light("M 57") == _light("M 1") == V.LINES
    assert _light("M 31") == _light("M 45") == _light("M 13") == _light("10.5,20.5") == V.STARLIGHT
    assert _light("Jupiter") is None and _light("Moon") is None


def test_the_words():
    def say(target, name, camera=CANON):
        t = T.resolve(target)
        return " ".join(V.in_words(V.study(listed(name), camera, V.light_of(t)), t))
    m42 = say("M 42", 'Optolong L-eXtreme 2"')
    assert "glowing nebula" in m42 and "stands out about 12 times" in m42 and "21 times as long" in m42
    m31 = say("M 31", 'Optolong L-Pro 2"')
    assert "starlight" in m31 and "doesn't stand out more" in m31 and "gain is larger" in m31 and "Red knots" in m31
    assert "aren't known" in say("M 42", 'Optolong L-Pro 2"', {"name": "ZWO ASI1600MM Pro", "kind": "astro", "colour": False})
    assert "for deep-sky targets" in say("Jupiter", 'Optolong L-Pro 2"')
    assert "no curve" in say("M 42", 'IDAS NGS1 (LPS-D3) 2"')


def test_finding_a_filter():
    mine = {"filters": [{"name": "My band", "kind": "narrowband", "bands_nm": [[656.3, 7]]}, {"name": "Old", "retired": True}]}
    assert V.find("my BAND", mine)["name"] == "My band" and V.find("l-quad", None)["name"].startswith("Optolong L-Quad")
    offered = V.names(mine)
    assert offered[0] == {"name": "My band", "mine": True} and "Old" not in [f["name"] for f in offered]
    assert not any("AstroSolar" in f["name"] or "Quark" in f["name"] for f in offered)
    with pytest.raises(ValueError, match="no filter named"):
        V.check("no such filter", mine)
    with pytest.raises(ValueError, match="for the Sun"):
        V.check("Baader AstroSolar Safety Film OD 5.0", mine)


def _run(tmp_path, target="M 42", online=True, **frame):
    import datetime as dt
    out = tmp_path / ("with" if frame.get("filter") else "without")
    r = F.run_frame(T.resolve(target), dt.date(2026, 11, 4), None, _settings(**frame), out, Rep(), tmp_path / "lib",
                    offline=not online, fetch_sky=sky_stand_in(), setup_name="Mak")
    return r, out


def test_framing_with_a_filter_and_without(tmp_path):
    r, out = _run(tmp_path, filter='Optolong L-eXtreme 2"')
    seen = r["result"]["filter"]
    assert Image.open(seen["picture"]).size[0] == 1150 and seen["light"] == V.LINES
    assert json.loads((out / "frame.json").read_text(encoding="utf-8"))["filter"]["sky"] == pytest.approx(seen["sky"])
    assert "approximate" not in " ".join(seen["text"]) and "With a filter, in Mak" in "\n".join(r["text"])
    plain, bare = _run(tmp_path)
    assert "filter" not in plain["result"] and not (bare / "filter.png").exists()
    for name in ("framing.png", "camera_Mak.png"):
        assert (bare / name).read_bytes() == (out / name).read_bytes(), name       # every other picture stays as it was


def test_without_a_sky_image_or_a_curve(tmp_path):
    r, _out = _run(tmp_path, online=False, filter='Optolong L-Pro 2"')
    assert Image.open(r["result"]["filter"]["picture"]).size[1] < 320       # the curve alone
    r, _out = _run(tmp_path, filter='IDAS NGS1 (LPS-D3) 2"')
    assert r["result"]["filter"]["picture"] is None and "filter.png" not in "\n".join(r["text"])
    r, _out = _run(tmp_path, filter="no such filter")
    assert r["status"] == "bad_setup" and "no filter named" in r["error"]


def test_the_live_view_offers_and_takes_a_filter(tmp_path):
    from astroplan.serve import Server
    s = Server(_settings(), tmp_path)
    assert {"name": 'Optolong L-Pro 2"', "mine": False} in s.handle({"id": 1, "op": "hello"})["result"]["filters"]
    a = s.handle({"id": 2, "op": "frame", "target": "M 31", "night": "2026-11-04", "filter": 'Optolong L-Pro 2"', "offline": True})
    assert a["ok"] and a["result"]["filter"]["light"] == V.STARLIGHT and "filter" in a["result"]["images"]
    bad = s.handle({"id": 3, "op": "frame", "target": "M 31", "filter": "zzz", "offline": True})
    assert not bad["ok"] and "no filter named" in bad["error"]
