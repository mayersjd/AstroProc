"""Reusing earlier stages into the folder they came from (eclipseproc timelapse --overwrite).

With --overwrite the output folder is the newest run folder, so the source and the output are
the same folder. Copying manifest.csv onto itself raised SameFileError.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astrocore import sessions as S  # noqa: E402
from astrocore import layout  # noqa: E402

STAGES = ["inventory", "calibrate", "stack"]


def test_same_folder_reuse_does_not_crash_and_keeps_the_file(tmp_path):
    folder = tmp_path / "2026-08-12_processed"
    folder.mkdir()
    manifest = folder / "manifest.csv"
    manifest.write_text("frame,time\n1,2026-08-12T21:00\n", encoding="utf-8")

    reused = S.reuse_earlier_stages(folder, folder, ["calibrate"], STAGES,
                                    files=("manifest.csv",), has_inventory=lambda f: True)

    assert reused["inventory"] == str(folder)
    assert manifest.read_text(encoding="utf-8") == "frame,time\n1,2026-08-12T21:00\n"


def test_reuse_from_another_folder_still_copies(tmp_path):
    source = tmp_path / "old_run"
    out = tmp_path / "new_run"
    source.mkdir()
    (source / "manifest.csv").write_text("frame,time\n7,2026-08-11T20:00\n", encoding="utf-8")

    reused = S.reuse_earlier_stages(out, source, ["calibrate"], STAGES,
                                    files=("manifest.csv",), has_inventory=lambda f: True)

    assert reused["inventory"] == str(source)
    assert layout.at(out, "manifest.csv").read_text(encoding="utf-8") == "frame,time\n7,2026-08-11T20:00\n"


def test_same_file_helper_detects_same_and_different_paths(tmp_path):
    a = tmp_path / "a.csv"
    b = tmp_path / "b.csv"
    a.write_text("x", encoding="utf-8")
    b.write_text("y", encoding="utf-8")
    assert S._same_file(a, a)
    assert not S._same_file(a, b)
    assert not S._same_file(a, tmp_path / "missing.csv")


def test_reuse_note_names_a_new_folder_or_the_same_one(tmp_path):
    base = tmp_path / "2026-08-12"
    first, _ = S.plan_run_folder(base, ["inventory"], "1.0.0")
    first.mkdir(parents=True)
    (first / "manifest.csv").write_text("frame\n", encoding="utf-8")
    # --overwrite: the later stage writes into the newest folder, which is also the source
    out, source = S.plan_run_folder(base, ["calibrate"], "1.0.0", overwrite=True)
    assert out == source == first
    assert S.reuse_note(out, source) == f"continuing in {first}; reusing its earlier stages"
    # a fresh run folder borrows from the older one
    other = tmp_path / "2026-08-12_processed-later"
    assert S.reuse_note(other, first) == f"new run folder; reusing earlier stages from {first}"
