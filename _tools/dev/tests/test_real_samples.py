"""dev/real_samples.py (#1540): a sample set holds the pixels asked for and nothing personal, and one that does isn't
let through. The originals here are made up, with everything in them that a real camera or program may add."""
import datetime as dt
import io
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("rawpy")
TOOLS = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(TOOLS / "dev"), str(TOOLS / "sample_data"), str(TOOLS / "astrocore")]

import dng  # noqa: E402
import real_samples as RS  # noqa: E402

from astrocore import frames  # noqa: E402

H, W = 120, 160
SECRET = "Jane Doe"
GEAR = {"version": 1, "cameras": [{"name": "Acme A1 (2x2)", "exif": ["Acme A1 (2x2)"]}, {"name": "Acme V1", "exif": ["Acme V1"]}], "setups": []}


def original(path: Path, seed: int) -> np.ndarray:
    """A camera raw with a GPS position, an owner and a serial number. Its pixels."""
    rng = np.random.default_rng(seed)
    img = rng.normal(600, 20, (H, W)).round()
    img[10:12, 20:22] = 4095                                 # a full star
    add = dng._IFD.add

    def add_owner(self, tag, typ, values):
        add(self, tag, typ, values)
        if tag == 33434:                                     # in the Exif directory, beside the exposure
            add(self, 42032, dng.ASCII, SECRET)              # CameraOwnerName
            add(self, 42033, dng.ASCII, "SN-0123456")        # BodySerialNumber
    dng._IFD.add = add_owner
    try:
        dng.write_dng(path, img, black=[128, 128, 127, 127], white=4095, make="Acme", model="A1", exposure_s=20, iso=3200,
                      when=dt.datetime(2026, 1, 15, 20, 7, 22), gps=(51.4779, -0.0015, 45.0))
    finally:
        dng._IFD.add = add
    return img


def ser(path: Path, n: int = 12) -> np.ndarray:
    vid = np.random.default_rng(3).integers(0, 65535, (n, 40, 60), dtype="<u2")
    times = np.arange(n, dtype="<i8") * 100000 + 638000000000000000
    path.parent.mkdir(parents=True, exist_ok=True)
    head = RS._SER.pack(b"LUCAM-RECORDER", 0, 8, 0, 60, 40, 16, n, SECRET.encode(), b"Acme V1", b"at home", int(times[0]) - 144000000000,
                        int(times[0]))
    path.write_bytes(head + vid.tobytes() + times.tobytes())
    return vid


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    top = tmp_path_factory.mktemp("sets")
    img = original(top / "photos" / "M42" / "IMG_0001.dng", 1)
    vid = ser(top / "photos" / "Jupiter" / "a.ser")
    recipe = {"id": "test-1", "title": "A test", "tool": "deepskyproc", "credit": "Ann Example", "licence": "CC BY 4.0",
              "licence_url": "https://creativecommons.org/licenses/by/4.0/", "about": "A test.", "gear": GEAR, "site": None,
              "photos": [{"files": ["M42/IMG_0001.dng"], "to": "M42/2026-01-15/Light_{n:02d}.dng", "crop": [8, 4, 96, 80], "average": 2,
                          "camera": "Acme A1 (2x2)"}],
              "videos": [{"file": "Jupiter/a.ser", "to": "Jupiter/2026-01-10/a.ser", "crop": [10, 6, 32, 24], "frames": [2, 5],
                          "camera": "Acme V1", "settings": {"Gain": "300", "Exposure": "10ms"}}]}
    return {"top": top, "zip": RS.make(recipe, top / "photos", top / "out"), "img": img, "vid": vid, "recipe": recipe}


def test_the_originals_do_hold_what_must_not_come_along(made):
    data = (made["top"] / "photos" / "M42" / "IMG_0001.dng").read_bytes()
    assert SECRET.encode() in data and b"SN-0123456" in data
    assert 34853 in {t for t, _k, _v in RS.tiff_values(data)}, "a GPS position"
    assert RS.check_dng("x", data, "", {"Acme A1"}), "and the check sees it"


