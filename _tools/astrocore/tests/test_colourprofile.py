"""#1229: every finished JPEG, PNG and 16-bit TIFF carries an sRGB profile (a grey one a grey profile), its
pixels unchanged; linear files carry none; the profiles are the same bytes every time."""
import importlib.util
import io
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.append(str(Path(__file__).resolve().parents[2] / "dev"))
import borrowed  # noqa: E402
from astrocore import colourprofile, cvfiles, render, xmp  # noqa: E402
from astrocore.lucky import sources  # noqa: E402

TOOLS = Path(__file__).resolve().parents[2]
RNG = np.random.default_rng(3)
RGB = RNG.random((40, 56, 3)).astype(np.float32)
GREY = RNG.random((40, 56)).astype(np.float32)


def _pixels(path):
    return cvfiles.imread(path, -1)


@pytest.mark.parametrize("ext", [".jpg", ".tif"])
@pytest.mark.parametrize("grey", [False, True])
def test_render_pictures_carry_it(tmp_path, ext, grey):
    img = GREY if grey else RGB
    path = tmp_path / f"natural{ext}"
    with xmp.processing({"tool": "deepskyproc", "version": "1.0", "step": "finish"}):
        (render.write_jpeg if ext == ".jpg" else render.write_tiff16)(path, img)
    plain = tmp_path / f"plain{ext}"
    if ext == ".jpg":
        cvfiles.imwrite(plain, render._bgr(render._to_int(img, 255, np.uint8)), [1, 95])
    else:
        cvfiles.imwrite(plain, render._bgr(render._to_int(img, 65535, np.uint16)))
    assert colourprofile.read(path) == colourprofile.profile(grey)
    assert np.array_equal(_pixels(path), _pixels(plain))              # the image itself is untouched
    assert xmp.read(path)["tool"] == "deepskyproc"                     # and the history is still there
    from PIL import Image
    with Image.open(path) as im:
        assert im.info.get("icc_profile") == colourprofile.profile(grey)


@pytest.mark.parametrize("ext", [".png", ".jpg", ".tif"])
@pytest.mark.parametrize("grey", [False, True])
def test_lucky_pictures_carry_it(tmp_path, ext, grey):
    img = (GREY if grey else RGB) * (65535 if ext == ".tif" else 255)
    img = img.astype(np.uint16 if ext == ".tif" else np.uint8)
    path, plain = tmp_path / f"final{ext}", tmp_path / f"plain{ext}"
    sources.imwrite(path, img)
    cvfiles.imwrite(plain, img)
    assert colourprofile.read(path) == colourprofile.profile(grey)
    assert np.array_equal(_pixels(path), _pixels(plain))
    from PIL import Image
    with Image.open(path) as im:
        assert im.info.get("icc_profile") == colourprofile.profile(grey)
        im.load()


def test_twice_replaces(tmp_path):
    path = tmp_path / "final.png"
    sources.imwrite(path, (RGB * 255).astype(np.uint8))
    size = path.stat().st_size
    assert colourprofile.embed(path) and path.stat().st_size == size


def test_linear_files_carry_none(tmp_path):
    sources.imwrite(tmp_path / "stack_linear.tif", (RGB * 65535).astype(np.uint16))
    sources.imwrite(tmp_path / "noise.tif", RGB)                                 # float32
    render.write_tiff16(tmp_path / "comet_linear.tif", RGB)
    render.write_float(tmp_path / "stack_float32.tif", RGB)
    for name in ("stack_linear.tif", "noise.tif", "comet_linear.tif", "stack_float32.tif"):
        assert colourprofile.read(tmp_path / name) is None, name


def test_a_file_that_cant_take_it_is_left_alone(tmp_path):
    bad = tmp_path / "broken.jpg"
    bad.write_bytes(b"not a picture")
    assert not colourprofile.embed(bad) and bad.read_bytes() == b"not a picture"


def test_the_profiles_are_made_the_same_every_time():
    spec = importlib.util.spec_from_file_location("make_srgb_icc", TOOLS / "dev" / "make_srgb_icc.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.srgb() == colourprofile.profile(False) and mod.sgray() == colourprofile.profile(True)


def test_the_profile_is_srgb():
    """Against LittleCMS's own sRGB: colours come through within one step of 255."""
    ImageCms = pytest.importorskip("PIL.ImageCms")
    from PIL import Image
    ours = ImageCms.ImageCmsProfile(io.BytesIO(colourprofile.profile()))
    ref = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
    a = (RNG.random((32, 32, 3)) * 255).astype(np.uint8)
    out = np.asarray(ImageCms.profileToProfile(Image.fromarray(a), ours, ref, renderingIntent=1)).astype(int)
    assert np.abs(out - a).max() <= 1


@pytest.mark.parametrize("ext", [".jpg", ".png", ".tif"])
def test_astroprocs_viewer_shows_them_as_before(tmp_path, ext, monkeypatch):
    """AstroProc's window reads pictures with Qt: a tagged picture gives the same pixels as an untagged one."""
    borrowed.need("PySide6.QtGui", monkeypatch)
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QImage
    img = (RGB * (65535 if ext == ".tif" else 255)).astype(np.uint16 if ext == ".tif" else np.uint8)
    tagged, plain = tmp_path / f"final{ext}", tmp_path / f"plain{ext}"
    sources.imwrite(tagged, img)
    cvfiles.imwrite(plain, img)
    a, b = QImage(str(tagged)), QImage(str(plain))
    assert not a.isNull() and a.colorSpace().isValid()
    a8, b8 = a.convertToFormat(QImage.Format.Format_RGB888), b.convertToFormat(QImage.Format.Format_RGB888)
    assert bytes(a8.constBits()) == bytes(b8.constBits())      # (QImage's == also compares the colour space)
