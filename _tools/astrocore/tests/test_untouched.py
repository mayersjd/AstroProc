"""astrocore.untouched, the end-to-end tests' check that a run leaves its input files alone."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astrocore import untouched  # noqa: E402


def library(root: Path) -> Path:
    (root / "M42" / "2026-01-10").mkdir(parents=True)
    (root / "M42" / "2026-01-10" / "light_001.cr2").write_bytes(b"raw one")
    (root / "M42" / "2026-01-10" / "light_002.cr2").write_bytes(b"raw two")
    (root / "_processed" / "M42").mkdir(parents=True)
    (root / "_processed" / "M42" / "old.png").write_bytes(b"result")
    return root


def test_an_untouched_library_has_no_changes(tmp_path):
    lib = library(tmp_path)
    before = untouched.snapshot(lib)
    assert set(before) == {"M42/2026-01-10/light_001.cr2", "M42/2026-01-10/light_002.cr2"}
    (lib / "_processed" / "M42" / "new.png").write_bytes(b"a new result")     # output: allowed
    (lib / "_processed" / "M42" / "old.png").write_bytes(b"replaced")
    assert untouched.changes(before, lib) == []


def test_changed_removed_and_new_files_are_named(tmp_path):
    lib = library(tmp_path)
    before = untouched.snapshot(lib)
    one = lib / "M42" / "2026-01-10" / "light_001.cr2"
    one.write_bytes(b"raw ONE")                                   # same size, new contents
    st = one.stat()
    os.utime(one, ns=(st.st_atime_ns, before["M42/2026-01-10/light_001.cr2"][1]))   # and its old time
    (lib / "M42" / "2026-01-10" / "light_002.cr2").unlink()
    (lib / "M42" / "catalog.json").write_text("{}")
    assert untouched.changes(before, lib) == ["changed: M42/2026-01-10/light_001.cr2",
                                              "removed: M42/2026-01-10/light_002.cr2", "new: M42/catalog.json"]


def test_a_touched_time_alone_counts(tmp_path):
    lib = library(tmp_path)
    before = untouched.snapshot(lib)
    p = lib / "M42" / "2026-01-10" / "light_002.cr2"
    st = p.stat()
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    assert untouched.changes(before, lib) == ["changed: M42/2026-01-10/light_002.cr2"]
