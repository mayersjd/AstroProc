"""Searches of the photo library don't go through AstroProc's `Results` link into earlier results (#1189).

On Windows the link is a directory junction, which os.walk goes into. Elsewhere it is a symbolic link, which os.walk
leaves alone; there the tests make os.walk take links for folders, as it does with junctions."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import defaults, folders, readers, sessions  # noqa: E402
from astrocore.lucky import captures  # noqa: E402
from astrocore import layout  # noqa: E402


@pytest.fixture(autouse=True)
def walked_like_junctions(monkeypatch):
    if sys.platform != "win32":
        monkeypatch.setattr(os.path, "islink", lambda _p: False)


def _link(link: Path, target: Path) -> Path:
    if sys.platform == "win32":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)
    return link


def _fits(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    readers.write_fits(path, np.zeros((8, 8), np.float32), {})


def _picture(path: Path) -> None:
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.zeros((8, 8), np.uint8)).save(path)


@pytest.fixture
def library(tmp_path):
    """A photo library with AstroProc inside it, two targets, and results of both."""
    lib = tmp_path / "Photos"
    _fits(lib / "M31 - Andromeda Galaxy" / "2026-01-10" / "light_1.fits")
    _picture(lib / "Jupiter" / "2026-01-10" / "planet_1.png")
    _fits(lib / "_processed" / "M31 - Andromeda Galaxy" / "2026-01-10_processed-20260111-0900_v1.0.0" / "a.fits")
    _picture(layout.at(lib / "_processed" / "Jupiter" / "2026-01-10" / "a_processed-20260111-0900_v1.0.0", "noise_linear.tif"))
    (lib / "AstroProc" / "_tools").mkdir(parents=True)
    _link(lib / "AstroProc" / "Results", lib / "_processed")
    assert any(Path(d).name == "Jupiter" and "Results" in d for d, _dirs, _files in os.walk(lib)), \
        "os.walk doesn't go into the link here, so these tests would show nothing"
    return lib


def test_the_scan_of_a_library_leaves_the_results_out(library):
    cat = captures.scan(library, {"Jupiter": []}, probe_frames=False, singles=False)
    assert [Path(i["file"]).name for i in cat["ignored"]] == ["planet_1.png"]
    cat = captures.scan(library, {"Jupiter": []}, probe_frames=False)
    assert [c["id"] for c in cat["captures"]] == ["Jupiter/2026-01-10/planet_1"]


@pytest.mark.parametrize("mode", ["catalogue", "any"])
def test_a_target_is_found_once(library, mode):
    readers.install()
    gen = {**defaults.DEFAULTS["general"], "target_mode": mode}
    found = sessions.find_targets(library, gen)
    assert found == [library / "M31 - Andromeda Galaxy"]
    said = []
    sessions._unique_targets(found, said.append)
    assert not said


def test_astroprocs_own_link_is_known_wherever_it_leads(tmp_path):
    out = tmp_path / "Output of the tools"
    out.mkdir()
    (tmp_path / "AstroProc" / "_tools").mkdir(parents=True)
    assert folders.is_results_link(_link(tmp_path / "AstroProc" / "Results", out))


def test_other_links_and_real_folders_are_gone_into(tmp_path):
    lib, disk = tmp_path / "Photos", tmp_path / "Other disk" / "Jupiter 2026"
    disk.mkdir(parents=True)
    (disk / "a.ser").write_bytes(b"")
    (lib / "AstroProc" / "_tools").mkdir(parents=True)
    real = lib / "AstroProc" / "Results"                  # somebody's own folder of that name
    real.mkdir()
    linked = _link(lib / "Jupiter", disk)
    assert not folders.is_results_link(linked) and not folders.is_results_link(real)
    seen = {Path(d) for d, _dirs, _files in folders.walk(lib)}
    assert linked in seen and real in seen


def test_a_link_that_leads_nowhere_is_no_error(tmp_path):
    gone = tmp_path / "gone"
    gone.mkdir()
    link = _link(tmp_path / "Jupiter", gone)
    gone.rmdir()
    assert folders.is_link(link) and not folders.is_results_link(link)
    assert not folders.is_link(tmp_path / "never there")


@pytest.mark.parametrize("name", ["M31", "Messier 31 - Andromeda", "Sh2-101", "Sharpless 101", "Sharpless 2-101 Tulip", "B33", "Barnard 33 - Horsehead Nebula",
                                  "Mel 22", "Melotte 22", "Cr 399", "Collinder 399", "C 20", "Caldwell 20", "Abell 39"])
def test_a_catalogue_s_short_and_full_names_are_targets(name):
    assert sessions.is_target_name(name, defaults.DEFAULTS["general"])


@pytest.mark.parametrize("name", ["Barnard's Loop", "Messier marathon", "Sharpless", "C2020 F3", "Collinder", "Melotte Street 22"])
def test_a_name_without_a_number_or_with_a_comet_s_is_not(name):
    assert not sessions.is_target_name(name, defaults.DEFAULTS["general"])


def test_folders_with_photos_that_are_passed_over_are_named(tmp_path):
    readers.install()
    for rel in ("B33 - Horsehead/a.fits", "Horsehead attempt/night 1/a.fits", "Nebulae/M42/a.fits", "Nebulae/Rosette/n/a.fits", "Solar/a.fits",
                "Flats/a.fits", "Moon/a.fits", "Exports/a.fits", "_processed/x/a.fits", "Notes/readme.txt", "Videos/a.txt"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes(b"x")
    gen = defaults.DEFAULTS["general"]
    targets = sessions.find_targets(tmp_path, gen)
    left = sessions.passed_over(tmp_path, gen, targets)
    assert [str(p.relative_to(tmp_path).as_posix()) for p in left] == ["Horsehead attempt", "Nebulae/Rosette"]
    assert sessions.passed_over(tmp_path, {**gen, "target_mode": "any"}, targets) == []
    assert sessions.passed_over(tmp_path / "B33 - Horsehead", gen, targets) == []
