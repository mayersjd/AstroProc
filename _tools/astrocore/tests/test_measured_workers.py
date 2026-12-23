"""#327: inventory, calibration masters and the stack's measuring step size their workers from
measured memory per pixel and the frames' real size (resources.plan), not the 8-megapixel rule."""
import contextlib
import csv
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import calibrate, inventory, resources as R, stack  # noqa: E402

GB = 1e9


class Rep:
    def __init__(self):
        self.msgs = []

    def info(self, m):
        self.msgs.append(("info", m))

    def warning(self, m):
        self.msgs.append(("warning", m))

    def progress(self, *a, **k):
        pass


def _free(monkeypatch, gb, cpus=17):
    monkeypatch.setattr(R, "available_ram", lambda: gb * GB)
    monkeypatch.setattr(R, "total_ram", lambda: None)
    monkeypatch.setattr(R.os, "cpu_count", lambda: cpus)


def test_measured_kinds():
    for kind in ("frame_inventory", "master", "measure"):
        assert 10 < R.BYTES_PER_PX[kind] < 100
    assert R.DEFAULT_PIXELS == 24_000_000


def test_manifest_pixels():
    rows = [{"width": "4000", "height": "3000"}, {"width": "6000", "height": "4000"},
            {"width": "", "height": ""}, {"width": "x", "height": "2"}, {}]
    assert inventory.manifest_pixels(rows) == 24_000_000
    assert inventory.manifest_pixels([{"width": "3000.0", "height": "2000"}]) == 6_000_000
    assert inventory.manifest_pixels([]) == R.DEFAULT_PIXELS
    assert inventory.manifest_pixels([{"width": "nan", "height": "1"}, {}]) == R.DEFAULT_PIXELS


def _manifest(tmp_path, w, h):
    with open(tmp_path / "manifest.csv", "w", newline="", encoding="utf-8") as fh:
        wr = csv.DictWriter(fh, ["path", "width", "height"])
        wr.writeheader()
        wr.writerow({"path": "a.fits", "width": w, "height": h})
    return tmp_path


def test_masters_from_frame_size(monkeypatch, tmp_path):
    _free(monkeypatch, 16)
    (tmp_path / "s").mkdir()
    (tmp_path / "b").mkdir()
    assert calibrate._master_workers(_manifest(tmp_path / "s", 3000, 2000), {"workers": 0}, Rep()) == 15   # of 17 threads
    rep = Rep()
    big = calibrate._master_workers(_manifest(tmp_path / "b", 9576, 6388), {"workers": 0}, rep)
    per = R.OVERHEAD + R.BYTES_PER_PX["master"] * 9576 * 6388          # ~4 GB for a 61-megapixel camera
    assert big == int(0.85 * 16 * GB // per) == 3
    assert rep.msgs and "calibration masters" in rep.msgs[0][1]
    # the setting is kept, with a warning when it won't fit
    rep = Rep()
    assert calibrate._master_workers(tmp_path / "b", {"workers": 4}, rep) == 4
    assert rep.msgs[0][0] == "warning"


def test_masters_without_manifest(monkeypatch, tmp_path):
    _free(monkeypatch, 64)
    assert calibrate._master_workers(tmp_path, {"workers": 0}, Rep()) == 15
    _free(monkeypatch, 2)
    per = R.OVERHEAD + R.BYTES_PER_PX["master"] * R.DEFAULT_PIXELS
    assert calibrate._master_workers(tmp_path, {"workers": 0}, Rep()) == max(1, int(0.85 * 2 * GB // per))


def test_inventory_from_first_file(monkeypatch):
    _free(monkeypatch, 3)
    seen = []

    def read(p):
        seen.append(Path(p).name)
        return np.zeros((6388, 9576), np.uint16), {}

    monkeypatch.setattr(inventory._frames, "read_mosaic", read)
    n = inventory._inventory_workers([(Path("first.cr3"), "")] + [(Path("other.cr3"), "")] * 99, {"workers": 0}, Rep())
    per = R.OVERHEAD + R.BYTES_PER_PX["frame_inventory"] * 9576 * 6388
    assert seen == ["first.cr3"] and n == int(0.85 * 3 * GB // per)

    def broken(p):
        raise OSError("unreadable")

    monkeypatch.setattr(inventory._frames, "read_mosaic", broken)
    per = R.OVERHEAD + R.BYTES_PER_PX["frame_inventory"] * R.DEFAULT_PIXELS
    many = [(Path("x.cr3"), "")] * 100
    assert inventory._inventory_workers(many, {"workers": 0}, Rep()) == int(0.85 * 3 * GB // per)
    assert inventory._inventory_workers(many, {"workers": 2}, Rep()) == 2
    _free(monkeypatch, 64)
    assert inventory._inventory_workers(many, {"workers": 0}, Rep()) == 15        # of 17 threads
    assert inventory._inventory_workers(many[:4], {"workers": 0}, Rep()) == 4     # one for each file


def test_measure_from_group_frames(monkeypatch):
    _free(monkeypatch, 4)
    asked = []

    @contextlib.contextmanager
    def pool(max_workers, threads=None):
        asked.append(max_workers)
        yield None

    monkeypatch.setattr(stack._workers, "pool", pool)
    rows = [{"fwhm_px": "3.0", "width": "9576", "height": "6388"}]
    ss = {"max_stars": 400, "saturation_level": 0.98}
    rep = Rep()
    stack._measure_group("cal", {"workers": 0}, "g", [], rep, rows, ss, 5.0)
    per = R.OVERHEAD + R.BYTES_PER_PX["measure"] * 9576 * 6388
    assert asked == [int(0.85 * 4 * GB // per)]
    assert rep.msgs and rep.msgs[0][1].startswith("g: measuring")
    stack._measure_group("cal", {"workers": 3}, "g", [], Rep(), rows, ss, 5.0)
    assert asked[-1] == 3
