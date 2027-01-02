"""The colour matrix behind a light-pollution filter (astrocore.filtercolour, photocolour, finish; #1290).

The stars are astrocore's typical star spectra, reddened or made bluer a little, recorded by a measured camera
through a filter's curve. The tool isn't told the camera's own curve: it works with the typical one of its maker, as
it does for a camera nobody has measured."""
import copy
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import curves, defaults, finish, gaia, gear, gearframes, photocolour, platesolve, render  # noqa: E402
from astrocore import filtercolour as F  # noqa: E402
from astrocore.events import Reporter  # noqa: E402
from astrocore import layout  # noqa: E402

FILTERS = {f["name"]: f for f in gear.database()["filters"]}
LPRO, CLS, SKYGLOW, UHC = (FILTERS[f"Optolong {n} 2\""] for n in ("L-Pro", "CLS-CCD", "Moon & Skyglow", "UHC"))
UNKNOWN = {"name": "Canon EOS 20D", "kind": "dslr"}             # no curve of its own: the typical Canon
TRUE = "Canon EOS 600D"                                         # what the "photos" are really taken with


def response(camera, *filters):
    r = curves.camera_response(camera)
    out = np.array([r.at(nm) for nm in F.NM]).T
    for f in filters:
        c = curves.filter_curve(f)
        out = out * [c.at(nm) or 0.0 for nm in F.NM]
    return out


def field(n=120, seed=1):
    """(BP-RP, spectra) of n stars, each a little off the typical one for its colour."""
    rng = np.random.default_rng(seed)
    bprp = rng.uniform(0.0, 1.9, n)
    return bprp, F.star_spectra(bprp) * (F.NM / 550) ** rng.normal(0, 0.1, (n, 1))


def recorded(spectra, *filters, noise=0.03, seed=2):
    c = spectra @ response(TRUE, *filters).T
    return c / np.median(c[:, 1]) * np.random.default_rng(seed).normal(1, noise, c.shape)


def share(c):
    return c / c.sum(axis=1, keepdims=True)


def finished(flux, bprp, light):
    """The stars' colours as finished: balanced, through the camera's matrix, adjusted or not."""
    rows = [{"bprp": float(b), "flux": list(map(float, f))} for b, f in zip(bprp, flux, strict=True)]
    got = photocolour.gains_from(rows, 5800.0)
    m, info = photocolour._for_the_filter(rows, F.fitted_matrix(response(TRUE), 5800.0), light, 5800.0)
    return (flux * got["gains"]) @ m.T, info


def apart(a, b):
    """The median distance between two sets of colours, in % of the light."""
    return 100 * float(np.median(np.linalg.norm(share(a) - share(b), axis=1)))


@pytest.mark.parametrize("f", [LPRO, SKYGLOW, CLS], ids=["L-Pro", "Moon & Skyglow", "CLS-CCD"])
def test_star_colours_through_a_filter_come_closer_to_those_without(f):
    bprp, spectra = field()
    clean, _ = finished(recorded(spectra), bprp, {"camera": UNKNOWN, "filters": []})
    left, _ = finished(recorded(spectra, f), bprp, {"camera": UNKNOWN, "filters": []})
    fixed, info = finished(recorded(spectra, f), bprp, {"camera": UNKNOWN, "filters": [f]})
    assert info["used"], info
    assert apart(fixed, clean) < 0.7 * apart(left, clean)


def test_the_balance_before_the_matrix_beats_the_one_after_it():
    bprp, spectra = field()
    m, exp = F.fitted_matrix(response(TRUE), 5800.0), photocolour.expected_ratios(bprp, 5800.0)

    def after_the_matrix(flux):
        x = (flux / (F.black_body(5800) @ response(TRUE).T)) @ m.T                 # daylight balance, then the matrix
        lg = np.log(exp) - np.log(np.clip(x[:, [0, 2]] / x[:, [1]], 1e-6, None))
        k = photocolour._gains_at_white(lg, np.log(exp[:, 1] / exp[:, 0]), 10)[0]
        return x * [np.exp(k[0]), 1.0, np.exp(k[1])]
    plain, through = recorded(spectra, noise=0.0), recorded(spectra, LPRO, noise=0.0)
    new = [finished(x, bprp, None)[0] for x in (plain, through)]
    assert apart(*new) < 0.8 * apart(after_the_matrix(plain), after_the_matrix(through))


