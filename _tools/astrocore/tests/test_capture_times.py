"""When a photo was taken (#983): its EXIF time or a FITS header's, else the time in its name. The file's own date,
which is when it was copied, only groups photos that say nothing else into bursts: it never dates them (#1728)."""
from __future__ import annotations

import datetime as dt
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import frames, readers  # noqa: E402
from astrocore.lucky import captures, sources  # noqa: E402

COPIED = dt.datetime(2026, 1, 12, 9, 0, 0).timestamp()       # every file's date: two days later


def _jpeg(path: Path, taken: dt.datetime | None = None):
    from PIL import Image
    im = Image.fromarray(np.zeros((24, 32, 3), np.uint8))
    path.parent.mkdir(parents=True, exist_ok=True)
    if taken is None:
        im.save(path)
    else:
        ex = Image.Exif()
        ex[0x0132] = f"{taken:%Y:%m:%d %H:%M:%S}"             # DateTime
        im.save(path, exif=ex)
    os.utime(path, (COPIED, COPIED))
    return path


def test_the_exif_time_comes_first(tmp_path):
    taken = dt.datetime(2026, 1, 10, 3, 0, 5)
    p = _jpeg(tmp_path / "20260110_040000.jpg", taken)
    assert captures._taken_time(p, "images") == taken.timestamp()


def test_then_the_name_and_never_the_files_date(tmp_path):
    p = _jpeg(tmp_path / "20260110_030005.jpg")
    assert captures._taken_time(p, "images") == dt.datetime(2026, 1, 10, 3, 0, 5).timestamp()
    assert captures._taken_time(_jpeg(tmp_path / "IMG_0001.jpg"), "images") is None


def test_the_reader_says_when_the_time_is_the_files_date(tmp_path):
    readers.install()
    assert frames.read_exif(_jpeg(tmp_path / "a.jpg"))["timestamp_from"] == "file date"
    assert "timestamp_from" not in frames.read_exif(_jpeg(tmp_path / "b.jpg", dt.datetime(2026, 1, 10, 3, 0, 5)))


def test_bursts_copied_together_stay_apart(tmp_path):
    """Two bursts ten minutes apart, their files all with the same date, with and without EXIF."""
    for folder, exif in (("exif", True), ("names", False)):
        for minute in (0, 10):
            for s in range(8):
                t = dt.datetime(2026, 1, 10, 3, minute, s)
                _jpeg(tmp_path / folder / "Jupiter" / f"{t:%Y%m%d_%H%M%S}.jpg", t if exif else None)
        cat = captures.scan(tmp_path / folder, {"Jupiter": []}, probe_frames=False, singles=False)
        assert [c["n_frames"] for c in cat["captures"]] == [8, 8], folder
        starts = sorted(c["start_utc"] for c in cat["captures"])
        assert [s[14:16] for s in starts] == ["00", "10"], folder


def test_a_photo_without_a_date_goes_through_the_inventory(tmp_path):
    """The reader's note that a time is only the file's date is no field of a frame: a deep-sky run crashed on it when
    it made the frames again from the workers' answers (#1045)."""
    readers.install()
    values, _small = frames.process_file(str(_jpeg(tmp_path / "a.jpg")))
    assert "timestamp_from" not in values
    assert frames.Frame(**values).timestamp.startswith("2026-01-12")


def test_a_ser_without_frame_times_starts_at_its_header_date(tmp_path):
    """A SER cut short loses its trailer of frame times: its header's date is the start, after a time in the
    file's name and only when it can be real (#1161)."""
    t0 = dt.datetime(2026, 1, 10, 3, 0, 5, tzinfo=dt.timezone.utc).timestamp()
    frames = np.zeros((4, 32, 32), np.uint8)

    def record(name: str, start: float) -> dict:
        path, _ = sources.write_ser(tmp_path / name, frames, times=[start + k for k in range(4)])
        path.write_bytes(path.read_bytes()[:-8 * 4])
        return captures.video_record(path)

    assert record("jupiter.ser", t0)["start_utc"] == "2026-01-10T03:00:05Z"
    assert record("2026-01-10-0512_0.ser", t0)["start_utc"] == "2026-01-10T05:12:00Z"
    assert record("old_clock.ser", 0.0)["start_utc"] is None

