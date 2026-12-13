"""The processing history as XMP in finished JPEG and TIFF pictures (#238)."""
from __future__ import annotations

import numpy as np
import pytest

from astrocore import render, xmp


def _img(h=40, w=60):
    rng = np.random.default_rng(1)
    return rng.random((h, w, 3)).astype(np.float32)


HIST = {"tool": "deepskyproc", "version": "1.7.0", "astrocore": "1.20.0", "step": "finish",
        "object": "M42 - Great Orion Nebula",
        "options": {"stretch": "normal", "jpeg_quality": 95, "saturation": 1.2, "looks": ["natural", "hdr"],
                    "library": "C:\\Users\\someone\\Astro", "_internal": 1, "bad": float("nan")},
        "inputs": ["D:\\Astro\\M42\\combined_float32.tif", "2026-10-14 lights_120s (42 frames)"]}


@pytest.mark.parametrize("suffix", [".jpg", ".tif"])
def test_written_and_read_back(tmp_path, suffix):
    p = tmp_path / f"natural{suffix}"
    writer = render.write_jpeg if suffix == ".jpg" else render.write_tiff16
    writer(p, _img(), history={**HIST, "look": "natural"})
    h = xmp.read(p)
    assert h is not None
    assert h["tool"] == "deepskyproc" and h["version"] == "1.7.0" and h["astrocore"] == "1.20.0"
    assert h["step"] == "finish" and h["look"] == "natural" and h["object"].startswith("M42")
    assert h["creator_tool"] == "deepskyproc 1.7.0"
    assert h["event"]["action"] == "produced"
    assert h["event"]["softwareAgent"] == "deepskyproc 1.7.0 (astrocore 1.20.0)"
    assert "look natural" in h["event"]["parameters"]
    # file names only: no folders, no option that is a path, nothing private or unreadable
    assert h["inputs"] == ["combined_float32.tif", "2026-10-14 lights_120s (42 frames)"]
    assert h["options"] == {"stretch": "normal", "jpeg_quality": 95, "saturation": 1.2,
                            "looks": ["natural", "hdr"]}    # NaN, a path and _internal dropped
    raw = xmp.read_packet(p).decode("utf-8")
    assert "Users" not in raw and "D:" not in raw


@pytest.mark.parametrize("suffix", [".jpg", ".tif"])
def test_picture_still_reads(tmp_path, suffix):
    import cv2
    from PIL import Image
    img = _img()
    p = tmp_path / f"x{suffix}"
    (render.write_jpeg if suffix == ".jpg" else render.write_tiff16)(p, img, history=HIST)
    back = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
    assert back is not None and back.shape == (40, 60, 3)
    if suffix == ".tif":
        assert np.abs(back[..., ::-1].astype(np.float64) / 65535 - img).max() < 1e-4
    with Image.open(p) as im:
        im.load()
        assert im.size == (60, 40)
        data = im.info.get("xmp") if suffix == ".jpg" else im.tag_v2.get(700)
        assert data and b"deepskyproc" in (data if isinstance(data, bytes) else bytes(data))


def test_current_history_and_none(tmp_path):
    plain = tmp_path / "plain.jpg"
    render.write_jpeg(plain, _img())
    assert xmp.read(plain) is None                      # no history set: nothing written
    with xmp.processing(HIST):
        p = tmp_path / "in_block.tif"
        render.write_tiff16(p, _img())
        look = xmp.with_look("hdr")
    assert xmp.read(p)["tool"] == "deepskyproc"
    assert look["look"] == "hdr" and xmp.current() is None
    assert xmp.with_look("hdr") is None


@pytest.mark.parametrize("suffix", [".jpg", ".tif"])
def test_rewrite_replaces(tmp_path, suffix):
    p = tmp_path / f"x{suffix}"
    (render.write_jpeg if suffix == ".jpg" else render.write_tiff16)(p, _img(), history=HIST)
    assert xmp.embed(p, {**HIST, "look": "eye"})
    assert xmp.read(p)["look"] == "eye"
    if suffix == ".jpg":
        assert p.read_bytes().count(xmp.JPEG_HEADER) == 1


def test_big_options_left_out_of_a_jpeg(tmp_path):
    p = tmp_path / "x.jpg"
    big = {**HIST, "options": {f"k{i}": "v" * 100 for i in range(1000)}}
    render.write_jpeg(p, _img(), history=big)
    h = xmp.read(p)
    assert h["tool"] == "deepskyproc" and "options" not in h


def test_bad_files_are_left_alone(tmp_path):
    p = tmp_path / "x.jpg"
    p.write_bytes(b"not a picture")
    assert xmp.embed(p, HIST) is False
    assert p.read_bytes() == b"not a picture"
    assert xmp.read(p) is None
    assert xmp.embed(tmp_path / "x.png", HIST) is False


def test_history_looks_up_versions():
    import astrocore
    h = xmp.history("astrocore", None, "finish", {"a": 1}, [r"C:\x\y.tif"], "M31", optics="135mm")
    assert h["version"] == astrocore.__version__ and h["object"] == "M31" and h["optics"] == "135mm"
    assert xmp.history("no_such_tool_x", None, "finish")["version"] == ""