def test_a_photo_keeps_its_pixels_and_what_the_tools_read(made, tmp_path):
    with zipfile.ZipFile(made["zip"]) as z:
        f = Path(z.extract("M42/2026-01-15/Light_01.dng", tmp_path))
    got, meta = frames.read_raw_mosaic(f)
    img = made["img"][4:84, 8:104]
    want = np.empty((40, 48))
    for y in (0, 1):
        for x in (0, 1):
            want[y::2, x::2] = img[y::2, x::2].reshape(20, 2, 24, 2).mean(axis=(1, 3))
    full = np.zeros_like(want, bool)
    full[2:4, 6:8] = True                                     # the star at 10..11, 20..21: one block of each colour
    assert np.array_equal(got[~full], np.rint(want)[~full])
    assert (got[full] == 4095).all() and meta["white"] == 4095, "a block with a full pixel is full"
    assert [meta["black"][c] for c in np.ravel(meta["cfa"])] == [128, 128, 127, 127]
    exif = frames.read_raw_exif(f, gps=True)
    assert exif["timestamp"].startswith("2026-01-15T20:07:22") and exif["exposure_s"] == 20 and exif["iso"] == 3200
    assert "A1 (2x2)" in exif["camera"] and not exif.get("gps")


def test_a_video_keeps_its_frames_and_times(made):
    with zipfile.ZipFile(made["zip"]) as z:
        data = z.read("Jupiter/2026-01-10/a.ser")
        assert z.read("Jupiter/2026-01-10/a.CameraSettings.txt").decode() == "[Acme V1]\nGain=300\nExposure=10ms\n"
    got = np.frombuffer(data, "<u2", 5 * 24 * 32, RS._SER.size).reshape(5, 24, 32)
    assert np.array_equal(got, made["vid"][2:7, 6:30, 10:42])
    times = np.frombuffer(data, "<i8", 5, RS._SER.size + got.nbytes)
    assert list(times) == [638000000000000000 + 100000 * i for i in range(2, 7)]


def test_nothing_personal_comes_along(made):
    assert RS.check(made["zip"]) == []
    with zipfile.ZipFile(made["zip"]) as z:
        blob = b"".join(z.read(n) for n in z.namelist())
        site = json.loads(z.read(RS.SITE))
    assert not [w for w in (SECRET, "SN-0123456", "at home", str(made["top"])) if w.encode() in blob]
    assert site["latitude"] is None and site["name"] == ""
    assert b"Ann Example, CC BY 4.0" in blob and b"averaging blocks of 2 x 2" in blob, "the credit, and that it was changed"


FITS_CAM = "Acme M9 (2x2)"
FITS_GEAR = {"version": 1, "cameras": [{"name": FITS_CAM, "exif": [FITS_CAM]}], "setups": []}


@pytest.fixture(scope="module")
def comet(tmp_path_factory):
    """A set from FITS files that hold an observatory's position, an observer and a local time, as real ones do."""
    from astrocore import readers
    top = tmp_path_factory.mktemp("comet")
    rng = np.random.default_rng(5)
    light = rng.integers(60, 400, (40, 60)) * 16
    light[7, 9] = 65535                                      # a full star
    (top / "in").mkdir()
    old = {"IMAGETYP": "LIGHT", "EXPTIME": 60.0, "DATE-OBS": "2026-01-13T10:42:49.565", "DATE-LOC": "2026-01-13T04:42:49.565", "GAIN": 90,
           "XPIXSZ": 3.8, "YPIXSZ": 3.8, "INSTRUME": "Acme M9", "FILTER": "L", "FOCALLEN": 1325.0, "SITELAT": 51.4779, "SITELONG": -0.0015,
           "OBSERVER": SECRET, "TELESCOP": "at home", "OBJECT": "a note"}
    readers.write_fits(top / "in" / "a.fits", light, old)
    dark = (np.full((40, 60), 0.0125, ">f4") + rng.normal(0, 1e-5, (40, 60))).astype(">f4")       # a master as PixInsight writes one
    cards = {"SIMPLE": "T", "BITPIX": -32, "NAXIS": 2, "NAXIS1": 60, "NAXIS2": 40, "IMAGETYP": "'Master Dark'", "EXPTIME": 60.0,
             "OBSGEO-B": 51.4779, "OBSERVER": f"'{SECRET}'", "DATE-OBS": "'2025-10-24T02:52:39'"}
    head = "".join(f"{f'{k:<8}= {v}':<80}" for k, v in cards.items()) + f"{'COMMENT by ' + SECRET:<80}" + f"{'END':<80}"
    (top / "in" / "d.fit").write_bytes(head.ljust(2880).encode() + dark.tobytes().ljust(11520, b"\0"))
    item = {"crop": [4, 2, 48, 36], "average": 2, "camera": FITS_CAM}
    recipe = {"id": "test-2", "title": "A comet", "tool": "cometproc", "credit": "Ann Example", "licence": "CC BY 4.0",
              "licence_url": "https://creativecommons.org/licenses/by/4.0/", "source": "https://example.org/comet/", "about": "A test.",
              "gear": FITS_GEAR, "site": None, "folder_settings": {"C2099 Z9/cometproc.json": {"general": {"night_split_hour": 18}}},
              "photos": [{**item, "files": ["a.fits"], "to": "C2099 Z9/2026-01-12/Light_{n:02d}.fits", "step": 8},
                         {**item, "files": ["d.fit"], "to": "C2099 Z9/2026-01-12/dark.fits", "header": {"GAIN": 90}}]}
    return {"top": top, "zip": RS.make(recipe, top / "in", top / "out"), "light": light, "dark": dark, "recipe": recipe}


