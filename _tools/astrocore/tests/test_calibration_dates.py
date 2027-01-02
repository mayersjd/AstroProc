"""Darks, flats and bias frames in a target's folder that were shot on another date than its lights (#1743). A date with
nothing else isn't a night: its frames are for the nights of the photos lying nearest to them."""
import copy
import zipfile

import numpy as np
import pytest

from astrocore import calib_library as CL
from astrocore import calibrate as C
from astrocore import frames as F
from astrocore import inventory as I
from astrocore import readers as R
from astrocore import sessions as S
from astrocore.defaults import DEFAULTS
from astrocore.exifcache import ExifCache

H, W = 48, 64
CAMERA = "Astro Camera"
R.install()


def write(path, kind, when, exp=60.0, band="", focal=1000.0):
    """A FITS frame that says what it is; kind "" leaves that out, and when "" the time."""
    path.parent.mkdir(parents=True, exist_ok=True)
    R.write_fits(path, np.full((H, W), 1000), {
        "EXPTIME": exp, "INSTRUME": CAMERA, "GAIN": 90, "FOCALLEN": focal, **({"IMAGETYP": kind} if kind else {}),
        **({"DATE-OBS": when} if when else {}), **({"FILTER": band} if band else {})})


def shoot(folder, kind, day, n=10, hour=22, **how):
    for i in range(n):
        write(folder / f"{kind or 'x'}_{day}_{hour}{i:02d}{how.get('band', '')}.fits", kind, f"{day}T{hour:02d}:{i:02d}:00" if day else "", **how)


def nights(lib, hints=True, **general):
    st = copy.deepcopy(DEFAULTS)
    st["general"].update(general)
    st["inventory"]["folder_hints"] = hints
    return {s.night: s for s in S.resolve_sessions(lib, st, ExifCache(None))[1]}


def sets(session):
    """What the night's inventory makes of its darks, flats and bias frames."""
    made = []
    for p in session.files:
        kind = I.folder_hint(p, session.target) or F.declared_frame_type(p)
        ex = F.read_exif(p)
        f = F.Frame(path=p, cls=kind if kind in CL.CAL_KINDS else "light", optics=F.optics_label(ex.get("focal_mm", 0), "telescope", ex.get("filter", "")))
        f.take(ex)
        f.night = F.night_of(f.timestamp)
        made.append(f)
    return CL.session_sets(made, session.night)


def picks(session, exp=60.0, optics="1000mm"):
    """The dark and the flat that come first for the night's lights."""
    return tuple(next((s.id for s in CL.candidates(sets(session), role, CAMERA, 90, exp, session.night, optics)), "none")
                 for role in ("dark", "flat"))


@pytest.mark.parametrize("how", ["folders", "headers", "zip"])
def test_every_night_gets_the_later_darks_and_flats(tmp_path, how):
    """Two nights, and darks and flats shot a few days later: known by folder, by header, or in a zip file."""
    t = tmp_path / "M 8"
    for day in ("2099-01-01", "2099-01-05"):
        shoot(t / day, "Light", day)
    at = {"folders": (tmp_path / "x" / "Darks", tmp_path / "x" / "Flats")}.get(how, (tmp_path / "x", tmp_path / "x"))
    say = ("", "") if how == "folders" else ("Dark", "Flat")
    shoot(at[0], say[0], "2099-01-08", hour=14)
    shoot(at[1], say[1], "2099-01-08", hour=15, exp=1.0)
    if how == "zip":
        with zipfile.ZipFile(t / "Calibration.zip", "w") as z:
            for p in sorted((tmp_path / "x").iterdir()):
                z.write(p, p.name)
    else:
        (tmp_path / "x").rename(t / "Calibration")
    got = nights(tmp_path)
    assert list(got) == ["2099-01-01", "2099-01-05"]
    for s in got.values():
        assert len(s.files) == 30
        assert picks(s) == ("target/dark_ISO90_60s_2099-01-08", "target/flat_ISO90_1s_2099-01-08")


