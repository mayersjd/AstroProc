"""Where a run's files go (layout.py, #1757), and that a run from before AstroProc 2.0 is still found."""
import importlib.util
import sys
from pathlib import Path, PureWindowsPath

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import layout as L  # noqa: E402

PLACES = {
    "finish/natural.jpg": "finished/natural.jpg", "finish/natural.tif": "finished/natural.tif", "finish/structure_ls.jpg": "finished/structure_ls.jpg",
    "finish/animation.mp4": "finished/animation.mp4", "final.png": "finished/final.png", "hdr/corona_natural_black-moon.tif":
    "finished/corona_natural_black-moon.tif", "hdr/contacts/C2_run01_best.jpg": "finished/contacts/C2_run01_best.jpg",
    "composite/phases/phase_01_165817.jpg": "finished/phases/phase_01_165817.jpg", "timelapse/eclipse_timelapse_smooth.mp4":
    "finished/eclipse_timelapse_smooth.mp4", "ring/ring_natural.jpg": "finished/ring_natural.jpg", "lunar/moon_totality_natural.jpg":
    "finished/moon_totality_natural.jpg",
    "stack.fits": "linear/stack.fits", "stack_float32.tif": "linear/stack_float32.tif", "combined.xisf": "linear/combined.xisf",
    "finish/linear_prepared.fits": "linear/linear_prepared.fits", "finish/h_alpha.fits": "linear/h_alpha.fits",
    "finish/comet_linear_float32.tif": "linear/comet_linear_float32.tif", "stack_linear.tif": "linear/stack_linear.tif", "best_frames.ser": "linear/best_frames.ser",
    "hdr/corona_linear_float32.tif": "linear/corona_linear_float32.tif", "lunar/moon_totality_linear.tif": "linear/moon_totality_linear.tif",
    "noise_linear.tif": "details/noise_linear.tif", "preview.jpg": "details/preview.jpg", "preview.tif": "details/preview.tif",
    "report.json": "details/report.json", "finish/report.json": "details/finish/report.json", "hdr/report.json": "details/hdr/report.json",
    "finish/chart.jpg": "details/finish/chart.jpg", "finish/adjust.npz": "details/finish/adjust.npz", "manifest.csv": "details/manifest.csv",
    "calibration/calibration.json": "details/calibration/calibration.json", "stages/01_inventory.jpg": "details/stages/01_inventory.jpg",
    "contact_sheets/light.jpg": "details/contact_sheets/light.jpg", "contact_sheets/contact.jpg": "details/contact_sheets/contact.jpg",
    "stacks/stacks.csv": "stacks/details/stacks.csv",
    "session.json": "session.json", "note.txt": "note.txt", "starred.txt": "starred.txt"}


@pytest.mark.parametrize("name", PLACES)
def test_where_a_file_goes(tmp_path, name):
    assert L.new(tmp_path, name) == L.at(tmp_path, name) == tmp_path / PLACES[name]
    L.to(tmp_path, name).write_text("x")
    assert (tmp_path / PLACES[name]).is_file()


@pytest.mark.parametrize("name", PLACES)
def test_a_run_from_before_is_read_where_it_is_and_never_moved(tmp_path, name):
    was = tmp_path / name.replace("finish/", "finished/")
    was.parent.mkdir(parents=True, exist_ok=True)
    was.write_text("x")
    assert L.at(tmp_path, name) == L.to(tmp_path, name) == was and [p for p in tmp_path.rglob("*") if p.is_file()] == [was]


def test_a_look_that_someone_named_is_a_finished_picture(tmp_path):
    assert L.at(tmp_path, "finish/my own.jpg", L.FINISHED) == tmp_path / "finished" / "my own.jpg"


def test_a_stages_folder_finds_its_files_wherever_they_are(tmp_path):
    new, old = tmp_path / "new" / "details" / "hdr", tmp_path / "old" / "hdr"
    assert L.beside(new, "corona_linear_float32.tif", True) == tmp_path / "new" / "linear" / "corona_linear_float32.tif"
    assert L.beside(new, "report.json") == new / "report.json"
    old.mkdir(parents=True)
    (old / "report.json").write_text("{}")
    assert L.beside(old, "report.json") == old / "report.json"
    assert L.beside(tmp_path, "natural.jpg") == tmp_path / "natural.jpg", "a folder that isn't a stage's holds its files itself"


def test_the_result_of_a_file(tmp_path):
    r = tmp_path / "300mm"
    for name in ("linear/combined.fits", "details/report.json", "details/finish/report.json", "finished/natural.jpg"):
        p = r / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x")
        assert L.result_of(p) == r == L.result_of(p.parent)
    plain = tmp_path / "before" / "combined.fits"
    plain.parent.mkdir()
    plain.write_text("x")
    assert L.result_of(plain) == plain.parent == L.result_of(plain.parent)


def test_a_nights_stacks_are_found_in_both(tmp_path):
    for p in ("stacks/a/details/report.json", "stacks/b/report.json", "stacks/details/stacks.csv", "stacks/c/linear/stack.fits"):
        (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / p).write_text("x")
    assert [p.relative_to(tmp_path).as_posix() for p in L.reports(tmp_path / "stacks")] == ["stacks/a/details/report.json", "stacks/b/report.json"]


def test_names_are_written_with_slashes_on_windows_too(tmp_path):
    """The names come from the code, never from a path: what they give joins as the system's own."""
    got = L.new(tmp_path, "hdr/contacts/C2_best.jpg").relative_to(tmp_path)
    assert got.parts == PureWindowsPath("finished\\contacts\\C2_best.jpg").parts


def test_it_loads_alone_as_the_window_does():
    """AstroProc loads the file from the tools folder, without the package or what it needs."""
    spec = importlib.util.spec_from_file_location("layout_alone", L.__file__)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.group("natural.jpg") == "finished" and "numpy" not in Path(L.__file__).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", PLACES)
def test_a_file_has_one_key_in_both_layouts(name):
    was = name.replace("finish/", "finished/")
    assert L.key(f"300mm/{was}") == L.key(f"300mm/{PLACES[name]}") and L.key("300mm/report.json") != L.key("300mm/finished/report.json")