def test_a_fits_photo_keeps_its_pixels_and_what_the_tools_read(comet, tmp_path):
    from astrocore import readers
    with zipfile.ZipFile(comet["zip"]) as z:
        z.extractall(tmp_path)
    folder = tmp_path / "C2099 Z9" / "2026-01-12"
    data, head = readers.read_fits_data(folder / "Light_01.fits")
    want = comet["light"][2:38, 4:52].reshape(18, 2, 24, 2).mean((1, 3))
    full = np.zeros((18, 24), bool)
    full[2, 2] = True                                        # the block with the full star in it
    assert data.shape == (18, 24) and data[2, 2] == 65535 and np.abs(data - want)[~full].max() <= 4 and not (data[~full] % 8).any()
    assert head["DATE-OBS"] == "2026-01-13T10:42:49.565" and head["EXPTIME"] == 60 and head["GAIN"] == 90 and head["FILTER"] == "L"
    assert head["XPIXSZ"] == 7.6 and head["FOCALLEN"] == 1325 and head["INSTRUME"] == FITS_CAM
    assert not {"DATE-LOC", "SITELAT", "SITELONG", "OBSERVER", "TELESCOP", "OBJECT"} & set(head)
    dark, head = readers.read_fits_data(folder / "dark.fits")
    assert np.abs(dark - 65535 * comet["dark"][2:38, 4:52].reshape(18, 2, 24, 2).mean((1, 3))).max() <= 0.51
    assert readers.is_master(head) and head["GAIN"] == 90 and "DATE-OBS" not in head


def test_nothing_personal_comes_along_from_fits_files(comet):
    with zipfile.ZipFile(comet["zip"]) as z:
        blob = b"".join(z.read(n) for n in z.namelist())
    assert RS.check(comet["zip"]) == [] and SECRET.encode() in (comet["top"] / "in" / "d.fit").read_bytes()
    assert not [w for w in (SECRET, "at home", "SITELAT", "OBSGEO", "DATE-LOC", "51.47") if w.encode() in blob]
    assert b"https://example.org/comet/" in blob and b"averaging blocks of 2 x 2 pixels;" in blob, "whose photos, and what was changed"


def test_each_personal_thing_in_a_fits_file_is_found(comet, tmp_path):
    name = "C2099 Z9/2026-01-12/Light_01.fits"
    with zipfile.ZipFile(comet["zip"]) as z:
        fine = z.read(name)
    end = fine.index(b"END" + b" " * 77)

    def card(text: str) -> bytes:
        return fine[:end] + text.ljust(80).encode() + fine[end:end + 80] + fine[end + 160:]
    cases = {"a position": card("SITELAT =              51.4779"), "a comment": card("COMMENT from the garden"), "a name": card(f"OBSERVER= '{SECRET}'"),
             "the time zone": card("DATE-LOC= '2026-01-13T04:42:49'"), "another camera": fine.replace(b"Acme M9 (2x2)", b"SN-0123456   "),
             "a note after a number": fine.replace(b"GAIN    =                   90", b"GAIN    = 90 / by Jane     ".ljust(30)),
             "something after the pixels": fine + b"\0" * 2880, "something in the padding": fine[:-1] + b"x",
             "something after the header": fine[:end + 160] + b"Jane" + fine[end + 164:]}
    assert RS.check(altered(comet["zip"], tmp_path / "fine.zip", {name: fine})) == []
    for what, data in cases.items():
        assert len(data) >= len(fine) and data != fine and RS.check(altered(comet["zip"], tmp_path / "bad.zip", {name: data})), what
    for what, data in {"a site": {"site": {"latitude": 51.5}}, "a text": {"general": {"note": "garden"}}, "a list": [1]}.items():
        assert RS.check(altered(comet["zip"], tmp_path / "bad.zip", {"C2099 Z9/cometproc.json": json.dumps(data).encode()})), what