def test_a_nights_own_come_first_and_stay_its_own(tmp_path):
    """The first night has flats of its own, so it keeps them; the second doesn't get those, but the later ones."""
    t = tmp_path / "M 8"
    shoot(t, "Light", "2099-01-01")
    shoot(t, "Flat", "2099-01-01", hour=23, exp=1.0)
    shoot(t, "Light", "2099-01-05")
    shoot(t, "Flat", "2099-01-08", exp=1.0)
    got = nights(tmp_path)
    assert list(got) == ["2099-01-01", "2099-01-05"]
    assert picks(got["2099-01-01"])[1] == "night 2099-01-01/flat_ISO90_1s"
    assert [s.id for s in sets(got["2099-01-05"])] == ["target/flat_ISO90_1s_2099-01-08"]


def test_frames_in_one_nights_folder_are_that_nights(tmp_path):
    t = tmp_path / "M 8"
    for day, after in (("2099-01-01", "2099-01-02"), ("2099-01-05", "2099-01-06")):
        shoot(t / day / "Lights", "Light", day)
        shoot(t / day / "Flats", "", after, hour=18, exp=1.0)
    for day, s in nights(tmp_path).items():
        assert {p.split("M 8")[1][1:11] for p in s.files} == {day} and len(s.files) == 20


def test_each_time_they_were_shot_is_a_set_of_its_own(tmp_path):
    """Flats of two dates differ by their dust, and two optics by everything: never one master. A batch that goes on
    past noon, where one night ends, stays one; so do frames without a time."""
    t = tmp_path / "M 8"
    shoot(t / "Lights", "Light", "2099-01-20")
    shoot(t / "Flats", "", "2099-01-03", exp=1.0)
    shoot(t / "Flats", "", "2099-01-15", exp=1.0)
    shoot(t / "Flats", "", "2099-01-15", hour=23, exp=1.0, focal=200.0)
    shoot(t / "Darks", "", "2099-01-10", hour=11)
    shoot(t / "Darks", "", "2099-01-10", hour=13)
    shoot(t / "Bias", "", "", exp=0.001)
    (s,) = nights(tmp_path).values()
    assert {(c.id, len(c.files)) for c in sets(s)} == {
        ("target/flat_ISO90_1s_2099-01-03", 10), ("target/flat_ISO90_1s_2099-01-15", 10), ("target/flat_ISO90_1s_2099-01-15#2", 10),
        ("target/dark_ISO90_60s_2099-01-10", 20), ("target/bias_ISO90_1-1000s_undated", 10)}
    assert picks(s)[1] == "target/flat_ISO90_1s_2099-01-15" and picks(s, optics="200mm")[1] == "target/flat_ISO90_1s_2099-01-15#2"


def test_a_date_with_a_photo_is_a_night(tmp_path):
    """One light among the flats, or folder names that aren't to be trusted (--no-folder-hints): nothing moves."""
    t = tmp_path / "M 8"
    shoot(t, "Light", "2099-01-01")
    shoot(t / "Flats", "", "2099-01-05", exp=1.0)
    assert list(nights(tmp_path)) == ["2099-01-01"]
    assert list(nights(tmp_path, hints=False)) == ["2099-01-01", "2099-01-05"]
    shoot(t, "Light", "2099-01-05", n=1, hour=23)
    assert list(nights(tmp_path)) == ["2099-01-01", "2099-01-05"]


def test_a_few_lights_arent_passed_over_for_many_darks(tmp_path):
    """Three lights and twenty later darks: the lights are the target's only night, so they are processed."""
    t = tmp_path / "M 8"
    shoot(t, "Light", "2099-01-01", n=3)
    shoot(t, "Dark", "2099-01-05", n=20)
    (s,) = nights(tmp_path, min_session_files=5).values()
    assert s.night == "2099-01-01" and s.small and len(s.files) == 23


def test_a_target_with_no_photos_is_as_before(tmp_path):
    shoot(tmp_path / "M 8" / "Darks", "", "2099-01-01")
    shoot(tmp_path / "M 8" / "Flats", "", "2099-01-05")
    assert {n: len(s.files) for n, s in nights(tmp_path).items()} == {"2099-01-01": 10, "2099-01-05": 10}


def test_their_master_is_built_once_for_all_nights(tmp_path):
    """Kept with the calibration library's masters, unless each run is to have its own."""
    where = {s: {"source": s, "camera": CAMERA} for s in ("session", "target", "library")}
    for share, kept in ((True, {"target", "library"}), (False, set())):
        places = {s: C._master_dest((where, {"share_library_masters": share}, tmp_path / "shared", tmp_path / "run"), s, "dark", "k")
                  for s in where}
        assert {s for s, p in places.items() if tmp_path / "shared" in p.parents} == kept
