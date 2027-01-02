"""Ready-made calibration masters, as PixInsight and Siril write them (#1391)."""
import copy
import math
import zipfile

import numpy as np
import pytest

from astrocore import calib_library as CL
from astrocore import calibrate as C
from astrocore import frames as F
from astrocore import inventory as I
from astrocore import readers as R
from astrocore import sessions as S
from astrocore import xisf
from astrocore.defaults import DEFAULTS
from astrocore.exifcache import ExifCache

H, W = 64, 96
R.install()
CAMERA = "Astro Camera (1) (ASCO"                # cut short by the capture program; the masters say "Astro Camera (1)"
RNG = np.random.default_rng(3)
DARK = (800 + RNG.normal(0, 4, (H, W))).round()
DARK[10, 20] = 30000                             # a hot pixel
FLAT = (30000 * (1 - 0.3 * ((np.mgrid[0:H, 0:W][1] - W / 2) / W) ** 2)).round()


def float_fits(path, data, header, history=()):
    """A FITS file of 32-bit floats, with HISTORY cards."""
    cards = [("SIMPLE", "T"), ("BITPIX", "-32"), ("NAXIS", "2"), ("NAXIS1", str(data.shape[1])), ("NAXIS2", str(data.shape[0]))]
    cards += [(k, f"'{v}'" if isinstance(v, str) else repr(v)) for k, v in header.items()]
    text = "".join(f"{f'{k:<8}= {v:>20}':<80}" for k, v in cards)
    text += "".join(f"{'HISTORY ' + h:<80}" for h in history) + f"{'END':<80}"
    raw = data.astype(">f4").tobytes()
    path.write_bytes((text + " " * (-len(text) % 2880)).encode("ascii") + raw + b"\0" * (-len(raw) % 2880))
    return path


def _library(tmp_path, how):
    """A photo library with one master dark and one master flat in a folder that names no kind. how: "full" (16-bit,
    every keyword there), or "fits" / "xisf": floats from 0 to 1 without gain and focal length."""
    lib = tmp_path / how
    d = lib / "Cameras" / "Mono"
    d.mkdir(parents=True)
    for name, kind, exp, data in (("masterDark", "Master Dark", 60.0, DARK), ("masterFlat", "Master Flat", 0.01, FLAT)):
        hdr = {"IMAGETYP": kind, "EXPTIME": exp, "INSTRUME": "Astro Camera (1)", "DATE-OBS": "2099-01-02T03:00:00"}
        if how == "full":
            R.write_fits(d / f"{name}.fits", data, {**hdr, "GAIN": 90, "FOCALLEN": 1000.0, "STACKCNT": 20})
        elif how == "fits":
            float_fits(d / f"{name}.fit", data / 65535, hdr, ["ImageIntegration.numberOfImages: 20"])
        else:
            xisf.write(d / f"{name}.xisf", (data / 65535).astype(np.float32), hdr)
    return lib


def _sets(lib):
    st = copy.deepcopy(DEFAULTS)
    return CL.scan_library(lib, st["general"], ExifCache(None))


def _light(**k):
    return F.Frame(**{"path": "/x/l.fits", "camera": CAMERA, "iso": 90, "exposure_s": 60.0, "optics": "1000mm", "cls": "light",
                      "width": W, "height": H, **k})


def _plan(sets, **k):
    st = copy.deepcopy(DEFAULTS)
    st["inventory"]["flat_check"] = False
    return I.plan_group("g", [_light(**k)], sets, "2099-01-01", st, {}, {})


def _calibrated(tmp_path, lib):
    """A light calibrated by the masters that the plan picks from a library."""
    sets, warns = _sets(lib)
    assert not warns
    row = _plan(sets)
    by_id = {s.id: s for s in sets}
    made = {}
    for role in ("dark", "flat"):
        s = by_id[row[role]]
        made[role] = C._build(role, s.files, str(tmp_path / f"{lib.name}_{role}.npy"), 3.0, None, 0.05)
    cal = C.Calibrator(tmp_path, {"g": {"dark": made["dark"]["file"], "flat": made["flat"]["file"],
                                        "flat_mask": made["flat"]["mask_file"], "bias": None, "hot": None}})
    light = (DARK + 5000 * FLAT / FLAT.max()).round().astype(np.float32)
    img, _ = cal.apply(light, "g", {"black": [0.0], "cfa": [[0, 1], [3, 2]], "clip": 65535.0})
    return img, row