def test_a_colour_fits_photo_is_refused(comet, tmp_path):
    from astrocore import readers
    readers.write_fits(tmp_path / "c.fits", np.full((8, 8), 500), {"IMAGETYP": "LIGHT", "BAYERPAT": "RGGB"})
    with pytest.raises(RS.SetError, match="only mono"):
        RS.fits_photo(tmp_path / "c.fits", tmp_path / "out.fits", {"crop": [0, 0, 8, 8], "camera": FITS_CAM})


def test_hot_pixels_are_taken_from_their_neighbours_and_stars_are_not():
    """A pixel that stands alone in every photo is hot; a star lights its neighbours too, however bright it is."""
    rng, (yy, xx) = np.random.default_rng(3), np.mgrid[0:120, 0:160]
    stars = [(40, 30, 50000.0), (120, 80, 3000.0), (90, 50, 600.0)]
    sky = 800 + sum(p * np.exp(-0.5 * ((xx - x) ** 2 + (yy - y) ** 2) / 2.0 ** 2) for x, y, p in stars)
    frame = sky + rng.normal(0, 30, sky.shape)
    hot = [(20, 100, 65535.0), (75, 70, 5000.0), (121, 95, 1700.0)]
    for x, y, v in hot:
        frame[y, x] = v
    found = RS.spikes(frame)
    assert {(int(x), int(y)) for y, x in np.argwhere(found)} == {(x, y) for x, y, _ in hot}
    clean = RS.without_hot(frame, found)
    assert np.array_equal(clean[~found], frame[~found]) and all(abs(clean[y, x] - sky[y, x]) < 60 for x, y, _ in hot)


def test_a_recipe_can_name_a_dark_for_the_hot_pixels(comet, tmp_path):
    from astrocore import readers
    for n in range(3):                                       # the same hot pixel in every photo, and not in the dark
        light = 1500 + np.random.default_rng(n).normal(0, 20, (40, 60))
        light[21, 31] = 65535
        readers.write_fits(tmp_path / f"{n}.fits", light, {"IMAGETYP": "LIGHT", "EXPTIME": 60.0, "DATE-OBS": f"2026-01-13T10:4{n}:00"})
    (tmp_path / "d.fit").write_bytes((comet["top"] / "in" / "d.fit").read_bytes())
    recipe = {**comet["recipe"], "id": "test-3", "photos": [{**comet["recipe"]["photos"][0], "files": [f"{n}.fits" for n in range(3)], "hot": "d.fit"}]}
    done = RS.make(recipe, tmp_path, tmp_path / "out")
    with zipfile.ZipFile(done) as z:
        z.extractall(tmp_path / "set")
        assert "hot pixels replaced by their neighbours" in z.read("README.txt").decode()
    for f in (tmp_path / "set").rglob("Light_*.fits"):
        assert readers.read_fits_data(f)[0].max() < 1700


def altered(src: Path, to: Path, change: dict[str, bytes], comment: bytes = b"") -> Path:
    with zipfile.ZipFile(src) as z, zipfile.ZipFile(to, "w") as out:
        for name in {*z.namelist(), *change}:
            out.writestr(zipfile.ZipInfo(name, RS.ZIP_DATE), change.get(name) or z.read(name))
        out.comment = comment
    return to


def a_dng(**more) -> bytes:
    f = Path(more.pop("folder")) / "x.dng"
    dng.write_dng(f, np.full((8, 8), 200), make="Acme", model="Acme A1 (2x2)", when=dt.datetime(2026, 1, 1), exposure_s=1, **more)
    return f.read_bytes()


