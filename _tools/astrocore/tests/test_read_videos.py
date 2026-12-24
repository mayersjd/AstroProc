"""Compressed videos are read on several threads, and upright ones without turning every frame (#1082), with the
same frames."""
import shutil
import struct

import cv2
import numpy as np
import pytest

from astrocore.lucky import sidebyside, sources

W, H, N = 320, 192, 24
# the rotation matrix of a track header (tkhd) for a video to be turned clockwise by so many degrees (ISO 14496-12)
MATRIX = {90: (0, 1, -1, 0), 180: (-1, 0, 0, -1), 270: (0, -1, 1, 0)}


def _clip(path):
    """A small MP4 whose frames all differ, and have no symmetry."""
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 30.0, (W, H))
    assert out.isOpened()
    yy, xx = np.mgrid[0:H, 0:W]
    for i in range(N):
        fr = np.dstack([xx * 255 // W, yy * 255 // H, (xx + yy) * 255 // (W + H)]).astype(np.uint8)
        cv2.circle(fr, (60 + 6 * i, 50 + 2 * i), 14, (240, 230, 20 + 8 * i), -1)
        out.write(fr)
    out.release()
    return path


def _turned(src, dst, degrees):
    """A copy whose track header asks for its frames to be turned, as a phone held upright writes it."""
    data = bytearray(src.read_bytes())
    at = data.index(b"tkhd") + 4
    at += (4 + 32 + 16) if data[at] == 1 else (4 + 20 + 16)
    assert struct.unpack(">9i", data[at:at + 36]) == (65536, 0, 0, 0, 65536, 0, 0, 0, 1 << 30)
    a, b, c, d = (v * 65536 for v in MATRIX[degrees])
    data[at:at + 36] = struct.pack(">9i", a, b, 0, c, d, 0, 0, 0, 1 << 30)
    dst.write_bytes(data)
    return dst


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    return _clip(tmp_path_factory.mktemp("video") / "clip.mp4")


def _frames(path, indices=None, **video):
    src = sources.open_source(path, **video)
    out = {i: np.array(fr) for i, fr in src.iter_frames(indices)}
    src.close()
    return src, out


def _same(a, b):
    return a.keys() == b.keys() and all(np.array_equal(a[i], b[i]) for i in a)


def test_the_frames_are_the_same_for_any_number_of_threads(clip):
    _src, one = _frames(clip, threads=1)
    assert len(one) == N
    for n in (2, 3, 8):
        assert _same(one, _frames(clip, threads=n)[1])
    some = _frames(clip, [3, 4, 11], threads=4)[1]
    assert list(some) == [3, 4, 11] and all(np.array_equal(some[i], one[i]) for i in some)


@pytest.mark.parametrize("degrees", [90, 180, 270])
def test_an_upright_video_gives_the_same_frames_without_turning_them(clip, tmp_path, degrees):
    path = _turned(clip, tmp_path / f"turned {degrees}.mp4", degrees)
    src, whole = _frames(path, threads=1)
    assert (src.width, src.height) == ((W, H) if degrees == 180 else (H, W))
    # OpenCV did turn them, the way the test expects
    asis = _frames(clip, threads=1)[1]
    assert _same(whole, {i: np.rot90(f, {90: -1, 180: 2, 270: 1}[degrees]) for i, f in asis.items()})
    view, turned = _frames(path, turned_views=True, threads=3)
    assert _same(whole, turned)
    assert (view.width, view.height) == (src.width, src.height)
    first = next(view.iter_frames())[1]
    assert not first.flags["OWNDATA"], "the frame was turned as a whole"


def test_a_video_that_needs_no_turn_is_handed_over_as_it_is(clip):
    assert _same(_frames(clip, threads=1)[1], _frames(clip, turned_views=True)[1])


def test_an_opencv_that_cannot_be_asked_still_reads(clip, monkeypatch):
    want = _frames(clip, threads=1)[1]
    monkeypatch.delattr(cv2, "CAP_PROP_N_THREADS")
    monkeypatch.delattr(cv2, "CAP_PROP_ORIENTATION_META")
    assert _same(want, _frames(clip, turned_views=True, threads=4)[1])


def test_a_file_ffmpeg_cannot_open_is_left_to_opencv(clip, monkeypatch):
    real = cv2.VideoCapture
    monkeypatch.setattr(sources.cv2, "VideoCapture",
                        lambda path, *how: real("no such file.mp4") if how else real(path))
    assert len(_frames(clip, threads=4)[1]) == N


def test_a_cut_short_video_gives_the_same_frames(clip, tmp_path):
    """A video whose data end early: the frames before the gap are the same for any number of threads."""
    path = tmp_path / "cut.mp4"
    shutil.copy(clip, path)
    data = bytearray(path.read_bytes())
    at, moov = data.index(b"mdat"), data.index(b"moov")
    assert at < moov
    cut = at + (moov - at) * 2 // 3
    data[cut:moov - 4] = bytes(moov - 4 - cut)
    path.write_bytes(data)
    one = _frames(path, threads=1)[1]
    assert 0 < len(one) <= N
    many = _frames(path, threads=4)[1]
    good = [i for i in one if i < N // 2]
    assert good and all(np.array_equal(one[i], many[i]) for i in good)


def _threads_here(_rep):
    return sources.decode_threads()


def test_how_many_threads_decode(monkeypatch):
    monkeypatch.setattr(sources._resources, "cores_to_use", lambda: 28)
    assert sources.decode_threads() == sources.DECODE_THREADS
    monkeypatch.setattr(sources, "DECODE_SHARE", 3)
    assert sources.decode_threads() == 3
    monkeypatch.setattr(sources, "DECODE_SHARE", 14)
    assert sources.decode_threads() == sources.DECODE_THREADS


def test_captures_side_by_side_share_the_threads():
    from astrocore.lucky.events import Kept
    assert [r for _i, r, _s in sidebyside.run(_threads_here, [(), ()], 2, 3, Kept("test"))] == [3, 3]


@pytest.mark.parametrize("dtype", [np.uint8, np.uint16])
def test_grey_of_a_turned_view_is_the_same(dtype):
    from astrocore.lucky.imgutil import grey
    img = np.random.default_rng(4).integers(0, np.iinfo(dtype).max, (61, 90, 3), dtype=dtype)
    for k in range(4):
        for view in (np.rot90(img, k), np.rot90(img, k)[5:50, 7:44], np.rot90(img, k)[:1], np.rot90(img, k)[:, :1]):
            assert np.array_equal(grey(view), cv2.cvtColor(view.copy(), cv2.COLOR_BGR2GRAY))