def _cube(path: Path, n: int = 4, **cards) -> Path:
    """A FITS cube of a textured surface, its file's date COPIED."""
    path.parent.mkdir(parents=True, exist_ok=True)
    g = np.random.default_rng(n)
    readers.write_fits(path, np.rint(g.normal(20000, 1500, (n, 48, 64))), cards)
    os.utime(path, (COPIED, COPIED))
    return path


def test_a_fits_cube_without_an_end_time_keeps_its_start(tmp_path):
    """#1727: DATE-OBS alone dates a cube, so captures of two days are neither filed under the day their files were
    copied nor joined into one mosaic."""
    sun = tmp_path / "Sun"
    _cube(sun / "a.fits", **{"DATE-OBS": "2024-06-01T10:00:00"})
    _cube(sun / "b.fits", **{"DATE-OBS": "2024-06-09T15:00:00"})
    _cube(sun / "c.fits", **{"DATE-OBS": "2024-06-09T15:02:00", "DATE-END": "2024-06-09T15:02:04"})
    cat = captures.scan(tmp_path, {"Sun": []})
    got = {Path(c["id"]).name: c for c in cat["captures"]}
    assert {k: (c["date"], c["start_utc"]) for k, c in got.items()} == {
        "a": ("2024-06-01", "2024-06-01T10:00:00Z"), "b": ("2024-06-09", "2024-06-09T15:00:00Z"),
        "c": ("2024-06-09", "2024-06-09T15:02:00Z")}
    assert all(c["frame_kind"] == "surface" for c in got.values())
    groups = captures.mosaic_groups(cat["captures"])
    assert [[Path(c["id"]).name for c in g] for g in groups] == [["b", "c"]]


def test_files_that_dont_say_when_are_undated(tmp_path):
    """#1728: no date in the header, the EXIF data or the name: a burst is still a burst, its files being written
    together, but it gets no start time, so the Moon's phase isn't worked out for the day it was copied."""
    _cube(tmp_path / "Moon" / "cube.fits")
    for i in range(3):
        _cube(tmp_path / "Moon" / "stills" / f"m{i}.fits", n=1)
        _jpeg(tmp_path / "Moon" / "2026-05-01" / f"IMG_{i}.jpg")
    cat = captures.scan(tmp_path, {"Moon": []}, probe_frames=False)
    got = {c["id"]: c for c in cat["captures"]}
    assert {k: (c["n_frames"], c["start_utc"], c["duration_s"], c["date"]) for k, c in got.items()} == {
        "Moon/cube": (4, None, None, None), "Moon/stills/m0_burst3": (3, None, None, None),
        "Moon/2026-05-01/IMG_0_burst3": (3, None, None, "2026-05-01")}        # (its folder gives the day)


def test_a_burst_with_one_silent_photo_keeps_its_start(tmp_path):
    t = dt.datetime.fromtimestamp(COPIED)
    for i in range(3):
        _jpeg(tmp_path / "Moon" / f"IMG_{i}.jpg", None if i == 1 else t + dt.timedelta(seconds=i))
    (c,) = captures.scan(tmp_path, {"Moon": []}, probe_frames=False)["captures"]
    assert (c["n_frames"], c["start_utc"], c["duration_s"]) == (3, captures.fmt_utc(COPIED), None)


def test_undated_close_ups_are_counted_for_the_warning():
    def cap(name, **kw):
        return {"id": f"Sun/a/{name}", "frame_kind": "surface", "start_utc": None, **kw}
    caps = [cap("1"), cap("2"), cap("3", process="no"), cap("4", frame_kind="disc"), cap("5", start_utc="2026-05-01T09:00:00Z"),
            {**cap("x"), "id": "Sun/b/1"}]
    assert captures.undated_close_ups(caps) == {"Sun/a": 2}