@pytest.mark.parametrize("how", ["fits", "xisf"])
def test_masters_from_0_to_1_calibrate_like_16_bit_ones(tmp_path, how):
    want, full = _calibrated(tmp_path, _library(tmp_path, "full"))
    lib = _library(tmp_path, how)
    got, row = _calibrated(tmp_path, lib)
    assert np.abs(got - want).max() < 0.02 and want.std() / want.mean() < 0.001          # ADU; and the light is even
    assert row["dark"].endswith(("masterDark.fit", "masterDark.xisf")) and row["flat"] != "none"
    assert "a ready-made master that doesn't say its gain, so check" in row["notes"]
    assert "a ready-made master that doesn't say its focal length, so check" in row["notes"]
    assert any("doesn't say its gain" in w for w in I.plan_warnings([row], _sets(lib)[0], "2099-01-01", None)[1])
    assert "ready-made" not in full["notes"]
    assert row["flat_bias"] == row["flat_dark"] == "none" and "flat has no dark flat" not in row["notes"]


def test_what_a_master_says(tmp_path):
    p = float_fits(tmp_path / "a.fit", DARK / 65535, {"IMAGETYP": "Master Dark", "EXPTIME": 60.0},
                   ["ImageIntegration.numberOfImages: 20"])
    assert R.master_info(p) == {"combined": 20, "size": [W, H], "missing": ["gain", "focal length", "camera"]}
    assert F.read_exif(p)["master"]["combined"] == 20
    img, meta = F.read_mosaic(p)
    assert np.allclose(img, DARK, atol=0.01) and meta["white"] == 65535
    R.write_fits(tmp_path / "b.fits", DARK, {"IMAGETYP": "Dark"})
    assert R.master_info(tmp_path / "b.fits") is None and "master" not in F.read_exif(tmp_path / "b.fits")
    assert R.is_master({"IMAGETYP": "DARK", "STACKCNT": 30}) and not R.is_master({"IMAGETYP": "DARK", "STACKCNT": 1})
    assert not R.is_master({"IMAGETYP": "Master Light", "STACKCNT": 30})


def test_float_frames_in_adu_stay_as_they_are(tmp_path):
    p = float_fits(tmp_path / "a.fit", DARK, {"IMAGETYP": "Dark"})
    assert np.array_equal(F.read_mosaic(p)[0], DARK.astype(np.float32))


def _master(name, kind="dark", exp=60.0, iso=90, size=(W, H), missing=(), camera="Astro Camera (1)", optics="1000mm", n=20):
    return CL.CalSet(id=name, kind=kind, camera=camera, iso=iso, exposure_s=exp, files=[f"/c/{name}.fit"], optics=optics,
                     date="2098-12-01", master={"combined": n, "size": list(size), "missing": list(missing)})