def test_each_personal_thing_is_found(made, tmp_path):
    with zipfile.ZipFile(made["zip"]) as z:
        video = z.read("Jupiter/2026-01-10/a.ser")
    light = "M42/2026-01-15/Light_01.dng"
    fine = a_dng(folder=tmp_path, rights="Ann Example, CC BY 4.0")
    head = lambda **v: RS._SER.pack(*[v.get(k, d) for k, d in zip(  # noqa: E731
        ("id", "lu", "colour", "little", "w", "h", "depth", "n", "observer", "camera", "telescope", "local", "utc"),
        RS._SER.unpack(video[:RS._SER.size]), strict=True)]) + video[RS._SER.size:]
    cases = {
        "a GPS position": {light: a_dng(folder=tmp_path, rights="Ann Example, CC BY 4.0", gps=(51.5, 0.0, 1.0))},
        "somebody else's name": {light: a_dng(folder=tmp_path, rights=SECRET)},
        "something after the pixels": {light: fine + b"more"},
        "an observer": {"Jupiter/2026-01-10/a.ser": head(observer=SECRET.encode())},
        "a telescope": {"Jupiter/2026-01-10/a.ser": head(telescope=b"at home")},
        "the time zone": {"Jupiter/2026-01-10/a.ser": head(local=5)},
        "another camera": {"Jupiter/2026-01-10/a.ser": head(camera=b"SN-0123456")},
        "something after the frames": {"Jupiter/2026-01-10/a.ser": video + b"more"},
        "a note in the settings": {"Jupiter/2026-01-10/a.CameraSettings.txt": b"[Acme V1]\nNotes=from the garden\n"},
        "a path": {RS.README: b"made in D:\\Photos"},
        "a home folder": {RS.GEAR: json.dumps({**GEAR, "folders": {"/home/jane/astro": "x"}}).encode()},
        "a site": {RS.SITE: json.dumps({**RS.EMPTY_SITE, "latitude": 51.5, "longitude": 0.0}).encode()},
        "a photo with a thumbnail": {"M42/preview.jpg": b"\xff\xd8"},
    }
    assert RS.check(altered(made["zip"], tmp_path / "fine.zip", {light: fine})) == []
    for what, change in cases.items():
        assert RS.check(altered(made["zip"], tmp_path / "bad.zip", change)), what
    assert RS.check(altered(made["zip"], tmp_path / "bad.zip", {}, b"by Jane"))
    assert RS.check(altered(made["zip"], tmp_path / "site.zip", cases["a site"]), site=True) == [], "an eclipse may name its place"


def test_a_set_that_is_not_fit_is_not_left_there(made, tmp_path):
    recipe = {**made["recipe"], "about": "Taken in D:\\Photos\\Jane"}
    with pytest.raises(RS.SetError, match="a path on a computer"):
        RS.make(recipe, made["top"] / "photos", tmp_path / "out")
    assert not list((tmp_path / "out").iterdir())


@pytest.mark.parametrize("crop", [[1, 0, 32, 32], [0, 0, 34, 32], [128, 0, 64, 32]])
def test_a_crop_that_would_mix_the_colours_or_leave_the_photo_is_refused(crop):
    with pytest.raises(RS.SetError):
        RS.cut(np.zeros((H, W)), crop, 4)


def test_two_part_packing_gives_the_same_pixels(tmp_path):
    rawpy = pytest.importorskip("rawpy")
    img = np.random.default_rng(5).integers(0, 65535, (46, 62)).astype(np.uint16)
    dng.write_dng(tmp_path / "a.dng", img, when=dt.datetime(2026, 1, 1), exposure_s=1, matrix=np.eye(3), black=0, white=65535)
    with rawpy.imread(io.BytesIO((tmp_path / "a.dng").read_bytes())) as raw:
        assert np.array_equal(raw.raw_image_visible, img)


def test_the_published_list_is_right():
    """sample_data/real_samples.json: every set complete, with a checksum, from this repository's releases, in its gear's words."""
    sys.path.insert(0, str(TOOLS / "astrogui"))
    from astrogui.core import realsample
    entries = json.loads((TOOLS / realsample.LIST).read_text(encoding="utf-8"))["sets"]
    sets = realsample.read_sets(TOOLS)
    assert entries and len(sets) == len(entries), "an entry isn't right, so the window leaves it out"
    assert len({s.id for s in sets}) == len({s.sha256 for s in sets}) == len(sets)
    for s in sets:
        assert (TOOLS / s.tool).is_dir() and s.url.endswith(f"/{s.id}.zip") and s.licence_url.startswith("https://")
        assert s.unpacked >= s.size * 0.9