def test_a_filter_that_was_not_there_changes_nothing():
    bprp, spectra = field()
    for named, real in ((LPRO, ()), (CLS, ()), (CLS, (LPRO,)), (CLS, (SKYGLOW,))):
        rows_flux = recorded(spectra, *real)
        got, info = finished(rows_flux, bprp, {"camera": UNKNOWN, "filters": [named]})
        assert not info["used"] and info["why"] == "the stars don't show it", (named["name"], info)
        assert np.array_equal(got, finished(rows_flux, bprp, None)[0])


def test_white_stays_white_and_no_filter_means_no_change():
    for f in (LPRO, SKYGLOW, CLS):
        m = F.adjustment(UNKNOWN, [f])["matrix"]
        assert m @ np.ones(3) == pytest.approx(np.ones(3), abs=1e-9)
    clear = dict(FILTERS['Optolong L 2"'], kind="uv-ir-cut")
    assert F.adjustment(UNKNOWN, [clear])["change"] < 0.02


def test_what_is_not_adjusted_says_why():
    def why(camera, *filters):
        a = F.adjustment(camera, list(filters))
        return None if a["ok"] else a["why"]
    assert why(UNKNOWN) == "no filter in the gear setup"
    assert "too much" in why(UNKNOWN, UHC)
    assert "isn't a filter this works for" in why(UNKNOWN, FILTERS['Optolong L-eNhance 2"'])
    assert "no light curve for My filter" in why(UNKNOWN, {"name": "My filter", "kind": "light-pollution"})
    assert "for the camera" in why({"name": "Canon EOS 60Da"}, LPRO)
    assert "for the camera" in why({"name": "Mono", "colour": False}, LPRO)
    assert why(UNKNOWN, LPRO) is None
    few, spectra = field(n=15)
    said = F.agrees(recorded(spectra, LPRO), few, F.adjustment(UNKNOWN, [LPRO]))
    assert not said["agrees"] and said["drift"] is None


def test_the_table_of_star_spectra():
    """Hot stars bluer than cool ones all the way, and each row close to what a black body does in broad colours."""
    at, _logs = F._table()
    assert list(at) == sorted(at) and at[0] < 0 and at[-1] >= F.REDDEST
    s = F.star_spectra(at)
    blue_red = s[:, F.NM < 450].mean(axis=1) / s[:, F.NM > 650].mean(axis=1)
    assert (np.diff(blue_red) < 0).all()


# ---- the gear behind an integration
def _integration(tmp_path, setups, monkeypatch, in_gear=("wide", "scope"), chosen_later=()):
    """An integration of one stack per setup named; chosen_later: setups only the nights' gear.json names."""
    g = gear.empty()
    g["cameras"] = [{"name": "Canon EOS 20D", "kind": "dslr", "pixel_um": 6.42}]
    g["optics"] = [{"name": "T", "kind": "telescope", "focal_mm": 900, "aperture_mm": 90}]
    g["filters"] = [LPRO]
    parts = {"wide": [], "scope": [LPRO["name"]]}
    g["setups"] = [{"name": n, "camera": "Canon EOS 20D", "optic": "T", "filters": parts[n]} for n in in_gear]
    path = tmp_path / "gear.json"
    tmp_path.mkdir()
    path.write_text(json.dumps(g), encoding="utf-8")
    monkeypatch.setenv("ASTRO_GEAR", str(path))
    stacks = []
    for i, name in enumerate(setups):
        d = tmp_path / "M 42" / f"2024-01-0{i + 1}_processed-x" / "stacks" / "g"
        d.mkdir(parents=True)
        (d / "report.json").write_text(json.dumps({"gear_setup": name}), encoding="utf-8")
        if i < len(chosen_later):
            gearframes.write(d.parents[1], {"groups": {"g": {"setup": chosen_later[i], "how": "the image scale"}}}, "deepskyproc")
        stacks.append({"night": f"2024-01-0{i + 1}", "group": "g", "is_reference": i == 0})
    comb = tmp_path / "M 42" / "combined_processed-x" / "telescope"
    comb.mkdir(parents=True)
    (comb / "report.json").write_text(json.dumps({"stacks": stacks}), encoding="utf-8")
    return finish._light_path(comb)


