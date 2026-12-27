"""uninstall_all.py (#1264) on made-up folders only: it removes what is AstroProc's by name and never photos,
results or the photo library. Photos inside the AstroProc folder, AstroProc inside the library, a Results link, a
real folder called Results, two copies, unknown files, your own files, a dry run, and the real scripts."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[2]
REPO = TOOLS.parent
sys.path.insert(0, str(TOOLS))
import uninstall_all as U  # noqa: E402

POSIX = sys.platform != "win32"


def astroproc(root: Path, settings: bool = True) -> Path:
    """A made-up AstroProc folder: source files, setup folders, the program, tools with a .venv, your files."""
    (root / "_tools" / "deepskyproc" / ".venv" / "bin").mkdir(parents=True)
    (root / "_tools" / "deepskyproc" / ".venv" / "bin" / "python").write_text("x", encoding="utf-8")
    (root / "_tools" / "deepskyproc" / "deepskyproc.py").write_text("x", encoding="utf-8")
    (root / "_tools" / "sample_data" / "_processed").mkdir(parents=True)        # the sample's own results
    (root / "_tools" / "setup_all.py").write_text("x", encoding="utf-8")
    if settings:
        (root / "_tools" / "astro_gear.json").write_text("{}", encoding="utf-8")
        (root / "_tools" / "astro_site.json").write_text("{}", encoding="utf-8")
        (root / "_tools" / "_backup").mkdir()
        (root / "_tools" / "_backup" / "astro_gear.json.1").write_text("{}", encoding="utf-8")
        (root / "_tools" / "deepskyproc" / "deepskyproc_settings.json").write_text("{}", encoding="utf-8")
    for system, scripts in U.SETUP_FOLDERS.items():
        (root / system).mkdir()
        for s in scripts:
            (root / system / s).write_text("x", encoding="utf-8")
    for name in ("README.md", "LICENSE", "AstroProc.exe"):
        (root / name).write_text("x", encoding="utf-8")
    (root / ".git").mkdir()
    (root / "AstroProc.app" / "Contents").mkdir(parents=True)
    return root


def home(tmp: Path, **settings) -> Path:
    h = tmp / "home" / "AstroProc"
    h.mkdir(parents=True)
    (h / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    return h


def run(plan: U.Plan) -> None:
    assert U.carry_out(plan) == []


def test_a_plain_copy_goes_and_your_files_stay(tmp_path):
    root = astroproc(tmp_path / "AstroProc")
    h = home(tmp_path, tools_dir=str(root / "_tools"))
    plan = U.make_plan(root, home_dirs=[h], shortcuts=[])
    run(plan)
    left = sorted(str(p.relative_to(root)).replace(os.sep, "/") for p in root.rglob("*"))
    assert left == ["_tools", "_tools/_backup", "_tools/_backup/astro_gear.json.1", "_tools/astro_gear.json",
                    "_tools/astro_site.json", "_tools/deepskyproc", "_tools/deepskyproc/deepskyproc_settings.json"]
    assert not h.exists(), "the window's settings go when they are this copy's"


def test_my_files_too(tmp_path):
    root = astroproc(tmp_path / "AstroProc")
    run(U.make_plan(root, my_files=True, home_dirs=[], shortcuts=[]))
    assert not root.exists(), "with --my-files and nothing else in it, the folder goes"


def test_photos_inside_the_astroproc_folder_and_unknown_files_stay(tmp_path):
    root = astroproc(tmp_path / "AstroProc", settings=False)
    (root / "M42" / "2026-01-15").mkdir(parents=True)
    (root / "M42" / "2026-01-15" / "IMG_0001.CR2").write_bytes(b"raw")
    (root / "_processed" / "M42").mkdir(parents=True)
    (root / "_reference").mkdir()
    (root / "notes.txt").write_text("mine", encoding="utf-8")
    (root / "Linux" / "my script.sh").write_text("mine", encoding="utf-8")
    h = home(tmp_path, library=str(root), tools_dir=str(root / "_tools"))
    plan = U.make_plan(root, home_dirs=[h], shortcuts=[])
    kept = {p.name for p, _ in plan.keep}
    assert {"M42", "_processed", "_reference", "notes.txt"} <= kept
    run(plan)
    assert (root / "M42" / "2026-01-15" / "IMG_0001.CR2").read_bytes() == b"raw"
    assert (root / "_processed" / "M42").is_dir() and (root / "_reference").is_dir()
    assert (root / "notes.txt").is_file() and (root / "Linux" / "my script.sh").is_file()
    assert not (root / "Linux" / "setup.sh").exists() and not (root / "_tools").exists()
    assert not (root / "Windows").exists(), "a setup folder with only its scripts goes"


def test_astroproc_inside_the_library(tmp_path):
    lib = tmp_path / "Photos"
    (lib / "M31").mkdir(parents=True)
    (lib / "M31" / "light.fits").write_bytes(b"f")
    (lib / "_processed" / "M31").mkdir(parents=True)
    root = astroproc(lib / "AstroProc", settings=False)
    h = home(tmp_path, library=str(lib), tools_dir=str(root / "_tools"))
    run(U.make_plan(root, home_dirs=[h], shortcuts=[]))
    assert not root.exists()
    assert (lib / "M31" / "light.fits").read_bytes() == b"f" and (lib / "_processed" / "M31").is_dir()


def test_a_library_inside_the_tools_folder_is_never_removed(tmp_path):
    root = astroproc(tmp_path / "AstroProc", settings=False)
    lib = root / "_tools" / "deepskyproc" / "my photos"
    lib.mkdir()
    (lib / "x.fits").write_bytes(b"f")
    plan = U.make_plan(root, home_dirs=[home(tmp_path, library=str(lib))], shortcuts=[])
    run(plan)
    assert (lib / "x.fits").is_file()


@pytest.mark.skipif(not POSIX, reason="platform: a symbolic link; Windows' junction is checked by hand on Windows")
def test_the_results_link_goes_first_as_a_link(tmp_path):
    lib = tmp_path / "Photos"
    (lib / "_processed" / "run").mkdir(parents=True)
    (lib / "_processed" / "run" / "final.tif").write_bytes(b"t")
    root = astroproc(tmp_path / "AstroProc", settings=False)
    os.symlink(lib / "_processed", root / "Results")
    plan = U.make_plan(root, home_dirs=[home(tmp_path, library=str(lib))], shortcuts=[])
    assert plan.remove[0] == root / "Results"
    run(plan)
    assert not os.path.lexists(root / "Results")
    assert (lib / "_processed" / "run" / "final.tif").read_bytes() == b"t", "never followed"


def test_a_real_folder_named_results_stays(tmp_path):
    root = astroproc(tmp_path / "AstroProc", settings=False)
    (root / "Results").mkdir()
    (root / "Results" / "mine.jpg").write_bytes(b"j")
    run(U.make_plan(root, home_dirs=[], shortcuts=[]))
    assert (root / "Results" / "mine.jpg").is_file()


def test_two_copies(tmp_path):
    """The window's settings and the menu entry of another copy stay."""
    root = astroproc(tmp_path / "AstroProc", settings=False)
    other = astroproc(tmp_path / "AstroProc 2", settings=False)
    h = home(tmp_path, tools_dir=str(other / "_tools"))
    plan = U.make_plan(root, home_dirs=[h], shortcuts=[])
    assert h in [p for p, _ in plan.keep]
    run(plan)
    assert h.is_dir() and (other / "_tools" / "setup_all.py").is_file()
    entry = tmp_path / "astroproc.desktop"
    entry.write_text(f'[Desktop Entry]\nExec="{other}/AstroProc"\nPath={other}\n', encoding="utf-8")
    assert not U.linux_entry_starts(entry, root) and U.linux_entry_starts(entry, other)
    assert U.starts_this_copy(str(other / "AstroProc.exe"), other) and not U.starts_this_copy("", other)


