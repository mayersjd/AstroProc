r"""Every tracked Python file compiles without a SyntaxWarning (an invalid escape such as "\S" in a
docstring warns on newer Pythons, and Python 3.14+ is heading towards making it an error)."""
import ast
import re
import subprocess
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_no_syntax_warnings():
    try:
        files = subprocess.run(["git", "ls-files", "*.py"], cwd=ROOT, capture_output=True, text=True,
                               check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError):     # not a git checkout: every .py but the venvs
        files = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*.py")
                 if not {".venv", "build", "dist", "_test_logs"} & set(p.parts)]
    assert files
    bad = []
    for f in files:
        with warnings.catch_warnings():
            warnings.simplefilter("error", SyntaxWarning)
            try:
                compile((ROOT / f).read_text(encoding="utf-8"), f, "exec")
            except SyntaxWarning as e:
                bad.append(f"{f}: {e}")
    assert not bad, "\n".join(bad)


def test_only_scripts_are_executable():
    """Git's executable bit only on what is run directly: shell scripts and files with a #! line
    (a commit from some Windows setups marks every file executable)."""
    import pytest
    try:
        out = subprocess.run(["git", "ls-files", "-s", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    bad = []
    for entry in out.decode("utf-8").split("\0"):
        if not entry:
            continue
        meta, path = entry.split("\t", 1)
        if meta.split()[0] != "100755" or path.endswith((".sh", ".command")):
            continue
        with open(ROOT / path, "rb") as fh:
            if fh.read(2) != b"#!":
                bad.append(path)
    assert not bad, f"{len(bad)} files marked executable: " + ", ".join(bad[:10])


def test_worker_processes_start_through_astrocore():
    """A tool's worker processes start with astrocore.workers.pool(), never a plain process pool: a fresh
    worker doesn't see the readers the main process set up (#91, #99), and a plain pool on Linux forks its
    workers before Python 3.14, which can hang (#1169). Maintainer scripts under
    a tool's tools/ folder are left out."""
    import re
    plain = re.compile(r"\bProcessPoolExecutor\s*\(|\bmultiprocessing\.Pool\s*\(|\bmp\.Pool\s*\(")
    allowed = {"_tools/astrocore/astrocore/workers.py"}
    bad = []
    for p in sorted((ROOT / "_tools").glob("*/*/**/*.py")):
        rel = p.relative_to(ROOT).as_posix()
        parts = rel.split("/")
        if rel in allowed or {"tests", ".venv", "tools"} & set(parts) or parts[1] == "dev":
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if plain.search(line.split("#", 1)[0]):
                bad.append(f"{rel}:{n}: {line.strip()}")
    assert not bad, "start worker processes with astrocore.workers.pool():\n" + "\n".join(bad)


def test_the_photo_library_is_walked_through_astrocore():
    """The tools search the photo library with astrocore.folders.walk(), not os.walk: on Windows os.walk goes
    through AstroProc's `Results` link and takes earlier results for photos (#1189). astrogui, which looks at the
    results themselves, and maintainer scripts are left out."""
    allowed = {"_tools/astrocore/astrocore/folders.py"}
    bad = []
    for p in sorted((ROOT / "_tools").glob("*/*/**/*.py")):
        rel = p.relative_to(ROOT).as_posix()
        parts = rel.split("/")
        if rel in allowed or {"tests", ".venv", "tools"} & set(parts) or parts[1] in ("dev", "astrogui", "docs", "sample_data"):
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if "os.walk(" in line.split("#", 1)[0] and '"""' not in line:
                bad.append(f"{rel}:{n}: {line.strip()}")
    assert not bad, "walk the photo library with astrocore.folders.walk():\n" + "\n".join(bad)


def test_photos_are_opened_where_a_zip_can_be_read():
    """A photo's path may lead into a zip file (astrocore.zips, #1511). In the modules that read photos, a plain open(), stat()
    or exists() would fail there, and so would a library given such a path."""
    core = ROOT / "_tools" / "astrocore" / "astrocore"
    plain = re.compile(r"(?<![\w.])open\((?:self\.)?path, \"rb\"\)|(?:self\.)?path\.(?:stat|exists|is_file)\(|os\.(?:stat|path\.getsize|"
                       r"path\.getmtime)\(|(?:rawpy\.imread|np\.fromfile)\((?!zips\.|str\(zips\.)")
    # ser_frames works on the copy that it took first; an XISF file whose keywords are changed is a result
    fine = {"readers.py": ("file_size = os.path.getsize(path)", 'with open(path, "rb") as fh:'),
            "exifcache.py": ("if self.path and self.path.exists():",), "xisf.py": ('with open(path, "rb") as fh:',)}
    bad = []
    for name in ("readers.py", "frames.py", "xisf.py", "exifcache.py", "cvfiles.py", "lucky/sources.py", "lucky/captures.py"):
        for n, line in enumerate((core / name).read_text(encoding="utf-8").splitlines(), 1):
            if plain.search(line.split("#", 1)[0]) and line.strip() not in fine.get(name, ()):
                bad.append(f"{name}:{n}: {line.strip()}")
    assert not bad, "open photos with astrocore.zips:\n" + "\n".join(bad)


def test_pictures_are_read_and_written_through_astrocore():
    """A tool reads and writes pictures with astrocore.cvfiles, never cv2.imread or cv2.imwrite: on Windows
    those take a narrow path, so a library path with a character outside the code page loses every picture,
    and imwrite fails without raising (#463). Tests and maintainer scripts under a tool's tools/ folder are
    left out."""
    import re
    narrow = re.compile(r"\bcv2\.(imread|imwrite)\s*\(")
    bad = []
    for p in sorted((ROOT / "_tools").glob("*/*/**/*.py")):
        rel = p.relative_to(ROOT).as_posix()
        parts = rel.split("/")
        if {"tests", ".venv", "tools"} & set(parts) or parts[1] in ("dev", "sample_data"):
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if narrow.search(line.split("#", 1)[0]):
                bad.append(f"{rel}:{n}: {line.strip()}")
    assert not bad, "read and write pictures with astrocore.cvfiles:\n" + "\n".join(bad)


def test_your_settings_files_are_ignored_and_the_examples_are_not():
    """A tool's <tool>_settings.json is yours, like astro_gear.json: git ignores it, so a pull never meets your
    edits. The shipped <tool>_settings.example.json is tracked (#486)."""
    import pytest
    try:
        tracked = subprocess.run(["git", "ls-files", "_tools/*/*settings*.json"], cwd=ROOT, capture_output=True,
                                 text=True, check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    assert tracked and all(p.endswith("_settings.example.json") for p in tracked), tracked
    for path in tracked:
        mine = path.replace("_settings.example.json", "_settings.json")
        ignored = subprocess.run(["git", "check-ignore", "-q", "--no-index", mine], cwd=ROOT).returncode == 0
        shown = subprocess.run(["git", "check-ignore", "-q", "--no-index", path], cwd=ROOT).returncode == 0
        assert ignored and not shown, (mine, ignored, path, shown)


# where the repository keeps pictures and other binary files on purpose: program data, icons, the guides' pictures,
# the comet tests' star fields and the pictures of the window that its test compares with (#1304)
BINARY_FOLDERS = ("_tools/astrocore/astrocore/data/", "_tools/astrogui/icons/", "_tools/astrogui/tests/screenshots/pictures/",
                  "_tools/astroplan/astroplan/data/maps/", "_tools/cometproc/tests/data/", "_tools/docs/images/", "_tools/eclipseproc/eclipseproc/data/")


def _core_comes_too_early(script: Path, tool: str) -> int:
    """The line of a check script that imports astrocore before anything can have put it on the path, or 0. A tool's package
    does that as it is imported, so the script's own import of it counts, and so does a module beside the script that does
    it (`import synthetic_check`), and a line that names astrocore's folder itself."""
    def finds_it(path: Path, seen: frozenset) -> tuple[bool, int]:
        text = path.read_text(encoding="utf-8")
        named = [n for n, ln in enumerate(text.splitlines(), 1) if "sys.path" in ln and "astrocore" in ln.lower()]
        imports = []
        for node in ast.parse(text).body:
            if isinstance(node, ast.Import):
                imports += [(node.lineno, a.name.split(".")[0]) for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.append((node.lineno, node.module.split(".")[0]))
        for line, name in imports:
            if any(n < line for n in named) or name == tool:
                return True, 0
            if name == "astrocore":
                return False, line
            beside = path.with_name(name + ".py")
            if beside.exists() and beside not in seen:
                found, early = finds_it(beside, seen | {beside})
                if found or early:
                    return found, line if early else 0
        return bool(named), 0
    return finds_it(script, frozenset({script}))[1]


def test_check_scripts_import_their_tool_before_astrocore():
    """A check script runs with its tool's .venv, which has no astrocore in it: the tool's package finds the folder beside it.
    In the other order the script doesn't start, and the quick suite, which leaves the slow ones out, doesn't show it (#1765)."""
    bad = []
    for tool in ("astrogui", "astroplan", "cometproc", "deepskyproc", "eclipseproc", "lunarproc", "planetproc", "solarproc"):
        scripts = [p for p in sorted((ROOT / "_tools" / tool / "tests").glob("*.py")) if not p.name.startswith("test_")]
        assert scripts, tool
        bad += [f"_tools/{tool}/tests/{p.name}:{n}" for p in scripts if (n := _core_comes_too_early(p, tool))]
    assert not bad, "import the tool's package before astrocore:\n" + "\n".join(bad)


def test_a_processing_tools_tests_do_without_the_windows_packages():
    """Only astrogui requires PySide6 and astropy. CI has every tool's packages in one Python, so a test of another tool that
    imports one of them passes there and doesn't start with the tool's own .venv (#1766). Where one is needed, dev/borrowed.py
    takes it from astrogui's."""
    window_only = re.compile(r"\s*(?:import|from)\s+(?:PySide6|astropy)\b")
    bad = [f"{p.relative_to(ROOT).as_posix()}:{n}" for tool in ("astroplan", "cometproc", "deepskyproc", "eclipseproc", "lunarproc", "planetproc", "solarproc")
           for p in sorted((ROOT / "_tools" / tool / "tests").rglob("*.py"))
           for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if window_only.match(line)]
    assert not bad, "write FITS files with astrocore.readers.write_fits(), or ask dev/borrowed.py for the package:\n" + "\n".join(bad)


def test_no_results_are_committed():
    """A check that is given a folder writes its pictures there, and `git add` takes them along (#1144: 45 files,
    16 MB). A picture, video, raw or array file outside the folders that keep them is one of those."""
    import pytest
    try:
        tracked = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                                 check=True).stdout.split("\0")
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    binary = (".tif", ".tiff", ".jpg", ".jpeg", ".png", ".gif", ".mp4", ".avi", ".ser", ".fits", ".fit", ".fts",
              ".xisf", ".npy", ".npz", ".dng", ".cr2", ".cr3", ".nef", ".arw")
    stray = [p for p in tracked if p.lower().endswith(binary) and not p.startswith(BINARY_FOLDERS)]
    assert not stray, "results or photos in the repository (add the folder to BINARY_FOLDERS if it belongs):\n" + "\n".join(stray)


def test_no_leftovers_are_committed():
    """What Python, pytest, ruff and a coverage run leave behind isn't part of the repository (#1180)."""
    import pytest
    try:
        tracked = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                                 check=True).stdout.split("\0")
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    folders = {"__pycache__", ".pytest_cache", ".ruff_cache", ".venv", "htmlcov"}
    stray = [p for p in tracked if folders & set(p.split("/")[:-1])
             or p.split("/")[-1].startswith(".coverage") or p.endswith((".pyc", ".pyo", ".log"))]
    assert not stray, "leftovers in the repository:\n" + "\n".join(stray)


def test_messages_name_folders_the_same_way_on_every_system():
    r"""The texts of a tool's info, help and pauses are printed as they are on every system, so a folder in them is
    written with /, never as Windows does (#1183). Only cli.py, args.py and config.py: they hold those texts."""
    windows_path = re.compile(r"[A-Za-z_>]\\(?=[A-Za-z_<,;) ]|$)")
    bad = []
    for name in ("cli.py", "args.py", "config.py"):
        for path in sorted((ROOT / "_tools").glob(f"*/*/{name}")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            docs = {id(n.body[0].value) for n in ast.walk(tree)
                    if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and isinstance(n.body[0], ast.Expr)}
            bad += [f"{path.relative_to(ROOT).as_posix()}:{n.lineno}: {n.value[:80]}" for n in ast.walk(tree)
                    if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs
                    and windows_path.search(n.value) and not re.search(r"\\[bdsw]", n.value)]
    assert not bad, "\n".join(bad)


RUN_RECORDS = ("manifest|summary|gear|locate|stacks|cover|stages|stage_times|focal_lengths|calibration_plan|calibration_sets|"
               "integrate|finish|session_health|capture_advice|optics_history|diagnosis")


def test_a_runs_records_are_found_through_the_layout():
    """A tool finds a run's records with astrocore.layout, the window with its core/outputs.py (#1757): they are in its details folder, or
    beside it in a run from before AstroProc 2.0. `out / "manifest.csv"` isn't there any more, and a
    test whether it exists then skips what it guards without a word."""
    direct = re.compile(rf'/ f?"(?:{RUN_RECORDS})\.(?:json|csv|md)"')
    bad = []
    code = ("astrocore/astrocore/**/*.py", "*proc/*proc/*.py", "astrogui/astrogui/**/*.py")
    for f in sorted(p for pattern in code for p in (ROOT / "_tools").glob(pattern)):
        bad += [f"{f.relative_to(ROOT).as_posix()}:{n}: {line.strip()}" for n, line in enumerate(f.read_text(encoding="utf-8").split("\n"), 1)
                if f.name != "layout.py" and direct.search(line.split("#")[0])]
    assert not bad, "use layout.at(folder, name), layout.to to write, or outputs.find in the window:\n" + "\n".join(bad)


def _clicks_that_give_a_method_something(text: str) -> list[str]:
    """Where `text` connects clicked or triggered straight to a method of the class that takes an argument."""
    found = []
    for cls in (n for n in ast.walk(ast.parse(text)) if isinstance(n, ast.ClassDef)):
        takes = {d.name: bool(d.args.args[1:] or d.args.vararg) for d in cls.body if isinstance(d, ast.FunctionDef)}
        for call in (n for n in ast.walk(cls) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)):
            signal = call.func.value
            if (call.func.attr == "connect" and isinstance(signal, ast.Attribute) and signal.attr in ("clicked", "triggered")
                    and call.args and isinstance(call.args[0], ast.Attribute) and takes.get(call.args[0].attr)):
                found.append(f"{call.lineno}: {call.args[0].attr}")
    return found


def test_a_click_gives_a_method_nothing():
    """Qt tells the method that a clicked button or menu item is connected to whether it is checked. A method whose
    argument means something else takes that False for its value: Compare… opened an error window (#1753)."""
    fault = "class P:\n def a(self, other=None): ...\n def b(self): ...\n def c(self):\n  self.x.clicked.connect(self.%s)\n"
    assert _clicks_that_give_a_method_something(fault % "a") == ["5: a"]
    assert not _clicks_that_give_a_method_something(fault % "b")
    bad = {p.name: f for p in (ROOT / "_tools" / "astrogui" / "astrogui").rglob("*.py")
           if (f := _clicks_that_give_a_method_something(p.read_text(encoding="utf-8")))}
    assert not bad, f"connect these through a lambda: {bad}"