def test_the_light_path_comes_from_every_stacks_setup(tmp_path, monkeypatch):
    one = _integration(tmp_path / "a", ["scope", "scope"], monkeypatch)
    assert one["camera"]["name"] == "Canon EOS 20D" and [f["name"] for f in one["filters"]] == [LPRO["name"]]
    assert _integration(tmp_path / "b", ["wide"], monkeypatch)["filters"] == []
    assert "different" in _integration(tmp_path / "c", ["wide", "scope"], monkeypatch)["why"]
    assert "isn't known" in _integration(tmp_path / "d", ["scope", None], monkeypatch)["why"]
    assert "any more" in _integration(tmp_path / "e", ["scope"], monkeypatch, in_gear=("wide",))["why"]
    assert _integration(tmp_path / "f", [None, None], monkeypatch) is None
    # two setups fit the frames, and the plate solve chose after stacking: the stack's own report names none
    later = _integration(tmp_path / "g", [None, None], monkeypatch, chosen_later=("scope", "scope"))
    assert [f["name"] for f in later["filters"]] == [LPRO["name"]]
    assert finish._light_path(tmp_path / "nothing here") is None


# ---- through the whole finish
def _picture(tmp_path, name, filters, seed=3, n=260):
    """A field of stars seen by the camera through the filters, and what stands in for ASTAP and Gaia."""
    h, w, s = 500, 760, 2.0 / 3600
    rng = np.random.default_rng(seed)
    wcs = platesolve.WCS(83.8, -5.4, w / 2 + 0.5, h / 2 + 0.5, [[-s, 0.0], [0.0, -s]])
    x, y, g, bprp = rng.uniform(15, w - 15, n), rng.uniform(15, h - 15, n), rng.uniform(9, 13, n), rng.uniform(0, 1.6, n)
    colour = F.star_spectra(bprp) @ response(TRUE, *filters).T
    colour = colour / colour[:, 1:2] * 0.5 * 10 ** (-0.4 * (g - 9))[:, None]
    img = np.full((h, w, 3), 0.02, np.float32)
    yy, xx = np.mgrid[-8:9, -8:9]
    for a, b, c in zip(x, y, colour, strict=True):
        i, j = int(b), int(a)
        img[i - 8:i + 9, j - 8:j + 9] += (np.exp(-((xx - a + j) ** 2 + (yy - b + i) ** 2) / 5.1)[..., None] * c).astype(np.float32)
    img += rng.normal(0, 0.0006, img.shape).astype(np.float32)
    src = layout.at(tmp_path / name, "combined_float32.tif")
    src.parent.mkdir(parents=True)
    render.write_float(src, img)
    rd = wcs.pix2world(np.column_stack([x, y]))
    stars = [{"ra": float(r), "dec": float(d), "g": float(m), "bprp": float(c)}
             for (r, d), m, c in zip(rd, g, bprp, strict=True)]
    return src, wcs, stars


def test_the_finish_uses_the_filter_when_the_stars_agree(tmp_path, monkeypatch):
    white = F.black_body(5800) @ response(TRUE).T
    monkeypatch.setattr(finish, "camera_colour", lambda _raw: {
        "source": "a raw frame", "daylight_wb": list(white[1] / white), "matrix": F.fitted_matrix(response(TRUE), 5800.0).tolist()})

    def run(name, real, named, **more):
        src, wcs, stars = _picture(tmp_path, name, real)
        monkeypatch.setattr(platesolve, "solve_picture", lambda *a, **k: (wcs, "solved"))
        monkeypatch.setattr(gaia, "fetch_catalog", lambda *a, **k: {"ok": True, "stars": stars, "source": "synthetic"})
        settings = copy.deepcopy(defaults.DEFAULTS)
        settings["finish"].update(looks=["natural"], crop="none", chart=False, denoise=0.0, **more)
        finish.finish_one(src, src.parent / "f", settings, Reporter("test"), "a.cr2",
                          light={"camera": UNKNOWN, "filters": named})
        assert layout.at(src.parent / "f", "finish/colour_calibration.jpg").exists()
        photo = json.loads(layout.at(src.parent / "f", "finish/report.json").read_text(encoding="utf-8"))["colour"]["photometric"]
        return np.array(photo["matrix"]), photo["filter"]
    plain, info = run("no filter", (), [])
    assert not info["used"] and info["why"] == "no filter in the gear setup"
    changed, info = run("behind it", (LPRO,), [LPRO])
    assert info["used"] and info["filters"] == [LPRO["name"]] and np.abs(changed - plain).max() > 0.1
    same, info = run("named, not there", (), [LPRO])
    assert not info["used"] and np.allclose(same, plain)
    same, info = run("turned off", (LPRO,), [LPRO], filter_colour="off")
    assert "turned off" in info["why"] and np.allclose(same, plain)
