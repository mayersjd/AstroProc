"""Pictures read and written on any path (#463).

On Windows, cv2.imread and cv2.imwrite open the file through a narrow path, so a folder such as
``Ästrofotos Über Ω`` loses every picture: imwrite returns False without raising, imread returns None.
Linux takes UTF-8 paths, so here those two are replaced by versions that fail the same way on any
path that isn't plain ASCII, and every astrocore reader and writer must still work."""
import cv2
import numpy as np
import pytest

from astrocore import cvfiles, readers, render, starlayers
from astrocore.lucky import sources

NON_ASCII = "Ästrofotos Über Ω"


@pytest.fixture
def windows_cv2(monkeypatch, tmp_path):
    """cv2.imread / cv2.imwrite as on Windows with a non-ASCII path; returns such a folder."""
    real_read, real_write = cv2.imread, cv2.imwrite

    def narrow(path):
        return not str(path).isascii()

    monkeypatch.setattr(cv2, "imread", lambda p, *a: None if narrow(p) else real_read(p, *a))
    monkeypatch.setattr(cv2, "imwrite", lambda p, *a: False if narrow(p) else real_write(p, *a))
    folder = tmp_path / NON_ASCII
    folder.mkdir()
    return folder


def test_the_stand_in_fails_like_windows(windows_cv2):
    img = np.zeros((4, 4, 3), np.uint8)
    assert cv2.imwrite(str(windows_cv2 / "a.png"), img) is False
    assert cv2.imread(str(windows_cv2 / "a.png")) is None


@pytest.mark.parametrize("suffix,dtype", [(".png", np.uint8), (".jpg", np.uint8), (".tif", np.uint16),
                                          (".tif", np.float32)])
def test_round_trip(windows_cv2, suffix, dtype):
    rng = np.random.default_rng(1)
    img = (rng.random((20, 30, 3)) * (255 if dtype == np.uint8 else 1000)).astype(dtype)
    p = windows_cv2 / "sub folder" / f"picture{suffix}"
    cvfiles.imwrite(p, img)                                   # makes the folder too
    back = cvfiles.imread(p)
    assert back.shape == img.shape and back.dtype == img.dtype
    if suffix != ".jpg":
        assert np.array_equal(back, img)


def test_missing_and_failed():
    assert cvfiles.imread("/no/such/folder/x.png") is None
    with pytest.raises(OSError):
        cvfiles.imwrite("/tmp/astrocore_cvfiles_test.not-a-picture-format", np.zeros((4, 4), np.uint8))


def test_astrocore_readers_and_writers(windows_cv2):
    rgb = np.random.default_rng(2).random((24, 32, 3)).astype(np.float32)
    render.write_tiff16(windows_cv2 / "a.tif", rgb)
    render.write_jpeg(windows_cv2 / "a.jpg", rgb)
    render.write_float(windows_cv2 / "a_float32.tif", rgb)
    for name in ("a.tif", "a.jpg", "a_float32.tif"):
        assert (windows_cv2 / name).stat().st_size > 0, name
    assert np.allclose(render.read_float(windows_cv2 / "a_float32.tif"), rgb)
    assert starlayers._read_tiff(windows_cv2 / "a.tif").shape == rgb.shape
    mosaic, _ = readers._image_mosaic(windows_cv2 / "a.tif")
    assert mosaic.shape[:2] == rgb.shape[:2]
    sources.imwrite(windows_cv2 / "b.png", (rgb * 255).astype(np.uint8))
    assert sources._imread(windows_cv2 / "b.png").shape == rgb.shape


def test_video_writer(tmp_path):
    p = tmp_path / NON_ASCII / "clip.mp4"
    vw = cvfiles.video_writer(p, "mp4v", 10, (64, 48))
    for _ in range(3):
        vw.write(np.zeros((48, 64, 3), np.uint8))
    vw.release()
    assert p.stat().st_size > 0
    with pytest.raises(OSError):
        cvfiles.video_writer(tmp_path, "mp4v", 10, (64, 48))     # a folder, not a file