def test_a_master_that_does_not_fit_is_named_with_the_reason():
    sets = [_master("d300", exp=300.0), _master("dbin", size=(W // 2, H // 2)), _master("dgain", iso=200),
            _master("dcam", camera="Other"), _master("f500", kind="flat", optics="500mm")]
    row = _plan(sets)
    assert row["dark"] == row["flat"] == "none"
    for said in ("d300.fit: 300s, not 60s", "dbin.fit: 48 x 32 px, not 96 x 64", "dgain.fit: ISO or gain 200, not 90",
                 "and 1 more", "f500.fit: optics '500mm', not '1000mm'"):
        assert said in row["notes"], said


def test_a_similar_camera_name_needs_the_same_size_and_a_master():
    longer = _master("a", camera=CAMERA + "M)")
    assert CL.why_not(longer, "dark", CAMERA, 90, 60.0, size=(W, H)) == ""
    assert "another camera" in CL.why_not(longer, "dark", CAMERA, 90, 60.0)              # the lights' size isn't known
    ordinary = CL.CalSet(id="b", kind="dark", camera="Canon EOS 6D Mark II", iso=90, exposure_s=60.0, files=["b"] * 9)
    assert "another camera" in CL.why_not(ordinary, "dark", "Canon EOS 6D", 90, 60.0, size=(W, H))


def test_which_master_comes_first():
    """One that gives everything it is matched by, then the nearest date; and a master isn't a set of one frame."""
    sure, unsure = _master("sure"), _master("unsure", iso=0, missing=["gain"])
    unsure.date = "2099-01-01"
    few = CL.CalSet(id="few", kind="dark", camera=CAMERA, iso=90, exposure_s=60.0, files=["f"], date="2099-01-01")
    got = [s.id for s in CL.candidates([unsure, few, sure], "dark", CAMERA, 90, 60.0, "2099-01-01", size=(W, H))]
    assert got == ["sure", "unsure", "few"]
    assert math.isclose(CL.scaled_noise(_master("m", n=0), 60.0), 1 / math.sqrt(CL.ASSUMED_COMBINED))


def test_a_master_among_a_nights_own_frames(tmp_path):
    p = float_fits(tmp_path / "m.fit", DARK / 65535, {"IMAGETYP": "Master Dark", "EXPTIME": 60.0, "INSTRUME": "Astro Camera (1)"})
    R.write_fits(tmp_path / "d.fits", DARK, {"IMAGETYP": "Dark", "EXPTIME": 60.0, "INSTRUME": "Astro Camera (1)", "GAIN": 90})
    frames = [F.Frame(path=str(q), camera="Astro Camera (1)", exposure_s=60.0, cls="dark", iso=iso, optics="telescope")
              for q, iso in ((p, 0), (tmp_path / "d.fits", 90))]
    sets = CL.session_sets(frames, "2099-01-01")
    assert sorted((bool(s.master), s.optics, len(s.files)) for s in sets) == [(False, "telescope", 1), (True, "", 1)]


# ---------------------------------------------------------------------------- masters in a target's folder (#1734)
def _write(path, kind, when, exp=60.0, band="", **more):
    path.parent.mkdir(parents=True, exist_ok=True)
    hdr = {"IMAGETYP": kind, "EXPTIME": exp, "INSTRUME": "Astro Camera (1)", "DATE-OBS": when, **({"FILTER": band} if band else {}), **more}
    if kind.startswith("Master"):
        return float_fits(path, (DARK if "Dark" in kind else FLAT) / 65535, hdr)
    R.write_fits(path, DARK, {**hdr, "GAIN": 90, "FOCALLEN": 1000.0})


def _made_months_before(where):
    """A dark of 60 s and one of 300 s, and a flat for each of three filters."""
    for exp in (60.0, 300.0):
        _write(where / f"masterDark_{exp:.0f}.fit", "Master Dark", "2098-10-24T03:00:00", exp)
    for band in ("Ha", "OIII", "SII"):
        _write(where / f"masterFlat_{band}.fit", "Master Flat", "2098-10-18T03:00:00", 1.0, band)


def _nights(lib, **general):
    st = copy.deepcopy(DEFAULTS)
    st["general"].update(general)
    _, sessions, _ = S.resolve_sessions(lib, st, ExifCache(None))
    return {s.night: s for s in sessions}


def _sets_of(session):
    """What a night's inventory makes of its masters."""
    made = [F.Frame(path=p, camera="Astro Camera (1)", cls=F.declared_frame_type(p), optics="telescope") for p in session.files
            if R.master_info(p)]
    return CL.session_sets(made, session.night)


@pytest.mark.parametrize("zipped", [False, True])
def test_masters_in_a_targets_folder_serve_all_its_nights(tmp_path, zipped):
    """Made months before, in a folder or a zip: no night of their own, and every night's lights get the dark of their
    exposure and the flat of their filter."""
    target = tmp_path / "M 8"
    for night in ("2099-01-01", "2099-01-05"):
        for i, band in enumerate(("Ha", "OIII", "SII") * 4):
            _write(target / night / f"{band}_{i}.fits", "Light", f"{night}T22:{i:02d}:00", band=band)
    _made_months_before(tmp_path / "made")
    if zipped:
        with zipfile.ZipFile(target / "Masters G90.zip", "w") as z:
            for p in sorted((tmp_path / "made").iterdir()):
                z.write(p, p.name)
    else:
        (tmp_path / "made").rename(target / "Masters G90")
    nights = _nights(tmp_path)
    assert sorted(nights) == ["2099-01-01", "2099-01-05"]
    for night, session in nights.items():
        assert len(session.files) == 12 + 5
        sets = _sets_of(session)
        assert {s.source for s in sets} == {"target"}
        for band in ("Ha", "OIII", "SII"):
            row = _plan(sets, optics=f"1000mm+{band}")
            assert (row["dark"], row["flat"]) == ("target/masterDark_60.fit", f"target/masterFlat_{band}.fit"), (night, band)


def test_masters_beside_one_nights_lights_stay_that_nights(tmp_path):
    """The photos nearest to a master say which nights it is for, not its date; darks near it aren't photos of the target."""
    target = tmp_path / "M 8"
    for night in ("2099-01-01", "2099-01-05"):
        for i in range(10):
            _write(target / night / "raw" / f"{i}.fits", "Light", f"{night}T22:{i:02d}:00")
        _write(target / night / "Masters" / f"flat of {night}.fit", "Master Flat", "2098-10-18T03:00:00", 1.0)
    for i in range(3):
        _write(target / "Calibration" / f"{i}.fits", "Dark", f"2099-01-05T23:5{i}:00")
    _write(target / "Calibration" / "dark for all.fit", "Master Dark", "2098-10-18T03:00:00")
    for night, session in _nights(tmp_path).items():
        assert sorted(s.id for s in _sets_of(session)) == ["target/dark for all.fit", f"target/flat of {night}.fit"]


def test_a_small_night_is_no_bigger_for_its_masters(tmp_path):
    """Two lights and five masters aren't a night of seven frames, when the target has a full one."""
    target = tmp_path / "M 8"
    for i in range(12):
        _write(target / f"a{i}.fits", "Light", f"2099-01-01T22:{i:02d}:00")
    for i in range(2):
        _write(target / f"b{i}.fits", "Light", f"2099-01-05T22:{i:02d}:00")
    _made_months_before(target / "Masters")
    assert list(_nights(tmp_path, min_session_files=6)) == ["2099-01-01"]


def test_masters_without_lights_are_still_listed(tmp_path):
    _made_months_before(tmp_path / "M 8")
    assert sum(len(s.files) for s in _nights(tmp_path).values()) == 5


def test_which_place_comes_first(tmp_path):
    """The night's own, then the target folder's, then the library's, also when that one is nearer in time. Two masters
    of one name keep apart."""
    own, near, far = (_master(n) for n in ("own", "library", "target"))
    own.source, far.source, near.date = "session", "target", "2099-01-01"
    got = [s.id for s in CL.candidates([near, far, own], "dark", CAMERA, 90, 60.0, "2099-01-01", size=(W, H))]
    assert got == ["own", "target", "library"]
    for folder in ("a", "b"):
        _write(tmp_path / folder / "m.fit", "Master Dark", "2098-10-24T03:00:00")
    frames = [F.Frame(path=str(tmp_path / d / "m.fit"), cls="dark") for d in ("a", "b")]
    assert [s.id for s in CL.session_sets(frames, "2099-01-01")] == ["target/m.fit", "target/b/m.fit"]


def test_old_masters_dont_lengthen_the_night():
    def frame(when, cls):
        return F.Frame(path=when, timestamp=when, cls=cls)
    night = [frame("2099-01-01T22:00:00", "light"), frame("2099-01-02T03:00:00", "light"), frame("2099-01-02T05:00:00", "dark")]
    span = I.time_span([*night, frame("2098-10-18T03:00:00", "flat")])
    assert (span["first"], span["last"]) == ("2099-01-01T22:00:00", "2099-01-02T05:00:00")
    assert I.time_span(night[2:])["first"] == "2099-01-02T05:00:00"                 # a night of darks alone


def test_each_master_flat_is_a_set_of_its_own(tmp_path):
    """Flats of several filters lie together; combined, they would fit none."""
    d = tmp_path / "Cameras" / "Mono" / "Flats"
    d.mkdir(parents=True)
    for name in "RGB":
        float_fits(d / f"{name}.fit", FLAT / 65535, {"IMAGETYP": "Master Flat", "EXPTIME": 0.01, "INSTRUME": "Astro Camera (1)"})
    sets, _ = _sets(tmp_path)
    assert [(s.kind, len(s.files)) for s in sets] == [("flat", 1)] * 3 and len({s.id for s in sets}) == 3