def test_a_dry_run_changes_nothing(tmp_path):
    root = astroproc(tmp_path / "AstroProc")
    before = sorted(root.rglob("*"))
    plan = U.make_plan(root, home_dirs=[], shortcuts=[])
    text = U.describe(plan, ["M _tools/deepskyproc/deepskyproc.py"])
    assert "Will remove:" in text and "In all:" in text and "Kept:" in text and "uv python uninstall" in text
    assert text.index("aren't committed") < text.index("Will remove:"), "changes that aren't committed come first"
    assert sorted(root.rglob("*")) == before


def test_top_names_match_the_gitignore():
    """What the uninstaller takes from the top of the folder is what the repository puts there."""
    listed = {line[2:].rstrip("/") for line in (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
              if line.startswith("!/")}
    assert listed == set(U.SOURCE_NAMES) | set(U.SETUP_FOLDERS) | {U.TOOLS_NAME}
    for system, scripts in U.SETUP_FOLDERS.items():
        for s in scripts:
            assert (REPO / system / s).is_file(), f"{system}/{s}"


@pytest.mark.skipif(not POSIX, reason="platform: the macOS and Linux scripts")
@pytest.mark.parametrize("script", ["Linux/uninstall.sh", "macOS/uninstall.command"])
def test_the_real_scripts_on_a_copy(tmp_path, script):
    """The real scripts and uninstall_all.py, on a throwaway copy, started from another folder through a path with a
    space: it asks once, and a yes removes the copy and leaves the photos."""
    root = astroproc(tmp_path / "Astro Proc")
    for name in ("uninstall_all.py", "uninstall_uv.sh"):
        shutil.copy2(TOOLS / name, root / "_tools" / name)
    for system, scripts in U.SETUP_FOLDERS.items():
        for s in scripts:
            shutil.copy2(REPO / system / s, root / system / s)
    (root / "M42").mkdir()
    (root / "M42" / "IMG.CR2").write_bytes(b"raw")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "python3").symlink_to(sys.executable)
    env = {"PATH": f"{bin_dir}{os.pathsep}/usr/bin:/bin", "HOME": str(tmp_path / "h"),
           "ASTROPROC_HOME": str(tmp_path / "h" / "AstroProc"), "XDG_DATA_HOME": str(tmp_path / "share")}
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    no = subprocess.run(["sh", str(root / script)], cwd=elsewhere, env=env, input="no\n", capture_output=True,
                        text=True, timeout=120)
    assert "Will remove:" in no.stdout and "Nothing was changed." in no.stdout, no.stdout + no.stderr
    assert (root / "_tools" / "uninstall_all.py").is_file()
    dry = subprocess.run(["sh", str(root / script), "--dry-run"], cwd=elsewhere, env=env, capture_output=True,
                         text=True, timeout=120)
    assert "Dry run: nothing was changed." in dry.stdout and (root / "README.md").is_file()
    yes = subprocess.run(["sh", str(root / script)], cwd=elsewhere, env=env, input="yes\n", capture_output=True,
                         text=True, timeout=120)
    assert yes.returncode == 0 and "AstroProc is removed." in yes.stdout, yes.stdout + yes.stderr
    assert (root / "M42" / "IMG.CR2").read_bytes() == b"raw"
    assert (root / "_tools" / "astro_gear.json").is_file()
    assert not (root / "README.md").exists() and not (root / "Linux").exists() and not (root / "macOS").exists()
